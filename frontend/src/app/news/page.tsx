"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ExternalLink, RefreshCw, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { useTerminal } from "@/components/TerminalContext";
import { NewsBriefResponse } from "@/lib/types";
import { formatRelativeTime } from "@/lib/format";

export default function NewsPage() {
  const router = useRouter();
  const { portfolioVersion } = useTerminal();

  const [market, setMarket] = useState<string>("ALL");
  const [portfolioOnly, setPortfolioOnly] = useState<boolean>(false);
  const [symbolFilter, setSymbolFilter] = useState<string>("");
  const [brief, setBrief] = useState<NewsBriefResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const loadNews = useCallback(
    async (forceRefresh = false) => {
      setLoading(true);
      try {
        const res = await api.getNewsBrief({
          market,
          symbol: symbolFilter.trim() || undefined,
          portfolioOnly,
          refresh: forceRefresh,
        });
        setBrief(res);
      } catch {
        // ignore
      } finally {
        setLoading(false);
      }
    },
    [market, portfolioOnly, symbolFilter]
  );

  useEffect(() => {
    let cancelled = false;
    api
      .getNewsBrief({
        market,
        symbol: symbolFilter.trim() || undefined,
        portfolioOnly,
        refresh: false,
      })
      .then((res) => {
        if (!cancelled) setBrief(res);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [market, symbolFilter, portfolioOnly, portfolioVersion]);

  const totalSent = brief
    ? (brief.sentiment_breakdown.BULLISH || 0) +
      (brief.sentiment_breakdown.NEUTRAL || 0) +
      (brief.sentiment_breakdown.BEARISH || 0)
    : 0;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Condensed News Briefings</h1>
          <p className="page-subtitle">
            Synthesized market pulse and sentiment-scored headlines across US Equities, HKEX, Crypto, and Macro
          </p>
        </div>
        <div className="header-actions">
          <input
            type="search"
            className="input mono"
            style={{ width: 165, padding: "6px 10px", fontSize: 12.5 }}
            placeholder="Filter ticker..."
            value={symbolFilter}
            onChange={(e) => setSymbolFilter(e.target.value)}
          />
          <button
            id="btn-refresh-news"
            type="button"
            className="btn btn-sm"
            onClick={() => loadNews(true)}
            disabled={loading}
          >
            <RefreshCw size={13} /> Refresh Feed
          </button>
        </div>
      </div>

      {/* Filter Bar */}
      <div className="filter-bar">
        {["ALL", "US", "HK", "CRYPTO", "MACRO"].map((m) => (
          <button
            key={m}
            type="button"
            className={`filter-pill ${market === m ? "active" : ""}`}
            onClick={() => setMarket(m)}
          >
            {m === "ALL" ? "All Markets" : m === "HK" ? "HKEX / China" : m}
          </button>
        ))}
        <button
          id="filter-portfolio-news"
          type="button"
          className={`filter-pill ${portfolioOnly ? "active" : ""}`}
          onClick={() => setPortfolioOnly((v) => !v)}
        >
          My Portfolio Impact Only
        </button>
      </div>

      {/* Executive Condensed Briefing Card */}
      {brief && (
        <section className="panel" aria-label="Executive news summary">
          <div className="panel-header">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Sparkles size={15} className="txt-accent" />
              <h2 className="panel-title">Executive Market Digest</h2>
            </div>
            <span className="badge badge-neutral mono">ENGINE: {brief.ai_provider}</span>
          </div>
          <div className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div className="grid-main-side" style={{ gap: 20 }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <div>
                  <div className="kpi-label" style={{ marginBottom: 4 }}>Market Pulse</div>
                  <p style={{ fontSize: 13.5, lineHeight: 1.6, color: "var(--ink-primary)" }}>{brief.market_pulse}</p>
                </div>
                <div>
                  <div className="kpi-label" style={{ marginBottom: 6 }}>Key Takeaways</div>
                  <ul
                    style={{
                      paddingLeft: 18,
                      display: "flex",
                      flexDirection: "column",
                      gap: 5,
                      fontSize: 13,
                      color: "var(--ink-secondary)",
                    }}
                  >
                    {brief.key_takeaways.map((t, idx) => (
                      <li key={idx}>{t}</li>
                    ))}
                  </ul>
                </div>
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <div className="callout">
                  <div className="kpi-label" style={{ marginBottom: 5 }}>Portfolio Impact</div>
                  <p style={{ fontSize: 12.5, lineHeight: 1.55, color: "var(--ink-primary)" }}>
                    {brief.portfolio_impact_summary}
                  </p>
                </div>

                <div className="callout">
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
                    <span className="kpi-label">Headline Sentiment Mix</span>
                    <span className="mono txt-muted" style={{ fontSize: 11 }}>{totalSent} stories</span>
                  </div>
                  <div className="alloc-bar">
                    <div
                      className="alloc-seg"
                      style={{
                        width: `${totalSent ? ((brief.sentiment_breakdown.BULLISH || 0) / totalSent) * 100 : 0}%`,
                        background: "var(--bull)",
                      }}
                    />
                    <div
                      className="alloc-seg"
                      style={{
                        width: `${totalSent ? ((brief.sentiment_breakdown.NEUTRAL || 0) / totalSent) * 100 : 0}%`,
                        background: "var(--ink-muted)",
                      }}
                    />
                    <div
                      className="alloc-seg"
                      style={{
                        width: `${totalSent ? ((brief.sentiment_breakdown.BEARISH || 0) / totalSent) * 100 : 0}%`,
                        background: "var(--bear)",
                      }}
                    />
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between", marginTop: 8, fontSize: 11.5 }} className="mono">
                    <span className="txt-bull">Bullish {brief.sentiment_breakdown.BULLISH || 0}</span>
                    <span className="txt-sec">Neutral {brief.sentiment_breakdown.NEUTRAL || 0}</span>
                    <span className="txt-bear">Bearish {brief.sentiment_breakdown.BEARISH || 0}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>
      )}

      {/* Condensed Story Cards */}
      {loading && !brief ? (
        <div className="grid-2">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="skeleton" style={{ height: 180 }} />
          ))}
        </div>
      ) : (
        <section className="grid-2" aria-label="Condensed news articles">
          {(brief?.articles || []).map((art) => (
            <article key={art.id} className="panel panel-pad" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <span
                    className={`badge ${
                      art.sentiment === "BULLISH"
                        ? "badge-bull"
                        : art.sentiment === "BEARISH"
                          ? "badge-sell"
                          : "badge-neutral"
                    }`}
                  >
                    {art.sentiment}
                  </span>
                  <span className={`badge badge-${art.market.toLowerCase()}`}>{art.market}</span>
                  {art.affects_portfolio && <span className="badge badge-hold">PORTFOLIO</span>}
                </div>
                <span className="txt-muted mono" style={{ fontSize: 11 }}>
                  {art.source} · {formatRelativeTime(art.published_at)}
                </span>
              </div>

              <h3 style={{ fontSize: 14.5, fontWeight: 600, lineHeight: 1.4, color: "var(--ink-primary)" }}>
                {art.title}
              </h3>

              <p style={{ fontSize: 12.5, lineHeight: 1.55, color: "var(--ink-secondary)" }}>
                {art.condensed_summary}
              </p>

              <div
                style={{
                  marginTop: "auto",
                  paddingTop: 10,
                  borderTop: "1px solid var(--border)",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 8,
                  flexWrap: "wrap",
                }}
              >
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {art.symbols.map((sym) => (
                    <button
                      key={sym}
                      type="button"
                      className="btn btn-xs mono"
                      onClick={() => router.push(`/trade?symbol=${encodeURIComponent(sym)}`)}
                    >
                      {sym}
                    </button>
                  ))}
                </div>
                <a
                  href={art.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn btn-ghost btn-xs"
                >
                  Source <ExternalLink size={11} />
                </a>
              </div>
            </article>
          ))}
        </section>
      )}
    </>
  );
}
