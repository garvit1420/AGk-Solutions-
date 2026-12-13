from django.contrib import admin

from .models import QueryEvent, ResultQuery


class EventInline(admin.TabularInline):
    model = QueryEvent
    extra = 0
    can_delete = False
    readonly_fields = ["from_status", "to_status", "by_user", "remark", "created_at"]
    fields = readonly_fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ResultQuery)
class ResultQueryAdmin(admin.ModelAdmin):
    """Read-only: every change must go through the reviewer screens."""

    list_display = ["pk", "student", "kind", "status", "created_at"]
    list_filter = ["school", "kind", "status"]
    inlines = [EventInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
