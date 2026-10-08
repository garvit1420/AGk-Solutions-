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
    fields = ["name", "code", "max_marks", "sequence", "is_practical", "counts_toward_total"]


class TermInline(admin.TabularInline):
    model = Term
    extra = 1
    fields = ["name", "sequence", "weight_percent", "starts_on", "ends_on"]


class GradeBandInline(admin.TabularInline):
    model = GradeBand
    extra = 1
    fields = ["grade", "min_percent", "max_percent", "description", "is_pass"]


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "class_level", "kind", "is_optional", "is_active"]
    list_filter = ["school", "class_level", "kind", "is_active"]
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
