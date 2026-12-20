"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Sparkles, CandlestickChart, RefreshCw, ShieldAlert, TrendingUp } from "lucide-react";
import { api } from "@/lib/api";
import { useTerminal } from "@/components/TerminalContext";
import { AssetAdvice, PortfolioAdvisorResponse } from "@/lib/types";
import {
  formatCurrency,
  formatNativePrice,
  formatSignedPct,
  ratingTone,
  isLiveDataSource,
  dataSourceLabel,
} from "@/lib/format";

function FactorBar({ label, value }: { label: string; value: number }) {
  const clamped = Math.max(-100, Math.min(100, value));
  const pos = clamped >= 0;
  const widthPct = Math.abs(clamped) * 0.5;
  return (
    <div className="factor-row">
      <span className="txt-sec">{label}</span>
      <div className="factor-track">
        <div className="factor-center" />
        <div
          className="factor-fill"
          style={{
            left: pos ? "50%" : `${50 - widthPct}%`,
            width: `${widthPct}%`,
            background: pos ? "var(--bull)" : "var(--bear)",
          }}
        />
      </div>
      <span className={`mono ${pos ? "txt-bull" : "txt-bear"}`} style={{ textAlign: "right", fontWeight: 600 }}>
        {clamped > 0 ? `+${clamped.toFixed(0)}` : clamped.toFixed(0)}
      </span>
    </div>
  );
}

export default function AdvisorPage() {
  const router = useRouter();
  const {
    baseCurrency,
    fxUsdHkd,
    openTradeDrawer,
    portfolioVersion,
    refreshStatus,
  } = useTerminal();

  const [data, setData] = useState<PortfolioAdvisorResponse | null>(null);
  const [actionFilter, setActionFilter] = useState<string>("ALL");
  const [loading, setLoading] = useState<boolean>(true);
  const [memoLoading, setMemoLoading] = useState<Record<string, boolean>>({});
  const [memos, setMemos] = useState<Record<string, { text: string; provider: string }>>({});

  const loadAdvice = useCallback(async () => {
    try {
      const res = await api.getPortfolioAdvice(false);
      setData(res);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .getPortfolioAdvice(false)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [portfolioVersion]);

  const handleRiskProfileChange = async (profile: "conservative" | "balanced" | "aggressive") => {
    setLoading(true);
    await api.updateSettings({ risk_profile: profile });
    await refreshStatus();
    await loadAdvice();
  };

  const handleGenerateMemo = async (rec: AssetAdvice) => {
    setMemoLoading((prev) => ({ ...prev, [rec.symbol]: true }));
    try {
      const detailed = await api.getAssetAdvice(rec.symbol, true);
      setMemos((prev) => ({
        ...prev,
        [rec.symbol]: {
          text:
            detailed.ai_memo ||
            `${detailed.rationale_summary} Configure GEMINI_API_KEY, OPENAI_API_KEY, or ANTHROPIC_API_KEY in .env to enable custom LLM-written research memos.`,
          provider: detailed.ai_provider,
        },
      }));
    } finally {
      setMemoLoading((prev) => ({ ...prev, [rec.symbol]: false }));
    }
  };

  const filteredRecs = useMemo(() => {
    if (!data) return [];
    if (actionFilter === "ALL") return data.recommendations;
    return data.recommendations.filter((r) => r.action === actionFilter);
  }, [data, actionFilter]);

  if (loading && !data) {
    return (
      <>
        <div className="page-header">
          <div>
            <h1 className="page-title">Portfolio Quant Advisor</h1>
            <p className="page-subtitle">Running multi-factor trend, momentum, valuation &amp; risk models...</p>
          </div>
        </div>
        <div className="kpi-grid-5">
          {[1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="skeleton" style={{ height: 96 }} />
          ))}
        </div>
        <div className="skeleton" style={{ height: 280 }} />
      </>
    );
  }

  if (!data) return null;
  const pr = data.portfolio_risk;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Portfolio Quant Advisor</h1>
          <p className="page-subtitle">
            Multi-factor Buy More / Hold / Trim / Sell models combining trend alignment, relative strength, valuation, Sharpe/Sortino, VaR &amp; Kelly sizing
          </p>
        </div>
        <div className="header-actions">
          <span className="txt-muted" style={{ fontSize: 12 }}>Risk Profile:</span>
          <div className="segmented">
            {(["conservative", "balanced", "aggressive"] as const).map((rp) => (
              <button
                key={rp}
                id={`risk-profile-${rp}`}
                type="button"
                className={`seg-btn ${data.risk_profile === rp ? "active" : ""}`}
                style={{ textTransform: "capitalize" }}
                onClick={() => handleRiskProfileChange(rp)}
              >
                {rp}
              </button>
            ))}
          </div>
          <button type="button" className="btn btn-sm" onClick={loadAdvice}>
            <RefreshCw size={13} /> Recalculate
          </button>
        </div>
      </div>

      {/* Portfolio-Level Risk Analytics */}
      <section className="kpi-grid-5" aria-label="Portfolio quantitative risk summary">
        <div className="kpi-card">
          <span className="kpi-label">Portfolio Beta</span>
          <span className="kpi-value mono">{pr.portfolio_beta.toFixed(2)}x</span>
          <span className="kpi-sub">Weighted vs market benchmarks</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Annualized Volatility</span>
          <span className="kpi-value mono">{pr.portfolio_volatility_pct.toFixed(1)}%</span>
          <span className="kpi-sub">Covariance-adjusted portfolio σ</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Portfolio Sharpe</span>
          <span className={`kpi-value mono ${pr.portfolio_sharpe >= 1 ? "txt-bull" : pr.portfolio_sharpe < 0.3 ? "txt-bear" : ""}`}>
            {pr.portfolio_sharpe.toFixed(2)}
          </span>
          <span className="kpi-sub">Max DD -{pr.portfolio_max_drawdown_pct.toFixed(1)}%</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">1-Day 95% VaR</span>
          <span className="kpi-value mono txt-bear">
            -{formatCurrency(pr.portfolio_var_95_usd, baseCurrency, fxUsdHkd, true)}
          </span>
          <span className="kpi-sub">Historical 5th-percentile tail</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Diversification Score</span>
          <span className="kpi-value mono">{pr.diversification_score.toFixed(0)}/100</span>
          <span className="kpi-sub">
            Top: {pr.top_concentration_symbol || "—"} ({pr.top_concentration_pct.toFixed(1)}%)
          </span>
        </div>
      </section>

      {/* Action Filter Pills */}
      <div className="filter-bar">
        {["ALL", "STRONG BUY", "BUY MORE", "HOLD", "TRIM", "SELL"].map((act) => {
          const count =
            act === "ALL" ? data.recommendations.length : pr.action_counts[act] || 0;
          return (
            <button
              key={act}
              type="button"
              className={`filter-pill ${actionFilter === act ? "active" : ""}`}
              onClick={() => setActionFilter(act)}
            >
              {act} <span className="mono">({count})</span>
            </button>
          );
        })}
      </div>

      {/* Per-Asset Quantitative Recommendation Cards */}
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {filteredRecs.length === 0 ? (
          <div className="panel panel-pad txt-muted" style={{ textAlign: "center" }}>
            No portfolio holdings currently rated {actionFilter}.
          </div>
        ) : (
          filteredRecs.map((rec) => {
            const tone = ratingTone(rec.action);
            const isSellSide = rec.action === "TRIM" || rec.action === "SELL";
            const memo = memos[rec.symbol];
            return (
              <article key={rec.symbol} className="panel">
                {/* Header */}
                <div className="panel-header">
                  <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                    <span className="mono" style={{ fontSize: 17, fontWeight: 700 }}>{rec.symbol}</span>
                    <span className={`badge badge-${rec.market.toLowerCase()}`}>{rec.market}</span>
                    <span
                      className={`badge ${isLiveDataSource(rec.data_source) ? "badge-bull" : "badge-hold"}`}
                      title={`Data source: ${rec.data_source.toUpperCase()} (benchmark: ${(rec.benchmark_source || rec.data_source).toUpperCase()})`}
                    >
                      {dataSourceLabel(rec.data_source)}
                    </span>
                    <span className="txt-sec" style={{ fontSize: 13 }}>{rec.name}</span>
                    <span className="mono txt-muted" style={{ fontSize: 12 }}>
                      Weight {rec.portfolio_weight_pct.toFixed(1)}% ·{" "}
                      {formatNativePrice(rec.current_price, rec.currency)}
                    </span>
                    {rec.unrealized_pnl_pct !== null && (
                      <span
                        className={`mono ${rec.unrealized_pnl_pct >= 0 ? "txt-bull" : "txt-bear"}`}
                        style={{ fontSize: 12.5, fontWeight: 600 }}
                      >
                        P&amp;L {formatSignedPct(rec.unrealized_pnl_pct)}
                      </span>
                    )}
                  </div>

                  <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                    <span className={`badge badge-${tone}`} style={{ fontSize: 11.5, padding: "4px 10px" }}>
                      {rec.action}
                    </span>
                    <span className="mono" style={{ fontSize: 12.5, fontWeight: 600 }}>
                      Score {rec.composite_score > 0 ? `+${rec.composite_score}` : rec.composite_score}
                    </span>
                    <span className="txt-muted mono" style={{ fontSize: 12 }}>
                      Conf {rec.confidence_pct.toFixed(0)}%
                    </span>
                    {rec.suggested_delta_pct !== 0 && (
                      <span
                        className={`mono ${rec.suggested_delta_pct > 0 ? "txt-bull" : "txt-bear"}`}
                        style={{ fontSize: 12 }}
                      >
                        Target Δ {rec.suggested_delta_pct > 0 ? `+${rec.suggested_delta_pct}%` : `${rec.suggested_delta_pct}%`}
                      </span>
                    )}
                  </div>
                </div>

                {/* Body */}
                <div className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
                  <div className="grid-2" style={{ gap: 22 }}>
                    {/* Left: Multi-Factor Score Breakdown */}
                    <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
                      <div className="kpi-label" style={{ marginBottom: 2 }}>Multi-Factor Model Score (-100 to +100)</div>
                      <FactorBar label="Trend (EMA/ADX)" value={rec.factors.trend} />
                      <FactorBar label="Momentum & RS" value={rec.factors.momentum} />
                      <FactorBar
                        label={rec.asset_class === "crypto" || rec.asset_class === "etf" ? "Structure (6M)" : "Valuation & Qual."}
                        value={rec.factors.valuation_quality}
                      />
                      <FactorBar label="Risk-Adjusted" value={rec.factors.risk_adjusted} />
                      <FactorBar label="Position Sizing" value={rec.factors.position_sizing} />
                    </div>

                    {/* Right: Quant Telemetry Grid */}
                    <div
                      style={{
                        display: "grid",
                        gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
                        gap: 10,
                        alignContent: "start",
                      }}
                    >
                      <div className="callout" style={{ padding: "8px 10px" }}>
                        <div className="kpi-label">RSI / ADX</div>
                        <div className="mono" style={{ fontSize: 13, fontWeight: 600, marginTop: 3 }}>
                          {rec.technicals.rsi14.toFixed(1)} / {rec.technicals.adx14.toFixed(0)}
                        </div>
                      </div>
                      <div className="callout" style={{ padding: "8px 10px" }}>
                        <div className="kpi-label">3M vs {rec.benchmark_symbol}</div>
                        <div
                          className={`mono ${rec.technicals.relative_strength_3m_pct >= 0 ? "txt-bull" : "txt-bear"}`}
                          style={{ fontSize: 13, fontWeight: 600, marginTop: 3 }}
                        >
                          {formatSignedPct(rec.technicals.relative_strength_3m_pct, 1)}
                        </div>
                      </div>
                      <div className="callout" style={{ padding: "8px 10px" }}>
                        <div className="kpi-label">Sharpe / Sortino</div>
                        <div className="mono" style={{ fontSize: 13, fontWeight: 600, marginTop: 3 }}>
                          {rec.risk.sharpe_ratio.toFixed(2)} / {rec.risk.sortino_ratio.toFixed(2)}
                        </div>
                      </div>
                      <div className="callout" style={{ padding: "8px 10px" }}>
                        <div className="kpi-label">Beta / Ann. Vol</div>
                        <div className="mono" style={{ fontSize: 13, fontWeight: 600, marginTop: 3 }}>
                          {rec.risk.beta.toFixed(2)}x / {rec.risk.annualized_volatility_pct.toFixed(0)}%
                        </div>
                      </div>
                      <div className="callout" style={{ padding: "8px 10px" }}>
                        <div className="kpi-label">
                          {rec.fundamentals.forward_pe ? "Fwd P/E · PEG" : "52W Position"}
                        </div>
                        <div className="mono" style={{ fontSize: 13, fontWeight: 600, marginTop: 3 }}>
                          {rec.fundamentals.forward_pe
                            ? `${rec.fundamentals.forward_pe.toFixed(1)}x · ${rec.fundamentals.peg_ratio?.toFixed(2) ?? "—"}`
                            : `${rec.technicals.position_in_52w_pct.toFixed(0)}%`}
                        </div>
                      </div>
                      <div className="callout" style={{ padding: "8px 10px" }}>
                        <div className="kpi-label">ATR Stop / Target</div>
                        <div className="mono" style={{ fontSize: 11.5, fontWeight: 600, marginTop: 3 }}>
                          <span className="txt-bear">{formatNativePrice(rec.risk.suggested_stop_loss, rec.currency)}</span>
                          {" / "}
                          <span className="txt-bull">{formatNativePrice(rec.risk.suggested_take_profit, rec.currency)}</span>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Bullish Drivers vs Risks */}
                  <div className="grid-2" style={{ gap: 16 }}>
                    <div>
                      <div
                        className="kpi-label txt-bull"
                        style={{ display: "flex", alignItems: "center", gap: 5, marginBottom: 6 }}
                      >
                        <TrendingUp size={12} /> Supporting Factors
                      </div>
                      <ul style={{ paddingLeft: 16, fontSize: 12.5, color: "var(--ink-secondary)", display: "flex", flexDirection: "column", gap: 4 }}>
                        {rec.bullish_drivers.map((d, i) => (
                          <li key={i}>{d}</li>
                        ))}
                      </ul>
                    </div>
                    <div>
                      <div
                        className="kpi-label txt-bear"
                        style={{ display: "flex", alignItems: "center", gap: 5, marginBottom: 6 }}
                      >
                        <ShieldAlert size={12} /> Key Risks &amp; Guardrails
                      </div>
                      <ul style={{ paddingLeft: 16, fontSize: 12.5, color: "var(--ink-secondary)", display: "flex", flexDirection: "column", gap: 4 }}>
                        {rec.bearish_risks.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  {memo && (
                    <div className="callout" style={{ borderLeft: "3px solid var(--accent)" }}>
                      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                        <strong style={{ fontSize: 12, color: "var(--ink-primary)" }}>Research Memo</strong>
                        <span className="mono txt-muted" style={{ fontSize: 10.5 }}>{memo.provider}</span>
                      </div>
                      <p style={{ fontSize: 12.5, lineHeight: 1.55 }}>{memo.text}</p>
                    </div>
                  )}

                  {/* Card Actions */}
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      paddingTop: 10,
                      borderTop: "1px solid var(--border)",
                      flexWrap: "wrap",
                      gap: 10,
                    }}
                  >
                    <span className="txt-muted mono" style={{ fontSize: 11.5 }}>
                      Kelly Target Weight: {rec.risk.kelly_target_weight_pct.toFixed(1)}% · R/R {rec.risk.risk_reward_ratio.toFixed(1)}x · Max DD -{rec.risk.max_drawdown_pct.toFixed(1)}%
                    </span>
                    <div style={{ display: "flex", gap: 8 }}>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={Boolean(memoLoading[rec.symbol])}
                        onClick={() => handleGenerateMemo(rec)}
                      >
                        <Sparkles size={13} />
                        {memoLoading[rec.symbol] ? "Synthesizing..." : "AI / Quant Memo"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => router.push(`/trade?symbol=${encodeURIComponent(rec.symbol)}`)}
                      >
                        <CandlestickChart size={13} /> Chart
                      </button>
                      <button
                        type="button"
                        className={`btn btn-sm ${isSellSide ? "btn-bear" : "btn-bull"}`}
                        onClick={() => openTradeDrawer(rec.symbol, isSellSide ? "SELL" : "BUY")}
                      >
                        {isSellSide ? (rec.action === "SELL" ? "Sell Position" : "Trim Position") : "Buy More"}
                      </button>
                    </div>
                  </div>
                </div>
              </article>
            );
          })
        )}
      </div>
    </>
  );
}
