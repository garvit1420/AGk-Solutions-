"""The provisional marksheet: PDF, issue record and public verification."""

import hashlib
import io
import json
import logging
import secrets
import textwrap

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.utils.html import format_html
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.accounts.passwords import ALPHABET
from apps.accounts.permissions import IsStudent
from apps.audit.models import AuditLog
from apps.core.settings_registry import college_name, get_setting, term_label
from apps.core.tenancy import school_of
from apps.schools.profile_api import profile_of

from .college_api import visible_results
from .models import MarksheetIssue, TermResult
from .services import tabulation
from .services.compute import compute_results

logger = logging.getLogger(__name__)


def build_sheet(request, semester):
    """The published figures for one semester, recomputed first if a mark changed."""
    school, student = school_of(request), request.student
    published = visible_results(request).filter(status=TermResult.Status.PUBLISHED)
    terms = published.filter(enrolment__section__class_level__number=semester)
    if not terms or visible_results(request).filter(
        enrolment__section__class_level__number=semester
    ).exclude(status=TermResult.Status.PUBLISHED):
        raise NotFound("The marksheet is available once the semester is published.")
    stale = list(terms.filter(stale=True))
    for result in stale:
        compute_results(result.term_id, student_id=student.pk)
    if terms.filter(outcome=TermResult.Outcome.INCOMPLETE).exists():
        raise NotFound("The marksheet is available once all your marks are entered.")
    return tabulation.tabulation(
        published, semester, get_setting(school, "grading.backlog_counts_in_sgpa")
    )


def payload_of(school, profile, sheet):
    """Everything printed that could matter if altered."""
    return {
        "college": college_name(school),
        "name": profile["name"],
        "roll_number": profile["roll_number"],
        "enrollment_no": profile["enrollment_no"],
        "department": profile["department"],
        "semester": sheet["semester"],
        "sgpa": sheet["sgpa"],
        "cgpa": sheet["cgpa"],
        # Exam by exam, as the student's own results page shows them.
        "papers": [p["name"] for p in sheet["papers"]],
        "subjects": [
            {k: row[k] for k in (
                "code", "subject", "papers", "total", "max", "grade", "grade_point", "credits", "status",
            )}
            for row in sheet["subjects"]
        ],
        "backlogs": [b["code"] for b in sheet["backlogs"]],
    }


def payload_hash(payload):
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def issue_for(student, payload, user):
    """The existing issue for identical figures, else a new one."""
    digest = payload_hash(payload)
    issue = MarksheetIssue.objects.filter(
        school=student.school_id, student=student, semester=payload["semester"],
        payload_hash=digest, revoked=False,
    ).first()
    if issue is None:
        roll = str(payload["roll_number"] or "")
        issue = MarksheetIssue.objects.create(
            school_id=student.school_id, student=student, semester=payload["semester"],
            code="".join(secrets.choice(ALPHABET) for _ in range(16)),
            payload_hash=digest, sgpa=payload["sgpa"], roll_suffix=roll[-3:].zfill(3),
        )
        AuditLog.objects.create(
            school_id=student.school_id, actor=user, action=AuditLog.Action.MARKSHEET_ISSUED,
            summary=f"Marksheet issued for semester {issue.semester}",
            target_model="reports.MarksheetIssue", target_id=str(issue.pk),
            after={"student": student.pk, "semester": issue.semester},
        )
    return issue


def _cell(value):
    if value is None or value == "":
        return "-"
    return f"{value:g}" if isinstance(value, float) else str(value)


def render(payload, issue, verify_url, photo=None, period="Semester"):
    width, height = A4
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=A4)
    page.setTitle(f"Provisional marksheet, {period.lower()} {payload['semester']}")

    page.saveState()
    page.setFillColor(colors.Color(0.5, 0.5, 0.5, alpha=0.14))
    page.setFont("Helvetica-Bold", 46)
    page.translate(width / 2, height / 2)
    page.rotate(45)
    page.drawCentredString(0, 0, "PROVISIONAL MARKSHEET")
    page.restoreState()

    page.setFont("Helvetica-Bold", 16)
    page.drawCentredString(width / 2, height - 20 * mm, payload["college"])
    page.setFont("Helvetica", 11)
    page.drawCentredString(width / 2, height - 27 * mm, f"Provisional marksheet - {period} {payload['semester']}")

    y = height - 40 * mm
    for label, value in (
        ("Name", payload["name"]),
        ("Roll number", payload["roll_number"]),
        ("Enrollment number", payload["enrollment_no"]),
        ("Branch", payload["department"]),
    ):
        page.setFont("Helvetica", 10)
        page.drawString(18 * mm, y, label)
        page.setFont("Helvetica-Bold", 10)
        page.drawString(60 * mm, y, _cell(value)[:60])
        y -= 6 * mm
    if photo is not None:
        page.drawImage(
            ImageReader(photo), width - 46 * mm, height - 64 * mm, 28 * mm, 32 * mm,
            preserveAspectRatio=True, anchor="n",
        )

    papers = payload["papers"]
    head = ["Code", "Subject", *(name.replace(" ", "\n", 1) for name in papers), "Total", "Grade", "GP", "Cr", "Result"]
    # The exam columns share what the fixed ones leave; the subject takes the rest.
    paper_width = min(15, 56 / max(len(papers), 1))
    subject_width = 93 - paper_width * len(papers)
    subject_letters = int(subject_width / 1.7)
    rows = [head] + [
        [
            s["code"], "\n".join(textwrap.wrap(s["subject"], subject_letters)), *(_cell(s["papers"].get(name)) for name in papers),
            "-" if s["total"] is None else f"{_cell(s['total'])}/{_cell(s['max'])}",
            s["grade"] or "-", _cell(s["grade_point"]), _cell(s["credits"]), s["status"].title(),
        ]
        for s in payload["subjects"]
    ]

    widths = (16, subject_width, *[paper_width] * len(papers), 17, 12, 8, 8, 15)
    table = Table(rows, colWidths=[w * mm for w in widths])
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5),
                ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (2, 0), (-1, -1), "CENTER"),
            ]
        )
    )
    _, table_height = table.wrapOn(page, width, height)
    top = height - 70 * mm
    table.drawOn(page, 17.5 * mm, top - table_height)

    y = top - table_height - 10 * mm
    page.setFont("Helvetica-Bold", 11)
    page.drawString(18 * mm, y, f"SGPA: {_cell(payload['sgpa'])}     CGPA: {_cell(payload['cgpa'])}")
    page.setFont("Helvetica", 10)
    page.drawString(18 * mm, y - 7 * mm, "Backlog subjects: " + (", ".join(payload["backlogs"]) or "None"))

    code = QrCodeWidget(verify_url)
    x0, y0, x1, y1 = code.getBounds()
    size = 30 * mm
    drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    drawing.add(code)
    renderPDF.draw(drawing, page, width - 48 * mm, 20 * mm)

    page.setFont("Helvetica", 9)
    page.drawString(18 * mm, 36 * mm, f"Issued on {timezone.localtime(issue.created_at):%d %b %Y}")
    page.drawString(18 * mm, 30 * mm, f"Verification code: {issue.code}")
    page.drawString(18 * mm, 24 * mm, f"Verify at {verify_url}")
    page.drawString(18 * mm, 18 * mm, "Provisional. The university or college's final marksheet prevails.")
    page.showPage()
    page.save()
    return sign(out.getvalue())


def sign(pdf):
    """Signs only when a certificate is configured; otherwise nothing is claimed."""
    path, password = settings.MARKSHEET_SIGN_P12, settings.MARKSHEET_SIGN_PASSWORD
    if not path or not password:
        return pdf
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import signers

    signer = signers.SimpleSigner.load_pkcs12(pfx_file=path, passphrase=password.encode())
    if signer is None:
        logger.error("The marksheet signing certificate could not be loaded; issuing unsigned.")
        return pdf
    signed = signers.sign_pdf(
        IncrementalPdfFileWriter(io.BytesIO(pdf)),
        signers.PdfSignatureMetadata(field_name="Signature1"),
        signer=signer,
    )
    return signed.getvalue()


class MyMarksheetView(APIView):
    permission_classes = [IsStudent]
    throttle_scope = "marksheet"

    def get(self, request, semester):
        sheet = build_sheet(request, semester)
        student = request.student
        payload = payload_of(school_of(request), profile_of(student, ""), sheet)
        issue = issue_for(student, payload, request.user)
        url = f"/verify/{issue.code}/"
        verify_url = (
            settings.PUBLIC_BASE_URL.rstrip("/") + url if settings.PUBLIC_BASE_URL
            else request.build_absolute_uri(url)
        )
        photo = None
        if student.photo and student.photo.storage.exists(student.photo.name):
            with student.photo.open("rb") as handle:
                photo = io.BytesIO(handle.read())
        response = HttpResponse(render(payload, issue, verify_url, photo, term_label(school_of(request))), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="marksheet-semester-{semester}.pdf"'
        response["Cache-Control"] = "no-store"
        return response


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>Marksheet verification</title></head><body><main>{}</main></body></html>"""


def _page(body, status=200):
    response = HttpResponse(PAGE.replace("{}", body), status=status)
    response["Cache-Control"] = "no-store"
    return response


class VerifyMarksheetView(APIView):
    """Public: says whether a printed code is genuine, and very little else."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "verify"

    def get(self, request, code):
        issue = MarksheetIssue.objects.filter(code=code).select_related("school").first()
        if issue is None:
            return _page("<h1>Not found</h1><p>No marksheet has this code.</p>", status=404)
        return _page(
            format_html(
                "<h1>{}</h1><p>{}</p><dl><dt>{}</dt><dd>{}</dd><dt>Issued on</dt><dd>{}</dd>"
                "<dt>SGPA</dt><dd>{}</dd><dt>Roll number ends</dt><dd>{}</dd></dl>",
                college_name(issue.school),
                "This marksheet has been revoked." if issue.revoked else "Valid marksheet.",
                term_label(issue.school),
                issue.semester,
                f"{timezone.localtime(issue.created_at):%d %b %Y}",
                issue.sgpa if issue.sgpa is not None else "-",
                issue.roll_suffix,
            )
        )
