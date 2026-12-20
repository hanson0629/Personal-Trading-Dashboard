from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from app.services.llm import llm_service
from app.services.market_data import (
    benchmark_for_market,
    infer_instrument_meta,
    market_data_service,
    normalize_symbol,
)


RISK_FREE_RATE = 0.0425  # 4.25% annualized US Treasury proxy

RISK_PROFILE_LIMITS = {
    "conservative": {"max_single_weight": 12.0, "vol_target": 16.0, "stop_atr_mult": 1.75, "target_atr_mult": 2.8},
    "balanced": {"max_single_weight": 18.0, "vol_target": 24.0, "stop_atr_mult": 2.0, "target_atr_mult": 3.4},
    "aggressive": {"max_single_weight": 26.0, "vol_target": 36.0, "stop_atr_mult": 2.4, "target_atr_mult": 4.2},
}


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _compute_adx(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> float:
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = pd.Series(np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=high.index)
    minus_dm = pd.Series(np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=high.index)

    atr = tr.ewm(alpha=1 / period, adjust=False).mean().replace(0.0, np.nan)
    plus_di = 100.0 * (plus_dm.ewm(alpha=1 / period, adjust=False).mean() / atr)
    minus_di = 100.0 * (minus_dm.ewm(alpha=1 / period, adjust=False).mean() / atr)
    dx = (100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)).fillna(0.0)
    adx = dx.ewm(alpha=1 / period, adjust=False).mean()
    val = float(adx.iloc[-1])
    return round(val if not math.isnan(val) else 20.0, 2)


def _compute_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> float:
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = tr.ewm(alpha=1 / period, adjust=False).mean()
    val = float(atr.iloc[-1])
    if math.isnan(val) or val <= 0:
        return float(close.iloc[-1]) * 0.02
    return val


def analyze_asset(
    raw_symbol: str,
    quantity: float = 0.0,
    avg_cost: float | None = None,
    portfolio_weight_pct: float = 0.0,
    risk_profile: str = "balanced",
    include_ai_memo: bool = False,
) -> dict[str, Any]:
    """
    Run multi-factor quantitative analysis on any US stock/ETF, HK stock, or Crypto asset.
    Produces technicals, risk/return ratios, valuation/quality metrics, position sizing,
    and an explainable Buy More / Hold / Trim / Sell recommendation.
    """
    symbol = normalize_symbol(raw_symbol)
    meta = infer_instrument_meta(symbol)
    profile_cfg = RISK_PROFILE_LIMITS.get(risk_profile, RISK_PROFILE_LIMITS["balanced"])

    df, data_source = market_data_service.get_history_df(symbol, days=260)
    quote = market_data_service.get_quote(symbol)
    bm_symbol = benchmark_for_market(meta.market)
    bm_df, bm_source = market_data_service.get_history_df(bm_symbol, days=260)

    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    volume = df["Volume"].astype(float)
    bm_close = bm_df["Close"].astype(float)

    current_price = float(quote["price"])
    if current_price <= 0:
        current_price = float(close.iloc[-1])

    # --- 1. Technical Indicators ---
    ema20_s = close.ewm(span=20, adjust=False).mean()
    ema50_s = close.ewm(span=50, adjust=False).mean()
    ema200_s = close.ewm(span=200, adjust=False).mean()
    ema20 = float(ema20_s.iloc[-1])
    ema50 = float(ema50_s.iloc[-1])
    ema200 = float(ema200_s.iloc[-1])
    ema50_slope_pct = ((ema50 / float(ema50_s.iloc[-21])) - 1.0) * 100.0 if len(ema50_s) > 21 else 0.0

    # RSI(14)
    delta = close.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0.0, np.nan)
    rsi14 = float((100.0 - (100.0 / (1.0 + rs))).fillna(50.0).iloc[-1])

    # MACD(12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd_line = ema12 - ema26
    macd_signal_line = macd_line.ewm(span=9, adjust=False).mean()
    macd_hist_line = macd_line - macd_signal_line
    macd = float(macd_line.iloc[-1])
    macd_signal = float(macd_signal_line.iloc[-1])
    macd_hist = float(macd_hist_line.iloc[-1])
    macd_hist_prev = float(macd_hist_line.iloc[-2]) if len(macd_hist_line) >= 2 else macd_hist

    # Bollinger Bands (20, 2)
    sma20 = float(close.rolling(20).mean().iloc[-1])
    std20 = float(close.rolling(20).std().iloc[-1])
    bb_upper = sma20 + 2.0 * std20
    bb_lower = sma20 - 2.0 * std20
    bb_percent_b = (current_price - bb_lower) / max(bb_upper - bb_lower, 1e-6)

    adx14 = _compute_adx(high, low, close, 14)
    atr14 = _compute_atr(high, low, close, 14)
    atr_pct = (atr14 / max(current_price, 1e-6)) * 100.0

    # Relative Volume (5d vs 30d)
    vol_5 = float(volume.tail(5).mean())
    vol_30 = float(volume.tail(30).mean())
    rvol = vol_5 / max(vol_30, 1.0)

    # Trailing Returns & Relative Strength vs Benchmark
    def _ret(series: pd.Series, lookback: int) -> float:
        if len(series) <= lookback:
            return 0.0
        base_v = float(series.iloc[-(lookback + 1)])
        return ((float(series.iloc[-1]) / base_v) - 1.0) * 100.0 if base_v > 0 else 0.0

    ret_1m = _ret(close, 21)
    ret_3m = _ret(close, 63)
    ret_6m = _ret(close, 126)
    bm_ret_3m = _ret(bm_close, 63)
    rel_strength_3m = ret_3m - bm_ret_3m

    high_52w = float(high.tail(252).max())
    low_52w = float(low.tail(252).min())
    pos_52w = ((current_price - low_52w) / max(high_52w - low_52w, 1e-6)) * 100.0

    # --- 2. Risk & Return Analytics ---
    periods_per_year = 365.0 if meta.market == "CRYPTO" else 252.0
    returns = close.pct_change().dropna()
    bm_returns = bm_close.pct_change().dropna()

    n_align = min(len(returns), len(bm_returns))
    r_arr = returns.tail(n_align).to_numpy(dtype=float)
    b_arr = bm_returns.tail(n_align).to_numpy(dtype=float)

    ann_return = float(np.mean(r_arr) * periods_per_year) if len(r_arr) > 5 else 0.0
    ann_vol = float(np.std(r_arr, ddof=1) * math.sqrt(periods_per_year)) if len(r_arr) > 5 else meta.annual_vol
    ann_vol = max(ann_vol, 0.05)

    sharpe = (ann_return - RISK_FREE_RATE) / ann_vol
    downside = r_arr[r_arr < 0.0]
    downside_vol = float(np.std(downside, ddof=1) * math.sqrt(periods_per_year)) if len(downside) > 5 else ann_vol * 0.75
    sortino = (ann_return - RISK_FREE_RATE) / max(downside_vol, 0.04)

    if len(r_arr) > 20 and float(np.var(b_arr)) > 1e-10:
        beta = float(np.cov(r_arr, b_arr)[0, 1] / np.var(b_arr))
        beta = _clamp(beta, -1.0, 3.5)
    else:
        beta = meta.beta_hint

    rolling_peak = close.cummax()
    drawdowns = (close / rolling_peak - 1.0) * 100.0
    max_drawdown = abs(float(drawdowns.min()))
    var_95_daily = abs(float(np.percentile(r_arr, 5)) * 100.0) if len(r_arr) > 10 else 2.5

    # Volatility-based Stop-Loss & Take-Profit
    stop_mult = profile_cfg["stop_atr_mult"]
    target_mult = profile_cfg["target_atr_mult"]
    decimals = 4 if current_price < 5 else 2
    stop_loss = round(max(current_price * 0.5, current_price - stop_mult * atr14), decimals)
    take_profit = round(current_price + target_mult * atr14, decimals)
    rr_ratio = round((take_profit - current_price) / max(current_price - stop_loss, 1e-6), 2)

    # Half-Kelly / Volatility-Targeted Position Sizing
    raw_kelly = (ann_return - RISK_FREE_RATE) / max(ann_vol ** 2, 0.02)
    half_kelly_pct = _clamp(raw_kelly * 50.0, 0.0, profile_cfg["max_single_weight"])
    vol_parity_pct = _clamp((profile_cfg["vol_target"] / max(ann_vol * 100.0, 10.0)) * 9.0, 2.5, profile_cfg["max_single_weight"])
    kelly_target_weight = round(0.55 * half_kelly_pct + 0.45 * vol_parity_pct, 1)

    # --- 3. Fundamentals & Valuation (Equities) ---
    fundamentals = market_data_service.get_fundamentals(symbol)
    pe = fundamentals.get("pe_ratio")
    f_pe = fundamentals.get("forward_pe")
    peg = fundamentals.get("peg_ratio")
    ev_ebitda = fundamentals.get("ev_ebitda")
    fcf_yield = fundamentals.get("fcf_yield_pct")
    rev_growth = fundamentals.get("revenue_growth_pct")
    margin = fundamentals.get("profit_margin_pct")
    roe = fundamentals.get("roe_pct")

    fair_value_upside: float | None = None
    if meta.asset_class in ("us_equity", "hk_equity") and f_pe and f_pe > 0:
        # Market-calibrated fair multiple proxy based on growth & profitability
        base_fair_pe = 14.0 if meta.market == "HK" else 22.0
        growth_adj = _clamp(((rev_growth or 10.0) - 10.0) * 0.45, -5.0, 16.0)
        quality_adj = _clamp(((margin or 15.0) - 15.0) * 0.18, -3.0, 6.0)
        implied_fair_pe = max(8.0, base_fair_pe + growth_adj + quality_adj)
        fair_value_upside = round(_clamp(((implied_fair_pe / f_pe) - 1.0) * 100.0, -45.0, 65.0), 1)

    # --- 4. Factor Scoring (-100 to +100) ---
    # A. Trend Score
    trend_score = 0.0
    if current_price > ema20:
        trend_score += 22.0
    else:
        trend_score -= 22.0
    if ema20 > ema50:
        trend_score += 26.0
    else:
        trend_score -= 26.0
    if ema50 > ema200:
        trend_score += 24.0
    else:
        trend_score -= 24.0
    trend_score += _clamp(ema50_slope_pct * 4.0, -18.0, 18.0)
    if adx14 >= 22.0:
        trend_score += 10.0 if current_price > ema50 else -10.0
    trend_score = round(_clamp(trend_score, -100.0, 100.0), 1)

    # B. Momentum & Relative Strength Score
    mom_score = 0.0
    # RSI sweet spot (50-69 bullish; >78 overheated pullback risk; <30 oversold bounce)
    if 52.0 <= rsi14 <= 69.0:
        mom_score += 26.0
    elif 45.0 <= rsi14 < 52.0:
        mom_score += 6.0
    elif 69.0 < rsi14 <= 77.0:
        mom_score += 10.0
    elif rsi14 > 77.0:
        mom_score -= 12.0  # stretched
    elif rsi14 < 33.0:
        mom_score += 14.0 if current_price > ema200 else -18.0
    else:
        mom_score -= 16.0

    # MACD momentum
    if macd > macd_signal:
        mom_score += 20.0 if macd_hist >= macd_hist_prev else 10.0
    else:
        mom_score -= 20.0 if macd_hist <= macd_hist_prev else 10.0

    # Relative strength vs benchmark
    mom_score += _clamp(rel_strength_3m * 2.2, -32.0, 32.0)
    # Volume confirmation
    if rvol >= 1.25 and ret_1m > 0:
        mom_score += 14.0
    elif rvol >= 1.25 and ret_1m < -3.0:
        mom_score -= 14.0
    elif rvol >= 1.05 and ret_1m > 0:
        mom_score += 6.0
    mom_score = round(_clamp(mom_score, -100.0, 100.0), 1)

    # C. Valuation & Quality Score
    val_score = 0.0
    has_equity_fundamentals = meta.asset_class in ("us_equity", "hk_equity")
    if has_equity_fundamentals:
        if fair_value_upside is not None:
            val_score += _clamp(fair_value_upside * 1.4, -40.0, 42.0)
        if peg is not None and peg > 0:
            if peg <= 1.1:
                val_score += 24.0
            elif peg <= 1.6:
                val_score += 10.0
            elif peg >= 2.6:
                val_score -= 20.0
        if fcf_yield is not None:
            val_score += _clamp((fcf_yield - 2.0) * 6.0, -14.0, 22.0)
        if rev_growth is not None:
            val_score += _clamp((rev_growth - 8.0) * 0.9, -15.0, 20.0)
        if roe is not None and roe >= 18.0:
            val_score += 10.0
        val_score = round(_clamp(val_score, -100.0, 100.0), 1)
    else:
        # For ETFs / Crypto: substitute network/trend persistence & 52w structural health
        val_score = round(_clamp((ret_6m * 0.9) + ((pos_52w - 50.0) * 0.5), -60.0, 60.0), 1)

    # D. Risk-Adjusted Score
    risk_score = 0.0
    risk_score += _clamp(sharpe * 34.0, -45.0, 48.0)
    risk_score += _clamp(sortino * 16.0, -25.0, 26.0)
    if max_drawdown > 42.0:
        risk_score -= 22.0
    elif max_drawdown > 28.0:
        risk_score -= 10.0
    elif max_drawdown < 15.0:
        risk_score += 12.0
    if risk_profile == "conservative" and ann_vol > 0.42:
        risk_score -= 18.0
    risk_score = round(_clamp(risk_score, -100.0, 100.0), 1)

    # E. Position Sizing & Unrealized P/L Discipline Score
    unrealized_pnl_pct: float | None = None
    if avg_cost and avg_cost > 0 and quantity > 0:
        unrealized_pnl_pct = round(((current_price / avg_cost) - 1.0) * 100.0, 2)

    max_w = profile_cfg["max_single_weight"]
    if quantity > 0:
        if portfolio_weight_pct > max_w * 1.15:
            sizing_score = -48.0  # meaningfully overweight
        elif portfolio_weight_pct > max_w:
            sizing_score = -25.0
        elif portfolio_weight_pct < kelly_target_weight * 0.65:
            sizing_score = 26.0  # room to add
        else:
            sizing_score = 5.0
        # Overextended profit-taking discipline
        if unrealized_pnl_pct is not None and unrealized_pnl_pct > 55.0 and rsi14 > 72.0:
            sizing_score -= 20.0
    else:
        sizing_score = 18.0 if kelly_target_weight >= 5.0 else -10.0
    sizing_score = round(_clamp(sizing_score, -100.0, 100.0), 1)

    # --- 5. Composite Score & Action Decision ---
    if has_equity_fundamentals:
        composite = (
            0.27 * trend_score
            + 0.25 * mom_score
            + 0.24 * val_score
            + 0.16 * risk_score
            + 0.08 * sizing_score
        )
    else:
        composite = (
            0.34 * trend_score
            + 0.34 * mom_score
            + 0.22 * risk_score
            + 0.10 * sizing_score
        )
    composite = round(_clamp(composite, -100.0, 100.0), 1)

    # Map composite + risk guardrails -> discrete rating
    if composite >= 44.0:
        action = "STRONG BUY"
    elif composite >= 18.0:
        action = "BUY MORE"
    elif composite >= -14.0:
        action = "HOLD"
    elif composite >= -36.0:
        action = "TRIM"
    else:
        action = "SELL"

    # Concentration guardrail for existing holdings
    if quantity > 0 and portfolio_weight_pct > max_w * 1.25 and action in ("STRONG BUY", "BUY MORE"):
        action = "HOLD"
    if quantity > 0 and portfolio_weight_pct > max_w * 1.45 and rsi14 > 74.0:
        action = "TRIM"

    # Suggested portfolio allocation delta
    if action == "STRONG BUY":
        suggested_delta = round(max(2.0, min(6.0, kelly_target_weight - portfolio_weight_pct)), 1)
    elif action == "BUY MORE":
        suggested_delta = round(max(1.0, min(4.0, kelly_target_weight - portfolio_weight_pct)), 1)
    elif action == "HOLD":
        suggested_delta = 0.0
    elif action == "TRIM":
        suggested_delta = round(-min(portfolio_weight_pct * 0.4, max(2.0, portfolio_weight_pct - kelly_target_weight * 0.6)), 1)
    else:  # SELL
        suggested_delta = round(-portfolio_weight_pct, 1) if portfolio_weight_pct > 0 else -5.0

    # Confidence based on agreement across core factors
    core_factors = [trend_score, mom_score, risk_score] + ([val_score] if has_equity_fundamentals else [])
    same_sign = sum(1 for f in core_factors if (f >= 0) == (composite >= 0))
    agreement_ratio = same_sign / len(core_factors)
    confidence = round(_clamp(48.0 + abs(composite) * 0.42 + agreement_ratio * 22.0, 50.0, 95.0), 1)

    # --- 6. Transparent Bullish Drivers & Bearish Risks ---
    bullish_drivers: list[str] = []
    bearish_risks: list[str] = []

    if current_price > ema20 > ema50 > ema200:
        bullish_drivers.append(f"Full bullish EMA alignment (Price > EMA20 {ema20:.2f} > EMA50 {ema50:.2f} > EMA200 {ema200:.2f})")
    elif current_price > ema50:
        bullish_drivers.append(f"Trading above 50-day EMA ({ema50:.2f}) with ADX {adx14:.1f} trend confirmation")
    else:
        bearish_risks.append(f"Trading below 50-day EMA ({ema50:.2f}), signaling weakened intermediate trend")

    if rel_strength_3m >= 4.0:
        bullish_drivers.append(f"Outperforming {bm_symbol} by +{rel_strength_3m:.1f}% over 3 months ({ret_3m:+.1f}% vs {bm_ret_3m:+.1f}%)")
    elif rel_strength_3m <= -4.0:
        bearish_risks.append(f"Lagging {bm_symbol} by {rel_strength_3m:.1f}% over the last 3 months")

    if macd > macd_signal and macd_hist >= macd_hist_prev:
        bullish_drivers.append(f"Positive & expanding MACD histogram ({macd_hist:+.3f}) supporting upward momentum")
    elif macd < macd_signal:
        bearish_risks.append(f"Bearish MACD crossover (MACD {macd:.2f} below signal {macd_signal:.2f})")

    if rvol >= 1.25 and ret_1m > 0:
        bullish_drivers.append(f"Elevated volume participation ({rvol:.2f}x 30-day average) backing recent gains")
    elif rvol >= 1.25 and ret_1m < 0:
        bearish_risks.append(f"Heavy distribution volume ({rvol:.2f}x average) during pullback")

    if rsi14 > 75.0:
        bearish_risks.append(f"Short-term overbought RSI(14) at {rsi14:.1f} — vulnerable to mean-reversion pullback")
    elif 52.0 <= rsi14 <= 69.0:
        bullish_drivers.append(f"Constructive RSI(14) at {rsi14:.1f} — strong momentum without extreme overbought stretch")
    elif rsi14 < 34.0:
        bullish_drivers.append(f"Oversold RSI(14) at {rsi14:.1f} approaching mean-reversion support zone")

    if sharpe >= 1.0:
        bullish_drivers.append(f"Strong risk-adjusted return profile (Sharpe {sharpe:.2f}, Sortino {sortino:.2f})")
    elif sharpe < 0.2:
        bearish_risks.append(f"Subpar risk-adjusted returns (Sharpe {sharpe:.2f}, Max Drawdown -{max_drawdown:.1f}%)")

    if has_equity_fundamentals:
        if fair_value_upside is not None and fair_value_upside >= 12.0:
            bullish_drivers.append(f"Attractive growth-adjusted valuation: Forward P/E {f_pe:.1f}x implies ~{fair_value_upside:+.1f}% fair-value upside")
        elif fair_value_upside is not None and fair_value_upside <= -18.0:
            bearish_risks.append(f"Rich valuation multiple (Forward P/E {f_pe:.1f}x) leaves limited margin of safety")
        if peg is not None and 0 < peg <= 1.15 and (rev_growth is None or rev_growth > 3.0):
            bullish_drivers.append(f"Compelling PEG ratio of {peg:.2f} with {rev_growth or 0:.1f}% revenue growth")
        if fcf_yield is not None and fcf_yield >= 4.0:
            bullish_drivers.append(f"Healthy Free Cash Flow yield of {fcf_yield:.1f}% providing downside cushion")

    if quantity > 0 and portfolio_weight_pct > max_w:
        bearish_risks.append(
            f"Position weight ({portfolio_weight_pct:.1f}%) exceeds {risk_profile} cap ({max_w:.0f}%); consider risk rebalancing"
        )
    if ann_vol * 100.0 > 55.0:
        bearish_risks.append(f"High annualized volatility ({ann_vol * 100:.1f}%, 95% daily VaR -{var_95_daily:.1f}%)")
    if data_source != bm_source and ("simulated" in (data_source, bm_source)):
        bearish_risks.append(
            f"Mixed data provenance: {symbol} uses {data_source} while benchmark {bm_symbol} uses {bm_source}; treat relative strength and beta cautiously"
        )

    if not bullish_drivers:
        bullish_drivers.append(f"Liquidity and {meta.market} benchmark tracking support active monitoring near {current_price:.2f}")
    if not bearish_risks:
        bearish_risks.append(f"Standard {meta.market} market beta ({beta:.2f}x vs {bm_symbol}) and macro rate sensitivity")

    rationale_summary = (
        f"{action} ({composite:+.1f}/100, {confidence:.0f}% confidence): "
        f"Trend {trend_score:+.0f}, Momentum {mom_score:+.0f}, Risk-Adj {risk_score:+.0f}"
        + (f", Valuation {val_score:+.0f}" if has_equity_fundamentals else "")
        + f". ATR stop at {stop_loss:.2f} and target at {take_profit:.2f} ({rr_ratio:.1f}x R/R)."
    )

    ai_memo = None
    ai_provider = "quant_engine"
    if include_ai_memo:
        prompt = (
            f"Write a crisp 3-sentence institutional trading memo for {meta.name} ({symbol}, {meta.market}, {meta.currency}).\n"
            f"Recommendation: {action} (Composite {composite:+.1f}/100, Confidence {confidence:.0f}%).\n"
            f"Price: {current_price:.2f}, Portfolio Weight: {portfolio_weight_pct:.1f}%, Unrealized P/L: {unrealized_pnl_pct}%.\n"
            f"Technicals: RSI={rsi14:.1f}, ADX={adx14:.1f}, 3M Return={ret_3m:+.1f}%, RS vs {bm_symbol}={rel_strength_3m:+.1f}%.\n"
            f"Risk: Sharpe={sharpe:.2f}, Beta={beta:.2f}, Vol={ann_vol*100:.1f}%, ATR Stop={stop_loss:.2f}, Target={take_profit:.2f}.\n"
            f"Bullish drivers: {'; '.join(bullish_drivers[:3])}.\n"
            f"Key risks: {'; '.join(bearish_risks[:2])}.\n"
            f"Focus on actionable next steps for a {risk_profile}-risk investor. No disclaimers."
        )
        ai_memo, ai_provider = llm_service.generate(prompt, max_tokens=240)

    return {
        "symbol": symbol,
        "name": meta.name,
        "market": meta.market,
        "asset_class": meta.asset_class,
        "currency": meta.currency,
        "current_price": current_price,
        "avg_cost": avg_cost,
        "quantity": quantity,
        "unrealized_pnl_pct": unrealized_pnl_pct,
        "portfolio_weight_pct": round(portfolio_weight_pct, 2),
        "benchmark_symbol": bm_symbol,
        "action": action,
        "composite_score": composite,
        "confidence_pct": confidence,
        "suggested_delta_pct": suggested_delta,
        "factors": {
            "trend": trend_score,
            "momentum": mom_score,
            "valuation_quality": val_score,
            "risk_adjusted": risk_score,
            "position_sizing": sizing_score,
        },
        "technicals": {
            "rsi14": round(rsi14, 2),
            "macd": round(macd, 4),
            "macd_signal": round(macd_signal, 4),
            "macd_hist": round(macd_hist, 4),
            "ema20": round(ema20, decimals),
            "ema50": round(ema50, decimals),
            "ema200": round(ema200, decimals),
            "adx14": round(adx14, 2),
            "atr14": round(atr14, decimals),
            "atr_pct": round(atr_pct, 2),
            "bb_percent_b": round(bb_percent_b, 3),
            "rvol": round(rvol, 2),
            "return_1m_pct": round(ret_1m, 2),
            "return_3m_pct": round(ret_3m, 2),
            "return_6m_pct": round(ret_6m, 2),
            "relative_strength_3m_pct": round(rel_strength_3m, 2),
            "position_in_52w_pct": round(pos_52w, 1),
        },
        "risk": {
            "annualized_volatility_pct": round(ann_vol * 100.0, 2),
            "sharpe_ratio": round(sharpe, 2),
            "sortino_ratio": round(sortino, 2),
            "beta": round(beta, 2),
            "max_drawdown_pct": round(max_drawdown, 2),
            "var_95_daily_pct": round(var_95_daily, 2),
            "suggested_stop_loss": stop_loss,
            "suggested_take_profit": take_profit,
            "risk_reward_ratio": rr_ratio,
            "kelly_target_weight_pct": kelly_target_weight,
        },
        "fundamentals": {
            "pe_ratio": pe,
            "forward_pe": f_pe,
            "peg_ratio": peg,
            "ev_ebitda": ev_ebitda,
            "fcf_yield_pct": fcf_yield,
            "revenue_growth_pct": rev_growth,
            "profit_margin_pct": margin,
            "roe_pct": roe,
            "fair_value_upside_pct": fair_value_upside,
        },
        "bullish_drivers": bullish_drivers[:4],
        "bearish_risks": bearish_risks[:3],
        "rationale_summary": rationale_summary,
        "ai_memo": ai_memo,
        "ai_provider": ai_provider,
        "tv_symbol": meta.tv_symbol,
        "data_source": data_source,
        "benchmark_source": bm_source,
    }


def compute_portfolio_risk_summary(
    holdings_data: list[dict[str, Any]],
    recommendations: list[dict[str, Any]],
    total_equity_usd: float,
) -> dict[str, Any]:
    """Compute portfolio-wide Beta, Volatility (covariance-aware), Sharpe, Max Drawdown, 95% VaR, and diversification."""
    action_counts = {"STRONG BUY": 0, "BUY MORE": 0, "HOLD": 0, "TRIM": 0, "SELL": 0}
    for rec in recommendations:
        act = rec["action"]
        action_counts[act] = action_counts.get(act, 0) + 1

    if not holdings_data or total_equity_usd <= 0:
        return {
            "portfolio_beta": 0.0,
            "portfolio_volatility_pct": 0.0,
            "portfolio_sharpe": 0.0,
            "portfolio_max_drawdown_pct": 0.0,
            "portfolio_var_95_usd": 0.0,
            "diversification_score": 0.0,
            "top_concentration_symbol": None,
            "top_concentration_pct": 0.0,
            "action_counts": action_counts,
        }

    # Build aligned return matrix across invested holdings
    ret_series: dict[str, pd.Series] = {}
    weights_map: dict[str, float] = {}
    for h in holdings_data:
        w = h["market_value_usd"] / total_equity_usd
        weights_map[h["symbol"]] = w
        df, _ = market_data_service.get_history_df(h["symbol"], days=180)
        ret_series[h["symbol"]] = df["Close"].astype(float).pct_change().dropna().reset_index(drop=True)

    min_len = min(len(s) for s in ret_series.values())
    aligned = pd.DataFrame({sym: s.tail(min_len).to_numpy() for sym, s in ret_series.items()})
    w_vec = np.array([weights_map[sym] for sym in aligned.columns], dtype=float)
    port_daily_returns = aligned.to_numpy() @ w_vec

    port_vol = float(np.std(port_daily_returns, ddof=1) * math.sqrt(252.0)) if len(port_daily_returns) > 5 else 0.16
    port_ann_ret = float(np.mean(port_daily_returns) * 252.0) if len(port_daily_returns) > 5 else 0.10
    port_sharpe = (port_ann_ret - RISK_FREE_RATE) / max(port_vol, 0.04)

    cum_curve = np.cumprod(1.0 + port_daily_returns)
    peak_curve = np.maximum.accumulate(cum_curve)
    port_max_dd = abs(float(np.min(cum_curve / peak_curve - 1.0)) * 100.0) if len(cum_curve) > 2 else 0.0

    var_95_pct = abs(float(np.percentile(port_daily_returns, 5))) if len(port_daily_returns) > 10 else 0.018
    var_95_usd = total_equity_usd * var_95_pct

    # Weighted beta across recommendations
    rec_by_sym = {r["symbol"]: r for r in recommendations}
    weighted_beta = sum(
        weights_map.get(sym, 0.0) * rec_by_sym[sym]["risk"]["beta"]
        for sym in rec_by_sym
    )

    # Diversification score via normalized Herfindahl-Hirschman Index across holdings + markets
    inv_total = sum(weights_map.values())
    norm_w = [w / inv_total for w in weights_map.values()] if inv_total > 0 else []
    hhi = sum(w * w for w in norm_w) if norm_w else 1.0
    effective_n = 1.0 / max(hhi, 1e-6)
    distinct_markets = len({h["market"] for h in holdings_data})
    div_score = _clamp((min(effective_n, 10.0) / 10.0) * 75.0 + distinct_markets * 8.5, 10.0, 99.0)

    top_h = max(holdings_data, key=lambda x: x["weight_pct"])

    return {
        "portfolio_beta": round(weighted_beta, 2),
        "portfolio_volatility_pct": round(port_vol * 100.0, 2),
        "portfolio_sharpe": round(port_sharpe, 2),
        "portfolio_max_drawdown_pct": round(port_max_dd, 2),
        "portfolio_var_95_usd": round(var_95_usd, 2),
        "diversification_score": round(div_score, 1),
        "top_concentration_symbol": top_h["symbol"],
        "top_concentration_pct": round(top_h["weight_pct"], 1),
        "action_counts": action_counts,
    }
