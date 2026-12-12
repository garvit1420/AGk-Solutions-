"""Exam sittings, who attended them, and the marks awarded.

The link that makes validation possible is :class:`ExamAttendance`. Without an
independent record of who actually sat the paper, "absent but has marks" is
undetectable. With it, every mark can be checked against a second source.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import TenantModel


class Exam(TenantModel):
    """One sitting of one component for one section and subject.

    Example: the Class 7-B Mathematics Half Yearly paper.
    """

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        ATTENDANCE_RECORDED = "attendance_recorded", "Attendance Recorded"
        MARKS_UPLOADED = "marks_uploaded", "Marks Uploaded"
        VALIDATED = "validated", "Validated"
        PUBLISHED = "published", "Published"

    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="exams"
    )
    component = models.ForeignKey(
        "academics.AssessmentComponent", on_delete=models.RESTRICT, related_name="exams"
    )
    section = models.ForeignKey(
        "schools.Section", on_delete=models.CASCADE, related_name="exams"
    )
    subject = models.ForeignKey(
        "academics.Subject", on_delete=models.CASCADE, related_name="exams"
    )
    held_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.SCHEDULED)

    class Meta:
        ordering = ["-held_on", "section", "subject"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "academic_year", "component", "section", "subject"],
                name="one_exam_per_component_section_subject",
            )
        ]
        indexes = [models.Index(fields=["school", "academic_year", "status"])]

    def __str__(self):
        return f"{self.subject.name} - {self.component.name} - {self.section}"

    @property
    def max_marks(self):
        return self.component.max_marks

    def clean(self):
        super().clean()
        if self.subject_id and self.section_id:
            if self.subject.class_level_id != self.section.class_level_id:
                raise ValidationError(
                    {"subject": "Subject and section belong to different class levels."}
                )


class ExamAttendance(TenantModel):
    """Whether a student sat a given paper. Recorded before marks are uploaded.

    This is the independent second source the discrepancy engine checks marks
    against, so it is deliberately a separate upload step.
    """

    class Presence(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        EXEMPTED = "exempted", "Exempted"
        NOT_ELIGIBLE = "not_eligible", "Not Eligible"

    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="attendance_records")
    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, related_name="exam_attendance"
    )
    presence = models.CharField(max_length=20, choices=Presence.choices)
    remarks = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="attendance_recorded",
    )

    class Meta:
        ordering = ["exam", "enrolment__roll_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "exam", "enrolment"],
                name="one_attendance_record_per_student_per_exam",
            )
        ]
        indexes = [models.Index(fields=["school", "exam", "presence"])]

    def __str__(self):
        return f"{self.enrolment.student.full_name} - {self.exam} - {self.presence}"

    @property
    def should_have_marks(self):
        return self.presence == self.Presence.PRESENT


class MarkEntry(TenantModel):
    """Marks awarded to one student for one exam.

    Values are never silently corrected. When something looks wrong the
    discrepancy engine raises a flag and a human decides, which keeps an
    auditable trail of every change to a child's result.
    """

    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="mark_entries")
    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, related_name="mark_entries"
    )
    marks_obtained = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Left empty for an absent student.",
    )
    is_absent = models.BooleanField(
        default=False, help_text="Set when the sheet records AB instead of a number."
    )
    grade = models.CharField(
        max_length=5, blank=True, help_text="For co-scholastic subjects graded directly."
    )

    uploaded_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marks_uploaded",
    )
    upload_batch = models.ForeignKey(
        "ingestion.UploadBatch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mark_entries",
        help_text="The upload this value arrived in.",
    )

    class Meta:
        ordering = ["exam", "enrolment__roll_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "exam", "enrolment"],
                name="one_mark_entry_per_student_per_exam",
            ),
            # An absent student cannot also have a score, and a present
            # student's score cannot be blank. Enforced in the database so no
            # code path can write a contradictory row.
            models.CheckConstraint(
                condition=(
                    models.Q(is_absent=True, marks_obtained__isnull=True)
                    | models.Q(is_absent=False, marks_obtained__isnull=False)
                ),
                name="absent_entries_carry_no_marks",
            ),
        ]
        indexes = [models.Index(fields=["school", "exam"])]

    def __str__(self):
        value = "AB" if self.is_absent else self.marks_obtained
        return f"{self.enrolment.student.full_name} - {self.exam.subject.name}: {value}"

    @property
    def percent(self):
        if self.is_absent or self.marks_obtained is None:
            return None
        max_marks = self.exam.component.max_marks
        if not max_marks:
            return None
        return (self.marks_obtained / max_marks) * 100

    def clean(self):
        super().clean()
        if self.marks_obtained is not None and self.exam_id:
            if self.marks_obtained > self.exam.component.max_marks:
                raise ValidationError(
                    {
                        "marks_obtained": (
                            f"Cannot exceed the maximum of "
                            f"{self.exam.component.max_marks}."
                        )
                    }
                )


class MarkRevision(TenantModel):
    """One change to an existing mark, with who changed it and why.

    Written in the same transaction as the change itself, so the history and
    the current value can never disagree.
    """

    mark = models.ForeignKey(MarkEntry, on_delete=models.CASCADE, related_name="revisions")
    old_marks = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    new_marks = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    changed_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mark_revisions",
    )
    reason = models.CharField(max_length=200)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self):
        return f"Mark {self.mark_id}: {self.old_marks} -> {self.new_marks}"


class DailyAttendance(TenantModel):
    """Monthly attendance totals, as schools actually keep them.

    Stored as a per-month summary rather than one row per day: schools maintain
    a monthly register, and this is what the report card and the
    parent-teacher-meeting sheet need.
    """

    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, related_name="attendance_summaries"
    )
    month = models.PositiveSmallIntegerField(help_text="1-12")
    year = models.PositiveSmallIntegerField()
    working_days = models.PositiveSmallIntegerField()
    days_present = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["enrolment", "year", "month"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "enrolment", "year", "month"],
                name="one_attendance_summary_per_month",
            ),
            models.CheckConstraint(
                condition=models.Q(days_present__lte=models.F("working_days")),
                name="days_present_within_working_days",
            ),
            models.CheckConstraint(
                condition=models.Q(month__gte=1, month__lte=12),
                name="attendance_month_in_range",
            ),
        ]

    def __str__(self):
        return f"{self.enrolment.student.full_name} - {self.month}/{self.year}"

    @property
    def percent(self):
        if not self.working_days:
            return None
        return (Decimal(self.days_present) / Decimal(self.working_days)) * 100
