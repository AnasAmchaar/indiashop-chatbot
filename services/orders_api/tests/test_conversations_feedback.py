"""Tests for conversations, messages, feedback and address-change routes."""
from __future__ import annotations


def test_conversation_lifecycle(client):
    # Create
    r = client.post(
        "/conversations", json={"customer_email": "alice@test.io", "title": "Suivi"}
    )
    assert r.status_code == 201, r.text
    conv = r.json()
    conv_id = conv["id"]
    assert conv["title"] == "Suivi"

    # Append a user message
    u = client.post(
        f"/conversations/{conv_id}/messages",
        json={"role": "user", "content": "Où est ma commande 12345 ?"},
    )
    assert u.status_code == 201
    user_msg_id = u.json()["id"]

    # Append an assistant message
    a = client.post(
        f"/conversations/{conv_id}/messages",
        json={"role": "assistant", "content": "Elle est en préparation."},
    )
    assert a.status_code == 201
    assist_msg_id = a.json()["id"]

    # List messages
    transcript = client.get(f"/conversations/{conv_id}").json()
    assert len(transcript) == 2
    assert [m["role"] for m in transcript] == ["user", "assistant"]

    # Feedback on the assistant message
    fb = client.post(
        "/feedback", json={"message_id": assist_msg_id, "rating": "up"}
    )
    assert fb.status_code == 201
    assert fb.json()["rating"] == "up"

    # List conversations for the user
    listing = client.get("/conversations", params={"email": "alice@test.io"}).json()
    ids = [c["id"] for c in listing]
    assert conv_id in ids

    # Title auto-rewrite if default
    conv2 = client.post(
        "/conversations", json={"customer_email": "bob@test.io"}
    ).json()
    client.post(
        f"/conversations/{conv2['id']}/messages",
        json={"role": "user", "content": "Hello INDIAShop!"},
    )
    conv2_out = client.get("/conversations", params={"email": "bob@test.io"}).json()[0]
    assert conv2_out["title"] == "Hello INDIAShop!"

    # Unused variable ref to silence potential linter
    assert user_msg_id > 0


def test_conversation_not_found(client):
    assert client.get("/conversations/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.post(
        "/conversations/00000000-0000-0000-0000-000000000000/messages",
        json={"role": "user", "content": "x"},
    ).status_code == 404


def test_feedback_requires_existing_message(client):
    r = client.post("/feedback", json={"message_id": 999_999, "rating": "up"})
    assert r.status_code == 404


def test_change_address_success(client):
    # Order 12352 is 'en_attente' so the address can be changed.
    r = client.post(
        "/orders/12352/address",
        json={"shipping_address": "New address, 75001 Paris, France"},
    )
    assert r.status_code == 200
    assert "New address" in r.json()["shipping_address"]


def test_change_address_conflict(client):
    # Order 12346 is 'expedie' - too late to edit.
    r = client.post(
        "/orders/12346/address",
        json={"shipping_address": "42 rue changée, 75001 Paris, France"},
    )
    assert r.status_code == 409


def test_change_address_404(client):
    r = client.post(
        "/orders/99999/address",
        json={"shipping_address": "1 rue nowhere, 75001 Paris, France"},
    )
    assert r.status_code == 404
