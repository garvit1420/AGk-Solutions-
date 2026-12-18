"""Append-only audit trail.

Marks and eligibility decisions affect a child's record, so every change to
them is logged with who made it, when, and from where. Rows are written once
and never updated or deleted; that property is what makes the log worth
anything, so :meth:`AuditLog.save` refuses to modify an existing row.
"""

from django.db import models

from apps.core.models import TenantModel


class AuditLog(TenantModel):
    class Action(models.TextChoices):
        MARKS_UPLOADED = "marks_uploaded", "Marks Uploaded"
        MARKS_CHANGED = "marks_changed", "Marks Changed"
        ATTENDANCE_RECORDED = "attendance_recorded", "Exam Attendance Recorded"
        DISCREPANCY_RESOLVED = "discrepancy_resolved", "Discrepancy Resolved"
        ELIGIBILITY_OVERRIDDEN = "eligibility_overridden", "Eligibility Overridden"
        PAYMENT_RECORDED = "payment_recorded", "Payment Recorded"
        RESULT_PUBLISHED = "result_published", "Result Published"
        SCHEME_CHANGED = "scheme_changed", "Exam Scheme Changed"
        LOGIN_FAILED = "login_failed", "Failed Login Attempt"
        LOGGED_IN = "logged_in", "Logged In"
        FIX_REQUEST = "fix_request", "Fix Request"
        STUDENTS_IMPORTED = "students_imported", "Students Imported"
        PARENT_LOGINS_CREATED = "parent_logins_created", "Parent Logins Created"
        STUDENT_LOGINS_CREATED = "student_logins_created", "Student Logins Created"
        PASSWORD_CHANGED = "password_changed", "Password Changed"
        CLASS_CLAIMED = "class_claimed", "Teacher Chose a Section"
        CLASS_RELEASED = "class_released", "Teacher Section Released"
        SCHOOL_SETUP = "school_setup", "College Setup Changed"
        REMARK_CHANGED = "remark_changed", "Grade Card Remark Changed"
        SETTING_CHANGED = "setting_changed", "Setting Changed"
        FEEDBACK_EDITED = "feedback_edited", "Result Feedback Edited"
        RESULTS_COMPUTED = "results_computed", "Results Computed"
        ANALYSIS_RUN = "analysis_run", "Study Analysis Run"
        ANALYSIS_RELEASED = "analysis_released", "Feedback Released"
        PASSWORD_RESET = "password_reset", "Password Reset"
        PAYMENT_ORDER = "payment_order", "Payment Order"
        QUERY_CHANGED = "query_changed", "Student Query Changed"
        MARKSHEET_ISSUED = "marksheet_issued", "Marksheet Issued"
        MARKS_APPROVED = "marks_approved", "AI Marks Approved"

    actor = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_entries",
    )
    action = models.CharField(max_length=40, choices=Action.choices, db_index=True)
    summary = models.CharField(max_length=300)

    # The affected row is referenced loosely rather than by foreign key, so
    # deleting that row cannot erase its history.
    target_model = models.CharField(max_length=60, blank=True)
    target_id = models.CharField(max_length=40, blank=True)

    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)

    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["school", "-created_at"]),
            models.Index(fields=["school", "target_model", "target_id"]),
        ]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action} by {self.actor}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Audit entries are append-only and cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Audit entries are append-only and cannot be deleted.")
