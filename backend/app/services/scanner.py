from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.market_data import INSTRUMENT_UNIVERSE, market_data_service
from app.services.quant_models import analyze_asset


def scan_bullish_opportunities(
    market_filter: str = "ALL",
    held_symbols: set[str] | None = None,
    watchlist_symbols: set[str] | None = None,
    risk_profile: str = "balanced",
    limit: int = 16,
    exclude_benchmarks: bool = True,
    include_simulated: bool = False,
) -> dict[str, Any]:
    """
    Scan the multi-market universe (US Stocks/ETFs, HKEX Stocks, Crypto) to surface
    assets trending upward or showing high-conviction bullish setups, along with a
    transparent data-backed explanation of why each asset is bullish right now.
    """
    held = held_symbols or set()
    watched = watchlist_symbols or set()
    m_filter = (market_filter or "ALL").upper()
    benchmarks = {"SPY", "2800.HK"} if exclude_benchmarks else set()

    candidates = [
        meta
        for sym, meta in INSTRUMENT_UNIVERSE.items()
        if sym not in benchmarks and (m_filter == "ALL" or meta.market == m_filter)
    ]

    opportunities: list[dict[str, Any]] = []
    for meta in candidates:
        analysis = analyze_asset(meta.symbol, risk_profile=risk_profile, include_ai_memo=False)
        quote = market_data_service.get_quote(meta.symbol)
        tech = analysis["technicals"]
        risk = analysis["risk"]
        fund = analysis["fundamentals"]
        factors = analysis["factors"]

        # Convert composite (-100..100) into bullish discovery score (0..100)
        bullish_score = round(max(0.0, min(100.0, (analysis["composite_score"] + 100.0) * 0.5)), 1)

        # Assign interpretable setup tags
        tags: list[str] = []
        price = analysis["current_price"]
        if price > tech["ema20"] > tech["ema50"] > tech["ema200"]:
            tags.append("EMA Golden Stack")
        if tech["rvol"] >= 1.22 and tech["return_1m_pct"] > 0:
            tags.append("Volume Breakout")
        if tech["relative_strength_3m_pct"] >= 6.0:
            tags.append("RS Leader")
        if (fund.get("fair_value_upside_pct") or 0) >= 12.0 and factors["momentum"] > 10:
            tags.append("Value + Momentum")
        if tech["rsi14"] <= 42.0 and price > tech["ema200"]:
            tags.append("Pullback Support")
        if risk["sharpe_ratio"] >= 1.15:
            tags.append("High Sharpe Trend")
        if not tags:
            tags.append("Active Uptrend" if factors["trend"] > 0 else "Watchlist Setup")

        conviction = "HIGH" if bullish_score >= 68.0 else ("MEDIUM" if bullish_score >= 54.0 else "WATCH")

        # Build crisp "Why Bullish Now" headline
        if "EMA Golden Stack" in tags and "Volume Breakout" in tags:
            headline = f"Breakout momentum backed by {tech['rvol']:.2f}x volume and full moving-average alignment"
        elif "Value + Momentum" in tags:
            fv = fund.get("fair_value_upside_pct") or 0
            headline = f"Undervalued growth ({fv:+.0f}% fair-value upside) accelerating ahead of {analysis['benchmark_symbol']}"
        elif "RS Leader" in tags:
            headline = f"Relative strength leader outperforming {analysis['benchmark_symbol']} by +{tech['relative_strength_3m_pct']:.1f}% (3M)"
        elif "Pullback Support" in tags:
            headline = f"Constructive pullback to long-term support with attractive {risk['risk_reward_ratio']:.1f}x R/R"
        elif "High Sharpe Trend" in tags:
            headline = f"Consistent risk-adjusted uptrend (Sharpe {risk['sharpe_ratio']:.2f}, 3M {tech['return_3m_pct']:+.1f}%)"
        else:
            headline = f"Constructive {meta.market} trend structure ({tech['return_3m_pct']:+.1f}% 3M) with defined risk levels"

        # Entry zone around current price & EMA20 support
        low_entry = min(price, max(tech["ema20"], price * 0.975))
        high_entry = price * 1.012
        dec = 4 if price < 5 else 2
        curr_sym = "HK$" if meta.currency == "HKD" else "$"
        entry_zone = f"{curr_sym}{low_entry:,.{dec}f} – {curr_sym}{high_entry:,.{dec}f}"

        opportunities.append(
            {
                "symbol": meta.symbol,
                "name": meta.name,
                "market": meta.market,
                "asset_class": meta.asset_class,
                "currency": meta.currency,
                "sector": meta.sector,
                "price": price,
                "change_pct": quote["change_pct"],
                "bullish_score": bullish_score,
                "conviction": conviction,
                "setup_tags": tags[:3],
                "why_bullish_headline": headline,
                "why_bullish_points": analysis["bullish_drivers"],
                "key_risks": analysis["bearish_risks"],
                "entry_zone": entry_zone,
                "stop_loss": risk["suggested_stop_loss"],
                "target_price": risk["suggested_take_profit"],
                "risk_reward_ratio": risk["risk_reward_ratio"],
                "in_portfolio": meta.symbol in held,
                "in_watchlist": meta.symbol in watched,
                "technicals": tech,
                "fundamentals": fund,
                "tv_symbol": meta.tv_symbol,
                "data_source": analysis["data_source"],
            }
        )

    live_pool = [o for o in opportunities if o["data_source"] != "simulated"]
    simulated_count = len(opportunities) - len(live_pool)
    simulated_excluded = 0

    if live_pool and not include_simulated:
        pool = live_pool
        simulated_excluded = simulated_count
    else:
        pool = opportunities

    # Sort primarily by bullish_score descending, then relative strength
    pool.sort(key=lambda o: (o["bullish_score"], o["technicals"]["relative_strength_3m_pct"]), reverse=True)
    constructive = [o for o in pool if o["bullish_score"] >= 45.0]
    selected = (constructive if len(constructive) >= 4 else pool[: max(4, min(8, len(pool)))])[:limit]

    has_sim = any(o["data_source"] == "simulated" for o in selected)
    has_live = any(o["data_source"] != "simulated" for o in selected)

    return {
        "market_filter": m_filter,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "universe_scanned": len(candidates),
        "simulated_excluded": simulated_excluded,
        "has_mixed_sources": has_sim and has_live,
        "opportunities": selected,
    }
