from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .constants import Role
from .models import LoginThrottle, User
from .passwords import reset_student_password


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    """Extends Django's own user admin so password handling stays correct.

    Passwords are shown and set through Django's hashed-password widget; this
    admin never exposes a plain-text password field.
    """

    list_display = ["username", "get_full_name", "school", "role", "is_active"]
    list_filter = ["school", "role", "is_active", "is_staff"]
    actions = ["reset_password"]
    search_fields = ["username", "first_name", "last_name", "email"]

    fieldsets = DjangoUserAdmin.fieldsets + (
        ("College", {"fields": ("school", "role", "phone", "must_change_password")}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("College", {"fields": ("school", "role", "phone")}),
    )

    @admin.action(description="Reset password (students)")
    def reset_password(self, request, queryset):
        students = queryset.filter(role=Role.STUDENT)
        for user in students:
            password = reset_student_password(user, request.user)
            messages.warning(request, f"{user.username}: {password} (shown only once)")
        if not students:
            messages.error(request, "Select at least one student account.")


@admin.register(LoginThrottle)
class LoginThrottleAdmin(admin.ModelAdmin):
    """Delete a row to unlock that username early."""

    list_display = ["username", "failures", "locked_until"]
    search_fields = ["username"]
