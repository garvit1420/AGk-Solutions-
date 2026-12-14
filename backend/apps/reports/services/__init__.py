"""Computing and publishing term and annual results."""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.academics.models import Subject
from apps.audit.models import AuditLog
from apps.core.settings_registry import feature_on
from apps.exams.models import DailyAttendance, Exam, MarkEntry
from apps.fees.models import ExamEligibility
from apps.fees.services import scheme_enrolments
from apps.validation.engine import open_blocker_count, run_validation

from ..models import AnnualResult, AnnualSubjectResult, SubjectResult, TermResult

TWO_PLACES = Decimal("0.01")


class PublishBlocked(Exception):
    pass


def _percent(obtained, maximum):
    if not maximum:
        return Decimal("0")
    return (Decimal(obtained) / Decimal(maximum) * 100).quantize(TWO_PLACES, ROUND_HALF_UP)


def attendance_percent_by_enrolment(school, enrolment_ids):
    if not feature_on("attendance", school):
        return {}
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
def compute_results(school, term, section=None):
    """(Re)computes draft results for every student under the term's scheme.

    With ``section`` only that section's students are done, which is what a
    class teacher does for their own class. Published results are never
    recomputed: what a parent received stays on record exactly as issued, and
    a remark the class teacher wrote on a draft is carried over to its new copy.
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
    if section is not None:
        enrolments = [e for e in enrolments if e.section_id == section.id]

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
    eligibility = (
        {d.enrolment_id: d for d in ExamEligibility.objects.filter(school=school, term=term)}
        if feature_on("fees", school)
        else {}
    )
    attendance = attendance_percent_by_enrolment(school, [e.id for e in enrolments])

    remarks = dict(
        TermResult.objects.filter(school=school, term=term, enrolment__in=enrolments)
        .exclude(class_teacher_remark="")
        .values_list("enrolment_id", "class_teacher_remark")
    )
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
        decision = eligibility.get(enrolment.id)
        # A student barred for unpaid fees never sat the papers. That is not a
        # fail: the result stays incomplete until they are allowed to sit.
        barred = decision is not None and not decision.may_sit_exam
        if incomplete or barred:
            outcome = TermResult.Outcome.INCOMPLETE
        elif failed:
            outcome = TermResult.Outcome.FAIL
        else:
            outcome = TermResult.Outcome.PASS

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
            class_teacher_remark=remarks.get(enrolment.id, ""),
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


def publish_results(school, term, user, semester=None, section=None):
    """Re-checks the marks, then publishes the term's drafts if nothing blocks.

    The check is its own transaction, so what it finds stays recorded even when
    publishing is then refused.
    """
    run_validation(school, term, user)
    return _publish(school, term, user, semester, section)


@transaction.atomic
def _publish(school, term, user, semester, section):
    blockers = open_blocker_count(school, term, semester, section)
    if blockers:
        raise PublishBlocked(
            f"{blockers} blocking discrepancies are still open. Resolve them and re-run "
            f"validation before publishing."
        )
    drafts = TermResult.objects.filter(school=school, term=term, status=TermResult.Status.DRAFT)
    exams = Exam.objects.filter(school=school, component__term=term)
    if semester:
        drafts = drafts.filter(enrolment__section__class_level__number=semester)
        exams = exams.filter(section__class_level__number=semester)
    if section:
        drafts = drafts.filter(enrolment__section=section)
        exams = exams.filter(section=section)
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

    # Freeze the published marks so a report card can never drift.
    exams.update(status=Exam.Status.PUBLISHED)
    AuditLog.objects.create(
        school=school,
        actor=user,
        action=AuditLog.Action.RESULT_PUBLISHED,
        summary=f"Published {count} results for {term}" + (f", {section}" if section else f", semester {semester}" if semester else ""),
        target_model="academics.Term",
        target_id=str(term.pk),
        after={"published": count},
    )
    return count


# --- Annual results -----------------------------------------------------------


def promotion_for(school, class_number, failed_subjects, incomplete):
    """The promotion decision. Returns (promotion, note).

    Up to ``no_detention_up_to_class`` every student is promoted (RTE Act), but
    failed subjects are named so the school can arrange remedial classes.
    Above it, a few failed subjects mean a compartment exam; more mean
    detention. Both limits are per-school settings.
    """
    Promotion = AnnualResult.Promotion
    if incomplete:
        return Promotion.INCOMPLETE, "Results for every term are not yet available."
    failed = len(failed_subjects)
    names = ", ".join(failed_subjects)
    if class_number <= school.no_detention_up_to_class:
        if failed:
            return Promotion.PROMOTED, f"Promoted (no-detention policy). Remedial support needed in: {names}."
        return Promotion.PROMOTED, ""
    if failed == 0:
        return Promotion.PROMOTED, ""
    if failed <= school.compartment_max_subjects:
        return Promotion.COMPARTMENT, f"Supplementary exam in: {names}."
    return Promotion.DETAINED, f"Failed {failed} subjects: {names}."


def _refresh_term(school, term):
    """Recomputes a term's draft results with whichever model the college uses."""
    # Imported here: compute builds on this module.
    from . import compute

    if not compute.is_college_term(school):
        compute_results(school, term)
        return
    # The college computation rewrites whatever it is given, so sections whose
    # results students have already received are left alone.
    published = set(
        TermResult.objects.filter(
            school=school, term=term, status=TermResult.Status.PUBLISHED
        ).values_list("enrolment__section_id", flat=True)
    )
    for section_id in {e.section_id for e in scheme_enrolments(school, term)} - published:
        compute.compute_results(term.pk, section_id=section_id)


@transaction.atomic
def compute_annual_results(school, scheme):
    """Combines every term of the scheme into draft annual results.

    Term results are refreshed first, so one click gives an up-to-date annual
    result. Published annual results are never recomputed.
    """
    terms = list(scheme.terms.order_by("sequence"))
    if not terms:
        raise PublishBlocked("This exam scheme has no terms.")
    for term in terms:
        _refresh_term(school, term)

    total_weight = sum((t.weight_percent for t in terms), Decimal("0"))
    enrolments = list(scheme_enrolments(school, terms[0]))
    published = set(
        AnnualResult.objects.filter(
            school=school, exam_scheme=scheme, status=AnnualResult.Status.PUBLISHED
        ).values_list("enrolment_id", flat=True)
    )
    enrolments = [e for e in enrolments if e.id not in published]
    ids = [e.id for e in enrolments]

    term_results = {
        (r.enrolment_id, r.term_id): r
        for r in TermResult.objects.filter(school=school, term__in=terms, enrolment_id__in=ids)
    }
    subject_percent = {
        (sr.term_result_id, sr.subject_id): sr.percent
        for sr in SubjectResult.objects.filter(
            school=school, term_result__term__in=terms, term_result__enrolment_id__in=ids
        )
    }
    subjects_by_level = defaultdict(list)
    for subject in Subject.objects.filter(
        school=school,
        class_level__in=scheme.class_levels.all(),
        kind=Subject.Kind.SCHOLASTIC,
        is_active=True,
    ).order_by("display_order", "name"):
        subjects_by_level[subject.class_level_id].append(subject)

    bands = list(scheme.grade_scale.bands.order_by("-min_percent"))

    def grade_for(percent):
        for band in bands:
            if percent >= band.min_percent:
                return band.grade
        return ""

    attendance = attendance_percent_by_enrolment(school, ids)
    AnnualResult.objects.filter(school=school, exam_scheme=scheme, enrolment_id__in=ids).delete()

    annual_rows, subject_rows = [], []
    for enrolment in enrolments:
        per_term = [term_results.get((enrolment.id, t.id)) for t in terms]
        pending_terms = [
            t.name
            for t, r in zip(terms, per_term)
            if r is None or r.outcome == TermResult.Outcome.INCOMPLETE
        ]
        incomplete = bool(pending_terms)
        withheld = next(
            (r for r in per_term if r and r.status == TermResult.Status.WITHHELD), None
        )

        rows, failed = [], []
        for subject in subjects_by_level[enrolment.section.class_level_id]:
            shares = {}
            weighted = Decimal("0")
            for term, result in zip(terms, per_term):
                pct = subject_percent.get((result.id, subject.id)) if result else None
                if pct is not None:
                    shares[str(term.id)] = str(pct)
                    weighted += pct * term.weight_percent
            percent = (
                (weighted / total_weight).quantize(TWO_PLACES, ROUND_HALF_UP)
                if total_weight
                else Decimal("0")
            )
            is_pass = percent >= scheme.passing_percent
            if not is_pass:
                failed.append(subject.name)
            rows.append((subject, shares, percent, grade_for(percent), is_pass))

        overall = (
            (sum((r[2] for r in rows), Decimal("0")) / len(rows)).quantize(TWO_PLACES, ROUND_HALF_UP)
            if rows
            else Decimal("0")
        )
        promotion, note = promotion_for(
            school, enrolment.section.class_level.number, failed, incomplete
        )
        if incomplete:
            note = (
                f"Result pending for {', '.join(pending_terms)}: marks missing, "
                f"or the student was not permitted to sit (fees)."
            )
        att = attendance.get(enrolment.id)
        annual_rows.append(
            AnnualResult(
                school=school,
                academic_year=scheme.academic_year,
                exam_scheme=scheme,
                enrolment=enrolment,
                percent=overall,
                grade=grade_for(overall),
                subjects_failed=len(failed),
                promotion=promotion,
                promotion_note=note[:255],
                attendance_percent=att[2] if att else None,
                status=AnnualResult.Status.WITHHELD if withheld else AnnualResult.Status.DRAFT,
                withheld_reason=withheld.withheld_reason if withheld else "",
            )
        )
        subject_rows.append(rows)

    AnnualResult.objects.bulk_create(annual_rows, batch_size=500)
    AnnualSubjectResult.objects.bulk_create(
        [
            AnnualSubjectResult(
                school=school,
                annual_result=annual,
                subject=subject,
                term_percents=shares,
                percent=percent,
                grade=grade,
                is_pass=is_pass,
            )
            for annual, rows in zip(annual_rows, subject_rows)
            for subject, shares, percent, grade, is_pass in rows
        ],
        batch_size=1000,
    )
    return len(annual_rows)


@transaction.atomic
def publish_annual_results(school, scheme, user):
    """Publishes draft annual results once every term has been published."""
    unpublished_terms = []
    for term in scheme.terms.order_by("sequence"):
        results = TermResult.objects.filter(school=school, term=term)
        if (
            not results.filter(status=TermResult.Status.PUBLISHED).exists()
            or results.filter(status=TermResult.Status.DRAFT).exists()
        ):
            unpublished_terms.append(term.name)
    if unpublished_terms:
        raise PublishBlocked(
            "Publish every term's results first. Not yet published: "
            + ", ".join(unpublished_terms)
            + "."
        )
    drafts = AnnualResult.objects.filter(
        school=school, exam_scheme=scheme, status=AnnualResult.Status.DRAFT
    )
    incomplete = drafts.filter(promotion=AnnualResult.Promotion.INCOMPLETE).count()
    if incomplete:
        raise PublishBlocked(
            f"{incomplete} annual results are incomplete. Recompute them, then publish."
        )
    count = drafts.update(
        status=AnnualResult.Status.PUBLISHED, published_by=user, published_at=timezone.now()
    )
    if not count:
        raise PublishBlocked("There are no draft annual results to publish. Compute them first.")
    AuditLog.objects.create(
        school=school,
        actor=user,
        action=AuditLog.Action.RESULT_PUBLISHED,
        summary=f"Published {count} annual results for {scheme}",
        target_model="academics.ExamScheme",
        target_id=str(scheme.pk),
        after={"published": count},
    )
    return count
