"""Return-Merchandise-Authorization (RMA) endpoints.

Flow:
    POST /returns       -> create a return, generate a PDF label in MinIO
    GET  /returns/{id}  -> status + presigned label URL
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..database import get_db
from ..models import Order, OrderItem, Return
from ..pdf import render_return_label_pdf
from ..schemas import ReturnIn, ReturnOut
from ..storage.minio_client import ensure_bucket, presigned_get_url, put_object

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/returns", tags=["returns"])

ELIGIBLE_STATUSES = {"expedie", "livre", "litige"}


def _to_out(ret: Return) -> ReturnOut:
    out = ReturnOut.model_validate(ret)
    if ret.label_object_key:
        try:
            out.label_url = presigned_get_url(
                settings.minio_returns_bucket, ret.label_object_key
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not sign return label URL: %s", e)
    return out


@router.post("", response_model=ReturnOut, status_code=201)
def create_return(payload: ReturnIn, db: Session = Depends(get_db)) -> ReturnOut:
    order = db.execute(
        select(Order)
        .where(Order.id == payload.order_id)
        .options(selectinload(Order.items))
    ).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail=f"Order {payload.order_id} not found")

    if order.status not in ELIGIBLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Order {order.id} is in status '{order.status}'; returns are only "
                "accepted once the package has been shipped or delivered."
            ),
        )

    matching_items: list[OrderItem] = [i for i in order.items if i.sku == payload.item_sku]
    if not matching_items:
        raise HTTPException(
            status_code=404,
            detail=f"SKU {payload.item_sku} not found on order {order.id}",
        )
    refund = sum(i.unit_price * i.quantity for i in matching_items)

    ret = Return(
        order_id=order.id,
        item_sku=payload.item_sku,
        reason=payload.reason,
        status="approved",
        refund_amount=float(refund),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(ret)
    db.commit()
    db.refresh(ret)

    # Generate + store the PDF label
    try:
        ensure_bucket(settings.minio_returns_bucket)
        pdf_bytes = render_return_label_pdf(ret, order)
        object_key = f"returns/{ret.id}/{uuid.uuid4().hex}_label.pdf"
        put_object(
            settings.minio_returns_bucket, object_key, pdf_bytes, "application/pdf"
        )
        ret.label_object_key = object_key
        db.add(ret)
        db.commit()
        db.refresh(ret)
    except Exception as e:  # noqa: BLE001
        logger.exception("Failed to render or store return label")
        raise HTTPException(status_code=502, detail=f"Label storage failed: {e}") from e

    return _to_out(ret)


@router.get("/{return_id}", response_model=ReturnOut)
def get_return(return_id: int, db: Session = Depends(get_db)) -> ReturnOut:
    ret = db.get(Return, return_id)
    if not ret:
        raise HTTPException(status_code=404, detail=f"Return {return_id} not found")
    return _to_out(ret)
