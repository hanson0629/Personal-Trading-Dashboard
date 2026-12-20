from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, SessionLocal, engine, ensure_schema_migrations
from app.routers import advisor, market, news, portfolio, scanner, settings, trade
from app.services.market_data import market_data_service, normalize_symbol
from app.services.portfolio import seed_initial_data_if_needed


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations(engine)
    db = SessionLocal()
    try:
        seed_initial_data_if_needed(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Meridian Terminal API",
    description="Personal Multi-Market Trading Dashboard & Quantitative Portfolio Analytics Engine (US, HKEX, Crypto)",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(portfolio.router)
app.include_router(market.router)
app.include_router(trade.router)
app.include_router(advisor.router)
app.include_router(scanner.router)
app.include_router(news.router)
app.include_router(settings.router)


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "meridian-terminal-backend",
        "market_data_mode": market_data_service.current_mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.websocket("/ws/prices")
async def websocket_prices(websocket: WebSocket):
    """Real-time WebSocket quote feed supporting US, HKEX, and Crypto tickers."""
    await websocket.accept()
    raw_symbols = websocket.query_params.get("symbols", "SPY,QQQ,2800.HK,0700.HK,BTC-USD,ETH-USD")
    symbols = [normalize_symbol(s) for s in raw_symbols.split(",") if s.strip()]
    def _build_tick_payload() -> dict:
        quotes = market_data_service.get_quotes(symbols, force_tick=True)
        return {
            "type": "tick",
            "fx_usd_hkd": market_data_service.get_usd_hkd_rate(),
            "data_mode": market_data_service.current_mode,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "quotes": quotes,
        }

    try:
        while True:
            payload = await asyncio.to_thread(_build_tick_payload)
            await websocket.send_json(payload)
            await asyncio.sleep(2.5)
    except WebSocketDisconnect:
        return
