"""Fee eligibility, demo payments and reminders."""

from collections import defaultdict
from decimal import Decimal

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.schools.models import Enrolment

from .models import ExamEligibility, FeeDemand, Payment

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


@transaction.atomic
def record_payment(school, enrolment, amount, *, mode, reference="", user=None, is_demo=False):
    """Applies ``amount`` to the student's oldest unsettled demands first.

    Returns the amount that could not be applied because nothing was owed.
    """
    remaining = Decimal(amount)
    demands = FeeDemand.objects.filter(school=school, enrolment=enrolment).order_by("due_date", "id")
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
    return remaining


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
