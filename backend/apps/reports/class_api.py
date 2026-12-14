"""The class teacher's view of their own class.

A class teacher sees every subject's marks for their section side by side,
turns them into draft report cards, and writes the remark for each child.
Publishing stays with the principal, and published results never change.
"""

from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.api import resolve_term
from apps.academics.teaching import subjects_of_section
from apps.academics.models import Subject, TeacherAssignment
from apps.api.permissions import CanManageClass
from apps.audit.models import AuditLog
from apps.core.tenancy import school_of
from apps.exams.models import DailyAttendance, Exam, MarkEntry
from apps.fees.services import scheme_enrolments
from apps.schools.models import Enrolment, Section

from . import services
from .models import TermResult
from .services import compute

MAX_REMARK_LENGTH = 300


def _visible_sections(request):
    sections = Section.objects.filter(school=school_of(request)).select_related("class_level")
    term = request.query_params.get("term", "")
    if term.isdigit():
        sections = sections.filter(pk__in=Exam.objects.filter(component__term_id=term).values("section_id"))
    return sections.order_by("class_level__number", "name")


def _section_for(request, raw):
    """The section named by ``raw``, or the first one when omitted."""
    sections = _visible_sections(request)
    if raw in (None, ""):
        section = sections.first()
    else:
        try:
            section = sections.filter(pk=int(raw)).first()
        except (TypeError, ValueError):
            section = None
    if section is None:
        raise PermissionDenied("That section does not exist.")
    return section


class ClassSheetView(APIView):
    """Every student of the section against every subject, for one term."""

    permission_classes = [CanManageClass]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        section = _section_for(request, request.query_params.get("section"))
        scheme = term.exam_scheme

        components = [c for c in term.components.all() if c.counts_toward_total]
        per_subject_max = sum((c.max_marks for c in components), Decimal("0"))
        in_scheme = section.class_level_id in {level.id for level in scheme.class_levels.all()}
        subjects = (
            list(
                Subject.objects.filter(
                    school=school,
                    class_level=section.class_level,
                    kind=Subject.Kind.SCHOLASTIC,
                    is_active=True,
                ).order_by("display_order", "name")
            )
            if in_scheme
            else []
        )
        subjects = subjects_of_section(school, section, subjects)
        enrolments = [e for e in scheme_enrolments(school, term) if e.section_id == section.id]
        enrolments.sort(key=lambda e: e.roll_number)
        attendance_map = services.attendance_percent_by_enrolment(school, [e.id for e in enrolments])

        exam_of = {
            (e.subject_id, e.component_id): e.id
            for e in Exam.objects.filter(
                school=school, academic_year=scheme.academic_year, section=section, component__in=components
            )
        }
        marks = {
            (m.exam_id, m.enrolment_id): m
            for m in MarkEntry.objects.filter(school=school, exam_id__in=exam_of.values())
        }
        teachers = {
            a.subject_id: (a.teacher.get_full_name() or a.teacher.username)
            for a in TeacherAssignment.objects.filter(
                school=school, academic_year=scheme.academic_year, section=section
            ).select_related("teacher")
        }
        results = {
            r.enrolment_id: r
            for r in TermResult.objects.filter(school=school, term=term, enrolment__in=enrolments)
        }

        entered_by_subject = defaultdict(int)
        students = []
        for enrolment in enrolments:
            cells, total = {}, Decimal("0")
            for subject in subjects:
                obtained, entered, absent = Decimal("0"), 0, 0
                for component in components:
                    exam_id = exam_of.get((subject.id, component.id))
                    mark = marks.get((exam_id, enrolment.id)) if exam_id else None
                    if mark is None:
                        continue
                    entered += 1
                    if mark.is_absent or mark.marks_obtained is None:
                        absent += 1
                    else:
                        obtained += mark.marks_obtained
                if entered == len(components) and components:
                    entered_by_subject[subject.id] += 1
                total += obtained
                cells[str(subject.id)] = {
                    "obtained": str(obtained) if entered else None,
                    "complete": bool(components) and entered == len(components),
                    "absent": entered > 0 and absent == entered,
                }
            result = results.get(enrolment.id)
            att = attendance_map.get(enrolment.id)
            students.append(
                {
                    "enrolment_id": enrolment.id,
                    "roll_number": enrolment.roll_number,
                    "name": enrolment.student.full_name,
                    "admission_number": enrolment.student.admission_number,
                    "attendance_percent": str(att[2]) if att else None,
                    "days_present": att[0] if att else None,
                    "working_days": att[1] if att else None,
                    "cells": cells,
                    "result": (
                        {
                            "id": result.id,
                            "status": result.status,
                            "total_obtained": str(result.total_obtained),
                            "total_max": str(result.total_max),
                            "percent": str(result.percent),
                            "grade": result.grade,
                            "outcome": result.outcome,
                            "remark": result.class_teacher_remark,
                            "withheld_reason": result.withheld_reason,
                        }
                        if result
                        else None
                    ),
                }
            )

        return Response(
            {
                "term": {"id": term.id, "name": term.name},
                "section": {"id": section.id, "label": str(section)},
                "sections": [{"id": s.id, "label": str(s)} for s in _visible_sections(request)],
                "in_scheme": in_scheme,
                "subject_max": str(per_subject_max),
                "subjects": [
                    {
                        "id": s.id,
                        "name": s.name,
                        "teacher": teachers.get(s.id),
                        "students_complete": entered_by_subject[s.id],
                        "students_total": len(enrolments),
                    }
                    for s in subjects
                ],
                "students": students,
                "results_made": sum(1 for s in students if s["result"]),
            }
        )


class ClassComputeSerializer(serializers.Serializer):
    section = serializers.IntegerField(min_value=1)


class ClassComputeView(APIView):
    """Builds draft report cards for this one section from the marks entered so far."""

    permission_classes = [CanManageClass]

    def post(self, request):
        data = ClassComputeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        section = _section_for(request, data.validated_data["section"])
        term = resolve_term(request)
        school = school_of(request)
        if not compute.is_college_term(school):
            count = services.compute_results(school, term, section=section)
        elif TermResult.objects.filter(
            school=school, term=term, enrolment__section=section, status=TermResult.Status.PUBLISHED
        ).exists():
            # The college computation rewrites whatever it is given, and what
            # students have already received must not move.
            return Response({"detail": "These results are published and cannot be remade."}, status=409)
        else:
            count = compute.compute_results(term.pk, user=request.user, section_id=section.pk)
        return Response({"computed": count, "section": str(section)})


class RemarkSerializer(serializers.Serializer):
    remark = serializers.CharField(max_length=MAX_REMARK_LENGTH, allow_blank=True, trim_whitespace=True)


class ClassRemarkView(APIView):
    """The class teacher's remark on one child's report card."""

    permission_classes = [CanManageClass]

    def post(self, request, pk):
        data = RemarkSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        school = school_of(request)
        result = get_object_or_404(
            TermResult.objects.select_related("enrolment__student", "enrolment__section"), pk=pk, school=school
        )
        # 403 for a section that is not theirs, before saying anything about the result.
        _section_for(request, result.enrolment.section_id)
        if result.status == TermResult.Status.PUBLISHED:
            return Response(
                {"detail": "This grade card is published, so its remark can no longer change."}, status=409
            )
        remark = data.validated_data["remark"]
        with transaction.atomic():
            before = result.class_teacher_remark
            result.class_teacher_remark = remark
            result.save(update_fields=["class_teacher_remark", "updated_at"])
            AuditLog.objects.create(
                school=school,
                actor=request.user,
                action=AuditLog.Action.REMARK_CHANGED,
                summary=f"Remark on {result.enrolment.student.full_name}'s grade card changed",
                target_model="reports.TermResult",
                target_id=str(result.pk),
                before={"remark": before},
                after={"remark": remark},
            )
        return Response({"id": result.pk, "remark": remark})


class AttendanceSerializer(serializers.Serializer):
    month = serializers.IntegerField(min_value=1, max_value=12)
    year = serializers.IntegerField(min_value=2000, max_value=2100)
    working_days = serializers.IntegerField(min_value=1, max_value=31)
    days_present = serializers.IntegerField(min_value=0, max_value=31)

    def validate(self, attrs):
        if attrs["days_present"] > attrs["working_days"]:
            raise serializers.ValidationError({"days_present": "Days present cannot exceed working days."})
        return attrs


class ClassAttendanceView(APIView):
    """Record or update monthly daily attendance for one student."""

    permission_classes = [CanManageClass]

    def post(self, request, pk):
        data = AttendanceSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        school = school_of(request)
        enrolment = get_object_or_404(Enrolment, pk=pk, school=school)
        _section_for(request, enrolment.section_id)
        DailyAttendance.objects.update_or_create(
            school=school,
            enrolment=enrolment,
            month=data.validated_data["month"],
            year=data.validated_data["year"],
            defaults={
                "working_days": data.validated_data["working_days"],
                "days_present": data.validated_data["days_present"],
            },
        )
        att = services.attendance_percent_by_enrolment(school, [enrolment.id]).get(enrolment.id)
        return Response(
            {
                "enrolment_id": enrolment.id,
                "days_present": att[0] if att else None,
                "working_days": att[1] if att else None,
                "attendance_percent": str(att[2]) if att else None,
            }
        )
