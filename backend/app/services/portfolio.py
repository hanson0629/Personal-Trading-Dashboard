from __future__ import annotations

import bisect
import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    AccountBalance,
    AppSetting,
    Holding,
    Order,
    PortfolioSnapshot,
    Transaction,
    WatchlistItem,
)
from app.services.alpaca_broker import alpaca_broker
from app.services.market_data import (
    infer_instrument_meta,
    market_data_service,
    normalize_symbol,
)


def get_app_setting(db: Session, key: str, default: str) -> str:
    row = db.get(AppSetting, key)
    return row.value if row is not None else default


def set_app_setting(db: Session, key: str, value: str) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    db.commit()


def ensure_account_balances(db: Session) -> tuple[AccountBalance, AccountBalance]:
    usd = db.get(AccountBalance, "USD")
    if usd is None:
        usd = AccountBalance(currency="USD", cash_balance=24500.0, initial_capital=100000.0)
        db.add(usd)
    hkd = db.get(AccountBalance, "HKD")
    if hkd is None:
        hkd = AccountBalance(currency="HKD", cash_balance=38500.0, initial_capital=38500.0)
        db.add(hkd)
    db.commit()
    return usd, hkd


def seed_initial_data_if_needed(db: Session) -> None:
    """Seed a realistic multi-market paper portfolio (US + HK + Crypto) on first launch."""
    initialized = db.get(AppSetting, "initialized_v1")
    if initialized is not None:
        return

    ensure_account_balances(db)
    settings = get_settings()
    set_app_setting(db, "base_currency", settings.default_base_currency)
    set_app_setting(db, "risk_profile", settings.risk_profile)
    set_app_setting(db, "llm_provider", settings.llm_provider)
    set_app_setting(db, "enforce_hkex_board_lot", "false")

    # Curated starter paper portfolio showcasing US stocks/ETFs, HKEX equities, and Crypto
    starter_holdings = [
        ("NVDA", 120.0, 118.40, "2025-07-14", "Core AI compute position"),
        ("MSFT", 32.0, 412.50, "2025-05-20", "Enterprise cloud & AI compounder"),
        ("VOO", 26.0, 508.20, "2025-03-10", "Core US S&P 500 index anchor"),
        ("AMD", 65.0, 156.80, "2025-08-05", "Data center challenger (under review)"),
        ("0700.HK", 300.0, 382.50, "2025-06-18", "HK tech leader + strong buyback yield"),
        ("1211.HK", 500.0, 248.00, "2025-07-28", "Global EV & battery scale leader"),
        ("9999.HK", 200.0, 158.40, "2025-09-12", "Gaming name showing relative weakness"),
        ("BTC-USD", 0.18, 76500.0, "2025-06-01", "Digital macro store of value"),
        ("SOL-USD", 42.0, 174.00, "2025-08-22", "High-beta L1 ecosystem growth"),
    ]

    fx = market_data_service.get_usd_hkd_rate()
    now = datetime.now(timezone.utc)
    for sym, qty, cost, pdate, notes in starter_holdings:
        meta = infer_instrument_meta(sym)
        buy_qty = qty + 25.0 if meta.symbol == "NVDA" else qty
        db.add(
            Holding(
                symbol=meta.symbol,
                name=meta.name,
                asset_class=meta.asset_class,
                market=meta.market,
                currency=meta.currency,
                quantity=qty,
                avg_cost=cost,
                purchase_date=pdate,
                sector=meta.sector,
                source="paper",
                notes=notes,
            )
        )
        db.add(
            Transaction(
                symbol=meta.symbol,
                asset_class=meta.asset_class,
                market=meta.market,
                currency=meta.currency,
                side="BUY",
                quantity=buy_qty,
                price=cost,
                fees=0.0,
                fx_rate_to_usd=1.0 / fx if meta.currency == "HKD" else 1.0,
                realized_pnl_usd=None,
                order_type="MARKET",
                broker="paper",
                notes=f"Starter paper position ({notes})",
                executed_at=datetime.fromisoformat(f"{pdate}T14:30:00+00:00"),
            )
        )

    # One closed winning partial trim so realized P&L is non-zero & meaningful
    db.add(
        Transaction(
            symbol="NVDA",
            asset_class="us_equity",
            market="US",
            currency="USD",
            side="SELL",
            quantity=25.0,
            price=138.60,
            fees=0.0,
            fx_rate_to_usd=1.0,
            realized_pnl_usd=round((138.60 - 118.40) * 25.0, 2),
            order_type="MARKET",
            broker="paper",
            notes="Trimmed partial NVDA strength into earnings run-up",
            executed_at=now - timedelta(days=14),
        )
    )

    starter_watchlist = ["AVGO", "TSM", "META", "1810.HK", "3690.HK", "9988.HK", "LINK-USD", "AAVE-USD"]
    for sym in starter_watchlist:
        meta = infer_instrument_meta(sym)
        db.add(
            WatchlistItem(
                symbol=meta.symbol,
                name=meta.name,
                asset_class=meta.asset_class,
                market=meta.market,
                currency=meta.currency,
                notes="Watching for breakout entry",
            )
        )

    db.add(AppSetting(key="initialized_v1", value="true"))
    db.commit()


def get_portfolio_summary(db: Session, force_tick: bool = False) -> dict[str, Any]:
    usd_bal, hkd_bal = ensure_account_balances(db)
    fx = market_data_service.get_usd_hkd_rate()
    base_currency = get_app_setting(db, "base_currency", "USD")

    holdings_rows = db.query(Holding).order_by(Holding.symbol.asc()).all()
    symbols = [h.symbol for h in holdings_rows]
    quotes = market_data_service.get_quotes(symbols, force_tick=force_tick)

    # Realized P&L from SELL transactions
    sell_txs = db.query(Transaction).filter(Transaction.realized_pnl_usd.isnot(None)).all()
    realized_pnl_usd = sum(float(t.realized_pnl_usd or 0.0) for t in sell_txs)

    total_cash_usd = usd_bal.cash_balance + (hkd_bal.cash_balance / fx)
    invested_value_usd = 0.0
    cost_basis_usd = 0.0
    day_pnl_usd = 0.0
    enriched: list[dict[str, Any]] = []
    sources_seen: set[str] = set()

    for h in holdings_rows:
        q = quotes.get(h.symbol) or market_data_service.get_quote(h.symbol)
        price = float(q["price"])
        prev_close = float(q["prev_close"])
        sources_seen.add(q.get("data_source", "simulated"))

        mv_native = h.quantity * price
        cb_native = h.quantity * h.avg_cost
        pnl_native = mv_native - cb_native
        pnl_pct = ((price / h.avg_cost) - 1.0) * 100.0 if h.avg_cost > 0 else 0.0

        rate_to_usd = (1.0 / fx) if h.currency == "HKD" else 1.0
        mv_usd = mv_native * rate_to_usd
        cb_usd = cb_native * rate_to_usd
        pnl_usd = pnl_native * rate_to_usd
        h_day_usd = h.quantity * (price - prev_close) * rate_to_usd
        h_day_pct = ((price / prev_close) - 1.0) * 100.0 if prev_close > 0 else 0.0

        invested_value_usd += mv_usd
        cost_basis_usd += cb_usd
        day_pnl_usd += h_day_usd

        enriched.append(
            {
                "id": h.id,
                "symbol": h.symbol,
                "name": h.name,
                "asset_class": h.asset_class,
                "market": h.market,
                "currency": h.currency,
                "quantity": round(h.quantity, 6),
                "avg_cost": round(h.avg_cost, 4),
                "current_price": price,
                "prev_close": prev_close,
                "market_value_native": round(mv_native, 2),
                "cost_basis_native": round(cb_native, 2),
                "market_value_usd": round(mv_usd, 2),
                "cost_basis_usd": round(cb_usd, 2),
                "unrealized_pnl_native": round(pnl_native, 2),
                "unrealized_pnl_usd": round(pnl_usd, 2),
                "unrealized_pnl_pct": round(pnl_pct, 2),
                "day_change_usd": round(h_day_usd, 2),
                "day_change_pct": round(h_day_pct, 2),
                "weight_pct": 0.0,
                "purchase_date": h.purchase_date,
                "sector": h.sector,
                "source": h.source,
                "notes": h.notes,
                "tv_symbol": q["tv_symbol"],
                "data_source": q["data_source"],
            }
        )

    total_equity_usd = invested_value_usd + total_cash_usd
    for item in enriched:
        item["weight_pct"] = round((item["market_value_usd"] / total_equity_usd) * 100.0, 2) if total_equity_usd > 0 else 0.0
    enriched.sort(key=lambda x: x["market_value_usd"], reverse=True)

    unrealized_pnl_usd = invested_value_usd - cost_basis_usd
    unrealized_pnl_pct = (unrealized_pnl_usd / cost_basis_usd * 100.0) if cost_basis_usd > 0 else 0.0
    total_pnl_usd = unrealized_pnl_usd + realized_pnl_usd
    total_pnl_pct = (total_pnl_usd / cost_basis_usd * 100.0) if cost_basis_usd > 0 else 0.0
    prev_equity = total_equity_usd - day_pnl_usd
    day_pnl_pct = (day_pnl_usd / prev_equity * 100.0) if prev_equity > 0 else 0.0

    winners = sum(1 for x in enriched if x["unrealized_pnl_usd"] >= 0)
    win_rate = round((winners / len(enriched)) * 100.0, 1) if enriched else 0.0

    best = max(enriched, key=lambda x: x["unrealized_pnl_pct"]) if enriched else None
    worst = min(enriched, key=lambda x: x["unrealized_pnl_pct"]) if enriched else None

    # Allocation by market + cash
    market_totals = {"US": 0.0, "HK": 0.0, "CRYPTO": 0.0, "CASH": total_cash_usd}
    sector_totals: dict[str, float] = {}
    for item in enriched:
        market_totals[item["market"]] = market_totals.get(item["market"], 0.0) + item["market_value_usd"]
        sector_totals[item["sector"]] = sector_totals.get(item["sector"], 0.0) + item["market_value_usd"]

    market_labels = {"US": "US Equities & ETFs", "HK": "Hong Kong Equities", "CRYPTO": "Cryptocurrencies", "CASH": "Cash (USD + HKD)"}
    alloc_market = [
        {
            "label": market_labels[k],
            "key": k,
            "value_usd": round(v, 2),
            "weight_pct": round((v / total_equity_usd) * 100.0, 1) if total_equity_usd > 0 else 0.0,
        }
        for k, v in market_totals.items()
        if v > 0.01
    ]

    alloc_sector = sorted(
        [
            {
                "label": k,
                "key": k.lower().replace(" ", "_"),
                "value_usd": round(v, 2),
                "weight_pct": round((v / invested_value_usd) * 100.0, 1) if invested_value_usd > 0 else 0.0,
            }
            for k, v in sector_totals.items()
        ],
        key=lambda x: x["value_usd"],
        reverse=True,
    )

    feed_label = "live" if any(s in {"alpaca", "finnhub", "yfinance", "coinbase"} for s in sources_seen) else "simulated"
    if "alpaca" in sources_seen:
        feed_label = "alpaca"
    elif "finnhub" in sources_seen:
        feed_label = "finnhub"
    elif "yfinance" in sources_seen:
        feed_label = "yfinance"
    elif "coinbase" in sources_seen:
        feed_label = "coinbase"

    return {
        "base_currency": base_currency,
        "fx_usd_hkd": fx,
        "total_equity_usd": round(total_equity_usd, 2),
        "invested_value_usd": round(invested_value_usd, 2),
        "cash_usd": round(usd_bal.cash_balance, 2),
        "cash_hkd": round(hkd_bal.cash_balance, 2),
        "total_cash_usd": round(total_cash_usd, 2),
        "cost_basis_usd": round(cost_basis_usd, 2),
        "unrealized_pnl_usd": round(unrealized_pnl_usd, 2),
        "unrealized_pnl_pct": round(unrealized_pnl_pct, 2),
        "realized_pnl_usd": round(realized_pnl_usd, 2),
        "total_pnl_usd": round(total_pnl_usd, 2),
        "total_pnl_pct": round(total_pnl_pct, 2),
        "day_pnl_usd": round(day_pnl_usd, 2),
        "day_pnl_pct": round(day_pnl_pct, 2),
        "holdings_count": len(enriched),
        "win_rate_pct": win_rate,
        "best_performer": {"symbol": best["symbol"], "pnl_pct": best["unrealized_pnl_pct"], "pnl_usd": best["unrealized_pnl_usd"]} if best else None,
        "worst_performer": {"symbol": worst["symbol"], "pnl_pct": worst["unrealized_pnl_pct"], "pnl_usd": worst["unrealized_pnl_usd"]} if worst else None,
        "allocation_by_market": alloc_market,
        "allocation_by_sector": alloc_sector[:8],
        "holdings": enriched,
        "data_source": feed_label,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def record_cash_transaction(
    db: Session,
    currency: str,
    mode: str,
    amount: float,
    previous_balance: float,
) -> Transaction | None:
    """Record a cash deposit/withdrawal/adjustment delta as a Transaction for accurate TWR replay."""
    ccy = currency.upper()
    if mode == "set":
        delta = round(amount - previous_balance, 2)
    elif mode == "deposit":
        delta = round(amount, 2)
    elif mode == "withdraw":
        delta = -round(amount, 2)
    else:
        return None

    if abs(delta) < 1e-6:
        return None

    side = "DEPOSIT" if delta > 0 else "WITHDRAW"
    tx = Transaction(
        symbol=ccy,
        asset_class="cash",
        market="HK" if ccy == "HKD" else "US",
        currency=ccy,
        side=side,
        quantity=abs(delta),
        price=1.0,
        fees=0.0,
        fx_rate_to_usd=round(market_data_service.fx_rate_to_usd(ccy), 6),
        realized_pnl_usd=None,
        order_type="CASH",
        broker="paper",
        notes=f"Cash {mode} ({ccy})",
        executed_at=datetime.now(timezone.utc),
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return tx


def _price_on_date(sorted_dates: list[str], closes: list[float], target_date: str) -> float:
    """Return the latest close price on or before target_date using bisect_right (falls back to earliest)."""
    if not sorted_dates or not closes:
        return 0.0
    idx = bisect.bisect_right(sorted_dates, target_date) - 1
    if idx < 0:
        return closes[0]
    return closes[min(idx, len(closes) - 1)]


def _tx_date_str(tx: Transaction) -> str:
    dt = tx.executed_at
    if dt is None:
        return datetime.now(timezone.utc).date().isoformat()
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    return dt.date().isoformat()


def rebuild_portfolio_snapshots(
    db: Session,
    days: int = 180,
    preserve_live: bool = True,
) -> list[PortfolioSnapshot]:
    """
    Reconstruct daily PortfolioSnapshot rows using backward-anchored transaction replay
    and calendar-date-aligned prices across US, HKEX, and Crypto, computing daily
    Time-Weighted Return (TWR) net of external cash flows.
    """
    summary = get_portfolio_summary(db)
    fx = summary["fx_usd_hkd"]

    target_days = max(days, 180)
    spy_df, _ = market_data_service.get_history_df("SPY", days=target_days)
    dates = [str(d) for d in spy_df["Date"].tolist()]
    spy_closes = [float(c) for c in spy_df["Close"].astype(float).tolist()]

    if not dates:
        return []

    n = len(dates)
    start_date = dates[0]
    end_date = dates[-1]

    txs = db.query(Transaction).order_by(Transaction.executed_at.desc(), Transaction.id.desc()).all()
    holdings_rows = db.query(Holding).all()

    # Collect all symbols involved (current holdings + historical transactions excluding CASH)
    all_symbols: set[str] = {h.symbol for h in holdings_rows}
    symbol_currency: dict[str, str] = {h.symbol: h.currency for h in holdings_rows}
    for tx in txs:
        if tx.side in ("BUY", "SELL") and tx.asset_class != "cash":
            all_symbols.add(tx.symbol)
            symbol_currency.setdefault(tx.symbol, tx.currency)

    # Preload date-aligned historical close series for every symbol involved
    price_series: dict[str, tuple[list[str], list[float]]] = {}
    live_prices: dict[str, float] = {h["symbol"]: float(h["current_price"]) for h in summary["holdings"]}
    for sym in all_symbols:
        df, _ = market_data_service.get_history_df(sym, days=max(target_days + 30, 260))
        if not df.empty:
            s_dates = [str(d) for d in df["Date"].tolist()]
            s_closes = [float(c) for c in df["Close"].astype(float).tolist()]
            price_series[sym] = (s_dates, s_closes)
        if sym not in live_prices:
            q = market_data_service.get_quote(sym)
            live_prices[sym] = float(q["price"])

    # Determine holdings lacking any BUY transaction inside our ledger so manual/CSV imports
    # added during the window act as in-kind deposits rather than fake TWR spikes.
    syms_with_buy_tx = {tx.symbol for tx in txs if tx.side == "BUY" and tx.asset_class != "cash"}
    synthetic_events: list[dict[str, Any]] = []
    for h in holdings_rows:
        if h.source in ("manual", "csv", "alpaca") and h.symbol not in syms_with_buy_tx:
            pdate = (h.purchase_date or "").strip()[:10]
            if pdate and start_date < pdate <= end_date:
                synthetic_events.append(
                    {
                        "date": pdate,
                        "symbol": h.symbol,
                        "quantity": float(h.quantity),
                        "avg_cost": float(h.avg_cost),
                        "currency": h.currency,
                    }
                )

    # Group real transactions and synthetic events by calendar date
    tx_by_date: dict[str, list[Transaction]] = {}
    for tx in txs:
        d_str = _tx_date_str(tx)
        tx_by_date.setdefault(d_str, []).append(tx)

    syn_by_date: dict[str, list[dict[str, Any]]] = {}
    for ev in synthetic_events:
        syn_by_date.setdefault(ev["date"], []).append(ev)

    # Current state at dates[-1] (exact match with get_portfolio_summary)
    qty_map: dict[str, float] = {h.symbol: float(h.quantity) for h in holdings_rows}
    cb_native_map: dict[str, float] = {h.symbol: float(h.quantity) * float(h.avg_cost) for h in holdings_rows}
    cash_usd = float(summary["total_cash_usd"])
    realized_pnl_usd = float(summary["realized_pnl_usd"])

    # Arrays storing end-of-day state for each index i in [0..n-1]
    daily_invested = [0.0] * n
    daily_cash = [0.0] * n
    daily_cost_basis = [0.0] * n
    daily_unrealized = [0.0] * n
    daily_realized = [0.0] * n
    daily_equity = [0.0] * n
    daily_net_cf = [0.0] * n

    def _compute_day_totals(day_idx: int) -> tuple[float, float]:
        d_str = dates[day_idx]
        inv_usd = 0.0
        cb_usd = 0.0
        for sym, qty in qty_map.items():
            if qty <= 1e-8:
                continue
            ccy = symbol_currency.get(sym, "USD")
            rate = (1.0 / fx) if ccy == "HKD" else 1.0
            if day_idx == n - 1:
                px = live_prices.get(sym, 0.0)
            elif sym in price_series:
                s_dates, s_closes = price_series[sym]
                px = _price_on_date(s_dates, s_closes, d_str)
            else:
                px = live_prices.get(sym, 0.0)
            inv_usd += qty * px * rate
            cb_usd += max(0.0, cb_native_map.get(sym, 0.0)) * rate
        return inv_usd, cb_usd

    def _undo_tx(tx: Transaction, bucket_idx: int) -> None:
        nonlocal cash_usd, realized_pnl_usd
        rate = float(tx.fx_rate_to_usd) if tx.fx_rate_to_usd and tx.fx_rate_to_usd > 0 else ((1.0 / fx) if tx.currency == "HKD" else 1.0)
        if tx.side == "BUY" and tx.asset_class != "cash":
            sym = tx.symbol
            qty_map[sym] = max(0.0, qty_map.get(sym, 0.0) - float(tx.quantity))
            cb_native_map[sym] = max(0.0, cb_native_map.get(sym, 0.0) - float(tx.quantity) * float(tx.price))
            if tx.broker in ("paper", "alpaca"):
                cash_usd += (float(tx.quantity) * float(tx.price) + float(tx.fees or 0.0)) * rate
        elif tx.side == "SELL" and tx.asset_class != "cash":
            sym = tx.symbol
            tx_qty = max(float(tx.quantity), 1e-9)
            if tx.realized_pnl_usd is not None:
                pnl_native = float(tx.realized_pnl_usd) / max(rate, 1e-6)
                unit_cost = max(0.0, float(tx.price) - (pnl_native + float(tx.fees or 0.0)) / tx_qty)
            else:
                unit_cost = float(tx.price)
            qty_map[sym] = qty_map.get(sym, 0.0) + float(tx.quantity)
            cb_native_map[sym] = cb_native_map.get(sym, 0.0) + unit_cost * float(tx.quantity)
            proceeds_usd = max(0.0, float(tx.quantity) * float(tx.price) - float(tx.fees or 0.0)) * rate
            cash_usd = max(0.0, cash_usd - proceeds_usd)
            realized_pnl_usd -= float(tx.realized_pnl_usd or 0.0)
        elif tx.side == "DEPOSIT":
            amt_usd = float(tx.quantity) * rate
            cash_usd = max(0.0, cash_usd - amt_usd)
            daily_net_cf[bucket_idx] += amt_usd
        elif tx.side == "WITHDRAW":
            amt_usd = float(tx.quantity) * rate
            cash_usd += amt_usd
            daily_net_cf[bucket_idx] -= amt_usd

    def _undo_synthetic(ev: dict[str, Any], bucket_idx: int) -> None:
        sym = ev["symbol"]
        rate = (1.0 / fx) if ev["currency"] == "HKD" else 1.0
        cost_usd = ev["quantity"] * ev["avg_cost"] * rate
        qty_map[sym] = max(0.0, qty_map.get(sym, 0.0) - ev["quantity"])
        cb_native_map[sym] = max(0.0, cb_native_map.get(sym, 0.0) - ev["quantity"] * ev["avg_cost"])
        daily_net_cf[bucket_idx] += cost_usd

    # Walk backward from i = n-1 down to 0
    # First handle any future-dated transactions (> end_date) defensively by ignoring/recording on last day
    all_tx_dates_desc = sorted(tx_by_date.keys(), reverse=True)
    all_syn_dates_desc = sorted(syn_by_date.keys(), reverse=True)

    for i in range(n - 1, -1, -1):
        inv_usd, cb_usd = _compute_day_totals(i)
        daily_invested[i] = inv_usd
        daily_cost_basis[i] = cb_usd
        daily_cash[i] = cash_usd
        daily_equity[i] = inv_usd + cash_usd
        daily_unrealized[i] = inv_usd - cb_usd
        daily_realized[i] = realized_pnl_usd

        if i == 0:
            break

        prev_d = dates[i - 1]
        curr_d = dates[i]
        # Undo transactions falling in (prev_d, curr_d] (plus anything > end_date when i == n - 1)
        for d_str in all_tx_dates_desc:
            in_bucket = (prev_d < d_str <= curr_d) or (i == n - 1 and d_str > curr_d)
            if in_bucket:
                for tx in tx_by_date[d_str]:
                    _undo_tx(tx, i)
        for d_str in all_syn_dates_desc:
            if prev_d < d_str <= curr_d:
                for ev in syn_by_date[d_str]:
                    _undo_synthetic(ev, i)

    # Fetch existing rows once to support preserve_live
    existing_rows = {
        r.date: r
        for r in db.query(PortfolioSnapshot).filter(PortfolioSnapshot.date >= start_date).all()
    }

    # Build final forward equity / net_cf series (honoring preserved historical live snapshots)
    final_eq = list(daily_equity)
    final_cf = list(daily_net_cf)
    if preserve_live:
        for i in range(n - 1):
            ex = existing_rows.get(dates[i])
            if ex is not None and ex.source == "live":
                final_eq[i] = float(ex.total_equity_usd)
                final_cf[i] = float(ex.net_cash_flow_usd)

    # Forward TWR & SPY index
    twr_idx = [100.0] * n
    spy_base = max(spy_closes[0], 1e-6)
    spy_idx = [(c / spy_base) * 100.0 for c in spy_closes]
    for i in range(1, n):
        prev_eq = final_eq[i - 1]
        if prev_eq > 1.0:
            daily_ret = max(-0.5, min(1.0, (final_eq[i] - final_cf[i]) / prev_eq - 1.0))
        else:
            daily_ret = 0.0
        twr_idx[i] = twr_idx[i - 1] * (1.0 + daily_ret)

    # Upsert snapshots
    persisted: list[PortfolioSnapshot] = []
    for i, d_str in enumerate(dates):
        ex = existing_rows.get(d_str)
        is_today = i == n - 1
        if ex is not None and not is_today and preserve_live and ex.source == "live":
            ex.twr_index = round(twr_idx[i], 4)
            ex.benchmark_spy_index = round(spy_idx[i], 4)
            persisted.append(ex)
            continue

        snap_source = "live" if is_today else "replayed"
        if ex is None:
            ex = PortfolioSnapshot(
                date=d_str,
                total_equity_usd=round(daily_equity[i], 2),
                invested_value_usd=round(daily_invested[i], 2),
                cash_usd=round(daily_cash[i], 2),
                cost_basis_usd=round(daily_cost_basis[i], 2),
                unrealized_pnl_usd=round(daily_unrealized[i], 2),
                realized_pnl_usd=round(daily_realized[i], 2),
                net_cash_flow_usd=round(daily_net_cf[i], 2),
                twr_index=round(twr_idx[i], 4),
                benchmark_spy_index=round(spy_idx[i], 4),
                source=snap_source,
            )
            db.add(ex)
        else:
            ex.total_equity_usd = round(daily_equity[i], 2)
            ex.invested_value_usd = round(daily_invested[i], 2)
            ex.cash_usd = round(daily_cash[i], 2)
            ex.cost_basis_usd = round(daily_cost_basis[i], 2)
            ex.unrealized_pnl_usd = round(daily_unrealized[i], 2)
            ex.realized_pnl_usd = round(daily_realized[i], 2)
            ex.net_cash_flow_usd = round(daily_net_cf[i], 2)
            ex.twr_index = round(twr_idx[i], 4)
            ex.benchmark_spy_index = round(spy_idx[i], 4)
            ex.source = snap_source
        persisted.append(ex)

    db.commit()
    return persisted


def capture_today_snapshot(db: Session) -> PortfolioSnapshot:
    """Capture or update today's live PortfolioSnapshot chained cleanly to the prior TWR index."""
    existing_count = db.query(PortfolioSnapshot).count()
    if existing_count == 0:
        snaps = rebuild_portfolio_snapshots(db, days=180, preserve_live=False)
        return snaps[-1]

    summary = get_portfolio_summary(db)
    spy_df, _ = market_data_service.get_history_df("SPY", days=10)
    today_str = str(spy_df["Date"].iloc[-1]) if not spy_df.empty else datetime.now(timezone.utc).date().isoformat()
    spy_close = float(spy_df["Close"].iloc[-1]) if not spy_df.empty else 100.0

    # Sum net external cash flows occurring after the previous snapshot date up through today
    prev_snap = (
        db.query(PortfolioSnapshot)
        .filter(PortfolioSnapshot.date < today_str)
        .order_by(PortfolioSnapshot.date.desc())
        .first()
    )
    earliest_snap = db.query(PortfolioSnapshot).order_by(PortfolioSnapshot.date.asc()).first()

    net_cf_today = 0.0
    if prev_snap is not None:
        cf_txs = db.query(Transaction).filter(Transaction.side.in_(["DEPOSIT", "WITHDRAW"])).all()
        for tx in cf_txs:
            d_str = _tx_date_str(tx)
            if d_str > prev_snap.date:
                rate = float(tx.fx_rate_to_usd or 1.0)
                amt_usd = float(tx.quantity) * rate
                net_cf_today += amt_usd if tx.side == "DEPOSIT" else -amt_usd

        # Include any manual/CSV holdings added today without BUY transactions
        syms_with_buy = {
            r[0]
            for r in db.query(Transaction.symbol)
            .filter(Transaction.side == "BUY", Transaction.asset_class != "cash")
            .distinct()
            .all()
        }
        fx = summary["fx_usd_hkd"]
        for h in db.query(Holding).filter(Holding.source.in_(["manual", "csv", "alpaca"])).all():
            if h.symbol not in syms_with_buy and (h.purchase_date or "")[:10] > prev_snap.date:
                rate = (1.0 / fx) if h.currency == "HKD" else 1.0
                net_cf_today += float(h.quantity) * float(h.avg_cost) * rate

        prev_eq = float(prev_snap.total_equity_usd)
        if prev_eq > 1.0:
            daily_ret = max(-0.5, min(1.0, (summary["total_equity_usd"] - net_cf_today) / prev_eq - 1.0))
        else:
            daily_ret = 0.0
        twr_today = float(prev_snap.twr_index) * (1.0 + daily_ret)
    else:
        twr_today = 100.0

    # Anchor SPY index cleanly to earliest snapshot or prior snapshot
    if prev_snap is not None and not spy_df.empty:
        s_dates = [str(d) for d in spy_df["Date"].tolist()]
        s_closes = [float(c) for c in spy_df["Close"].astype(float).tolist()]
        prev_spy = _price_on_date(s_dates, s_closes, prev_snap.date)
        spy_index_today = float(prev_snap.benchmark_spy_index) * (spy_close / max(prev_spy, 1e-6))
    elif earliest_snap is not None:
        spy_index_today = float(earliest_snap.benchmark_spy_index)
    else:
        spy_index_today = 100.0

    snap = db.query(PortfolioSnapshot).filter(PortfolioSnapshot.date == today_str).first()
    if snap is None:
        snap = PortfolioSnapshot(
            date=today_str,
            total_equity_usd=round(summary["total_equity_usd"], 2),
            invested_value_usd=round(summary["invested_value_usd"], 2),
            cash_usd=round(summary["total_cash_usd"], 2),
            cost_basis_usd=round(summary["cost_basis_usd"], 2),
            unrealized_pnl_usd=round(summary["unrealized_pnl_usd"], 2),
            realized_pnl_usd=round(summary["realized_pnl_usd"], 2),
            net_cash_flow_usd=round(net_cf_today, 2),
            twr_index=round(twr_today, 4),
            benchmark_spy_index=round(spy_index_today, 4),
            source="live",
        )
        db.add(snap)
    else:
        snap.total_equity_usd = round(summary["total_equity_usd"], 2)
        snap.invested_value_usd = round(summary["invested_value_usd"], 2)
        snap.cash_usd = round(summary["total_cash_usd"], 2)
        snap.cost_basis_usd = round(summary["cost_basis_usd"], 2)
        snap.unrealized_pnl_usd = round(summary["unrealized_pnl_usd"], 2)
        snap.realized_pnl_usd = round(summary["realized_pnl_usd"], 2)
        snap.net_cash_flow_usd = round(net_cf_today, 2)
        snap.twr_index = round(twr_today, 4)
        snap.benchmark_spy_index = round(spy_index_today, 4)
        snap.source = "live"

    db.commit()
    db.refresh(snap)
    return snap


def compute_equity_curve(db: Session, days: int = 90, rebuild: bool = False) -> list[dict[str, Any]]:
    """
    Return portfolio equity curve backed by persisted daily PortfolioSnapshot rows
    reconstructed via transaction replay with Time-Weighted Return (TWR) vs. S&P 500 (SPY).
    """
    summary = get_portfolio_summary(db)
    spy_df, _ = market_data_service.get_history_df("SPY", days=max(days, 10))
    latest_spy_date = str(spy_df["Date"].iloc[-1]) if not spy_df.empty else datetime.now(timezone.utc).date().isoformat()

    rows = db.query(PortfolioSnapshot).order_by(PortfolioSnapshot.date.asc()).all()
    needs_rebuild = rebuild or len(rows) < min(days, 14)
    if not needs_rebuild and rows:
        last_row = rows[-1]
        if last_row.date != latest_spy_date or abs(float(last_row.total_equity_usd) - float(summary["total_equity_usd"])) > 1.0:
            needs_rebuild = True

    if needs_rebuild:
        rebuild_portfolio_snapshots(db, days=max(days, 180), preserve_live=not rebuild)
        rows = db.query(PortfolioSnapshot).order_by(PortfolioSnapshot.date.asc()).all()

    window = rows[-days:] if len(rows) > days else rows
    if not window:
        return []

    first = window[0]
    base_eq = max(float(first.total_equity_usd), 1.0)
    base_twr = max(float(first.twr_index), 1e-6)
    base_spy = max(float(first.benchmark_spy_index), 1e-6)

    points: list[dict[str, Any]] = []
    for r in window:
        twr_ret = ((float(r.twr_index) / base_twr) - 1.0) * 100.0
        bm_ratio = float(r.benchmark_spy_index) / base_spy
        bm_ret = (bm_ratio - 1.0) * 100.0
        points.append(
            {
                "date": r.date,
                "total_equity_usd": round(float(r.total_equity_usd), 2),
                "invested_value_usd": round(float(r.invested_value_usd), 2),
                "cash_usd": round(float(r.cash_usd), 2),
                "unrealized_pnl_usd": round(float(r.unrealized_pnl_usd), 2),
                "benchmark_value_usd": round(base_eq * bm_ratio, 2),
                "return_pct": round(twr_ret, 2),
                "benchmark_return_pct": round(bm_ret, 2),
                "cost_basis_usd": round(float(r.cost_basis_usd), 2),
                "realized_pnl_usd": round(float(r.realized_pnl_usd), 2),
                "net_cash_flow_usd": round(float(r.net_cash_flow_usd), 2),
                "twr_return_pct": round(twr_ret, 2),
                "snapshot_source": r.source,
            }
        )

    return points


def upsert_manual_holding(
    db: Session,
    symbol: str,
    quantity: float,
    avg_cost: float,
    purchase_date: str | None = None,
    name: str | None = None,
    market: str | None = None,
    asset_class: str | None = None,
    currency: str | None = None,
    sector: str | None = None,
    notes: str = "",
    source: str = "manual",
    capture_snapshot: bool = True,
) -> tuple[Holding, bool]:
    """Add or update a holding (returns (holding, created))."""
    norm = normalize_symbol(symbol)
    meta = infer_instrument_meta(norm)
    existing = db.query(Holding).filter(Holding.symbol == norm).first()
    pdate = purchase_date or datetime.now(timezone.utc).date().isoformat()

    if existing:
        existing.quantity = quantity
        existing.avg_cost = avg_cost
        if purchase_date:
            existing.purchase_date = purchase_date
        if sector:
            existing.sector = sector
        if notes:
            existing.notes = notes
        existing.source = source
        db.commit()
        db.refresh(existing)
        if capture_snapshot:
            try:
                capture_today_snapshot(db)
            except Exception:
                pass
        return existing, False

    row = Holding(
        symbol=norm,
        name=name or meta.name,
        asset_class=asset_class or meta.asset_class,
        market=(market or meta.market).upper(),
        currency=(currency or meta.currency).upper(),
        quantity=quantity,
        avg_cost=avg_cost,
        purchase_date=pdate,
        sector=sector or meta.sector,
        source=source,
        notes=notes,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    if capture_snapshot:
        try:
            capture_today_snapshot(db)
        except Exception:
            pass
    return row, True


def import_holdings_from_csv(db: Session, csv_text: str, replace_existing: bool = False) -> dict[str, Any]:
    """
    Flexible broker CSV importer supporting:
    - Generic template: symbol,quantity,avg_cost,purchase_date,currency,notes
    - IBKR / Robinhood / Futu / Moomoo / Alpaca exports via column alias matching
    """
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        return {"imported": 0, "updated": 0, "skipped": 0, "errors": ["CSV file is empty or missing headers."], "holdings_count": db.query(Holding).count()}

    def _pick(row: dict[str, Any], aliases: list[str]) -> str:
        lower_map = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        for alias in aliases:
            if alias in lower_map and lower_map[alias] != "":
                return lower_map[alias]
        return ""

    if replace_existing:
        db.query(Holding).delete()
        db.query(PortfolioSnapshot).delete()
        db.commit()

    imported = 0
    updated = 0
    skipped = 0
    errors: list[str] = []

    for idx, row in enumerate(reader, start=2):
        raw_sym = _pick(row, ["symbol", "ticker", "code", "stock code", "instrument", "asset"])
        raw_qty = _pick(row, ["quantity", "qty", "shares", "position", "units", "amount"])
        raw_cost = _pick(row, ["avg_cost", "average_cost", "cost_basis", "avg_price", "average cost", "cost price", "buy_price", "price"])
        raw_date = _pick(row, ["purchase_date", "date", "open_date", "acquired"])
        raw_curr = _pick(row, ["currency", "ccy"])
        raw_notes = _pick(row, ["notes", "comment", "memo"])

        if not raw_sym:
            skipped += 1
            continue

        try:
            qty = float(raw_qty.replace(",", "").replace("$", "").replace("HK$", ""))
            cost = float(raw_cost.replace(",", "").replace("$", "").replace("HK$", ""))
            if qty <= 0 or cost <= 0:
                raise ValueError("Quantity and average cost must be positive.")
        except Exception as exc:
            errors.append(f"Row {idx} ({raw_sym}): invalid quantity/cost ({exc})")
            skipped += 1
            continue

        _, created = upsert_manual_holding(
            db,
            symbol=raw_sym,
            quantity=qty,
            avg_cost=cost,
            purchase_date=raw_date or None,
            currency=raw_curr or None,
            notes=raw_notes or "Imported via CSV",
            source="csv",
            capture_snapshot=False,
        )
        if created:
            imported += 1
        else:
            updated += 1

    if imported or updated or replace_existing:
        try:
            capture_today_snapshot(db)
        except Exception:
            pass

    return {
        "imported": imported,
        "updated": updated,
        "skipped": skipped,
        "errors": errors[:15],
        "holdings_count": db.query(Holding).count(),
    }


def export_holdings_csv(db: Session) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["symbol", "name", "market", "currency", "quantity", "avg_cost", "purchase_date", "sector", "notes"])
    for h in db.query(Holding).order_by(Holding.symbol.asc()).all():
        writer.writerow([h.symbol, h.name, h.market, h.currency, h.quantity, h.avg_cost, h.purchase_date, h.sector, h.notes])
    return output.getvalue()


def sync_from_alpaca(db: Session) -> dict[str, Any]:
    """Pull live/paper Alpaca account cash + positions into the dashboard ledger."""
    if not alpaca_broker.is_configured():
        raise ValueError("Alpaca API credentials are not configured in .env")
    acct = alpaca_broker.get_account()
    if not acct:
        raise ValueError("Unable to reach Alpaca account API. Verify your API keys and mode (paper vs live).")

    usd_bal, _ = ensure_account_balances(db)
    usd_bal.cash_balance = float(acct.get("cash") or usd_bal.cash_balance)

    positions = alpaca_broker.get_positions()
    synced = 0
    for p in positions:
        if p["quantity"] > 0:
            upsert_manual_holding(
                db,
                symbol=p["symbol"],
                quantity=p["quantity"],
                avg_cost=p["avg_cost"],
                asset_class=p["asset_class"],
                source="alpaca",
                notes="Synced from Alpaca",
                capture_snapshot=False,
            )
            synced += 1
    db.commit()
    try:
        capture_today_snapshot(db)
    except Exception:
        pass
    return {"synced_positions": synced, "alpaca_cash_usd": usd_bal.cash_balance, "equity": float(acct.get("equity") or 0)}


def reset_portfolio(db: Session, mode: str = "demo", starting_cash_usd: float = 100000.0) -> dict[str, Any]:
    """Either clear to an empty cash portfolio ('empty') or restore the multi-market demo portfolio ('demo')."""
    db.query(Holding).delete()
    db.query(Transaction).delete()
    db.query(Order).delete()
    db.query(PortfolioSnapshot).delete()
    db.query(AccountBalance).delete()

    if mode == "empty":
        db.add(AccountBalance(currency="USD", cash_balance=starting_cash_usd, initial_capital=starting_cash_usd))
        db.add(AccountBalance(currency="HKD", cash_balance=0.0, initial_capital=0.0))
        db.commit()
        return {"mode": "empty", "cash_usd": starting_cash_usd, "holdings_count": 0}

    # Re-seed demo
    init_flag = db.get(AppSetting, "initialized_v1")
    if init_flag:
        db.delete(init_flag)
    db.query(WatchlistItem).delete()
    db.commit()
    seed_initial_data_if_needed(db)
    return {"mode": "demo", "holdings_count": db.query(Holding).count()}
