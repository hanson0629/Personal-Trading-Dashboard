from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Holding
from app.schemas import AssetAdvice, PortfolioAdvisorResponse
from app.services.market_data import normalize_symbol
from app.services.portfolio import get_app_setting, get_portfolio_summary
from app.services.quant_models import analyze_asset, compute_portfolio_risk_summary

router = APIRouter(prefix="/api/advisor", tags=["advisor"])


@router.get("/portfolio", response_model=PortfolioAdvisorResponse)
def get_portfolio_advice(include_ai_memo: bool = False, db: Session = Depends(get_db)):
    summary = get_portfolio_summary(db)
    risk_profile = get_app_setting(db, "risk_profile", "balanced")

    recommendations = []
    for h in summary["holdings"]:
        rec = analyze_asset(
            h["symbol"],
            quantity=h["quantity"],
            avg_cost=h["avg_cost"],
            portfolio_weight_pct=h["weight_pct"],
            risk_profile=risk_profile,
            include_ai_memo=include_ai_memo,
        )
        recommendations.append(rec)

    # Sort: most urgent SELL/TRIM or highest STRONG BUY visibility -> sort by composite score descending
    recommendations.sort(key=lambda r: r["composite_score"], reverse=True)
    port_risk = compute_portfolio_risk_summary(summary["holdings"], recommendations, summary["total_equity_usd"])

    return {
        "risk_profile": risk_profile,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "portfolio_risk": port_risk,
        "recommendations": recommendations,
    }


@router.get("/asset/{symbol}", response_model=AssetAdvice)
def get_asset_advice(symbol: str, include_ai_memo: bool = False, db: Session = Depends(get_db)):
    norm = normalize_symbol(symbol)
    risk_profile = get_app_setting(db, "risk_profile", "balanced")
    summary = get_portfolio_summary(db)
    held = next((h for h in summary["holdings"] if h["symbol"] == norm), None)

    return analyze_asset(
        norm,
        quantity=held["quantity"] if held else 0.0,
        avg_cost=held["avg_cost"] if held else None,
        portfolio_weight_pct=held["weight_pct"] if held else 0.0,
        risk_profile=risk_profile,
        include_ai_memo=include_ai_memo,
    )
