"""Raising, reviewing and resolving queries.

Every status change goes through :func:`move`, which writes the event and the
audit row in the same transaction.
"""

import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.academics.models import TeacherAssignment
from apps.audit.models import AuditLog
from apps.exams.models import Exam, MarkEntry
from apps.exams.services.marks import upsert_marks
from apps.reports.services.compute import compute_results

from .models import QueryEvent, QueryProof, ResultQuery

Kind, Status = ResultQuery.Kind, ResultQuery.Status

MAX_PROOFS = 3
MAX_PROOF_MB = 5
#: Kinds a subject teacher handles for their own classes. The rest need the exam cell.
SUBJECT_KINDS = (Kind.DISCREPANCY, Kind.REEVALUATION)
TRANSITIONS = {
    Status.SUBMITTED: (Status.UNDER_REVIEW, Status.REJECTED),
    Status.UNDER_REVIEW: (Status.RESOLVED, Status.REJECTED),
}


class NotAllowed(ValueError):
    pass


def open_until(term_result, window_days):
    """The last moment a query may be raised on this result, or None if unpublished."""
    if term_result.status != term_result.Status.PUBLISHED or term_result.published_at is None:
        return None
    return term_result.published_at + timedelta(days=window_days)


@transaction.atomic
def move(query, to_status, user, remark=""):
    """Changes the status and records it. The caller has checked permission."""
    before = query.status
    query.status = to_status
    if remark:
        query.reviewer_remark = remark
    if to_status in (Status.RESOLVED, Status.REJECTED):
        query.resolved_at = timezone.now()
    query.save()
    record(query, before, to_status, user, remark)


def record(query, from_status, to_status, user, remark=""):
    QueryEvent.objects.create(
        school=query.school, query=query, from_status=from_status,
        to_status=to_status, by_user=user, remark=remark,
    )
    AuditLog.objects.create(
        school=query.school,
        actor=user,
        action=AuditLog.Action.QUERY_CHANGED,
        summary=f"Query #{query.pk} {to_status}",
        target_model="queries.ResultQuery",
        target_id=str(query.pk),
        before={"status": from_status},
        after={"status": to_status},
    )


def store_proof(query, checked):
    relative = Path("queries") / str(query.pk) / f"{uuid.uuid4().hex}.{checked.extension}"
    target = settings.PRIVATE_MEDIA_ROOT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(checked.data)
    return QueryProof.objects.create(
        school=query.school, query=query, stored_path=relative.as_posix(),
        original_name=checked.name, mime=checked.mime, size_bytes=len(checked.data),
    )


def _section(query):
    result = query.subject_result
    return None if result is None else result.term_result.enrolment


def subject_teachers(query):
    """Assignments covering the query's subject, section and session."""
    enrolment = _section(query)
    if enrolment is None:
        return TeacherAssignment.objects.none()
    return TeacherAssignment.objects.filter(
        school=query.school_id,
        academic_year=enrolment.academic_year_id,
        section=enrolment.section_id,
        subject=query.subject_result.subject_id,
    )


def inbox(teacher):
    """The queries ``teacher`` may see. Unpaid re-evaluations are not visible."""
    queries = ResultQuery.objects.filter(school=teacher.school_id).filter(
        Q(fee_order__isnull=True) | Q(fee_order__status="paid")
    )
    if teacher.is_exam_cell:
        return queries
    mine = Q(pk__in=[])
    for year, section, subject in TeacherAssignment.objects.filter(
        school=teacher.school_id, teacher=teacher.user_id
    ).values_list("academic_year_id", "section_id", "subject_id"):
        mine |= Q(
            subject_result__subject_id=subject,
            subject_result__term_result__enrolment__section_id=section,
            subject_result__term_result__enrolment__academic_year_id=year,
        )
    return queries.filter(mine, kind__in=SUBJECT_KINDS)


def may_act(teacher, query):
    """Whether this teacher, who can already see it, may change its status."""
    return teacher.is_exam_cell or query.kind in SUBJECT_KINDS


def next_statuses(teacher, query):
    return list(TRANSITIONS.get(query.status, ())) if may_act(teacher, query) else []


def papers_of(query):
    """The papers behind the queried subject result, with the student's marks."""
    enrolment = _section(query)
    if enrolment is None:
        return []
    papers = (
        Exam.objects.filter(
            school=query.school_id,
            section=enrolment.section_id,
            subject=query.subject_result.subject_id,
            component__term=query.subject_result.term_result.term_id,
            component__counts_toward_total=True,
        )
        .select_related("component", "subject", "school")
        .order_by("component__sequence")
    )
    marks = {
        m.exam_id: m for m in MarkEntry.objects.filter(enrolment=enrolment, exam__in=papers)
    }
    return [(paper, marks.get(paper.pk)) for paper in papers]


@transaction.atomic
def resolve_with_marks(teacher, query, paper, new_marks, remark):
    """Corrects one mark through the marks service, recomputes this student only
    and resolves the query. Publication status is kept."""
    if query.kind not in SUBJECT_KINDS or query.status != Status.UNDER_REVIEW:
        raise NotAllowed("Marks can be corrected only on a discrepancy or re-evaluation under review.")
    saved = upsert_marks(
        teacher.user,
        paper,
        [{"student_id": query.student_id, "marks": new_marks}],
        reason=f"Query #{query.pk}: {remark}"[:200],
        as_exam_cell=teacher.is_exam_cell,
        correcting_published=True,
    )
    query.mark_id = saved[0]["mark_id"]
    query.assigned_teacher = teacher
    move(query, Status.RESOLVED, teacher.user, remark)
    compute_results(paper.component.term_id, student_id=query.student_id, user=teacher.user)
