"use client";

import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Download,
  RefreshCw,
  RotateCcw,
  Trash2,
  Upload,
  Wallet,
  PlugZap,
} from "lucide-react";
import { api } from "@/lib/api";
import { useTerminal } from "@/components/TerminalContext";
import { CsvImportModal } from "@/components/PortfolioModals";

export default function SettingsPage() {
  const {
    integrationStatus,
    refreshStatus,
    baseCurrency,
    setBaseCurrency,
    bumpPortfolioVersion,
  } = useTerminal();

  const [csvOpen, setCsvOpen] = useState(false);
  const [cashCurrency, setCashCurrency] = useState<"USD" | "HKD">("USD");
  const [cashMode, setCashMode] = useState<"deposit" | "withdraw" | "set">("deposit");
  const [cashAmount, setCashAmount] = useState<string>("10000");
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [testingAlpaca, setTestingAlpaca] = useState(false);
  const [syncingAlpaca, setSyncingAlpaca] = useState(false);
  const [rebuildingSnapshots, setRebuildingSnapshots] = useState(false);

  useEffect(() => {
    refreshStatus();
  }, [refreshStatus]);

  const handleCashSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const amt = parseFloat(cashAmount);
    if (Number.isNaN(amt) || amt < 0) return;
    try {
      const res = await api.adjustCash({ currency: cashCurrency, amount: amt, mode: cashMode });
      bumpPortfolioVersion();
      setFeedback({
        kind: "ok",
        text: `${res.currency} cash balance updated to ${res.currency === "HKD" ? "HK$" : "$"}${res.cash_balance.toLocaleString("en-US", { minimumFractionDigits: 2 })}.`,
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : "Cash update failed" });
    }
  };

  const handleTestAlpaca = async () => {
    setTestingAlpaca(true);
    setFeedback(null);
    try {
      const res = await api.testAlpaca();
      setFeedback({
        kind: res.connected ? "ok" : "err",
        text: res.connected
          ? `Connected to Alpaca (${res.mode?.toUpperCase()}): Equity $${(res.equity || 0).toLocaleString()} | Cash $${(res.cash || 0).toLocaleString()}`
          : res.message || "Alpaca connection failed",
      });
    } finally {
      setTestingAlpaca(false);
    }
  };

  const handleSyncAlpaca = async () => {
    setSyncingAlpaca(true);
    setFeedback(null);
    try {
      const res = await api.syncAlpaca();
      bumpPortfolioVersion();
      setFeedback({
        kind: "ok",
        text: `Synced ${res.synced_positions} Alpaca positions and updated USD cash to $${res.alpaca_cash_usd.toLocaleString()}.`,
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : "Alpaca sync failed" });
    } finally {
      setSyncingAlpaca(false);
    }
  };

  const handleReset = async (mode: "demo" | "empty") => {
    const prompt =
      mode === "empty"
        ? "Clear all demo holdings and start fresh with $100,000 paper cash?"
        : "Restore the starter multi-market demo portfolio (US + HKEX + Crypto)?";
    if (!window.confirm(prompt)) return;
    try {
      await api.resetPortfolio(mode, 100000);
      bumpPortfolioVersion();
      setFeedback({
        kind: "ok",
        text: mode === "empty" ? "Portfolio cleared. Ready for your own CSV import or manual positions." : "Multi-market demo portfolio restored.",
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : "Reset failed" });
    }
  };

  const handleRiskProfile = async (risk_profile: "conservative" | "balanced" | "aggressive") => {
    await api.updateSettings({ risk_profile });
    await refreshStatus();
    bumpPortfolioVersion();
    setFeedback({ kind: "ok", text: `Quantitative advisor risk profile updated to ${risk_profile}.` });
  };

  const handleHkexBoardLot = async (enforce_hkex_board_lot: boolean) => {
    await api.updateSettings({ enforce_hkex_board_lot });
    await refreshStatus();
    bumpPortfolioVersion();
    setFeedback({
      kind: "ok",
      text: `HKEX board-lot rule set to ${enforce_hkex_board_lot ? "Strict Lots (odd lots blocked)" : "Flexible (odd lots warned with rounding)"}.`,
    });
  };

  const handleRebuildSnapshots = async () => {
    setRebuildingSnapshots(true);
    setFeedback(null);
    try {
      const res = await api.capturePortfolioSnapshot(true);
      bumpPortfolioVersion();
      setFeedback({
        kind: "ok",
        text: `Rebuilt ${res.snapshots_count} daily portfolio snapshots with transaction-based TWR history.`,
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : "Snapshot rebuild failed" });
    } finally {
      setRebuildingSnapshots(false);
    }
  };

  const status = integrationStatus;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Setup, Data &amp; Broker Connections</h1>
          <p className="page-subtitle">
            Import your real portfolio, manage paper cash balances, configure risk models, and wire optional Alpaca, Finnhub, &amp; LLM APIs
          </p>
        </div>
      </div>

      {feedback && (
        <div className={`callout ${feedback.kind === "ok" ? "callout-ok" : "callout-err"}`}>
          {feedback.text}
        </div>
      )}

      {/* Integration Status Cards */}
      <section className="grid-3" aria-label="Integration readiness">
        <div className="panel panel-pad" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: 13.5 }}>Alpaca Broker API</strong>
            <span className={`badge ${status?.alpaca_configured ? "badge-bull" : "badge-neutral"}`}>
              {status?.alpaca_configured ? (status.alpaca_paper ? "PAPER READY" : "LIVE READY") : "OPTIONAL"}
            </span>
          </div>
          <p className="txt-sec" style={{ fontSize: 12 }}>
            Automatic US &amp; Crypto portfolio sync, real-time quotes, news, and live/paper order execution. HKEX stocks execute via built-in Paper Ledger.
          </p>
          <div style={{ display: "flex", gap: 8, marginTop: "auto", paddingTop: 6 }}>
            <button type="button" className="btn btn-xs" onClick={handleTestAlpaca} disabled={testingAlpaca}>
              <PlugZap size={12} /> {testingAlpaca ? "Testing..." : "Test Connection"}
            </button>
            <button
              type="button"
              className="btn btn-xs btn-primary"
              onClick={handleSyncAlpaca}
              disabled={syncingAlpaca || !status?.alpaca_configured}
            >
              <RefreshCw size={12} /> {syncingAlpaca ? "Syncing..." : "Sync Positions"}
            </button>
          </div>
        </div>

        <div className="panel panel-pad" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: 13.5 }}>Market Data &amp; TradingView</strong>
            <span className="badge badge-bull">ACTIVE ({status?.market_data_mode?.toUpperCase() || "READY"})</span>
          </div>
          <p className="txt-sec" style={{ fontSize: 12 }}>
            TradingView Advanced Chart embeds directly inside Trade Terminal for US, HKEX, and Crypto. Programmatic quotes layer Alpaca → Finnhub → Yahoo Finance → Simulated live fallback.
          </p>
          <div className="txt-muted mono" style={{ fontSize: 11, marginTop: "auto" }}>
            Finnhub: {status?.finnhub_configured ? "Configured" : "Optional (.env)"} · USD/HKD {status?.fx_usd_hkd?.toFixed(4)}
          </div>
        </div>

        <div className="panel panel-pad" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: 13.5 }}>AI Research Engine (LLM)</strong>
            <span className={`badge ${status?.active_llm_provider && status.active_llm_provider !== "none" ? "badge-bull" : "badge-hold"}`}>
              {status?.active_llm_provider && status.active_llm_provider !== "none"
                ? status.active_llm_provider.toUpperCase()
                : "QUANT FALLBACK"}
            </span>
          </div>
          <p className="txt-sec" style={{ fontSize: 12 }}>
            Add a Gemini, OpenAI, or Anthropic API key in <code className="mono">.env</code> for custom AI-written news digests &amp; asset memos. Works fully without a key via deterministic quant synthesis.
          </p>
          <div className="txt-muted mono" style={{ fontSize: 11, marginTop: "auto" }}>
            Gemini: {status?.llm_providers_configured?.gemini ? "Yes" : "No"} · OpenAI:{" "}
            {status?.llm_providers_configured?.openai ? "Yes" : "No"} · Claude:{" "}
            {status?.llm_providers_configured?.anthropic ? "Yes" : "No"}
          </div>
        </div>
      </section>

      <div className="grid-2">
        {/* Portfolio Data Management */}
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Portfolio Import, Export &amp; Reset</h2>
          </div>
          <div className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <p className="txt-sec" style={{ fontSize: 12.5 }}>
              Upload a broker CSV export (supports Generic, IBKR, Futu/Moomoo HK, Robinhood, and Alpaca column names) to track your real US, HKEX, and Crypto holdings immediately.
            </p>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button id="settings-open-csv" type="button" className="btn btn-primary" onClick={() => setCsvOpen(true)}>
                <Upload size={14} /> Import Portfolio CSV
              </button>
              <a href="/api/backend/portfolio/csv-template" className="btn" download>
                <Download size={14} /> Sample CSV Template
              </a>
              <a href="/api/backend/portfolio/export-csv" className="btn" download>
                <Download size={14} /> Export Current CSV
              </a>
            </div>

            <div
              style={{
                paddingTop: 14,
                borderTop: "1px solid var(--border)",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 10,
                flexWrap: "wrap",
              }}
            >
              <div>
                <div style={{ fontSize: 13, fontWeight: 600 }}>Portfolio State</div>
                <div className="txt-muted" style={{ fontSize: 11.5 }}>
                  Clear demo holdings to load your own, or restore starter positions
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button
                  id="settings-rebuild-snapshots"
                  type="button"
                  className="btn btn-sm"
                  onClick={handleRebuildSnapshots}
                  disabled={rebuildingSnapshots}
                >
                  <RefreshCw size={13} /> {rebuildingSnapshots ? "Rebuilding..." : "Rebuild Daily Snapshots"}
                </button>
                <button type="button" className="btn btn-sm" onClick={() => handleReset("demo")}>
                  <RotateCcw size={13} /> Restore Demo
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  style={{ color: "var(--bear)" }}
                  onClick={() => handleReset("empty")}
                >
                  <Trash2 size={13} /> Start Empty
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* Cash & Model Preferences */}
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Cash Balances &amp; Model Preferences</h2>
          </div>
          <div className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <form onSubmit={handleCashSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div className="kpi-label">Adjust Paper / Tracked Cash</div>
              <div style={{ display: "grid", gridTemplateColumns: "92px 112px 1fr auto", gap: 8 }}>
                <select
                  className="select"
                  value={cashCurrency}
                  onChange={(e) => setCashCurrency(e.target.value as "USD" | "HKD")}
                >
                  <option value="USD">USD</option>
                  <option value="HKD">HKD</option>
                </select>
                <select
                  className="select"
                  value={cashMode}
                  onChange={(e) => setCashMode(e.target.value as "deposit" | "withdraw" | "set")}
                >
                  <option value="deposit">Deposit</option>
                  <option value="withdraw">Withdraw</option>
                  <option value="set">Set Exact</option>
                </select>
                <input
                  type="number"
                  step="any"
                  min="0"
                  className="input mono"
                  value={cashAmount}
                  onChange={(e) => setCashAmount(e.target.value)}
                  required
                />
                <button type="submit" className="btn btn-primary">
                  <Wallet size={13} /> Apply
                </button>
              </div>
            </form>

            <div style={{ paddingTop: 12, borderTop: "1px solid var(--border)", display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="control-row">
                <div>
                  <div style={{ fontSize: 13, fontWeight: 500 }}>Base Reporting Currency</div>
                  <div className="txt-muted" style={{ fontSize: 11.5 }}>Converts all US, HKEX &amp; Crypto totals live</div>
                </div>
                <div className="segmented">
                  <button
                    type="button"
                    className={`seg-btn ${baseCurrency === "USD" ? "active" : ""}`}
                    onClick={() => setBaseCurrency("USD")}
                  >
                    USD ($)
                  </button>
                  <button
                    type="button"
                    className={`seg-btn ${baseCurrency === "HKD" ? "active" : ""}`}
                    onClick={() => setBaseCurrency("HKD")}
                  >
                    HKD (HK$)
                  </button>
                </div>
              </div>

              <div className="control-row">
                <div>
                  <div style={{ fontSize: 13, fontWeight: 500 }}>Quant Advisor Risk Profile</div>
                  <div className="txt-muted" style={{ fontSize: 11.5 }}>Sets single-position weight caps &amp; ATR stop multipliers</div>
                </div>
                <div className="segmented">
                  {(["conservative", "balanced", "aggressive"] as const).map((rp) => (
                    <button
                      key={rp}
                      type="button"
                      className={`seg-btn ${status?.risk_profile === rp ? "active" : ""}`}
                      style={{ textTransform: "capitalize" }}
                      onClick={() => handleRiskProfile(rp)}
                    >
                      {rp}
                    </button>
                  ))}
                </div>
              </div>

              <div className="control-row">
                <div>
                  <div style={{ fontSize: 13, fontWeight: 500 }}>HKEX Board-Lot Rule</div>
                  <div className="txt-muted" style={{ fontSize: 11.5 }}>Warn odd lots with rounding helper, or strictly block them</div>
                </div>
                <div className="segmented">
                  <button
                    id="settings-hkex-flexible"
                    type="button"
                    className={`seg-btn ${!status?.enforce_hkex_board_lot ? "active" : ""}`}
                    onClick={() => handleHkexBoardLot(false)}
                  >
                    Flexible
                  </button>
                  <button
                    id="settings-hkex-strict"
                    type="button"
                    className={`seg-btn ${status?.enforce_hkex_board_lot ? "active" : ""}`}
                    onClick={() => handleHkexBoardLot(true)}
                  >
                    Strict Lots
                  </button>
                </div>
              </div>
            </div>
          </div>
        </section>
      </div>

      {/* Local .env Configuration Reference */}
      <section className="panel">
        <div className="panel-header">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <CheckCircle2 size={15} className="txt-bull" />
            <h2 className="panel-title">Local API Key Configuration (.env)</h2>
          </div>
          <span className="panel-meta">Never commit secrets — copy .env.example to .env and restart backend</span>
        </div>
        <div className="panel-pad">
          <pre
            className="mono"
            style={{
              background: "var(--bg-input)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-sm)",
              padding: "14px 16px",
              fontSize: 12,
              lineHeight: 1.65,
              overflowX: "auto",
              color: "var(--ink-secondary)",
            }}
          >{`# Optional: Alpaca Paper/Live Trading + Real-Time US/Crypto Quotes & News
ALPACA_API_KEY=your_alpaca_key
ALPACA_SECRET_KEY=your_alpaca_secret
ALPACA_PAPER=true

# Optional: Finnhub Free Real-Time US Quotes & News
FINNHUB_API_KEY=your_finnhub_key

# Optional: LLM Key for AI-Condensed News Briefs & Trade Memos (pick any one)
LLM_PROVIDER=auto
GEMINI_API_KEY=your_gemini_key
OPENAI_API_KEY=your_openai_key
ANTHROPIC_API_KEY=your_anthropic_key`}</pre>
        </div>
      </section>

      <CsvImportModal
        open={csvOpen}
        onClose={() => setCsvOpen(false)}
        onImported={() => {
          bumpPortfolioVersion();
          setFeedback({ kind: "ok", text: "Portfolio CSV imported successfully." });
        }}
      />
    </>
  );
}
