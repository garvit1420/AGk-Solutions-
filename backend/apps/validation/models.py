"""Storage for the discrepancy engine's findings.

A :class:`ValidationRun` is one sweep of the rules over a chosen scope. Each
problem found becomes a :class:`Discrepancy`, which stays on record after it is
resolved so there is a permanent trail of what was wrong and who dealt with it.

Severity decides what it blocks:

``blocker``  results cannot be published until it is resolved
``warning``  a human must acknowledge it, with a reason
``info``     surfaced for awareness only
"""

from django.db import models

from apps.core.models import TenantModel


class Severity(models.TextChoices):
    BLOCKER = "blocker", "Blocker"
    WARNING = "warning", "Warning"
    INFO = "info", "Info"


class ValidationRun(TenantModel):
    """One execution of the rule set over a scope."""

    class Scope(models.TextChoices):
        EXAM = "exam", "Single Exam"
        SECTION = "section", "Whole Section"
        TERM = "term", "Whole Term"

    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="validation_runs"
    )
    scope = models.CharField(max_length=20, choices=Scope.choices)
    term = models.ForeignKey(
        "academics.Term",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="validation_runs",
    )
    section = models.ForeignKey(
        "schools.Section",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="validation_runs",
    )
    exam = models.ForeignKey(
        "exams.Exam",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="validation_runs",
    )

    triggered_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="validation_runs",
    )
    finished_at = models.DateTimeField(null=True, blank=True)

    rules_executed = models.PositiveSmallIntegerField(default=0)
    records_checked = models.PositiveIntegerField(default=0)
    blocker_count = models.PositiveIntegerField(default=0)
    warning_count = models.PositiveIntegerField(default=0)
    info_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["school", "academic_year", "-created_at"])]

    def __str__(self):
        return f"Validation {self.pk} - {self.get_scope_display()}"

    @property
    def total_findings(self):
        return self.blocker_count + self.warning_count + self.info_count

    @property
    def is_clean(self):
        return self.blocker_count == 0


class Discrepancy(TenantModel):
    """One problem found by one rule.

    ``rule_code`` names the rule that raised it, so the dashboard can group
    findings and a reviewer can tell at a glance what kind of error it is.
    """

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        DISMISSED = "dismissed", "Dismissed as Not an Error"

    validation_run = models.ForeignKey(
        ValidationRun,
        on_delete=models.CASCADE,
        related_name="discrepancies",
        help_text="The most recent run that detected this finding.",
    )
    term = models.ForeignKey(
        "academics.Term",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="discrepancies",
    )
    section = models.ForeignKey(
        "schools.Section",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="discrepancies",
    )
    # Identifies "the same problem" across runs, so re-validating updates a
    # finding instead of duplicating it, and a dismissed finding stays dismissed.
    fingerprint = models.CharField(max_length=120)
    rule_code = models.CharField(max_length=60, db_index=True)
    severity = models.CharField(max_length=10, choices=Severity.choices)
    message = models.CharField(max_length=300)
    details = models.JSONField(
        default=dict, blank=True, help_text="Values that triggered the rule."
    )

    # Subjects of the finding. All optional, because a rule may concern a whole
    # section (a pasted column) rather than one student.
    enrolment = models.ForeignKey(
        "schools.Enrolment",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="discrepancies",
    )
    exam = models.ForeignKey(
        "exams.Exam",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="discrepancies",
    )
    mark_entry = models.ForeignKey(
        "exams.MarkEntry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="discrepancies",
    )
    responsible_teacher = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="discrepancies_owed",
        help_text="Whoever must act, shown on their pending list.",
    )

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    resolved_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="discrepancies_resolved",
    )
    resolution_note = models.TextField(blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["severity", "rule_code", "enrolment__roll_number"]
        verbose_name_plural = "discrepancies"
        constraints = [
            models.UniqueConstraint(
                fields=["school", "fingerprint"], name="unique_discrepancy_fingerprint"
            ),
            # Closing a finding without saying why would leave the trail
            # useless, so a note is mandatory once it leaves the open state.
            models.CheckConstraint(
                condition=(
                    models.Q(status="open") | ~models.Q(resolution_note="")
                ),
                name="closing_a_discrepancy_requires_a_note",
            ),
        ]
        indexes = [
            models.Index(fields=["school", "status", "severity"]),
            models.Index(fields=["school", "responsible_teacher", "status"]),
        ]

    def __str__(self):
        return f"[{self.severity}] {self.rule_code}: {self.message}"

    @property
    def is_open(self):
        return self.status == self.Status.OPEN

    @property
    def blocks_publication(self):
        return self.is_open and self.severity == Severity.BLOCKER


class FixRequest(TenantModel):
    """The principal asking a teacher to fix their blockers in a term.

    One row per teacher and term; asking again reopens it. ``responded_at`` and
    ``principal_seen_at`` carry the answer back to the principal.
    """

    term = models.ForeignKey("academics.Term", on_delete=models.CASCADE, related_name="fix_requests")
    teacher = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="fix_requests"
    )
    sent_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    sent_at = models.DateTimeField()
    note = models.CharField(max_length=300, blank=True)
    asked = models.PositiveIntegerField(help_text="Open blockers when it was sent.")
    remaining = models.PositiveIntegerField(help_text="Open blockers at the last answer.")
    responded_at = models.DateTimeField(null=True, blank=True)
    principal_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-sent_at"]
        constraints = [
            models.UniqueConstraint(fields=["school", "term", "teacher"], name="one_fix_request_per_teacher_term")
        ]

    def __str__(self):
        return f"{self.teacher} - {self.term}: {self.remaining}/{self.asked}"
