"""Fee tracking and the exam eligibility gate it feeds.

This module deliberately does **not** process money. Schools already track
collections in their own accounting software, so the accountant records or
uploads *who has paid* and the system uses that to decide eligibility. No
payment gateway, no reconciliation, no refunds.

The gate respects the RTE Act: for younger classes unpaid fees withhold the
report card rather than barring the child from the examination. The cut-off is
``School.fee_gate_from_class``, so each school sets its own policy.
"""

from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from apps.core.models import TenantModel


class FeeDemand(TenantModel):
    """An amount billed to one student, e.g. "Term 1 Fees"."""

    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="fee_demands"
    )
    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, related_name="fee_demands"
    )
    label = models.CharField(max_length=100, help_text="e.g. Term 1 Fees, Exam Fees")
    amount_due = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0"))]
    )
    due_date = models.DateField()

    class Meta:
        ordering = ["due_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "academic_year", "enrolment", "label"],
                name="unique_fee_demand_per_student",
            )
        ]
        indexes = [models.Index(fields=["school", "academic_year", "due_date"])]

    def __str__(self):
        return f"{self.enrolment.student.full_name} - {self.label}: {self.amount_due}"

    @property
    def amount_paid(self):
        total = self.payments.aggregate(total=Sum("amount"))["total"]
        return total or Decimal("0")

    @property
    def outstanding(self):
        return max(self.amount_due - self.amount_paid, Decimal("0"))

    @property
    def is_settled(self):
        return self.outstanding <= Decimal("0")

    @property
    def is_overdue(self):
        return not self.is_settled and self.due_date < timezone.localdate()

    @property
    def status(self):
        if self.is_settled:
            return "paid"
        if self.amount_paid > Decimal("0"):
            return "overdue" if self.is_overdue else "partial"
        return "overdue" if self.is_overdue else "unpaid"


class Payment(TenantModel):
    """A receipt against a demand.

    ``is_demo`` marks rows created by the demonstration payment page so real
    collections can never be confused with sample data.
    """

    class Mode(models.TextChoices):
        CASH = "cash", "Cash"
        CHEQUE = "cheque", "Cheque"
        UPI = "upi", "UPI"
        BANK_TRANSFER = "bank_transfer", "Bank Transfer"
        ONLINE = "online", "Online (Parent Portal)"
        DEMO = "demo", "Demo Payment"

    fee_demand = models.ForeignKey(
        FeeDemand, on_delete=models.CASCADE, related_name="payments"
    )
    receipt = models.ForeignKey(
        "fees.PaymentReceipt",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
        help_text="The single receipt this part of a payment belongs to.",
    )
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    paid_on = models.DateField(default=timezone.localdate)
    mode = models.CharField(max_length=20, choices=Mode.choices, default=Mode.CASH)
    reference = models.CharField(max_length=60, blank=True, help_text="Receipt or UTR number.")
    recorded_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments_recorded",
    )
    is_demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["-paid_on"]
        indexes = [models.Index(fields=["school", "paid_on"])]

    def __str__(self):
        return f"{self.amount} on {self.paid_on} ({self.get_mode_display()})"


class GatewayOrder(TenantModel):
    """An order this server created with the payment provider.

    It is how the server, not the browser, knows which student an order belongs
    to, so a payment can be confirmed by the webhook as well as by the browser.
    """

    class Status(models.TextChoices):
        CREATED = "created", "Created"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    class Purpose(models.TextChoices):
        FEES = "fees", "Fees"
        REEVALUATION = "reevaluation", "Re-evaluation fee"

    student = models.ForeignKey(
        "schools.Student", on_delete=models.CASCADE, related_name="gateway_orders"
    )
    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, null=True, blank=True, related_name="gateway_orders"
    )
    purpose = models.CharField(max_length=20, choices=Purpose.choices, default=Purpose.FEES)
    order_id = models.CharField(max_length=60, unique=True)
    amount_paise = models.PositiveIntegerField()
    demand_ids = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CREATED)
    payment_id = models.CharField(max_length=60, unique=True, null=True, blank=True)
    receipt = models.ForeignKey(
        "fees.PaymentReceipt", on_delete=models.SET_NULL, null=True, blank=True, related_name="gateway_orders"
    )
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.order_id}: {self.amount_paise} paise ({self.status})"


class ExamEligibility(TenantModel):
    """The computed decision on whether a student may sit a term's exams.

    Recomputed whenever fees change. A principal may override a negative
    decision, but only with a written reason, and the override is retained.
    """

    class Decision(models.TextChoices):
        ELIGIBLE = "eligible", "Eligible"
        BLOCKED = "blocked", "Blocked - Fees Pending"
        RESULT_WITHHELD = "result_withheld", "Eligible, Report Card Withheld"

    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="eligibility_decisions"
    )
    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, related_name="eligibility_decisions"
    )
    term = models.ForeignKey(
        "academics.Term", on_delete=models.CASCADE, related_name="eligibility_decisions"
    )

    decision = models.CharField(max_length=20, choices=Decision.choices)
    outstanding_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0")
    )
    reason = models.CharField(max_length=255, blank=True)
    computed_at = models.DateTimeField(auto_now=True)

    overridden_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eligibility_overrides",
    )
    override_reason = models.TextField(
        blank=True, help_text="Required when a blocked student is allowed to sit."
    )
    overridden_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["enrolment"]
        verbose_name_plural = "exam eligibility decisions"
        constraints = [
            models.UniqueConstraint(
                fields=["school", "academic_year", "enrolment", "term"],
                name="one_eligibility_decision_per_term",
            ),
            # An override without a reason would defeat the audit trail.
            models.CheckConstraint(
                condition=(
                    models.Q(overridden_by__isnull=True)
                    | ~models.Q(override_reason="")
                ),
                name="override_requires_a_reason",
            ),
        ]
        indexes = [models.Index(fields=["school", "term", "decision"])]

    def __str__(self):
        return f"{self.enrolment.student.full_name} - {self.term.name}: {self.decision}"

    @property
    def is_overridden(self):
        return self.overridden_by_id is not None

    @property
    def may_sit_exam(self):
        return self.is_overridden or self.decision != self.Decision.BLOCKED

    @property
    def may_receive_report_card(self):
        if self.is_overridden:
            return True
        return self.decision == self.Decision.ELIGIBLE

class PaymentReceipt(TenantModel):
    """One payment event for one student, however many demands it settled.

    A single payment is split across the student's oldest unpaid demands, which
    makes several :class:`Payment` rows. The receipt is the whole event: what the
    parent paid, how, and what they still owe afterwards. It is what the
    principal's live feed and the parent's receipt list read.
    """

    enrolment = models.ForeignKey(
        "schools.Enrolment", on_delete=models.CASCADE, related_name="payment_receipts"
    )
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    mode = models.CharField(max_length=20, choices=Payment.Mode.choices)
    reference = models.CharField(max_length=60, blank=True, help_text="Receipt or transaction id.")
    paid_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_receipts",
        help_text="The parent who paid online, or the staff member who recorded it.",
    )
    balance_after = models.DecimalField(
        max_digits=10, decimal_places=2, help_text="What the student still owes after this payment."
    )
    is_demo = models.BooleanField(
        default=False, help_text="Made through the simulated gateway: no real money moved."
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["school", "-created_at"])]

    def __str__(self):
        return f"{self.enrolment.student.full_name}: {self.amount} ({self.get_mode_display()})"

    @property
    def is_fully_paid(self):
        return self.balance_after <= Decimal("0")
