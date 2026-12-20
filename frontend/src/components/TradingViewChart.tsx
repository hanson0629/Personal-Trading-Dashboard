"use client";

import React, { useEffect, useRef } from "react";
import { useTerminal } from "./TerminalContext";

interface Props {
  tvSymbol: string;
  height?: number;
}

export function TradingViewChart({ tvSymbol, height = 430 }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const { theme } = useTerminal();

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    el.innerHTML = "";

    const widgetContainer = document.createElement("div");
    widgetContainer.className = "tradingview-widget-container__widget";
    widgetContainer.style.height = `${height}px`;
    widgetContainer.style.width = "100%";

    const script = document.createElement("script");
    script.src = "https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js";
    script.type = "text/javascript";
    script.async = true;
    script.innerHTML = JSON.stringify({
      autosize: true,
      symbol: tvSymbol,
      interval: "D",
      timezone: "Etc/UTC",
      theme: theme === "light" ? "light" : "dark",
      style: "1",
      locale: "en",
      allow_symbol_change: true,
      calendar: false,
      studies: ["STD;EMA", "STD;RSI"],
      support_host: "https://www.tradingview.com",
    });

    el.appendChild(widgetContainer);
    el.appendChild(script);

    return () => {
      el.innerHTML = "";
    };
  }, [tvSymbol, theme, height]);

  return (
    <div
      className="tradingview-widget-container"
      ref={containerRef}
      style={{
        height,
        width: "100%",
        borderRadius: "var(--radius-sm)",
        overflow: "hidden",
        background: "var(--bg-input)",
      }}
    />
  );
}
