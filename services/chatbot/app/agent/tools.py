"""LangChain tools exposed to the LangGraph ReAct agent.

Each tool is a ``@tool``-decorated callable whose docstring / args become the
schema seen by the LLM. Errors are converted into structured dicts so the model
can explain the situation to the user instead of raising.

Signed-in user context (email + JWT) is injected per-turn via a ``contextvars``
slot so tools like ``list_my_orders`` can act on behalf of the user without the
LLM having to pass the JWT around.
"""
from __future__ import annotations

import contextvars
import logging
from dataclasses import dataclass
from typing import Any, Optional

from langchain_core.tools import tool

from ..api_client import orders as orders_client
from .rag import format_chunks_for_llm, retrieve

logger = logging.getLogger(__name__)


@dataclass
class CustomerContext:
    email: Optional[str] = None
    name: Optional[str] = None
    jwt: Optional[str] = None


_customer_ctx: contextvars.ContextVar[CustomerContext] = contextvars.ContextVar(
    "customer_ctx", default=CustomerContext()
)


def set_customer_context(ctx: CustomerContext) -> contextvars.Token:
    return _customer_ctx.set(ctx)


def reset_customer_context(token: contextvars.Token) -> None:
    _customer_ctx.reset(token)


def get_customer_context() -> CustomerContext:
    return _customer_ctx.get()


def _ok(data: Any) -> dict:
    return {"ok": True, "data": data}


def _err(error_type: str, message: str, **extra: Any) -> dict:
    return {"ok": False, "error_type": error_type, "message": message, **extra}


@tool
def search_knowledge_base(query: str, k: int = 4) -> dict:
    """Search INDIAShop's knowledge base (FAQ, CGV, shipping, returns, payment policies)
    for information about delivery times, return conditions, payment methods,
    cancellation rules, etc. Always call this before answering any policy or
    process question.

    Args:
        query: The user's question rephrased as a short search query.
        k: Number of passages to retrieve (1-8, default 4).
    """
    try:
        k = max(1, min(int(k), 8))
        chunks = retrieve(query, k=k)
        return _ok(
            {
                "query": query,
                "passages": [
                    {
                        "source": c.source,
                        "section": c.section,
                        "text": c.text,
                        "score": round(c.score, 4),
                    }
                    for c in chunks
                ],
                "formatted_context": format_chunks_for_llm(chunks),
            }
        )
    except Exception as e:  # noqa: BLE001
        logger.exception("search_knowledge_base failed")
        return _err("internal", f"Knowledge base search failed: {e}")


@tool
def get_order(order_id: str) -> dict:
    """Fetch a customer order by its id. Returns customer info, items with their
    individual statuses (useful for partial deliveries), shipments, payment
    status and total. Call this whenever the user mentions an order number.

    Args:
        order_id: The order identifier, e.g. '12345'.
    """
    try:
        return _ok(orders_client.get_order(order_id))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("get_order failed")
        return _err("internal", str(e))


@tool
def get_order_tracking(order_id: str) -> dict:
    """Fetch shipment tracking information for an order: carrier, tracking
    number, tracking URL, estimated and actual delivery dates. Call this when
    the user asks 'where is my package' or 'when will it arrive'.

    Args:
        order_id: The order identifier.
    """
    try:
        return _ok(orders_client.get_order_tracking(order_id))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("get_order_tracking failed")
        return _err("internal", str(e))


@tool
def cancel_order(order_id: str) -> dict:
    """Cancel an order if it is still cancellable (status 'en_attente' or
    'paiement_valide'). Returns a 409-style error if the order has already been
    prepared or shipped; in that case, propose a return upon delivery or open a
    support ticket.

    Args:
        order_id: The order identifier.
    """
    try:
        return _ok(orders_client.cancel_order(order_id))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("cancel_order failed")
        return _err("internal", str(e))


@tool
def open_support_ticket(
    category: str,
    description: str,
    order_id: Optional[str] = None,
    customer_email: Optional[str] = None,
) -> dict:
    """Open a support ticket for situations that require human follow-up:
    package marked delivered but not received, double billing, unusable promo
    code, lost partial shipment, carrier dispute, damaged product, etc.

    Always communicate the returned ticket id to the user and let them know
    they can now attach photos or invoices from the chat interface.

    Args:
        category: One of 'litige_livraison', 'double_prelevement', 'code_promo',
            'retour', 'autre'.
        description: Concise description of the issue in French.
        order_id: Order id if the ticket concerns a specific order.
        customer_email: Customer email if provided by the user.
    """
    try:
        return _ok(
            orders_client.open_support_ticket(
                category=category,
                description=description,
                order_id=order_id,
                customer_email=customer_email,
            )
        )
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("open_support_ticket failed")
        return _err("internal", str(e))


@tool
def search_products(
    query: Optional[str] = None,
    category: Optional[str] = None,
    max_results: int = 6,
) -> dict:
    """Search the INDIAShop product catalog. Use for questions like 'avez-vous
    des casques bluetooth?', 'montrez-moi des sneakers blanches', 'quels produits
    pour yoga', etc. Returns up to ``max_results`` products with SKU, name,
    price, stock, image URL and tags.

    Args:
        query: Free-text query matched against name, description and tags.
        category: Optional filter ('vetements', 'chaussures', 'accessoires',
            'electronique', 'maison', 'sport').
        max_results: 1-24, default 6.
    """
    try:
        return _ok(
            orders_client.search_products(
                query=query,
                category=category,
                max_results=max_results,
            )
        )
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("search_products failed")
        return _err("internal", str(e))


@tool
def get_product(sku: str) -> dict:
    """Fetch a single product's full detail (description, price, stock, tags)
    by its SKU. Call this when the user clicks on a product or mentions a SKU.

    Args:
        sku: Product SKU, e.g. 'TSH-COT-M-WHT'.
    """
    try:
        return _ok(orders_client.get_product(sku))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("get_product failed")
        return _err("internal", str(e))


@tool
def recommend_products(sku: str, limit: int = 4) -> dict:
    """Suggest similar products given a SKU (same category, in stock, best-
    rated first). Use after the user views an item or after a cancellation to
    propose alternatives.

    Args:
        sku: Reference product SKU.
        limit: Number of recommendations, 1-12 (default 4).
    """
    try:
        return _ok(orders_client.recommend_products(sku, limit=limit))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("recommend_products failed")
        return _err("internal", str(e))


@tool
def list_my_orders() -> dict:
    """List the customer's past orders (most recent first). Only works when a
    trusted customer email + JWT are available in the per-turn context. When
    they are not, returns an error — in that case, the agent should ask the
    customer for their order number and use `get_order` instead (do NOT tell
    the user to log in or use a sidebar, there is no login UI).
    """
    ctx = get_customer_context()
    if not ctx.email or not ctx.jwt:
        return _err(
            "not_authenticated",
            "Contexte client indisponible. Demandez poliment au client son numéro de commande et utilisez get_order. Ne mentionnez ni connexion ni sidebar.",
        )
    try:
        return _ok(orders_client.list_customer_orders(ctx.email, ctx.jwt))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("list_my_orders failed")
        return _err("internal", str(e))


@tool
def change_shipping_address(order_id: str, full_address: str) -> dict:
    """Update the shipping address of an order. Only works while the order is
    in status 'en_attente' or 'paiement_valide'. For later statuses, the API
    returns a 409; in that case, propose opening a support ticket.

    Args:
        order_id: Order identifier.
        full_address: Full new address on one or more lines (street, zip, city,
            country). Minimum 10 characters.
    """
    try:
        return _ok(orders_client.change_shipping_address(order_id, full_address))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("change_shipping_address failed")
        return _err("internal", str(e))


@tool
def initiate_return(order_id: str, item_sku: str, reason: str) -> dict:
    """Create a return (RMA) for a specific item of a shipped/delivered order.
    Returns a return id, the refund amount and a presigned URL for the printable
    return label (PDF) to be stuck on the package.

    Args:
        order_id: Order identifier.
        item_sku: SKU of the item being returned.
        reason: Short explanation (defective, wrong size, damaged on arrival, ...).
    """
    try:
        return _ok(orders_client.create_return(order_id, item_sku, reason))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("initiate_return failed")
        return _err("internal", str(e))


@tool
def get_return_status(return_id: int) -> dict:
    """Get the current status of a return (requested | approved | shipped_back |
    refunded | rejected) and the label URL when available.

    Args:
        return_id: Integer id returned by initiate_return.
    """
    try:
        return _ok(orders_client.get_return(return_id))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("get_return_status failed")
        return _err("internal", str(e))


@tool
def get_invoice(order_id: str) -> dict:
    """Generate (or reuse) the PDF invoice for an order and return a presigned
    download URL. Share the URL with the customer so they can save it.

    Args:
        order_id: Order identifier.
    """
    try:
        return _ok(orders_client.get_invoice(order_id))
    except orders_client.OrdersApiError as e:
        return _err("orders_api", e.message, status_code=e.status_code)
    except Exception as e:  # noqa: BLE001
        logger.exception("get_invoice failed")
        return _err("internal", str(e))


ALL_TOOLS = [
    search_knowledge_base,
    get_order,
    get_order_tracking,
    cancel_order,
    open_support_ticket,
    search_products,
    get_product,
    recommend_products,
    list_my_orders,
    change_shipping_address,
    initiate_return,
    get_return_status,
    get_invoice,
]


TOOLS_BY_NAME = {t.name: t for t in ALL_TOOLS}
