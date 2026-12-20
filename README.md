# Meridian Terminal — Personal Multi-Market Trading Dashboard

A personal multi-market trading dashboard and quantitative portfolio analytics workbench built with **Next.js (TypeScript + Vanilla CSS)**, **Python FastAPI**, and **SQLite**.

Covers **US Stocks & ETFs**, **Hong Kong Stocks (HKEX `.HK` in HKD)**, and **Cryptocurrencies (`-USD`)** with automatic live `USD/HKD` currency conversion.

---

## Core Capabilities

1. **Multi-Currency Portfolio & P/L Tracking (`/`)**
   - Live unrealized P/L, realized P/L, day P&L, portfolio equity curve vs. S&P 500 (`SPY`), win rate, and cross-market allocation (`US`, `HKEX`, `Crypto`, `Cash`).
   - Instant display toggle between **USD (`$`)** and **HKD (`HK$`)**.
   - Supports **Manual Position Entry**, **Multi-Broker CSV Import/Export** (Generic, IBKR, Futu/Moomoo HK, Robinhood, Alpaca column aliases), and optional **Alpaca Portfolio Sync**.

2. **Condensed News Briefings (`/news`)**
   - Aggregates recent market and ticker headlines across Finnhub, Alpaca News, and Yahoo Finance RSS (with curated offline fallback).
   - Scores sentiment (`BULLISH` / `NEUTRAL` / `BEARISH`), flags articles touching your portfolio holdings, and synthesizes an executive **Market Pulse + Key Takeaways + Portfolio Impact** brief using an optional LLM (`Gemini`, `OpenAI`, or `Anthropic`) or built-in deterministic synthesis.

3. **Bullish Opportunity Scanner (`/discover`)**
   - Scans US, HKEX, and Crypto universes and ranks bullish setups by multi-factor score (`0–100`).
   - Tags setups (`EMA Golden Stack`, `Volume Breakout`, `RS Leader`, `Value + Momentum`, `Pullback Support`, `High Sharpe Trend`), explains **why each asset is bullish right now**, and calculates an ATR Entry Zone, Stop-Loss, Target Price, and Risk/Reward ratio.

4. **Real-Time Trade Terminal & TradingView Charting (`/trade`)**
   - Live streaming price tape via Server-Sent Events (`/api/market/stream`) and WebSocket (`/ws/prices`).
   - Toggle between **Meridian Quant Chart** (Candlesticks + EMA 20/50/200 + Bollinger Bands + Volume + RSI(14) + ATR Stop/Target overlays) and the embedded **TradingView Advanced Chart** (auto-mapped to `NASDAQ:...`, `NYSE:...`, `HKEX:...`, `BINANCE:...`).
   - Built-in **Paper Trading Ledger** (instant Market fills, resting Limit orders with automatic matching, multi-currency USD/HKD cash handling, weighted-average cost & realized P&L) plus optional **Alpaca API** order execution for US Equities and Crypto.

5. **Portfolio Quant Advisor (`/advisor`)**
   - Computes portfolio-wide **Beta**, covariance-adjusted **Annualized Volatility**, **Sharpe Ratio**, **Max Drawdown**, **1-Day 95% Value at Risk (VaR)**, and **Diversification Score**.
   - Scores every holding across 5 transparent factors (**Trend**, **Momentum & Relative Strength**, **Valuation & Quality**, **Risk-Adjusted Return**, and **Position Sizing / Half-Kelly**) against market-specific benchmarks (`SPY` for US, `2800.HK` for HKEX, `BTC-USD` for Crypto) to advise **STRONG BUY / BUY MORE / HOLD / TRIM / SELL** with risk-profile guardrails (`Conservative` / `Balanced` / `Aggressive`).

---

## Quick Start

### 1. Backend (Python FastAPI + SQLite)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (Next.js)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`. Next.js automatically proxies `/api/backend/*` and `/api/stream` to the FastAPI backend on port `8000`.

Or run both together from the repository root:
```bash
./start.sh
```

---

## Optional API Keys (`.env`)

The dashboard works out of the box with **zero API keys** (built-in paper trading, free Yahoo Finance / simulated live tick stream, quantitative models, and deterministic briefings). To connect live broker execution, faster US quotes, or LLM-written briefs, copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

- **Alpaca (`ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, `ALPACA_PAPER=true`)**: Real-time US/Crypto quotes, news, account/position sync, and Paper/Live order routing.
- **Finnhub (`FINNHUB_API_KEY`)**: Real-time US quotes and financial news.
- **LLM (`GEMINI_API_KEY` | `OPENAI_API_KEY` | `ANTHROPIC_API_KEY`)**: AI-condensed news digests and on-demand per-asset research memos.

---

## Importing Your Portfolio via CSV

Upload a CSV in **Overview → Import CSV** or **Setup & Data**, or download the sample template from `/api/backend/portfolio/csv-template`:

```csv
symbol,quantity,avg_cost,purchase_date,currency,notes
NVDA,50,122.50,2025-07-01,USD,Core US AI chip position
0700.HK,200,385.00,2025-06-10,HKD,Tencent HKEX 2 board lots
BTC-USD,0.15,78000.00,2025-05-20,USD,Bitcoin spot allocation
```

---

## Running Tests

```bash
backend/.venv/bin/pytest -v backend/tests/test_quant_and_api.py
cd frontend && npm run build
```