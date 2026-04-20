"""Shipping address change endpoint.

Policy: address can only be changed while the order is in status
`en_attente` or `paiement_valide`. Once the warehouse has started preparation
(`en_preparation` and beyond), the UI should propose a support ticket.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Order
from ..schemas import AddressChangeIn, AddressChangeOut

router = APIRouter(prefix="/orders", tags=["orders"])

ADDRESS_MUTABLE_STATUSES = {"en_attente", "paiement_valide"}


@router.post("/{order_id}/address", response_model=AddressChangeOut)
def change_address(
    order_id: str,
    payload: AddressChangeIn,
    db: Session = Depends(get_db),
) -> AddressChangeOut:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail=f"Order {order_id} not found")

    if order.status not in ADDRESS_MUTABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Order {order_id} is in status '{order.status}' and can no longer be "
                "edited online. Please open a support ticket to request a change."
            ),
        )

    order.shipping_address = payload.shipping_address
    order.updated_at = datetime.utcnow()
    db.add(order)
    db.commit()
    db.refresh(order)

    return AddressChangeOut(
        order_id=order.id,
        shipping_address=order.shipping_address,
        status=order.status,
        message="Adresse de livraison mise à jour avec succès.",
    )
