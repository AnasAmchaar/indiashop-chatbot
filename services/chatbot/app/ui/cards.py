"""Rich card renderers dispatched from the tool-call events.

Each tool call is shown first as a collapsed "Outil utilisé" block (for
transparency and debugging), then — when the shape of the result matches a
known card — we render a human-friendly card. Unknown payloads fall back to
``st.json`` so we never hide information from the user.
"""
from __future__ import annotations

import html
import json
from typing import Any

import streamlit as st


_STATUS_PILL = {
    "livre": "",  # green default
    "expedie": "",
    "en_preparation": "warn",
    "paiement_valide": "warn",
    "en_attente": "warn",
    "annule": "danger",
    "litige": "danger",
    "refuse": "danger",
}


def _safe_json_loads(raw: str) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:  # noqa: BLE001
        return None


def _extract_data(payload: Any) -> Any:
    """Tools return {'ok': True, 'data': ...}. Unwrap to data or None."""
    if isinstance(payload, dict) and payload.get("ok") and "data" in payload:
        return payload["data"]
    return None


def _pill(text: str, kind: str = "") -> str:
    safe = html.escape(str(text))
    cls = f"pill {kind}".strip()
    return f'<span class="{cls}">{safe}</span>'


# ---------------------------------------------------------------------------
# Renderers (each returns True if it rendered something)
# ---------------------------------------------------------------------------

def _render_order(data: dict) -> bool:
    if not isinstance(data, dict) or "id" not in data or "customer_email" not in data:
        return False

    status = data.get("status", "")
    pill = _pill(status, _STATUS_PILL.get(status, ""))
    items = data.get("items") or []
    items_html = "".join(
        f"<li>{html.escape(str(i.get('quantity', 1)))} x "
        f"{html.escape(str(i.get('name', i.get('sku', '?'))))}"
        f" - {float(i.get('unit_price', 0)):.2f} {html.escape(data.get('currency', 'EUR'))}</li>"
        for i in items
    )
    total = f"{float(data.get('total_amount', 0)):.2f} {html.escape(data.get('currency', 'EUR'))}"
    st.markdown(
        f"""<div class="rich-card">
  <h4>Commande #{html.escape(str(data['id']))}</h4>
  {pill}
  <span class="pill warn">Paiement: {html.escape(str(data.get('payment_status', '-')))}</span>
  <p style="margin:0.4rem 0 0.3rem 0;">
    <strong>{html.escape(str(data.get('customer_name', '')))}</strong> —
    {html.escape(str(data.get('customer_email', '')))}
  </p>
  <p style="margin:0 0 0.4rem 0; color:var(--muted); font-size:0.85rem;">
    {html.escape(str(data.get('shipping_address', '')).replace(chr(10), ' - '))}
  </p>
  <ul style="margin:0.2rem 0 0.4rem 1.1rem;">{items_html}</ul>
  <p style="margin:0;"><strong>Total : {total}</strong></p>
</div>""",
        unsafe_allow_html=True,
    )
    return True


def _render_tracking(data: dict) -> bool:
    if not isinstance(data, dict) or "shipments" not in data or "order_id" not in data:
        return False
    shipments = data.get("shipments") or []
    if not shipments:
        return False

    steps_html_parts: list[str] = []
    for s in shipments:
        status = s.get("status", "")
        carrier = html.escape(str(s.get("carrier", "?")))
        tracking_no = html.escape(str(s.get("tracking_number", "")))
        eta = s.get("estimated_delivery")
        delivered = s.get("delivered_at")
        note = s.get("delivery_note") or ""
        url = s.get("tracking_url") or "#"
        when = delivered or eta or ""
        klass = "" if status in {"livre", "expedie", "en_transit"} else "muted"
        steps_html_parts.append(
            f"""<div class="step {klass}">
  <div class="label">{carrier} — {html.escape(status)}</div>
  <div class="hint">N° {tracking_no} · {html.escape(str(when)[:19])}</div>
  {f'<div class="hint">{html.escape(note)}</div>' if note else ''}
  <a href="{html.escape(url)}" target="_blank" rel="noreferrer">Suivre le colis ↗</a>
</div>"""
        )

    st.markdown(
        f"""<div class="rich-card">
  <h4>Suivi de la commande #{html.escape(str(data['order_id']))}</h4>
  {_pill(data.get("overall_status", "?"), _STATUS_PILL.get(data.get("overall_status", ""), ""))}
  <div class="timeline" style="margin-top:0.6rem;">{''.join(steps_html_parts)}</div>
</div>""",
        unsafe_allow_html=True,
    )
    return True


def _render_product_grid(data: Any) -> bool:
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        return False
    if "sku" not in data[0] or "price" not in data[0]:
        return False

    cards = []
    for p in data:
        cards.append(
            f"""<div class="product-card">
  <img src="{html.escape(p.get('image_url', ''))}" alt="{html.escape(p.get('name', ''))}" />
  <div class="name">{html.escape(p.get('name', ''))}</div>
  <div class="price">{float(p.get('price', 0)):.2f} {html.escape(p.get('currency', 'EUR'))}</div>
  <div class="meta">SKU {html.escape(p.get('sku', ''))} · stock {int(p.get('stock', 0))}</div>
  <div class="meta">{html.escape(p.get('category', ''))} · {html.escape(p.get('color', '') or '')}</div>
</div>"""
        )
    st.markdown(f'<div class="product-grid">{"".join(cards)}</div>', unsafe_allow_html=True)
    return True


def _render_single_product(data: dict) -> bool:
    if not isinstance(data, dict) or "sku" not in data or "price" not in data:
        return False
    return _render_product_grid([data])


def _render_return(data: dict) -> bool:
    if not isinstance(data, dict) or "item_sku" not in data or "order_id" not in data:
        return False
    label_url = data.get("label_url")
    refund = data.get("refund_amount")
    refund_str = f"{float(refund):.2f} EUR" if refund is not None else "-"
    st.markdown(
        f"""<div class="rich-card">
  <h4>Retour RMA #{html.escape(str(data.get('id', '?')))}</h4>
  {_pill(data.get('status', ''), '' if data.get('status') == 'refunded' else 'warn')}
  <p style="margin:0.4rem 0 0.3rem 0;">
    Commande <strong>{html.escape(str(data['order_id']))}</strong> —
    article <code>{html.escape(str(data['item_sku']))}</code>
  </p>
  <p style="margin:0;">Motif : {html.escape(str(data.get('reason', '')))}</p>
  <p style="margin:0.2rem 0;">Remboursement prévu : <strong>{refund_str}</strong></p>
  {f'<p style="margin:0.4rem 0 0 0;"><a href="{html.escape(label_url)}" target="_blank" rel="noreferrer">Télécharger l\'étiquette PDF ↗</a></p>' if label_url else ''}
</div>""",
        unsafe_allow_html=True,
    )
    return True


def _render_invoice(data: dict) -> bool:
    if not isinstance(data, dict) or "invoice_url" not in data or "order_id" not in data:
        return False
    url = data.get("invoice_url")
    st.markdown(
        f"""<div class="rich-card">
  <h4>Facture - Commande #{html.escape(str(data['order_id']))}</h4>
  <p style="margin:0;"><a href="{html.escape(url)}" target="_blank" rel="noreferrer">Télécharger la facture PDF ↗</a></p>
</div>""",
        unsafe_allow_html=True,
    )
    return True


def _render_ticket(data: dict) -> bool:
    if not isinstance(data, dict) or "category" not in data or "status" not in data:
        return False
    st.markdown(
        f"""<div class="rich-card">
  <h4>Ticket #{html.escape(str(data.get('id', '?')))}</h4>
  {_pill(data.get('status', ''), 'warn' if data.get('status') == 'ouvert' else '')}
  <p style="margin:0.4rem 0 0.3rem 0;">
    Catégorie <strong>{html.escape(data['category'])}</strong>
    {f"- commande {html.escape(str(data.get('order_id')))}" if data.get('order_id') else ''}
  </p>
  <p style="margin:0;">{html.escape(str(data.get('description', '')))[:400]}</p>
</div>""",
        unsafe_allow_html=True,
    )
    return True


def _render_orders_list(data: Any) -> bool:
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        return False
    if "id" not in data[0] or "status" not in data[0]:
        return False
    rows = []
    for o in data:
        rows.append(
            f"<tr><td>#{html.escape(str(o.get('id', '')))}</td>"
            f"<td>{_pill(o.get('status', ''), _STATUS_PILL.get(o.get('status', ''), ''))}</td>"
            f"<td>{float(o.get('total_amount', 0)):.2f} {html.escape(o.get('currency', 'EUR'))}</td>"
            f"<td style='color:var(--muted)'>{html.escape(str(o.get('created_at', ''))[:10])}</td></tr>"
        )
    st.markdown(
        f"""<div class="rich-card">
  <h4>Mes commandes</h4>
  <table style="width:100%; border-collapse: collapse;">
    <thead><tr>
      <th style="text-align:left; padding:0.3rem 0.5rem;">N°</th>
      <th style="text-align:left; padding:0.3rem 0.5rem;">Statut</th>
      <th style="text-align:left; padding:0.3rem 0.5rem;">Total</th>
      <th style="text-align:left; padding:0.3rem 0.5rem;">Créée le</th>
    </tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</div>""",
        unsafe_allow_html=True,
    )
    return True


def _render_kb_passages(payload: Any) -> bool:
    if not isinstance(payload, dict) or "passages" not in payload:
        return False
    passages = payload.get("passages") or []
    if not passages:
        return False
    items = "".join(
        f"<li><strong>{html.escape(p.get('source', ''))}</strong>"
        f" - <em>{html.escape(p.get('section', '') or '')}</em><br>"
        f"<span style='color:var(--muted)'>{html.escape(p.get('text', '')[:180])}...</span></li>"
        for p in passages[:4]
    )
    st.markdown(
        f"""<div class="rich-card">
  <h4>Base de connaissances</h4>
  <ul style="margin:0 0 0 1.1rem;">{items}</ul>
</div>""",
        unsafe_allow_html=True,
    )
    return True


# ---------------------------------------------------------------------------
# Public dispatcher
# ---------------------------------------------------------------------------

_DISPATCH_BY_TOOL = {
    "get_order": _render_order,
    "get_order_tracking": _render_tracking,
    "search_products": _render_product_grid,
    "get_product": _render_single_product,
    "recommend_products": _render_product_grid,
    "initiate_return": _render_return,
    "get_return_status": _render_return,
    "get_invoice": _render_invoice,
    "open_support_ticket": _render_ticket,
    "list_my_orders": _render_orders_list,
    "cancel_order": _render_order,  # reuses order card shape
    "search_knowledge_base": _render_kb_passages,
}


def render_tool_result(tool_name: str, result_preview: str) -> bool:
    """Try to render the tool result as a rich card.

    Returns True when a dedicated renderer handled the payload. Callers should
    fall back to ``st.json`` only when this returns False, so the raw output
    is always available for debugging.
    """
    payload = _safe_json_loads(result_preview)
    if payload is None:
        return False

    renderer = _DISPATCH_BY_TOOL.get(tool_name)
    if renderer is None:
        return False

    if tool_name == "search_knowledge_base":
        data = _extract_data(payload) or {}
        return renderer(data)

    data = _extract_data(payload)
    if data is None:
        return False
    try:
        return renderer(data)
    except Exception:  # noqa: BLE001
        # Never let a renderer crash the chat UI; the raw JSON fallback will
        # still show the result.
        return False
