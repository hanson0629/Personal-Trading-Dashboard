export type MarketType = "US" | "HK" | "CRYPTO";
export type RatingType = "STRONG BUY" | "BUY MORE" | "HOLD" | "TRIM" | "SELL";
export type BaseCurrency = "USD" | "HKD";
export type OrderType = "MARKET" | "LIMIT" | "STOP" | "STOP_LIMIT";

export interface Quote {
  symbol: string;
  name: string;
  market: string;
  asset_class: string;
  currency: string;
  price: number;
  prev_close: number;
  change: number;
  change_pct: number;
  day_high: number;
  day_low: number;
  volume: number;
  avg_volume: number;
  market_cap?: number | null;
  pe_ratio?: number | null;
  tv_symbol: string;
  board_lot: number;
  data_source: string;
  timestamp: string;
}

export interface OHLCVBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema20: number | null;
  ema50: number | null;
  ema200: number | null;
  bb_upper: number | null;
  bb_lower: number | null;
  rsi14: number | null;
}

export interface MarketHistoryResponse {
  symbol: string;
  name: string;
  market: string;
  currency: string;
  tv_symbol: string;
  interval: string;
  data_source: string;
  bars: OHLCVBar[];
}

export interface Holding {
  id: number;
  symbol: string;
  name: string;
  asset_class: string;
  market: string;
  currency: string;
  quantity: number;
  avg_cost: number;
  current_price: number;
  prev_close: number;
  market_value_native: number;
  cost_basis_native: number;
  market_value_usd: number;
  cost_basis_usd: number;
  unrealized_pnl_native: number;
  unrealized_pnl_usd: number;
  unrealized_pnl_pct: number;
  day_change_usd: number;
  day_change_pct: number;
  weight_pct: number;
  purchase_date: string;
  sector: string;
  source: string;
  notes: string;
  tv_symbol: string;
  data_source: string;
}

export interface AllocationSlice {
  label: string;
  key: string;
  value_usd: number;
  weight_pct: number;
}

export interface PortfolioSummary {
  base_currency: BaseCurrency;
  fx_usd_hkd: number;
  total_equity_usd: number;
  invested_value_usd: number;
  cash_usd: number;
  cash_hkd: number;
  total_cash_usd: number;
  cost_basis_usd: number;
  unrealized_pnl_usd: number;
  unrealized_pnl_pct: number;
  realized_pnl_usd: number;
  total_pnl_usd: number;
  total_pnl_pct: number;
  day_pnl_usd: number;
  day_pnl_pct: number;
  holdings_count: number;
  win_rate_pct: number;
  best_performer: { symbol: string; pnl_pct: number; pnl_usd: number } | null;
  worst_performer: { symbol: string; pnl_pct: number; pnl_usd: number } | null;
  allocation_by_market: AllocationSlice[];
  allocation_by_sector: AllocationSlice[];
  holdings: Holding[];
  data_source: string;
  updated_at: string;
}

export interface EquityCurvePoint {
  date: string;
  total_equity_usd: number;
  invested_value_usd: number;
  cash_usd: number;
  unrealized_pnl_usd: number;
  benchmark_value_usd: number;
  return_pct: number;
  benchmark_return_pct: number;
  cost_basis_usd?: number;
  realized_pnl_usd?: number;
  net_cash_flow_usd?: number;
  twr_return_pct?: number;
  snapshot_source?: string;
}

export interface PortfolioSnapshotRecord {
  date: string;
  total_equity_usd: number;
  invested_value_usd: number;
  cash_usd: number;
  cost_basis_usd: number;
  unrealized_pnl_usd: number;
  realized_pnl_usd: number;
  net_cash_flow_usd: number;
  twr_index: number;
  benchmark_spy_index: number;
  source: string;
}

export interface OrderPreview {
  symbol: string;
  name: string;
  market: string;
  currency: string;
  side: "BUY" | "SELL";
  order_type: OrderType;
  quantity: number;
  reference_price: number;
  estimated_notional_native: number;
  estimated_fees_native: number;
  estimated_total_native: number;
  estimated_total_usd: number;
  fx_usd_hkd: number;
  available_cash_usd: number;
  available_shares: number;
  projected_weight_pct: number;
  broker: "paper" | "alpaca";
  can_execute: boolean;
  warnings: string[];
  suggested_stop_loss: number | null;
  suggested_take_profit: number | null;
  board_lot?: number;
  rounded_quantity?: number | null;
  stop_price?: number | null;
  take_profit_price?: number | null;
  stop_loss_price?: number | null;
  bracket_risk_usd?: number | null;
  bracket_reward_usd?: number | null;
  bracket_rr_ratio?: number | null;
}

export interface OrderRecord {
  id: number;
  symbol: string;
  name: string;
  asset_class: string;
  market: string;
  currency: string;
  side: "BUY" | "SELL";
  order_type: OrderType;
  quantity: number;
  limit_price: number | null;
  stop_price?: number | null;
  take_profit_price?: number | null;
  stop_loss_price?: number | null;
  parent_order_id?: number | null;
  leg_role?: string | null;
  oco_group_id?: string | null;
  filled_price: number | null;
  status: "FILLED" | "OPEN" | "PENDING_PARENT" | "CANCELLED" | "REJECTED";
  broker: string;
  external_order_id: string | null;
  estimated_total_usd: number;
  notes: string;
  created_at: string;
  filled_at: string | null;
}

export interface TransactionRecord {
  id: number;
  symbol: string;
  asset_class: string;
  market: string;
  currency: string;
  side: string;
  quantity: number;
  price: number;
  fees: number;
  fx_rate_to_usd: number;
  realized_pnl_usd: number | null;
  order_type: string;
  broker: string;
  external_order_id: string | null;
  notes: string;
  executed_at: string;
}

export interface FactorScores {
  trend: number;
  momentum: number;
  valuation_quality: number;
  risk_adjusted: number;
  position_sizing: number;
}

export interface TechnicalMetrics {
  rsi14: number;
  macd: number;
  macd_signal: number;
  macd_hist: number;
  ema20: number;
  ema50: number;
  ema200: number;
  adx14: number;
  atr14: number;
  atr_pct: number;
  bb_percent_b: number;
  rvol: number;
  return_1m_pct: number;
  return_3m_pct: number;
  return_6m_pct: number;
  relative_strength_3m_pct: number;
  position_in_52w_pct: number;
}

export interface RiskMetrics {
  annualized_volatility_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  beta: number;
  max_drawdown_pct: number;
  var_95_daily_pct: number;
  suggested_stop_loss: number;
  suggested_take_profit: number;
  risk_reward_ratio: number;
  kelly_target_weight_pct: number;
}

export interface FundamentalMetrics {
  pe_ratio: number | null;
  forward_pe: number | null;
  peg_ratio: number | null;
  ev_ebitda: number | null;
  fcf_yield_pct: number | null;
  revenue_growth_pct: number | null;
  profit_margin_pct: number | null;
  roe_pct: number | null;
  fair_value_upside_pct: number | null;
}

export interface AssetAdvice {
  symbol: string;
  name: string;
  market: string;
  asset_class: string;
  currency: string;
  current_price: number;
  avg_cost: number | null;
  quantity: number;
  unrealized_pnl_pct: number | null;
  portfolio_weight_pct: number;
  benchmark_symbol: string;
  action: RatingType;
  composite_score: number;
  confidence_pct: number;
  suggested_delta_pct: number;
  factors: FactorScores;
  technicals: TechnicalMetrics;
  risk: RiskMetrics;
  fundamentals: FundamentalMetrics;
  bullish_drivers: string[];
  bearish_risks: string[];
  rationale_summary: string;
  ai_memo: string | null;
  ai_provider: string;
  tv_symbol: string;
  data_source: string;
  benchmark_source?: string;
}

export interface PortfolioRiskSummary {
  portfolio_beta: number;
  portfolio_volatility_pct: number;
  portfolio_sharpe: number;
  portfolio_max_drawdown_pct: number;
  portfolio_var_95_usd: number;
  diversification_score: number;
  top_concentration_symbol: string | null;
  top_concentration_pct: number;
  action_counts: Record<string, number>;
}

export interface PortfolioAdvisorResponse {
  risk_profile: string;
  generated_at: string;
  portfolio_risk: PortfolioRiskSummary;
  recommendations: AssetAdvice[];
}

export interface OpportunityCard {
  symbol: string;
  name: string;
  market: string;
  asset_class: string;
  currency: string;
  sector: string;
  price: number;
  change_pct: number;
  bullish_score: number;
  conviction: "HIGH" | "MEDIUM" | "WATCH";
  setup_tags: string[];
  why_bullish_headline: string;
  why_bullish_points: string[];
  key_risks: string[];
  entry_zone: string;
  stop_loss: number;
  target_price: number;
  risk_reward_ratio: number;
  in_portfolio: boolean;
  in_watchlist: boolean;
  technicals: TechnicalMetrics;
  fundamentals: FundamentalMetrics;
  tv_symbol: string;
  data_source: string;
}

export interface ScannerResponse {
  market_filter: string;
  generated_at: string;
  universe_scanned: number;
  simulated_excluded?: number;
  has_mixed_sources?: boolean;
  opportunities: OpportunityCard[];
}

export interface NewsArticle {
  id: string;
  title: string;
  condensed_summary: string;
  source: string;
  url: string;
  published_at: string;
  symbols: string[];
  market: string;
  sentiment: "BULLISH" | "BEARISH" | "NEUTRAL";
  sentiment_score: number;
  impact_level: "HIGH" | "MEDIUM" | "LOW";
  affects_portfolio: boolean;
}

export interface NewsBriefResponse {
  generated_at: string;
  ai_provider: string;
  market_pulse: string;
  key_takeaways: string[];
  portfolio_impact_summary: string;
  sentiment_breakdown: Record<string, number>;
  articles: NewsArticle[];
}

export interface WatchlistItem {
  symbol: string;
  name: string;
  market: string;
  asset_class: string;
  currency: string;
  price: number;
  change_pct: number;
  tv_symbol: string;
  notes: string;
}

export interface SearchInstrument {
  symbol: string;
  name: string;
  market: string;
  asset_class: string;
  currency: string;
  sector: string;
  price: number;
  change_pct: number;
  tv_symbol: string;
  board_lot: number;
}

export interface IntegrationStatus {
  alpaca_configured: boolean;
  alpaca_paper: boolean;
  finnhub_configured: boolean;
  active_llm_provider: string;
  llm_providers_configured: Record<string, boolean>;
  market_data_mode: string;
  base_currency: BaseCurrency;
  risk_profile: "conservative" | "balanced" | "aggressive";
  fx_usd_hkd: number;
  enforce_hkex_board_lot?: boolean;
}

export interface CsvImportResult {
  imported: number;
  updated: number;
  skipped: number;
  errors: string[];
  holdings_count: number;
}
