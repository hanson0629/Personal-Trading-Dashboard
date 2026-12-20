"use client";

import React, { useMemo, useState } from "react";
import { BaseCurrency, EquityCurvePoint } from "@/lib/types";
import { formatCurrency, formatSignedPct } from "@/lib/format";

interface Props {
  data: EquityCurvePoint[];
  baseCurrency: BaseCurrency;
  fxUsdHkd: number;
}

export function EquityCurveChart({ data, baseCurrency, fxUsdHkd }: Props) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const chart = useMemo(() => {
    if (!data || data.length < 2) return null;
    const width = 760;
    const height = 240;
    const padL = 62;
    const padR = 16;
    const padT = 16;
    const padB = 28;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    const allVals = data.flatMap((d) => [d.total_equity_usd, d.benchmark_value_usd]);
    const minV = Math.min(...allVals) * 0.992;
    const maxV = Math.max(...allVals) * 1.008;
    const span = Math.max(maxV - minV, 1);

    const xOf = (i: number) => padL + (i / (data.length - 1)) * plotW;
    const yOf = (v: number) => padT + (1 - (v - minV) / span) * plotH;

    const eqPath = data
      .map((d, i) => `${i === 0 ? "M" : "L"} ${xOf(i).toFixed(1)} ${yOf(d.total_equity_usd).toFixed(1)}`)
      .join(" ");
    const areaPath = `${eqPath} L ${xOf(data.length - 1).toFixed(1)} ${(padT + plotH).toFixed(1)} L ${xOf(0).toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;
    const bmPath = data
      .map((d, i) => `${i === 0 ? "M" : "L"} ${xOf(i).toFixed(1)} ${yOf(d.benchmark_value_usd).toFixed(1)}`)
      .join(" ");

    const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
      const val = minV + t * span;
      return { y: yOf(val), val };
    });

    const xTickIndices = [0, Math.floor(data.length * 0.33), Math.floor(data.length * 0.66), data.length - 1];

    return { width, height, padL, padR, padT, padB, plotW, plotH, eqPath, areaPath, bmPath, yTicks, xTickIndices, xOf, yOf };
  }, [data]);

  if (!chart) {
    return <div className="skeleton" style={{ height: 240, width: "100%" }} />;
  }

  const activePoint = hoverIdx !== null ? data[hoverIdx] : data[data.length - 1];
  const displayReturnPct = activePoint.twr_return_pct ?? activePoint.return_pct;
  const isUp = displayReturnPct >= 0;
  const strokeColor = isUp ? "var(--bull)" : "var(--bear)";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {/* Dynamic Header Readout */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "baseline", gap: 12, flexWrap: "wrap" }}>
          <span className="mono" style={{ fontSize: 18, fontWeight: 600 }}>
            {formatCurrency(activePoint.total_equity_usd, baseCurrency, fxUsdHkd)}
          </span>
          <span className={`mono ${displayReturnPct >= 0 ? "txt-bull" : "txt-bear"}`} style={{ fontSize: 12.5, fontWeight: 600 }}>
            Portfolio TWR {formatSignedPct(displayReturnPct)}
          </span>
          <span className="mono txt-sec" style={{ fontSize: 12 }}>
            SPY Benchmark {formatSignedPct(activePoint.benchmark_return_pct)}
          </span>
          <span className="mono txt-muted" style={{ fontSize: 11.5 }}>{activePoint.date}</span>
          {activePoint.realized_pnl_usd !== undefined && activePoint.realized_pnl_usd !== 0 && (
            <span className="mono txt-muted" style={{ fontSize: 11 }}>
              Realized {activePoint.realized_pnl_usd >= 0 ? "+" : ""}
              {formatCurrency(activePoint.realized_pnl_usd, baseCurrency, fxUsdHkd, true)}
            </span>
          )}
          {activePoint.snapshot_source && (
            <span
              className={`badge ${activePoint.snapshot_source === "live" ? "badge-bull" : "badge-neutral"}`}
              style={{ fontSize: 9.5, padding: "1px 6px" }}
            >
              {activePoint.snapshot_source.toUpperCase()}
            </span>
          )}
        </div>

        <div style={{ display: "flex", gap: 14, fontSize: 11.5, color: "var(--ink-secondary)" }}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span style={{ width: 12, height: 2, background: strokeColor, display: "inline-block" }} />
            Portfolio
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span style={{ width: 12, height: 2, borderTop: "1.5px dashed var(--ink-muted)", display: "inline-block" }} />
            S&amp;P 500 (SPY)
          </span>
        </div>
      </div>

      {/* Interactive SVG */}
      <svg
        viewBox={`0 0 ${chart.width} ${chart.height}`}
        style={{ width: "100%", height: "auto", display: "block", overflow: "visible" }}
        onMouseLeave={() => setHoverIdx(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const relX = ((e.clientX - rect.left) / rect.width) * chart.width;
          const pct = (relX - chart.padL) / chart.plotW;
          const idx = Math.max(0, Math.min(data.length - 1, Math.round(pct * (data.length - 1))));
          setHoverIdx(idx);
        }}
      >
        <defs>
          <linearGradient id="eqGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={strokeColor} stopOpacity="0.22" />
            <stop offset="100%" stopColor={strokeColor} stopOpacity="0.0" />
          </linearGradient>
        </defs>

        {chart.yTicks.map((t, i) => (
          <g key={i}>
            <line
              x1={chart.padL}
              x2={chart.width - chart.padR}
              y1={t.y}
              y2={t.y}
              stroke="var(--border)"
              strokeWidth="1"
            />
            <text
              x={chart.padL - 8}
              y={t.y + 3.5}
              textAnchor="end"
              fill="var(--ink-muted)"
              fontSize="10"
              fontFamily="var(--font-mono)"
            >
              {formatCurrency(t.val, baseCurrency, fxUsdHkd, true)}
            </text>
          </g>
        ))}

        {chart.xTickIndices.map((idx) => (
          <text
            key={idx}
            x={chart.xOf(idx)}
            y={chart.height - 6}
            textAnchor="middle"
            fill="var(--ink-muted)"
            fontSize="10"
            fontFamily="var(--font-mono)"
          >
            {data[idx].date.slice(5)}
          </text>
        ))}

        <path d={chart.areaPath} fill="url(#eqGrad)" />
        <path
          d={chart.bmPath}
          fill="none"
          stroke="var(--ink-muted)"
          strokeWidth="1.4"
          strokeDasharray="4 4"
        />
        <path d={chart.eqPath} fill="none" stroke={strokeColor} strokeWidth="2.1" />

        {hoverIdx !== null && (
          <g>
            <line
              x1={chart.xOf(hoverIdx)}
              x2={chart.xOf(hoverIdx)}
              y1={chart.padT}
              y2={chart.padT + chart.plotH}
              stroke="var(--border-strong)"
              strokeDasharray="3 3"
            />
            <circle
              cx={chart.xOf(hoverIdx)}
              cy={chart.yOf(data[hoverIdx].total_equity_usd)}
              r="4.2"
              fill={strokeColor}
              stroke="var(--bg-surface)"
              strokeWidth="2"
            />
          </g>
        )}
      </svg>
    </div>
  );
}
