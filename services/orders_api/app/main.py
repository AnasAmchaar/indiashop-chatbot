from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from .config import settings
from .database import engine, get_db
from .logging_setup import configure_logging
from .models import Attachment, Order, Ticket
from .rate_limit import limiter
from .routers import addresses as addresses_router
from .routers import auth as auth_router
from .routers import conversations as conversations_router
from .routers import customers as customers_router
from .routers import invoices as invoices_router
from .routers import products as products_router
from .routers import returns as returns_router
from .schemas import (
    AttachmentOut,
    CancelResponse,
    OrderOut,
    OrderTrackingOut,
    ShipmentOut,
    TicketIn,
    TicketOut,
)
from .seed import seed_database
from .storage.minio_client import ensure_bucket, presigned_get_url, put_object

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting Orders API - initialising DB")
    seed_database()
    for bucket in (
        settings.minio_attachments_bucket,
        settings.minio_invoices_bucket,
        settings.minio_returns_bucket,
    ):
        try:
            ensure_bucket(bucket)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "MinIO not reachable at startup (%s) - uploads to '%s' will fail "
                "until MinIO is up.",
                e,
                bucket,
            )
    yield
    logger.info("Shutting down Orders API")


app = FastAPI(
    title="INDIAShop Orders API",
    description=(
        "Orders, tracking, cancellation, returns, invoices, products catalog, "
        "email-OTP auth, conversations and feedback for the INDIAShop chatbot."
    ),
    version="3.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)


@app.exception_handler(RateLimitExceeded)
async def _rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"detail": f"Rate limit exceeded: {exc.detail}"},
    )


# --- Prometheus metrics -----------------------------------------------------
Instrumentator(
    should_group_status_codes=False,
    excluded_handlers=["/metrics", "/health"],
).instrument(app).expose(app, include_in_schema=False, endpoint="/metrics")


# --- Register modular routers ----------------------------------------------
app.include_router(products_router.router)
app.include_router(returns_router.router)
app.include_router(invoices_router.router)
app.include_router(addresses_router.router)
app.include_router(customers_router.router)
app.include_router(conversations_router.router)
# Auth router applies its own (tighter) rate limit via decorators inside auth.py.
app.include_router(auth_router.router)

# --- Existing endpoints (orders, tickets, attachments) ----------------------

CANCELLABLE_STATUSES = {"en_attente", "paiement_valide"}

MAX_ATTACHMENT_MB = 10
MAX_ATTACHMENT_BYTES = MAX_ATTACHMENT_MB * 1024 * 1024


@app.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)) -> dict:
    """Readiness probe: verifies the DB is reachable.

    Returns 503 when the DB query fails so container orchestrators can restart
    or reroute traffic.
    """
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as e:  # noqa: BLE001
        logger.warning("Health check: DB not reachable: %s", e)

    if not db_ok:
        raise HTTPException(status_code=503, detail={"db": db_ok})
    return {"status": "ok", "db": db_ok, "engine": engine.url.get_backend_name()}


def _load_order(
    db: Session, order_id: str, *, with_items: bool, with_shipments: bool
) -> Order | None:
    stmt = select(Order).where(Order.id == order_id)
    if with_items:
        stmt = stmt.options(selectinload(Order.items))
    if with_shipments:
        stmt = stmt.options(selectinload(Order.shipments))
    return db.execute(stmt).scalar_one_or_none()


@app.get("/orders/{order_id}", response_model=OrderOut, tags=["orders"])
def get_order(order_id: str, db: Session = Depends(get_db)) -> OrderOut:
    order = _load_order(db, order_id, with_items=True, with_shipments=True)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found",
        )
    return OrderOut.model_validate(order)


@app.get(
    "/orders/{order_id}/tracking",
    response_model=OrderTrackingOut,
    tags=["orders"],
)
def get_order_tracking(order_id: str, db: Session = Depends(get_db)) -> OrderTrackingOut:
    order = _load_order(db, order_id, with_items=False, with_shipments=True)
    if not order:
        raise HTTPException(status_code=404, detail=f"Order {order_id} not found")

    return OrderTrackingOut(
        order_id=order.id,
        overall_status=order.status,
        shipments=[ShipmentOut.model_validate(s) for s in order.shipments],
    )


@app.post(
    "/orders/{order_id}/cancel",
    response_model=CancelResponse,
    tags=["orders"],
)
def cancel_order(order_id: str, db: Session = Depends(get_db)) -> CancelResponse:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail=f"Order {order_id} not found")

    if order.status == "annule":
        return CancelResponse(
            order_id=order.id,
            status="annule",
            refund_amount=order.total_amount,
            refund_eta_days=0,
            message="La commande etait deja annulee.",
        )

    if order.status not in CANCELLABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Order {order_id} is in status '{order.status}' and can no longer be "
                "cancelled online. Please open a support ticket or initiate a return once received."
            ),
        )

    order.status = "annule"
    db.add(order)
    db.commit()

    return CancelResponse(
        order_id=order.id,
        status="annule",
        refund_amount=order.total_amount,
        refund_eta_days=5,
        message="Commande annulee. Remboursement emis sous 3 a 5 jours ouvres sur le moyen de paiement initial.",
    )


@app.post("/tickets", response_model=TicketOut, status_code=201, tags=["tickets"])
def create_ticket(payload: TicketIn, db: Session = Depends(get_db)) -> TicketOut:
    if payload.order_id:
        order = db.get(Order, payload.order_id)
        if not order:
            raise HTTPException(
                status_code=404,
                detail=f"Referenced order {payload.order_id} not found",
            )

    ticket = Ticket(
        order_id=payload.order_id,
        customer_email=payload.customer_email,
        category=payload.category,
        description=payload.description,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return TicketOut.model_validate(ticket)


@app.get("/tickets/{ticket_id}", response_model=TicketOut, tags=["tickets"])
def get_ticket(ticket_id: int, db: Session = Depends(get_db)) -> TicketOut:
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
    return TicketOut.model_validate(ticket)


# --- Attachments -------------------------------------------------------------

def _attachment_out(a: Attachment, include_url: bool) -> AttachmentOut:
    url = None
    if include_url:
        try:
            url = presigned_get_url(settings.minio_attachments_bucket, a.object_key)
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not generate presigned URL for %s: %s", a.object_key, e)
    out = AttachmentOut.model_validate(a)
    out.download_url = url
    return out


@app.post(
    "/tickets/{ticket_id}/attachments",
    response_model=AttachmentOut,
    status_code=201,
    tags=["attachments"],
)
def upload_attachment(
    ticket_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> AttachmentOut:
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")

    data = file.file.read()
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum size of {MAX_ATTACHMENT_MB} MB",
        )

    safe_name = (file.filename or "upload.bin").replace("/", "_").replace("\\", "_")
    object_key = f"tickets/{ticket_id}/{uuid.uuid4().hex}_{safe_name}"
    content_type = file.content_type or "application/octet-stream"

    try:
        ensure_bucket(settings.minio_attachments_bucket)
        size = put_object(
            settings.minio_attachments_bucket,
            object_key,
            data,
            content_type,
        )
    except Exception as e:  # noqa: BLE001
        logger.exception("Failed to upload attachment to MinIO")
        raise HTTPException(
            status_code=502,
            detail=f"Object storage unavailable: {e}",
        ) from e

    att = Attachment(
        ticket_id=ticket_id,
        object_key=object_key,
        filename=safe_name,
        content_type=content_type,
        size_bytes=size,
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return _attachment_out(att, include_url=True)


@app.get(
    "/tickets/{ticket_id}/attachments",
    response_model=list[AttachmentOut],
    tags=["attachments"],
)
def list_attachments(
    ticket_id: int,
    db: Session = Depends(get_db),
) -> list[AttachmentOut]:
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
    return [_attachment_out(a, include_url=True) for a in ticket.attachments]
