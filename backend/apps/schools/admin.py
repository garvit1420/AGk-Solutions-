from django.contrib import admin

from .models import AcademicYear, ClassLevel, Department, Enrolment, School, Section, Student, Teacher


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "board", "city", "fee_gate_enabled", "is_active"]
    list_filter = ["board", "is_active", "fee_gate_enabled"]
    search_fields = ["name", "code", "city"]
    prepopulated_fields = {"code": ("name",)}
    fieldsets = [
        (None, {"fields": ["name", "code", "board", "is_active"]}),
        ("Contact", {"fields": ["address", "city", "state", "contact_email", "contact_phone", "logo"]}),
        (
            "Policy",
            {
                "fields": [
                    "minimum_attendance_percent",
                    "fee_gate_enabled",
                    "fee_gate_from_class",
                ],
                "description": (
                    "Under the RTE Act, classes below the fee-gate cut-off have "
                    "their report card withheld instead of being barred from "
                    "the examination."
                ),
            },
        ),
    ]


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ["name", "school", "start_date", "end_date", "is_current"]
    list_filter = ["school", "is_current"]


@admin.register(ClassLevel)
class ClassLevelAdmin(admin.ModelAdmin):
    list_display = ["__str__", "school", "number"]
    list_filter = ["school"]


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ["__str__", "school", "class_teacher", "room_number"]
    list_filter = ["school", "class_level"]
    autocomplete_fields = ["class_teacher"]


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ["admission_number", "full_name", "department", "semester", "user", "is_active"]
    list_filter = ["school", "department", "semester", "is_active", "gender"]
    search_fields = ["admission_number", "first_name", "last_name", "guardian_name"]
    raw_id_fields = ["user"]


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "school"]
    list_filter = ["school"]
    search_fields = ["code", "name"]


@admin.register(Teacher)
class TeacherAdmin(admin.ModelAdmin):
    list_display = ["employee_no", "user", "department", "is_exam_cell", "school"]
    list_filter = ["school", "department", "is_exam_cell"]
    search_fields = ["employee_no", "user__username", "user__first_name", "user__last_name"]
    raw_id_fields = ["user"]


@admin.register(Enrolment)
class EnrolmentAdmin(admin.ModelAdmin):
    list_display = ["student", "academic_year", "section", "roll_number", "status"]
    list_filter = ["school", "academic_year", "section", "status"]
    search_fields = ["student__admission_number", "student__first_name"]
    autocomplete_fields = ["student"]
