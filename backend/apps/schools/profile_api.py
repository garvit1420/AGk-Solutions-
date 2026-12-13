"""The student's profile, and the exam cell's photo upload."""

from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsStudent, IsTeacher
from apps.audit.models import AuditLog
from apps.core.tenancy import school_of

from . import photos
from .models import Enrolment, Student


def current_roll(student):
    return (
        Enrolment.objects.filter(school=student.school_id, student=student)
        .select_related("section")
        .order_by("-academic_year__start_date")
        .first()
    )


def profile_of(student, photo_url):
    enrolment = current_roll(student)
    return {
        "name": student.full_name,
        "roll_number": enrolment.roll_number if enrolment else None,
        "section": enrolment.section.name if enrolment else None,
        "enrollment_no": student.enrollment_no,
        "admission_number": student.admission_number,
        "department": student.department.name if student.department else None,
        "semester": student.semester,
        "photo_url": f"{photo_url}?v={student.photo.name[-12:-4]}" if student.photo else None,
    }


def photo_response(student):
    if not student.photo or not student.photo.storage.exists(student.photo.name):
        raise Http404("No photo.")
    response = FileResponse(student.photo.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=300"
    response["X-Content-Type-Options"] = "nosniff"
    return response


class MyProfileView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(profile_of(request.student, "/api/me/photo/"))


class MyPhotoView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return photo_response(request.student)


class _ExamCellView(APIView):
    permission_classes = [IsTeacher]

    def check_permissions(self, request):
        super().check_permissions(request)
        if not request.teacher.is_exam_cell:
            raise PermissionDenied("Only the exam cell can do this.")

    def student(self, request, pk):
        return get_object_or_404(
            Student.objects.select_related("department"), pk=pk, school=school_of(request)
        )


class ExamCellStudentsView(_ExamCellView):
    def get(self, request):
        term = request.query_params.get("q", "").strip()
        if len(term) < 2:
            return Response({"results": []})
        students = (
            Student.objects.filter(school=school_of(request), is_active=True)
            .filter(
                Q(first_name__icontains=term) | Q(last_name__icontains=term)
                | Q(enrollment_no__icontains=term) | Q(admission_number__icontains=term)
            )
            .select_related("department")[:20]
        )
        return Response(
            {
                "results": [
                    {"id": s.pk, **profile_of(s, f"/api/exam-cell/students/{s.pk}/photo/")} for s in students
                ]
            }
        )


class ExamCellPhotoView(_ExamCellView):
    parser_classes = [MultiPartParser]

    def get(self, request, pk):
        return photo_response(self.student(request, pk))

    def post(self, request, pk):
        student = self.student(request, pk)
        upload = request.FILES.get("photo")
        if upload is None:
            return Response({"photo": ["Attach a photo."]}, status=400)
        try:
            photos.save_photo(student, upload)
        except photos.BadPhoto as exc:
            return Response({"photo": [str(exc)]}, status=400)
        AuditLog.objects.create(
            school=student.school,
            actor=request.user,
            action=AuditLog.Action.SCHOOL_SETUP,
            summary=f"Photo updated for student {student.pk}",
            target_model="schools.Student",
            target_id=str(student.pk),
        )
        return Response(profile_of(student, f"/api/exam-cell/students/{student.pk}/photo/"))
