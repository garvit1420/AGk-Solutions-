from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    """Extends Django's own user admin so password handling stays correct.

    Passwords are shown and set through Django's hashed-password widget; this
    admin never exposes a plain-text password field.
    """

    list_display = ["username", "get_full_name", "school", "role", "is_active"]
    list_filter = ["school", "role", "is_active", "is_staff"]
    search_fields = ["username", "first_name", "last_name", "email"]

    fieldsets = DjangoUserAdmin.fieldsets + (
        ("School", {"fields": ("school", "role", "phone", "must_change_password")}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("School", {"fields": ("school", "role", "phone")}),
    )
