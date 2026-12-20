from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Holding, WatchlistItem
from app.schemas import ScannerResponse
from app.services.portfolio import get_app_setting
from app.services.scanner import scan_bullish_opportunities

router = APIRouter(prefix="/api/scanner", tags=["scanner"])


@router.get("/opportunities", response_model=ScannerResponse)
def get_opportunities(
    market: str = Query(default="ALL"),
    limit: int = Query(default=18, ge=4, le=40),
    include_simulated: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    held = {h.symbol for h in db.query(Holding.symbol).all()}
    watched = {w.symbol for w in db.query(WatchlistItem.symbol).all()}
    risk_profile = get_app_setting(db, "risk_profile", "balanced")
    return scan_bullish_opportunities(
        market_filter=market,
        held_symbols=held,
        watchlist_symbols=watched,
        risk_profile=risk_profile,
        limit=limit,
        include_simulated=include_simulated,
    )
