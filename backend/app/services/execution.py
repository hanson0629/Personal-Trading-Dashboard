from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import Holding, Order, Transaction
from app.schemas import OrderRequest
from app.services.alpaca_broker import alpaca_broker
from app.services.market_data import infer_instrument_meta, market_data_service, normalize_symbol
from app.services.portfolio import ensure_account_balances, get_app_setting, get_portfolio_summary
from app.services.quant_models import analyze_asset


def _estimate_fee_native(market: str, notional_native: float) -> float:
    """Realistic brokerage/exchange fee estimate: 0% US equities, ~0.12% HK stamp/levy, ~0.10% Crypto."""
    if market == "HK":
        return round(max(15.0, notional_native * 0.0012), 2)
    if market == "CRYPTO":
        return round(notional_native * 0.001, 2)
    return 0.0


def preview_order(db: Session, req: OrderRequest) -> dict[str, Any]:
    symbol = normalize_symbol(req.symbol)
    meta = infer_instrument_meta(symbol)
    quote = market_data_service.get_quote(symbol)
    fx = market_data_service.get_usd_hkd_rate()
    summary = get_portfolio_summary(db)

    ref_price = float(req.limit_price) if (req.order_type == "LIMIT" and req.limit_price) else float(quote["price"])
    notional_native = ref_price * req.quantity
    fees_native = _estimate_fee_native(meta.market, notional_native)
    total_native = notional_native + fees_native if req.side == "BUY" else max(0.0, notional_native - fees_native)

    rate_to_usd = (1.0 / fx) if meta.currency == "HKD" else 1.0
    total_usd = total_native * rate_to_usd

    holding = db.query(Holding).filter(Holding.symbol == symbol).first()
    avail_shares = float(holding.quantity) if holding else 0.0
    avail_cash_usd = summary["total_cash_usd"]

    warnings: list[str] = []
    can_execute = True

    if req.order_type == "LIMIT" and not req.limit_price:
        can_execute = False
        warnings.append("Limit orders require a valid limit price.")

    if req.broker == "alpaca":
        if not alpaca_broker.is_configured():
            can_execute = False
            warnings.append("Alpaca API credentials are not set in .env. Switch to Paper mode or configure Alpaca in Settings.")
        elif meta.market == "HK":
            can_execute = False
            warnings.append("Alpaca only supports US equities and Crypto. Use Paper mode for Hong Kong (.HK) orders.")

    if req.side == "BUY":
        if req.broker == "paper" and total_usd > avail_cash_usd + 1e-6:
            can_execute = False
            warnings.append(
                f"Insufficient buying power: need ${total_usd:,.2f} USD equivalent, available ${avail_cash_usd:,.2f}."
            )
    else:
        if req.broker == "paper" and req.quantity > avail_shares + 1e-6:
            can_execute = False
            warnings.append(f"Insufficient shares to sell: requested {req.quantity}, held {avail_shares}.")

    if meta.market == "HK" and meta.board_lot > 1 and (req.quantity % meta.board_lot != 0):
        warnings.append(
            f"HKEX board lot note: {symbol} standard lot is {meta.board_lot} shares (paper ledger allows odd lots)."
        )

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
        "quantity": req.quantity,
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
    }


def _apply_paper_fill(
    db: Session,
    order: Order,
    fill_price: float,
) -> Transaction:
    """Apply a filled paper order to cash balances, holdings (weighted avg cost), and transaction history."""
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
    db.refresh(order)
    return tx


def execute_order(db: Session, req: OrderRequest) -> Order:
    preview = preview_order(db, req)
    if not preview["can_execute"]:
        raise ValueError("; ".join(preview["warnings"]) or "Order validation failed.")

    symbol = preview["symbol"]
    meta = infer_instrument_meta(symbol)
    quote = market_data_service.get_quote(symbol)
    live_price = float(quote["price"])

    if req.broker == "alpaca":
        alp_resp = alpaca_broker.submit_order(
            symbol=symbol,
            side=req.side,
            quantity=req.quantity,
            order_type=req.order_type,
            limit_price=req.limit_price,
        )
        alp_status = (alp_resp.get("status") or "accepted").upper()
        filled_px = float(alp_resp["filled_avg_price"]) if alp_resp.get("filled_avg_price") else None
        order = Order(
            symbol=symbol,
            name=meta.name,
            asset_class=meta.asset_class,
            market=meta.market,
            currency=meta.currency,
            side=req.side,
            order_type=req.order_type,
            quantity=req.quantity,
            limit_price=req.limit_price,
            filled_price=filled_px,
            status="FILLED" if alp_status == "FILLED" else "OPEN",
            broker="alpaca",
            external_order_id=alp_resp.get("id"),
            estimated_total_usd=preview["estimated_total_usd"],
            notes=req.notes,
            filled_at=datetime.now(timezone.utc) if alp_status == "FILLED" else None,
        )
        db.add(order)
        db.commit()
        db.refresh(order)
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
        quantity=req.quantity,
        limit_price=req.limit_price,
        status="OPEN",
        broker="paper",
        estimated_total_usd=preview["estimated_total_usd"],
        notes=req.notes,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    should_fill_now = (
        req.order_type == "MARKET"
        or (req.side == "BUY" and req.limit_price is not None and live_price <= req.limit_price)
        or (req.side == "SELL" and req.limit_price is not None and live_price >= req.limit_price)
    )
    if should_fill_now:
        fill_px = live_price if req.order_type == "MARKET" else min(live_price, req.limit_price) if req.side == "BUY" else max(live_price, req.limit_price)
        _apply_paper_fill(db, order, fill_px)

    return order


def evaluate_open_limit_orders(db: Session) -> int:
    """Check open paper LIMIT orders against latest prices and auto-fill any crossed limits."""
    open_orders = db.query(Order).filter(Order.status == "OPEN", Order.broker == "paper").all()
    filled_count = 0
    for order in open_orders:
        if order.limit_price is None:
            continue
        q = market_data_service.get_quote(order.symbol)
        px = float(q["price"])
        crossed = (order.side == "BUY" and px <= order.limit_price) or (order.side == "SELL" and px >= order.limit_price)
        if crossed:
            try:
                _apply_paper_fill(db, order, order.limit_price)
                filled_count += 1
            except Exception:
                order.status = "REJECTED"
                db.commit()
    return filled_count


def cancel_order(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if not order:
        raise ValueError(f"Order #{order_id} not found.")
    if order.status != "OPEN":
        raise ValueError(f"Order #{order_id} is already {order.status} and cannot be cancelled.")
    if order.broker == "alpaca" and order.external_order_id:
        alpaca_broker.cancel_order(order.external_order_id)
    order.status = "CANCELLED"
    db.commit()
    db.refresh(order)
    return order
