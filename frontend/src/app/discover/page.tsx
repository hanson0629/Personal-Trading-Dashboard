"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { CandlestickChart, Star, TrendingUp, RefreshCw, ShieldAlert } from "lucide-react";
import { api } from "@/lib/api";
import { useTerminal } from "@/components/TerminalContext";
import { OpportunityCard, ScannerResponse } from "@/lib/types";
import { formatNativePrice, formatSignedPct, isLiveDataSource, dataSourceLabel } from "@/lib/format";

export default function DiscoverPage() {
  const router = useRouter();
  const { quotes, openTradeDrawer, portfolioVersion } = useTerminal();

  const [market, setMarket] = useState<string>("ALL");
  const [setupFilter, setSetupFilter] = useState<string>("ALL");
  const [hideHeld, setHideHeld] = useState<boolean>(false);
  const [showSimulated, setShowSimulated] = useState<boolean>(false);
  const [data, setData] = useState<ScannerResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [watchMap, setWatchMap] = useState<Record<string, boolean>>({});

  const loadScanner = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getOpportunities(market, 24, showSimulated);
      setData(res);
      const wm: Record<string, boolean> = {};
      for (const o of res.opportunities) wm[o.symbol] = o.in_watchlist;
      setWatchMap(wm);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [market, showSimulated]);

  useEffect(() => {
    let cancelled = false;
    api
      .getOpportunities(market, 24, showSimulated)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        const wm: Record<string, boolean> = {};
        for (const o of res.opportunities) wm[o.symbol] = o.in_watchlist;
        setWatchMap(wm);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [market, showSimulated, portfolioVersion]);

  const availableSetups = useMemo(() => {
    if (!data) return [];
    const set = new Set<string>();
    for (const o of data.opportunities) {
      for (const tag of o.setup_tags) set.add(tag);
    }
    return ["ALL", ...Array.from(set)];
  }, [data]);

  const filtered = useMemo(() => {
    if (!data) return [];
    return data.opportunities.filter((o) => {
      if (hideHeld && o.in_portfolio) return false;
      if (setupFilter !== "ALL" && !o.setup_tags.includes(setupFilter)) return false;
      return true;
    });
  }, [data, hideHeld, setupFilter]);

  const toggleWatch = async (o: OpportunityCard) => {
    const currently = watchMap[o.symbol];
    setWatchMap((prev) => ({ ...prev, [o.symbol]: !currently }));
    try {
      if (currently) {
        await api.removeFromWatchlist(o.symbol);
      } else {
        await api.addToWatchlist(o.symbol, o.why_bullish_headline);
      }
    } catch {
      setWatchMap((prev) => ({ ...prev, [o.symbol]: currently }));
    }
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Bullish Opportunity Scanner</h1>
          <p className="page-subtitle">
            Quantitative discovery across US Equities, HKEX, and Crypto highlighting trending setups and explaining why each asset is bullish now
          </p>
        </div>
        <div className="header-actions">
          <div className="segmented">
            {["ALL", "US", "HK", "CRYPTO"].map((m) => (
              <button
                key={m}
                id={`scanner-market-${m.toLowerCase()}`}
                type="button"
                className={`seg-btn ${market === m ? "active" : ""}`}
                onClick={() => {
                  setMarket(m);
                  setSetupFilter("ALL");
                }}
              >
                {m === "ALL" ? "All Markets" : m === "HK" ? "HKEX" : m}
              </button>
            ))}
          </div>
          <label
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              fontSize: 12,
              color: "var(--ink-secondary)",
              cursor: "pointer",
              padding: "0 6px",
            }}
          >
            <input type="checkbox" checked={hideHeld} onChange={(e) => setHideHeld(e.target.checked)} />
            <span>New ideas only</span>
          </label>
          {((data?.simulated_excluded || 0) > 0 || showSimulated) && (
            <label
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                fontSize: 12,
                color: "var(--ink-secondary)",
                cursor: "pointer",
                padding: "0 6px",
              }}
            >
              <input
                type="checkbox"
                checked={showSimulated}
                onChange={(e) => setShowSimulated(e.target.checked)}
              />
              <span>Show simulated</span>
            </label>
          )}
          <button type="button" className="btn btn-sm" onClick={loadScanner}>
            <RefreshCw size={13} /> Rescan
          </button>
        </div>
      </div>

      {/* Data Provenance Notice */}
      {data?.has_mixed_sources ? (
        <div className="callout callout-warn" style={{ fontSize: 12 }}>
          Mixed live and simulated feeds are currently displayed. Simulated tickers carry a <strong>SIM</strong> badge — treat cross-asset relative-strength comparisons cautiously.
        </div>
      ) : (data?.simulated_excluded || 0) > 0 ? (
        <div className="callout" style={{ fontSize: 12 }}>
          Excluded <strong>{data?.simulated_excluded}</strong> ticker(s) lacking live feed data so rankings stay strictly apples-to-apples. Enable <strong>Show simulated</strong> above to include them.
        </div>
      ) : null}

      {/* Setup Filter Pills */}
      {availableSetups.length > 1 && (
        <div className="filter-bar">
          {availableSetups.map((tag) => (
            <button
              key={tag}
              type="button"
              className={`filter-pill ${setupFilter === tag ? "active" : ""}`}
              onClick={() => setSetupFilter(tag)}
            >
              {tag === "ALL" ? `All Setups (${data?.opportunities.length ?? 0})` : tag}
            </button>
          ))}
        </div>
      )}

      {loading && !data ? (
        <div className="grid-2">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="skeleton" style={{ height: 320 }} />
          ))}
        </div>
      ) : (
        <div className="grid-2">
          {filtered.map((o) => {
            const tick = quotes[o.symbol];
            const px = tick?.price ?? o.price;
            const chg = tick?.change_pct ?? o.change_pct;
            const src = tick?.data_source ?? o.data_source;
            const live = isLiveDataSource(src);
            const watched = watchMap[o.symbol] ?? o.in_watchlist;

            return (
              <article key={o.symbol} className="panel" style={{ display: "flex", flexDirection: "column" }}>
                {/* Card Header */}
                <div className="panel-header">
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 7, flexWrap: "wrap" }}>
                      <span className="mono" style={{ fontSize: 16, fontWeight: 700 }}>{o.symbol}</span>
                      <span className={`badge badge-${o.market.toLowerCase()}`}>{o.market}</span>
                      <span
                        className={`badge ${live ? "badge-bull" : "badge-hold"}`}
                        title={`Data source: ${src.toUpperCase()}`}
                      >
                        {dataSourceLabel(src)}
                      </span>
                      {o.in_portfolio && <span className="badge badge-neutral">IN PORTFOLIO</span>}
                    </div>
                    <div className="panel-meta">
                      {o.name} · {o.sector}
                    </div>
                  </div>
                  <div style={{ textAlign: "right" }}>
                    <div className="mono" style={{ fontSize: 16, fontWeight: 600 }}>
                      {formatNativePrice(px, o.currency)}
                    </div>
                    <div className={`mono ${chg >= 0 ? "txt-bull" : "txt-bear"}`} style={{ fontSize: 12 }}>
                      {formatSignedPct(chg)}
                    </div>
                  </div>
                </div>

                {/* Card Body */}
                <div className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 13, flex: 1 }}>
                  {/* Bullish Score + Setup Tags */}
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {o.setup_tags.map((t) => (
                        <span key={t} className="badge badge-bull">{t}</span>
                      ))}
                    </div>
                    <div style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <span className="txt-muted" style={{ fontSize: 11 }}>Bullish Score</span>
                      <span
                        className="mono"
                        style={{
                          fontWeight: 700,
                          fontSize: 14,
                          color: o.bullish_score >= 68 ? "var(--bull-bright)" : "var(--amber)",
                        }}
                      >
                        {o.bullish_score.toFixed(0)}/100
                      </span>
                    </div>
                  </div>

                  {/* Why It's Bullish Headline */}
                  <div
                    style={{
                      padding: "10px 12px",
                      borderRadius: "var(--radius-sm)",
                      background: "var(--bull-bg)",
                      border: "1px solid var(--bull-border)",
                      fontSize: 13,
                      fontWeight: 500,
                      color: "var(--ink-primary)",
                      display: "flex",
                      gap: 8,
                      alignItems: "flex-start",
                    }}
                  >
                    <TrendingUp size={15} className="txt-bull" style={{ flexShrink: 0, marginTop: 2 }} />
                    <div>
                      <div className="kpi-label txt-bull" style={{ fontSize: 10, marginBottom: 2 }}>
                        Why It&apos;s Bullish Now
                      </div>
                      <div>{o.why_bullish_headline}</div>
                    </div>
                  </div>

                  {/* Evidence Bullets */}
                  <ul
                    style={{
                      paddingLeft: 16,
                      fontSize: 12.5,
                      color: "var(--ink-secondary)",
                      display: "flex",
                      flexDirection: "column",
                      gap: 4,
                    }}
                  >
                    {o.why_bullish_points.slice(0, 3).map((pt, idx) => (
                      <li key={idx}>{pt}</li>
                    ))}
                  </ul>

                  {/* Key Metrics Strip */}
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "0.85fr 0.9fr 1.35fr 0.7fr",
                      gap: 10,
                      padding: "10px 12px",
                      borderRadius: "var(--radius-sm)",
                      background: "var(--bg-surface-raised)",
                      border: "1px solid var(--border)",
                      fontSize: 11.5,
                    }}
                  >
                    <div>
                      <div className="kpi-label">3M Return</div>
                      <div className={`mono ${o.technicals.return_3m_pct >= 0 ? "txt-bull" : "txt-bear"}`} style={{ fontWeight: 600 }}>
                        {formatSignedPct(o.technicals.return_3m_pct, 1)}
                      </div>
                    </div>
                    <div>
                      <div className="kpi-label">RSI / RVOL</div>
                      <div className="mono" style={{ fontWeight: 600, whiteSpace: "nowrap" }}>
                        {o.technicals.rsi14.toFixed(0)} / {o.technicals.rvol.toFixed(2)}x
                      </div>
                    </div>
                    <div>
                      <div className="kpi-label">Stop / Target</div>
                      <div className="mono" style={{ fontSize: 11, fontWeight: 600, display: "flex", flexDirection: "column", lineHeight: 1.35 }}>
                        <span className="txt-bear" style={{ whiteSpace: "nowrap" }}>SL {formatNativePrice(o.stop_loss, o.currency)}</span>
                        <span className="txt-bull" style={{ whiteSpace: "nowrap" }}>TP {formatNativePrice(o.target_price, o.currency)}</span>
                      </div>
                    </div>
                    <div>
                      <div className="kpi-label">R / R</div>
                      <div className="mono txt-bull" style={{ fontWeight: 600 }}>
                        {o.risk_reward_ratio.toFixed(1)}x
                      </div>
                    </div>
                  </div>

                  {/* Entry Zone & Risk Note */}
                  <div style={{ fontSize: 11.5, color: "var(--ink-muted)", display: "flex", flexDirection: "column", gap: 3 }}>
                    <div>
                      Entry Zone: <strong className="mono" style={{ color: "var(--ink-secondary)" }}>{o.entry_zone}</strong>
                      {o.fundamentals.forward_pe ? (
                        <>
                          {" · "}Fwd P/E <strong className="mono">{o.fundamentals.forward_pe.toFixed(1)}x</strong>
                          {o.fundamentals.peg_ratio ? ` (PEG ${o.fundamentals.peg_ratio.toFixed(2)})` : ""}
                        </>
                      ) : null}
                    </div>
                    {o.key_risks[0] && (
                      <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                        <ShieldAlert size={12} className="txt-amber" style={{ flexShrink: 0 }} />
                        <span>Risk: {o.key_risks[0]}</span>
                      </div>
                    )}
                  </div>

                  {/* Actions */}
                  <div
                    style={{
                      marginTop: "auto",
                      paddingTop: 10,
                      borderTop: "1px solid var(--border)",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                    }}
                  >
                    <button type="button" className="btn btn-sm" onClick={() => toggleWatch(o)}>
                      <Star size={13} fill={watched ? "var(--amber)" : "none"} color={watched ? "var(--amber)" : "currentColor"} />
                      <span>{watched ? "Watching" : "Watch"}</span>
                    </button>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => router.push(`/trade?symbol=${encodeURIComponent(o.symbol)}`)}
                      >
                        <CandlestickChart size={13} /> Chart
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-bull"
                        onClick={() => openTradeDrawer(o.symbol, "BUY")}
                      >
                        Buy {o.symbol}
                      </button>
                    </div>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </>
  );
}
