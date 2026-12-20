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

