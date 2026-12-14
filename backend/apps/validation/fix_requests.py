"""Asking teachers to fix their blockers, and hearing back from them."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.api import resolve_term
from apps.accounts.permissions import IsTeacher, can_mark_paper
from apps.api.permissions import CanResolveDiscrepancies
from apps.audit.models import AuditLog
from apps.core.tenancy import school_of
from apps.exams.models import Exam

from .api import _narrow
from .engine import run_validation
from .models import Discrepancy, FixRequest, Severity


def _open_blockers(school, term):
    return Discrepancy.objects.filter(
        school=school, term=term, status=Discrepancy.Status.OPEN, severity=Severity.BLOCKER
    )


def _log(user, fr, summary):
    AuditLog.objects.create(
        school=fr.school,
        actor=user,
        action=AuditLog.Action.FIX_REQUEST,
        summary=summary[:300],
        target_model="validation.FixRequest",
        target_id=str(fr.pk),
    )


def _row(fr):
    return {
        "id": fr.pk,
        "term_id": fr.term_id,
        "term": fr.term.name,
        "teacher_id": fr.teacher_id,
        "teacher": fr.teacher.get_full_name() or fr.teacher.username,
        "note": fr.note,
        "sent_at": fr.sent_at,
        "asked": fr.asked,
        "remaining": fr.remaining,
        "fixed": max(fr.asked - fr.remaining, 0),
        "responded_at": fr.responded_at,
        "unseen": fr.responded_at is not None and fr.principal_seen_at is None,
    }


class SendSerializer(serializers.Serializer):
    teacher = serializers.IntegerField()
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class FixRequestView(APIView):
    """Blockers grouped by the teacher who has to act, and the button to tell them."""

    permission_classes = [CanResolveDiscrepancies]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        counts = dict(
            _narrow(_open_blockers(school, term), request)
            .values("responsible_teacher_id")
            .annotate(n=Count("id"))
            .values_list("responsible_teacher_id", "n")
        )
        sent = {
            fr.teacher_id: fr
            for fr in FixRequest.objects.filter(school=school, term=term).select_related("term", "teacher")
        }
        users = get_user_model().objects.in_bulk([pk for pk in counts if pk])
        rows = [
            {
                "teacher_id": pk,
                "teacher": (users[pk].get_full_name() or users[pk].username) if pk else "Unassigned",
                "open": n,
                "request": _row(sent[pk]) if pk in sent else None,
            }
            for pk, n in counts.items()
        ]
        rows.sort(key=lambda r: (r["teacher_id"] is None, -r["open"], r["teacher"]))
        return Response({"results": rows})

    def post(self, request):
        school = school_of(request)
        term = resolve_term(request)
        serializer = SendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        teacher = get_object_or_404(
            get_user_model(), pk=serializer.validated_data["teacher"], school=school
        )
        # Everything they owe in the term, whatever the page is filtered to.
        count = _open_blockers(school, term).filter(responsible_teacher=teacher).count()
        if not count:
            return Response({"detail": "This teacher has no open blockers."}, status=400)
        fr, _ = FixRequest.objects.update_or_create(
            school=school,
            term=term,
            teacher=teacher,
            defaults={
                "sent_by": request.user,
                "sent_at": timezone.now(),
                "note": serializer.validated_data["note"],
                "asked": count,
                "remaining": count,
                "responded_at": None,
                "principal_seen_at": None,
            },
        )
        name = teacher.get_full_name() or teacher.username
        _log(request.user, fr, f"Asked {name} to fix {count} blockers in {term.name}")
        return Response(_row(fr))


class FixUpdatesView(APIView):
    """What teachers have answered; POST marks the answers as read."""

    permission_classes = [CanResolveDiscrepancies]

    def get(self, request):
        answered = (
            FixRequest.objects.filter(school=school_of(request), responded_at__isnull=False)
            .select_related("term", "teacher")
            .order_by("-responded_at")
        )
        return Response(
            {
                "unseen": answered.filter(principal_seen_at__isnull=True).count(),
                "results": [_row(fr) for fr in answered[:10]],
            }
        )

    def post(self, request):
        FixRequest.objects.filter(
            school=school_of(request), responded_at__isnull=False, principal_seen_at__isnull=True
        ).update(principal_seen_at=timezone.now())
        return Response({"unseen": 0})


class MyFixRequestsView(APIView):
    """A teacher's requests, each with the blockers still to be fixed."""

    permission_classes = [IsTeacher]

    def get(self, request):
        school = school_of(request)
        results = []
        for fr in FixRequest.objects.filter(school=school, teacher=request.user).select_related("term", "teacher"):
            items = []
            if fr.remaining:
                findings = (
                    _open_blockers(school, fr.term)
                    .filter(responsible_teacher=request.user)
                    .select_related("exam")
                    .order_by("rule_code", "message")
                )
                items = [
                    {
                        "id": d.pk,
                        "rule_code": d.rule_code,
                        "message": d.message,
                        "exam_id": d.exam_id,
                        "can_remove": d.rule_code == "R04"
                        and d.mark_entry_id is not None
                        and d.exam is not None
                        and d.exam.status != Exam.Status.PUBLISHED,
                    }
                    for d in findings
                ]
            results.append({**_row(fr), "items": items})
        return Response({"open": sum(len(r["items"]) for r in results), "results": results})


class CheckFixView(APIView):
    """Re-checks the term and, if anything got fixed, tells the principal."""

    permission_classes = [IsTeacher]

    def post(self, request, pk):
        school = school_of(request)
        fr = get_object_or_404(
            FixRequest.objects.select_related("term", "teacher"), pk=pk, school=school, teacher=request.user
        )
        run_validation(school, fr.term, request.user)
        remaining = _open_blockers(school, fr.term).filter(responsible_teacher=request.user).count()
        progressed = remaining < fr.remaining
        if progressed:
            fr.remaining = remaining
            fr.responded_at = timezone.now()
            fr.principal_seen_at = None
            fr.save(update_fields=["remaining", "responded_at", "principal_seen_at", "updated_at"])
            _log(request.user, fr, f"Fixed blockers in {fr.term.name}: {remaining} of {fr.asked} left")
        return Response({"remaining": remaining, "notified": progressed})


class RemoveWrongEntryView(APIView):
    """Deletes a mark recorded for a student who is not in the paper's section."""

    permission_classes = [IsTeacher]

    @transaction.atomic
    def post(self, request, pk):
        school = school_of(request)
        finding = get_object_or_404(
            Discrepancy.objects.select_related("exam__section", "exam__subject", "mark_entry__enrolment"),
            pk=pk,
            school=school,
            rule_code="R04",
            status=Discrepancy.Status.OPEN,
            responsible_teacher=request.user,
        )
        exam, mark = finding.exam, finding.mark_entry
        if exam is None or mark is None or not can_mark_paper(request.user, exam):
            return Response({"detail": "This entry cannot be removed here."}, status=409)
        if exam.status == Exam.Status.PUBLISHED:
            return Response({"detail": "Marks for this paper are locked."}, status=409)
        # Never a mark that belongs: the finding may be older than the data.
        if mark.enrolment.section_id == exam.section_id and mark.enrolment.status == mark.enrolment.Status.ACTIVE:
            return Response({"detail": "This student is in the section. Run the check again."}, status=409)
        AuditLog.objects.create(
            school=school,
            actor=request.user,
            action=AuditLog.Action.MARKS_CHANGED,
            summary=f"Removed wrong-section mark: {finding.message}"[:300],
            target_model="exams.MarkEntry",
            target_id=str(mark.pk),
            before={"marks": str(mark.marks_obtained), "enrolment": mark.enrolment_id, "exam": exam.pk},
        )
        mark.delete()
        return Response({"removed": True})
