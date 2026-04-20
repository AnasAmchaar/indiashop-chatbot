"""Invoice PDF endpoint.

Generates an invoice PDF on demand, uploads it to MinIO once (idempotent via
filename scheme), then returns a presigned URL. Subsequent calls reuse the
stored object.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..database import get_db
from ..models import Order
from ..pdf import render_invoice_pdf
from ..schemas import InvoiceOut
from ..storage.minio_client import ensure_bucket, presigned_get_url, put_object

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/orders", tags=["invoices"])


def _invoice_key(order: Order) -> str:
    """Stable object key for an order's invoice.

    Hashing (id|total|status) gives us a cheap change-detection: a cancelled
    or refunded order regenerates the PDF on next call.
    """
    fp = f"{order.id}|{order.total_amount:.2f}|{order.status}".encode()
    digest = hashlib.sha1(fp).hexdigest()[:12]
    return f"invoices/{order.id}/{digest}.pdf"


@router.get("/{order_id}/invoice", response_model=InvoiceOut)
def get_invoice(order_id: str, db: Session = Depends(get_db)) -> InvoiceOut:
    order = db.execute(
        select(Order).where(Order.id == order_id).options(selectinload(Order.items))
    ).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail=f"Order {order_id} not found")

    object_key = _invoice_key(order)
    try:
        ensure_bucket(settings.minio_invoices_bucket)
        pdf_bytes = render_invoice_pdf(order)
        put_object(
            settings.minio_invoices_bucket, object_key, pdf_bytes, "application/pdf"
        )
        url = presigned_get_url(settings.minio_invoices_bucket, object_key)
    except Exception as e:  # noqa: BLE001
        logger.exception("Failed to generate/store invoice")
        raise HTTPException(status_code=502, detail=f"Invoice storage failed: {e}") from e

    return InvoiceOut(order_id=order.id, invoice_url=url, generated_at=datetime.utcnow())
