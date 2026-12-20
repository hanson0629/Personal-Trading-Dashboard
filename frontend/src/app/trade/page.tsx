"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Search, Star, XCircle, CheckCircle2, AlertTriangle, ShieldCheck, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import { useTerminal } from "@/components/TerminalContext";
import { QuantChart } from "@/components/QuantChart";
import { TradingViewChart } from "@/components/TradingViewChart";
import {
  AssetAdvice,
  MarketHistoryResponse,
  OrderPreview,
  OrderRecord,
  OrderType,
  Quote,
  SearchInstrument,
  TransactionRecord,
  WatchlistItem,
} from "@/lib/types";
import {
  formatCurrency,
  formatNativePrice,
  formatQty,
  formatSignedCurrency,
  formatSignedPct,
  ratingTone,
} from "@/lib/format";

function TradeTerminalContent() {
  const searchParams = useSearchParams();

  const {
    quotes,
    baseCurrency,
    fxUsdHkd,
    integrationStatus,
    portfolioVersion,
    bumpPortfolioVersion,
  } = useTerminal();

  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const symbol = selectedSymbol ?? (searchParams.get("symbol") || "NVDA");
  const setSymbol = setSelectedSymbol;
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [searchMarket, setSearchMarket] = useState<string>("ALL");
  const [searchResults, setSearchResults] = useState<SearchInstrument[]>([]);
  const [searchOpen, setSearchOpen] = useState<boolean>(false);

  const [quote, setQuote] = useState<Quote | null>(null);
  const [history, setHistory] = useState<MarketHistoryResponse | null>(null);
  const [advice, setAdvice] = useState<AssetAdvice | null>(null);
  const [chartMode, setChartMode] = useState<"quant" | "tradingview">("quant");
  const [bottomTab, setBottomTab] = useState<"orders" | "history" | "quant">("orders");

  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [orders, setOrders] = useState<OrderRecord[]>([]);
  const [transactions, setTransactions] = useState<TransactionRecord[]>([]);

  // Inline Order Ticket State
  const [side, setSide] = useState<"BUY" | "SELL">("BUY");
  const [orderType, setOrderType] = useState<OrderType>("MARKET");
  const [broker, setBroker] = useState<"paper" | "alpaca">("paper");
  const [quantity, setQuantity] = useState<string>("10");
  const [limitPrice, setLimitPrice] = useState<string>("");
  const [stopPrice, setStopPrice] = useState<string>("");
  const [bracketEnabled, setBracketEnabled] = useState<boolean>(false);
  const [stopLossPrice, setStopLossPrice] = useState<string>("");
  const [takeProfitPrice, setTakeProfitPrice] = useState<string>("");
  const [notes, setNotes] = useState<string>("");
  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [syncingOrders, setSyncingOrders] = useState<boolean>(false);
  const [orderError, setOrderError] = useState<string | null>(null);
  const [orderSuccess, setOrderSuccess] = useState<string | null>(null);

  const loadAccountTables = useCallback(async () => {
    try {
      const [wl, ords, txs] = await Promise.all([
        api.getWatchlist(),
        api.getOrders(),
        api.getTransactions(50),
      ]);
      setWatchlist(wl);
      setOrders(ords);
      setTransactions(txs);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.getQuote(symbol),
      api.getHistory(symbol, 180),
      api.getAssetAdvice(symbol, false),
    ])
      .then(([q, hist, adv]) => {
        if (cancelled) return;
        setQuote(q);
        setHistory(hist);
        setAdvice(adv);
        setQuantity(symbol.endsWith(".HK") ? String(q.board_lot || 100) : symbol.endsWith("-USD") ? "0.05" : "10");
        setLimitPrice(String(q.price));
        setStopPrice(String(q.price));
        setBracketEnabled(false);
        setStopLossPrice(adv?.risk.suggested_stop_loss ? String(adv.risk.suggested_stop_loss) : "");
        setTakeProfitPrice(adv?.risk.suggested_take_profit ? String(adv.risk.suggested_take_profit) : "");
        setOrderError(null);
        setOrderSuccess(null);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [symbol]);

  useEffect(() => {
    if (portfolioVersion <= 0) return;
    let cancelled = false;
    Promise.all([
      api.getQuote(symbol),
      api.getHistory(symbol, 180),
      api.getAssetAdvice(symbol, false),
    ])
      .then(([q, hist, adv]) => {
        if (cancelled) return;
        setQuote(q);
        setHistory(hist);
        setAdvice(adv);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [portfolioVersion, symbol]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.getWatchlist(), api.getOrders(), api.getTransactions(50)])
      .then(([wl, ords, txs]) => {
        if (cancelled) return;
        setWatchlist(wl);
        setOrders(ords);
        setTransactions(txs);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [portfolioVersion]);

  // Search debounce
  useEffect(() => {
    if (!searchOpen) return;
    const t = setTimeout(() => {
      api
        .searchInstruments(searchQuery, searchMarket)
        .then((res) => setSearchResults(res.results))
        .catch(() => {});
    }, 150);
    return () => clearTimeout(t);
  }, [searchQuery, searchMarket, searchOpen]);

  // Order preview debounce
  useEffect(() => {
    const qtyNum = parseFloat(quantity);
    const needsLimit = orderType === "LIMIT" || orderType === "STOP_LIMIT";
    const needsStop = orderType === "STOP" || orderType === "STOP_LIMIT";
    const limNum = needsLimit ? parseFloat(limitPrice) : undefined;
    const stpNum = needsStop ? parseFloat(stopPrice) : undefined;
    const slRaw = side === "BUY" && bracketEnabled ? parseFloat(stopLossPrice) : undefined;
    const tpRaw = side === "BUY" && bracketEnabled ? parseFloat(takeProfitPrice) : undefined;
    const slNum = slRaw && slRaw > 0 ? slRaw : undefined;
    const tpNum = tpRaw && tpRaw > 0 ? tpRaw : undefined;
    if (needsLimit && qtyNum > 0 && (!limNum || limNum <= 0)) return;
    if (needsStop && qtyNum > 0 && (!stpNum || stpNum <= 0)) return;

    const timer = setTimeout(() => {
      if (!qtyNum || qtyNum <= 0) {
        setPreview(null);
        return;
      }
      api
        .previewOrder({
          symbol,
          side,
          order_type: orderType,
          quantity: qtyNum,
          limit_price: limNum,
          stop_price: stpNum,
          stop_loss_price: slNum,
          take_profit_price: tpNum,
          broker,
          notes,
        })
        .then((p) => {
          setPreview(p);
          setOrderError(null);
        })
        .catch((err) => setOrderError(err instanceof Error ? err.message : "Preview error"));
    }, 180);
    return () => clearTimeout(timer);
  }, [symbol, side, orderType, quantity, limitPrice, stopPrice, bracketEnabled, stopLossPrice, takeProfitPrice, broker, notes, portfolioVersion]);

  const liveQ = quotes[symbol] || quote;
  const inWatchlist = watchlist.some((w) => w.symbol === symbol);

  const toggleWatchlist = async () => {
    if (inWatchlist) {
      await api.removeFromWatchlist(symbol);
    } else {
      await api.addToWatchlist(symbol);
    }
    loadAccountTables();
  };

  const handlePlaceOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    const qtyNum = parseFloat(quantity);
    if (!qtyNum || qtyNum <= 0) return;
    const needsLimit = orderType === "LIMIT" || orderType === "STOP_LIMIT";
    const needsStop = orderType === "STOP" || orderType === "STOP_LIMIT";
    const slVal = side === "BUY" && bracketEnabled && parseFloat(stopLossPrice) > 0 ? parseFloat(stopLossPrice) : undefined;
    const tpVal = side === "BUY" && bracketEnabled && parseFloat(takeProfitPrice) > 0 ? parseFloat(takeProfitPrice) : undefined;
    setSubmitting(true);
    setOrderError(null);
    setOrderSuccess(null);
    try {
      const ord = await api.placeOrder({
        symbol,
        side,
        order_type: orderType,
        quantity: qtyNum,
        limit_price: needsLimit ? parseFloat(limitPrice) : undefined,
        stop_price: needsStop ? parseFloat(stopPrice) : undefined,
        stop_loss_price: slVal,
        take_profit_price: tpVal,
        broker,
        notes,
      });
      bumpPortfolioVersion();
      const bracketSuffix =
        ord.stop_loss_price || ord.take_profit_price ? " · Bracket legs attached" : "";
      setOrderSuccess(
        ord.status === "FILLED"
          ? `Executed ${ord.side} ${ord.quantity} ${ord.symbol} @ ${formatNativePrice(
              ord.filled_price ?? liveQ?.price ?? 0,
              ord.currency
            )}${bracketSuffix}`
          : `${ord.order_type} order #${ord.id} resting (${ord.status}) @ ${formatNativePrice(
              ord.stop_price ?? ord.limit_price ?? 0,
              ord.currency
            )}${bracketSuffix}`
      );
    } catch (err) {
      setOrderError(err instanceof Error ? err.message : "Failed to submit order");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelOrder = async (orderId: number) => {
    try {
      await api.cancelOrder(orderId);
      bumpPortfolioVersion();
    } catch {
      // ignore
    }
  };

  const handleSyncAlpacaOrders = async () => {
    setSyncingOrders(true);
    try {
      await api.syncAlpacaOrders();
      bumpPortfolioVersion();
    } catch {
      // ignore
    } finally {
      setSyncingOrders(false);
    }
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Real-Time Trade Terminal</h1>
          <p className="page-subtitle">
            Live streaming prices, TradingView &amp; Quantitative overlays, and instant Paper or Alpaca order execution
          </p>
        </div>

        {/* Multi-Market Symbol Search */}
        <div style={{ position: "relative", minWidth: 320, maxWidth: 420, flex: "0 1 380px" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <div style={{ position: "relative", flex: 1 }}>
              <Search
                size={14}
                style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)", color: "var(--ink-muted)" }}
              />
              <input
                id="terminal-symbol-search"
                type="text"
                className="input mono"
                style={{ paddingLeft: 32 }}
                placeholder="Search US, 0700.HK, BTC-USD..."
                value={searchQuery}
                onFocus={() => setSearchOpen(true)}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setSearchOpen(true);
                }}
              />
            </div>
            <select
              className="select"
              style={{ width: 92 }}
              value={searchMarket}
              onChange={(e) => setSearchMarket(e.target.value)}
              aria-label="Filter search market"
            >
              <option value="ALL">All</option>
              <option value="US">US</option>
              <option value="HK">HKEX</option>
              <option value="CRYPTO">Crypto</option>
            </select>
          </div>

          {searchOpen && (
            <div
              className="panel"
              style={{
                position: "absolute",
                top: "calc(100% + 6px)",
                left: 0,
                right: 0,
                maxHeight: 320,
                overflowY: "auto",
                zIndex: 40,
                boxShadow: "var(--shadow-modal)",
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  padding: "8px 12px",
                  borderBottom: "1px solid var(--border)",
                  fontSize: 11,
                  color: "var(--ink-muted)",
                }}
              >
                <span>Select instrument</span>
                <button type="button" className="btn btn-ghost btn-xs" onClick={() => setSearchOpen(false)}>
                  Close
                </button>
              </div>
              {searchResults.map((item) => (
                <button
                  key={item.symbol}
                  type="button"
                  style={{
                    width: "100%",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    padding: "9px 12px",
                    border: "none",
                    borderBottom: "1px solid var(--border)",
                    background: "transparent",
                    cursor: "pointer",
                    textAlign: "left",
                  }}
                  onClick={() => {
                    setSymbol(item.symbol);
                    setSearchQuery("");
                    setSearchOpen(false);
                  }}
                >
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <span className="mono" style={{ fontWeight: 600 }}>{item.symbol}</span>
                      <span className={`badge badge-${item.market.toLowerCase()}`}>{item.market}</span>
                    </div>
                    <div className="txt-muted" style={{ fontSize: 11.5 }}>{item.name}</div>
                  </div>
                  <div style={{ textAlign: "right" }}>
                    <div className="mono" style={{ fontWeight: 600 }}>
                      {formatNativePrice(item.price, item.currency)}
                    </div>
                    <div className={`mono ${item.change_pct >= 0 ? "txt-bull" : "txt-bear"}`} style={{ fontSize: 11 }}>
                      {formatSignedPct(item.change_pct)}
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Main Chart + Order Ticket Grid */}
      <div className="grid-trade">
        {/* Left Column: Quote Header + Chart + Orders/History */}
        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div className="panel">
            {/* Active Instrument Quote Header */}
            <div className="panel-header" style={{ padding: "16px 20px" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span className="mono" style={{ fontSize: 20, fontWeight: 700 }}>{symbol}</span>
                    {liveQ && <span className={`badge badge-${liveQ.market.toLowerCase()}`}>{liveQ.market}</span>}
                    {advice && <span className={`badge badge-${ratingTone(advice.action)}`}>{advice.action}</span>}
                  </div>
                  <div className="panel-meta">
                    {liveQ?.name || "Loading..."}
                    {liveQ && liveQ.board_lot > 1 ? ` · Board Lot: ${liveQ.board_lot} shs` : ""}
                  </div>
                </div>

                {liveQ && (
                  <div style={{ display: "flex", alignItems: "baseline", gap: 10 }}>
                    <span className="mono" style={{ fontSize: 24, fontWeight: 600 }}>
                      {formatNativePrice(liveQ.price, liveQ.currency)}
                    </span>
                    <span
                      className={`mono ${liveQ.change_pct >= 0 ? "txt-bull" : "txt-bear"}`}
                      style={{ fontSize: 13.5, fontWeight: 600 }}
                    >
                      {liveQ.change >= 0 ? "+" : ""}
                      {liveQ.change.toFixed(2)} ({formatSignedPct(liveQ.change_pct)})
                    </span>
                  </div>
                )}
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <div className="segmented">
                  <button
                    id="chart-mode-quant"
                    type="button"
                    className={`seg-btn ${chartMode === "quant" ? "active" : ""}`}
                    onClick={() => setChartMode("quant")}
                  >
                    Quant Chart
                  </button>
                  <button
                    id="chart-mode-tv"
                    type="button"
                    className={`seg-btn ${chartMode === "tradingview" ? "active" : ""}`}
                    onClick={() => setChartMode("tradingview")}
                  >
                    TradingView
                  </button>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={toggleWatchlist}
                  title={inWatchlist ? "Remove from watchlist" : "Add to watchlist"}
                >
                  <Star size={13} fill={inWatchlist ? "var(--amber)" : "none"} color={inWatchlist ? "var(--amber)" : "currentColor"} />
                  <span>{inWatchlist ? "Watching" : "Watch"}</span>
                </button>
              </div>
            </div>

            {/* Chart Viewport */}
            <div className="panel-pad">
              {chartMode === "tradingview" && liveQ ? (
                <div>
                  <TradingViewChart tvSymbol={liveQ.tv_symbol} height={430} />
                  <div className="txt-muted" style={{ fontSize: 11.5, marginTop: 8 }}>
                    Embedded TradingView Advanced Chart ({liveQ.tv_symbol}). Switch to <strong>Quant Chart</strong> to overlay Meridian&apos;s exact EMA/BB &amp; ATR stop/target levels.
                  </div>
                </div>
              ) : history ? (
                <QuantChart
                  bars={history.bars}
                  currency={history.currency}
                  stopLoss={advice?.risk.suggested_stop_loss}
                  takeProfit={advice?.risk.suggested_take_profit}
                />
              ) : (
                <div className="skeleton" style={{ height: 390 }} />
              )}
            </div>
          </div>

          {/* Orders / Executions / Quant Strip Tabs */}
          <div className="panel">
            <div className="panel-header">
              <div className="segmented">
                <button
                  type="button"
                  className={`seg-btn ${bottomTab === "orders" ? "active" : ""}`}
                  onClick={() => setBottomTab("orders")}
                >
                  Orders ({orders.length})
                </button>
                <button
                  type="button"
                  className={`seg-btn ${bottomTab === "history" ? "active" : ""}`}
                  onClick={() => setBottomTab("history")}
                >
                  Trade Ledger ({transactions.length})
                </button>
                <button
                  type="button"
                  className={`seg-btn ${bottomTab === "quant" ? "active" : ""}`}
                  onClick={() => setBottomTab("quant")}
                >
                  {symbol} Quant Profile
                </button>
              </div>
              {bottomTab === "orders" && integrationStatus?.alpaca_configured && (
                <button
                  id="btn-sync-alpaca-orders"
                  type="button"
                  className="btn btn-xs"
                  onClick={handleSyncAlpacaOrders}
                  disabled={syncingOrders}
                >
                  <RefreshCw size={11} /> {syncingOrders ? "Syncing..." : "Sync Alpaca"}
                </button>
              )}
            </div>

            {bottomTab === "orders" && (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Symbol</th>
                      <th>Side / Type</th>
                      <th className="num">Qty</th>
                      <th className="num">Price</th>
                      <th>Status</th>
                      <th>Venue</th>
                      <th className="num">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.length === 0 ? (
                      <tr>
                        <td colSpan={8} style={{ textAlign: "center", padding: 24, color: "var(--ink-muted)" }}>
                          No orders placed yet. Use the ticket on the right to execute a Buy or Sell order.
                        </td>
                      </tr>
                    ) : (
                      orders.slice(0, 20).map((o) => {
                        const legBadge =
                          o.leg_role === "TAKE_PROFIT"
                            ? { label: "TP", cls: "badge-bull" }
                            : o.leg_role === "STOP_LOSS"
                              ? { label: "SL", cls: "badge-sell" }
                              : o.leg_role === "ENTRY"
                                ? { label: "BRACKET", cls: "badge-us" }
                                : null;
                        const priceText = o.filled_price
                          ? formatNativePrice(o.filled_price, o.currency)
                          : o.order_type === "STOP_LIMIT"
                            ? `STP ${formatNativePrice(o.stop_price ?? 0, o.currency)} → LMT ${formatNativePrice(o.limit_price ?? 0, o.currency)}`
                            : o.order_type === "STOP"
                              ? `STP ${formatNativePrice(o.stop_price ?? 0, o.currency)}`
                              : o.limit_price
                                ? `LMT ${formatNativePrice(o.limit_price, o.currency)}`
                                : "MKT";
                        const canCancel = o.status === "OPEN" || o.status === "PENDING_PARENT";
                        return (
                          <tr key={o.id}>
                            <td className="mono txt-muted">#{o.id}</td>
                            <td className="mono" style={{ fontWeight: 600 }}>
                              {o.symbol}
                              {legBadge && (
                                <span
                                  className={`badge ${legBadge.cls}`}
                                  style={{ marginLeft: 6, fontSize: 9.5, padding: "1px 5px" }}
                                >
                                  {legBadge.label}
                                </span>
                              )}
                            </td>
                            <td>
                              <span className={`badge ${o.side === "BUY" ? "badge-bull" : "badge-sell"}`}>{o.side}</span>{" "}
                              <span className="txt-sec" style={{ fontSize: 11.5 }}>{o.order_type}</span>
                            </td>
                            <td className="num mono">{formatQty(o.quantity)}</td>
                            <td className="num mono">
                              <div>{priceText}</div>
                              {(o.stop_loss_price || o.take_profit_price) && (
                                <div className="txt-muted" style={{ fontSize: 10 }}>
                                  {o.stop_loss_price ? `SL ${formatNativePrice(o.stop_loss_price, o.currency)}` : ""}
                                  {o.stop_loss_price && o.take_profit_price ? " · " : ""}
                                  {o.take_profit_price ? `TP ${formatNativePrice(o.take_profit_price, o.currency)}` : ""}
                                </div>
                              )}
                            </td>
                            <td>
                              <span
                                className={`badge ${
                                  o.status === "FILLED"
                                    ? "badge-bull"
                                    : o.status === "OPEN"
                                      ? "badge-hold"
                                      : "badge-neutral"
                                }`}
                              >
                                {o.status === "PENDING_PARENT" ? "PENDING" : o.status}
                              </span>
                            </td>
                            <td className="txt-sec" style={{ textTransform: "uppercase", fontSize: 11 }}>{o.broker}</td>
                            <td className="num">
                              {canCancel ? (
                                <button
                                  type="button"
                                  className="btn btn-xs"
                                  style={{ color: "var(--bear)" }}
                                  onClick={() => handleCancelOrder(o.id)}
                                >
                                  <XCircle size={12} /> Cancel
                                </button>
                              ) : (
                                <span className="txt-muted">—</span>
                              )}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {bottomTab === "history" && (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Symbol</th>
                      <th>Side</th>
                      <th className="num">Qty</th>
                      <th className="num">Fill Price</th>
                      <th className="num">Realized P&amp;L</th>
                      <th>Note</th>
                    </tr>
                  </thead>
                  <tbody>
                    {transactions.slice(0, 20).map((t) => (
                      <tr key={t.id}>
                        <td className="mono txt-muted" style={{ fontSize: 11.5 }}>
                          {t.executed_at.slice(0, 16).replace("T", " ")}
                        </td>
                        <td className="mono" style={{ fontWeight: 600 }}>{t.symbol}</td>
                        <td>
                          <span
                            className={`badge ${
                              t.side === "BUY" || t.side === "DEPOSIT"
                                ? "badge-bull"
                                : t.side === "SELL" || t.side === "WITHDRAW"
                                  ? "badge-sell"
                                  : "badge-neutral"
                            }`}
                          >
                            {t.side}
                          </span>
                        </td>
                        <td className="num mono">{formatQty(t.quantity)}</td>
                        <td className="num mono">{formatNativePrice(t.price, t.currency)}</td>
                        <td
                          className={`num mono ${
                            t.realized_pnl_usd === null
                              ? "txt-muted"
                              : t.realized_pnl_usd >= 0
                                ? "txt-bull"
                                : "txt-bear"
                          }`}
                        >
                          {t.realized_pnl_usd === null
                            ? "—"
                            : formatSignedCurrency(t.realized_pnl_usd, baseCurrency, fxUsdHkd)}
                        </td>
                        <td className="txt-sec" style={{ fontSize: 12, maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis" }}>
                          {t.notes || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {bottomTab === "quant" && advice && (
              <div className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
                  <div style={{ fontSize: 13 }}>{advice.rationale_summary}</div>
                  <span className={`badge badge-${ratingTone(advice.action)}`}>{advice.action}</span>
                </div>
                <div className="grid-3" style={{ gap: 12 }}>
                  <div className="callout">
                    <div className="kpi-label">Technicals</div>
                    <div className="mono" style={{ fontSize: 12, marginTop: 6, lineHeight: 1.7 }}>
                      RSI(14): <strong>{advice.technicals.rsi14}</strong><br />
                      ADX(14): <strong>{advice.technicals.adx14}</strong><br />
                      RVOL: <strong>{advice.technicals.rvol}x</strong><br />
                      3M RS vs {advice.benchmark_symbol}: <strong>{formatSignedPct(advice.technicals.relative_strength_3m_pct)}</strong>
                    </div>
                  </div>
                  <div className="callout">
                    <div className="kpi-label">Risk Ratios</div>
                    <div className="mono" style={{ fontSize: 12, marginTop: 6, lineHeight: 1.7 }}>
                      Sharpe: <strong>{advice.risk.sharpe_ratio}</strong> · Sortino: <strong>{advice.risk.sortino_ratio}</strong><br />
                      Beta: <strong>{advice.risk.beta}x</strong> · Vol: <strong>{advice.risk.annualized_volatility_pct}%</strong><br />
                      Max DD: <strong>-{advice.risk.max_drawdown_pct}%</strong><br />
                      Kelly Target: <strong>{advice.risk.kelly_target_weight_pct}%</strong>
                    </div>
                  </div>
                  <div className="callout">
                    <div className="kpi-label">ATR Trade Levels</div>
                    <div className="mono" style={{ fontSize: 12, marginTop: 6, lineHeight: 1.7 }}>
                      ATR(14): <strong>{formatNativePrice(advice.technicals.atr14, advice.currency)} ({advice.technicals.atr_pct}%)</strong><br />
                      Stop-Loss: <strong className="txt-bear">{formatNativePrice(advice.risk.suggested_stop_loss, advice.currency)}</strong><br />
                      Take-Profit: <strong className="txt-bull">{formatNativePrice(advice.risk.suggested_take_profit, advice.currency)}</strong><br />
                      Risk/Reward: <strong>{advice.risk.risk_reward_ratio}x</strong>
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Order Ticket + Watchlist */}
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="panel">
            <div className="panel-header">
              <h2 className="panel-title">Order Ticket · {symbol}</h2>
              <span className="badge badge-neutral">{broker === "paper" ? "PAPER" : "ALPACA"}</span>
            </div>

            <form onSubmit={handlePlaceOrder} className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 13 }}>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                <button
                  id="ticket-side-buy"
                  type="button"
                  className={`btn ${side === "BUY" ? "btn-bull" : ""}`}
                  onClick={() => setSide("BUY")}
                >
                  Buy
                </button>
                <button
                  id="ticket-side-sell"
                  type="button"
                  className={`btn ${side === "SELL" ? "btn-bear" : ""}`}
                  onClick={() => {
                    setSide("SELL");
                    setBracketEnabled(false);
                  }}
                >
                  Sell
                </button>
              </div>

              <div className="grid-2" style={{ gap: 10 }}>
                <div className="field">
                  <label className="field-label" htmlFor="ticket-type">Order Type</label>
                  <select
                    id="ticket-type"
                    className="select"
                    value={orderType}
                    onChange={(e) => {
                      const val = e.target.value as OrderType;
                      setOrderType(val);
                      const px = liveQ?.price ?? preview?.reference_price ?? 0;
                      if ((val === "LIMIT" || val === "STOP_LIMIT") && !limitPrice && px > 0) {
                        setLimitPrice(String(px));
                      }
                      if ((val === "STOP" || val === "STOP_LIMIT") && !stopPrice && px > 0) {
                        setStopPrice(String(px));
                      }
                    }}
                  >
                    <option value="MARKET">Market</option>
                    <option value="LIMIT">Limit</option>
                    <option value="STOP">Stop (Market)</option>
                    <option value="STOP_LIMIT">Stop-Limit</option>
                  </select>
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="ticket-broker">Venue</label>
                  <select
                    id="ticket-broker"
                    className="select"
                    value={broker}
                    onChange={(e) => setBroker(e.target.value as "paper" | "alpaca")}
                  >
                    <option value="paper">Paper Ledger</option>
                    <option value="alpaca" disabled={!integrationStatus?.alpaca_configured || symbol.endsWith(".HK")}>
                      Alpaca {!integrationStatus?.alpaca_configured ? "(Unconfigured)" : ""}
                    </option>
                  </select>
                </div>
              </div>

              <div className="field">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <label className="field-label" htmlFor="ticket-qty">Quantity</label>
                  {preview && (
                    <span className="txt-muted mono" style={{ fontSize: 11 }}>
                      Held: {formatQty(preview.available_shares)}
                    </span>
                  )}
                </div>
                <input
                  id="ticket-qty"
                  type="number"
                  step="any"
                  min="0"
                  className="input mono"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  required
                />
                {(liveQ?.board_lot ?? preview?.board_lot ?? 1) > 1 && (
                  <div style={{ display: "flex", gap: 6, marginTop: 4, flexWrap: "wrap" }}>
                    {[1, 2, 5].map((lots) => {
                      const lotSz = liveQ?.board_lot ?? preview?.board_lot ?? 100;
                      return (
                        <button
                          key={lots}
                          type="button"
                          className="btn btn-xs mono"
                          onClick={() => setQuantity(String(lots * lotSz))}
                        >
                          {lots} {lots === 1 ? "Lot" : "Lots"}
                        </button>
                      );
                    })}
                    {preview?.rounded_quantity && preview.rounded_quantity !== Number(quantity) && (
                      <button
                        id="ticket-round-lot-btn"
                        type="button"
                        className="btn btn-xs mono"
                        style={{ color: "var(--accent)", borderColor: "var(--accent)" }}
                        onClick={() => setQuantity(String(preview.rounded_quantity))}
                      >
                        Round to {preview.rounded_quantity}
                      </button>
                    )}
                  </div>
                )}
              </div>

              {(orderType === "STOP" || orderType === "STOP_LIMIT") && (
                <div className="field">
                  <label className="field-label" htmlFor="ticket-stop">
                    Stop Trigger Price ({liveQ?.currency || "USD"})
                  </label>
                  <input
                    id="ticket-stop"
                    type="number"
                    step="any"
                    min="0"
                    className="input mono"
                    value={stopPrice}
                    onChange={(e) => setStopPrice(e.target.value)}
                    required
                  />
                </div>
              )}

              {(orderType === "LIMIT" || orderType === "STOP_LIMIT") && (
                <div className="field">
                  <label className="field-label" htmlFor="ticket-limit">
                    Limit Price ({liveQ?.currency || "USD"})
                  </label>
                  <input
                    id="ticket-limit"
                    type="number"
                    step="any"
                    min="0"
                    className="input mono"
                    value={limitPrice}
                    onChange={(e) => setLimitPrice(e.target.value)}
                    required
                  />
                </div>
              )}

              {side === "BUY" && (
                <div
                  style={{
                    padding: 10,
                    borderRadius: "var(--radius-sm)",
                    background: "var(--bg-surface-raised)",
                    border: "1px solid var(--border)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 8,
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, fontWeight: 600, cursor: "pointer" }}>
                      <input
                        id="ticket-bracket-toggle"
                        type="checkbox"
                        checked={bracketEnabled}
                        onChange={(e) => {
                          const checked = e.target.checked;
                          setBracketEnabled(checked);
                          if (checked) {
                            const sugSl = preview?.suggested_stop_loss ?? advice?.risk.suggested_stop_loss;
                            const sugTp = preview?.suggested_take_profit ?? advice?.risk.suggested_take_profit;
                            if (sugSl) setStopLossPrice(String(sugSl));
                            if (sugTp) setTakeProfitPrice(String(sugTp));
                          }
                        }}
                      />
                      Bracket TP / SL (OCO)
                    </label>
                    {bracketEnabled && (
                      <button
                        id="ticket-autofill-atr-btn"
                        type="button"
                        className="btn btn-xs"
                        onClick={() => {
                          const sugSl = preview?.suggested_stop_loss ?? advice?.risk.suggested_stop_loss;
                          const sugTp = preview?.suggested_take_profit ?? advice?.risk.suggested_take_profit;
                          if (sugSl) setStopLossPrice(String(sugSl));
                          if (sugTp) setTakeProfitPrice(String(sugTp));
                        }}
                      >
                        Auto-Fill ATR
                      </button>
                    )}
                  </div>
                  {bracketEnabled && (
                    <div className="grid-2" style={{ gap: 8 }}>
                      <div className="field">
                        <label className="field-label" htmlFor="ticket-sl">
                          Stop-Loss ({liveQ?.currency || "USD"})
                        </label>
                        <input
                          id="ticket-sl"
                          type="number"
                          step="any"
                          min="0"
                          className="input mono"
                          value={stopLossPrice}
                          onChange={(e) => setStopLossPrice(e.target.value)}
                          placeholder="Optional"
                        />
                      </div>
                      <div className="field">
                        <label className="field-label" htmlFor="ticket-tp">
                          Take-Profit ({liveQ?.currency || "USD"})
                        </label>
                        <input
                          id="ticket-tp"
                          type="number"
                          step="any"
                          min="0"
                          className="input mono"
                          value={takeProfitPrice}
                          onChange={(e) => setTakeProfitPrice(e.target.value)}
                          placeholder="Optional"
                        />
                      </div>
                    </div>
                  )}
                </div>
              )}

              <div className="field">
                <label className="field-label" htmlFor="ticket-note">Order Note</label>
                <input
                  id="ticket-note"
                  type="text"
                  className="input"
                  placeholder="Optional trade thesis..."
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
              </div>

              {preview && (
                <div
                  style={{
                    padding: 12,
                    borderRadius: "var(--radius-sm)",
                    background: "var(--bg-surface-raised)",
                    border: "1px solid var(--border)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 6,
                    fontSize: 12,
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span className="txt-sec">Notional ({preview.currency})</span>
                    <span className="mono">{formatNativePrice(preview.estimated_notional_native, preview.currency)}</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span className="txt-sec">Est. Fees</span>
                    <span className="mono">{formatNativePrice(preview.estimated_fees_native, preview.currency)}</span>
                  </div>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      paddingTop: 6,
                      borderTop: "1px solid var(--border)",
                      fontWeight: 600,
                    }}
                  >
                    <span>Total ({baseCurrency})</span>
                    <span className="mono">{formatCurrency(preview.estimated_total_usd, baseCurrency, fxUsdHkd)}</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }}>
                    <span className="txt-muted">Cash Available</span>
                    <span className="mono txt-sec">{formatCurrency(preview.available_cash_usd, baseCurrency, fxUsdHkd)}</span>
                  </div>
                  {(preview.bracket_risk_usd != null || preview.bracket_reward_usd != null) && (
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        fontSize: 11.5,
                        paddingTop: 5,
                        borderTop: "1px solid var(--border)",
                      }}
                    >
                      <span className="txt-muted">Bracket Risk / Reward</span>
                      <span className="mono">
                        {preview.bracket_risk_usd != null && (
                          <span className="txt-bear">-{formatCurrency(preview.bracket_risk_usd, baseCurrency, fxUsdHkd, true)}</span>
                        )}
                        {preview.bracket_risk_usd != null && preview.bracket_reward_usd != null ? " / " : ""}
                        {preview.bracket_reward_usd != null && (
                          <span className="txt-bull">+{formatCurrency(preview.bracket_reward_usd, baseCurrency, fxUsdHkd, true)}</span>
                        )}
                        {preview.bracket_rr_ratio != null ? ` (${preview.bracket_rr_ratio.toFixed(2)}R)` : ""}
                      </span>
                    </div>
                  )}
                  {preview.suggested_stop_loss && preview.suggested_take_profit && (
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }}>
                      <span className="txt-muted" style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                        <ShieldCheck size={12} /> ATR Levels
                      </span>
                      <span className="mono">
                        <span className="txt-bear">{formatNativePrice(preview.suggested_stop_loss, preview.currency)}</span>
                        {" / "}
                        <span className="txt-bull">{formatNativePrice(preview.suggested_take_profit, preview.currency)}</span>
                      </span>
                    </div>
                  )}
                </div>
              )}

              {preview && preview.warnings.length > 0 && (
                <div className="callout callout-warn" style={{ fontSize: 11.5 }}>
                  {preview.warnings.map((w, idx) => (
                    <div key={idx} style={{ display: "flex", gap: 6 }}>
                      <AlertTriangle size={13} style={{ flexShrink: 0, marginTop: 2 }} />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              {orderError && <div className="callout callout-err">{orderError}</div>}
              {orderSuccess && (
                <div className="callout callout-ok" style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  <CheckCircle2 size={14} />
                  <span>{orderSuccess}</span>
                </div>
              )}

              <button
                id="ticket-submit-btn"
                type="submit"
                disabled={submitting || (preview !== null && !preview.can_execute)}
                className={`btn ${side === "BUY" ? "btn-bull" : "btn-bear"}`}
                style={{ height: 38 }}
              >
                {submitting ? "Submitting..." : `Place ${side} ${orderType} Order`}
              </button>
            </form>
          </div>

          {/* Live Multi-Market Watchlist */}
          <div className="panel">
            <div className="panel-header">
              <h2 className="panel-title">Watchlist ({watchlist.length})</h2>
              <span className="panel-meta">Click to chart &amp; trade</span>
            </div>
            <div>
              {watchlist.map((w) => {
                const tick = quotes[w.symbol];
                const px = tick?.price ?? w.price;
                const chg = tick?.change_pct ?? w.change_pct;
                const active = w.symbol === symbol;
                return (
                  <button
                    key={w.symbol}
                    type="button"
                    style={{
                      width: "100%",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      padding: "10px 16px",
                      border: "none",
                      borderBottom: "1px solid var(--border)",
                      background: active ? "var(--bg-surface-raised)" : "transparent",
                      cursor: "pointer",
                      textAlign: "left",
                    }}
                    onClick={() => setSymbol(w.symbol)}
                  >
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        <span className="mono" style={{ fontWeight: 600 }}>{w.symbol}</span>
                        <span className={`badge badge-${w.market.toLowerCase()}`}>{w.market}</span>
                      </div>
                      <div className="txt-muted" style={{ fontSize: 11 }}>{w.name}</div>
                    </div>
                    <div style={{ textAlign: "right" }}>
                      <div className="mono" style={{ fontWeight: 600 }}>{formatNativePrice(px, w.currency)}</div>
                      <div className={`mono ${chg >= 0 ? "txt-bull" : "txt-bear"}`} style={{ fontSize: 11.5 }}>
                        {formatSignedPct(chg)}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

export default function TradePage() {
  return (
    <Suspense fallback={<div className="skeleton" style={{ height: 480 }} />}>
      <TradeTerminalContent />
    </Suspense>
  );
}
