from __future__ import annotations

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
                quantity=qty,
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


def compute_equity_curve(db: Session, days: int = 90) -> list[dict[str, Any]]:
    """
    Reconstruct portfolio mark-to-market equity curve over trailing `days` using actual
    historical close prices of current holdings + cash, benchmarked against SPY.
    """
    summary = get_portfolio_summary(db)
    holdings = summary["holdings"]
    total_cash_usd = summary["total_cash_usd"]
    cost_basis_usd = summary["cost_basis_usd"]
    fx = summary["fx_usd_hkd"]

    spy_df, _ = market_data_service.get_history_df("SPY", days=days)
    dates = spy_df["Date"].tolist()
    spy_closes = spy_df["Close"].astype(float).tolist()

    if not holdings:
        base_eq = max(total_cash_usd, 1.0)
        return [
            {
                "date": dates[i],
                "total_equity_usd": round(total_cash_usd, 2),
                "invested_value_usd": 0.0,
                "cash_usd": round(total_cash_usd, 2),
                "unrealized_pnl_usd": 0.0,
                "benchmark_value_usd": round(base_eq * (spy_closes[i] / spy_closes[0]), 2),
                "return_pct": 0.0,
                "benchmark_return_pct": round(((spy_closes[i] / spy_closes[0]) - 1.0) * 100.0, 2),
            }
            for i in range(len(dates))
        ]

    # Map each holding's close prices aligned to SPY dates (last `len(dates)` bars)
    holding_series: list[tuple[dict[str, Any], list[float]]] = []
    for h in holdings:
        df, _ = market_data_service.get_history_df(h["symbol"], days=max(days + 10, 120))
        closes = df["Close"].astype(float).tail(len(dates)).tolist()
        if len(closes) < len(dates):
            pad = [closes[0]] * (len(dates) - len(closes))
            closes = pad + closes
        holding_series.append((h, closes))

    points: list[dict[str, Any]] = []
    start_equity = None
    start_spy = spy_closes[0] if spy_closes else 1.0

    for i, d in enumerate(dates):
        inv_usd = 0.0
        for h, closes in holding_series:
            rate = (1.0 / fx) if h["currency"] == "HKD" else 1.0
            px = h["current_price"] if i == len(dates) - 1 else closes[i]
            inv_usd += h["quantity"] * px * rate
        eq = inv_usd + total_cash_usd
        if start_equity is None:
            start_equity = max(eq, 1.0)
        bm_ratio = spy_closes[i] / max(start_spy, 1e-6)
        bm_val = start_equity * bm_ratio
        points.append(
            {
                "date": d,
                "total_equity_usd": round(eq, 2),
                "invested_value_usd": round(inv_usd, 2),
                "cash_usd": round(total_cash_usd, 2),
                "unrealized_pnl_usd": round(inv_usd - cost_basis_usd, 2),
                "benchmark_value_usd": round(bm_val, 2),
                "return_pct": round(((eq / start_equity) - 1.0) * 100.0, 2),
                "benchmark_return_pct": round((bm_ratio - 1.0) * 100.0, 2),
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
        )
        if created:
            imported += 1
        else:
            updated += 1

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
            )
            synced += 1
    db.commit()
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
