"""Tests for /returns and /orders/{id}/invoice endpoints."""
from __future__ import annotations


def test_create_return_success(client):
    # Order 12353 is 'livre' with item SHO-077
    r = client.post(
        "/returns",
        json={"order_id": "12353", "item_sku": "SHO-077", "reason": "trop petit"},
    )
    assert r.status_code == 201
    data = r.json()
    assert data["order_id"] == "12353"
    assert data["item_sku"] == "SHO-077"
    assert data["status"] == "approved"
    assert data["refund_amount"] > 0
    assert data["label_url"] is not None  # stub returns a URL


def test_create_return_rejected_when_not_shipped(client):
    # Order 12352 is 'en_attente' - not yet shipped.
    r = client.post(
        "/returns",
        json={"order_id": "12352", "item_sku": "BK-022", "reason": "changé d'avis"},
    )
    assert r.status_code == 409


def test_create_return_unknown_order(client):
    r = client.post(
        "/returns",
        json={"order_id": "99999", "item_sku": "X", "reason": "x"},
    )
    assert r.status_code == 404


def test_create_return_unknown_sku(client):
    r = client.post(
        "/returns",
        json={"order_id": "12353", "item_sku": "NOT-IN-ORDER", "reason": "x"},
    )
    assert r.status_code == 404


def test_get_return_by_id(client):
    created = client.post(
        "/returns",
        json={"order_id": "12353", "item_sku": "SHO-077", "reason": "trop petit"},
    ).json()
    rid = created["id"]
    r = client.get(f"/returns/{rid}")
    assert r.status_code == 200
    assert r.json()["id"] == rid


def test_invoice_generation(client, minio_stub):
    r = client.get("/orders/12345/invoice")
    assert r.status_code == 200
    data = r.json()
    assert data["order_id"] == "12345"
    assert data["invoice_url"].startswith("http")
    # Something should have been uploaded to MinIO.
    assert any(bucket == "invoices" for (bucket, _) in minio_stub.objects.keys())


def test_invoice_404(client):
    assert client.get("/orders/99999/invoice").status_code == 404
