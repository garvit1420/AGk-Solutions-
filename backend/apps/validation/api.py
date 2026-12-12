import json
from collections import Counter

from django.conf import settings
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.api import resolve_term
from apps.accounts.constants import CONFIGURATION_ROLES
from apps.api.pagination import DefaultPagination
from apps.api.permissions import CanResolveDiscrepancies, IsSchoolStaff
from apps.audit.models import AuditLog
from apps.core.settings_registry import load_settings
from apps.core.tenancy import school_of
from apps.schools.visibility import own_class_only

from .engine import run_validation
from .models import Discrepancy, Severity, ValidationRun
from .rules import REGISTRY, enabled_rules


def demo_manifest_path(school, term):
    return settings.MEDIA_ROOT / "demo" / f"planted-{school.code}-term{term.pk}.json"


def _run_payload(run):
    if run is None:
        return None
    return {
        "id": run.pk,
        "started_at": run.created_at,
        "finished_at": run.finished_at,
        "triggered_by": run.triggered_by.get_full_name() if run.triggered_by else None,
        "rules_executed": run.rules_executed,
        "records_checked": run.records_checked,
        "blocker_count": run.blocker_count,
        "warning_count": run.warning_count,
        "info_count": run.info_count,
    }


class RuleListView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request):
        return Response(
            [
                {"code": r.code, "title": r.title, "severity": r.severity, "category": r.category}
                for r in enabled_rules(load_settings(school_of(request)))
            ]
        )


class RunValidationView(APIView):
    permission_classes = [CanResolveDiscrepancies]

    def post(self, request):
        term = resolve_term(request)
        run = run_validation(school_of(request), term, request.user)
        return Response(_run_payload(run))


class ValidationSummaryView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        last_run = (
            ValidationRun.objects.filter(school=school, term=term)
            .select_related("triggered_by")
            .order_by("-created_at")
            .first()
        )
        scope = Discrepancy.objects.filter(school=school, term=term)
        own = own_class_only(school, request.user)
        if own is not None:
            scope = scope.filter(section_id__in=own)
        rows = (
            scope
            .values("rule_code", "severity", "status")
            .annotate(n=Count("id"))
        )
        by_status = Counter()
        open_by_severity = Counter()
        by_rule = {}
        for row in rows:
            by_status[row["status"]] += row["n"]
            info = REGISTRY.get(row["rule_code"])
            entry = by_rule.setdefault(
                row["rule_code"],
                {
                    "code": row["rule_code"],
                    "title": info.title if info else row["rule_code"],
                    "category": info.category if info else "",
                    "severity": row["severity"],
                    "open": 0,
                    "closed": 0,
                },
            )
            if row["status"] == Discrepancy.Status.OPEN:
                entry["open"] += row["n"]
                open_by_severity[row["severity"]] += row["n"]
            else:
                entry["closed"] += row["n"]

        return Response(
            {
                "term": term.pk,
                "last_run": _run_payload(last_run),
                "open": {
                    "blocker": open_by_severity[Severity.BLOCKER],
                    "warning": open_by_severity[Severity.WARNING],
                    "info": open_by_severity[Severity.INFO],
                },
                "by_status": dict(by_status),
                "by_rule": sorted(by_rule.values(), key=lambda r: r["code"]),
                "ready_to_publish": last_run is not None
                and open_by_severity[Severity.BLOCKER] == 0,
            }
        )


class DiscrepancyListView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        qs = (
            Discrepancy.objects.filter(school=school, term=term)
            .select_related(
                "enrolment__student",
                "section__class_level",
                "exam__subject",
                "exam__component",
                "responsible_teacher",
                "resolved_by",
            )
            .order_by("status", "rule_code", "section__class_level__number", "section__name", "id")
        )
        own = own_class_only(school, request.user)
        if own is not None:
            qs = qs.filter(section_id__in=own)
        params = request.query_params
        for param, field in (
            ("severity", "severity"),
            ("status", "status"),
            ("rule", "rule_code"),
            ("section", "section_id"),
        ):
            value = params.get(param)
            if value:
                qs = qs.filter(**{field: value})
        if params.get("mine") == "1":
            qs = qs.filter(responsible_teacher=request.user)

        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([self._row(d) for d in page])

    @staticmethod
    def _row(d):
        info = REGISTRY.get(d.rule_code)
        return {
            "id": d.pk,
            "rule_code": d.rule_code,
            "rule_title": info.title if info else d.rule_code,
            "severity": d.severity,
            "status": d.status,
            "status_label": d.get_status_display(),
            "message": d.message,
            "details": d.details,
            "section": str(d.section) if d.section else None,
            "student": d.enrolment.student.full_name if d.enrolment else None,
            "enrolment_id": d.enrolment_id,
            "exam_id": d.exam_id,
            "exam": (
                f"{d.exam.subject.name} {d.exam.component.name}" if d.exam else None
            ),
            "responsible_teacher": (
                d.responsible_teacher.get_full_name() if d.responsible_teacher else None
            ),
            "resolution_note": d.resolution_note,
            "resolved_by": d.resolved_by.get_full_name() if d.resolved_by else None,
            "resolved_at": d.resolved_at,
        }


class CloseDiscrepancySerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["acknowledge", "dismiss", "resolve"])
    note = serializers.CharField(min_length=5, max_length=1000, trim_whitespace=True)


class CloseDiscrepancyView(APIView):
    """Closes a finding with a written reason.

    * acknowledge - a warning or info item has been seen and accepted
    * dismiss     - not an error (blockers: admin or principal only)
    * resolve     - the underlying data was corrected; re-running validation
                    will reopen it if the problem is in fact still there
    """

    permission_classes = [CanResolveDiscrepancies]

    def post(self, request, pk):
        school = school_of(request)
        findings = Discrepancy.objects.filter(school=school)
        own = own_class_only(school, request.user)
        if own is not None:
            findings = findings.filter(section_id__in=own)
        discrepancy = get_object_or_404(findings, pk=pk)
        serializer = CloseDiscrepancySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = serializer.validated_data["action"]
        note = serializer.validated_data["note"]

        if discrepancy.status != Discrepancy.Status.OPEN:
            return Response({"detail": "This finding is already closed."}, status=409)
        if action == "acknowledge" and discrepancy.severity == Severity.BLOCKER:
            return Response(
                {"detail": "Blockers cannot be acknowledged. Fix the data, or dismiss it as not an error."},
                status=400,
            )
        if (
            action == "dismiss"
            and discrepancy.severity == Severity.BLOCKER
            and request.user.role not in CONFIGURATION_ROLES
        ):
            raise PermissionDenied("Only an admin or the principal can dismiss a blocker.")

        status_for = {
            "acknowledge": Discrepancy.Status.ACKNOWLEDGED,
            "dismiss": Discrepancy.Status.DISMISSED,
            "resolve": Discrepancy.Status.RESOLVED,
        }
        discrepancy.status = status_for[action]
        discrepancy.resolution_note = note
        discrepancy.resolved_by = request.user
        discrepancy.resolved_at = timezone.now()
        discrepancy.save(
            update_fields=["status", "resolution_note", "resolved_by", "resolved_at", "updated_at"]
        )
        AuditLog.objects.create(
            school=discrepancy.school,
            actor=request.user,
            action=AuditLog.Action.DISCREPANCY_RESOLVED,
            summary=f"{action.title()}: {discrepancy.rule_code} {discrepancy.message[:200]}",
            target_model="validation.Discrepancy",
            target_id=str(discrepancy.pk),
            after={"status": discrepancy.status, "note": note},
        )
        return Response(DiscrepancyListView._row(discrepancy))


class DemoCheckView(APIView):
    """Compares errors planted by the demo seed with what the engine found."""

    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        path = demo_manifest_path(school, term)
        if not path.is_file():
            return Response({"available": False})
        planted = json.loads(path.read_text(encoding="utf-8"))
        planted_fps = {p["fingerprint"]: p for p in planted}
        found_fps = set(
            Discrepancy.objects.filter(school=school, term=term).values_list("fingerprint", flat=True)
        )
        if not ValidationRun.objects.filter(school=school, term=term).exists():
            return Response({"available": True, "validated": False, "planted": len(planted_fps)})

        per_rule = {}
        for fp, p in planted_fps.items():
            row = per_rule.setdefault(
                p["rule"], {"rule": p["rule"], "title": REGISTRY[p["rule"]].title, "planted": 0, "found": 0}
            )
            row["planted"] += 1
            row["found"] += fp in found_fps
        missed = [p for fp, p in planted_fps.items() if fp not in found_fps]
        return Response(
            {
                "available": True,
                "validated": True,
                "planted": len(planted_fps),
                "found": len(planted_fps) - len(missed),
                "extra": len(found_fps - planted_fps.keys()),
                "per_rule": sorted(per_rule.values(), key=lambda r: r["rule"]),
                "missed": missed,
            }
        )
