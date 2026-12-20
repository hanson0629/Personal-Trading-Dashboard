"use client";

import React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Briefcase,
  CandlestickChart,
  Compass,
  Newspaper,
  Scale,
  Settings,
  Sun,
  Moon,
} from "lucide-react";
import { useTerminal } from "./TerminalContext";
import { TradeDrawer } from "./TradeDrawer";
import { formatNativePrice, formatSignedPct } from "@/lib/format";

const NAV_ITEMS = [
  { href: "/", label: "Overview", shortLabel: "Home", icon: Briefcase, id: "nav-overview" },
  { href: "/trade", label: "Trade Terminal", shortLabel: "Trade", icon: CandlestickChart, id: "nav-trade" },
  { href: "/advisor", label: "Quant Advisor", shortLabel: "Advisor", icon: Scale, id: "nav-advisor" },
  { href: "/discover", label: "Discover", shortLabel: "Discover", icon: Compass, id: "nav-discover" },
  { href: "/news", label: "News Brief", shortLabel: "News", icon: Newspaper, id: "nav-news" },
  { href: "/settings", label: "Setup & Data", shortLabel: "Setup", icon: Settings, id: "nav-settings" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const {
    tapeItems,
    fxUsdHkd,
    dataMode,
    streamConnected,
    baseCurrency,
    setBaseCurrency,
    theme,
    toggleTheme,
  } = useTerminal();

  const isLiveExternal =
    dataMode === "alpaca" || dataMode === "finnhub" || dataMode === "yfinance" || dataMode === "coinbase";

  return (
    <div className="shell">
      {/* Desktop Sidebar */}
      <aside className="sidebar" aria-label="Primary navigation">
        <div className="brand">
          <div className="brand-mark">
            <Activity size={14} strokeWidth={2.3} />
          </div>
          <div>
            <div className="brand-title">Meridian</div>
            <div className="brand-sub">US · HKEX · Crypto</div>
          </div>
        </div>

        <nav className="sidebar-nav">
          <div className="nav-section-label">Workspace</div>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                id={item.id}
                href={item.href}
                className={`nav-link ${active ? "active" : ""}`}
              >
                <Icon size={16} strokeWidth={1.9} />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="control-row">
            <span className="control-label">Display Base</span>
            <div className="segmented" role="group" aria-label="Display base currency">
              <button
                id="ccy-usd-btn"
                type="button"
                className={`seg-btn ${baseCurrency === "USD" ? "active" : ""}`}
                onClick={() => setBaseCurrency("USD")}
              >
                USD
              </button>
              <button
                id="ccy-hkd-btn"
                type="button"
                className={`seg-btn ${baseCurrency === "HKD" ? "active" : ""}`}
                onClick={() => setBaseCurrency("HKD")}
              >
                HKD
              </button>
            </div>
          </div>

          <div className="control-row">
            <span className="control-label">Appearance</span>
            <button
              id="theme-toggle-btn"
              type="button"
              className="btn btn-xs"
              onClick={toggleTheme}
              title="Toggle Dark / Light Terminal Theme"
            >
              {theme === "dark" ? <Sun size={12} /> : <Moon size={12} />}
              <span>{theme === "dark" ? "Light" : "Dark"}</span>
            </button>
          </div>

          <div className="feed-status" title={`Market quote feed: ${dataMode.toUpperCase()}`}>
            <span style={{ display: "inline-flex", alignItems: "center" }}>
              <span className={`feed-dot ${isLiveExternal ? "" : "sim"}`} />
              <span>{isLiveExternal ? `LIVE · ${dataMode.toUpperCase()}` : "SIMULATED STREAM"}</span>
            </span>
            <span className="mono">{streamConnected ? "SSE" : "..."}</span>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="main-column">
        {/* Top Real-Time Market Tape */}
        <header className="market-tape" aria-label="Live market ticker tape">
          {tapeItems.map((q) => {
            const up = q.change_pct >= 0;
            return (
              <button
                key={q.symbol}
                type="button"
                className="tape-item"
                style={{ background: "transparent", border: "none" }}
                onClick={() => router.push(`/trade?symbol=${encodeURIComponent(q.symbol)}`)}
                title={`Open ${q.name} (${q.symbol}) in Trade Terminal`}
              >
                <span className="tape-sym mono">{q.symbol}</span>
                <span className="tape-px mono">{formatNativePrice(q.price, q.currency)}</span>
                <span className={`tape-chg mono ${up ? "txt-bull" : "txt-bear"}`}>
                  {formatSignedPct(q.change_pct)}
                </span>
              </button>
            );
          })}
          <div className="tape-fx mono">
            <span className="tape-divider" />
            <span>USD/HKD</span>
            <strong style={{ color: "var(--ink-primary)", fontWeight: 600 }}>{fxUsdHkd.toFixed(4)}</strong>
          </div>
        </header>

        <main className="workspace">{children}</main>
      </div>

      {/* Mobile Bottom Nav */}
      <nav className="mobile-nav-bar" aria-label="Mobile navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = pathname === item.href;
          return (
            <Link key={item.href} href={item.href} className={`mobile-nav-item ${active ? "active" : ""}`}>
              <Icon size={17} strokeWidth={1.9} />
              <span>{item.shortLabel}</span>
            </Link>
          );
        })}
      </nav>

      <TradeDrawer />
    </div>
  );
}
