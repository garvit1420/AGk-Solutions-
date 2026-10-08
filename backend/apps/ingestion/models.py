"""Spreadsheet ingestion.

Schools keep marks in Excel, and every school's sheet looks different. Rather
than demanding one rigid format, a user maps their own column headings to
system fields once; the mapping is saved as a
:class:`ColumnMappingTemplate` and reused for every later upload of the same
layout.

Each upload is kept as an :class:`UploadBatch`, with the original file. Nothing
is destroyed on re-upload, so any value can be traced back to the sheet and the
person it came from.
"""

from django.db import models

from apps.core.models import TenantModel

from .validators import validate_spreadsheet


class DataKind(models.TextChoices):
    MARKS = "marks", "Marks"
    EXAM_ATTENDANCE = "exam_attendance", "Exam Attendance"
    DAILY_ATTENDANCE = "daily_attendance", "Daily Attendance"
    FEES = "fees", "Fee Status"
    STUDENTS = "students", "Student List"


class ColumnMappingTemplate(TenantModel):
    """A saved translation from a school's column headings to system fields.

    ``mapping`` holds ``{"<heading in the sheet>": "<system field>"}``, for
    example ``{"Roll No.": "roll_number", "Maths PT1": "MATH:PT1"}``.
    """

    name = models.CharField(max_length=120)
    data_kind = models.CharField(max_length=30, choices=DataKind.choices)
    mapping = models.JSONField(default=dict)
    header_row = models.PositiveSmallIntegerField(
        default=1, help_text="1-based row number holding the column headings."
    )
    created_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mapping_templates",
    )
    times_used = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-times_used", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "name"], name="unique_mapping_template_name_per_school"
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.get_data_kind_display()})"


class UploadBatch(TenantModel):
    """One uploaded file and the outcome of processing it."""

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting Mapping"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        REVERTED = "reverted", "Reverted"

    data_kind = models.CharField(max_length=30, choices=DataKind.choices)
    original_filename = models.CharField(max_length=255)
    stored_file = models.FileField(
        upload_to="uploads/%Y/%m/",
        validators=[validate_spreadsheet],
        help_text="The sheet exactly as submitted, kept for audit.",
    )
    file_sha256 = models.CharField(
        max_length=64,
        blank=True,
        help_text="Detects a file re-uploaded unchanged.",
    )

    mapping_template = models.ForeignKey(
        ColumnMappingTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="batches",
    )
    exam = models.ForeignKey(
        "exams.Exam",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="upload_batches",
        help_text="Set for marks and exam attendance uploads.",
    )
    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="upload_batches"
    )

    uploaded_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="upload_batches",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    rows_total = models.PositiveIntegerField(default=0)
    rows_imported = models.PositiveIntegerField(default=0)
    rows_rejected = models.PositiveIntegerField(default=0)
    error_report = models.JSONField(
        default=list,
        blank=True,
        help_text="Per-row parse errors: row number, column, and message.",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "upload batches"
        indexes = [models.Index(fields=["school", "data_kind", "status"])]

    def __str__(self):
        return f"{self.original_filename} ({self.get_status_display()})"

    @property
    def has_errors(self):
        return self.rows_rejected > 0
