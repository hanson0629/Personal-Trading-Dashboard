from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///./test_trading_dashboard.db"
os.environ["ENABLE_LIVE_UPSTREAM"] = "false"

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import pytest
from fastapi.testclient import TestClient

from app.config import reload_settings
from app.database import Base, engine
from app.main import app
from app.services.market_data import normalize_symbol


@pytest.fixture(scope="module")
def client():
    reload_settings()
    db_file = BACKEND_ROOT / "test_trading_dashboard.db"
    if db_file.exists():
        db_file.unlink()
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    if db_file.exists():
        db_file.unlink()


def test_symbol_normalization():
    assert normalize_symbol("700.hk") == "0700.HK"
    assert normalize_symbol("00700.HK") == "0700.HK"
    assert normalize_symbol("HKEX:9988") == "9988.HK"
    assert normalize_symbol("1211") == "1211.HK"
    assert normalize_symbol("btc") == "BTC-USD"
    assert normalize_symbol("SOL/USD") == "SOL-USD"
    assert normalize_symbol("ETHUSDT") == "ETH-USD"
    assert normalize_symbol("nvda") == "NVDA"


def test_portfolio_summary_and_equity_curve(client: TestClient):
    res = client.get("/api/portfolio/summary")
    assert res.status_code == 200
    data = res.json()
    assert data["holdings_count"] >= 8
    assert data["total_equity_usd"] > 50000
    markets = {h["market"] for h in data["holdings"]}
    assert {"US", "HK", "CRYPTO"}.issubset(markets)

    curve = client.get("/api/portfolio/equity-curve?days=60")
    assert curve.status_code == 200
    pts = curve.json()
    assert len(pts) >= 40
    assert "total_equity_usd" in pts[-1]


def test_order_preview_and_paper_buy_sell_hk_and_us(client: TestClient):
    # Buy HK stock 1810.HK (Xiaomi)
    preview = client.post(
        "/api/orders/preview",
        json={"symbol": "1810.HK", "side": "BUY", "order_type": "MARKET", "quantity": 200, "broker": "paper"},
    )
    assert preview.status_code == 200
    pdata = preview.json()
    assert pdata["currency"] == "HKD"
    assert pdata["can_execute"] is True

    buy_res = client.post(
        "/api/orders",
        json={"symbol": "1810.HK", "side": "BUY", "order_type": "MARKET", "quantity": 200, "broker": "paper"},
    )
    assert buy_res.status_code == 200
    order = buy_res.json()
    assert order["status"] == "FILLED"
    assert order["market"] == "HK"

    # Partial sell of 1810.HK
    sell_res = client.post(
        "/api/orders",
        json={"symbol": "1810.HK", "side": "SELL", "order_type": "MARKET", "quantity": 100, "broker": "paper"},
    )
    assert sell_res.status_code == 200
    assert sell_res.json()["status"] == "FILLED"

    # Place far-below LIMIT order and cancel it
    lim_res = client.post(
        "/api/orders",
        json={"symbol": "NVDA", "side": "BUY", "order_type": "LIMIT", "quantity": 5, "limit_price": 50.0, "broker": "paper"},
    )
    assert lim_res.status_code == 200
    lim_order = lim_res.json()
    assert lim_order["status"] == "OPEN"

    cancel_res = client.post(f"/api/orders/{lim_order['id']}/cancel")
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"


def test_csv_import_and_export(client: TestClient):
    csv_body = "symbol,quantity,avg_cost,purchase_date,notes\nAAPL,15,210.50,2025-07-01,Test CSV import\n9618.HK,100,132.00,2025-07-10,HK CSV test\n"
    res = client.post("/api/portfolio/import-csv-text", json={"csv_text": csv_body, "replace_existing": False})
    assert res.status_code == 200
    body = res.json()
    assert body["imported"] + body["updated"] == 2
    assert len(body["errors"]) == 0

    exp = client.get("/api/portfolio/export-csv")
    assert exp.status_code == 200
    assert "AAPL" in exp.text
    assert "9618.HK" in exp.text


def test_quant_advisor_and_scanner_and_news(client: TestClient):
    adv = client.get("/api/advisor/portfolio")
    assert adv.status_code == 200
    adata = adv.json()
    assert len(adata["recommendations"]) >= 8
    assert adata["portfolio_risk"]["portfolio_beta"] > 0
    for rec in adata["recommendations"]:
        assert rec["action"] in {"STRONG BUY", "BUY MORE", "HOLD", "TRIM", "SELL"}
        assert len(rec["bullish_drivers"]) >= 1
        assert rec["risk"]["suggested_stop_loss"] < rec["current_price"]

    for mkt in ("ALL", "US", "HK", "CRYPTO"):
        scan = client.get(f"/api/scanner/opportunities?market={mkt}&limit=8")
        assert scan.status_code == 200
        sdata = scan.json()
        assert len(sdata["opportunities"]) >= 4
        if mkt != "ALL":
            assert all(o["market"] == mkt for o in sdata["opportunities"])

    news = client.get("/api/news/brief")
    assert news.status_code == 200
    ndata = news.json()
    assert len(ndata["articles"]) >= 8
    assert len(ndata["key_takeaways"]) >= 3
    assert ndata["market_pulse"]

    from app.services.news import _score_sentiment

    label, score, _ = _score_sentiment("NetEase Stocks Plunge 11.39% as Games Revenue Slips 1.7%")
    assert label == "BEARISH"
    assert score < 0


def test_provenance_coinbase_parser_and_news_punctuation():
    from app.services.market_data import MarketDataService, YF_SYMBOL_ALIASES
    from app.services.news import news_service

    assert YF_SYMBOL_ALIASES["SUI-USD"] == "SUI20947-USD"

    # Coinbase candles arrive newest-first: [ts, low, high, open, close, vol]
    base_ts = 1760000000
    raw = [[base_ts + i * 86400, 1.0, 1.5, 1.1, 1.3, 100.0] for i in range(34, -1, -1)]
    df = MarketDataService._parse_coinbase_candles(raw)
    assert df is not None
    assert len(df) == 35
    assert df["Date"].is_monotonic_increasing

    # Headlines ending with '?' should not get a trailing '.' appended in portfolio_impact_summary
    original_cache = news_service._cache
    try:
        news_service._cache = (
            1e12,
            [
                {
                    "id": "q1",
                    "title": "Why Has the Market Suddenly Turned So Bearish on Bitcoin?",
                    "condensed_summary": "Summary.",
                    "source": "Test",
                    "url": "https://example.com",
                    "published_at": "2026-12-20T00:00:00+00:00",
                    "symbols": ["BTC-USD"],
                    "market": "CRYPTO",
                    "sentiment": "BEARISH",
                    "sentiment_score": -0.4,
                    "impact_level": "HIGH",
                    "affects_portfolio": False,
                }
            ],
        )
        brief = news_service.get_news_brief(portfolio_symbols=["BTC-USD"])
        assert "Bitcoin?." not in brief["portfolio_impact_summary"]
        assert brief["portfolio_impact_summary"].endswith("Bitcoin?")
    finally:
        news_service._cache = original_cache


def test_scanner_excludes_simulated_when_live_present(monkeypatch):
    from app.services import scanner as scanner_mod

    def fake_analyze(symbol, risk_profile="balanced", include_ai_memo=False):
        is_sim = symbol == "SUI-USD"
        return {
            "symbol": symbol,
            "current_price": 100.0,
            "benchmark_symbol": "BTC-USD",
            "composite_score": 60.0 if is_sim else 20.0,
            "factors": {"trend": 40.0, "momentum": 40.0, "valuation_quality": 20.0, "risk_adjusted": 30.0, "position_sizing": 10.0},
            "technicals": {
                "rsi14": 58.0, "macd": 1.0, "macd_signal": 0.5, "macd_hist": 0.5,
                "ema20": 98.0, "ema50": 95.0, "ema200": 90.0, "adx14": 25.0,
                "atr14": 3.0, "atr_pct": 3.0, "bb_percent_b": 0.6, "rvol": 1.3,
                "return_1m_pct": 5.0, "return_3m_pct": 12.0, "return_6m_pct": 20.0,
                "relative_strength_3m_pct": 8.0, "position_in_52w_pct": 75.0,
            },
            "risk": {
                "annualized_volatility_pct": 40.0, "sharpe_ratio": 1.2, "sortino_ratio": 1.5,
                "beta": 1.1, "max_drawdown_pct": 18.0, "var_95_daily_pct": 4.0,
                "suggested_stop_loss": 94.0, "suggested_take_profit": 110.2,
                "risk_reward_ratio": 1.7, "kelly_target_weight_pct": 8.0,
            },
            "fundamentals": {},
            "bullish_drivers": ["Strong trend"],
            "bearish_risks": ["Volatility"],
            "data_source": "simulated" if is_sim else "yfinance",
        }

    def fake_quote(symbol, force_tick=False):
        return {"change_pct": 2.0}

    monkeypatch.setattr(scanner_mod, "analyze_asset", fake_analyze)
    monkeypatch.setattr(scanner_mod.market_data_service, "get_quote", fake_quote)

    filtered_res = scanner_mod.scan_bullish_opportunities(market_filter="CRYPTO", include_simulated=False)
    assert filtered_res["simulated_excluded"] == 1
    assert filtered_res["has_mixed_sources"] is False
    assert all(o["symbol"] != "SUI-USD" for o in filtered_res["opportunities"])

    mixed_res = scanner_mod.scan_bullish_opportunities(market_filter="CRYPTO", include_simulated=True)
    assert mixed_res["simulated_excluded"] == 0
    assert mixed_res["has_mixed_sources"] is True
    assert any(o["symbol"] == "SUI-USD" for o in mixed_res["opportunities"])


def test_legacy_schema_migration_idempotent(tmp_path):
    from sqlalchemy import create_engine, inspect, text
    from app.database import ensure_schema_migrations

    legacy_db = tmp_path / "legacy.db"
    eng = create_engine(f"sqlite:///{legacy_db}", connect_args={"check_same_thread": False})
    with eng.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY,
                    symbol VARCHAR(32) NOT NULL,
                    name VARCHAR(128) NOT NULL,
                    asset_class VARCHAR(32) NOT NULL,
                    market VARCHAR(16) NOT NULL,
                    currency VARCHAR(8) NOT NULL,
                    side VARCHAR(8) NOT NULL,
                    order_type VARCHAR(16) NOT NULL,
                    quantity FLOAT NOT NULL,
                    limit_price FLOAT,
                    filled_price FLOAT,
                    status VARCHAR(24) NOT NULL,
                    broker VARCHAR(24) NOT NULL,
                    external_order_id VARCHAR(128),
                    estimated_total_usd FLOAT NOT NULL,
                    notes TEXT NOT NULL,
                    created_at DATETIME NOT NULL,
                    filled_at DATETIME
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE portfolio_snapshots (
                    id INTEGER PRIMARY KEY,
                    date VARCHAR(16) NOT NULL UNIQUE,
                    total_equity_usd FLOAT NOT NULL,
                    invested_value_usd FLOAT NOT NULL,
                    cash_usd FLOAT NOT NULL,
                    cost_basis_usd FLOAT NOT NULL,
                    unrealized_pnl_usd FLOAT NOT NULL,
                    realized_pnl_usd FLOAT NOT NULL,
                    benchmark_spy_index FLOAT NOT NULL
                )
                """
            )
        )

    ensure_schema_migrations(eng)
    ensure_schema_migrations(eng)  # idempotent second call

    insp = inspect(eng)
    order_cols = {c["name"] for c in insp.get_columns("orders")}
    assert {"stop_price", "take_profit_price", "stop_loss_price", "parent_order_id", "leg_role", "oco_group_id"}.issubset(order_cols)
    order_idxs = {i["name"] for i in insp.get_indexes("orders")}
    assert {"ix_orders_parent_order_id", "ix_orders_oco_group_id"}.issubset(order_idxs)
    snap_cols = {c["name"] for c in insp.get_columns("portfolio_snapshots")}
    assert {"net_cash_flow_usd", "twr_index", "source"}.issubset(snap_cols)
    eng.dispose()


def test_portfolio_snapshots_and_twr_cash_flow(client: TestClient):
    cap = client.post("/api/portfolio/snapshots/capture?rebuild=true")
    assert cap.status_code == 200
    assert cap.json()["snapshots_count"] >= 15
    assert cap.json()["source"] == "live"

    curve_before = client.get("/api/portfolio/equity-curve?days=30").json()
    assert len(curve_before) >= 15
    eq_before = curve_before[-1]["total_equity_usd"]
    twr_before = curve_before[-1]["twr_return_pct"]

    # Deposit $20,000 USD cash — equity jumps, TWR stays virtually flat
    dep = client.post("/api/portfolio/cash", json={"currency": "USD", "amount": 20000.0, "mode": "deposit"})
    assert dep.status_code == 200

    txs = client.get("/api/portfolio/transactions?limit=10").json()
    assert any(t["side"] == "DEPOSIT" and abs(t["quantity"] - 20000.0) < 0.01 for t in txs)

    curve_after = client.get("/api/portfolio/equity-curve?days=30").json()
    eq_after = curve_after[-1]["total_equity_usd"]
    twr_after = curve_after[-1]["twr_return_pct"]
    assert eq_after >= eq_before + 19500.0
    assert abs(twr_after - twr_before) < 1.0

    snaps = client.get("/api/portfolio/snapshots?limit=10").json()
    assert len(snaps) >= 5
    assert snaps[-1]["source"] == "live"
    assert snaps[-1]["net_cash_flow_usd"] >= 20000.0


def test_bracket_oco_and_stop_orders_paper(client: TestClient, monkeypatch):
    from app.database import SessionLocal
    from app.models import Order
    from app.services import execution as exec_mod

    q_nvda = client.get("/api/market/quote/NVDA").json()
    ref_px = float(q_nvda["price"])
    sl_px = round(ref_px * 0.92, 2)
    tp_px = round(ref_px * 1.08, 2)

    # 1) Immediate MARKET BUY with bracket SL + TP -> parent FILLED, child legs OPEN
    mkt_res = client.post(
        "/api/orders",
        json={
            "symbol": "NVDA",
            "side": "BUY",
            "order_type": "MARKET",
            "quantity": 2,
            "stop_loss_price": sl_px,
            "take_profit_price": tp_px,
            "broker": "paper",
        },
    )
    assert mkt_res.status_code == 200
    parent = mkt_res.json()
    assert parent["status"] == "FILLED"
    assert parent["leg_role"] == "ENTRY"
    assert parent["oco_group_id"] == f"BRK-{parent['id']}"

    orders = client.get("/api/orders").json()
    children = [o for o in orders if o.get("parent_order_id") == parent["id"]]
    assert len(children) == 2
    assert {c["leg_role"] for c in children} == {"STOP_LOSS", "TAKE_PROFIT"}
    assert all(c["status"] == "OPEN" for c in children)
    tp_child = next(c for c in children if c["leg_role"] == "TAKE_PROFIT")
    sl_child = next(c for c in children if c["leg_role"] == "STOP_LOSS")

    # 2) Trigger TP fill via mocked quote -> TP fills and sibling SL auto-cancels (OCO)
    orig_get_quote = exec_mod.market_data_service.get_quote

    def fake_quote_tp(sym, force_tick=False):
        q = dict(orig_get_quote(sym, force_tick=force_tick))
        if sym == "NVDA":
            q["price"] = round(tp_px + 2.0, 2)
        return q

    monkeypatch.setattr(exec_mod.market_data_service, "get_quote", fake_quote_tp)
    with SessionLocal() as db:
        filled_cnt = exec_mod.evaluate_open_orders(db)
        assert filled_cnt >= 1
        tp_db = db.query(Order).filter(Order.id == tp_child["id"]).first()
        sl_db = db.query(Order).filter(Order.id == sl_child["id"]).first()
        assert tp_db.status == "FILLED"
        assert sl_db.status == "CANCELLED"
    monkeypatch.setattr(exec_mod.market_data_service, "get_quote", orig_get_quote)

    # 3) Far-below BUY LIMIT with bracket -> parent OPEN, children PENDING_PARENT, cancel cascades
    lim_res = client.post(
        "/api/orders",
        json={
            "symbol": "AAPL",
            "side": "BUY",
            "order_type": "LIMIT",
            "quantity": 2,
            "limit_price": 50.0,
            "stop_loss_price": 45.0,
            "take_profit_price": 60.0,
            "broker": "paper",
        },
    )
    assert lim_res.status_code == 200
    lim_parent = lim_res.json()
    assert lim_parent["status"] == "OPEN"
    orders_after = client.get("/api/orders").json()
    lim_children = [o for o in orders_after if o.get("parent_order_id") == lim_parent["id"]]
    assert len(lim_children) == 2
    assert all(c["status"] == "PENDING_PARENT" for c in lim_children)

    cancel_res = client.post(f"/api/orders/{lim_parent['id']}/cancel")
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"
    orders_cancelled = client.get("/api/orders").json()
    for ch in [o for o in orders_cancelled if o.get("parent_order_id") == lim_parent["id"]]:
        assert ch["status"] == "CANCELLED"

    # 4) Standalone STOP order trigger & fill
    q_msft = client.get("/api/market/quote/MSFT").json()
    stop_trig = round(float(q_msft["price"]) * 1.10, 2)
    stop_res = client.post(
        "/api/orders",
        json={
            "symbol": "MSFT",
            "side": "BUY",
            "order_type": "STOP",
            "quantity": 1,
            "stop_price": stop_trig,
            "broker": "paper",
        },
    )
    assert stop_res.status_code == 200
    stop_ord = stop_res.json()
    assert stop_ord["status"] == "OPEN"

    def fake_quote_stop(sym, force_tick=False):
        q = dict(orig_get_quote(sym, force_tick=force_tick))
        if sym == "MSFT":
            q["price"] = round(stop_trig + 1.0, 2)
        return q

    monkeypatch.setattr(exec_mod.market_data_service, "get_quote", fake_quote_stop)
    with SessionLocal() as db:
        exec_mod.evaluate_open_orders(db)
        st_db = db.query(Order).filter(Order.id == stop_ord["id"]).first()
        assert st_db.status == "FILLED"


def test_hkex_board_lot_rounding_and_strict_mode(client: TestClient):
    try:
        # Flexible mode (default): odd lot warns and suggests rounded_quantity
        prev_flex = client.post(
            "/api/orders/preview",
            json={"symbol": "0700.HK", "side": "BUY", "order_type": "MARKET", "quantity": 150, "broker": "paper"},
        ).json()
        assert prev_flex["board_lot"] == 100
        assert prev_flex["can_execute"] is True
        assert prev_flex["rounded_quantity"] == 200

        # Auto-round flag updates quantity to exact board-lot multiple
        prev_round = client.post(
            "/api/orders/preview",
            json={
                "symbol": "0700.HK",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": 150,
                "round_to_board_lot": True,
                "broker": "paper",
            },
        ).json()
        assert prev_round["quantity"] == 200.0

        # Strict mode blocks odd lot execution
        upd = client.patch("/api/settings", json={"enforce_hkex_board_lot": True})
        assert upd.status_code == 200
        assert upd.json()["enforce_hkex_board_lot"] is True

        prev_strict = client.post(
            "/api/orders/preview",
            json={"symbol": "0700.HK", "side": "BUY", "order_type": "MARKET", "quantity": 150, "broker": "paper"},
        ).json()
        assert prev_strict["can_execute"] is False
    finally:
        client.patch("/api/settings", json={"enforce_hkex_board_lot": False})


def test_alpaca_open_order_sync_idempotent(client: TestClient, monkeypatch):
    from app.database import SessionLocal
    from app.models import Holding, Order, Transaction
    from app.services import execution as exec_mod

    ext_id = "alp-test-order-001"
    with SessionLocal() as db:
        pre_qty = db.query(Holding).filter(Holding.symbol == "AMD").first()
        start_qty = float(pre_qty.quantity) if pre_qty else 0.0
        ord_row = Order(
            symbol="AMD",
            name="Advanced Micro Devices",
            asset_class="us_equity",
            market="US",
            currency="USD",
            side="BUY",
            order_type="LIMIT",
            quantity=3.0,
            limit_price=150.0,
            status="OPEN",
            broker="alpaca",
            external_order_id=ext_id,
            estimated_total_usd=450.0,
            notes="Mock Alpaca fill test",
        )
        db.add(ord_row)
        db.commit()
        ord_id = ord_row.id

    monkeypatch.setattr(exec_mod.alpaca_broker, "is_configured", lambda: True)
    monkeypatch.setattr(
        exec_mod.alpaca_broker,
        "get_order",
        lambda eid: {
            "id": eid,
            "status": "filled",
            "filled_avg_price": "150.00",
            "filled_qty": "3",
            "legs": [],
        },
    )

    s1 = client.post("/api/orders/sync-alpaca")
    assert s1.status_code == 200
    assert s1.json()["filled"] >= 1

    # Second sync must remain completely idempotent
    s2 = client.post("/api/orders/sync-alpaca")
    assert s2.status_code == 200
    assert s2.json()["filled"] == 0

    with SessionLocal() as db:
        o = db.query(Order).filter(Order.id == ord_id).first()
        assert o.status == "FILLED"
        assert abs(o.filled_price - 150.0) < 0.01
        h = db.query(Holding).filter(Holding.symbol == "AMD").first()
        assert h is not None
        assert abs(float(h.quantity) - (start_qty + 3.0)) < 1e-4
        txs = db.query(Transaction).filter(Transaction.external_order_id == ext_id).all()
        assert len(txs) == 1


