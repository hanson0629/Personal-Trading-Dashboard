from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Order
from app.schemas import OrderOut, OrderPreview, OrderRequest
from app.services.execution import (
    cancel_order,
    evaluate_open_orders,
    execute_order,
    preview_order,
    sync_open_alpaca_orders,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreview)
def preview_trade_order(payload: OrderRequest, db: Session = Depends(get_db)):
    return preview_order(db, payload)


@router.post("", response_model=OrderOut)
def place_trade_order(payload: OrderRequest, db: Session = Depends(get_db)):
    try:
        return execute_order(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/sync-alpaca")
def sync_alpaca_orders(db: Session = Depends(get_db)):
    return sync_open_alpaca_orders(db, force=True)


@router.get("", response_model=list[OrderOut])
def list_orders(
    status: str | None = Query(default=None),
    limit: int = Query(default=80, ge=1, le=300),
    db: Session = Depends(get_db),
):
    evaluate_open_orders(db)
    sync_open_alpaca_orders(db, force=False)
    q = db.query(Order)
    if status:
        q = q.filter(Order.status == status.upper())
    return q.order_by(Order.created_at.desc()).limit(limit).all()


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_trade_order(order_id: int, db: Session = Depends(get_db)):
    try:
        return cancel_order(db, order_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
