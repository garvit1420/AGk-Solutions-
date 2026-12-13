"""Fee eligibility, demo payments and reminders."""

from collections import defaultdict
from decimal import Decimal

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.academics.models import Term
from apps.audit.models import AuditLog
from apps.schools.models import Enrolment

from .models import ExamEligibility, FeeDemand, Payment, PaymentReceipt

ZERO = Decimal("0")


def term_cutoff(term):
    """Fees due on or before this date must be paid to sit the term's exams."""
    return term.starts_on or timezone.localdate()


def scheme_enrolments(school, term):
    """Active enrolments in the classes assessed under this term's scheme."""
    scheme = term.exam_scheme
    return Enrolment.objects.filter(
        school=school,
        academic_year=scheme.academic_year,
        status=Enrolment.Status.ACTIVE,
        section__class_level__in=scheme.class_levels.all(),
    ).select_related("student", "section__class_level")


def outstanding_by_enrolment(school, enrolment_ids, cutoff):
    """Outstanding amount per enrolment for demands due by ``cutoff``.

    Two aggregate queries rather than one per student. Over-payment of one
    demand never offsets another, matching how the receipts are issued.
    """
    demands = list(
        FeeDemand.objects.filter(
            school=school, enrolment_id__in=enrolment_ids, due_date__lte=cutoff
        ).values("id", "enrolment_id", "amount_due")
    )
    paid = dict(
        Payment.objects.filter(school=school, fee_demand_id__in=[d["id"] for d in demands])
        .values("fee_demand_id")
        .annotate(total=Sum("amount"))
        .values_list("fee_demand_id", "total")
    )
    outstanding = defaultdict(lambda: ZERO)
    for d in demands:
        outstanding[d["enrolment_id"]] += max(d["amount_due"] - (paid.get(d["id"]) or ZERO), ZERO)
    return outstanding


def decide(school, class_number, outstanding):
    """The eligibility rule. See School.fee_gate_from_class for the RTE reasoning."""
    if outstanding <= ZERO or not school.fee_gate_enabled:
        return ExamEligibility.Decision.ELIGIBLE, ""
    if class_number >= school.fee_gate_from_class:
        return ExamEligibility.Decision.BLOCKED, f"Rs. {outstanding} fees outstanding"
    return (
        ExamEligibility.Decision.RESULT_WITHHELD,
        f"Rs. {outstanding} fees outstanding; may sit exams, report card withheld",
    )


@transaction.atomic
def compute_eligibility(school, term, enrolments=None):
    """Recomputes eligibility. Principal overrides are preserved."""
    source = enrolments if enrolments is not None else scheme_enrolments(school, term)
    # De-duplicated: a fee sheet may list the same student on several rows.
    enrolments = list({e.id: e for e in source}.values())
    outstanding = outstanding_by_enrolment(
        school, [e.id for e in enrolments], term_cutoff(term)
    )
    existing = {
        d.enrolment_id: d
        for d in ExamEligibility.objects.filter(
            school=school, term=term, enrolment__in=enrolments
        )
    }
    to_create, to_update = [], []
    for enrolment in enrolments:
        amount = outstanding[enrolment.id]
        decision, reason = decide(school, enrolment.section.class_level.number, amount)
        row = existing.get(enrolment.id)
        if row is None:
            to_create.append(
                ExamEligibility(
                    school=school,
                    academic_year=term.exam_scheme.academic_year,
                    enrolment=enrolment,
                    term=term,
                    decision=decision,
                    outstanding_amount=amount,
                    reason=reason,
                )
            )
        else:
            row.decision, row.outstanding_amount, row.reason = decision, amount, reason
            to_update.append(row)
    ExamEligibility.objects.bulk_create(to_create, batch_size=500)
    ExamEligibility.objects.bulk_update(
        to_update, ["decision", "outstanding_amount", "reason"], batch_size=500
    )
    # bulk_update skips auto_now, so stamp the time explicitly.
    ExamEligibility.objects.filter(pk__in=[r.pk for r in to_update]).update(
        computed_at=timezone.now()
    )
    return len(enrolments)


def record_payment(school, enrolment, amount, *, mode, reference="", user=None, is_demo=False):
    """Applies ``amount`` to the student's oldest unsettled demands first.

    Returns the amount that could not be applied because nothing was owed.
    """
    _, unapplied = apply_payment(
        school, enrolment, amount, mode=mode, reference=reference, user=user, is_demo=is_demo
    )
    return unapplied


@transaction.atomic
def apply_payment(
    school, enrolment, amount, *, mode, reference="", user=None, is_demo=False, demand_ids=()
):
    """Like :func:`record_payment`, but also returns the receipt it issued.

    Demands in ``demand_ids`` are settled first, then the oldest.

    Returns ``(receipt, unapplied)``. The receipt is ``None`` when nothing was
    owed, so no receipt (and no entry in the principal's feed) is created for it.
    """
    remaining = Decimal(amount)
    owed_before = total_outstanding(school, enrolment)
    applied_total = min(remaining, owed_before)
    if applied_total <= ZERO:
        return None, remaining

    receipt = PaymentReceipt.objects.create(
        school=school,
        enrolment=enrolment,
        amount=applied_total,
        mode=mode,
        reference=reference,
        paid_by=user,
        balance_after=owed_before - applied_total,
        is_demo=is_demo,
    )
    demands = list(FeeDemand.objects.filter(school=school, enrolment=enrolment).order_by("due_date", "id"))
    demands.sort(key=lambda demand: demand.pk not in demand_ids)  # stable: chosen ones first
    for demand in demands:
        if remaining <= ZERO:
            break
        owed = demand.outstanding
        if owed <= ZERO:
            continue
        part = min(owed, remaining)
        Payment.objects.create(
            school=school,
            fee_demand=demand,
            receipt=receipt,
            amount=part,
            mode=mode,
            reference=reference,
            recorded_by=user,
            is_demo=is_demo,
        )
        remaining -= part

    applied = Decimal(amount) - remaining
    if applied > ZERO:
        AuditLog.objects.create(
            school=school,
            actor=user,
            action=AuditLog.Action.PAYMENT_RECORDED,
            summary=(
                f"{'Demo payment' if is_demo else 'Payment'} of Rs. {applied} for "
                f"{enrolment.student.full_name}"
            ),
            target_model="schools.Enrolment",
            target_id=str(enrolment.pk),
            after={"amount": str(applied), "mode": mode, "reference": reference},
        )
    return receipt, remaining


def refresh_eligibility(school, enrolment):
    """Recomputes this student's eligibility for every term they are assessed in.

    Called after a payment so a parent who clears the dues is unblocked at once,
    without waiting for someone to press "Compute eligibility".
    """
    terms = Term.objects.filter(
        school=school,
        exam_scheme__academic_year_id=enrolment.academic_year_id,
        exam_scheme__class_levels=enrolment.section.class_level_id,
    ).select_related("exam_scheme")
    for term in terms:
        compute_eligibility(school, term, enrolments=[enrolment])


def total_outstanding(school, enrolment):
    demands = FeeDemand.objects.filter(school=school, enrolment=enrolment)
    return sum((d.outstanding for d in demands), ZERO)


@transaction.atomic
def override_eligibility(decision, user, reason):
    before = {"decision": decision.decision, "overridden": decision.is_overridden}
    decision.overridden_by = user
    decision.override_reason = reason
    decision.overridden_at = timezone.now()
    decision.save(update_fields=["overridden_by", "override_reason", "overridden_at"])
    AuditLog.objects.create(
        school=decision.school,
        actor=user,
        action=AuditLog.Action.ELIGIBILITY_OVERRIDDEN,
        summary=f"Eligibility overridden for {decision.enrolment.student.full_name}",
        target_model="fees.ExamEligibility",
        target_id=str(decision.pk),
        before=before,
        after={"reason": reason},
    )


def send_fee_reminders(school, term):
    """Emails the guardian of every student with fees outstanding for the term.

    Returns (sent, skipped_without_email).
    """
    enrolments = list(scheme_enrolments(school, term))
    outstanding = outstanding_by_enrolment(
        school, [e.id for e in enrolments], term_cutoff(term)
    )
    sent = skipped = 0
    for enrolment in enrolments:
        amount = outstanding[enrolment.id]
        if amount <= ZERO:
            continue
        email = enrolment.student.guardian_email
        if not email:
            skipped += 1
            continue
        decision, _ = decide(school, enrolment.section.class_level.number, amount)
        consequence = (
            "Your ward will not be permitted to sit the examinations until the dues are cleared."
            if decision == ExamEligibility.Decision.BLOCKED
            else "The report card will be withheld until the dues are cleared."
        )
        send_mail(
            subject=f"{school.name}: fee reminder before {term.name}",
            message=(
                f"Dear {enrolment.student.guardian_name or 'Parent/Guardian'},\n\n"
                f"Fees of Rs. {amount} are outstanding for {enrolment.student.full_name} "
                f"({enrolment.section}). {consequence}\n\n"
                f"Please contact the school office if you have already paid.\n\n"
                f"{school.name}"
            ),
            from_email=None,
            recipient_list=[email],
            fail_silently=False,
        )
        sent += 1
    return sent, skipped

def receipt_row(receipt):
    """A receipt as the API reports it. Select ``enrolment__student``,
    ``enrolment__section__class_level`` and ``paid_by`` beforehand."""
    enrolment = receipt.enrolment
    return {
        "id": receipt.pk,
        "student": enrolment.student.full_name,
        "admission_number": enrolment.student.admission_number,
        "section": str(enrolment.section),
        "amount": str(receipt.amount),
        "mode": receipt.mode,
        "mode_label": receipt.get_mode_display(),
        "reference": receipt.reference,
        "paid_by": receipt.paid_by.get_full_name() or receipt.paid_by.username if receipt.paid_by else None,
        "paid_at": receipt.created_at,
        "balance_after": str(receipt.balance_after),
        "fully_paid": receipt.is_fully_paid,
        "is_demo": receipt.is_demo,
    }
