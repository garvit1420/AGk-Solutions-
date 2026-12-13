"""The student portal part of the demo college, added by ``seed_demo``.

Fee demands and payments from fees.xlsx, and queries and answer sheets from
activity.xlsx. Only the made-up proof picture and answer sheet are drawn here.
"""

import io
from types import SimpleNamespace

import pymupdf
from PIL import Image, ImageDraw

from apps.exams.models import Exam
from apps.fees.models import FeeDemand, Payment
from apps.fees.services import apply_payment
from apps.queries import copies, services
from apps.queries.models import ResultQuery
from apps.reports.models import SubjectResult

Status, Kind = ResultQuery.Status, ResultQuery.Kind

#: the status changes that lead from "submitted" to each status
PATHS = {
    Status.SUBMITTED: [],
    Status.UNDER_REVIEW: [Status.UNDER_REVIEW],
    Status.RESOLVED: [Status.UNDER_REVIEW, Status.RESOLVED],
    Status.REJECTED: [Status.REJECTED],
}


def add(seed, data):
    """``seed`` is the running seed_demo command, holding what it has built."""
    _fees(seed, data)
    _activity(seed, data)


def _fees(seed, data):
    demands = []
    for row in data["demands"]:
        number, session = row.text("admission_number"), row.text("session")
        if number in seed.left_out:
            continue
        demands.append(
            FeeDemand(
                school=seed.school, academic_year=row.lookup(seed.years, session, "session"),
                enrolment=row.lookup(seed.enrolments, (session, number), "enrolment"),
                label=row.text("label"), amount_due=row.number("amount"), due_date=row.day("due_date"),
            )
        )
    FeeDemand.objects.bulk_create(demands, batch_size=1000)
    for row in data["payments"]:
        number = row.text("admission_number")
        if number in seed.left_out:
            continue
        apply_payment(
            seed.school, row.lookup(seed.enrolments, (row.text("session"), number), "enrolment"),
            row.number("amount"), mode=Payment.Mode.choices[0][0], reference=row.text("reference", False),
            user=seed.office, is_demo=True,
        )


def _result_of(school, student, subject_code, row):
    """The newest published result of the subject, else the newest one."""
    results = list(
        SubjectResult.objects.filter(
            school=school, term_result__enrolment__student=student, subject__code=subject_code
        )
        .select_related("term_result__enrolment", "subject")
        .order_by("-term_result__term__starts_on")
    )
    if not results:
        row.fail(f"'{student.admission_number}' has no result in subject '{subject_code}'")
    published = [r for r in results if r.term_result.published_at]
    return (published or results)[0]


def _png(text):
    image = Image.new("RGB", (640, 240), "white")
    ImageDraw.Draw(image).text((30, 100), text, fill="black")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _answer_sheet(pages):
    with pymupdf.open() as document:
        for number in range(1, pages + 1):
            page = document.new_page()
            page.insert_text((72, 90), f"Demo answer sheet (made up) - page {number}", fontsize=14)
            for line in range(8):
                page.insert_text((72, 140 + line * 40), f"Q{line + 1}. Sample answer line.", fontsize=11)
        return document.tobytes()


def _activity(seed, data):
    school, cell = seed.school, seed.exam_cell
    if cell is None and (data["queries"] or data["answer_sheets"]):
        (data["queries"] or data["answer_sheets"])[0].fail("mark one teacher as exam_cell in teachers.xlsx first")

    sheets = {}  # (student pk, subject code) -> paper
    for row in data["answer_sheets"]:
        student = seed.by_username.get(row.text("username"))
        if student is None:
            continue
        result = _result_of(school, student, row.text("subject_code"), row)
        paper = Exam.objects.filter(
            school=school, subject=result.subject, section=result.term_result.enrolment.section,
            component__code=row.text("paper_code"),
        ).first()
        if paper is None:
            row.fail("there is no such paper for this student")
        pages = row.whole("pages")
        content = _answer_sheet(pages)
        copies.store_copy(
            paper, student,
            SimpleNamespace(data=content, extension="pdf", mime="application/pdf", pages=pages), cell.user,
        )
        sheets[(student.pk, result.subject.code)] = paper

    for row in data["queries"]:
        student = seed.by_username.get(row.text("username"))
        if student is None:
            continue
        kind, category, status = row.text("kind"), row.text("category"), row.text("status")
        if kind not in Kind.values or category not in ResultQuery.CATEGORIES[kind]:
            row.fail(f"unknown kind or category '{kind} / {category}'")
        if status not in PATHS:
            row.fail(f"'status' must be one of {', '.join(PATHS)}")
        subject_code = row.text("subject_code", required=kind != Kind.PROFILE_CORRECTION)
        result = _result_of(school, student, subject_code, row) if subject_code else None
        query = ResultQuery.objects.create(
            school=school, student=student, kind=kind, category=category,
            description=row.text("description"), subject_result=result,
        )
        services.record(query, "", Status.SUBMITTED, student.user)
        if row.flag("proof"):
            content = _png("Demo proof: a made-up photo of a totalled page")
            services.store_proof(
                query,
                SimpleNamespace(data=content, extension="png", mime="image/png", name="page.png",
                                size=len(content), pages=1),
            )
        for step in PATHS[status]:
            if step == Status.UNDER_REVIEW:
                query.assigned_teacher = cell
            if step == Status.RESOLVED and kind == Kind.COPY_VIEW:
                paper = sheets.get((student.pk, subject_code))
                if paper is None:
                    row.fail("add this student's sheet to the answer_sheets sheet first")
                copies.grant(query, [paper])
            final = step == status
            services.move(query, step, cell.user, row.text("remark", False) if final else "")
