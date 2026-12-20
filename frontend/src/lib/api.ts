import {
  AssetAdvice,
  CsvImportResult,
  EquityCurvePoint,
  IntegrationStatus,
  MarketHistoryResponse,
  NewsBriefResponse,
  OrderPreview,
  OrderRecord,
  OrderType,
  PortfolioAdvisorResponse,
  PortfolioSnapshotRecord,
  PortfolioSummary,
  Quote,
  ScannerResponse,
  SearchInstrument,
  TransactionRecord,
  WatchlistItem,
} from "./types";

const API_BASE = "/api/backend";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  // Portfolio
  getPortfolioSummary: (forceTick = false) =>
    requestJson<PortfolioSummary>(`/portfolio/summary?force_tick=${forceTick}`),
  getEquityCurve: (days = 90, rebuild = false) =>
    requestJson<EquityCurvePoint[]>(`/portfolio/equity-curve?days=${days}&rebuild=${rebuild}`),
  getSnapshots: (limit = 180) =>
    requestJson<PortfolioSnapshotRecord[]>(`/portfolio/snapshots?limit=${limit}`),
  capturePortfolioSnapshot: (rebuild = false) =>
    requestJson<{ date: string; snapshots_count: number; total_equity_usd: number; source: string }>(
      `/portfolio/snapshots/capture?rebuild=${rebuild}`,
      { method: "POST" }
    ),
  getTransactions: (limit = 100) =>
    requestJson<TransactionRecord[]>(`/portfolio/transactions?limit=${limit}`),
  addHolding: (payload: {
    symbol: string;
    quantity: number;
    avg_cost: number;
    purchase_date?: string;
    currency?: string;
    notes?: string;
  }) =>
    requestJson<{ id: number; symbol: string; created: boolean }>("/portfolio/holdings", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateHolding: (id: number, payload: { quantity?: number; avg_cost?: number; purchase_date?: string; notes?: string }) =>
    requestJson<{ id: number; symbol: string }>(`/portfolio/holdings/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteHolding: (id: number) =>
    requestJson<{ deleted: boolean; symbol: string }>(`/portfolio/holdings/${id}`, {
      method: "DELETE",
    }),
  adjustCash: (payload: { currency: "USD" | "HKD"; amount: number; mode: "set" | "deposit" | "withdraw" }) =>
    requestJson<{ currency: string; cash_balance: number }>("/portfolio/cash", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  importCsvFile: (file: File, replaceExisting: boolean) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("replace_existing", String(replaceExisting));
    return requestJson<CsvImportResult>("/portfolio/import-csv", {
      method: "POST",
      body: fd,
    });
  },
  importCsvText: (csvText: string, replaceExisting: boolean) =>
    requestJson<CsvImportResult>("/portfolio/import-csv-text", {
      method: "POST",
      body: JSON.stringify({ csv_text: csvText, replace_existing: replaceExisting }),
    }),
  syncAlpaca: () =>
    requestJson<{ synced_positions: number; alpaca_cash_usd: number; equity: number }>("/portfolio/sync-alpaca", {
      method: "POST",
    }),
  resetPortfolio: (mode: "demo" | "empty", startingCashUsd = 100000) =>
    requestJson<{ mode: string; holdings_count: number }>("/portfolio/reset", {
      method: "POST",
      body: JSON.stringify({ mode, starting_cash_usd: startingCashUsd }),
    }),

  // Market
  getTape: () =>
    requestJson<{ fx_usd_hkd: number; data_mode: string; items: Quote[]; timestamp: string }>("/market/tape"),
  getQuote: (symbol: string) =>
    requestJson<Quote>(`/market/quote/${encodeURIComponent(symbol)}`),
  getHistory: (symbol: string, days = 180) =>
    requestJson<MarketHistoryResponse>(`/market/history/${encodeURIComponent(symbol)}?days=${days}`),
  searchInstruments: (q: string, market = "ALL") =>
    requestJson<{ results: SearchInstrument[] }>(
      `/market/search?q=${encodeURIComponent(q)}&market=${encodeURIComponent(market)}`
    ),
  getWatchlist: () => requestJson<WatchlistItem[]>("/market/watchlist"),
  addToWatchlist: (symbol: string, notes = "") =>
    requestJson<{ symbol: string; added: boolean }>("/market/watchlist", {
      method: "POST",
      body: JSON.stringify({ symbol, notes }),
    }),
  removeFromWatchlist: (symbol: string) =>
    requestJson<{ deleted: boolean; symbol: string }>(`/market/watchlist/${encodeURIComponent(symbol)}`, {
      method: "DELETE",
    }),

  // Orders & Trading
  previewOrder: (payload: {
    symbol: string;
    side: "BUY" | "SELL";
    order_type: OrderType;
    quantity: number;
    limit_price?: number;
    stop_price?: number;
    take_profit_price?: number;
    stop_loss_price?: number;
    round_to_board_lot?: boolean;
    broker: "paper" | "alpaca";
    notes?: string;
  }) =>
    requestJson<OrderPreview>("/orders/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  placeOrder: (payload: {
    symbol: string;
    side: "BUY" | "SELL";
    order_type: OrderType;
    quantity: number;
    limit_price?: number;
    stop_price?: number;
    take_profit_price?: number;
    stop_loss_price?: number;
    round_to_board_lot?: boolean;
    broker: "paper" | "alpaca";
    notes?: string;
  }) =>
    requestJson<OrderRecord>("/orders", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getOrders: (status?: string) =>
    requestJson<OrderRecord[]>(status ? `/orders?status=${encodeURIComponent(status)}` : "/orders"),
  cancelOrder: (orderId: number) =>
    requestJson<OrderRecord>(`/orders/${orderId}/cancel`, { method: "POST" }),
  syncAlpacaOrders: () =>
    requestJson<{ synced: number; filled: number; cancelled: number; skipped?: boolean }>(
      "/orders/sync-alpaca",
      { method: "POST" }
    ),

  // Quant Advisor
  getPortfolioAdvice: (includeAiMemo = false) =>
    requestJson<PortfolioAdvisorResponse>(`/advisor/portfolio?include_ai_memo=${includeAiMemo}`),
  getAssetAdvice: (symbol: string, includeAiMemo = false) =>
    requestJson<AssetAdvice>(
      `/advisor/asset/${encodeURIComponent(symbol)}?include_ai_memo=${includeAiMemo}`
    ),

  // Opportunity Scanner
  getOpportunities: (market = "ALL", limit = 18, includeSimulated = false) =>
    requestJson<ScannerResponse>(
      `/scanner/opportunities?market=${encodeURIComponent(market)}&limit=${limit}&include_simulated=${includeSimulated}`
    ),

  // News
  getNewsBrief: (params?: { market?: string; symbol?: string; portfolioOnly?: boolean; refresh?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.market) qs.set("market", params.market);
    if (params?.symbol) qs.set("symbol", params.symbol);
    if (params?.portfolioOnly) qs.set("portfolio_only", "true");
    if (params?.refresh) qs.set("refresh", "true");
    return requestJson<NewsBriefResponse>(`/news/brief?${qs.toString()}`);
  },

  // Settings
  getSettingsStatus: () => requestJson<IntegrationStatus>("/settings/status"),
  updateSettings: (payload: {
    base_currency?: "USD" | "HKD";
    risk_profile?: "conservative" | "balanced" | "aggressive";
    llm_provider?: "auto" | "gemini" | "openai" | "anthropic" | "none";
    enforce_hkex_board_lot?: boolean;
  }) =>
    requestJson<IntegrationStatus>("/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  testAlpaca: () =>
    requestJson<{ connected: boolean; message?: string; mode?: string; equity?: number; cash?: number }>(
      "/settings/test-alpaca",
      { method: "POST" }
    ),
};
