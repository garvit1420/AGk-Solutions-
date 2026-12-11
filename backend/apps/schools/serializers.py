from rest_framework import serializers

from apps.api.serializers import TenantScopedSerializer

from .models import AcademicYear, ClassLevel, Enrolment, Section, Student
from .visibility import is_teacher


class AcademicYearSerializer(TenantScopedSerializer):
    class Meta:
        model = AcademicYear
        fields = ["id", "name", "start_date", "end_date", "is_current"]


class ClassLevelSerializer(TenantScopedSerializer):
    section_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ClassLevel
        fields = ["id", "number", "name", "section_count"]


class SectionSerializer(TenantScopedSerializer):
    class_name = serializers.CharField(source="class_level.name", read_only=True)
    class_number = serializers.IntegerField(source="class_level.number", read_only=True)
    class_teacher_name = serializers.SerializerMethodField()
    student_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Section
        fields = [
            "id",
            "name",
            "class_level",
            "class_name",
            "class_number",
            "class_teacher",
            "class_teacher_name",
            "room_number",
            "student_count",
        ]

    def get_class_teacher_name(self, obj):
        return obj.class_teacher.get_full_name() if obj.class_teacher else None


class StudentSerializer(TenantScopedSerializer):
    full_name = serializers.CharField(read_only=True)
    # This year's class and roll number. Filled in by the student list only.
    roll_number = serializers.IntegerField(read_only=True)
    section = serializers.IntegerField(read_only=True)

    class Meta:
        model = Student
        fields = [
            "id",
            "admission_number",
            "first_name",
            "last_name",
            "full_name",
            "date_of_birth",
            "gender",
            "guardian_name",
            "guardian_phone",
            "guardian_email",
            "is_active",
            "roll_number",
            "section",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request is not None and is_teacher(request.user):
            # Teachers see who the guardian is, never how to reach them from this list.
            data.pop("guardian_phone", None)
            data.pop("guardian_email", None)
        return data


class EnrolmentSerializer(TenantScopedSerializer):
    student_name = serializers.CharField(source="student.full_name", read_only=True)
    admission_number = serializers.CharField(source="student.admission_number", read_only=True)
    section_name = serializers.StringRelatedField(source="section", read_only=True)

    class Meta:
        model = Enrolment
        fields = [
            "id",
            "student",
            "student_name",
            "admission_number",
            "academic_year",
            "section",
            "section_name",
            "roll_number",
            "status",
        ]
