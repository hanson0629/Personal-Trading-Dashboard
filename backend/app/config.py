from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env files."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'trading_dashboard.db').as_posix()}"

    # Broker: Alpaca (US stocks + Crypto)
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    alpaca_paper: bool = True

    # Market Data & News: Finnhub
    finnhub_api_key: str = ""

    # LLM Providers (optional for AI news digests & trade memos)
    llm_provider: str = "auto"  # auto | gemini | openai | anthropic | none
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-haiku-latest"

    # Defaults
    default_base_currency: str = "USD"
    risk_profile: str = "balanced"  # conservative | balanced | aggressive
    enable_live_upstream: bool = True

    @property
    def alpaca_configured(self) -> bool:
        return bool(self.alpaca_api_key.strip() and self.alpaca_secret_key.strip())

    @property
    def finnhub_configured(self) -> bool:
        return bool(self.finnhub_api_key.strip())

    @property
    def alpaca_trading_base_url(self) -> str:
        return (
            "https://paper-api.alpaca.markets"
            if self.alpaca_paper
            else "https://api.alpaca.markets"
        )

    @property
    def alpaca_data_base_url(self) -> str:
        return "https://data.alpaca.markets"

    def active_llm_provider(self) -> str:
        pref = (self.llm_provider or "auto").lower().strip()
        if pref == "none":
            return "none"
        if pref == "gemini" and self.gemini_api_key.strip():
            return "gemini"
        if pref == "openai" and self.openai_api_key.strip():
            return "openai"
        if pref == "anthropic" and self.anthropic_api_key.strip():
            return "anthropic"
        if pref == "auto":
            if self.gemini_api_key.strip():
                return "gemini"
            if self.openai_api_key.strip():
                return "openai"
            if self.anthropic_api_key.strip():
                return "anthropic"
        return "none"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()
