"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Plus,
  Upload,
  ArrowUpRight,
  CandlestickChart,
  Pencil,
  Trash2,
  RefreshCw,
} from "lucide-react";
import { api } from "@/lib/api";
import { useTerminal } from "@/components/TerminalContext";
import { EquityCurveChart } from "@/components/EquityCurveChart";
import { AddPositionModal, CsvImportModal } from "@/components/PortfolioModals";
import {
  AssetAdvice,
  EquityCurvePoint,
  Holding,
  NewsBriefResponse,
  PortfolioSummary,
} from "@/lib/types";
import {
  formatCurrency,
  formatNativePrice,
  formatQty,
  formatSignedCurrency,
  formatSignedPct,
  ratingTone,
  isLiveDataSource,
  dataSourceLabel,
} from "@/lib/format";

const ALLOC_COLORS: Record<string, string> = {
  US: "var(--mkt-us)",
  HK: "var(--mkt-hk)",
  CRYPTO: "var(--mkt-crypto)",
  CASH: "var(--ink-muted)",
};

export default function OverviewPage() {
  const router = useRouter();
  const {
    quotes,
    baseCurrency,
    fxUsdHkd,
    openTradeDrawer,
    portfolioVersion,
    bumpPortfolioVersion,
  } = useTerminal();

  const [summary, setSummary] = useState<PortfolioSummary | null>(null);
  const [curve, setCurve] = useState<EquityCurvePoint[]>([]);
  const [curveDays, setCurveDays] = useState<number>(90);
  const [adviceMap, setAdviceMap] = useState<Record<string, AssetAdvice>>({});
  const [newsBrief, setNewsBrief] = useState<NewsBriefResponse | null>(null);
  const [marketFilter, setMarketFilter] = useState<string>("ALL");
  const [searchText, setSearchText] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [addModalOpen, setAddModalOpen] = useState<boolean>(false);
  const [editingHolding, setEditingHolding] = useState<Holding | null>(null);
  const [csvModalOpen, setCsvModalOpen] = useState<boolean>(false);
  const [rebuildingCurve, setRebuildingCurve] = useState<boolean>(false);

  const loadData = useCallback(async () => {
    try {
      const [sum, eq, adv, news] = await Promise.all([
        api.getPortfolioSummary(false),
        api.getEquityCurve(curveDays),
        api.getPortfolioAdvice(false),
        api.getNewsBrief({ portfolioOnly: false }),
      ]);
      setSummary(sum);
      setCurve(eq);
      const map: Record<string, AssetAdvice> = {};
      for (const r of adv.recommendations) map[r.symbol] = r;
      setAdviceMap(map);
      setNewsBrief(news);
    } catch {
      // retryable via refresh button
    } finally {
      setLoading(false);
    }
  }, [curveDays]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.getPortfolioSummary(false),
      api.getEquityCurve(curveDays),
      api.getPortfolioAdvice(false),
      api.getNewsBrief({ portfolioOnly: false }),
    ])
      .then(([sum, eq, adv, news]) => {
        if (cancelled) return;
        setSummary(sum);
        setCurve(eq);
        const map: Record<string, AssetAdvice> = {};
        for (const r of adv.recommendations) map[r.symbol] = r;
        setAdviceMap(map);
        setNewsBrief(news);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [curveDays, portfolioVersion]);

  // Overlay live SSE quote ticks onto holdings and top-line P/L without waiting for full refetch
  const liveComputed = useMemo(() => {
    if (!summary) return null;
    const fx = fxUsdHkd || summary.fx_usd_hkd;
    let investedUsd = 0;
    let dayPnlUsd = 0;

    const holdings = summary.holdings.map((h) => {
      const liveQ = quotes[h.symbol];
      const price = liveQ ? liveQ.price : h.current_price;
      const prevClose = liveQ ? liveQ.prev_close : h.prev_close;
      const rate = h.currency === "HKD" ? 1 / fx : 1;
      const mvNative = h.quantity * price;
      const cbNative = h.quantity * h.avg_cost;
      const mvUsd = mvNative * rate;
      const cbUsd = cbNative * rate;
      const pnlUsd = mvUsd - cbUsd;
      const pnlPct = h.avg_cost > 0 ? ((price / h.avg_cost) - 1) * 100 : 0;
      const hDayUsd = h.quantity * (price - prevClose) * rate;
      const hDayPct = prevClose > 0 ? ((price / prevClose) - 1) * 100 : 0;

      investedUsd += mvUsd;
      dayPnlUsd += hDayUsd;

      return {
        ...h,
        current_price: price,
        market_value_native: mvNative,
        market_value_usd: mvUsd,
        unrealized_pnl_usd: pnlUsd,
        unrealized_pnl_pct: pnlPct,
        day_change_usd: hDayUsd,
        day_change_pct: hDayPct,
        data_source: liveQ?.data_source || h.data_source,
      };
    });

    const totalCashUsd = summary.cash_usd + summary.cash_hkd / fx;
    const totalEquityUsd = investedUsd + totalCashUsd;
    const unrealizedUsd = investedUsd - summary.cost_basis_usd;
    const unrealizedPct = summary.cost_basis_usd > 0 ? (unrealizedUsd / summary.cost_basis_usd) * 100 : 0;
    const prevEquity = totalEquityUsd - dayPnlUsd;
    const dayPnlPct = prevEquity > 0 ? (dayPnlUsd / prevEquity) * 100 : 0;

    const withWeight = holdings.map((h) => ({
      ...h,
      weight_pct: totalEquityUsd > 0 ? (h.market_value_usd / totalEquityUsd) * 100 : 0,
    }));

    return {
      ...summary,
      fx_usd_hkd: fx,
      total_equity_usd: totalEquityUsd,
      invested_value_usd: investedUsd,
      total_cash_usd: totalCashUsd,
      unrealized_pnl_usd: unrealizedUsd,
      unrealized_pnl_pct: unrealizedPct,
      total_pnl_usd: unrealizedUsd + summary.realized_pnl_usd,
      day_pnl_usd: dayPnlUsd,
      day_pnl_pct: dayPnlPct,
      holdings: withWeight,
    };
  }, [summary, quotes, fxUsdHkd]);

  const filteredHoldings = useMemo(() => {
    if (!liveComputed) return [];
    return liveComputed.holdings.filter((h) => {
      if (marketFilter !== "ALL" && h.market !== marketFilter) return false;
      if (searchText.trim()) {
        const q = searchText.trim().toLowerCase();
        return h.symbol.toLowerCase().includes(q) || h.name.toLowerCase().includes(q) || h.sector.toLowerCase().includes(q);
      }
      return true;
    });
  }, [liveComputed, marketFilter, searchText]);

  const topActionCalls = useMemo(() => {
    const all = Object.values(adviceMap);
    return all
      .filter((a) => a.action !== "HOLD")
      .sort((a, b) => Math.abs(b.composite_score) - Math.abs(a.composite_score))
      .slice(0, 4);
  }, [adviceMap]);

  const handleDelete = async (h: Holding) => {
    if (!window.confirm(`Remove ${h.symbol} from your tracked portfolio?`)) return;
    try {
      await api.deleteHolding(h.id);
      bumpPortfolioVersion();
    } catch {
      // ignore
    }
  };

  if (loading && !liveComputed) {
    return (
      <>
        <div className="page-header">
          <div>
            <h1 className="page-title">Portfolio Overview</h1>
            <p className="page-subtitle">Loading multi-market positions and analytics...</p>
          </div>
        </div>
        <div className="kpi-grid">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="skeleton" style={{ height: 102 }} />
          ))}
        </div>
        <div className="skeleton" style={{ height: 320 }} />
      </>
    );
  }

  const s = liveComputed;
  if (!s) return null;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Portfolio Overview</h1>
          <p className="page-subtitle">
            Multi-currency live P&amp;L across US Equities, HKEX, and Crypto · FX USD/HKD{" "}
            <span className="mono">{s.fx_usd_hkd.toFixed(4)}</span>
          </p>
        </div>
        <div className="header-actions">
          <button id="btn-import-csv" type="button" className="btn" onClick={() => setCsvModalOpen(true)}>
            <Upload size={14} /> Import CSV
          </button>
          <button
            id="btn-add-position"
            type="button"
            className="btn"
            onClick={() => {
              setEditingHolding(null);
              setAddModalOpen(true);
            }}
          >
            <Plus size={14} /> Add Position
          </button>
          <button
            id="btn-quick-trade"
            type="button"
            className="btn btn-primary"
            onClick={() => openTradeDrawer(s.holdings[0]?.symbol || "NVDA", "BUY")}
          >
            <CandlestickChart size={14} /> Quick Trade
          </button>
        </div>
      </div>

      {/* Primary KPI Strip */}
      <section className="kpi-grid" aria-label="Portfolio key metrics">
        <div className="kpi-card">
          <span className="kpi-label">Total Portfolio Equity ({baseCurrency})</span>
          <span className="kpi-value mono">{formatCurrency(s.total_equity_usd, baseCurrency, s.fx_usd_hkd)}</span>
          <span className="kpi-sub">
            <span>Invested {formatCurrency(s.invested_value_usd, baseCurrency, s.fx_usd_hkd, true)}</span>
            <span>·</span>
            <span>Cash {formatCurrency(s.total_cash_usd, baseCurrency, s.fx_usd_hkd, true)}</span>
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Unrealized P&amp;L</span>
          <span className={`kpi-value mono ${s.unrealized_pnl_usd >= 0 ? "txt-bull" : "txt-bear"}`}>
            {formatSignedCurrency(s.unrealized_pnl_usd, baseCurrency, s.fx_usd_hkd)}
          </span>
          <span className="kpi-sub">
            <span className={`mono ${s.unrealized_pnl_pct >= 0 ? "txt-bull" : "txt-bear"}`}>
              {formatSignedPct(s.unrealized_pnl_pct)}
            </span>
            <span>·</span>
            <span>Realized {formatSignedCurrency(s.realized_pnl_usd, baseCurrency, s.fx_usd_hkd)}</span>
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Day P&amp;L (Live)</span>
          <span className={`kpi-value mono ${s.day_pnl_usd >= 0 ? "txt-bull" : "txt-bear"}`}>
            {formatSignedCurrency(s.day_pnl_usd, baseCurrency, s.fx_usd_hkd)}
          </span>
          <span className="kpi-sub">
            <span className={`mono ${s.day_pnl_pct >= 0 ? "txt-bull" : "txt-bear"}`}>
              {formatSignedPct(s.day_pnl_pct)}
            </span>
            <span>·</span>
            <span>{s.holdings_count} active positions</span>
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Positions In Profit</span>
          <span className="kpi-value mono">{s.win_rate_pct.toFixed(1)}%</span>
          <span className="kpi-sub">
            {s.best_performer ? (
              <>
                <span>Top:</span>
                <strong className="mono txt-bull">
                  {s.best_performer.symbol} {formatSignedPct(s.best_performer.pnl_pct, 1)}
                </strong>
              </>
            ) : (
              <span>No positions held</span>
            )}
          </span>
        </div>
      </section>

      {/* Equity Curve + Allocation & Intelligence Sidebar */}
      <section className="grid-main-side">
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Portfolio Equity vs S&amp;P 500</h2>
              <div className="panel-meta">Transaction-replayed daily snapshots · Time-Weighted Return (TWR)</div>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <button
                id="btn-rebuild-snapshots"
                type="button"
                className="btn btn-xs"
                disabled={rebuildingCurve}
                onClick={async () => {
                  setRebuildingCurve(true);
                  try {
                    await api.capturePortfolioSnapshot(true);
                    const eq = await api.getEquityCurve(curveDays, false);
                    setCurve(eq);
                    bumpPortfolioVersion();
                  } catch {
                    // ignore
                  } finally {
                    setRebuildingCurve(false);
                  }
                }}
                title="Rebuild daily historical snapshots from transactions"
              >
                <RefreshCw size={11} className={rebuildingCurve ? "spin" : ""} />
                <span>{rebuildingCurve ? "Rebuilding..." : "Rebuild"}</span>
              </button>
              <div className="segmented">
                {[30, 60, 90, 180].map((d) => (
                  <button
                    key={d}
                    type="button"
                    className={`seg-btn mono ${curveDays === d ? "active" : ""}`}
                    onClick={() => setCurveDays(d)}
                  >
                    {d}D
                  </button>
                ))}
              </div>
            </div>
          </div>
          <div className="panel-pad">
            <EquityCurveChart data={curve} baseCurrency={baseCurrency} fxUsdHkd={s.fx_usd_hkd} />
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {/* Cross-Market Allocation */}
          <div className="panel panel-pad">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h2 className="panel-title">Market Allocation</h2>
              <span className="panel-meta mono">
                USD ${s.cash_usd.toLocaleString("en-US", { maximumFractionDigits: 0 })} · HKD HK$
                {s.cash_hkd.toLocaleString("en-US", { maximumFractionDigits: 0 })}
              </span>
            </div>
            <div className="alloc-bar">
              {s.allocation_by_market.map((sl) => (
                <div
                  key={sl.key}
                  className="alloc-seg"
                  style={{
                    width: `${sl.weight_pct}%`,
                    background: ALLOC_COLORS[sl.key] || "var(--accent)",
                  }}
                  title={`${sl.label}: ${sl.weight_pct}%`}
                />
              ))}
            </div>
            <div className="alloc-legend">
              {s.allocation_by_market.map((sl) => (
                <div key={sl.key} className="alloc-legend-item">
                  <span className="alloc-swatch" style={{ background: ALLOC_COLORS[sl.key] || "var(--accent)" }} />
                  <span>{sl.label}</span>
                  <strong className="mono" style={{ color: "var(--ink-primary)" }}>
                    {sl.weight_pct.toFixed(1)}%
                  </strong>
                </div>
              ))}
            </div>
          </div>

          {/* Priority Quant Advisor Signals */}
          <div className="panel">
            <div className="panel-header">
              <h2 className="panel-title">Priority Quant Signals</h2>
              <Link href="/advisor" className="btn btn-ghost btn-xs">
                Full Advisor <ArrowUpRight size={12} />
              </Link>
            </div>
            <div style={{ display: "flex", flexDirection: "column" }}>
              {topActionCalls.length === 0 ? (
                <div className="panel-pad txt-muted" style={{ fontSize: 12.5 }}>
                  All holdings currently rated HOLD within target risk caps.
                </div>
              ) : (
                topActionCalls.map((rec) => (
                  <div
                    key={rec.symbol}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      padding: "10px 18px",
                      borderBottom: "1px solid var(--border)",
                      gap: 10,
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                        <span className="mono" style={{ fontWeight: 600 }}>{rec.symbol}</span>
                        <span className={`badge badge-${ratingTone(rec.action)}`}>{rec.action}</span>
                        <span className="mono txt-muted" style={{ fontSize: 11 }}>
                          {rec.composite_score > 0 ? `+${rec.composite_score}` : rec.composite_score}
                        </span>
                      </div>
                      <div
                        className="txt-sec"
                        style={{
                          fontSize: 11.5,
                          marginTop: 2,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {rec.bullish_drivers[0]}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-xs"
                      onClick={() =>
                        openTradeDrawer(
                          rec.symbol,
                          rec.action === "SELL" || rec.action === "TRIM" ? "SELL" : "BUY"
                        )
                      }
                    >
                      Trade
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Condensed Market Pulse */}
          {newsBrief && (
            <div className="panel panel-pad" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <h2 className="panel-title">Condensed News Pulse</h2>
                <Link href="/news" className="btn btn-ghost btn-xs">
                  Briefings <ArrowUpRight size={12} />
                </Link>
              </div>
              <p className="txt-sec" style={{ fontSize: 12.5, lineHeight: 1.55 }}>
                {newsBrief.market_pulse}
              </p>
              <div className="txt-muted" style={{ fontSize: 11.5 }}>
                {newsBrief.portfolio_impact_summary}
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Holdings Ledger */}
      <section className="panel" aria-label="Portfolio holdings ledger">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Portfolio Holdings ({filteredHoldings.length})</h2>
            <div className="panel-meta">Prices stream in native currency; totals convert live to {baseCurrency}</div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <div className="segmented">
              {["ALL", "US", "HK", "CRYPTO"].map((m) => (
                <button
                  key={m}
                  type="button"
                  className={`seg-btn ${marketFilter === m ? "active" : ""}`}
                  onClick={() => setMarketFilter(m)}
                >
                  {m}
                </button>
              ))}
            </div>
            <input
              type="search"
              className="input"
              style={{ width: 170, padding: "5px 10px", fontSize: 12.5 }}
              placeholder="Filter ticker or sector..."
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
            />
            <button type="button" className="btn btn-sm" onClick={loadData} title="Refresh portfolio">
              <RefreshCw size={13} />
            </button>
          </div>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Asset</th>
                <th className="num">Qty</th>
                <th className="num">Avg Cost</th>
                <th className="num">Live Price</th>
                <th className="num">Day</th>
                <th className="num">Value ({baseCurrency})</th>
                <th className="num">Unrealized P&amp;L</th>
                <th className="num">Weight</th>
                <th>Quant Signal</th>
                <th className="num">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredHoldings.length === 0 ? (
                <tr>
                  <td colSpan={10} style={{ textAlign: "center", padding: 32, color: "var(--ink-muted)" }}>
                    No matching holdings. Add a position manually, import a CSV, or place a paper trade.
                  </td>
                </tr>
              ) : (
                filteredHoldings.map((h) => {
                  const rec = adviceMap[h.symbol];
                  return (
                    <tr key={h.id}>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <button
                            type="button"
                            className="mono"
                            style={{
                              background: "none",
                              border: "none",
                              fontWeight: 600,
                              fontSize: 13.5,
                              cursor: "pointer",
                              color: "var(--ink-primary)",
                            }}
                            onClick={() => router.push(`/trade?symbol=${encodeURIComponent(h.symbol)}`)}
                          >
                            {h.symbol}
                          </button>
                          <span className={`badge badge-${h.market.toLowerCase()}`}>{h.market}</span>
                          <span
                            className={`badge ${isLiveDataSource(h.data_source) ? "badge-bull" : "badge-hold"}`}
                            title={`Data source: ${h.data_source.toUpperCase()}`}
                          >
                            {dataSourceLabel(h.data_source)}
                          </span>
                        </div>
                        <div className="txt-muted" style={{ fontSize: 11.5 }}>{h.name}</div>
                      </td>
                      <td className="num mono">{formatQty(h.quantity)}</td>
                      <td className="num mono txt-sec">{formatNativePrice(h.avg_cost, h.currency)}</td>
                      <td className="num mono" style={{ fontWeight: 600 }}>
                        {formatNativePrice(h.current_price, h.currency)}
                      </td>
                      <td className={`num mono ${h.day_change_pct >= 0 ? "txt-bull" : "txt-bear"}`}>
                        {formatSignedPct(h.day_change_pct)}
                      </td>
                      <td className="num mono" style={{ fontWeight: 500 }}>
                        {formatCurrency(h.market_value_usd, baseCurrency, s.fx_usd_hkd)}
                      </td>
                      <td className={`num mono ${h.unrealized_pnl_usd >= 0 ? "txt-bull" : "txt-bear"}`}>
                        <div style={{ fontWeight: 600 }}>
                          {formatSignedCurrency(h.unrealized_pnl_usd, baseCurrency, s.fx_usd_hkd)}
                        </div>
                        <div style={{ fontSize: 11 }}>{formatSignedPct(h.unrealized_pnl_pct)}</div>
                      </td>
                      <td className="num mono txt-sec">{h.weight_pct.toFixed(1)}%</td>
                      <td>
                        {rec ? (
                          <Link href={`/advisor?symbol=${encodeURIComponent(h.symbol)}`}>
                            <span className={`badge badge-${ratingTone(rec.action)}`}>{rec.action}</span>
                          </Link>
                        ) : (
                          <span className="txt-muted">—</span>
                        )}
                      </td>
                      <td className="num">
                        <div style={{ display: "inline-flex", gap: 4 }}>
                          <button
                            type="button"
                            className="btn btn-xs"
                            style={{ color: "var(--bull)" }}
                            onClick={() => openTradeDrawer(h.symbol, "BUY")}
                          >
                            Buy
                          </button>
                          <button
                            type="button"
                            className="btn btn-xs"
                            style={{ color: "var(--bear)" }}
                            onClick={() => openTradeDrawer(h.symbol, "SELL")}
                          >
                            Sell
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-xs"
                            title="Edit cost basis / quantity"
                            onClick={() => {
                              setEditingHolding(h);
                              setAddModalOpen(true);
                            }}
                          >
                            <Pencil size={12} />
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-xs"
                            title="Delete holding"
                            onClick={() => handleDelete(h)}
                          >
                            <Trash2 size={12} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      <AddPositionModal
        open={addModalOpen}
        editing={editingHolding}
        onClose={() => setAddModalOpen(false)}
        onSaved={() => bumpPortfolioVersion()}
      />
      <CsvImportModal
        open={csvModalOpen}
        onClose={() => setCsvModalOpen(false)}
        onImported={() => bumpPortfolioVersion()}
      />
    </>
  );
}
