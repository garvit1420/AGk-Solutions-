from django.contrib import admin

from .models import StudentWeakness, StudyAnalysis, StudyAnalysisStep


class StepInline(admin.TabularInline):
    model = StudyAnalysisStep
    extra = 0
    readonly_fields = ["seq", "name", "status", "detail", "started_at", "finished_at"]
    can_delete = False


@admin.register(StudyAnalysis)
class StudyAnalysisAdmin(admin.ModelAdmin):
    # Only metadata: the uploads and the model's reading of them stay private to the student.
    list_display = ["id", "student", "subject", "status", "step", "provider", "model", "created_at"]
    list_filter = ["school", "status", "provider"]
    exclude = ["result_json"]
    readonly_fields = ["student", "subject", "paper", "status", "step", "error", "provider", "model",
                       "llm_calls", "cancel_requested", "started_at", "finished_at"]
    inlines = [StepInline]


@admin.register(StudentWeakness)
class StudentWeaknessAdmin(admin.ModelAdmin):
    list_display = ["student", "subject", "topic", "times_seen", "last_seen_at"]
    list_filter = ["school", "subject"]
