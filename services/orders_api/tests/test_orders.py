from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SEED_PATH = Path(__file__).resolve().parent.parent / "seed_orders.json"


@pytest.fixture
def client(monkeypatch):
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp.name}")
    monkeypatch.setenv("SEED_FILE", str(SEED_PATH))

    # Re-import modules so settings pick up the new env vars
    import importlib

    import app.config as config_mod
    import app.database as database_mod

    importlib.reload(config_mod)
    importlib.reload(database_mod)
    import app.models as models_mod  # noqa: F401
    importlib.reload(models_mod)
    import app.seed as seed_mod
    importlib.reload(seed_mod)
    import app.main as main_mod
    importlib.reload(main_mod)

    with TestClient(main_mod.app) as c:
        yield c

    os.unlink(tmp.name)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_get_order_simple(client):
    r = client.get("/orders/12345")
    assert r.status_code == 200
    data = r.json()
    assert data["id"] == "12345"
    assert data["status"] == "en_preparation"
    assert len(data["items"]) == 2


def test_get_order_partial_delivery(client):
    """Order 12346: 2 items delivered, 1 still in preparation (split shipment)."""
    r = client.get("/orders/12346")
    assert r.status_code == 200
    data = r.json()
    statuses = [it["item_status"] for it in data["items"]]
    assert statuses.count("livre") == 2
    assert statuses.count("en_preparation") == 1
    assert len(data["shipments"]) == 2


def test_get_order_not_found(client):
    assert client.get("/orders/99999").status_code == 404


def test_tracking(client):
    r = client.get("/orders/12346/tracking")
    assert r.status_code == 200
    data = r.json()
    assert data["order_id"] == "12346"
    assert len(data["shipments"]) == 2


def test_cancel_success(client):
    """Order 12352 is still 'en_attente' → cancellable."""
    r = client.post("/orders/12352/cancel")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "annule"
    assert data["refund_amount"] > 0


def test_cancel_rejected_after_shipment(client):
    """Order 12346 is already shipped → 409."""
    r = client.post("/orders/12346/cancel")
    assert r.status_code == 409


def test_ticket_creation(client):
    payload = {
        "order_id": "12347",
        "customer_email": "claire.petit@example.com",
        "category": "litige_livraison",
        "description": "Colis marqué livré mais non reçu.",
    }
    r = client.post("/tickets", json=payload)
    assert r.status_code == 201
    body = r.json()
    assert body["id"] > 0
    assert body["status"] == "ouvert"
    assert body["category"] == "litige_livraison"


def test_ticket_creation_unknown_order_rejected(client):
    r = client.post(
        "/tickets",
        json={
            "order_id": "99999",
            "category": "autre",
            "description": "test",
        },
    )
    assert r.status_code == 404
