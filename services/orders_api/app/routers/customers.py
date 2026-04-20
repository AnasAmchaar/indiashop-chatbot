"""Per-customer endpoints: order history. Requires the caller's JWT to match
the email in the path (no cross-customer lookups)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_self
from ..database import get_db
from ..models import Order, User
from ..schemas import OrderSummaryOut

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("/{email}/orders", response_model=list[OrderSummaryOut])
def list_customer_orders(
    email: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderSummaryOut]:
    require_self(current_user, email)
    stmt = (
        select(Order)
        .where(Order.customer_email == email)
        .order_by(Order.created_at.desc())
    )
    return [OrderSummaryOut.model_validate(o) for o in db.execute(stmt).scalars()]
