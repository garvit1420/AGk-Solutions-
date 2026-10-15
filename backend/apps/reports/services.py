"""Computing and publishing term results."""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.academics.models import Subject
from apps.audit.models import AuditLog
from apps.exams.models import DailyAttendance, Exam, MarkEntry
from apps.fees.models import ExamEligibility
from apps.fees.services import scheme_enrolments
from apps.validation.engine import open_blocker_count

from .models import SubjectResult, TermResult

TWO_PLACES = Decimal("0.01")


class PublishBlocked(Exception):
    pass


def _percent(obtained, maximum):
    if not maximum:
        return Decimal("0")
    return (Decimal(obtained) / Decimal(maximum) * 100).quantize(TWO_PLACES, ROUND_HALF_UP)


def attendance_percent_by_enrolment(school, enrolment_ids):
    rows = (
        DailyAttendance.objects.filter(school=school, enrolment_id__in=enrolment_ids)
        .values("enrolment_id")
        .annotate(present=Sum("days_present"), working=Sum("working_days"))
    )
    return {
        r["enrolment_id"]: (r["present"], r["working"], _percent(r["present"], r["working"]))
        for r in rows
        if r["working"]
    }


@transaction.atomic
def compute_results(school, term):
    """(Re)computes draft results for every student under the term's scheme.

    Published results are never recomputed: what a parent received stays on
    record exactly as issued.
    """
    scheme = term.exam_scheme
    components = [c for c in term.components.all() if c.counts_toward_total]
    component_max = {c.id: c.max_marks for c in components}
    term_max_per_subject = sum(component_max.values(), Decimal("0"))

    enrolments = list(scheme_enrolments(school, term))
    published = set(
        TermResult.objects.filter(
            school=school, term=term, status=TermResult.Status.PUBLISHED
        ).values_list("enrolment_id", flat=True)
    )
    enrolments = [e for e in enrolments if e.id not in published]

    subjects_by_level = defaultdict(list)
    for subject in Subject.objects.filter(
        school=school,
        class_level__in=scheme.class_levels.all(),
        kind=Subject.Kind.SCHOLASTIC,
        is_active=True,
    ).order_by("display_order", "name"):
        subjects_by_level[subject.class_level_id].append(subject)

    exams = {
        (e.section_id, e.subject_id, e.component_id): e.id
        for e in Exam.objects.filter(
            school=school, academic_year=scheme.academic_year, component__in=components
        )
    }
    marks = {
        (m.exam_id, m.enrolment_id): m
        for m in MarkEntry.objects.filter(school=school, exam_id__in=exams.values())
    }
    eligibility = {
        d.enrolment_id: d for d in ExamEligibility.objects.filter(school=school, term=term)
    }
    attendance = attendance_percent_by_enrolment(school, [e.id for e in enrolments])

    TermResult.objects.filter(
        school=school, term=term, enrolment__in=enrolments
    ).delete()  # drafts and withheld only; cascades to subject rows

    grade_scale = scheme.grade_scale
    bands = list(grade_scale.bands.order_by("-min_percent"))

    def grade_for(percent):
        for band in bands:
            if percent >= band.min_percent:
                return band.grade
        return ""

    term_results, subject_rows = [], []
    for enrolment in enrolments:
        rows = []
        total_obtained = Decimal("0")
        total_max = Decimal("0")
        failed = 0
        incomplete = False
        for subject in subjects_by_level[enrolment.section.class_level_id]:
            obtained = Decimal("0")
            entries = 0
            absent_everywhere = True
            for component in components:
                exam_id = exams.get((enrolment.section_id, subject.id, component.id))
                mark = marks.get((exam_id, enrolment.id)) if exam_id else None
                if mark is None:
                    continue
                entries += 1
                if not mark.is_absent and mark.marks_obtained is not None:
                    obtained += mark.marks_obtained
                    absent_everywhere = False
            if entries < len(components):
                incomplete = True
            percent = _percent(obtained, term_max_per_subject)
            is_pass = percent >= scheme.passing_percent
            failed += 0 if is_pass else 1
            total_obtained += obtained
            total_max += term_max_per_subject
            rows.append(
                (
                    subject,
                    obtained,
                    percent,
                    grade_for(percent),
                    is_pass,
                    entries > 0 and absent_everywhere,
                )
            )

        percent = _percent(total_obtained, total_max)
        if incomplete:
            outcome = TermResult.Outcome.INCOMPLETE
        elif failed:
            outcome = TermResult.Outcome.FAIL
        else:
            outcome = TermResult.Outcome.PASS

        decision = eligibility.get(enrolment.id)
        withheld = decision is not None and not decision.may_receive_report_card
        att = attendance.get(enrolment.id)

        result = TermResult(
            school=school,
            academic_year=scheme.academic_year,
            enrolment=enrolment,
            term=term,
            total_obtained=total_obtained,
            total_max=total_max,
            percent=percent,
            grade=grade_for(percent),
            outcome=outcome,
            subjects_failed=failed,
            attendance_percent=att[2] if att else None,
            status=TermResult.Status.WITHHELD if withheld else TermResult.Status.DRAFT,
            withheld_reason=(decision.reason if withheld else ""),
        )
        term_results.append(result)
        subject_rows.append(rows)

    TermResult.objects.bulk_create(term_results, batch_size=500)
    SubjectResult.objects.bulk_create(
        [
            SubjectResult(
                school=school,
                term_result=result,
                subject=subject,
                marks_obtained=obtained,
                marks_max=term_max_per_subject,
                percent=subject_percent,
                grade=grade,
                is_pass=is_pass,
                was_absent=was_absent,
            )
            for result, rows in zip(term_results, subject_rows)
            for subject, obtained, subject_percent, grade, is_pass, was_absent in rows
        ],
        batch_size=1000,
    )
    return len(term_results)


@transaction.atomic
def publish_results(school, term, user):
    """Publishes every draft result for the term, if no blocker is open."""
    blockers = open_blocker_count(school, term)
    if blockers:
        raise PublishBlocked(
            f"{blockers} blocking discrepancies are still open. Resolve them and re-run "
            f"validation before publishing."
        )
    drafts = TermResult.objects.filter(school=school, term=term, status=TermResult.Status.DRAFT)
    incomplete = drafts.filter(outcome=TermResult.Outcome.INCOMPLETE).count()
    if incomplete:
        raise PublishBlocked(
            f"{incomplete} results are incomplete (marks missing). Upload the remaining "
            f"marks and recompute before publishing."
        )
    count = drafts.update(
        status=TermResult.Status.PUBLISHED, published_by=user, published_at=timezone.now()
    )
    if not count:
        raise PublishBlocked("There are no draft results to publish. Compute results first.")

    # Freeze the term's marks so a published report card can never drift.
    Exam.objects.filter(school=school, component__term=term).update(status=Exam.Status.PUBLISHED)
    AuditLog.objects.create(
        school=school,
        actor=user,
        action=AuditLog.Action.RESULT_PUBLISHED,
        summary=f"Published {count} results for {term}",
        target_model="academics.Term",
        target_id=str(term.pk),
        after={"published": count},
    )
    return count
