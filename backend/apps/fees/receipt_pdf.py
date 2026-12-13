"""A fee receipt as a PDF."""

import io

from django.utils import timezone
from reportlab.lib.pagesizes import A5, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from apps.core.settings_registry import college_name


def render(receipt):
    width, height = landscape(A5)
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(width, height))
    page.setTitle(f"Fee receipt {receipt.pk}")
    page.setFont("Helvetica-Bold", 16)
    page.drawCentredString(width / 2, height - 18 * mm, college_name(receipt.school))
    page.setFont("Helvetica", 11)
    title = "DEMO RECEIPT - no real money moved" if receipt.is_demo else "Fee receipt"
    page.drawCentredString(width / 2, height - 26 * mm, title)
    enrolment = receipt.enrolment
    lines = [
        ("Receipt no.", str(receipt.pk)),
        ("Date", timezone.localtime(receipt.created_at).strftime("%d %b %Y, %H:%M")),
        ("Student", enrolment.student.full_name),
        ("Semester / section", str(enrolment.section)),
        ("Roll number", str(enrolment.roll_number)),
        ("Amount paid", f"Rs. {receipt.amount}"),
        ("Mode", receipt.get_mode_display()),
        ("Reference", receipt.reference or "-"),
        ("Balance after payment", f"Rs. {receipt.balance_after}"),
    ]
    y = height - 40 * mm
    for label, value in lines:
        page.drawString(20 * mm, y, label)
        page.drawString(75 * mm, y, value[:70])
        y -= 8 * mm
    page.showPage()
    page.save()
    return out.getvalue()
