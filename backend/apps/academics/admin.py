from django.contrib import admin

from .models import (
    AssessmentComponent,
    ExamScheme,
    GradeBand,
    GradeScale,
    Subject,
    TeacherAssignment,
    Term,
)


class ComponentInline(admin.TabularInline):
    model = AssessmentComponent
    extra = 1
    fields = ["name", "code", "part", "max_marks", "sequence", "is_practical", "counts_toward_total"]


class TermInline(admin.TabularInline):
    model = Term
    extra = 1
    fields = ["name", "sequence", "weight_percent", "starts_on", "ends_on"]


class GradeBandInline(admin.TabularInline):
    model = GradeBand
    extra = 1
    fields = ["grade", "min_percent", "max_percent", "grade_point", "description", "is_pass"]


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "department", "class_level", "course_type", "credits", "kind", "is_optional", "is_active"]
    list_filter = ["school", "department", "class_level", "kind", "is_active"]
    search_fields = ["name", "code"]


@admin.register(ExamScheme)
class ExamSchemeAdmin(admin.ModelAdmin):
    list_display = ["name", "school", "academic_year", "grade_scale", "is_active"]
    list_filter = ["school", "academic_year", "is_active"]
    filter_horizontal = ["class_levels"]
    inlines = [TermInline]


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
    list_display = ["name", "exam_scheme", "sequence", "weight_percent"]
    list_filter = ["school", "exam_scheme"]
    inlines = [ComponentInline]
    actions = ["compute_college_results"]

    @admin.action(description="Compute college results, ranks and feedback")
    def compute_college_results(self, request, queryset):
        from apps.reports.services.compute import compute_results

        for term in queryset:
            count = compute_results(term.pk, user=request.user)
            self.message_user(request, f"{term.name}: computed {count} results.")


@admin.register(GradeScale)
class GradeScaleAdmin(admin.ModelAdmin):
    list_display = ["name", "school", "is_default"]
    list_filter = ["school", "is_default"]
    inlines = [GradeBandInline]


@admin.register(TeacherAssignment)
class TeacherAssignmentAdmin(admin.ModelAdmin):
    list_display = ["teacher", "subject", "section", "academic_year"]
    list_filter = ["school", "academic_year", "section"]
    autocomplete_fields = ["teacher"]
