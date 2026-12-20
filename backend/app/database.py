from __future__ import annotations

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _build_engine():
    settings = get_settings()
    connect_args = {}
    if settings.database_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    return create_engine(settings.database_url, connect_args=connect_args, future=True)


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def ensure_schema_migrations(target_engine=engine) -> None:
    """Idempotently add new columns/indexes to existing SQLite tables."""
    inspector = inspect(target_engine)
    table_names = set(inspector.get_table_names())

    alter_specs: dict[str, list[tuple[str, str]]] = {
        "orders": [
            ("stop_price", "FLOAT"),
            ("take_profit_price", "FLOAT"),
            ("stop_loss_price", "FLOAT"),
            ("parent_order_id", "INTEGER"),
            ("leg_role", "VARCHAR(24)"),
            ("oco_group_id", "VARCHAR(48)"),
        ],
        "portfolio_snapshots": [
            ("net_cash_flow_usd", "FLOAT NOT NULL DEFAULT 0.0"),
            ("twr_index", "FLOAT NOT NULL DEFAULT 100.0"),
            ("source", "VARCHAR(24) NOT NULL DEFAULT 'replayed'"),
        ],
    }

    statements: list[str] = []
    for table, cols in alter_specs.items():
        if table not in table_names:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table)}
        for col_name, col_ddl in cols:
            if col_name not in existing_cols:
                statements.append(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}")

    if "orders" in table_names:
        statements.append("CREATE INDEX IF NOT EXISTS ix_orders_parent_order_id ON orders (parent_order_id)")
        statements.append("CREATE INDEX IF NOT EXISTS ix_orders_oco_group_id ON orders (oco_group_id)")

    if not statements:
        return

    with target_engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
