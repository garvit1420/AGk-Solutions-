from decimal import Decimal

from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.api import resolve_term
from apps.api.permissions import CanConfigureSchool, CanOverride, IsSchoolStaff
from apps.accounts.constants import Role
from apps.core.settings_registry import feature_on, load_settings
from apps.core.tenancy import school_of
from apps.schools.visibility import own_class_only
from apps.exams.models import Exam
from apps.fees.models import ExamEligibility, FeeDemand, Payment
from apps.fees.services import scheme_enrolments
from apps.schools.models import Enrolment, Section
from apps.validation.models import Discrepancy, Severity, ValidationRun
from apps.validation.rules import REGISTRY

from . import services
from .services import compute
from .models import AnnualResult, TermResult


def _section_for(request):
    raw = request.query_params.get("section")
    if not raw:
        return None
    return get_object_or_404(
        Section.objects.select_related("class_level", "class_teacher"), pk=raw, school=school_of(request)
    )


def _own_results_only(request, queryset):
    """A class teacher sees the results of their own section only. A subject teacher has
    no results screen at all. The principal, admins and the accountant see everything."""
    role = request.user.role
    if role == Role.CLASS_TEACHER:
        return queryset.filter(enrolment__section__class_teacher=request.user)
    if role == Role.SUBJECT_TEACHER:
        return queryset.none()
    return queryset


def _require_own_section(request, section):
    """The parent-meeting sheet and admit cards carry guardian details, so a class
    teacher may print them for their own section only."""
    role = request.user.role
    if role == Role.SUBJECT_TEACHER or (role == Role.CLASS_TEACHER and section.class_teacher_id != request.user.id):
        raise PermissionDenied("You can print this only for the section you are the class coordinator of.")


class ComputeResultsView(APIView):
    permission_classes = [CanConfigureSchool]

    def post(self, request):
        term = resolve_term(request)
        school = school_of(request)
        if compute.is_college_term(school):
            count = compute.compute_results(term.pk, user=request.user)
        else:
            count = services.compute_results(school, term)
        return Response({"computed": count})


class PublishResultsView(APIView):
    permission_classes = [CanOverride]

    def post(self, request):
        term = resolve_term(request)
        try:
            count = services.publish_results(school_of(request), term, request.user)
        except services.PublishBlocked as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response({"published": count})


class ResultListView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        results = (
            _own_results_only(request, TermResult.objects.filter(school=school, term=term))
            .select_related("enrolment__student", "enrolment__section__class_level")
            .order_by(
                "enrolment__section__class_level__number",
                "enrolment__section__name",
                "enrolment__roll_number",
            )
        )
        section = _section_for(request)
        if section:
            results = results.filter(enrolment__section=section)
        attendance_on = feature_on("attendance", school)
        counts = dict(
            _own_results_only(request, TermResult.objects.filter(school=school, term=term))
            .values("status")
            .annotate(n=Count("id"))
            .values_list("status", "n")
        )
        return Response(
            {
                "term": term.pk,
                "counts": counts,
                "results": [
                    {
                        "id": r.pk,
                        "student": r.enrolment.student.full_name,
                        "admission_number": r.enrolment.student.admission_number,
                        "section": str(r.enrolment.section),
                        "roll_number": r.enrolment.roll_number,
                        "total_obtained": str(r.total_obtained),
                        "total_max": str(r.total_max),
                        "percent": str(r.percent),
                        "grade": r.grade,
                        "outcome": r.outcome,
                        "subjects_failed": r.subjects_failed,
                        "attendance_percent": (
                            str(r.attendance_percent) if attendance_on and r.attendance_percent is not None else None
                        ),
                        "status": r.status,
                        "withheld_reason": r.withheld_reason,
                    }
                    for r in results
                ],
            }
        )


class ReportCardView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request, pk):
        school = school_of(request)
        result = get_object_or_404(
            _own_results_only(
                request,
                TermResult.objects.select_related(
                    "enrolment__student",
                    "enrolment__section__class_level",
                    "enrolment__section__class_teacher",
                    "term__exam_scheme__grade_scale",
                    "academic_year",
                    "published_by",
                ),
            ),
            pk=pk,
            school=school,
        )
        return self.build(school, result)

    @staticmethod
    def build(school, result):
        """The term report card as a response. Shared with the parent portal, so a
        parent is shown exactly the sheet the school would print."""
        enrolment = result.enrolment
        section_results = TermResult.objects.filter(
            school=school, term=result.term, enrolment__section=enrolment.section
        ).exclude(status=TermResult.Status.WITHHELD)
        rank = section_results.filter(percent__gt=result.percent).count() + 1
        scale = result.term.exam_scheme.grade_scale
        return Response(
            {
                "school": {
                    "name": school.name,
                    "address": school.address,
                    "city": school.city,
                    "state": school.state,
                    "board": school.get_board_display(),
                    "contact_phone": school.contact_phone,
                    "contact_email": school.contact_email,
                },
                "academic_year": result.academic_year.name,
                "term": result.term.name,
                "student": {
                    "name": enrolment.student.full_name,
                    "admission_number": enrolment.student.admission_number,
                    "date_of_birth": enrolment.student.date_of_birth,
                    "guardian_name": enrolment.student.guardian_name,
                    "section": str(enrolment.section),
                    "roll_number": enrolment.roll_number,
                },
                "class_teacher": (
                    enrolment.section.class_teacher.get_full_name()
                    if enrolment.section.class_teacher
                    else None
                ),
                "subjects": [
                    {
                        "subject": s.subject.name,
                        "marks_obtained": str(s.marks_obtained) if s.marks_obtained is not None else None,
                        "marks_max": str(s.marks_max),
                        "percent": str(s.percent) if s.percent is not None else None,
                        "grade": s.grade,
                        "is_pass": s.is_pass,
                        "was_absent": s.was_absent,
                    }
                    for s in result.subject_results.select_related("subject").order_by(
                        "subject__display_order", "subject__name"
                    )
                ],
                "total_obtained": str(result.total_obtained),
                "total_max": str(result.total_max),
                "percent": str(result.percent),
                "grade": result.grade,
                "outcome": result.outcome,
                "rank_in_section": rank if result.status != TermResult.Status.WITHHELD else None,
                "section_size": section_results.count(),
                "attendance_percent": (
                    str(result.attendance_percent)
                    if feature_on("attendance", school) and result.attendance_percent is not None
                    else None
                ),
                "remark": result.class_teacher_remark,
                "status": result.status,
                "withheld_reason": result.withheld_reason,
                "published_at": result.published_at,
                "grade_scale": [
                    {"grade": b.grade, "min": str(b.min_percent), "max": str(b.max_percent)}
                    for b in scale.bands.order_by("-min_percent")
                ],
            }
        )


class PtmSheetView(APIView):
    """One row per student for the parent-teacher meeting."""

    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        section = _section_for(request)
        if section is None:
            return Response({"detail": "Choose a section."}, status=400)
        _require_own_section(request, section)
        enrolments = list(
            Enrolment.objects.filter(
                school=school,
                section=section,
                academic_year=term.exam_scheme.academic_year,
                status=Enrolment.Status.ACTIVE,
            )
            .select_related("student")
            .order_by("roll_number")
        )
        attendance = services.attendance_percent_by_enrolment(school, [e.id for e in enrolments])
        results = {
            r.enrolment_id: r for r in TermResult.objects.filter(school=school, term=term, enrolment__in=enrolments)
        }
        minimum = school.minimum_attendance_percent
        rows = []
        for e in enrolments:
            present, working, percent = attendance.get(e.id, (None, None, None))
            r = results.get(e.id)
            rows.append(
                {
                    "roll_number": e.roll_number,
                    "student": e.student.full_name,
                    "guardian_name": e.student.guardian_name,
                    "guardian_phone": e.student.guardian_phone,
                    "days_present": present,
                    "working_days": working,
                    "attendance_percent": str(percent) if percent is not None else None,
                    "low_attendance": percent is not None and percent < minimum,
                    "result_percent": str(r.percent) if r else None,
                    "grade": r.grade if r else None,
                    "outcome": r.outcome if r else None,
                    "subjects_failed": r.subjects_failed if r else None,
                }
            )
        return Response(
            {
                "school": school.name,
                "section": str(section),
                "class_teacher": section.class_teacher.get_full_name() if section.class_teacher else None,
                "term": term.name,
                "minimum_attendance_percent": str(minimum),
                "rows": rows,
            }
        )


class AdmitCardView(APIView):
    """Admit cards for a section: eligible students and the exam timetable."""

    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        section = _section_for(request)
        if section is None:
            return Response({"detail": "Choose a section."}, status=400)
        _require_own_section(request, section)
        exams = (
            Exam.objects.filter(school=school, component__term=term, section=section)
            .select_related("subject", "component")
            .order_by("held_on", "subject__display_order")
        )
        decisions = (
            {d.enrolment_id: d for d in ExamEligibility.objects.filter(school=school, term=term)}
            if feature_on("fees", school)
            else {}
        )
        cards, blocked = [], []
        for e in (
            Enrolment.objects.filter(
                school=school,
                section=section,
                academic_year=term.exam_scheme.academic_year,
                status=Enrolment.Status.ACTIVE,
            )
            .select_related("student")
            .order_by("roll_number")
        ):
            d = decisions.get(e.id)
            row = {
                "roll_number": e.roll_number,
                "student": e.student.full_name,
                "admission_number": e.student.admission_number,
                "guardian_name": e.student.guardian_name,
                "date_of_birth": e.student.date_of_birth,
            }
            if d is not None and not d.may_sit_exam:
                blocked.append({**row, "reason": d.reason})
            else:
                cards.append({**row, "eligibility_computed": d is not None})
        return Response(
            {
                "school": school.name,
                "board": school.get_board_display(),
                "section": str(section),
                "term": term.name,
                "academic_year": term.exam_scheme.academic_year.name,
                "timetable": [
                    {
                        "subject": x.subject.name,
                        "component": x.component.name,
                        "max_marks": str(x.component.max_marks),
                        "held_on": x.held_on,
                    }
                    for x in exams
                ],
                "cards": cards,
                "blocked": blocked,
            }
        )


class DashboardView(APIView):
    """The whole pipeline at a glance for one term."""

    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        year = term.exam_scheme.academic_year
        # A class teacher's dashboard is their own class; everyone else sees the whole school.
        own = own_class_only(school, request.user)
        enrolments = scheme_enrolments(school, term)
        if own is not None:
            enrolments = enrolments.filter(section_id__in=own)
        enrolment_ids = list(enrolments.values_list("id", flat=True))

        due = FeeDemand.objects.filter(school=school, enrolment_id__in=enrolment_ids).aggregate(
            total=Sum("amount_due")
        )["total"] or Decimal("0")
        paid = Payment.objects.filter(
            school=school, fee_demand__enrolment_id__in=enrolment_ids
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0")

        eligibility = ExamEligibility.objects.filter(school=school, term=term)
        exams = Exam.objects.filter(school=school, component__term=term).annotate(
            marks_count=Count("mark_entries")
        )
        findings = Discrepancy.objects.filter(school=school, term=term)
        term_results = TermResult.objects.filter(school=school, term=term)
        sections = Section.objects.filter(school=school, class_level__in=term.exam_scheme.class_levels.all())
        if own is not None:
            eligibility = eligibility.filter(enrolment__section_id__in=own)
            exams = exams.filter(section_id__in=own)
            findings = findings.filter(section_id__in=own)
            term_results = term_results.filter(enrolment__section_id__in=own)
            sections = sections.filter(pk__in=own)
        open_findings = findings.filter(status=Discrepancy.Status.OPEN)
        last_run = ValidationRun.objects.filter(school=school, term=term).order_by("-created_at").first()
        results = dict(
            term_results
            .values("status")
            .annotate(n=Count("id"))
            .values_list("status", "n")
        )

        config = load_settings(school)
        payload = {
                "term": {"id": term.pk, "name": term.name, "academic_year": year.name},
                "students": len(enrolment_ids),
                "sections": sections.count(),
                "fees": {
                    "due": str(due),
                    "collected": str(min(paid, due)),
                    "percent_collected": (
                        str((min(paid, due) / due * 100).quantize(Decimal("0.1"))) if due else "0"
                    ),
                },
                "eligibility": {
                    "computed": eligibility.count(),
                    "eligible": eligibility.filter(decision=ExamEligibility.Decision.ELIGIBLE).count(),
                    "blocked": eligibility.filter(
                        decision=ExamEligibility.Decision.BLOCKED, overridden_by__isnull=True
                    ).count(),
                    "withheld": eligibility.filter(
                        decision=ExamEligibility.Decision.RESULT_WITHHELD, overridden_by__isnull=True
                    ).count(),
                    "overridden": eligibility.filter(overridden_by__isnull=False).count(),
                },
                "exams": {
                    "total": exams.count(),
                    "uploaded": exams.filter(marks_count__gt=0).count(),
                },
                "validation": {
                    "last_run": last_run.created_at if last_run else None,
                    "open_blockers": open_findings.filter(severity=Severity.BLOCKER).count(),
                    "open_warnings": open_findings.filter(severity=Severity.WARNING).count(),
                    "open_info": open_findings.filter(severity=Severity.INFO).count(),
                    "closed": findings.filter(~Q(status=Discrepancy.Status.OPEN)).count(),
                },
                "results": {
                    "draft": results.get(TermResult.Status.DRAFT, 0),
                    "published": results.get(TermResult.Status.PUBLISHED, 0),
                    "withheld": results.get(TermResult.Status.WITHHELD, 0),
                },
                "charts": self._charts(school, term, open_findings, own),
        }
        if not config["feature.fees"]:
            payload["fees"] = payload["eligibility"] = None
        return Response(payload)

    @staticmethod
    def _charts(school, term, open_findings, own=None):
        """Aggregates for the dashboard charts, from the latest computed results."""
        scheme = term.exam_scheme
        computed = TermResult.objects.filter(school=school, term=term).exclude(
            outcome=TermResult.Outcome.INCOMPLETE
        )
        annual = AnnualResult.objects.filter(school=school, exam_scheme=scheme)
        if own is not None:
            computed = computed.filter(enrolment__section_id__in=own)
            annual = annual.filter(enrolment__section_id__in=own)
        grade_counts = dict(computed.values("grade").annotate(n=Count("id")).values_list("grade", "n"))
        grades = [
            {"grade": band.grade, "count": grade_counts.get(band.grade, 0)}
            for band in scheme.grade_scale.bands.order_by("-min_percent")
        ]
        class_averages = [
            {"class_number": row["enrolment__section__class_level__number"], "average": str(row["avg"].quantize(Decimal("0.1")))}
            for row in computed.values("enrolment__section__class_level__number")
            .annotate(avg=Avg("percent"))
            .order_by("enrolment__section__class_level__number")
        ]

        by_rule = [
            {
                "code": row["rule_code"],
                "title": REGISTRY[row["rule_code"]].title if row["rule_code"] in REGISTRY else row["rule_code"],
                "severity": row["severity"],
                "count": row["n"],
            }
            for row in open_findings.values("rule_code", "severity").annotate(n=Count("id")).order_by("-n", "rule_code")
        ]
        promotion = dict(
            annual
            .values("promotion")
            .annotate(n=Count("id"))
            .values_list("promotion", "n")
        )
        return {
            "grades": grades,
            "class_averages": class_averages,
            "findings_by_rule": by_rule,
            "promotion": promotion,
        }


# --- Annual results -----------------------------------------------------------


class AnnualComputeView(APIView):
    permission_classes = [CanConfigureSchool]

    def post(self, request):
        scheme = resolve_term(request).exam_scheme
        try:
            count = services.compute_annual_results(school_of(request), scheme)
        except services.PublishBlocked as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response({"computed": count})


class AnnualPublishView(APIView):
    permission_classes = [CanOverride]

    def post(self, request):
        scheme = resolve_term(request).exam_scheme
        try:
            count = services.publish_annual_results(school_of(request), scheme, request.user)
        except services.PublishBlocked as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response({"published": count})


class AnnualListView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        scheme = resolve_term(request).exam_scheme
        all_results = _own_results_only(request, AnnualResult.objects.filter(school=school, exam_scheme=scheme))
        results = all_results.select_related(
            "enrolment__student", "enrolment__section__class_level"
        ).order_by(
            "enrolment__section__class_level__number",
            "enrolment__section__name",
            "enrolment__roll_number",
        )
        section = _section_for(request)
        if section:
            results = results.filter(enrolment__section=section)
        promotion = request.query_params.get("promotion")
        if promotion:
            results = results.filter(promotion=promotion)

        attendance_on = feature_on("attendance", school)

        def grouped(field):
            return dict(all_results.values(field).annotate(n=Count("id")).values_list(field, "n"))

        return Response(
            {
                "scheme": {"id": scheme.pk, "name": scheme.name},
                "rules": {
                    "no_detention_up_to_class": school.no_detention_up_to_class,
                    "compartment_max_subjects": school.compartment_max_subjects,
                    "passing_percent": str(scheme.passing_percent),
                },
                "terms": [
                    {"id": t.pk, "name": t.name, "weight_percent": str(t.weight_percent)}
                    for t in scheme.terms.order_by("sequence")
                ],
                "counts": {"status": grouped("status"), "promotion": grouped("promotion")},
                "results": [
                    {
                        "id": r.pk,
                        "student": r.enrolment.student.full_name,
                        "admission_number": r.enrolment.student.admission_number,
                        "section": str(r.enrolment.section),
                        "roll_number": r.enrolment.roll_number,
                        "percent": str(r.percent),
                        "grade": r.grade,
                        "subjects_failed": r.subjects_failed,
                        "promotion": r.promotion,
                        "promotion_label": r.get_promotion_display(),
                        "promotion_note": r.promotion_note,
                        "attendance_percent": (
                            str(r.attendance_percent) if attendance_on and r.attendance_percent is not None else None
                        ),
                        "status": r.status,
                        "withheld_reason": r.withheld_reason,
                    }
                    for r in results
                ],
            }
        )


class AnnualReportCardView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request, pk):
        school = school_of(request)
        result = get_object_or_404(
            _own_results_only(
                request,
                AnnualResult.objects.select_related(
                    "enrolment__student",
                    "enrolment__section__class_level",
                    "enrolment__section__class_teacher",
                    "exam_scheme__grade_scale",
                    "academic_year",
                ),
            ),
            pk=pk,
            school=school,
        )
        return self.build(school, result)

    @staticmethod
    def build(school, result):
        """The annual report card as a response. Shared with the parent portal."""
        enrolment = result.enrolment
        terms = list(result.exam_scheme.terms.order_by("sequence"))
        ranked = AnnualResult.objects.filter(
            school=school, exam_scheme=result.exam_scheme, enrolment__section=enrolment.section
        ).exclude(status=AnnualResult.Status.WITHHELD)
        return Response(
            {
                "school": {
                    "name": school.name,
                    "address": school.address,
                    "city": school.city,
                    "state": school.state,
                    "board": school.get_board_display(),
                    "contact_phone": school.contact_phone,
                    "contact_email": school.contact_email,
                },
                "academic_year": result.academic_year.name,
                "terms": [
                    {"id": t.pk, "name": t.name, "weight_percent": str(t.weight_percent)}
                    for t in terms
                ],
                "student": {
                    "name": enrolment.student.full_name,
                    "admission_number": enrolment.student.admission_number,
                    "date_of_birth": enrolment.student.date_of_birth,
                    "guardian_name": enrolment.student.guardian_name,
                    "section": str(enrolment.section),
                    "roll_number": enrolment.roll_number,
                },
                "class_teacher": (
                    enrolment.section.class_teacher.get_full_name()
                    if enrolment.section.class_teacher
                    else None
                ),
                "subjects": [
                    {
                        "subject": s.subject.name,
                        "term_percents": [s.term_percents.get(str(t.pk)) for t in terms],
                        "percent": str(s.percent),
                        "grade": s.grade,
                        "is_pass": s.is_pass,
                    }
                    for s in result.subject_results.select_related("subject")
                ],
                "percent": str(result.percent),
                "grade": result.grade,
                "subjects_failed": result.subjects_failed,
                "promotion": result.promotion,
                "promotion_label": result.get_promotion_display(),
                "promotion_note": result.promotion_note,
                "rank_in_section": (
                    ranked.filter(percent__gt=result.percent).count() + 1
                    if result.status != AnnualResult.Status.WITHHELD
                    else None
                ),
                "section_size": ranked.count(),
                "attendance_percent": (
                    str(result.attendance_percent)
                    if feature_on("attendance", school) and result.attendance_percent is not None
                    else None
                ),
                "passing_percent": str(result.exam_scheme.passing_percent),
                "status": result.status,
                "withheld_reason": result.withheld_reason,
                "published_at": result.published_at,
                "grade_scale": [
                    {"grade": b.grade, "min": str(b.min_percent), "max": str(b.max_percent)}
                    for b in result.exam_scheme.grade_scale.bands.order_by("-min_percent")
                ],
            }
        )
