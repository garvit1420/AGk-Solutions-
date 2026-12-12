from django.contrib import admin

from .models import SchoolSetting


@admin.register(SchoolSetting)
class SchoolSettingAdmin(admin.ModelAdmin):
    list_display = ["key", "value", "school", "updated_by", "updated_at"]
    list_filter = ["school"]
    search_fields = ["key"]
    readonly_fields = ["updated_by", "updated_at"]
