"""Typed HTTP client for the Orders API.

Uses a **module-level, connection-pooled** ``httpx.Client`` so that:
  - TCP + TLS handshakes are reused across tool calls (big win on cold networks),
  - headers and timeouts are configured once,
  - the same client is shared by the agent, ingestion and Streamlit uploads.

Each method returns a plain dict (JSON-serialisable) so it can be handed
straight to the LLM as a tool result.
"""
from __future__ import annotations

import atexit
import logging
from typing import Any

import httpx

from ..config import settings

logger = logging.getLogger(__name__)


class OrdersApiError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(f"[{status_code}] {message}")


_TIMEOUT = httpx.Timeout(
    settings.http_read_timeout,
    connect=settings.http_connect_timeout,
)
_LIMITS = httpx.Limits(
    max_keepalive_connections=settings.http_max_keepalive,
    max_connections=settings.http_max_connections,
    keepalive_expiry=60.0,
)

_client = httpx.Client(
    base_url=settings.orders_api_url.rstrip("/"),
    timeout=_TIMEOUT,
    limits=_LIMITS,
    headers={"User-Agent": "ecom-chatbot/2.0"},
    http2=False,  # orders_api uses uvicorn/h11
)

atexit.register(_client.close)


def _request(method: str, path: str, **kwargs) -> Any:
    resp = _client.request(method, path, **kwargs)
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:  # noqa: BLE001
            detail = resp.text
        raise OrdersApiError(resp.status_code, str(detail))
    if resp.status_code == 204:
        return None
    return resp.json()


def warmup() -> bool:
    """Optional: hit /health to open a keep-alive connection before the first tool call."""
    try:
        _request("GET", "/health")
        return True
    except Exception as e:  # noqa: BLE001
        logger.debug("Orders API warmup failed (will retry on demand): %s", e)
        return False


def get_order(order_id: str) -> dict:
    return _request("GET", f"/orders/{order_id}")


def get_order_tracking(order_id: str) -> dict:
    return _request("GET", f"/orders/{order_id}/tracking")


def cancel_order(order_id: str) -> dict:
    return _request("POST", f"/orders/{order_id}/cancel")


def open_support_ticket(
    category: str,
    description: str,
    order_id: str | None = None,
    customer_email: str | None = None,
) -> dict:
    payload = {
        "category": category,
        "description": description,
        "order_id": order_id,
        "customer_email": customer_email,
    }
    return _request("POST", "/tickets", json=payload)


def upload_attachment(
    ticket_id: int,
    filename: str,
    content: bytes,
    content_type: str = "application/octet-stream",
) -> dict:
    files = {"file": (filename, content, content_type)}
    return _request("POST", f"/tickets/{ticket_id}/attachments", files=files)


def list_attachments(ticket_id: int) -> list[dict]:
    return _request("GET", f"/tickets/{ticket_id}/attachments")


# ---------------------------------------------------------------------------
# Products catalog
# ---------------------------------------------------------------------------

def search_products(
    query: str | None = None,
    category: str | None = None,
    max_results: int = 8,
) -> list[dict]:
    params: dict[str, Any] = {"limit": max(1, min(max_results, 24))}
    if query:
        params["q"] = query
    if category:
        params["category"] = category
    return _request("GET", "/products", params=params)


def get_product(sku: str) -> dict:
    return _request("GET", f"/products/{sku}")


def recommend_products(sku: str, limit: int = 4) -> list[dict]:
    return _request("GET", f"/products/{sku}/recommendations", params={"limit": limit})


# ---------------------------------------------------------------------------
# Customer history / address
# ---------------------------------------------------------------------------

def list_customer_orders(email: str, jwt: str) -> list[dict]:
    return _request(
        "GET",
        f"/customers/{email}/orders",
        headers={"Authorization": f"Bearer {jwt}"},
    )


def change_shipping_address(order_id: str, shipping_address: str) -> dict:
    return _request(
        "POST",
        f"/orders/{order_id}/address",
        json={"shipping_address": shipping_address},
    )


# ---------------------------------------------------------------------------
# Returns / invoices
# ---------------------------------------------------------------------------

def create_return(order_id: str, item_sku: str, reason: str) -> dict:
    return _request(
        "POST",
        "/returns",
        json={"order_id": order_id, "item_sku": item_sku, "reason": reason},
    )


def get_return(return_id: int) -> dict:
    return _request("GET", f"/returns/{return_id}")


def get_invoice(order_id: str) -> dict:
    return _request("GET", f"/orders/{order_id}/invoice")


# ---------------------------------------------------------------------------
# Auth (email-OTP)
# ---------------------------------------------------------------------------

def request_otp(email: str, name: str | None = None) -> dict:
    return _request("POST", "/auth/request-otp", json={"email": email, "name": name})


def verify_otp(email: str, code: str) -> dict:
    return _request("POST", "/auth/verify-otp", json={"email": email, "code": code})


# ---------------------------------------------------------------------------
# Conversations / feedback
# ---------------------------------------------------------------------------

def create_conversation(customer_email: str | None = None, title: str | None = None) -> dict:
    return _request(
        "POST",
        "/conversations",
        json={"customer_email": customer_email, "title": title},
    )


def list_conversations(customer_email: str) -> list[dict]:
    return _request("GET", "/conversations", params={"email": customer_email})


def get_conversation_messages(conv_id: str) -> list[dict]:
    return _request("GET", f"/conversations/{conv_id}")


def append_message(
    conv_id: str,
    role: str,
    content: str,
    tool_calls: list | None = None,
    tool_name: str | None = None,
    tool_call_id: str | None = None,
) -> dict:
    payload = {
        "role": role,
        "content": content,
        "tool_calls": tool_calls,
        "tool_name": tool_name,
        "tool_call_id": tool_call_id,
    }
    return _request("POST", f"/conversations/{conv_id}/messages", json=payload)


def post_feedback(message_id: int, rating: str, comment: str | None = None) -> dict:
    return _request(
        "POST",
        "/feedback",
        json={"message_id": message_id, "rating": rating, "comment": comment},
    )
