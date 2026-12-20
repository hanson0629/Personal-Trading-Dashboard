from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Holding, WatchlistItem
from app.schemas import MarketHistoryResponse, Quote, WatchlistAddRequest, WatchlistItemOut
from app.services.market_data import infer_instrument_meta, market_data_service, normalize_symbol

router = APIRouter(prefix="/api/market", tags=["market"])

TAPE_SYMBOLS = ["SPY", "QQQ", "2800.HK", "0700.HK", "BTC-USD", "ETH-USD"]


@router.get("/quotes", response_model=dict[str, Quote])
def get_quotes(symbols: str = Query(..., description="Comma-separated ticker symbols"), force_tick: bool = False):
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]
    return market_data_service.get_quotes(sym_list, force_tick=force_tick)


@router.get("/quote/{symbol}", response_model=Quote)
def get_single_quote(symbol: str, force_tick: bool = False):
    return market_data_service.get_quote(symbol, force_tick=force_tick)


@router.get("/history/{symbol}", response_model=MarketHistoryResponse)
def get_history(symbol: str, days: int = Query(default=180, ge=30, le=260)):
    return market_data_service.get_history_with_overlays(symbol, days=days)


@router.get("/search")
def search_instruments(q: str = "", market: str = "ALL"):
    return {"results": market_data_service.search_instruments(q, market=market)}


@router.get("/tape")
def market_tape(force_tick: bool = False):
    quotes = market_data_service.get_quotes(TAPE_SYMBOLS, force_tick=force_tick)
    fx = market_data_service.get_usd_hkd_rate()
    return {
        "fx_usd_hkd": fx,
        "data_mode": market_data_service.current_mode,
        "items": [quotes[s] for s in TAPE_SYMBOLS if s in quotes],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/stream")
async def stream_prices(symbols: str = Query(default=""), db: Session = Depends(get_db)):
    """Server-Sent Events (SSE) stream pushing real-time quote ticks every 2.5 seconds."""
    if symbols.strip():
        target_symbols = [normalize_symbol(s) for s in symbols.split(",") if s.strip()]
    else:
        held = [h.symbol for h in db.query(Holding.symbol).all()]
        watched = [w.symbol for w in db.query(WatchlistItem.symbol).all()]
        target_symbols = list(dict.fromkeys(TAPE_SYMBOLS + held + watched))[:30]

    def _build_tick_payload() -> dict:
        quotes = market_data_service.get_quotes(target_symbols, force_tick=True)
        return {
            "type": "tick",
            "fx_usd_hkd": market_data_service.get_usd_hkd_rate(),
            "data_mode": market_data_service.current_mode,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "quotes": quotes,
        }

    async def event_generator():
        while True:
            payload = await asyncio.to_thread(_build_tick_payload)
            yield f"data: {json.dumps(payload)}\n\n"
            await asyncio.sleep(2.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/watchlist", response_model=list[WatchlistItemOut])
def get_watchlist(db: Session = Depends(get_db)):
    items = db.query(WatchlistItem).order_by(WatchlistItem.created_at.desc()).all()
    quotes = market_data_service.get_quotes([w.symbol for w in items])
    out = []
    for w in items:
        q = quotes.get(w.symbol) or market_data_service.get_quote(w.symbol)
        out.append(
            {
                "symbol": w.symbol,
                "name": w.name,
                "market": w.market,
                "asset_class": w.asset_class,
                "currency": w.currency,
                "price": q["price"],
                "change_pct": q["change_pct"],
                "tv_symbol": q["tv_symbol"],
                "notes": w.notes,
            }
        )
    return out


@router.post("/watchlist")
def add_to_watchlist(payload: WatchlistAddRequest, db: Session = Depends(get_db)):
    sym = normalize_symbol(payload.symbol)
    if not sym:
        raise HTTPException(status_code=400, detail="Invalid symbol")
    existing = db.query(WatchlistItem).filter(WatchlistItem.symbol == sym).first()
    if existing:
        existing.notes = payload.notes or existing.notes
        db.commit()
        return {"symbol": sym, "added": False}
    meta = infer_instrument_meta(sym)
    db.add(
        WatchlistItem(
            symbol=meta.symbol,
            name=meta.name,
            asset_class=meta.asset_class,
            market=meta.market,
            currency=meta.currency,
            notes=payload.notes,
        )
    )
    db.commit()
    return {"symbol": sym, "added": True}


@router.delete("/watchlist/{symbol}")
def remove_from_watchlist(symbol: str, db: Session = Depends(get_db)):
    sym = normalize_symbol(symbol)
    row = db.query(WatchlistItem).filter(WatchlistItem.symbol == sym).first()
    if not row:
        raise HTTPException(status_code=404, detail="Symbol not in watchlist")
    db.delete(row)
    db.commit()
    return {"deleted": True, "symbol": sym}
