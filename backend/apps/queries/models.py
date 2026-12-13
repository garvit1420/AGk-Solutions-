"""Questions a student raises about their results or record."""

from django.db import models

from apps.core.models import TenantModel


class ResultQuery(TenantModel):
    class Kind(models.TextChoices):
        DISCREPANCY = "discrepancy", "Discrepancy"
        REEVALUATION = "reevaluation", "Re-evaluation"
        COPY_VIEW = "copy_view", "Answer sheet viewing"
        PROFILE_CORRECTION = "profile_correction", "Profile correction"

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        RESOLVED = "resolved", "Resolved"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    CATEGORIES = {
        Kind.DISCREPANCY: {
            "totaling_error": "Totalling error",
            "absent_marked": "Marked absent by mistake",
            "wrong_subject": "Wrong subject",
            "marks_not_entered": "Marks not entered",
            "other": "Something else",
        },
        Kind.REEVALUATION: {"scrutiny": "Scrutiny", "recheck_totaling": "Recheck the total"},
        Kind.COPY_VIEW: {"view_answer_sheet": "View my answer sheet"},
        Kind.PROFILE_CORRECTION: {
            "name_spelling": "Spelling of my name",
            "roll_or_enrollment": "Roll or enrollment number",
            "photo": "Photo",
            "other": "Something else",
        },
    }
    OPEN = (Status.SUBMITTED, Status.UNDER_REVIEW)

    student = models.ForeignKey("schools.Student", on_delete=models.CASCADE, related_name="queries")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    subject_result = models.ForeignKey(
        "reports.SubjectResult", on_delete=models.SET_NULL, null=True, blank=True, related_name="queries"
    )
    mark = models.ForeignKey(
        "exams.MarkEntry", on_delete=models.SET_NULL, null=True, blank=True, related_name="queries"
    )
    category = models.CharField(max_length=30)
    description = models.CharField(max_length=1000)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED)
    assigned_teacher = models.ForeignKey(
        "schools.Teacher", on_delete=models.SET_NULL, null=True, blank=True, related_name="queries"
    )
    reviewer_remark = models.CharField(max_length=500, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    fee_order = models.ForeignKey(
        "fees.GatewayOrder", on_delete=models.SET_NULL, null=True, blank=True, related_name="queries"
    )

    # A model's suggestion for the reviewer. It never changes status or marks.
    triage = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["school", "status"]), models.Index(fields=["student", "kind"])]

    def __str__(self):
        return f"Query #{self.pk}: {self.get_kind_display()} ({self.status})"

    @property
    def category_label(self):
        return self.CATEGORIES.get(self.kind, {}).get(self.category, self.category)

    @property
    def awaiting_payment(self):
        return self.fee_order_id is not None and self.fee_order.status != "paid"


class QueryProof(TenantModel):
    query = models.ForeignKey(ResultQuery, on_delete=models.CASCADE, related_name="proofs")
    stored_path = models.CharField(max_length=300)
    original_name = models.CharField(max_length=255)
    mime = models.CharField(max_length=50)
    size_bytes = models.PositiveIntegerField()

    def __str__(self):
        return self.original_name


class QueryEvent(TenantModel):
    """One status change. Rows are only ever added."""

    query = models.ForeignKey(ResultQuery, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    by_user = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, related_name="+")
    remark = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["created_at", "id"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Query events cannot be changed.")
        super().save(*args, **kwargs)


class ScannedCopy(TenantModel):
    """An answer sheet scanned for viewing, uploaded on the paper page."""

    paper = models.ForeignKey("exams.Exam", on_delete=models.CASCADE, related_name="scanned_copies")
    student = models.ForeignKey("schools.Student", on_delete=models.CASCADE, related_name="scanned_copies")
    stored_path = models.CharField(max_length=300)
    mime = models.CharField(max_length=50)
    pages = models.PositiveSmallIntegerField(default=1)
    uploaded_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["paper", "student"], name="one_scanned_copy_per_paper")
        ]


class CopyGrant(TenantModel):
    """Permission to look at one answer sheet for a few days."""

    query = models.ForeignKey(ResultQuery, on_delete=models.CASCADE, related_name="grants")
    student = models.ForeignKey("schools.Student", on_delete=models.CASCADE, related_name="copy_grants")
    paper = models.ForeignKey("exams.Exam", on_delete=models.CASCADE, related_name="copy_grants")
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["pk"]
