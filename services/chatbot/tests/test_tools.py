"""Unit tests for the LangChain tools exposed to the agent.

The real ``orders_client`` functions are monkeypatched to deterministic stubs so
the tests run offline. Each tool is invoked through its LangChain wrapper so we
exercise the same contract the LLM will see at runtime.
"""
from __future__ import annotations

import pytest

from app.agent import tools as tools_mod
from app.agent.tools import (
    CustomerContext,
    cancel_order,
    change_shipping_address,
    get_invoice,
    get_order,
    get_product,
    get_return_status,
    initiate_return,
    list_my_orders,
    reset_customer_context,
    search_products,
    set_customer_context,
)
from app.api_client.orders import OrdersApiError


@pytest.fixture(autouse=True)
def _patch_orders_client(monkeypatch):
    """Replace every orders_client function used by the tools with a stub."""

    def _get_order(order_id):
        return {"id": order_id, "customer_email": "a@b.c", "status": "livre"}

    def _cancel(order_id):
        return {"order_id": order_id, "status": "annule", "refund_amount": 10.0}

    def _search(query=None, category=None, max_results=6):
        return [{"sku": "X1", "name": "Test", "price": 12.0, "currency": "EUR", "stock": 5, "category": category or "x"}]

    def _get_product(sku):
        if sku == "MISSING":
            raise OrdersApiError(404, f"Product {sku} not found")
        return {"sku": sku, "name": "T", "price": 10, "currency": "EUR", "stock": 1, "category": "x"}

    def _list_customer_orders(email, jwt):
        assert jwt == "testjwt"
        return [{"id": "12345", "status": "livre", "total_amount": 10.0, "currency": "EUR", "created_at": "2024-01-01T00:00:00"}]

    def _change_addr(order_id, full_address):
        return {"order_id": order_id, "shipping_address": full_address, "status": "en_attente", "message": "ok"}

    def _create_return(order_id, item_sku, reason):
        return {"id": 1, "order_id": order_id, "item_sku": item_sku, "reason": reason, "status": "approved", "refund_amount": 10.0}

    def _get_return(rid):
        return {"id": rid, "order_id": "12345", "item_sku": "X", "reason": "r", "status": "approved"}

    def _get_invoice(order_id):
        return {"order_id": order_id, "invoice_url": "http://minio/invoice.pdf", "generated_at": "2024-01-01T00:00:00"}

    monkeypatch.setattr(tools_mod.orders_client, "get_order", _get_order)
    monkeypatch.setattr(tools_mod.orders_client, "cancel_order", _cancel)
    monkeypatch.setattr(tools_mod.orders_client, "search_products", _search)
    monkeypatch.setattr(tools_mod.orders_client, "get_product", _get_product)
    monkeypatch.setattr(tools_mod.orders_client, "list_customer_orders", _list_customer_orders)
    monkeypatch.setattr(tools_mod.orders_client, "change_shipping_address", _change_addr)
    monkeypatch.setattr(tools_mod.orders_client, "create_return", _create_return)
    monkeypatch.setattr(tools_mod.orders_client, "get_return", _get_return)
    monkeypatch.setattr(tools_mod.orders_client, "get_invoice", _get_invoice)


def test_get_order_tool_wraps_ok():
    out = get_order.invoke({"order_id": "12345"})
    assert out["ok"] is True
    assert out["data"]["id"] == "12345"


def test_cancel_order_tool():
    out = cancel_order.invoke({"order_id": "12345"})
    assert out["ok"] is True
    assert out["data"]["status"] == "annule"


def test_search_products_tool():
    out = search_products.invoke({"query": "casque", "max_results": 3})
    assert out["ok"] is True
    assert out["data"][0]["sku"] == "X1"


def test_get_product_tool_not_found_surfaces_error():
    out = get_product.invoke({"sku": "MISSING"})
    assert out["ok"] is False
    assert out["error_type"] == "orders_api"
    assert out["status_code"] == 404


def test_list_my_orders_requires_auth():
    # No customer context set: must return a friendly error.
    out = list_my_orders.invoke({})
    assert out["ok"] is False
    assert out["error_type"] == "not_authenticated"


def test_list_my_orders_with_context():
    tok = set_customer_context(CustomerContext(email="a@b.c", jwt="testjwt"))
    try:
        out = list_my_orders.invoke({})
    finally:
        reset_customer_context(tok)
    assert out["ok"] is True
    assert len(out["data"]) == 1
    assert out["data"][0]["id"] == "12345"


def test_change_address_tool():
    out = change_shipping_address.invoke(
        {"order_id": "12352", "full_address": "1 rue Nouvelle, 75001 Paris"}
    )
    assert out["ok"] is True
    assert "Nouvelle" in out["data"]["shipping_address"]


def test_initiate_and_get_return_tools():
    created = initiate_return.invoke(
        {"order_id": "12353", "item_sku": "SHO-077", "reason": "trop petit"}
    )
    assert created["ok"] is True
    rid = created["data"]["id"]
    fetched = get_return_status.invoke({"return_id": rid})
    assert fetched["ok"] is True
    assert fetched["data"]["id"] == rid


def test_get_invoice_tool():
    out = get_invoice.invoke({"order_id": "12345"})
    assert out["ok"] is True
    assert out["data"]["invoice_url"].endswith(".pdf")
