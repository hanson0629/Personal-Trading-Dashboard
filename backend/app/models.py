from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Holding(Base):
    __tablename__ = "holdings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(24), nullable=False, default="us_equity")
    market: Mapped[str] = mapped_column(String(16), nullable=False, default="US")  # US | HK | CRYPTO
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")  # USD | HKD
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    avg_cost: Mapped[float] = mapped_column(Float, nullable=False)  # in native currency
    purchase_date: Mapped[str] = mapped_column(String(16), nullable=False, default="2025-01-15")
    sector: Mapped[str] = mapped_column(String(64), nullable=False, default="Broad Market")
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="paper")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    asset_class: Mapped[str] = mapped_column(String(24), nullable=False, default="us_equity")
    market: Mapped[str] = mapped_column(String(16), nullable=False, default="US")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    side: Mapped[str] = mapped_column(String(16), nullable=False)  # BUY | SELL | DEPOSIT | WITHDRAW
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)  # native currency
    fees: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fx_rate_to_usd: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    realized_pnl_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    order_type: Mapped[str] = mapped_column(String(16), nullable=False, default="MARKET")
    broker: Mapped[str] = mapped_column(String(24), nullable=False, default="paper")
    external_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    asset_class: Mapped[str] = mapped_column(String(24), nullable=False, default="us_equity")
    market: Mapped[str] = mapped_column(String(16), nullable=False, default="US")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    side: Mapped[str] = mapped_column(String(8), nullable=False)  # BUY | SELL
    order_type: Mapped[str] = mapped_column(String(16), nullable=False, default="MARKET")  # MARKET | LIMIT | STOP | STOP_LIMIT
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    take_profit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_loss_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    parent_order_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    leg_role: Mapped[str | None] = mapped_column(String(24), nullable=True)  # ENTRY | TAKE_PROFIT | STOP_LOSS
    oco_group_id: Mapped[str | None] = mapped_column(String(48), index=True, nullable=True)
    filled_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="FILLED")  # FILLED | OPEN | PENDING_PARENT | CANCELLED | REJECTED
    broker: Mapped[str] = mapped_column(String(24), nullable=False, default="paper")  # paper | alpaca
    external_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    estimated_total_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    filled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WatchlistItem(Base):
    __tablename__ = "watchlist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(24), nullable=False, default="us_equity")
    market: Mapped[str] = mapped_column(String(16), nullable=False, default="US")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    date: Mapped[str] = mapped_column(String(16), unique=True, index=True, nullable=False)
    total_equity_usd: Mapped[float] = mapped_column(Float, nullable=False)
    invested_value_usd: Mapped[float] = mapped_column(Float, nullable=False)
    cash_usd: Mapped[float] = mapped_column(Float, nullable=False)
    cost_basis_usd: Mapped[float] = mapped_column(Float, nullable=False)
    unrealized_pnl_usd: Mapped[float] = mapped_column(Float, nullable=False)
    realized_pnl_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    net_cash_flow_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    twr_index: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    benchmark_spy_index: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="replayed")  # replayed | live


class AccountBalance(Base):
    __tablename__ = "account_balances"

    currency: Mapped[str] = mapped_column(String(8), primary_key=True)
    cash_balance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    initial_capital: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
