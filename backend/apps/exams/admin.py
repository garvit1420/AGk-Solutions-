from django.contrib import admin

from .models import Exam, MarkEntry, MarkRevision


@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = ["subject", "component", "section", "academic_year", "status"]
    list_filter = ["school", "status", "component__term"]
    search_fields = ["subject__name", "subject__code"]


@admin.register(MarkEntry)
class MarkEntryAdmin(admin.ModelAdmin):
    list_display = ["exam", "enrolment", "marks_obtained", "is_absent", "uploaded_by", "updated_at"]
    list_filter = ["school"]
    raw_id_fields = ["exam", "enrolment", "uploaded_by", "upload_batch"]


@admin.register(MarkRevision)
class MarkRevisionAdmin(admin.ModelAdmin):
    list_display = ["mark", "old_marks", "new_marks", "changed_by", "reason", "changed_at"]
    list_filter = ["school"]
    raw_id_fields = ["mark", "changed_by"]

    def has_change_permission(self, request, obj=None):
        return False  # history is written by the marks service only
