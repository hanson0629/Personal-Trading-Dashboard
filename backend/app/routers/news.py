from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Holding
from app.schemas import NewsBriefResponse
from app.services.news import news_service

router = APIRouter(prefix="/api/news", tags=["news"])


@router.get("/brief", response_model=NewsBriefResponse)
def get_news_brief(
    market: str = Query(default="ALL"),
    symbol: str | None = Query(default=None),
    portfolio_only: bool = Query(default=False),
    refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    held_symbols = [h.symbol for h in db.query(Holding.symbol).all()]
    return news_service.get_news_brief(
        portfolio_symbols=held_symbols,
        market_filter=market,
        symbol_filter=symbol,
        portfolio_only=portfolio_only,
        force_refresh=refresh,
    )
