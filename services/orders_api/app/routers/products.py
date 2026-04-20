"""Product catalog endpoints: list/search, detail, recommendations."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Product
from ..schemas import ProductOut

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[ProductOut])
def list_products(
    q: Optional[str] = Query(None, description="Full-text-ish search over name/description/tags"),
    category: Optional[str] = None,
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    in_stock: bool = False,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> list[ProductOut]:
    stmt = select(Product)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Product.name).like(like),
                func.lower(Product.description).like(like),
                # tags is JSON; stringify for a portable LIKE (works on both
                # SQLite json1 and Postgres json, good enough for demo search).
                func.lower(func.cast(Product.tags, type_=Product.description.type)).like(like),
            )
        )
    if category:
        stmt = stmt.where(Product.category == category)
    if min_price is not None:
        stmt = stmt.where(Product.price >= min_price)
    if max_price is not None:
        stmt = stmt.where(Product.price <= max_price)
    if in_stock:
        stmt = stmt.where(Product.stock > 0)
    stmt = stmt.order_by(Product.rating.desc(), Product.stock.desc()).limit(limit).offset(offset)
    return [ProductOut.model_validate(p) for p in db.execute(stmt).scalars()]


@router.get("/{sku}", response_model=ProductOut)
def get_product(sku: str, db: Session = Depends(get_db)) -> ProductOut:
    product = db.get(Product, sku)
    if not product:
        raise HTTPException(status_code=404, detail=f"Product {sku} not found")
    return ProductOut.model_validate(product)


@router.get("/{sku}/recommendations", response_model=list[ProductOut])
def recommend_products(
    sku: str,
    limit: int = Query(4, ge=1, le=12),
    db: Session = Depends(get_db),
) -> list[ProductOut]:
    """Simple content-based recommender: same category, different SKU, in stock,
    ordered by rating then stock. Good enough for a demo; swap for a real CF/
    embedding-based system later without changing the endpoint contract."""
    anchor = db.get(Product, sku)
    if not anchor:
        raise HTTPException(status_code=404, detail=f"Product {sku} not found")
    stmt = (
        select(Product)
        .where(Product.category == anchor.category)
        .where(Product.sku != sku)
        .where(Product.stock > 0)
        .order_by(Product.rating.desc(), Product.stock.desc())
        .limit(limit)
    )
    return [ProductOut.model_validate(p) for p in db.execute(stmt).scalars()]
