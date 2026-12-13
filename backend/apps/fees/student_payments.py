"""Recording money against a :class:`~apps.fees.models.GatewayOrder`.

The browser's verify call and Razorpay's webhook both end here, so whichever
arrives second finds the order already paid and changes nothing.
"""

import hashlib
import hmac
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditLog

from . import services
from .models import GatewayOrder, Payment, PaymentReceipt

PENNY = Decimal("0.01")


def rupees(paise):
    return (Decimal(paise) / 100).quantize(PENNY)


def audit_order(order, user=None):
    """Ids, amount and state only: never keys or signatures."""
    AuditLog.objects.create(
        school=order.school,
        actor=user,
        action=AuditLog.Action.PAYMENT_ORDER,
        summary=f"Order {order.order_id} {order.status}",
        target_model="fees.GatewayOrder",
        target_id=str(order.pk),
        after={
            "student": order.student_id,
            "order_id": order.order_id,
            "amount_paise": order.amount_paise,
            "status": order.status,
        },
    )


def valid_webhook_signature(body, signature, secret):
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


@transaction.atomic
def record_order_payment(order_pk, payment_id, paise, *, is_demo=False, user=None):
    """Marks the order paid and, for fees, books the receipt. Idempotent."""
    order = GatewayOrder.objects.select_for_update().select_related("school").get(pk=order_pk)
    if order.status == GatewayOrder.Status.PAID:
        return order
    order.status = GatewayOrder.Status.PAID
    order.payment_id = payment_id
    order.paid_at = timezone.now()
    order.amount_paise = paise  # what the provider says was paid
    if order.purpose == GatewayOrder.Purpose.FEES:
        order.receipt = PaymentReceipt.objects.filter(school=order.school, reference=payment_id).first()
        if order.receipt is None:
            order.receipt, unapplied = services.apply_payment(
                order.school,
                order.enrolment,
                rupees(paise),
                mode=Payment.Mode.ONLINE,
                reference=payment_id,
                user=user or order.student.user,
                is_demo=is_demo,
                demand_ids=order.demand_ids,
            )
            services.refresh_eligibility(order.school, order.enrolment)
            if unapplied > 0:  # e.g. paid at the office meanwhile: needs a refund
                AuditLog.objects.create(
                    school=order.school,
                    action=AuditLog.Action.PAYMENT_ORDER,
                    summary=f"Rs. {unapplied} of order {order.order_id} had nothing to settle; refund it",
                    target_model="fees.GatewayOrder",
                    target_id=str(order.pk),
                    after={"student": order.student_id, "unapplied": str(unapplied)},
                )
    order.save()
    audit_order(order, user)
    return order
