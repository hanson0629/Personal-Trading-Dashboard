from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Holding, PortfolioSnapshot, Transaction
from app.schemas import (
    CashAdjustRequest,
    CsvImportResult,
    EquityCurvePoint,
    HoldingCreate,
    HoldingUpdate,
    PortfolioSnapshotOut,
    PortfolioSummary,
    TransactionOut,
)
from app.services.execution import evaluate_open_orders, sync_open_alpaca_orders
from app.services.portfolio import (
    capture_today_snapshot,
    compute_equity_curve,
    ensure_account_balances,
    export_holdings_csv,
    get_portfolio_summary,
    import_holdings_from_csv,
    rebuild_portfolio_snapshots,
    record_cash_transaction,
    reset_portfolio,
    sync_from_alpaca,
    upsert_manual_holding,
)

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


class ResetRequest(BaseModel):
    mode: str = "demo"  # demo | empty
    starting_cash_usd: float = 100000.0


class CsvTextImportRequest(BaseModel):
    csv_text: str
    replace_existing: bool = False


@router.get("/summary", response_model=PortfolioSummary)
def portfolio_summary(force_tick: bool = False, db: Session = Depends(get_db)):
    evaluate_open_orders(db)
    sync_open_alpaca_orders(db, force=False)
    return get_portfolio_summary(db, force_tick=force_tick)


@router.get("/equity-curve", response_model=list[EquityCurvePoint])
def portfolio_equity_curve(
    days: int = Query(default=90, ge=14, le=260),
    rebuild: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return compute_equity_curve(db, days=days, rebuild=rebuild)


@router.get("/snapshots", response_model=list[PortfolioSnapshotOut])
def portfolio_snapshots(limit: int = Query(default=180, ge=1, le=365), db: Session = Depends(get_db)):
    rows = db.query(PortfolioSnapshot).order_by(PortfolioSnapshot.date.desc()).limit(limit).all()
    return list(reversed(rows))


@router.post("/snapshots/capture")
def capture_portfolio_snapshot(rebuild: bool = Query(default=False), db: Session = Depends(get_db)):
    if rebuild:
        snaps = rebuild_portfolio_snapshots(db, days=180, preserve_live=False)
        latest = snaps[-1] if snaps else capture_today_snapshot(db)
    else:
        latest = capture_today_snapshot(db)
    count = db.query(PortfolioSnapshot).count()
    return {
        "date": latest.date,
        "snapshots_count": count,
        "total_equity_usd": latest.total_equity_usd,
        "source": latest.source,
    }


@router.get("/transactions", response_model=list[TransactionOut])
def portfolio_transactions(limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.query(Transaction).order_by(Transaction.executed_at.desc()).limit(limit).all()
    return rows


@router.post("/holdings")
def add_holding(payload: HoldingCreate, db: Session = Depends(get_db)):
    row, created = upsert_manual_holding(
        db,
        symbol=payload.symbol,
        quantity=payload.quantity,
        avg_cost=payload.avg_cost,
        purchase_date=payload.purchase_date,
        name=payload.name,
        market=payload.market,
        asset_class=payload.asset_class,
        currency=payload.currency,
        sector=payload.sector,
        notes=payload.notes,
        source=payload.source,
    )
    return {"id": row.id, "symbol": row.symbol, "created": created}


@router.patch("/holdings/{holding_id}")
def update_holding(holding_id: int, payload: HoldingUpdate, db: Session = Depends(get_db)):
    row = db.get(Holding, holding_id)
    if not row:
        raise HTTPException(status_code=404, detail="Holding not found")
    if payload.quantity is not None:
        row.quantity = payload.quantity
    if payload.avg_cost is not None:
        row.avg_cost = payload.avg_cost
    if payload.purchase_date is not None:
        row.purchase_date = payload.purchase_date
    if payload.sector is not None:
        row.sector = payload.sector
    if payload.notes is not None:
        row.notes = payload.notes
    db.commit()
    db.refresh(row)
    try:
        capture_today_snapshot(db)
    except Exception:
        pass
    return {"id": row.id, "symbol": row.symbol, "quantity": row.quantity, "avg_cost": row.avg_cost}


@router.delete("/holdings/{holding_id}")
def delete_holding(holding_id: int, db: Session = Depends(get_db)):
    row = db.get(Holding, holding_id)
    if not row:
        raise HTTPException(status_code=404, detail="Holding not found")
    sym = row.symbol
    db.delete(row)
    db.commit()
    try:
        capture_today_snapshot(db)
    except Exception:
        pass
    return {"deleted": True, "symbol": sym}


@router.post("/cash")
def adjust_cash(payload: CashAdjustRequest, db: Session = Depends(get_db)):
    usd, hkd = ensure_account_balances(db)
    target = usd if payload.currency == "USD" else hkd
    prev_balance = float(target.cash_balance)
    if payload.mode == "set":
        if payload.amount < 0:
            raise HTTPException(status_code=400, detail="Cash balance cannot be negative.")
        target.cash_balance = round(payload.amount, 2)
    elif payload.mode == "deposit":
        if payload.amount <= 0:
            raise HTTPException(status_code=400, detail="Deposit amount must be positive.")
        target.cash_balance = round(target.cash_balance + payload.amount, 2)
    elif payload.mode == "withdraw":
        if payload.amount <= 0 or payload.amount > target.cash_balance:
            raise HTTPException(status_code=400, detail="Invalid withdrawal amount.")
        target.cash_balance = round(target.cash_balance - payload.amount, 2)
    db.commit()
    record_cash_transaction(db, payload.currency, payload.mode, payload.amount, prev_balance)
    try:
        capture_today_snapshot(db)
    except Exception:
        pass
    return {"currency": target.currency, "cash_balance": target.cash_balance}


@router.post("/import-csv", response_model=CsvImportResult)
async def import_csv_file(
    file: UploadFile = File(...),
    replace_existing: bool = Form(default=False),
    db: Session = Depends(get_db),
):
    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return import_holdings_from_csv(db, text, replace_existing=replace_existing)


@router.post("/import-csv-text", response_model=CsvImportResult)
def import_csv_text(payload: CsvTextImportRequest, db: Session = Depends(get_db)):
    return import_holdings_from_csv(db, payload.csv_text, replace_existing=payload.replace_existing)


@router.get("/export-csv", response_class=PlainTextResponse)
def export_csv(db: Session = Depends(get_db)):
    return PlainTextResponse(
        content=export_holdings_csv(db),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="meridian-portfolio.csv"'},
    )


@router.get("/csv-template", response_class=PlainTextResponse)
def csv_template():
    sample = (
        "symbol,quantity,avg_cost,purchase_date,currency,notes\n"
        "NVDA,50,122.50,2025-07-01,USD,Core US AI chip position\n"
        "VOO,20,510.00,2025-04-15,USD,Long-term S&P 500 core\n"
        "0700.HK,200,385.00,2025-06-10,HKD,Tencent HKEX 2 board lots\n"
        "1211.HK,500,252.00,2025-08-02,HKD,BYD HKEX 1 board lot\n"
        "BTC-USD,0.15,78000.00,2025-05-20,USD,Bitcoin spot allocation\n"
    )
    return PlainTextResponse(
        content=sample,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="meridian-portfolio-template.csv"'},
    )


@router.post("/sync-alpaca")
def sync_alpaca(db: Session = Depends(get_db)):
    try:
        order_sync = sync_open_alpaca_orders(db, force=True)
        res = sync_from_alpaca(db)
        try:
            capture_today_snapshot(db)
        except Exception:
            pass
        res["orders_synced"] = order_sync
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/reset")
def reset_portfolio_endpoint(payload: ResetRequest, db: Session = Depends(get_db)):
    if payload.mode not in ("demo", "empty"):
        raise HTTPException(status_code=400, detail="Mode must be 'demo' or 'empty'.")
    return reset_portfolio(db, mode=payload.mode, starting_cash_usd=payload.starting_cash_usd)
