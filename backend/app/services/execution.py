from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import Holding, Order, Transaction
from app.schemas import OrderRequest
from app.services.alpaca_broker import alpaca_broker
from app.services.market_data import infer_instrument_meta, market_data_service, normalize_symbol
from app.services.portfolio import (
    capture_today_snapshot,
    ensure_account_balances,
    get_app_setting,
    get_portfolio_summary,
)
from app.services.quant_models import analyze_asset


_LAST_ALPACA_SYNC_TS = 0.0
_ALPACA_SYNC_COOLDOWN_SEC = 10.0


def _estimate_fee_native(market: str, notional_native: float) -> float:
    """Realistic brokerage/exchange fee estimate: 0% US equities, ~0.12% HK stamp/levy, ~0.10% Crypto."""
    if market == "HK":
        return round(max(15.0, notional_native * 0.0012), 2)
    if market == "CRYPTO":
        return round(notional_native * 0.001, 2)
    return 0.0


def _round_hkex_quantity(quantity: float, board_lot: int, side: str, avail_shares: float) -> float:
    """Round an HKEX order quantity to the nearest standard board lot."""
    if board_lot <= 1:
        return quantity
    if side == "BUY":
        return float(max(board_lot, int(round(quantity / board_lot)) * board_lot))
    if avail_shares >= board_lot:
        max_whole_lots = int(avail_shares // board_lot) * board_lot
        nearest = int(round(quantity / board_lot)) * board_lot
        return float(max(board_lot, min(max_whole_lots, nearest)))
    return float(board_lot)


def preview_order(db: Session, req: OrderRequest) -> dict[str, Any]:
    symbol = normalize_symbol(req.symbol)
    meta = infer_instrument_meta(symbol)
    quote = market_data_service.get_quote(symbol)
    fx = market_data_service.get_usd_hkd_rate()
    summary = get_portfolio_summary(db)

    holding = db.query(Holding).filter(Holding.symbol == symbol).first()
    avail_shares = float(holding.quantity) if holding else 0.0
    avail_cash_usd = summary["total_cash_usd"]

    effective_qty = float(req.quantity)
    rounded_qty: float | None = None
    if meta.market == "HK" and meta.board_lot > 1:
        if req.round_to_board_lot and abs(effective_qty % meta.board_lot) > 1e-6:
            effective_qty = _round_hkex_quantity(effective_qty, meta.board_lot, req.side, avail_shares)
        if abs(effective_qty % meta.board_lot) > 1e-6:
            rounded_qty = _round_hkex_quantity(effective_qty, meta.board_lot, req.side, avail_shares)

    if req.order_type in ("LIMIT", "STOP_LIMIT") and req.limit_price:
        ref_price = float(req.limit_price)
    elif req.order_type == "STOP" and req.stop_price:
        ref_price = float(req.stop_price)
    else:
        ref_price = float(quote["price"])

    notional_native = ref_price * effective_qty
    fees_native = _estimate_fee_native(meta.market, notional_native)
    total_native = notional_native + fees_native if req.side == "BUY" else max(0.0, notional_native - fees_native)

    rate_to_usd = (1.0 / fx) if meta.currency == "HKD" else 1.0
    total_usd = total_native * rate_to_usd

    warnings: list[str] = []
    can_execute = True

    # Order-type validation
    if req.order_type == "LIMIT" and not req.limit_price:
        can_execute = False
        warnings.append("Limit orders require a valid limit price.")
    elif req.order_type == "STOP" and not req.stop_price:
        can_execute = False
        warnings.append("Stop orders require a valid stop trigger price.")
    elif req.order_type == "STOP_LIMIT" and (not req.stop_price or not req.limit_price):
        can_execute = False
        warnings.append("Stop-Limit orders require both a stop trigger price and a limit price.")

    # Bracket TP/SL validation
    has_tp = req.take_profit_price is not None
    has_sl = req.stop_loss_price is not None
    has_bracket = has_tp or has_sl
    if has_bracket:
        if req.side != "BUY":
            can_execute = False
            warnings.append("Bracket Take-Profit / Stop-Loss legs can only be attached to BUY entry orders.")
        else:
            if has_tp and float(req.take_profit_price) <= ref_price:
                can_execute = False
                warnings.append(
                    f"Take-Profit ({req.take_profit_price:.2f}) must be above entry reference price ({ref_price:.2f})."
                )
            if has_sl and float(req.stop_loss_price) >= ref_price:
                can_execute = False
                warnings.append(
                    f"Stop-Loss ({req.stop_loss_price:.2f}) must be below entry reference price ({ref_price:.2f})."
                )

    if req.broker == "alpaca":
        if not alpaca_broker.is_configured():
            can_execute = False
            warnings.append("Alpaca API credentials are not set in .env. Switch to Paper mode or configure Alpaca in Settings.")
        elif meta.market == "HK":
            can_execute = False
            warnings.append("Alpaca only supports US equities and Crypto. Use Paper mode for Hong Kong (.HK) orders.")
        elif has_bracket:
            if meta.market == "CRYPTO":
                can_execute = False
                warnings.append("Alpaca bracket orders are not supported for Crypto. Use Paper mode for crypto TP/SL brackets.")
            if not (has_tp and has_sl):
                can_execute = False
                warnings.append("Alpaca bracket orders require both Take-Profit and Stop-Loss prices.")
            if abs(effective_qty - round(effective_qty)) > 1e-6:
                can_execute = False
                warnings.append("Alpaca bracket orders require whole-share quantities.")

    if req.side == "BUY":
        if req.broker == "paper" and total_usd > avail_cash_usd + 1e-6:
            can_execute = False
            warnings.append(
                f"Insufficient buying power: need ${total_usd:,.2f} USD equivalent, available ${avail_cash_usd:,.2f}."
            )
    else:
        if req.broker == "paper" and effective_qty > avail_shares + 1e-6:
            can_execute = False
            warnings.append(f"Insufficient shares to sell: requested {effective_qty}, held {avail_shares}.")

    # HKEX board-lot rule
    enforce_hkex = get_app_setting(db, "enforce_hkex_board_lot", "false").lower() == "true"
    if meta.market == "HK" and meta.board_lot > 1 and abs(effective_qty % meta.board_lot) > 1e-6:
        r_qty = rounded_qty if rounded_qty is not None else _round_hkex_quantity(effective_qty, meta.board_lot, req.side, avail_shares)
        if enforce_hkex:
            can_execute = False
            warnings.append(
                f"Strict HKEX board-lot mode is enabled: {symbol} must be a multiple of {meta.board_lot} shares (nearest whole lot: {int(r_qty)})."
            )
        else:
            warnings.append(
                f"HKEX odd-lot note: {symbol} board lot is {meta.board_lot} shares (nearest whole lot: {int(r_qty)})."
            )

    # Bracket risk/reward USD metrics
    bracket_risk_usd: float | None = None
    bracket_reward_usd: float | None = None
    bracket_rr_ratio: float | None = None
    if req.side == "BUY":
        if has_sl and float(req.stop_loss_price) < ref_price:
            bracket_risk_usd = round((ref_price - float(req.stop_loss_price)) * effective_qty * rate_to_usd, 2)
        if has_tp and float(req.take_profit_price) > ref_price:
            bracket_reward_usd = round((float(req.take_profit_price) - ref_price) * effective_qty * rate_to_usd, 2)
        if bracket_risk_usd and bracket_risk_usd > 0 and bracket_reward_usd is not None:
            bracket_rr_ratio = round(bracket_reward_usd / bracket_risk_usd, 2)

    # Projected portfolio weight after order
    curr_val_usd = (avail_shares * float(quote["price"])) * rate_to_usd
    delta_usd = (notional_native * rate_to_usd) * (1.0 if req.side == "BUY" else -1.0)
    proj_val_usd = max(0.0, curr_val_usd + delta_usd)
    proj_weight = round((proj_val_usd / max(summary["total_equity_usd"], 1.0)) * 100.0, 2)
    if proj_weight > 22.0 and req.side == "BUY":
        warnings.append(f"Concentration alert: order brings {symbol} to {proj_weight:.1f}% of total portfolio.")

    risk_profile = get_app_setting(db, "risk_profile", "balanced")
    quant = analyze_asset(symbol, risk_profile=risk_profile)

    return {
        "symbol": symbol,
        "name": meta.name,
        "market": meta.market,
        "currency": meta.currency,
        "side": req.side,
        "order_type": req.order_type,
        "quantity": effective_qty,
        "reference_price": ref_price,
        "estimated_notional_native": round(notional_native, 2),
        "estimated_fees_native": round(fees_native, 2),
        "estimated_total_native": round(total_native, 2),
        "estimated_total_usd": round(total_usd, 2),
        "fx_usd_hkd": fx,
        "available_cash_usd": round(avail_cash_usd, 2),
        "available_shares": round(avail_shares, 6),
        "projected_weight_pct": proj_weight,
        "broker": req.broker,
        "can_execute": can_execute,
        "warnings": warnings,
        "suggested_stop_loss": quant["risk"]["suggested_stop_loss"],
        "suggested_take_profit": quant["risk"]["suggested_take_profit"],
        "board_lot": meta.board_lot,
        "rounded_quantity": rounded_qty,
        "stop_price": req.stop_price,
        "take_profit_price": req.take_profit_price,
        "stop_loss_price": req.stop_loss_price,
        "bracket_risk_usd": bracket_risk_usd,
        "bracket_reward_usd": bracket_reward_usd,
        "bracket_rr_ratio": bracket_rr_ratio,
    }


def _apply_paper_fill(
    db: Session,
    order: Order,
    fill_price: float,
) -> Transaction:
    """Apply a filled paper order to cash balances, holdings (weighted avg cost), OCO/bracket legs, and snapshots."""
    usd_bal, hkd_bal = ensure_account_balances(db)
    fx = market_data_service.get_usd_hkd_rate()
    rate_to_usd = (1.0 / fx) if order.currency == "HKD" else 1.0
    notional_native = fill_price * order.quantity
    fees_native = _estimate_fee_native(order.market, notional_native)

    holding = db.query(Holding).filter(Holding.symbol == order.symbol).first()
    realized_pnl_usd: float | None = None

    if order.side == "BUY":
        cost_native = notional_native + fees_native
        if order.currency == "HKD":
            if hkd_bal.cash_balance >= cost_native:
                hkd_bal.cash_balance -= cost_native
            else:
                shortfall_hkd = cost_native - hkd_bal.cash_balance
                hkd_bal.cash_balance = 0.0
                usd_bal.cash_balance = max(0.0, usd_bal.cash_balance - (shortfall_hkd / fx))
        else:
            usd_bal.cash_balance = max(0.0, usd_bal.cash_balance - cost_native)

        if holding:
            total_qty = holding.quantity + order.quantity
            new_avg = ((holding.quantity * holding.avg_cost) + (order.quantity * fill_price)) / total_qty
            holding.quantity = round(total_qty, 6)
            holding.avg_cost = round(new_avg, 4)
        else:
            meta = infer_instrument_meta(order.symbol)
            db.add(
                Holding(
                    symbol=order.symbol,
                    name=order.name or meta.name,
                    asset_class=order.asset_class or meta.asset_class,
                    market=order.market or meta.market,
                    currency=order.currency or meta.currency,
                    quantity=round(order.quantity, 6),
                    avg_cost=round(fill_price, 4),
                    purchase_date=datetime.now(timezone.utc).date().isoformat(),
                    sector=meta.sector,
                    source="paper",
                    notes=order.notes or "Opened via Meridian Trade Terminal",
                )
            )
    else:  # SELL
        if not holding or holding.quantity < order.quantity - 1e-6:
            raise ValueError(f"Insufficient {order.symbol} shares to fill SELL order.")
        proceeds_native = max(0.0, notional_native - fees_native)
        if order.currency == "HKD":
            hkd_bal.cash_balance += proceeds_native
        else:
            usd_bal.cash_balance += proceeds_native

        realized_native = ((fill_price - holding.avg_cost) * order.quantity) - fees_native
        realized_pnl_usd = round(realized_native * rate_to_usd, 2)

        remaining = holding.quantity - order.quantity
        if remaining <= 1e-6:
            db.delete(holding)
        else:
            holding.quantity = round(remaining, 6)

    now = datetime.now(timezone.utc)
    order.filled_price = round(fill_price, 4)
    order.status = "FILLED"
    order.filled_at = now

    tx = Transaction(
        symbol=order.symbol,
        asset_class=order.asset_class,
        market=order.market,
        currency=order.currency,
        side=order.side,
        quantity=order.quantity,
        price=round(fill_price, 4),
        fees=fees_native,
        fx_rate_to_usd=round(rate_to_usd, 6),
        realized_pnl_usd=realized_pnl_usd,
        order_type=order.order_type,
        broker=order.broker,
        external_order_id=order.external_order_id,
        notes=order.notes,
        executed_at=now,
    )
    db.add(tx)
    db.commit()

    # Bracket activation: ENTRY filled -> arm child TP/SL legs
    if order.leg_role == "ENTRY":
        children = (
            db.query(Order)
            .filter(Order.parent_order_id == order.id, Order.status == "PENDING_PARENT")
            .all()
        )
        for child in children:
            child.status = "OPEN"
        if children:
            db.commit()

    # OCO cancellation: one TP/SL leg filled -> cancel sibling leg(s)
    if order.oco_group_id and order.leg_role in ("TAKE_PROFIT", "STOP_LOSS"):
        siblings = (
            db.query(Order)
            .filter(
                Order.oco_group_id == order.oco_group_id,
                Order.id != order.id,
                Order.status.in_(["OPEN", "PENDING_PARENT"]),
            )
            .all()
        )
        for sib in siblings:
            sib.status = "CANCELLED"
            sib.notes = f"{sib.notes} [OCO sibling filled]".strip()
        if siblings:
            db.commit()

    db.refresh(order)
    try:
        capture_today_snapshot(db)
    except Exception:
        pass
    return tx


def _record_alpaca_fill(db: Session, order: Order, fill_price: float) -> Transaction | None:
    """Idempotently record a filled Alpaca order locally into Transaction & Holding tables."""
    if order.external_order_id:
        existing_tx = (
            db.query(Transaction)
            .filter(Transaction.external_order_id == order.external_order_id)
            .first()
        )
        if existing_tx is not None:
            return existing_tx

    usd_bal, hkd_bal = ensure_account_balances(db)
    fx = market_data_service.get_usd_hkd_rate()
    rate_to_usd = (1.0 / fx) if order.currency == "HKD" else 1.0
    notional_native = fill_price * order.quantity

    holding = db.query(Holding).filter(Holding.symbol == order.symbol).first()
    realized_pnl_usd: float | None = None

    if order.side == "BUY":
        usd_bal.cash_balance = max(0.0, usd_bal.cash_balance - notional_native * rate_to_usd)
        if holding:
            total_qty = holding.quantity + order.quantity
            new_avg = ((holding.quantity * holding.avg_cost) + (order.quantity * fill_price)) / total_qty
            holding.quantity = round(total_qty, 6)
            holding.avg_cost = round(new_avg, 4)
            holding.source = "alpaca"
        else:
            meta = infer_instrument_meta(order.symbol)
            db.add(
                Holding(
                    symbol=order.symbol,
                    name=order.name or meta.name,
                    asset_class=order.asset_class or meta.asset_class,
                    market=order.market or meta.market,
                    currency=order.currency or meta.currency,
                    quantity=round(order.quantity, 6),
                    avg_cost=round(fill_price, 4),
                    purchase_date=datetime.now(timezone.utc).date().isoformat(),
                    sector=meta.sector,
                    source="alpaca",
                    notes=order.notes or "Filled via Alpaca",
                )
            )
    else:
        if order.currency == "HKD":
            hkd_bal.cash_balance += notional_native
        else:
            usd_bal.cash_balance += notional_native
        if holding:
            realized_pnl_usd = round((fill_price - holding.avg_cost) * order.quantity * rate_to_usd, 2)
            remaining = holding.quantity - order.quantity
            if remaining <= 1e-6:
                db.delete(holding)
            else:
                holding.quantity = round(remaining, 6)

    now = datetime.now(timezone.utc)
    order.filled_price = round(fill_price, 4)
    order.status = "FILLED"
    order.filled_at = order.filled_at or now

    tx = Transaction(
        symbol=order.symbol,
        asset_class=order.asset_class,
        market=order.market,
        currency=order.currency,
        side=order.side,
        quantity=order.quantity,
        price=round(fill_price, 4),
        fees=0.0,
        fx_rate_to_usd=round(rate_to_usd, 6),
        realized_pnl_usd=realized_pnl_usd,
        order_type=order.order_type,
        broker="alpaca",
        external_order_id=order.external_order_id,
        notes=order.notes or "Alpaca execution",
        executed_at=order.filled_at or now,
    )
    db.add(tx)
    db.commit()

    if order.leg_role == "ENTRY":
        children = (
            db.query(Order)
            .filter(Order.parent_order_id == order.id, Order.status == "PENDING_PARENT")
            .all()
        )
        for child in children:
            child.status = "OPEN"
        if children:
            db.commit()

    if order.oco_group_id and order.leg_role in ("TAKE_PROFIT", "STOP_LOSS"):
        siblings = (
            db.query(Order)
            .filter(
                Order.oco_group_id == order.oco_group_id,
                Order.id != order.id,
                Order.status.in_(["OPEN", "PENDING_PARENT"]),
            )
            .all()
        )
        for sib in siblings:
            sib.status = "CANCELLED"
        if siblings:
            db.commit()

    try:
        capture_today_snapshot(db)
    except Exception:
        pass
    return tx


def _map_alpaca_status(raw_status: str) -> str:
    s = (raw_status or "").lower()
    if s == "filled":
        return "FILLED"
    if s in ("canceled", "cancelled", "expired", "replaced", "done_for_day"):
        return "CANCELLED"
    if s in ("rejected", "suspended"):
        return "REJECTED"
    if s == "held":
        return "PENDING_PARENT"
    return "OPEN"


def sync_open_alpaca_orders(db: Session, force: bool = False) -> dict[str, Any]:
    """Reconcile OPEN / PENDING_PARENT Alpaca orders and nested bracket legs."""
    global _LAST_ALPACA_SYNC_TS
    if not alpaca_broker.is_configured():
        return {"synced": 0, "filled": 0, "cancelled": 0, "skipped": True}

    now = time.time()
    if not force and (now - _LAST_ALPACA_SYNC_TS) < _ALPACA_SYNC_COOLDOWN_SEC:
        return {"synced": 0, "filled": 0, "cancelled": 0, "skipped": True}
    _LAST_ALPACA_SYNC_TS = now

    open_orders = (
        db.query(Order)
        .filter(
            Order.broker == "alpaca",
            Order.status.in_(["OPEN", "PENDING_PARENT"]),
            Order.external_order_id.isnot(None),
        )
        .order_by(Order.id.asc())
        .all()
    )

    synced = 0
    filled = 0
    cancelled = 0

    for order in open_orders:
        if not order.external_order_id:
            continue
        remote = alpaca_broker.get_order(order.external_order_id)
        if not remote:
            continue
        synced += 1

        mapped = _map_alpaca_status(remote.get("status", ""))
        if mapped == "FILLED":
            fill_px = float(remote.get("filled_avg_price") or order.limit_price or order.stop_price or 0.0)
            if fill_px > 0:
                _record_alpaca_fill(db, order, fill_px)
                filled += 1
        elif mapped in ("CANCELLED", "REJECTED"):
            order.status = mapped
            db.commit()
            cancelled += 1
        elif mapped != order.status:
            order.status = mapped
            db.commit()

        # Reconcile any nested bracket legs returned by Alpaca
        for leg in remote.get("legs") or []:
            leg_ext_id = leg.get("id")
            if not leg_ext_id:
                continue
            local_leg = db.query(Order).filter(Order.external_order_id == leg_ext_id).first()
            if local_leg is None:
                continue
            leg_status = _map_alpaca_status(leg.get("status", ""))
            if leg_status == "FILLED":
                leg_px = float(leg.get("filled_avg_price") or local_leg.limit_price or local_leg.stop_price or 0.0)
                if leg_px > 0:
                    _record_alpaca_fill(db, local_leg, leg_px)
                    filled += 1
            elif leg_status in ("CANCELLED", "REJECTED") and local_leg.status != leg_status:
                local_leg.status = leg_status
                db.commit()
                cancelled += 1
            elif leg_status != local_leg.status:
                local_leg.status = leg_status
                db.commit()

    return {"synced": synced, "filled": filled, "cancelled": cancelled, "skipped": False}


def execute_order(db: Session, req: OrderRequest) -> Order:
    preview = preview_order(db, req)
    if not preview["can_execute"]:
        raise ValueError("; ".join(preview["warnings"]) or "Order validation failed.")

    effective_qty = float(preview["quantity"])
    symbol = preview["symbol"]
    meta = infer_instrument_meta(symbol)
    quote = market_data_service.get_quote(symbol)
    live_price = float(quote["price"])

    has_bracket = bool(req.take_profit_price or req.stop_loss_price)

    if req.broker == "alpaca":
        alp_resp = alpaca_broker.submit_order(
            symbol=symbol,
            side=req.side,
            quantity=effective_qty,
            order_type=req.order_type,
            limit_price=req.limit_price,
            stop_price=req.stop_price,
            take_profit_price=req.take_profit_price,
            stop_loss_price=req.stop_loss_price,
        )
        alp_status = _map_alpaca_status(alp_resp.get("status") or "accepted")
        filled_px = float(alp_resp["filled_avg_price"]) if alp_resp.get("filled_avg_price") else None
        order = Order(
            symbol=symbol,
            name=meta.name,
            asset_class=meta.asset_class,
            market=meta.market,
            currency=meta.currency,
            side=req.side,
            order_type=req.order_type,
            quantity=effective_qty,
            limit_price=req.limit_price,
            stop_price=req.stop_price,
            take_profit_price=req.take_profit_price,
            stop_loss_price=req.stop_loss_price,
            leg_role="ENTRY" if has_bracket else None,
            filled_price=filled_px,
            status="OPEN" if alp_status == "FILLED" else alp_status,
            broker="alpaca",
            external_order_id=alp_resp.get("id"),
            estimated_total_usd=preview["estimated_total_usd"],
            notes=req.notes,
            filled_at=datetime.now(timezone.utc) if alp_status == "FILLED" else None,
        )
        db.add(order)
        db.commit()
        db.refresh(order)

        if has_bracket:
            oco_id = f"BRK-{order.id}"
            order.oco_group_id = oco_id
            for leg in alp_resp.get("legs") or []:
                leg_type = (leg.get("type") or "").upper()
                leg_role = "TAKE_PROFIT" if leg_type == "LIMIT" else "STOP_LOSS"
                db.add(
                    Order(
                        symbol=symbol,
                        name=meta.name,
                        asset_class=meta.asset_class,
                        market=meta.market,
                        currency=meta.currency,
                        side=(leg.get("side") or "SELL").upper(),
                        order_type=leg_type or ("LIMIT" if leg_role == "TAKE_PROFIT" else "STOP"),
                        quantity=float(leg.get("qty") or effective_qty),
                        limit_price=float(leg["limit_price"]) if leg.get("limit_price") else None,
                        stop_price=float(leg["stop_price"]) if leg.get("stop_price") else None,
                        parent_order_id=order.id,
                        leg_role=leg_role,
                        oco_group_id=oco_id,
                        status=_map_alpaca_status(leg.get("status") or "held"),
                        broker="alpaca",
                        external_order_id=leg.get("id"),
                        estimated_total_usd=0.0,
                        notes=f"{'Take-Profit' if leg_role == 'TAKE_PROFIT' else 'Stop-Loss'} leg for #{order.id}",
                    )
                )
            db.commit()
            db.refresh(order)

        if alp_status == "FILLED" and filled_px:
            _record_alpaca_fill(db, order, filled_px)
        return order

    # Paper trading execution
    order = Order(
        symbol=symbol,
        name=meta.name,
        asset_class=meta.asset_class,
        market=meta.market,
        currency=meta.currency,
        side=req.side,
        order_type=req.order_type,
        quantity=effective_qty,
        limit_price=req.limit_price,
        stop_price=req.stop_price,
        take_profit_price=req.take_profit_price,
        stop_loss_price=req.stop_loss_price,
        leg_role="ENTRY" if has_bracket else None,
        status="OPEN",
        broker="paper",
        estimated_total_usd=preview["estimated_total_usd"],
        notes=req.notes,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    if has_bracket:
        oco_id = f"BRK-{order.id}"
        order.oco_group_id = oco_id
        if req.take_profit_price is not None:
            db.add(
                Order(
                    symbol=symbol,
                    name=meta.name,
                    asset_class=meta.asset_class,
                    market=meta.market,
                    currency=meta.currency,
                    side="SELL",
                    order_type="LIMIT",
                    quantity=effective_qty,
                    limit_price=req.take_profit_price,
                    parent_order_id=order.id,
                    leg_role="TAKE_PROFIT",
                    oco_group_id=oco_id,
                    status="PENDING_PARENT",
                    broker="paper",
                    estimated_total_usd=round(req.take_profit_price * effective_qty * (1.0 / preview["fx_usd_hkd"] if meta.currency == "HKD" else 1.0), 2),
                    notes=f"Take-Profit leg for #{order.id}",
                )
            )
        if req.stop_loss_price is not None:
            db.add(
                Order(
                    symbol=symbol,
                    name=meta.name,
                    asset_class=meta.asset_class,
                    market=meta.market,
                    currency=meta.currency,
                    side="SELL",
                    order_type="STOP",
                    quantity=effective_qty,
                    stop_price=req.stop_loss_price,
                    parent_order_id=order.id,
                    leg_role="STOP_LOSS",
                    oco_group_id=oco_id,
                    status="PENDING_PARENT",
                    broker="paper",
                    estimated_total_usd=round(req.stop_loss_price * effective_qty * (1.0 / preview["fx_usd_hkd"] if meta.currency == "HKD" else 1.0), 2),
                    notes=f"Stop-Loss leg for #{order.id}",
                )
            )
        db.commit()
        db.refresh(order)

    fill_px = _check_fill_price(order, live_price)
    if fill_px is not None:
        _apply_paper_fill(db, order, fill_px)

    return order


def _check_fill_price(order: Order, live_price: float) -> float | None:
    """Return fill price if an order's trigger conditions are met at live_price, else None."""
    ot = order.order_type.upper()
    if ot == "MARKET":
        return live_price
    if ot == "LIMIT" and order.limit_price is not None:
        if (order.side == "BUY" and live_price <= order.limit_price) or (
            order.side == "SELL" and live_price >= order.limit_price
        ):
            return min(live_price, order.limit_price) if order.side == "BUY" else max(live_price, order.limit_price)
        return None
    if ot == "STOP" and order.stop_price is not None:
        if (order.side == "BUY" and live_price >= order.stop_price) or (
            order.side == "SELL" and live_price <= order.stop_price
        ):
            return live_price
        return None
    if ot == "STOP_LIMIT" and order.stop_price is not None and order.limit_price is not None:
        if order.side == "BUY" and order.stop_price <= live_price <= order.limit_price:
            return order.limit_price
        if order.side == "SELL" and order.limit_price <= live_price <= order.stop_price:
            return order.limit_price
        return None
    return None


def evaluate_open_orders(db: Session) -> int:
    """Check open paper LIMIT, STOP, and STOP_LIMIT orders (including armed bracket legs) and auto-fill triggered orders."""
    open_orders = (
        db.query(Order)
        .filter(Order.status == "OPEN", Order.broker == "paper")
        .order_by(Order.id.asc())
        .all()
    )
    filled_count = 0
    for order in open_orders:
        # Refresh and guard against OCO-cancelled siblings filled earlier in the same loop
        db.refresh(order)
        if order.status != "OPEN":
            continue
        q = market_data_service.get_quote(order.symbol)
        px = float(q["price"])
        fill_px = _check_fill_price(order, px)
        if fill_px is not None:
            try:
                _apply_paper_fill(db, order, fill_px)
                filled_count += 1
            except Exception:
                order.status = "REJECTED"
                if order.oco_group_id:
                    siblings = (
                        db.query(Order)
                        .filter(
                            Order.oco_group_id == order.oco_group_id,
                            Order.id != order.id,
                            Order.status.in_(["OPEN", "PENDING_PARENT"]),
                        )
                        .all()
                    )
                    for sib in siblings:
                        sib.status = "CANCELLED"
                db.commit()
    return filled_count


# Backwards-compatible alias
evaluate_open_limit_orders = evaluate_open_orders


def cancel_order(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if not order:
        raise ValueError(f"Order #{order_id} not found.")
    if order.status not in ("OPEN", "PENDING_PARENT"):
        raise ValueError(f"Order #{order_id} is already {order.status} and cannot be cancelled.")
    if order.broker == "alpaca" and order.external_order_id:
        alpaca_broker.cancel_order(order.external_order_id)
    order.status = "CANCELLED"

    # Cancelling an ENTRY bracket parent cancels its child TP/SL legs too
    if order.leg_role == "ENTRY":
        children = (
            db.query(Order)
            .filter(Order.parent_order_id == order.id, Order.status.in_(["OPEN", "PENDING_PARENT"]))
            .all()
        )
        for child in children:
            if child.broker == "alpaca" and child.external_order_id:
                alpaca_broker.cancel_order(child.external_order_id)
            child.status = "CANCELLED"

    db.commit()
    db.refresh(order)
    return order
