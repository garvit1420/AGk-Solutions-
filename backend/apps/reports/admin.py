from django.contrib import admin

from .models import MarksheetIssue, TermResult


@admin.register(TermResult)
class TermResultAdmin(admin.ModelAdmin):
    list_display = ["enrolment", "term", "percent", "grade", "dept_rank", "college_rank", "status", "stale"]
    list_filter = ["school", "term", "status", "stale"]
    search_fields = ["enrolment__student__first_name", "enrolment__student__admission_number"]
    raw_id_fields = ["enrolment", "published_by"]

@admin.register(MarksheetIssue)
class MarksheetIssueAdmin(admin.ModelAdmin):
    list_display = ["code", "student", "semester", "created_at", "revoked"]
    list_filter = ["school", "revoked", "semester"]
    search_fields = ["code", "student__enrollment_no", "student__admission_number"]
    readonly_fields = ["school", "student", "semester", "code", "payload_hash", "sgpa", "roll_suffix"]

    def has_add_permission(self, request):
        return False
