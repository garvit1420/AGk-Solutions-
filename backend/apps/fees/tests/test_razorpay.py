"""Razorpay checkout: order creation and signed-payment verification.

Razorpay's servers are never contacted: ``_request`` is replaced with a fake,
so these tests check our own logic (signature, amount, ownership, idempotency).
"""

import hashlib
import hmac
from decimal import Decimal
from unittest import mock

from django.test import override_settings

from apps.fees.gateway import GatewayError, RazorpayGateway, get_gateway
from apps.fees.models import ExamEligibility, PaymentReceipt
from apps.fees.tests.test_parent_portal import ParentFixtures

SECRET = "test-secret"
SETTINGS = dict(PAYMENT_GATEWAY="razorpay", RAZORPAY_KEY_ID="rzp_test_x", RAZORPAY_KEY_SECRET=SECRET)


def sign(order_id, payment_id, secret=SECRET):
    return hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


@override_settings(**SETTINGS)
class RazorpayTests(ParentFixtures):
    def pay_order(self, parent, enrolment, amount="5000.00", status="paid", paid=None, user=None):
        paise = int(Decimal(amount) * 100)
        return {
            "id": "order_ABC",
            "status": status,
            "amount": paise,
            "amount_paid": paise if paid is None else paid,
            "notes": {"enrolment": str(enrolment.pk), "user": str(user or parent.pk)},
        }

    def verify(self, order, payment_id="pay_1", signature=None):
        with mock.patch.object(RazorpayGateway, "_request", return_value=order):
            return self.client.post(
                "/api/parent/pay/verify/",
                {
                    "order_id": order["id"],
                    "payment_id": payment_id,
                    "signature": signature or sign(order["id"], payment_id),
                },
                format="json",
            )

    def test_missing_keys_is_a_clear_configuration_error(self):
        with override_settings(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET=""):
            from django.core.exceptions import ImproperlyConfigured

            with self.assertRaises(ImproperlyConfigured):
                get_gateway()

    def test_pay_creates_an_order_and_records_nothing_yet(self):
        parent, _ = self.login_as_parent()
        fake = {"id": "order_ABC", "amount": 500000}
        with mock.patch.object(RazorpayGateway, "_request", return_value=fake) as call:
            r = self.client.post(
                "/api/parent/pay/", {"enrolment": self.aarav_en.pk, "amount": "5000.00"}, format="json"
            )
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()["checkout"]
        self.assertEqual(body["order_id"], "order_ABC")
        self.assertEqual(body["key_id"], "rzp_test_x")
        self.assertNotIn("secret", str(body).lower())
        sent = call.call_args.args[2]
        self.assertEqual(sent["amount"], 500000, "rupees are sent as paise")
        self.assertEqual(PaymentReceipt.objects.count(), 0)

    def test_provider_outage_is_reported_and_nothing_is_recorded(self):
        parent, _ = self.login_as_parent()
        with mock.patch.object(RazorpayGateway, "_request", side_effect=GatewayError("down")):
            r = self.client.post("/api/parent/pay/", {"enrolment": self.aarav_en.pk}, format="json")
        self.assertEqual(r.status_code, 502)
        self.assertEqual(PaymentReceipt.objects.count(), 0)

    def test_valid_signed_payment_is_recorded_for_the_amount_razorpay_reports(self):
        parent, _ = self.login_as_parent()
        r = self.verify(self.pay_order(parent, self.aarav_en, "5000.00"))
        self.assertEqual(r.status_code, 201, r.content)
        receipt = PaymentReceipt.objects.get()
        self.assertEqual(receipt.amount, Decimal("5000.00"))
        self.assertEqual(receipt.reference, "pay_1")
        self.assertFalse(receipt.is_demo)
        self.assertEqual(self.eligibility(self.aarav_en).decision, ExamEligibility.Decision.ELIGIBLE)

    def test_wrong_signature_records_nothing(self):
        parent, _ = self.login_as_parent()
        r = self.verify(self.pay_order(parent, self.aarav_en), signature=sign("order_ABC", "pay_1", "wrong"))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(PaymentReceipt.objects.count(), 0)

    def test_unpaid_order_records_nothing(self):
        parent, _ = self.login_as_parent()
        r = self.verify(self.pay_order(parent, self.aarav_en, status="created", paid=0))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(PaymentReceipt.objects.count(), 0)

    def test_same_payment_twice_is_recorded_once(self):
        parent, _ = self.login_as_parent()
        order = self.pay_order(parent, self.aarav_en, "2000.00")
        self.assertEqual(self.verify(order).status_code, 201)
        self.assertEqual(self.verify(order).status_code, 201)
        self.assertEqual(PaymentReceipt.objects.count(), 1)

    def test_cannot_claim_an_order_made_for_another_parent(self):
        parent, _ = self.login_as_parent()
        r = self.verify(self.pay_order(parent, self.aarav_en, user=parent.pk + 999))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(PaymentReceipt.objects.count(), 0)

    def test_cannot_verify_a_payment_for_another_familys_child(self):
        parent, _ = self.login_as_parent()
        r = self.verify(self.pay_order(parent, self.kabir_en))
        self.assertEqual(r.status_code, 404)
        self.assertEqual(PaymentReceipt.objects.count(), 0)

