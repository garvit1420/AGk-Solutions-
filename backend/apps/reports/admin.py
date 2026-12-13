from django.contrib import admin

from .models import TermResult


@admin.register(TermResult)
class TermResultAdmin(admin.ModelAdmin):
    list_display = ["enrolment", "term", "percent", "grade", "dept_rank", "college_rank", "status", "stale"]
    list_filter = ["school", "term", "status", "stale"]
    search_fields = ["enrolment__student__first_name", "enrolment__student__admission_number"]
    raw_id_fields = ["enrolment", "published_by"]
