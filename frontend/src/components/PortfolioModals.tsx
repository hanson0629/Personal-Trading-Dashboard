"use client";

import React, { useState } from "react";
import { X, Upload, Download, CheckCircle2 } from "lucide-react";
import { api } from "@/lib/api";
import { CsvImportResult, Holding } from "@/lib/types";

interface AddPositionModalProps {
  open: boolean;
  editing?: Holding | null;
  onClose: () => void;
  onSaved: () => void;
}

export function AddPositionModal({ open, editing, onClose, onSaved }: AddPositionModalProps) {
  if (!open) return null;
  const formKey = editing ? `edit-${editing.id}-${editing.quantity}-${editing.avg_cost}` : "new";
  return <AddPositionModalForm key={formKey} editing={editing} onClose={onClose} onSaved={onSaved} />;
}

function AddPositionModalForm({
  editing,
  onClose,
  onSaved,
}: Omit<AddPositionModalProps, "open">) {
  const [symbol, setSymbol] = useState(editing?.symbol || "");
  const [quantity, setQuantity] = useState(editing ? String(editing.quantity) : "");
  const [avgCost, setAvgCost] = useState(editing ? String(editing.avg_cost) : "");
  const [purchaseDate, setPurchaseDate] = useState(
    editing?.purchase_date || new Date().toISOString().slice(0, 10)
  );
  const [notes, setNotes] = useState(editing?.notes || "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const qtyNum = parseFloat(quantity);
      const costNum = parseFloat(avgCost);
      if (editing) {
        await api.updateHolding(editing.id, {
          quantity: qtyNum,
          avg_cost: costNum,
          purchase_date: purchaseDate,
          notes,
        });
      } else {
        await api.addHolding({
          symbol: symbol.trim(),
          quantity: qtyNum,
          avg_cost: costNum,
          purchase_date: purchaseDate,
          notes,
        });
      }
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save position");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="Add or edit position">
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <div className="panel-header">
          <div>
            <div className="panel-title">{editing ? `Edit ${editing.symbol}` : "Add Portfolio Position"}</div>
            <div className="panel-meta">Supports US tickers (NVDA), HKEX (0700.HK / 700), &amp; Crypto (BTC-USD / SOL)</div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="field">
            <label className="field-label" htmlFor="pos-symbol">Ticker Symbol</label>
            <input
              id="pos-symbol"
              type="text"
              className="input mono"
              placeholder="e.g., AAPL, 0700.HK, 9988.HK, BTC-USD"
              value={symbol}
              disabled={Boolean(editing)}
              onChange={(e) => setSymbol(e.target.value)}
              required
            />
          </div>

          <div className="grid-2" style={{ gap: 12 }}>
            <div className="field">
              <label className="field-label" htmlFor="pos-qty">Quantity</label>
              <input
                id="pos-qty"
                type="number"
                step="any"
                min="0.000001"
                className="input mono"
                placeholder="100"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="pos-cost">Avg Cost (Native Currency)</label>
              <input
                id="pos-cost"
                type="number"
                step="any"
                min="0.0001"
                className="input mono"
                placeholder="USD for US/Crypto, HKD for .HK"
                value={avgCost}
                onChange={(e) => setAvgCost(e.target.value)}
                required
              />
            </div>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="pos-date">Purchase Date</label>
            <input
              id="pos-date"
              type="date"
              className="input mono"
              value={purchaseDate}
              onChange={(e) => setPurchaseDate(e.target.value)}
            />
          </div>

          <div className="field">
            <label className="field-label" htmlFor="pos-notes">Notes (Optional)</label>
            <input
              id="pos-notes"
              type="text"
              className="input"
              placeholder="Core long-term conviction holding"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          {error && <div className="callout callout-err">{error}</div>}

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 4 }}>
            <button type="button" className="btn" onClick={onClose}>Cancel</button>
            <button id="save-position-btn" type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving..." : editing ? "Update Position" : "Add Position"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

interface CsvImportModalProps {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}

export function CsvImportModal({ open, onClose, onImported }: CsvImportModalProps) {
  const [csvText, setCsvText] = useState("");
  const [replaceExisting, setReplaceExisting] = useState(false);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<CsvImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const res = await api.importCsvFile(file, replaceExisting);
      setResult(res);
      onImported();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV upload failed");
    } finally {
      setLoading(false);
    }
  };

  const handlePasteImport = async () => {
    if (!csvText.trim()) return;
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const res = await api.importCsvText(csvText, replaceExisting);
      setResult(res);
      onImported();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV import failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="Import portfolio CSV">
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <div className="panel-header">
          <div>
            <div className="panel-title">Import Portfolio via CSV</div>
            <div className="panel-meta">Auto-maps columns from Generic, IBKR, Futu/Moomoo HK, Robinhood &amp; Alpaca CSVs</div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="panel-pad" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 12.5, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={replaceExisting}
                onChange={(e) => setReplaceExisting(e.target.checked)}
              />
              <span>Replace existing holdings (uncheck to merge)</span>
            </label>
            <a href="/api/backend/portfolio/csv-template" className="btn btn-xs" download>
              <Download size={12} /> Download Sample CSV
            </a>
          </div>

          <label
            style={{
              border: "1px dashed var(--border-strong)",
              borderRadius: "var(--radius-md)",
              padding: "18px 16px",
              textAlign: "center",
              cursor: "pointer",
              background: "var(--bg-input)",
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 6,
            }}
          >
            <Upload size={18} className="txt-accent" />
            <span style={{ fontSize: 13, fontWeight: 500 }}>Click to upload a .csv file</span>
            <span className="txt-muted" style={{ fontSize: 11.5 }}>
              Required columns: <code className="mono">symbol, quantity, avg_cost</code> (optional: <code className="mono">purchase_date, currency, notes</code>)
            </span>
            <input type="file" accept=".csv,text/csv" style={{ display: "none" }} onChange={handleFile} />
          </label>

          <div className="field">
            <label className="field-label" htmlFor="csv-paste">Or paste CSV rows directly</label>
            <textarea
              id="csv-paste"
              className="textarea mono"
              style={{ fontSize: 12 }}
              placeholder={"symbol,quantity,avg_cost,purchase_date\nAAPL,25,215.00,2025-06-12\n0700.HK,200,390.00,2025-07-01\nBTC-USD,0.12,82000,2025-08-05"}
              value={csvText}
              onChange={(e) => setCsvText(e.target.value)}
            />
          </div>

          {error && <div className="callout callout-err">{error}</div>}

          {result && (
            <div className="callout callout-ok" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600 }}>
                <CheckCircle2 size={15} />
                <span>
                  Imported {result.imported} new, updated {result.updated}, skipped {result.skipped} (Total: {result.holdings_count})
                </span>
              </div>
              {result.errors.length > 0 && (
                <div style={{ fontSize: 11.5, marginTop: 4 }}>{result.errors.join(" | ")}</div>
              )}
            </div>
          )}

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <button type="button" className="btn" onClick={onClose}>Close</button>
            <button
              id="csv-paste-import-btn"
              type="button"
              className="btn btn-primary"
              disabled={loading || !csvText.trim()}
              onClick={handlePasteImport}
            >
              {loading ? "Importing..." : "Import Pasted CSV"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
