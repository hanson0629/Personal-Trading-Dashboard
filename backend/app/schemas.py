from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


MarketType = Literal["US", "HK", "CRYPTO"]
AssetClassType = Literal["us_equity", "hk_equity", "crypto", "etf"]
SideType = Literal["BUY", "SELL"]
OrderType = Literal["MARKET", "LIMIT", "STOP", "STOP_LIMIT"]
BrokerType = Literal["paper", "alpaca"]
RatingType = Literal["STRONG BUY", "BUY MORE", "HOLD", "TRIM", "SELL"]


class Quote(BaseModel):
    symbol: str
    name: str
    market: str
    asset_class: str
    currency: str
    price: float
    prev_close: float
    change: float
    change_pct: float
    day_high: float
    day_low: float
    volume: float
    avg_volume: float
    market_cap: float | None = None
    pe_ratio: float | None = None
    tv_symbol: str
    board_lot: int = 1
    data_source: str = "simulated"
    timestamp: str


class OHLCVBar(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    ema20: float | None = None
    ema50: float | None = None
    ema200: float | None = None
    bb_upper: float | None = None
    bb_lower: float | None = None
    rsi14: float | None = None


class MarketHistoryResponse(BaseModel):
    symbol: str
    name: str
    market: str
    currency: str
    tv_symbol: str
    interval: str
    data_source: str
    bars: list[OHLCVBar]


class HoldingOut(BaseModel):
    id: int
    symbol: str
    name: str
    asset_class: str
    market: str
    currency: str
    quantity: float
    avg_cost: float
    current_price: float
    prev_close: float
    market_value_native: float
    cost_basis_native: float
    market_value_usd: float
    cost_basis_usd: float
    unrealized_pnl_native: float
    unrealized_pnl_usd: float
    unrealized_pnl_pct: float
    day_change_usd: float
    day_change_pct: float
    weight_pct: float
    purchase_date: str
    sector: str
    source: str
    notes: str
    tv_symbol: str
    data_source: str


class AllocationSlice(BaseModel):
    label: str
    key: str
    value_usd: float
    weight_pct: float


class PortfolioSummary(BaseModel):
    base_currency: str
    fx_usd_hkd: float
    total_equity_usd: float
    invested_value_usd: float
    cash_usd: float
    cash_hkd: float
    total_cash_usd: float
    cost_basis_usd: float
    unrealized_pnl_usd: float
    unrealized_pnl_pct: float
    realized_pnl_usd: float
    total_pnl_usd: float
    total_pnl_pct: float
    day_pnl_usd: float
    day_pnl_pct: float
    holdings_count: int
    win_rate_pct: float
    best_performer: dict[str, Any] | None = None
    worst_performer: dict[str, Any] | None = None
    allocation_by_market: list[AllocationSlice]
    allocation_by_sector: list[AllocationSlice]
    holdings: list[HoldingOut]
    data_source: str
    updated_at: str


class EquityCurvePoint(BaseModel):
    date: str
    total_equity_usd: float
    invested_value_usd: float
    cash_usd: float
    unrealized_pnl_usd: float
    benchmark_value_usd: float
    return_pct: float
    benchmark_return_pct: float
    cost_basis_usd: float = 0.0
    realized_pnl_usd: float = 0.0
    net_cash_flow_usd: float = 0.0
    twr_return_pct: float = 0.0
    snapshot_source: str = "replayed"


class PortfolioSnapshotOut(BaseModel):
    date: str
    total_equity_usd: float
    invested_value_usd: float
    cash_usd: float
    cost_basis_usd: float
    unrealized_pnl_usd: float
    realized_pnl_usd: float
    net_cash_flow_usd: float
    twr_index: float
    benchmark_spy_index: float
    source: str

    model_config = {"from_attributes": True}


class HoldingCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=32)
    name: str | None = None
    market: str | None = None
    asset_class: str | None = None
    currency: str | None = None
    quantity: float = Field(..., gt=0)
    avg_cost: float = Field(..., gt=0)
    purchase_date: str | None = None
    sector: str | None = None
    notes: str = ""
    source: str = "manual"


class HoldingUpdate(BaseModel):
    quantity: float | None = Field(default=None, gt=0)
    avg_cost: float | None = Field(default=None, gt=0)
    purchase_date: str | None = None
    sector: str | None = None
    notes: str | None = None


class CashAdjustRequest(BaseModel):
    currency: Literal["USD", "HKD"] = "USD"
    amount: float
    mode: Literal["set", "deposit", "withdraw"] = "deposit"


class CsvImportRow(BaseModel):
    symbol: str
    quantity: float
    avg_cost: float
    purchase_date: str | None = None
    currency: str | None = None
    market: str | None = None
    name: str | None = None
    notes: str = ""


class CsvImportResult(BaseModel):
    imported: int
    updated: int
    skipped: int
    errors: list[str]
    holdings_count: int


class OrderRequest(BaseModel):
    symbol: str
    side: SideType
    order_type: OrderType = "MARKET"
    quantity: float = Field(..., gt=0)
    limit_price: float | None = Field(default=None, gt=0)
    stop_price: float | None = Field(default=None, gt=0)
    take_profit_price: float | None = Field(default=None, gt=0)
    stop_loss_price: float | None = Field(default=None, gt=0)
    round_to_board_lot: bool = False
    broker: BrokerType = "paper"
    notes: str = ""


class OrderPreview(BaseModel):
    symbol: str
    name: str
    market: str
    currency: str
    side: SideType
    order_type: OrderType
    quantity: float
    reference_price: float
    estimated_notional_native: float
    estimated_fees_native: float
    estimated_total_native: float
    estimated_total_usd: float
    fx_usd_hkd: float
    available_cash_usd: float
    available_shares: float
    projected_weight_pct: float
    broker: BrokerType
    can_execute: bool
    warnings: list[str]
    suggested_stop_loss: float | None = None
    suggested_take_profit: float | None = None
    board_lot: int = 1
    rounded_quantity: float | None = None
    stop_price: float | None = None
    take_profit_price: float | None = None
    stop_loss_price: float | None = None
    bracket_risk_usd: float | None = None
    bracket_reward_usd: float | None = None
    bracket_rr_ratio: float | None = None


class OrderOut(BaseModel):
    id: int
    symbol: str
    name: str
    asset_class: str
    market: str
    currency: str
    side: str
    order_type: str
    quantity: float
    limit_price: float | None
    stop_price: float | None = None
    take_profit_price: float | None = None
    stop_loss_price: float | None = None
    parent_order_id: int | None = None
    leg_role: str | None = None
    oco_group_id: str | None = None
    filled_price: float | None
    status: str
    broker: str
    external_order_id: str | None
    estimated_total_usd: float
    notes: str
    created_at: datetime
    filled_at: datetime | None

    model_config = {"from_attributes": True}


class TransactionOut(BaseModel):
    id: int
    symbol: str
    asset_class: str
    market: str
    currency: str
    side: str
    quantity: float
    price: float
    fees: float
    fx_rate_to_usd: float
    realized_pnl_usd: float | None
    order_type: str
    broker: str
    external_order_id: str | None
    notes: str
    executed_at: datetime

    model_config = {"from_attributes": True}


class FactorScores(BaseModel):
    trend: float  # -100 to 100
    momentum: float  # -100 to 100
    valuation_quality: float  # -100 to 100
    risk_adjusted: float  # -100 to 100
    position_sizing: float  # -100 to 100


class TechnicalMetrics(BaseModel):
    rsi14: float
    macd: float
    macd_signal: float
    macd_hist: float
    ema20: float
    ema50: float
    ema200: float
    adx14: float
    atr14: float
    atr_pct: float
    bb_percent_b: float
    rvol: float
    return_1m_pct: float
    return_3m_pct: float
    return_6m_pct: float
    relative_strength_3m_pct: float
    position_in_52w_pct: float


class RiskMetrics(BaseModel):
    annualized_volatility_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    beta: float
    max_drawdown_pct: float
    var_95_daily_pct: float
    suggested_stop_loss: float
    suggested_take_profit: float
    risk_reward_ratio: float
    kelly_target_weight_pct: float


class FundamentalMetrics(BaseModel):
    pe_ratio: float | None = None
    forward_pe: float | None = None
    peg_ratio: float | None = None
    ev_ebitda: float | None = None
    fcf_yield_pct: float | None = None
    revenue_growth_pct: float | None = None
    profit_margin_pct: float | None = None
    roe_pct: float | None = None
    fair_value_upside_pct: float | None = None


class AssetAdvice(BaseModel):
    symbol: str
    name: str
    market: str
    asset_class: str
    currency: str
    current_price: float
    avg_cost: float | None = None
    quantity: float = 0.0
    unrealized_pnl_pct: float | None = None
    portfolio_weight_pct: float = 0.0
    benchmark_symbol: str
    action: RatingType
    composite_score: float  # -100 to 100
    confidence_pct: float  # 45 to 96
    suggested_delta_pct: float  # e.g. +3.0% add, -5.0% trim, 0% hold
    factors: FactorScores
    technicals: TechnicalMetrics
    risk: RiskMetrics
    fundamentals: FundamentalMetrics
    bullish_drivers: list[str]
    bearish_risks: list[str]
    rationale_summary: str
    ai_memo: str | None = None
    ai_provider: str = "quant_engine"
    tv_symbol: str
    data_source: str
    benchmark_source: str = "simulated"


class PortfolioRiskSummary(BaseModel):
    portfolio_beta: float
    portfolio_volatility_pct: float
    portfolio_sharpe: float
    portfolio_max_drawdown_pct: float
    portfolio_var_95_usd: float
    diversification_score: float
    top_concentration_symbol: str | None = None
    top_concentration_pct: float = 0.0
    action_counts: dict[str, int]


class PortfolioAdvisorResponse(BaseModel):
    risk_profile: str
    generated_at: str
    portfolio_risk: PortfolioRiskSummary
    recommendations: list[AssetAdvice]


class OpportunityCard(BaseModel):
    symbol: str
    name: str
    market: str
    asset_class: str
    currency: str
    sector: str
    price: float
    change_pct: float
    bullish_score: float  # 0 to 100
    conviction: Literal["HIGH", "MEDIUM", "WATCH"]
    setup_tags: list[str]
    why_bullish_headline: str
    why_bullish_points: list[str]
    key_risks: list[str]
    entry_zone: str
    stop_loss: float
    target_price: float
    risk_reward_ratio: float
    in_portfolio: bool
    in_watchlist: bool
    technicals: TechnicalMetrics
    fundamentals: FundamentalMetrics
    tv_symbol: str
    data_source: str


class ScannerResponse(BaseModel):
    market_filter: str
    generated_at: str
    universe_scanned: int
    simulated_excluded: int = 0
    has_mixed_sources: bool = False
    opportunities: list[OpportunityCard]


class NewsArticle(BaseModel):
    id: str
    title: str
    condensed_summary: str
    source: str
    url: str
    published_at: str
    symbols: list[str]
    market: str  # US | HK | CRYPTO | MACRO
    sentiment: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    sentiment_score: float  # -1.0 to 1.0
    impact_level: Literal["HIGH", "MEDIUM", "LOW"]
    affects_portfolio: bool = False


class NewsBriefResponse(BaseModel):
    generated_at: str
    ai_provider: str
    market_pulse: str
    key_takeaways: list[str]
    portfolio_impact_summary: str
    sentiment_breakdown: dict[str, int]
    articles: list[NewsArticle]


class WatchlistItemOut(BaseModel):
    symbol: str
    name: str
    market: str
    asset_class: str
    currency: str
    price: float
    change_pct: float
    tv_symbol: str
    notes: str


class WatchlistAddRequest(BaseModel):
    symbol: str
    notes: str = ""


class IntegrationStatus(BaseModel):
    alpaca_configured: bool
    alpaca_paper: bool
    finnhub_configured: bool
    active_llm_provider: str
    llm_providers_configured: dict[str, bool]
    market_data_mode: str
    base_currency: str
    risk_profile: str
    fx_usd_hkd: float
    enforce_hkex_board_lot: bool = False


class SettingsUpdateRequest(BaseModel):
    base_currency: Literal["USD", "HKD"] | None = None
    risk_profile: Literal["conservative", "balanced", "aggressive"] | None = None
    alpaca_paper: bool | None = None
    llm_provider: Literal["auto", "gemini", "openai", "anthropic", "none"] | None = None
    enforce_hkex_board_lot: bool | None = None
