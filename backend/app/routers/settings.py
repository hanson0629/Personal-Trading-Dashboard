from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.schemas import IntegrationStatus, SettingsUpdateRequest
from app.services.alpaca_broker import alpaca_broker
from app.services.market_data import market_data_service
from app.services.portfolio import get_app_setting, set_app_setting

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/status", response_model=IntegrationStatus)
def get_integration_status(db: Session = Depends(get_db)):
    settings = get_settings()
    base_currency = get_app_setting(db, "base_currency", settings.default_base_currency)
    risk_profile = get_app_setting(db, "risk_profile", settings.risk_profile)
    enforce_hkex = get_app_setting(db, "enforce_hkex_board_lot", "false").lower() == "true"
    return {
        "alpaca_configured": settings.alpaca_configured,
        "alpaca_paper": settings.alpaca_paper,
        "finnhub_configured": settings.finnhub_configured,
        "active_llm_provider": settings.active_llm_provider(),
        "llm_providers_configured": {
            "gemini": bool(settings.gemini_api_key.strip()),
            "openai": bool(settings.openai_api_key.strip()),
            "anthropic": bool(settings.anthropic_api_key.strip()),
        },
        "market_data_mode": market_data_service.current_mode,
        "base_currency": base_currency,
        "risk_profile": risk_profile,
        "fx_usd_hkd": market_data_service.get_usd_hkd_rate(),
        "enforce_hkex_board_lot": enforce_hkex,
    }


@router.patch("", response_model=IntegrationStatus)
def update_settings(payload: SettingsUpdateRequest, db: Session = Depends(get_db)):
    if payload.base_currency is not None:
        set_app_setting(db, "base_currency", payload.base_currency)
    if payload.risk_profile is not None:
        set_app_setting(db, "risk_profile", payload.risk_profile)
    if payload.llm_provider is not None:
        set_app_setting(db, "llm_provider", payload.llm_provider)
    if payload.enforce_hkex_board_lot is not None:
        set_app_setting(db, "enforce_hkex_board_lot", "true" if payload.enforce_hkex_board_lot else "false")
    return get_integration_status(db)


@router.post("/test-alpaca")
def test_alpaca_connection():
    return alpaca_broker.test_connection()
