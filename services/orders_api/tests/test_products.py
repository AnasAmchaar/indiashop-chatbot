"""Tests for the product catalog endpoints."""
from __future__ import annotations


def test_list_products_returns_catalog(client):
    r = client.get("/products")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list) and len(data) > 0
    # Each row should have at least these keys per ProductOut.
    first = data[0]
    for key in ("sku", "name", "price", "currency", "stock", "category"):
        assert key in first


def test_search_by_query(client):
    r = client.get("/products", params={"q": "coton"})
    assert r.status_code == 200
    hits = r.json()
    assert len(hits) >= 1
    names = " ".join(p["name"].lower() for p in hits)
    assert "coton" in names


def test_search_filters_category_and_stock(client):
    r = client.get(
        "/products",
        params={"category": "vetements", "in_stock": True, "limit": 50},
    )
    assert r.status_code == 200
    for p in r.json():
        assert p["category"] == "vetements"
        assert p["stock"] > 0


def test_search_price_bounds(client):
    r = client.get("/products", params={"min_price": 10, "max_price": 30})
    assert r.status_code == 200
    for p in r.json():
        assert 10 <= p["price"] <= 30


def test_product_detail(client):
    listing = client.get("/products", params={"limit": 1}).json()
    sku = listing[0]["sku"]
    r = client.get(f"/products/{sku}")
    assert r.status_code == 200
    assert r.json()["sku"] == sku


def test_product_detail_404(client):
    assert client.get("/products/DOES-NOT-EXIST").status_code == 404


def test_recommendations_same_category(client):
    # Pick a product and assert all recommendations share its category + exclude it.
    sample = client.get("/products", params={"limit": 1}).json()[0]
    r = client.get(f"/products/{sample['sku']}/recommendations", params={"limit": 3})
    assert r.status_code == 200
    recs = r.json()
    for p in recs:
        assert p["sku"] != sample["sku"]
        assert p["category"] == sample["category"]
        assert p["stock"] > 0


def test_recommendations_404(client):
    r = client.get("/products/DOES-NOT-EXIST/recommendations")
    assert r.status_code == 404
