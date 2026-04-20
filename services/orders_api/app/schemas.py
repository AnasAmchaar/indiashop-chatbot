from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sku: str
    name: str
    quantity: int
    unit_price: float
    item_status: str
    shipment_id: Optional[int] = None


class ShipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    carrier: str
    tracking_number: str
    tracking_url: str
    status: str
    estimated_delivery: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    delivery_note: Optional[str] = None


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_email: str
    customer_name: str
    shipping_address: str
    status: str
    payment_method: str
    payment_status: str
    total_amount: float
    currency: str
    created_at: datetime
    updated_at: datetime
    notes: Optional[str] = None
    items: list[ItemOut] = Field(default_factory=list)
    shipments: list[ShipmentOut] = Field(default_factory=list)


class OrderTrackingOut(BaseModel):
    order_id: str
    overall_status: str
    shipments: list[ShipmentOut]


class CancelResponse(BaseModel):
    order_id: str
    status: str
    refund_amount: float
    refund_eta_days: int
    message: str


class TicketIn(BaseModel):
    order_id: Optional[str] = None
    customer_email: Optional[str] = None
    category: Literal[
        "litige_livraison",
        "double_prelevement",
        "code_promo",
        "retour",
        "autre",
    ]
    description: str


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: Optional[str] = None
    customer_email: Optional[str] = None
    category: str
    description: str
    status: str
    created_at: datetime


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime
    object_key: str
    download_url: Optional[str] = None


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------

class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sku: str
    name: str
    description: str
    category: str
    price: float
    currency: str
    stock: int
    image_url: str
    size: Optional[str] = None
    color: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    rating: float = 4.5


# ---------------------------------------------------------------------------
# Returns
# ---------------------------------------------------------------------------

class ReturnIn(BaseModel):
    order_id: str
    item_sku: str
    reason: str


class ReturnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: str
    item_sku: str
    reason: str
    status: str
    refund_amount: Optional[float] = None
    label_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Address change
# ---------------------------------------------------------------------------

class AddressChangeIn(BaseModel):
    shipping_address: str = Field(min_length=10, max_length=500)


class AddressChangeOut(BaseModel):
    order_id: str
    shipping_address: str
    status: str
    message: str


# ---------------------------------------------------------------------------
# Invoice
# ---------------------------------------------------------------------------

class InvoiceOut(BaseModel):
    order_id: str
    invoice_url: str
    generated_at: datetime


# ---------------------------------------------------------------------------
# Conversations + messages + feedback
# ---------------------------------------------------------------------------

class ConversationIn(BaseModel):
    customer_email: Optional[str] = None
    title: Optional[str] = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_email: Optional[str] = None
    title: str
    created_at: datetime
    last_message_at: datetime


class MessageIn(BaseModel):
    role: Literal["user", "assistant", "tool", "system"]
    content: str = ""
    tool_calls: Optional[list] = None
    tool_name: Optional[str] = None
    tool_call_id: Optional[str] = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: str
    role: str
    content: str
    tool_calls: Optional[list] = None
    tool_name: Optional[str] = None
    tool_call_id: Optional[str] = None
    created_at: datetime


class FeedbackIn(BaseModel):
    message_id: int
    rating: Literal["up", "down"]
    comment: Optional[str] = None


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    message_id: int
    rating: str
    comment: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Auth (email-OTP + JWT)
# ---------------------------------------------------------------------------

class OtpRequestIn(BaseModel):
    email: str
    name: Optional[str] = None


class OtpRequestOut(BaseModel):
    email: str
    sent: bool
    # Populated only when OTP_DEV_MODE=true, so the Streamlit UI and curl users
    # can still finish the flow without a real email provider.
    dev_code: Optional[str] = None
    expires_in_seconds: int


class OtpVerifyIn(BaseModel):
    email: str
    code: str


class AuthTokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    email: str
    name: Optional[str] = None
    expires_at: datetime


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    email: str
    name: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Order history list (summary)
# ---------------------------------------------------------------------------

class OrderSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    total_amount: float
    currency: str
    created_at: datetime
