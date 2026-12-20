from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import numpy as np
import pandas as pd

from app.config import get_settings


DEFAULT_USD_HKD = 7.785


@dataclass(frozen=True)
class InstrumentMeta:
    symbol: str
    name: str
    market: str  # US | HK | CRYPTO
    asset_class: str  # us_equity | hk_equity | crypto | etf
    currency: str  # USD | HKD
    sector: str
    tv_symbol: str
    base_price: float
    annual_vol: float
    annual_drift: float
    beta_hint: float
    avg_volume: float
    board_lot: int = 1
    market_cap_b: float | None = None
    pe_ratio: float | None = None
    forward_pe: float | None = None
    peg_ratio: float | None = None
    ev_ebitda: float | None = None
    fcf_yield_pct: float | None = None
    revenue_growth_pct: float | None = None
    profit_margin_pct: float | None = None
    roe_pct: float | None = None
    recent_regime: str = "uptrend"  # breakout | uptrend | pullback | consolidation | weak


# Curated multi-market universe across US Stocks/ETFs, HKEX Stocks, and Crypto
INSTRUMENT_UNIVERSE: dict[str, InstrumentMeta] = {
    # --- US Stocks & ETFs ---
    "NVDA": InstrumentMeta(
        "NVDA", "NVIDIA Corporation", "US", "us_equity", "USD", "Semiconductors",
        "NASDAQ:NVDA", 142.80, 0.44, 0.34, 1.65, 245_000_000, 1,
        3490.0, 48.2, 34.5, 1.18, 39.4, 2.3, 62.4, 55.2, 91.5, "breakout"
    ),
    "MSFT": InstrumentMeta(
        "MSFT", "Microsoft Corporation", "US", "us_equity", "USD", "Software & Cloud",
        "NASDAQ:MSFT", 448.60, 0.23, 0.17, 1.05, 21_400_000, 1,
        3330.0, 34.6, 29.8, 2.10, 24.5, 2.5, 15.8, 36.1, 35.4, "uptrend"
    ),
    "AAPL": InstrumentMeta(
        "AAPL", "Apple Inc.", "US", "us_equity", "USD", "Consumer Tech",
        "NASDAQ:AAPL", 236.40, 0.22, 0.13, 1.08, 48_200_000, 1,
        3580.0, 33.4, 29.2, 2.45, 25.1, 3.1, 7.6, 26.4, 145.0, "consolidation"
    ),
    "AVGO": InstrumentMeta(
        "AVGO", "Broadcom Inc.", "US", "us_equity", "USD", "Semiconductors",
        "NASDAQ:AVGO", 198.50, 0.38, 0.32, 1.42, 29_500_000, 1,
        925.0, 38.5, 28.4, 1.25, 27.8, 2.8, 34.2, 31.8, 42.6, "breakout"
    ),
    "AMZN": InstrumentMeta(
        "AMZN", "Amazon.com Inc.", "US", "us_equity", "USD", "Cloud & E-Commerce",
        "NASDAQ:AMZN", 218.90, 0.29, 0.24, 1.24, 38_700_000, 1,
        2295.0, 41.2, 32.1, 1.42, 18.6, 2.6, 12.9, 9.4, 22.8, "uptrend"
    ),
    "META": InstrumentMeta(
        "META", "Meta Platforms Inc.", "US", "us_equity", "USD", "Digital Media & AI",
        "NASDAQ:META", 614.20, 0.34, 0.27, 1.31, 14_800_000, 1,
        1550.0, 26.8, 23.1, 1.15, 17.2, 3.5, 21.4, 35.6, 36.2, "breakout"
    ),
    "GOOGL": InstrumentMeta(
        "GOOGL", "Alphabet Inc.", "US", "us_equity", "USD", "Search & Cloud",
        "NASDAQ:GOOGL", 189.30, 0.26, 0.18, 1.12, 25_600_000, 1,
        2320.0, 22.9, 19.6, 1.22, 15.8, 3.4, 14.3, 27.5, 31.8, "uptrend"
    ),
    "TSM": InstrumentMeta(
        "TSM", "Taiwan Semiconductor ADR", "US", "us_equity", "USD", "Semiconductors",
        "NYSE:TSM", 206.70, 0.35, 0.30, 1.38, 15_900_000, 1,
        1070.0, 27.4, 21.8, 0.96, 14.9, 2.7, 32.1, 41.2, 28.4, "breakout"
    ),
    "PLTR": InstrumentMeta(
        "PLTR", "Palantir Technologies", "US", "us_equity", "USD", "Enterprise AI",
        "NASDAQ:PLTR", 74.20, 0.56, 0.42, 1.72, 68_400_000, 1,
        168.0, 145.0, 98.0, 2.85, 112.0, 0.8, 31.6, 19.8, 13.5, "breakout"
    ),
    "CRWD": InstrumentMeta(
        "CRWD", "CrowdStrike Holdings", "US", "us_equity", "USD", "Cybersecurity",
        "NASDAQ:CRWD", 368.40, 0.40, 0.25, 1.36, 3_600_000, 1,
        90.5, 86.0, 68.4, 2.15, 64.0, 1.5, 28.9, 12.1, 18.2, "uptrend"
    ),
    "AMD": InstrumentMeta(
        "AMD", "Advanced Micro Devices", "US", "us_equity", "USD", "Semiconductors",
        "NASDAQ:AMD", 138.60, 0.43, 0.06, 1.54, 46_200_000, 1,
        224.0, 41.8, 26.5, 1.35, 34.0, 1.4, 17.5, 10.6, 6.8, "pullback"
    ),
    "JPM": InstrumentMeta(
        "JPM", "JPMorgan Chase & Co.", "US", "us_equity", "USD", "Financials",
        "NYSE:JPM", 246.80, 0.21, 0.19, 1.02, 8_900_000, 1,
        695.0, 13.4, 13.8, 1.55, None, None, 9.8, 32.4, 17.6, "uptrend"
    ),
    "LLY": InstrumentMeta(
        "LLY", "Eli Lilly and Company", "US", "us_equity", "USD", "Healthcare",
        "NYSE:LLY", 818.50, 0.30, 0.21, 0.68, 3_100_000, 1,
        776.0, 62.5, 38.2, 1.32, 41.2, 0.9, 36.4, 24.8, 68.0, "pullback"
    ),
    "TSLA": InstrumentMeta(
        "TSLA", "Tesla Inc.", "US", "us_equity", "USD", "EV & Autonomous",
        "NASDAQ:TSLA", 342.10, 0.58, 0.14, 1.85, 88_500_000, 1,
        1095.0, 96.4, 78.2, 3.40, 62.5, 0.5, 8.2, 11.4, 16.5, "consolidation"
    ),
    "VOO": InstrumentMeta(
        "VOO", "Vanguard S&P 500 ETF", "US", "etf", "USD", "Index ETF",
        "AMEX:VOO", 554.30, 0.15, 0.14, 1.00, 5_800_000, 1,
        590.0, 24.5, 21.8, None, None, None, None, None, None, "uptrend"
    ),
    "QQQ": InstrumentMeta(
        "QQQ", "Invesco QQQ Trust", "US", "etf", "USD", "Tech Index ETF",
        "NASDAQ:QQQ", 522.90, 0.20, 0.18, 1.18, 34_200_000, 1,
        310.0, 31.2, 26.8, None, None, None, None, None, None, "uptrend"
    ),
    "SPY": InstrumentMeta(
        "SPY", "SPDR S&P 500 ETF Trust", "US", "etf", "USD", "Index ETF",
        "AMEX:SPY", 603.40, 0.15, 0.14, 1.00, 52_000_000, 1,
        625.0, 24.6, 21.9, None, None, None, None, None, None, "uptrend"
    ),
    # --- Hong Kong Stocks (HKEX, HKD) ---
    "0700.HK": InstrumentMeta(
        "0700.HK", "Tencent Holdings Ltd.", "HK", "hk_equity", "HKD", "Internet & Gaming",
        "HKEX:700", 436.20, 0.31, 0.25, 1.16, 18_400_000, 100,
        518.0, 18.4, 15.2, 0.98, 13.8, 5.1, 10.6, 27.8, 20.4, "breakout"
    ),
    "9988.HK": InstrumentMeta(
        "9988.HK", "Alibaba Group Holding", "HK", "hk_equity", "HKD", "E-Commerce & Cloud",
        "HKEX:9988", 94.80, 0.36, 0.18, 1.24, 54_200_000, 100,
        232.0, 13.2, 10.8, 0.92, 8.9, 7.6, 6.4, 11.2, 11.8, "uptrend"
    ),
    "3690.HK": InstrumentMeta(
        "3690.HK", "Meituan", "HK", "hk_equity", "HKD", "Local Commerce",
        "HKEX:3690", 168.50, 0.42, 0.29, 1.38, 31_600_000, 100,
        131.0, 24.6, 17.8, 0.85, 16.4, 4.2, 22.8, 11.9, 21.5, "breakout"
    ),
    "1211.HK": InstrumentMeta(
        "1211.HK", "BYD Company Limited", "HK", "hk_equity", "HKD", "EV & Batteries",
        "HKEX:1211", 292.40, 0.34, 0.28, 1.12, 8_200_000, 500,
        109.0, 21.4, 16.9, 0.84, 10.8, 3.8, 25.4, 5.6, 24.2, "breakout"
    ),
    "1810.HK": InstrumentMeta(
        "1810.HK", "Xiaomi Corporation", "HK", "hk_equity", "HKD", "Smart Hardware & EV",
        "HKEX:1810", 31.65, 0.39, 0.35, 1.28, 145_000_000, 200,
        101.0, 28.8, 22.4, 0.95, 19.2, 3.1, 30.2, 6.8, 13.4, "breakout"
    ),
    "0005.HK": InstrumentMeta(
        "0005.HK", "HSBC Holdings plc", "HK", "hk_equity", "HKD", "Banking & Finance",
        "HKEX:5", 74.85, 0.19, 0.16, 0.78, 21_500_000, 400,
        175.0, 8.9, 8.6, 1.25, None, None, 5.4, 34.2, 14.8, "uptrend"
    ),
    "0388.HK": InstrumentMeta(
        "0388.HK", "Hong Kong Exchanges (HKEX)", "HK", "hk_equity", "HKD", "Financial Infrastructure",
        "HKEX:388", 318.00, 0.32, 0.21, 1.26, 6_800_000, 100,
        52.0, 31.4, 27.6, 1.48, 24.8, 3.2, 12.1, 56.4, 24.8, "uptrend"
    ),
    "9618.HK": InstrumentMeta(
        "9618.HK", "JD.com Inc.", "HK", "hk_equity", "HKD", "E-Commerce & Logistics",
        "HKEX:9618", 148.90, 0.40, 0.14, 1.32, 12_900_000, 50,
        58.0, 11.4, 9.8, 0.88, 7.6, 8.1, 5.8, 3.7, 15.6, "pullback"
    ),
    "0941.HK": InstrumentMeta(
        "0941.HK", "China Mobile Limited", "HK", "hk_equity", "HKD", "Telecom & Yield",
        "HKEX:941", 75.40, 0.17, 0.13, 0.55, 16_400_000, 500,
        208.0, 10.8, 10.1, 1.35, 4.9, 7.2, 5.1, 13.8, 10.4, "uptrend"
    ),
    "9999.HK": InstrumentMeta(
        "9999.HK", "NetEase Inc.", "HK", "hk_equity", "HKD", "Gaming & Cloud",
        "HKEX:9999", 142.20, 0.35, 0.04, 1.05, 5_600_000, 100,
        59.0, 14.2, 12.6, 1.18, 9.4, 6.2, 4.2, 28.4, 22.8, "weak"
    ),
    "2800.HK": InstrumentMeta(
        "2800.HK", "Tracker Fund of Hong Kong", "HK", "etf", "HKD", "HK Index ETF",
        "HKEX:2800", 21.15, 0.24, 0.14, 1.00, 92_000_000, 500,
        19.5, 10.6, 10.2, None, None, None, None, None, None, "uptrend"
    ),
    # --- Cryptocurrencies (USD) ---
    "BTC-USD": InstrumentMeta(
        "BTC-USD", "Bitcoin", "CRYPTO", "crypto", "USD", "Layer-1 Digital Gold",
        "BINANCE:BTCUSDT", 97_450.0, 0.54, 0.42, 1.00, 38_000_000_000, 1,
        1930.0, None, None, None, None, None, None, None, None, "breakout"
    ),
    "ETH-USD": InstrumentMeta(
        "ETH-USD", "Ethereum", "CRYPTO", "crypto", "USD", "Smart Contract L1",
        "BINANCE:ETHUSDT", 3_680.0, 0.64, 0.24, 1.18, 22_000_000_000, 1,
        443.0, None, None, None, None, None, None, None, None, "uptrend"
    ),
    "SOL-USD": InstrumentMeta(
        "SOL-USD", "Solana", "CRYPTO", "crypto", "USD", "High-Throughput L1",
        "BINANCE:SOLUSDT", 228.40, 0.78, 0.52, 1.46, 6_400_000_000, 1,
        108.0, None, None, None, None, None, None, None, None, "breakout"
    ),
    "LINK-USD": InstrumentMeta(
        "LINK-USD", "Chainlink", "CRYPTO", "crypto", "USD", "DeFi Oracles & RWA",
        "BINANCE:LINKUSDT", 24.85, 0.74, 0.38, 1.34, 1_450_000_000, 1,
        15.6, None, None, None, None, None, None, None, None, "breakout"
    ),
    "AAVE-USD": InstrumentMeta(
        "AAVE-USD", "Aave", "CRYPTO", "crypto", "USD", "DeFi Lending",
        "BINANCE:AAVEUSDT", 276.50, 0.72, 0.44, 1.29, 780_000_000, 1,
        4.15, None, None, None, None, None, None, None, None, "breakout"
    ),
    "SUI-USD": InstrumentMeta(
        "SUI-USD", "Sui", "CRYPTO", "crypto", "USD", "Next-Gen L1",
        "BINANCE:SUIUSDT", 4.18, 0.86, 0.55, 1.52, 2_100_000_000, 1,
        12.2, None, None, None, None, None, None, None, None, "breakout"
    ),
    "AVAX-USD": InstrumentMeta(
        "AVAX-USD", "Avalanche", "CRYPTO", "crypto", "USD", "Smart Contract L1",
        "BINANCE:AVAXUSDT", 46.20, 0.76, 0.16, 1.38, 920_000_000, 1,
        18.9, None, None, None, None, None, None, None, None, "pullback"
    ),
    "BNB-USD": InstrumentMeta(
        "BNB-USD", "BNB", "CRYPTO", "crypto", "USD", "Exchange Ecosystem",
        "BINANCE:BNBUSDT", 698.00, 0.52, 0.26, 0.94, 2_400_000_000, 1,
        101.0, None, None, None, None, None, None, None, None, "uptrend"
    ),
}

COMMON_CRYPTO_BASES = {
    "BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "AVAX", "LINK", "AAVE",
    "SUI", "TON", "DOT", "MATIC", "POL", "UNI", "LTC", "ARB", "OP", "NEAR", "APT",
}

US_NYSE_SYMBOLS = {"JPM", "TSM", "LLY", "BAC", "V", "MA", "DIS", "BRK-B", "WMT", "XOM", "UNH", "GS", "KO", "NKE", "BABA"}
US_ETF_SYMBOLS = {"SPY", "VOO", "QQQ", "IVV", "VTI", "IWM", "ARKK", "GLD", "TLT", "SOXX", "SMH", "KWEB", "FXI"}
YF_SYMBOL_ALIASES = {
    "SUI-USD": "SUI20947-USD",
}


def normalize_symbol(raw: str) -> str:
    """Normalize user-entered ticker across US, HK (.HK 4-digit padded), and Crypto (-USD)."""
    sym = (raw or "").strip().upper().replace(" ", "")
    if not sym:
        return ""
    # Handle HKEX:700 or 00700.HK or 700.HK
    if sym.startswith("HKEX:"):
        code = sym.split(":", 1)[1].lstrip("0") or "0"
        return f"{code.zfill(4)}.HK"
    if sym.endswith(".HK"):
        code = sym[:-3].lstrip("0") or "0"
        return f"{code.zfill(4)}.HK"
    # Handle pure digits like 0700 or 9988 -> HK stock
    if sym.isdigit() and 1 <= len(sym) <= 5:
        code = sym.lstrip("0") or "0"
        return f"{code.zfill(4)}.HK"
    # Handle Crypto formats: BTC/USD, BTCUSDT, BTC
    if "/" in sym:
        left, right = sym.split("/", 1)
        if right in {"USD", "USDT", "USDC"}:
            return f"{left}-USD"
    if sym.endswith("USDT") and len(sym) > 4:
        return f"{sym[:-4]}-USD"
    if sym in COMMON_CRYPTO_BASES:
        return f"{sym}-USD"
    if sym.endswith("-USD"):
        return sym
    return sym


def infer_instrument_meta(raw_symbol: str) -> InstrumentMeta:
    sym = normalize_symbol(raw_symbol)
    if sym in INSTRUMENT_UNIVERSE:
        return INSTRUMENT_UNIVERSE[sym]

    # Dynamically create metadata for unknown symbols
    seed = int(hashlib.sha256(sym.encode()).hexdigest()[:8], 16)
    base_price = round(25.0 + (seed % 280) + ((seed % 97) / 100.0), 2)

    if sym.endswith(".HK"):
        num = sym[:-3].lstrip("0") or "0"
        return InstrumentMeta(
            symbol=sym,
            name=f"HKEX {sym}",
            market="HK",
            asset_class="hk_equity",
            currency="HKD",
            sector="Hong Kong Equities",
            tv_symbol=f"HKEX:{num}",
            base_price=base_price,
            annual_vol=0.33,
            annual_drift=0.14,
            beta_hint=1.08,
            avg_volume=6_500_000,
            board_lot=100,
            pe_ratio=14.8,
            forward_pe=12.9,
            revenue_growth_pct=9.2,
            profit_margin_pct=14.5,
            roe_pct=13.2,
            recent_regime="uptrend",
        )
    if sym.endswith("-USD"):
        base = sym[:-4]
        return InstrumentMeta(
            symbol=sym,
            name=f"{base} / USD",
            market="CRYPTO",
            asset_class="crypto",
            currency="USD",
            sector="Digital Assets",
            tv_symbol=f"BINANCE:{base}USDT",
            base_price=round(1.5 + (seed % 180), 2),
            annual_vol=0.72,
            annual_drift=0.22,
            beta_hint=1.25,
            avg_volume=450_000_000,
            board_lot=1,
            recent_regime="uptrend",
        )

    is_etf = sym in US_ETF_SYMBOLS
    exchange = "AMEX" if sym in {"SPY", "VOO", "IVV", "VTI", "IWM", "GLD"} else ("NYSE" if sym in US_NYSE_SYMBOLS else "NASDAQ")
    return InstrumentMeta(
        symbol=sym,
        name=f"{sym} Corp.",
        market="US",
        asset_class="etf" if is_etf else "us_equity",
        currency="USD",
        sector="Index ETF" if is_etf else "US Equities",
        tv_symbol=f"{exchange}:{sym}",
        base_price=base_price,
        annual_vol=0.28,
        annual_drift=0.14,
        beta_hint=1.08,
        avg_volume=12_000_000,
        board_lot=1,
        pe_ratio=24.2 if not is_etf else 22.0,
        forward_pe=20.4 if not is_etf else 19.5,
        revenue_growth_pct=12.4 if not is_etf else None,
        profit_margin_pct=16.8 if not is_etf else None,
        roe_pct=19.5 if not is_etf else None,
        recent_regime="uptrend",
    )


def benchmark_for_market(market: str) -> str:
    if market == "HK":
        return "2800.HK"
    if market == "CRYPTO":
        return "BTC-USD"
    return "SPY"


class MarketDataService:
    """
    Unified multi-market data provider supporting US Stocks/ETFs, HKEX (.HK),
    and Cryptocurrencies (-USD).

    Priority order for live data:
    1. Alpaca Market Data API (if keys configured, for US & Crypto)
    2. Finnhub API (if key configured, for US equities)
    3. Yahoo Finance via yfinance (zero-key live/delayed quotes, HK stocks, Crypto, FX, fundamentals)
    4. Quantitative live-tick simulation engine (deterministic historical OHLCV + continuous
       real-time micro-ticks) when upstream feeds are offline or rate-limited.
    """

    def __init__(self) -> None:
        self._quote_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._history_cache: dict[str, tuple[float, pd.DataFrame, str]] = {}
        self._fundamentals_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._fx_cache: tuple[float, float] = (0.0, DEFAULT_USD_HKD)
        self._yf_blocked_until: float = 0.0
        self._coinbase_blocked_until: float = 0.0
        self._sim_state: dict[str, dict[str, float]] = {}
        self._last_mode: str = "simulated"

    @property
    def current_mode(self) -> str:
        return self._last_mode

    def get_usd_hkd_rate(self) -> float:
        now = time.time()
        if now - self._fx_cache[0] < 300:
            return self._fx_cache[1]

        settings = get_settings()
        if settings.enable_live_upstream and now > self._yf_blocked_until:
            try:
                import yfinance as yf

                hist = yf.Ticker("HKD=X").history(period="5d", timeout=3)
                if not hist.empty:
                    rate = float(hist["Close"].dropna().iloc[-1])
                    if 7.5 <= rate <= 8.1:
                        self._fx_cache = (now, round(rate, 4))
                        return self._fx_cache[1]
            except Exception:
                self._yf_blocked_until = now + 90

        # Subtle realistic FX micro-drift within HKMA convertibility band (7.75 - 7.85)
        drift = math.sin(now / 180.0) * 0.008
        rate = round(min(7.845, max(7.755, DEFAULT_USD_HKD + drift)), 4)
        self._fx_cache = (now, rate)
        return rate

    def to_usd(self, amount: float, currency: str) -> float:
        if currency.upper() == "HKD":
            return amount / self.get_usd_hkd_rate()
        return amount

    def fx_rate_to_usd(self, currency: str) -> float:
        if currency.upper() == "HKD":
            return 1.0 / self.get_usd_hkd_rate()
        return 1.0

    def _generate_simulated_history(self, meta: InstrumentMeta, days: int = 260) -> pd.DataFrame:
        """
        Generate a deterministic, realistic daily OHLCV series anchored to InstrumentMeta
        so all technical indicators, Sharpe/Sortino/Beta/VaR, and scanner patterns reflect
        genuine statistical price behavior.
        """
        seed = int(hashlib.sha256(f"meridian-v1-{meta.symbol}".encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)

        # Shared market factor so Beta & correlations behave realistically!
        bm_key = benchmark_for_market(meta.market)
        bm_seed = int(hashlib.sha256(f"meridian-bm-{bm_key}".encode()).hexdigest()[:8], 16)
        bm_rng = np.random.default_rng(bm_seed)
        bm_shocks = bm_rng.normal(0.0, 0.011 if meta.market != "CRYPTO" else 0.028, size=days)

        dt = 1.0 / 252.0
        daily_vol = meta.annual_vol / math.sqrt(252.0)
        daily_drift = meta.annual_drift * dt

        # Regime-shaped drift profile over the last 60 bars so scanner finds distinct technical setups
        regime_curve = np.zeros(days)
        if meta.recent_regime == "breakout":
            regime_curve[-75:-22] = -0.0002
            regime_curve[-22:] = daily_vol * 0.24
        elif meta.recent_regime == "uptrend":
            regime_curve[-120:] = daily_vol * 0.09
        elif meta.recent_regime == "pullback":
            regime_curve[-120:-25] = daily_vol * 0.12
            regime_curve[-25:-5] = -daily_vol * 0.22
            regime_curve[-5:] = daily_vol * 0.14
        elif meta.recent_regime == "weak":
            regime_curve[-90:] = -daily_vol * 0.13
        else:  # consolidation
            t = np.linspace(0, 4 * math.pi, 60)
            regime_curve[-60:] = np.sin(t) * daily_vol * 0.12

        idio_vol = daily_vol * math.sqrt(max(0.25, 1.0 - min(0.75, 0.35 * (meta.beta_hint ** 2))))
        idio_shocks = rng.normal(0.0, idio_vol, size=days)
        beta_component = meta.beta_hint * bm_shocks * (0.45 if meta.symbol != bm_key else 1.0)
        if meta.symbol == bm_key:
            log_returns = daily_drift + bm_shocks * (daily_vol / (0.011 if meta.market != "CRYPTO" else 0.028))
        else:
            log_returns = daily_drift + regime_curve + beta_component + idio_shocks

        # Build prices forward and scale terminal close to meta.base_price
        raw_path = np.exp(np.cumsum(log_returns))
        scale = meta.base_price / raw_path[-1]
        closes = raw_path * scale

        # Synthesize OHLCV bars with realistic intrabar range and volume surges on breakouts
        opens = np.empty(days)
        opens[0] = closes[0] * (1.0 - rng.normal(0.0, daily_vol * 0.25))
        opens[1:] = closes[:-1] * (1.0 + rng.normal(0.0, daily_vol * 0.18, size=days - 1))

        intrabar_spread = np.abs(rng.normal(daily_vol * 0.65, daily_vol * 0.25, size=days))
        highs = np.maximum(opens, closes) * (1.0 + intrabar_spread)
        lows = np.minimum(opens, closes) * np.maximum(0.92, 1.0 - intrabar_spread)

        vol_noise = rng.lognormal(mean=0.0, sigma=0.28, size=days)
        volumes = meta.avg_volume * vol_noise
        if meta.recent_regime == "breakout":
            volumes[-10:] *= np.linspace(1.15, 1.72, 10)
        elif meta.recent_regime == "pullback":
            volumes[-5:] *= 1.25

        # Generate business dates ending today
        end_date = datetime.now(timezone.utc).date()
        if meta.market == "CRYPTO":
            dates = [end_date - timedelta(days=(days - 1 - i)) for i in range(days)]
        else:
            dates = []
            cur = end_date
            while len(dates) < days:
                if cur.weekday() < 5:
                    dates.append(cur)
                cur -= timedelta(days=1)
            dates.reverse()

        df = pd.DataFrame(
            {
                "Date": [d.isoformat() for d in dates],
                "Open": np.round(opens, 4),
                "High": np.round(highs, 4),
                "Low": np.round(lows, 4),
                "Close": np.round(closes, 4),
                "Volume": np.round(volumes, 0),
            }
        )
        return df

    @staticmethod
    def _parse_coinbase_candles(raw_candles: list[list[Any]]) -> pd.DataFrame | None:
        if not raw_candles or len(raw_candles) < 30:
            return None
        rows = []
        for entry in raw_candles:
            if not isinstance(entry, (list, tuple)) or len(entry) < 6:
                continue
            ts, low_p, high_p, open_p, close_p, vol = entry[:6]
            rows.append(
                {
                    "ts": float(ts),
                    "Date": datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%d"),
                    "Open": float(open_p),
                    "High": float(high_p),
                    "Low": float(low_p),
                    "Close": float(close_p),
                    "Volume": float(vol),
                }
            )
        if len(rows) < 30:
            return None
        rows.sort(key=lambda r: r["ts"])
        df = pd.DataFrame(rows).drop(columns=["ts"]).drop_duplicates(subset=["Date"], keep="last")
        return df.reset_index(drop=True) if len(df) >= 30 else None

    def _try_coinbase_history(self, symbol: str) -> pd.DataFrame | None:
        settings = get_settings()
        now = time.time()
        if not settings.enable_live_upstream or not symbol.endswith("-USD") or now < self._coinbase_blocked_until:
            return None
        try:
            with httpx.Client(timeout=4.0, headers={"User-Agent": "MeridianTerminal/1.0"}) as client:
                resp = client.get(
                    f"https://api.exchange.coinbase.com/products/{symbol}/candles",
                    params={"granularity": 86400},
                )
                if resp.status_code == 200:
                    return self._parse_coinbase_candles(resp.json())
                if resp.status_code in (429, 451, 503):
                    self._coinbase_blocked_until = now + 180
        except Exception:
            self._coinbase_blocked_until = now + 90
        return None

    def _try_yfinance_history(self, symbol: str, period: str = "1y") -> pd.DataFrame | None:
        settings = get_settings()
        now = time.time()
        if not settings.enable_live_upstream or now < self._yf_blocked_until:
            return None
        yf_symbol = YF_SYMBOL_ALIASES.get(symbol, symbol)
        try:
            import yfinance as yf

            hist = yf.Ticker(yf_symbol).history(period=period, interval="1d", timeout=4)
            if hist is None or hist.empty or len(hist) < 30:
                return None
            df = hist.reset_index()
            date_col = "Date" if "Date" in df.columns else df.columns[0]
            out = pd.DataFrame(
                {
                    "Date": pd.to_datetime(df[date_col]).dt.strftime("%Y-%m-%d"),
                    "Open": pd.to_numeric(df["Open"], errors="coerce"),
                    "High": pd.to_numeric(df["High"], errors="coerce"),
                    "Low": pd.to_numeric(df["Low"], errors="coerce"),
                    "Close": pd.to_numeric(df["Close"], errors="coerce"),
                    "Volume": pd.to_numeric(df["Volume"], errors="coerce").fillna(0.0),
                }
            ).dropna(subset=["Open", "High", "Low", "Close"])
            if len(out) < 30:
                return None
            return out.reset_index(drop=True)
        except Exception:
            self._yf_blocked_until = now + 90
            return None

    def get_history_df(self, raw_symbol: str, days: int = 260) -> tuple[pd.DataFrame, str]:
        symbol = normalize_symbol(raw_symbol)
        now = time.time()
        cached = self._history_cache.get(symbol)
        if cached and now - cached[0] < 300 and len(cached[1]) >= min(days, 60):
            return cached[1].tail(days).copy().reset_index(drop=True), cached[2]

        meta = infer_instrument_meta(symbol)
        live_df = self._try_yfinance_history(symbol, period="1y")
        if live_df is not None:
            self._history_cache[symbol] = (now, live_df, "yfinance")
            self._last_mode = "yfinance"
            return live_df.tail(days).copy().reset_index(drop=True), "yfinance"

        cb_df = self._try_coinbase_history(symbol)
        if cb_df is not None:
            self._history_cache[symbol] = (now, cb_df, "coinbase")
            if self._last_mode == "simulated":
                self._last_mode = "coinbase"
            return cb_df.tail(days).copy().reset_index(drop=True), "coinbase"

        sim_df = self._generate_simulated_history(meta, days=max(260, days))
        self._history_cache[symbol] = (now, sim_df, "simulated")
        return sim_df.tail(days).copy().reset_index(drop=True), "simulated"

    def _try_alpaca_quote(self, meta: InstrumentMeta) -> dict[str, Any] | None:
        settings = get_settings()
        if not settings.alpaca_configured or meta.market == "HK":
            return None
        headers = {
            "APCA-API-KEY-ID": settings.alpaca_api_key,
            "APCA-API-SECRET-KEY": settings.alpaca_secret_key,
        }
        try:
            with httpx.Client(timeout=3.0) as client:
                if meta.market == "CRYPTO":
                    alpaca_sym = meta.symbol.replace("-USD", "/USD")
                    resp = client.get(
                        f"{settings.alpaca_data_base_url}/v1beta3/crypto/us/snapshots",
                        params={"symbols": alpaca_sym},
                        headers=headers,
                    )
                    if resp.status_code == 200:
                        snap = resp.json().get("snapshots", {}).get(alpaca_sym)
                        if snap and snap.get("latestTrade"):
                            price = float(snap["latestTrade"]["p"])
                            prev = float(snap.get("prevDailyBar", {}).get("c") or price)
                            daily = snap.get("dailyBar", {})
                            return self._format_quote(
                                meta,
                                price=price,
                                prev_close=prev,
                                day_high=float(daily.get("h") or price),
                                day_low=float(daily.get("l") or price),
                                volume=float(daily.get("v") or meta.avg_volume),
                                data_source="alpaca",
                            )
                else:
                    resp = client.get(
                        f"{settings.alpaca_data_base_url}/v2/stocks/{meta.symbol}/snapshot",
                        headers=headers,
                    )
                    if resp.status_code == 200:
                        snap = resp.json()
                        price = float(
                            (snap.get("latestTrade") or {}).get("p")
                            or (snap.get("minuteBar") or {}).get("c")
                            or (snap.get("dailyBar") or {}).get("c")
                            or 0.0
                        )
                        if price > 0:
                            prev = float((snap.get("prevDailyBar") or {}).get("c") or price)
                            daily = snap.get("dailyBar") or {}
                            return self._format_quote(
                                meta,
                                price=price,
                                prev_close=prev,
                                day_high=float(daily.get("h") or price),
                                day_low=float(daily.get("l") or price),
                                volume=float(daily.get("v") or meta.avg_volume),
                                data_source="alpaca",
                            )
        except Exception:
            return None
        return None

    def _try_finnhub_quote(self, meta: InstrumentMeta) -> dict[str, Any] | None:
        settings = get_settings()
        if not settings.finnhub_configured or meta.market != "US":
            return None
        try:
            with httpx.Client(timeout=2.5) as client:
                resp = client.get(
                    "https://finnhub.io/api/v1/quote",
                    params={"symbol": meta.symbol, "token": settings.finnhub_api_key},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    price = float(data.get("c") or 0.0)
                    prev = float(data.get("pc") or price)
                    if price > 0:
                        return self._format_quote(
                            meta,
                            price=price,
                            prev_close=prev,
                            day_high=float(data.get("h") or price),
                            day_low=float(data.get("l") or price),
                            volume=meta.avg_volume,
                            data_source="finnhub",
                        )
        except Exception:
            return None
        return None

    def _format_quote(
        self,
        meta: InstrumentMeta,
        price: float,
        prev_close: float,
        day_high: float,
        day_low: float,
        volume: float,
        data_source: str,
    ) -> dict[str, Any]:
        change = price - prev_close
        change_pct = (change / prev_close * 100.0) if prev_close > 0 else 0.0
        decimals = 4 if price < 5 else 2
        return {
            "symbol": meta.symbol,
            "name": meta.name,
            "market": meta.market,
            "asset_class": meta.asset_class,
            "currency": meta.currency,
            "price": round(price, decimals),
            "prev_close": round(prev_close, decimals),
            "change": round(change, decimals),
            "change_pct": round(change_pct, 2),
            "day_high": round(max(day_high, price), decimals),
            "day_low": round(min(day_low, price), decimals),
            "volume": round(volume, 0),
            "avg_volume": meta.avg_volume,
            "market_cap": round(meta.market_cap_b * 1e9, 0) if meta.market_cap_b else None,
            "pe_ratio": meta.pe_ratio,
            "tv_symbol": meta.tv_symbol,
            "board_lot": meta.board_lot,
            "data_source": data_source,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def _simulated_live_quote(self, meta: InstrumentMeta, tick: bool = True) -> dict[str, Any]:
        df, _ = self.get_history_df(meta.symbol, days=10)
        prev_close = float(df["Close"].iloc[-2]) if len(df) >= 2 else meta.base_price * 0.992
        anchor_close = float(df["Close"].iloc[-1])

        state = self._sim_state.get(meta.symbol)
        if state is None:
            state = {
                "price": anchor_close,
                "high": max(anchor_close, float(df["High"].iloc[-1])),
                "low": min(anchor_close, float(df["Low"].iloc[-1])),
                "volume": float(df["Volume"].iloc[-1]),
                "last_tick": time.time(),
            }
            self._sim_state[meta.symbol] = state
        elif tick and (time.time() - state["last_tick"] >= 1.5):
            # Mean-reverting micro-tick around anchor_close for realistic live tape
            now_bucket = int(time.time() * 10)
            seed = int(hashlib.md5(f"{meta.symbol}-{now_bucket}".encode()).hexdigest()[:8], 16)
            rng = np.random.default_rng(seed)
            tick_sigma = (meta.annual_vol / math.sqrt(252.0 * 390.0)) * 0.85
            pull_back = (anchor_close - state["price"]) / max(anchor_close, 1e-6) * 0.08
            step = pull_back + float(rng.normal(0.0, tick_sigma))
            new_price = max(anchor_close * 0.94, min(anchor_close * 1.06, state["price"] * (1.0 + step)))
            state["price"] = new_price
            state["high"] = max(state["high"], new_price)
            state["low"] = min(state["low"], new_price)
            state["volume"] += max(1.0, meta.avg_volume * 0.00015)
            state["last_tick"] = time.time()

        return self._format_quote(
            meta,
            price=state["price"],
            prev_close=prev_close,
            day_high=state["high"],
            day_low=state["low"],
            volume=state["volume"],
            data_source="simulated",
        )

    def get_quote(self, raw_symbol: str, force_tick: bool = False) -> dict[str, Any]:
        symbol = normalize_symbol(raw_symbol)
        meta = infer_instrument_meta(symbol)
        now = time.time()

        cached = self._quote_cache.get(symbol)
        ttl = 1.2 if force_tick else 12.0
        if cached and (now - cached[0] < ttl):
            return cached[1]

        settings = get_settings()
        if settings.enable_live_upstream:
            q = self._try_alpaca_quote(meta)
            if q:
                self._quote_cache[symbol] = (now, q)
                self._last_mode = "alpaca"
                return q

            q = self._try_finnhub_quote(meta)
            if q:
                self._quote_cache[symbol] = (now, q)
                self._last_mode = "finnhub"
                return q

            # Check yfinance or Coinbase cached/live history if online
            if now > self._yf_blocked_until or (meta.market == "CRYPTO" and now > self._coinbase_blocked_until):
                df, src = self.get_history_df(symbol, days=5)
                if src in ("yfinance", "coinbase") and len(df) >= 2:
                    last_bar = df.iloc[-1]
                    prev_close = float(df["Close"].iloc[-2])
                    q = self._format_quote(
                        meta,
                        price=float(last_bar["Close"]),
                        prev_close=prev_close,
                        day_high=float(last_bar["High"]),
                        day_low=float(last_bar["Low"]),
                        volume=float(last_bar["Volume"]),
                        data_source=src,
                    )
                    self._quote_cache[symbol] = (now, q)
                    if src == "yfinance" or self._last_mode == "simulated":
                        self._last_mode = src
                    return q

        q = self._simulated_live_quote(meta, tick=True)
        self._quote_cache[symbol] = (now, q)
        return q

    def get_quotes(self, symbols: list[str], force_tick: bool = False) -> dict[str, dict[str, Any]]:
        results: dict[str, dict[str, Any]] = {}
        for s in symbols:
            norm = normalize_symbol(s)
            if norm and norm not in results:
                results[norm] = self.get_quote(norm, force_tick=force_tick)
        return results

    def get_fundamentals(self, raw_symbol: str) -> dict[str, Any]:
        symbol = normalize_symbol(raw_symbol)
        now = time.time()
        cached = self._fundamentals_cache.get(symbol)
        if cached and now - cached[0] < 3600:
            return cached[1]

        meta = infer_instrument_meta(symbol)
        base = {
            "pe_ratio": meta.pe_ratio,
            "forward_pe": meta.forward_pe,
            "peg_ratio": meta.peg_ratio,
            "ev_ebitda": meta.ev_ebitda,
            "fcf_yield_pct": meta.fcf_yield_pct,
            "revenue_growth_pct": meta.revenue_growth_pct,
            "profit_margin_pct": meta.profit_margin_pct,
            "roe_pct": meta.roe_pct,
        }

        settings = get_settings()
        if settings.enable_live_upstream and meta.market != "CRYPTO" and now > self._yf_blocked_until:
            try:
                import yfinance as yf

                info = yf.Ticker(symbol).info or {}
                if info.get("trailingPE") or info.get("forwardPE"):
                    mcap = info.get("marketCap") or 0
                    fcf = info.get("freeCashflow") or 0
                    fcf_yield = round((fcf / mcap) * 100.0, 2) if mcap and fcf else base["fcf_yield_pct"]
                    merged = {
                        "pe_ratio": _safe_round(info.get("trailingPE")) or base["pe_ratio"],
                        "forward_pe": _safe_round(info.get("forwardPE")) or base["forward_pe"],
                        "peg_ratio": _safe_round(info.get("pegRatio")) or base["peg_ratio"],
                        "ev_ebitda": _safe_round(info.get("enterpriseToEbitda")) or base["ev_ebitda"],
                        "fcf_yield_pct": fcf_yield,
                        "revenue_growth_pct": _safe_pct(info.get("revenueGrowth")) or base["revenue_growth_pct"],
                        "profit_margin_pct": _safe_pct(info.get("profitMargins")) or base["profit_margin_pct"],
                        "roe_pct": _safe_pct(info.get("returnOnEquity")) or base["roe_pct"],
                    }
                    self._fundamentals_cache[symbol] = (now, merged)
                    return merged
            except Exception:
                self._yf_blocked_until = now + 90

        self._fundamentals_cache[symbol] = (now, base)
        return base

    def get_history_with_overlays(self, raw_symbol: str, days: int = 180) -> dict[str, Any]:
        symbol = normalize_symbol(raw_symbol)
        meta = infer_instrument_meta(symbol)
        df, src = self.get_history_df(symbol, days=max(260, days))
        close = df["Close"].astype(float)

        ema20 = close.ewm(span=20, adjust=False).mean()
        ema50 = close.ewm(span=50, adjust=False).mean()
        ema200 = close.ewm(span=200, adjust=False).mean()
        sma20 = close.rolling(20).mean()
        std20 = close.rolling(20).std()
        bb_upper = sma20 + 2.0 * std20
        bb_lower = sma20 - 2.0 * std20

        delta = close.diff()
        gain = delta.clip(lower=0.0).ewm(alpha=1 / 14, adjust=False).mean()
        loss = (-delta.clip(upper=0.0)).ewm(alpha=1 / 14, adjust=False).mean()
        rs = gain / loss.replace(0.0, np.nan)
        rsi14 = (100.0 - (100.0 / (1.0 + rs))).fillna(50.0)

        out_df = df.copy()
        out_df["ema20"] = ema20
        out_df["ema50"] = ema50
        out_df["ema200"] = ema200
        out_df["bb_upper"] = bb_upper
        out_df["bb_lower"] = bb_lower
        out_df["rsi14"] = rsi14
        out_df = out_df.tail(days)

        bars = []
        for row in out_df.itertuples(index=False):
            bars.append(
                {
                    "date": str(row.Date),
                    "open": round(float(row.Open), 4),
                    "high": round(float(row.High), 4),
                    "low": round(float(row.Low), 4),
                    "close": round(float(row.Close), 4),
                    "volume": round(float(row.Volume), 0),
                    "ema20": _safe_round(row.ema20, 4),
                    "ema50": _safe_round(row.ema50, 4),
                    "ema200": _safe_round(row.ema200, 4),
                    "bb_upper": _safe_round(row.bb_upper, 4),
                    "bb_lower": _safe_round(row.bb_lower, 4),
                    "rsi14": _safe_round(row.rsi14, 2),
                }
            )

        return {
            "symbol": meta.symbol,
            "name": meta.name,
            "market": meta.market,
            "currency": meta.currency,
            "tv_symbol": meta.tv_symbol,
            "interval": "1D",
            "data_source": src,
            "bars": bars,
        }

    def search_instruments(self, query: str, market: str = "ALL") -> list[dict[str, Any]]:
        q = (query or "").strip().lower()
        market_u = (market or "ALL").upper()
        matches: list[InstrumentMeta] = []

        for meta in INSTRUMENT_UNIVERSE.values():
            if market_u != "ALL" and meta.market != market_u:
                continue
            if not q or q in meta.symbol.lower() or q in meta.name.lower() or q in meta.sector.lower():
                matches.append(meta)

        # If user typed a custom symbol not in our curated list, synthesize an entry so they can trade ANY ticker!
        if q and not any(m.symbol.lower() == normalize_symbol(query).lower() for m in matches):
            norm = normalize_symbol(query)
            if norm and len(norm) <= 16:
                custom = infer_instrument_meta(norm)
                if market_u == "ALL" or custom.market == market_u:
                    matches.insert(0, custom)

        out = []
        for meta in matches[:18]:
            quote = self.get_quote(meta.symbol)
            out.append(
                {
                    "symbol": meta.symbol,
                    "name": meta.name,
                    "market": meta.market,
                    "asset_class": meta.asset_class,
                    "currency": meta.currency,
                    "sector": meta.sector,
                    "price": quote["price"],
                    "change_pct": quote["change_pct"],
                    "tv_symbol": meta.tv_symbol,
                    "board_lot": meta.board_lot,
                }
            )
        return out


def _safe_round(val: Any, digits: int = 2) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, digits)
    except (TypeError, ValueError):
        return None


def _safe_pct(val: Any) -> float | None:
    r = _safe_round(val, 4)
    return round(r * 100.0, 2) if r is not None else None


market_data_service = MarketDataService()
