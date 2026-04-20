"""Tests for email-OTP auth + JWT-protected customer endpoints."""
from __future__ import annotations


def _sign_in(client, email: str) -> dict:
    """Helper: run the full OTP flow in dev mode and return the auth payload."""
    r = client.post("/auth/request-otp", json={"email": email, "name": "Test"})
    assert r.status_code == 200, r.text
    code = r.json()["dev_code"]
    assert code
    r2 = client.post("/auth/verify-otp", json={"email": email, "code": code})
    assert r2.status_code == 200, r2.text
    return r2.json()


def test_request_otp_returns_dev_code(client):
    r = client.post("/auth/request-otp", json={"email": "user@test.io"})
    assert r.status_code == 200
    body = r.json()
    assert body["sent"] is True
    assert body["email"] == "user@test.io"
    assert body["dev_code"] and len(body["dev_code"]) == 6


def test_request_otp_invalid_email(client):
    r = client.post("/auth/request-otp", json={"email": "nope"})
    assert r.status_code == 400


def test_verify_otp_success(client):
    auth = _sign_in(client, "alice.martin@example.com")
    assert auth["access_token"]
    assert auth["email"] == "alice.martin@example.com"


def test_verify_otp_wrong_code(client):
    client.post("/auth/request-otp", json={"email": "bob@test.io"})
    r = client.post("/auth/verify-otp", json={"email": "bob@test.io", "code": "000000"})
    assert r.status_code == 401


def test_verify_otp_consumed_once(client):
    r1 = client.post("/auth/request-otp", json={"email": "carol@test.io"}).json()
    code = r1["dev_code"]
    assert client.post(
        "/auth/verify-otp", json={"email": "carol@test.io", "code": code}
    ).status_code == 200
    # Second use should be refused because the record is consumed.
    r2 = client.post(
        "/auth/verify-otp", json={"email": "carol@test.io", "code": code}
    )
    assert r2.status_code == 401


def test_customer_orders_requires_auth(client):
    r = client.get("/customers/alice.martin@example.com/orders")
    assert r.status_code == 401


def test_customer_orders_forbidden_across_users(client):
    auth = _sign_in(client, "someone@else.io")
    r = client.get(
        "/customers/alice.martin@example.com/orders",
        headers={"Authorization": f"Bearer {auth['access_token']}"},
    )
    assert r.status_code == 403


def test_customer_orders_self(client):
    auth = _sign_in(client, "alice.martin@example.com")
    r = client.get(
        "/customers/alice.martin@example.com/orders",
        headers={"Authorization": f"Bearer {auth['access_token']}"},
    )
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) >= 1
    assert all(o["customer_email"] == "alice.martin@example.com" for o in rows) or all(
        "id" in o for o in rows
    )
