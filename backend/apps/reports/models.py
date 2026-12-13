"""Computed results, stored once validation is clean.

Totals and grades are recalculated from marks and written here as a snapshot.
Keeping a snapshot rather than computing on every view matters because a
published report card must not change silently if a grade band is edited later:
what was issued to a parent stays on record exactly as issued.
"""

from decimal import Decimal

from django.db import models

from apps.core.models import TenantModel


class TermResult(TenantModel):
    """One student's consolidated result for one term."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        WITHHELD = "withheld", "Withheld"

    class Outcome(models.TextChoices):
        PASS = "pass", "Pass"
        FAIL = "fail", "Fail"
        INCOMPLETE = "incomplete", "Incomplete"

    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="term_results"
    )
    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, related_name="term_results"
    )
    term = models.ForeignKey(
        "academics.Term", on_delete=models.CASCADE, related_name="term_results"
    )

    total_obtained = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0"))
    total_max = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0"))
    percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    grade = models.CharField(max_length=5, blank=True)
    outcome = models.CharField(
        max_length=20, choices=Outcome.choices, default=Outcome.INCOMPLETE
    )
    subjects_failed = models.PositiveSmallIntegerField(default=0)

    attendance_percent = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    # A term is a semester in the college model; these describe that semester.
    sgpa = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    cgpa = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    credits_total = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("0"))
    credits_earned = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("0"))
    class_teacher_remark = models.TextField(verbose_name="coordinator remark", blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    withheld_reason = models.CharField(max_length=255, blank=True)
    published_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="results_published",
    )
    published_at = models.DateTimeField(null=True, blank=True)

    # --- College statistics, written by reports.services.compute -------------
    missing_papers = models.PositiveSmallIntegerField(default=0)
    dept_rank = models.PositiveIntegerField(null=True, blank=True)
    dept_size = models.PositiveIntegerField(null=True, blank=True)
    college_rank = models.PositiveIntegerField(null=True, blank=True)
    college_size = models.PositiveIntegerField(null=True, blank=True)
    percentile = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    mean = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    std_dev = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    variance = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    z_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    topper_marks = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    topper_max = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    topper_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    feedback = models.CharField(max_length=1500, blank=True)
    feedback_edited = models.BooleanField(default=False)
    stale = models.BooleanField(
        default=False, help_text="A mark changed after this was computed; recompute to refresh."
    )
    computed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["enrolment__section", "enrolment__roll_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "enrolment", "term"],
                name="one_term_result_per_student_per_term",
            )
        ]
        indexes = [
            models.Index(fields=["school", "term", "status"]),
            models.Index(fields=["term", "-percent"], name="result_term_percent_idx"),
        ]

    def __str__(self):
        return f"{self.enrolment.student.full_name} - {self.term.name}: {self.percent}%"


class SubjectResult(TenantModel):
    """One row of a report card: the student's standing in one subject."""

    term_result = models.ForeignKey(
        TermResult, on_delete=models.CASCADE, related_name="subject_results"
    )
    subject = models.ForeignKey(
        "academics.Subject", on_delete=models.RESTRICT, related_name="subject_results"
    )

    marks_obtained = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True
    )
    marks_max = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0"))
    percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    grade = models.CharField(max_length=5, blank=True)
    is_pass = models.BooleanField(default=True)
    was_absent = models.BooleanField(default=False)

    class Result(models.TextChoices):
        PASS = "pass", "Pass"
        BACKLOG = "backlog", "Backlog"
        INCOMPLETE = "incomplete", "Incomplete"

    # Null when the subject has no such paper, or the mark is still missing.
    internal = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    external = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    practical = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Result.choices, default=Result.PASS)
    grade_point = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    credits = models.DecimalField(max_digits=3, decimal_places=1, default=Decimal("0"))
    attempt = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["subject__display_order", "subject__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "term_result", "subject"],
                name="one_subject_result_per_report",
            )
        ]

    def __str__(self):
        return f"{self.subject.name}: {self.marks_obtained}/{self.marks_max}"


class AnnualResult(TenantModel):
    """A student's final result for the year, combining every term by weight.

    Like term results it is a snapshot: once published it is never recomputed.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        WITHHELD = "withheld", "Withheld"

    class Promotion(models.TextChoices):
        PROMOTED = "promoted", "Promoted"
        COMPARTMENT = "compartment", "Compartment (supplementary exam)"
        DETAINED = "detained", "Detained"
        INCOMPLETE = "incomplete", "Incomplete"

    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="annual_results"
    )
    exam_scheme = models.ForeignKey(
        "academics.ExamScheme", on_delete=models.CASCADE, related_name="annual_results"
    )
    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, related_name="annual_results"
    )

    percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    grade = models.CharField(max_length=5, blank=True)
    subjects_failed = models.PositiveSmallIntegerField(default=0)
    promotion = models.CharField(
        max_length=20, choices=Promotion.choices, default=Promotion.INCOMPLETE
    )
    promotion_note = models.CharField(max_length=255, blank=True)
    attendance_percent = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    withheld_reason = models.CharField(max_length=255, blank=True)
    published_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="annual_results_published",
    )
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["enrolment__section", "enrolment__roll_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "exam_scheme", "enrolment"],
                name="one_annual_result_per_student_per_scheme",
            )
        ]
        indexes = [models.Index(fields=["school", "exam_scheme", "status"])]

    def __str__(self):
        return f"{self.enrolment.student.full_name} - annual: {self.percent}%"


class AnnualSubjectResult(TenantModel):
    """One subject row of the annual report card, with each term's share."""

    annual_result = models.ForeignKey(
        AnnualResult, on_delete=models.CASCADE, related_name="subject_results"
    )
    subject = models.ForeignKey(
        "academics.Subject", on_delete=models.RESTRICT, related_name="annual_subject_results"
    )
    term_percents = models.JSONField(
        default=dict, help_text='{"<term id>": "<percent>"} for each term in the scheme.'
    )
    percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    grade = models.CharField(max_length=5, blank=True)
    is_pass = models.BooleanField(default=True)

    class Meta:
        ordering = ["subject__display_order", "subject__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "annual_result", "subject"],
                name="one_subject_row_per_annual_result",
            )
        ]

    def __str__(self):
        return f"{self.subject.name}: {self.percent}%"


class MarksheetIssue(TenantModel):
    """One provisional marksheet handed out, so a printed copy can be checked.

    The figures kept here are those printed, so a later correction does not
    change what an old copy verifies as.
    """

    student = models.ForeignKey(
        "schools.Student", on_delete=models.CASCADE, related_name="marksheets"
    )
    semester = models.PositiveSmallIntegerField()
    code = models.CharField(max_length=24, unique=True)
    payload_hash = models.CharField(max_length=64)
    sgpa = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    roll_suffix = models.CharField(max_length=3, blank=True)
    revoked = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.code} (semester {self.semester})"
