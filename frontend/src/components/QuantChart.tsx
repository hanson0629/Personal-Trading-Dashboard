"use client";

import React, { useMemo, useState } from "react";
import { OHLCVBar } from "@/lib/types";
import { formatNativePrice } from "@/lib/format";

interface Props {
  bars: OHLCVBar[];
  currency: string;
  stopLoss?: number | null;
  takeProfit?: number | null;
}

export function QuantChart({ bars, currency, stopLoss, takeProfit }: Props) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [showBB, setShowBB] = useState(true);

  const visible = useMemo(() => bars.slice(-95), [bars]);

  const layout = useMemo(() => {
    if (visible.length < 5) return null;
    const width = 860;
    const height = 390;
    const padL = 14;
    const padR = 68;
    const padT = 16;
    const priceH = 248;
    const volTop = padT + priceH + 8;
    const volH = 44;
    const rsiTop = volTop + volH + 14;
    const rsiH = 52;
    const plotW = width - padL - padR;

    const prices: number[] = [];
    for (const b of visible) {
      prices.push(b.high, b.low);
      if (showBB && b.bb_upper) prices.push(b.bb_upper);
      if (showBB && b.bb_lower) prices.push(b.bb_lower);
    }
    if (stopLoss) prices.push(stopLoss);
    if (takeProfit) prices.push(takeProfit);

    const minP = Math.min(...prices) * 0.992;
    const maxP = Math.max(...prices) * 1.008;
    const spanP = Math.max(maxP - minP, 1e-4);
    const maxVol = Math.max(...visible.map((b) => b.volume), 1);

    const stepX = plotW / visible.length;
    const xOf = (i: number) => padL + i * stepX + stepX * 0.5;
    const yPrice = (v: number) => padT + (1 - (v - minP) / spanP) * priceH;
    const yRsi = (r: number) => rsiTop + (1 - Math.max(0, Math.min(100, r)) / 100) * rsiH;

    const linePath = (getter: (b: OHLCVBar) => number | null) => {
      let d = "";
      visible.forEach((b, i) => {
        const val = getter(b);
        if (val !== null && !Number.isNaN(val)) {
          d += `${d ? " L" : "M"} ${xOf(i).toFixed(1)} ${yPrice(val).toFixed(1)}`;
        }
      });
      return d;
    };

    const rsiPath = visible
      .map((b, i) => `${i === 0 ? "M" : "L"} ${xOf(i).toFixed(1)} ${yRsi(b.rsi14 ?? 50).toFixed(1)}`)
      .join(" ");

    const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
      const val = minP + t * spanP;
      return { y: yPrice(val), val };
    });

    return {
      width,
      height,
      padL,
      padR,
      padT,
      priceH,
      volTop,
      volH,
      rsiTop,
      rsiH,
      plotW,
      stepX,
      maxVol,
      xOf,
      yPrice,
      yRsi,
      yTicks,
      ema20Path: linePath((b) => b.ema20),
      ema50Path: linePath((b) => b.ema50),
      ema200Path: linePath((b) => b.ema200),
      bbUpPath: linePath((b) => b.bb_upper),
      bbLowPath: linePath((b) => b.bb_lower),
      rsiPath,
    };
  }, [visible, showBB, stopLoss, takeProfit]);

  if (!layout) {
    return <div className="skeleton" style={{ height: 390, width: "100%" }} />;
  }

  const active = hoverIdx !== null ? visible[hoverIdx] : visible[visible.length - 1];
  const candleW = Math.max(2.6, Math.min(7.5, layout.stepX * 0.62));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {/* OHLCV + Indicator Readout Strip */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 10,
          fontSize: 11.5,
        }}
      >
        <div className="mono" style={{ display: "flex", gap: 12, flexWrap: "wrap", color: "var(--ink-secondary)" }}>
          <span style={{ color: "var(--ink-primary)", fontWeight: 600 }}>{active.date}</span>
          <span>O {formatNativePrice(active.open, currency)}</span>
          <span>H {formatNativePrice(active.high, currency)}</span>
          <span>L {formatNativePrice(active.low, currency)}</span>
          <span style={{ color: active.close >= active.open ? "var(--bull)" : "var(--bear)", fontWeight: 600 }}>
            C {formatNativePrice(active.close, currency)}
          </span>
          {active.rsi14 !== null && <span>RSI(14) {active.rsi14.toFixed(1)}</span>}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 12, fontSize: 11 }}>
          <span style={{ color: "var(--accent)" }}>— EMA 20</span>
          <span style={{ color: "var(--amber)" }}>— EMA 50</span>
          <span style={{ color: "var(--ink-muted)" }}>— EMA 200</span>
          <button
            type="button"
            className="btn btn-xs"
            onClick={() => setShowBB((v) => !v)}
          >
            {showBB ? "Hide BB" : "Show BB"}
          </button>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${layout.width} ${layout.height}`}
        style={{ width: "100%", height: "auto", display: "block" }}
        onMouseLeave={() => setHoverIdx(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const relX = ((e.clientX - rect.left) / rect.width) * layout.width;
          const idx = Math.floor((relX - layout.padL) / layout.stepX);
          setHoverIdx(Math.max(0, Math.min(visible.length - 1, idx)));
        }}
      >
        {/* Horizontal Price Grid */}
        {layout.yTicks.map((t, i) => (
          <g key={i}>
            <line
              x1={layout.padL}
              x2={layout.width - layout.padR}
              y1={t.y}
              y2={t.y}
              stroke="var(--border)"
              strokeWidth="1"
            />
            <text
              x={layout.width - layout.padR + 6}
              y={t.y + 3.5}
              fill="var(--ink-muted)"
              fontSize="10"
              fontFamily="var(--font-mono)"
            >
              {t.val >= 1000 ? t.val.toLocaleString("en-US", { maximumFractionDigits: 0 }) : t.val.toFixed(2)}
            </text>
          </g>
        ))}

        {/* Bollinger Bands */}
        {showBB && layout.bbUpPath && (
          <>
            <path d={layout.bbUpPath} fill="none" stroke="var(--border-strong)" strokeWidth="1" strokeDasharray="2 3" />
            <path d={layout.bbLowPath} fill="none" stroke="var(--border-strong)" strokeWidth="1" strokeDasharray="2 3" />
          </>
        )}

        {/* ATR Take Profit & Stop Loss Reference Guides */}
        {takeProfit && (
          <g>
            <line
              x1={layout.padL}
              x2={layout.width - layout.padR}
              y1={layout.yPrice(takeProfit)}
              y2={layout.yPrice(takeProfit)}
              stroke="var(--bull)"
              strokeWidth="1.1"
              strokeDasharray="5 4"
            />
            <text
              x={layout.padL + 6}
              y={layout.yPrice(takeProfit) - 4}
              fill="var(--bull)"
              fontSize="9.5"
              fontFamily="var(--font-mono)"
            >
              ATR TARGET {formatNativePrice(takeProfit, currency)}
            </text>
          </g>
        )}
        {stopLoss && (
          <g>
            <line
              x1={layout.padL}
              x2={layout.width - layout.padR}
              y1={layout.yPrice(stopLoss)}
              y2={layout.yPrice(stopLoss)}
              stroke="var(--bear)"
              strokeWidth="1.1"
              strokeDasharray="5 4"
            />
            <text
              x={layout.padL + 6}
              y={layout.yPrice(stopLoss) - 4}
              fill="var(--bear)"
              fontSize="9.5"
              fontFamily="var(--font-mono)"
            >
              ATR STOP {formatNativePrice(stopLoss, currency)}
            </text>
          </g>
        )}

        {/* Candlesticks + Volume Bars */}
        {visible.map((b, i) => {
          const cx = layout.xOf(i);
          const up = b.close >= b.open;
          const col = up ? "var(--bull)" : "var(--bear)";
          const topY = layout.yPrice(Math.max(b.open, b.close));
          const botY = layout.yPrice(Math.min(b.open, b.close));
          const bodyH = Math.max(1.5, botY - topY);
          const vH = (b.volume / layout.maxVol) * layout.volH;

          return (
            <g key={b.date}>
              <line
                x1={cx}
                x2={cx}
                y1={layout.yPrice(b.high)}
                y2={layout.yPrice(b.low)}
                stroke={col}
                strokeWidth="1.1"
              />
              <rect
                x={cx - candleW / 2}
                y={topY}
                width={candleW}
                height={bodyH}
                fill={col}
                rx="0.8"
              />
              <rect
                x={cx - candleW / 2}
                y={layout.volTop + (layout.volH - vH)}
                width={candleW}
                height={Math.max(1, vH)}
                fill={col}
                opacity="0.32"
              />
            </g>
          );
        })}

        {/* EMA Curves */}
        {layout.ema200Path && <path d={layout.ema200Path} fill="none" stroke="var(--ink-muted)" strokeWidth="1.3" />}
        {layout.ema50Path && <path d={layout.ema50Path} fill="none" stroke="var(--amber)" strokeWidth="1.5" />}
        {layout.ema20Path && <path d={layout.ema20Path} fill="none" stroke="var(--accent)" strokeWidth="1.5" />}

        {/* RSI(14) Sub-panel */}
        <line
          x1={layout.padL}
          x2={layout.width - layout.padR}
          y1={layout.rsiTop}
          y2={layout.rsiTop}
          stroke="var(--border)"
        />
        <line
          x1={layout.padL}
          x2={layout.width - layout.padR}
          y1={layout.yRsi(70)}
          y2={layout.yRsi(70)}
          stroke="var(--bear-border)"
          strokeDasharray="3 3"
        />
        <line
          x1={layout.padL}
          x2={layout.width - layout.padR}
          y1={layout.yRsi(30)}
          y2={layout.yRsi(30)}
          stroke="var(--bull-border)"
          strokeDasharray="3 3"
        />
        <text
          x={layout.width - layout.padR + 6}
          y={layout.yRsi(70) + 3}
          fill="var(--ink-muted)"
          fontSize="9"
          fontFamily="var(--font-mono)"
        >
          RSI 70
        </text>
        <text
          x={layout.width - layout.padR + 6}
          y={layout.yRsi(30) + 3}
          fill="var(--ink-muted)"
          fontSize="9"
          fontFamily="var(--font-mono)"
        >
          RSI 30
        </text>
        <path d={layout.rsiPath} fill="none" stroke="var(--accent)" strokeWidth="1.4" />

        {/* Crosshair */}
        {hoverIdx !== null && (
          <line
            x1={layout.xOf(hoverIdx)}
            x2={layout.xOf(hoverIdx)}
            y1={layout.padT}
            y2={layout.rsiTop + layout.rsiH}
            stroke="var(--border-strong)"
            strokeDasharray="3 3"
          />
        )}
      </svg>
    </div>
  );
}
