"use client";

import React, { useEffect, useState } from "react";
import { X, AlertTriangle, CheckCircle2, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { useTerminal } from "./TerminalContext";
import { OrderPreview } from "@/lib/types";
import { formatCurrency, formatNativePrice, formatSignedPct } from "@/lib/format";

export function TradeDrawer() {
  const { tradeDrawer } = useTerminal();
  if (!tradeDrawer) return null;
  const drawerKey = `${tradeDrawer.symbol}-${tradeDrawer.side}-${tradeDrawer.suggestedQty ?? ""}`;
  return (
    <TradeDrawerContent
      key={drawerKey}
      symbol={tradeDrawer.symbol}
      initialSide={tradeDrawer.side}
      suggestedQty={tradeDrawer.suggestedQty}
    />
  );
}

function TradeDrawerContent({
  symbol,
  initialSide,
  suggestedQty,
}: {
  symbol: string;
  initialSide: "BUY" | "SELL";
  suggestedQty?: number;
}) {
  const {
    closeTradeDrawer,
    quotes,
    baseCurrency,
    fxUsdHkd,
    integrationStatus,
    bumpPortfolioVersion,
  } = useTerminal();

  const defaultQty =
    suggestedQty && suggestedQty > 0
      ? String(suggestedQty)
      : symbol.endsWith(".HK")
        ? "100"
        : symbol.endsWith("-USD")
          ? "0.05"
          : "10";

  const [side, setSide] = useState<"BUY" | "SELL">(initialSide);
  const [orderType, setOrderType] = useState<"MARKET" | "LIMIT">("MARKET");
  const [broker, setBroker] = useState<"paper" | "alpaca">("paper");
  const [quantity, setQuantity] = useState<string>(defaultQty);
  const [limitPrice, setLimitPrice] = useState<string>("");
  const [notes, setNotes] = useState<string>("");
  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const liveQuote = symbol ? quotes[symbol] : undefined;

  useEffect(() => {
    if (!symbol) return;
    const qtyNum = parseFloat(quantity);
    const limNum = orderType === "LIMIT" ? parseFloat(limitPrice) : undefined;
    if (orderType === "LIMIT" && qtyNum > 0 && (!limNum || limNum <= 0)) {
      return;
    }

    let cancelled = false;
    const timer = setTimeout(() => {
      if (!qtyNum || qtyNum <= 0) {
        setPreview(null);
        setLoadingPreview(false);
        return;
      }
      setLoadingPreview(true);
      api
        .previewOrder({
          symbol,
          side,
          order_type: orderType,
          quantity: qtyNum,
          limit_price: limNum,
          broker,
          notes,
        })
        .then((p) => {
          if (!cancelled) {
            setPreview(p);
            setError(null);
          }
        })
        .catch((err) => {
          if (!cancelled) setError(err instanceof Error ? err.message : "Failed to preview order");
        })
        .finally(() => {
          if (!cancelled) setLoadingPreview(false);
        });
    }, 180);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [symbol, side, orderType, quantity, limitPrice, broker, notes]);

  const refPrice = liveQuote?.price ?? preview?.reference_price ?? 0;
  const currency = liveQuote?.currency ?? preview?.currency ?? (symbol.endsWith(".HK") ? "HKD" : "USD");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const qtyNum = parseFloat(quantity);
    if (!qtyNum || qtyNum <= 0) return;
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const order = await api.placeOrder({
        symbol,
        side,
        order_type: orderType,
        quantity: qtyNum,
        limit_price: orderType === "LIMIT" ? parseFloat(limitPrice) : undefined,
        broker,
        notes,
      });
      bumpPortfolioVersion();
      setSuccessMsg(
        order.status === "FILLED"
          ? `${order.side} ${order.quantity} ${order.symbol} filled at ${formatNativePrice(
              order.filled_price ?? refPrice,
              order.currency
            )}`
          : `Limit order #${order.id} placed (${order.status}) at ${formatNativePrice(
              order.limit_price ?? refPrice,
              order.currency
            )}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Order execution failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="overlay-backdrop" onClick={closeTradeDrawer} role="dialog" aria-modal="true" aria-label="Order ticket">
      <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
        <div className="panel-header">
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className="mono" style={{ fontSize: 16, fontWeight: 700 }}>{symbol}</span>
              <span className={`badge badge-${(preview?.market || liveQuote?.market || "US").toLowerCase()}`}>
                {preview?.market || liveQuote?.market || "US"}
              </span>
            </div>
            <div className="panel-meta">{preview?.name || liveQuote?.name || "Quick Order Ticket"}</div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={closeTradeDrawer} aria-label="Close drawer">
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {/* Live Quote Banner */}
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "baseline",
              padding: "12px 14px",
              background: "var(--bg-surface-raised)",
              borderRadius: "var(--radius-sm)",
              border: "1px solid var(--border)",
            }}
          >
            <div>
              <div className="kpi-label">Live Reference Price</div>
              <div className="mono" style={{ fontSize: 22, fontWeight: 600, marginTop: 2 }}>
                {refPrice > 0 ? formatNativePrice(refPrice, currency) : "—"}
              </div>
            </div>
            {liveQuote && (
              <div style={{ textAlign: "right" }}>
                <div className={`mono ${liveQuote.change_pct >= 0 ? "txt-bull" : "txt-bear"}`} style={{ fontSize: 13, fontWeight: 600 }}>
                  {formatSignedPct(liveQuote.change_pct)}
                </div>
                <div className="txt-muted" style={{ fontSize: 11 }}>
                  {liveQuote.data_source.toUpperCase()}
                </div>
              </div>
            )}
          </div>

          {/* Buy / Sell Segmented Switch */}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <button
              id="drawer-side-buy"
              type="button"
              className={`btn ${side === "BUY" ? "btn-bull" : ""}`}
              onClick={() => setSide("BUY")}
            >
              Buy {symbol}
            </button>
            <button
              id="drawer-side-sell"
              type="button"
              className={`btn ${side === "SELL" ? "btn-bear" : ""}`}
              onClick={() => setSide("SELL")}
            >
              Sell {symbol}
            </button>
          </div>

          {/* Order Type + Broker */}
          <div className="grid-2" style={{ gap: 10 }}>
            <div className="field">
              <label className="field-label" htmlFor="drawer-order-type">Order Type</label>
              <select
                id="drawer-order-type"
                className="select"
                value={orderType}
                onChange={(e) => {
                  const val = e.target.value as "MARKET" | "LIMIT";
                  setOrderType(val);
                  if (val === "LIMIT" && !limitPrice && refPrice > 0) {
                    setLimitPrice(String(refPrice));
                  }
                }}
              >
                <option value="MARKET">Market</option>
                <option value="LIMIT">Limit</option>
              </select>
            </div>
            <div className="field">
              <label className="field-label" htmlFor="drawer-broker">Execution Venue</label>
              <select
                id="drawer-broker"
                className="select"
                value={broker}
                onChange={(e) => setBroker(e.target.value as "paper" | "alpaca")}
              >
                <option value="paper">Paper Ledger (Instant)</option>
                <option value="alpaca" disabled={!integrationStatus?.alpaca_configured || symbol.endsWith(".HK")}>
                  Alpaca {integrationStatus?.alpaca_paper ? "(Paper)" : "(Live)"}
                  {!integrationStatus?.alpaca_configured ? " — Not Configured" : ""}
                </option>
              </select>
            </div>
          </div>

          {/* Quantity + Quick Presets */}
          <div className="field">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <label className="field-label" htmlFor="drawer-qty">Quantity ({symbol.endsWith("-USD") ? "Coins" : "Shares"})</label>
              {preview && (
                <span className="txt-muted mono" style={{ fontSize: 11 }}>
                  Held: {preview.available_shares}
                </span>
              )}
            </div>
            <input
              id="drawer-qty"
              type="number"
              step="any"
              min="0"
              className="input mono"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              required
            />
            {side === "SELL" && preview && preview.available_shares > 0 && (
              <div style={{ display: "flex", gap: 6, marginTop: 4 }}>
                {[0.25, 0.5, 1].map((pct) => (
                  <button
                    key={pct}
                    type="button"
                    className="btn btn-xs"
                    onClick={() => setQuantity(String(Number((preview.available_shares * pct).toFixed(4))))}
                  >
                    {pct * 100}%
                  </button>
                ))}
              </div>
            )}
            {side === "BUY" && refPrice > 0 && (
              <div style={{ display: "flex", gap: 6, marginTop: 4 }}>
                {[1000, 2500, 5000].map((usdAmt) => {
                  const nativeAmt = currency === "HKD" ? usdAmt * fxUsdHkd : usdAmt;
                  const calcQty = symbol.endsWith("-USD")
                    ? Number((nativeAmt / refPrice).toFixed(4))
                    : Math.max(1, Math.floor(nativeAmt / refPrice));
                  return (
                    <button
                      key={usdAmt}
                      type="button"
                      className="btn btn-xs mono"
                      onClick={() => setQuantity(String(calcQty))}
                    >
                      ~${usdAmt.toLocaleString()}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {orderType === "LIMIT" && (
            <div className="field">
              <label className="field-label" htmlFor="drawer-limit">Limit Price ({currency})</label>
              <input
                id="drawer-limit"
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

          <div className="field">
            <label className="field-label" htmlFor="drawer-notes">Trade Thesis / Note (Optional)</label>
            <input
              id="drawer-notes"
              type="text"
              className="input"
              placeholder="e.g., Breakout add above EMA20"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          {/* Preview Breakdown */}
          {preview && (
            <div
              style={{
                padding: 14,
                background: "var(--bg-surface-raised)",
                borderRadius: "var(--radius-sm)",
                border: "1px solid var(--border)",
                display: "flex",
                flexDirection: "column",
                gap: 8,
                fontSize: 12.5,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="txt-sec">Estimated Notional</span>
                <span className="mono">{formatNativePrice(preview.estimated_notional_native, preview.currency)}</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="txt-sec">Estimated Fees</span>
                <span className="mono">{formatNativePrice(preview.estimated_fees_native, preview.currency)}</span>
              </div>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  paddingTop: 8,
                  borderTop: "1px solid var(--border)",
                  fontWeight: 600,
                }}
              >
                <span>Estimated Total ({baseCurrency})</span>
                <span className="mono">{formatCurrency(preview.estimated_total_usd, baseCurrency, fxUsdHkd)}</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }}>
                <span className="txt-muted">Available Cash ({baseCurrency})</span>
                <span className="mono txt-sec">{formatCurrency(preview.available_cash_usd, baseCurrency, fxUsdHkd)}</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }}>
                <span className="txt-muted">Projected Portfolio Weight</span>
                <span className="mono txt-sec">{preview.projected_weight_pct.toFixed(1)}%</span>
              </div>
              {preview.suggested_stop_loss && preview.suggested_take_profit && (
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    fontSize: 11.5,
                    paddingTop: 8,
                    borderTop: "1px solid var(--border)",
                  }}
                >
                  <span className="txt-muted" style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                    <ShieldCheck size={12} /> ATR Risk Guide
                  </span>
                  <span className="mono">
                    <span className="txt-bear">SL {formatNativePrice(preview.suggested_stop_loss, preview.currency)}</span>
                    {" · "}
                    <span className="txt-bull">TP {formatNativePrice(preview.suggested_take_profit, preview.currency)}</span>
                  </span>
                </div>
              )}
            </div>
          )}

          {preview && preview.warnings.length > 0 && (
            <div className="callout callout-warn" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              {preview.warnings.map((w, i) => (
                <div key={i} style={{ display: "flex", gap: 7, alignItems: "flex-start" }}>
                  <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          {error && (
            <div className="callout callout-err">{error}</div>
          )}

          {successMsg && (
            <div className="callout callout-ok" style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <CheckCircle2 size={15} />
              <span>{successMsg}</span>
            </div>
          )}

          <button
            id="drawer-submit-order"
            type="submit"
            disabled={submitting || loadingPreview || (preview !== null && !preview.can_execute)}
            className={`btn ${side === "BUY" ? "btn-bull" : "btn-bear"}`}
            style={{ height: 40, fontSize: 13.5 }}
          >
            {submitting
              ? "Executing Order..."
              : `Confirm ${side} ${quantity || "0"} ${symbol} (${orderType})`}
          </button>
        </form>
      </div>
    </div>
  );
}
