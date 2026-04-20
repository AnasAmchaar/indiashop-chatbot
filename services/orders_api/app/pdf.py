"""PDF generation helpers for invoices and return shipping labels.

Uses reportlab's low-level canvas API to avoid external templates. Both
generators produce bytes, keep the Orders API stateless and let callers store
the result in MinIO and hand out a presigned URL.
"""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from .models import Order, Return


def _header(c: canvas.Canvas, title: str) -> None:
    c.setFillColorRGB(0.11, 0.36, 0.84)
    c.rect(0, 270 * mm, 210 * mm, 25 * mm, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(15 * mm, 282 * mm, "INDIAShop")
    c.setFont("Helvetica", 11)
    c.drawString(15 * mm, 274 * mm, title)
    c.setFillColorRGB(0.1, 0.1, 0.1)


def render_invoice_pdf(order: Order) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _header(c, f"Facture n° {order.id}")

    c.setFont("Helvetica", 10)
    y = 255 * mm
    c.drawString(15 * mm, y, f"Date : {order.created_at.strftime('%d/%m/%Y')}")
    c.drawString(120 * mm, y, f"Statut : {order.status}")
    y -= 8 * mm

    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, "Client")
    c.setFont("Helvetica", 10)
    y -= 5 * mm
    c.drawString(15 * mm, y, order.customer_name)
    y -= 4 * mm
    c.drawString(15 * mm, y, order.customer_email)
    y -= 4 * mm
    for line in (order.shipping_address or "").splitlines():
        c.drawString(15 * mm, y, line)
        y -= 4 * mm

    y -= 6 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(15 * mm, y, "Article")
    c.drawString(110 * mm, y, "Qté")
    c.drawString(130 * mm, y, "PU")
    c.drawString(160 * mm, y, "Total")
    y -= 2 * mm
    c.line(15 * mm, y, 195 * mm, y)
    y -= 5 * mm

    c.setFont("Helvetica", 10)
    total = 0.0
    for item in order.items:
        line_total = item.quantity * item.unit_price
        total += line_total
        label = item.name if len(item.name) <= 55 else item.name[:52] + "..."
        c.drawString(15 * mm, y, label)
        c.drawRightString(120 * mm, y, str(item.quantity))
        c.drawRightString(150 * mm, y, f"{item.unit_price:.2f} {order.currency}")
        c.drawRightString(185 * mm, y, f"{line_total:.2f} {order.currency}")
        y -= 5 * mm

    y -= 3 * mm
    c.line(15 * mm, y, 195 * mm, y)
    y -= 6 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(185 * mm, y, f"Total TTC : {order.total_amount:.2f} {order.currency}")

    c.setFont("Helvetica-Oblique", 8)
    c.setFillColorRGB(0.4, 0.4, 0.4)
    c.drawString(
        15 * mm,
        20 * mm,
        "INDIAShop SAS - 10 rue du Commerce, 75015 Paris - RCS Paris 900 000 000",
    )
    c.drawString(
        15 * mm,
        16 * mm,
        f"Document généré le {datetime.utcnow().strftime('%d/%m/%Y %H:%M UTC')} - ne vaut pas quittance.",
    )

    c.showPage()
    c.save()
    return buf.getvalue()


def render_return_label_pdf(ret: Return, order: Order) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _header(c, f"Étiquette de retour n° {ret.id}")

    c.setFont("Helvetica", 10)
    y = 255 * mm
    c.drawString(15 * mm, y, f"Commande : {order.id}")
    c.drawString(120 * mm, y, f"Créée le : {ret.created_at.strftime('%d/%m/%Y')}")
    y -= 10 * mm

    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, "Expéditeur (vous)")
    c.setFont("Helvetica", 10)
    y -= 5 * mm
    c.drawString(15 * mm, y, order.customer_name)
    y -= 4 * mm
    c.drawString(15 * mm, y, order.customer_email)
    y -= 4 * mm
    for line in (order.shipping_address or "").splitlines():
        c.drawString(15 * mm, y, line)
        y -= 4 * mm

    y -= 8 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, "Destinataire")
    c.setFont("Helvetica", 10)
    y -= 5 * mm
    c.drawString(15 * mm, y, "INDIAShop - Service retours")
    y -= 4 * mm
    c.drawString(15 * mm, y, "Zone logistique Bat. C")
    y -= 4 * mm
    c.drawString(15 * mm, y, "45140 Ingre, France")

    y -= 12 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, "Article retourné")
    c.setFont("Helvetica", 10)
    y -= 5 * mm
    c.drawString(15 * mm, y, f"SKU : {ret.item_sku}")
    y -= 5 * mm
    c.drawString(15 * mm, y, f"Motif : {ret.reason[:120]}")

    # Pseudo barcode block (visual, not a real barcode)
    c.setFont("Courier", 8)
    y -= 20 * mm
    c.drawCentredString(105 * mm, y, f"*RMA-{ret.id:08d}-{order.id}*")
    c.setLineWidth(0.5)
    for i in range(0, 100, 2):
        c.line(60 * mm + i * 0.9 * mm, y - 2 * mm, 60 * mm + i * 0.9 * mm, y - 16 * mm)

    c.setFont("Helvetica-Oblique", 8)
    c.setFillColorRGB(0.4, 0.4, 0.4)
    c.drawString(
        15 * mm,
        20 * mm,
        "Collez cette étiquette sur votre colis et déposez-le dans n'importe quel point relais sous 14 jours.",
    )

    c.showPage()
    c.save()
    return buf.getvalue()
