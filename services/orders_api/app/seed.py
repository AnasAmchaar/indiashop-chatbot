from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .config import settings
from .database import Base, SessionLocal, engine
from .models import Order, OrderItem, Product, Shipment

logger = logging.getLogger(__name__)


def _to_datetime(offset_days: int | None, now: datetime) -> datetime | None:
    if offset_days is None:
        return None
    return now + timedelta(days=offset_days)


def _seed_orders(db: Session, path: Path) -> None:
    if db.query(Order).count() > 0:
        logger.info("Orders table already populated, skipping order seed.")
        return

    data = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.utcnow()
    for entry in data:
        created_at = _to_datetime(entry.get("created_at_offset_days", 0), now) or now
        order = Order(
            id=entry["id"],
            customer_email=entry["customer_email"],
            customer_name=entry["customer_name"],
            shipping_address=entry["shipping_address"],
            status=entry["status"],
            payment_method=entry["payment_method"],
            payment_status=entry.get("payment_status", "ok"),
            total_amount=entry["total_amount"],
            currency=entry.get("currency", "EUR"),
            created_at=created_at,
            updated_at=created_at,
            notes=entry.get("notes"),
        )
        db.add(order)
        db.flush()

        shipment_objects: list[Shipment] = []
        for s in entry.get("shipments", []):
            shipment = Shipment(
                order_id=order.id,
                carrier=s["carrier"],
                tracking_number=s["tracking_number"],
                tracking_url=s["tracking_url"],
                status=s["status"],
                estimated_delivery=_to_datetime(s.get("estimated_delivery_offset_days"), now),
                delivered_at=_to_datetime(s.get("delivered_at_offset_days"), now),
                delivery_note=s.get("delivery_note"),
            )
            db.add(shipment)
            db.flush()
            shipment_objects.append(shipment)

        for item in entry.get("items", []):
            shipment_idx = item.get("shipment_index")
            shipment_id = (
                shipment_objects[shipment_idx].id
                if shipment_idx is not None and shipment_idx < len(shipment_objects)
                else None
            )
            db.add(
                OrderItem(
                    order_id=order.id,
                    sku=item["sku"],
                    name=item["name"],
                    quantity=item["quantity"],
                    unit_price=item["unit_price"],
                    item_status=item.get("item_status", "en_preparation"),
                    shipment_id=shipment_id,
                )
            )

    db.commit()
    logger.info("Seeded %d orders from %s", len(data), path)


def _seed_products(db: Session, path: Path) -> None:
    if db.query(Product).count() > 0:
        logger.info("Products table already populated, skipping product seed.")
        return

    data = json.loads(path.read_text(encoding="utf-8"))
    for entry in data:
        db.add(
            Product(
                sku=entry["sku"],
                name=entry["name"],
                description=entry.get("description", ""),
                category=entry["category"],
                price=entry["price"],
                currency=entry.get("currency", "EUR"),
                stock=entry.get("stock", 0),
                image_url=entry.get("image_url", ""),
                size=entry.get("size"),
                color=entry.get("color"),
                tags=entry.get("tags", []),
                rating=entry.get("rating", 4.5),
            )
        )
    db.commit()
    logger.info("Seeded %d products from %s", len(data), path)


def seed_database(orders_seed: str | None = None, products_seed: str | None = None) -> None:
    """Create tables and populate the DB from seed JSON files if empty.

    The seed is idempotent: once a table has rows, the corresponding seed is
    skipped. This keeps Postgres-backed deployments safe across restarts and
    lets CI runs populate a fresh SQLite test database the same way.
    """
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:  # type: Session
        orders_path = Path(orders_seed or settings.seed_file)
        if orders_path.exists():
            _seed_orders(db, orders_path)
        else:
            logger.warning("Order seed file not found at %s, skipping.", orders_path)

        products_path = Path(products_seed or settings.products_seed_file)
        if products_path.exists():
            _seed_products(db, products_path)
        else:
            logger.warning("Product seed file not found at %s, skipping.", products_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    seed_database()
