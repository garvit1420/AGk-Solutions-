"""Student fee payments. Razorpay is mocked: nothing leaves the machine."""

import hashlib
import hmac
import json
from datetime import date
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.core.models import SchoolSetting
from apps.exams.tests.college import build_college
from apps.fees.gateway import RazorpayGateway
from apps.fees.models import FeeDemand, GatewayOrder, PaymentReceipt
from apps.schools.models import Enrolment

KEY_SECRET, HOOK_SECRET = "test-key-secret", "test-hook-secret"


class FakeRazorpay:
    """Stands in for the two calls the gateway makes."""

    def __init__(self):
        self.orders = {}

    def __call__(self, method, path, payload=None):
        if method == "POST":
            order_id = f"order_{len(self.orders) + 1}"
            self.orders[order_id] = {"id": order_id, "amount": payload["amount"], "status": "created", "amount_paid": 0}
            return self.orders[order_id]
        return self.orders[path.rsplit("/", 1)[1]]

    def pay(self, order_id):
        self.orders[order_id].update(status="paid", amount_paid=self.orders[order_id]["amount"])


def sign(order_id, payment_id, secret=KEY_SECRET):
    return hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


@override_settings(
    FEATURE_FEES=True,
    PAYMENT_GATEWAY="razorpay",
    RAZORPAY_KEY_ID="rzp_test_dummy",
    RAZORPAY_KEY_SECRET=KEY_SECRET,
    RAZORPAY_WEBHOOK_SECRET=HOOK_SECRET,
)
class StudentPaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        cls.asha, cls.bina = cls.students[:2]
        for student in (cls.asha, cls.bina):
            enrolment = Enrolment.objects.get(student=student)
            for label, amount, due in (("Tuition", "1000.00", date(2026, 8, 1)), ("Exam", "500.00", date(2026, 10, 1))):
                FeeDemand.objects.create(
                    school=cls.school, academic_year=cls.year, enrolment=enrolment,
                    label=label, amount_due=Decimal(amount), due_date=due,
                )

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.force_authenticate(self.asha.user)
        self.razorpay = FakeRazorpay()
        patcher = mock.patch.object(RazorpayGateway, "_request", lambda _, *a, **k: self.razorpay(*a, **k))
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self, **body):
        return self.client.post("/api/me/fees/pay/", body, format="json")

    def verify(self, order_id, payment_id="pay_1", signature=None):
        body = {"order_id": order_id, "payment_id": payment_id, "signature": signature or sign(order_id, payment_id)}
        return self.client.post("/api/me/fees/verify/", body, format="json")

    def webhook(self, order_id, amount, payment_id="pay_1", secret=HOOK_SECRET, event="payment.captured"):
        body = json.dumps(
            {"event": event, "payload": {"payment": {"entity": {"id": payment_id, "order_id": order_id, "amount": amount}}}}
        ).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return APIClient().post(
            "/api/payments/razorpay/webhook/", body, content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature,
        )

    def paid(self):
        return sum(r.amount for r in PaymentReceipt.objects.all())

    def test_list_shows_own_dues_and_test_mode(self):
        body = self.client.get("/api/me/fees/").json()
        self.assertEqual(body["outstanding_paise"], 150000)
        self.assertEqual([d["label"] for d in body["demands"]], ["Tuition", "Exam"])
        self.assertTrue(body["gateway"]["is_test"])
        self.assertNotIn(KEY_SECRET, json.dumps(body))

    def test_the_amount_comes_from_razorpays_order_not_the_request(self):
        order = self.start(amount=20000).json()["checkout"]
        self.assertEqual(order["amount"], 20000)
        self.razorpay.pay(order["order_id"])
        r = self.verify(order["order_id"])
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["receipt"]["amount"], "200.00")
        self.assertEqual(self.client.get("/api/me/fees/").json()["outstanding_paise"], 130000)

    def test_chosen_demands_are_settled_first(self):
        exam = FeeDemand.objects.get(label="Exam", enrolment__student=self.asha)
        order = self.start(demand_ids=[exam.pk]).json()["checkout"]
        self.assertEqual(order["amount"], 50000)
        self.razorpay.pay(order["order_id"])
        self.verify(order["order_id"])
        self.assertEqual(exam.outstanding, 0)

    def test_another_students_demand_and_order_are_not_found(self):
        theirs = FeeDemand.objects.filter(enrolment__student=self.bina).first()
        self.assertEqual(self.start(demand_ids=[theirs.pk]).status_code, 404)
        order = self.start().json()["checkout"]
        self.client.force_authenticate(self.bina.user)
        self.razorpay.pay(order["order_id"])
        self.assertEqual(self.verify(order["order_id"]).status_code, 404)
        self.assertEqual(self.paid(), 0)

    def test_bad_signature_is_rejected(self):
        order = self.start().json()["checkout"]
        self.razorpay.pay(order["order_id"])
        self.assertEqual(self.verify(order["order_id"], signature="0" * 64).status_code, 400)
        self.assertEqual(self.paid(), 0)

    def test_an_unpaid_order_records_nothing(self):
        order = self.start().json()["checkout"]
        self.assertEqual(self.verify(order["order_id"]).status_code, 400)
        self.assertEqual(self.paid(), 0)

    def test_amount_limits(self):
        self.assertEqual(self.start(amount=150001).status_code, 400)
        self.assertEqual(self.start(amount=0).status_code, 400)
        SchoolSetting.objects.create(school=self.school, key="fees.allow_partial", value=False)
        self.assertEqual(self.start(amount=100).status_code, 400)
        self.assertEqual(self.start().status_code, 200)

    def test_duplicate_verify_and_webhook_replay_count_once(self):
        order = self.start().json()["checkout"]
        self.razorpay.pay(order["order_id"])
        first = self.verify(order["order_id"]).json()["receipt"]["id"]
        self.assertEqual(self.verify(order["order_id"]).json()["receipt"]["id"], first)
        for _ in range(2):
            self.assertEqual(self.webhook(order["order_id"], 150000).status_code, 200)
        self.assertEqual((PaymentReceipt.objects.count(), self.paid()), (1, 1500))

    def test_webhook_records_a_payment_the_browser_never_confirmed(self):
        order = self.start().json()["checkout"]
        self.assertEqual(self.webhook(order["order_id"], 150000).status_code, 200)
        self.assertEqual(self.paid(), 1500)
        self.assertEqual(GatewayOrder.objects.get().status, "paid")

    def test_webhook_rejects_a_bad_signature_and_ignores_strangers(self):
        order = self.start().json()["checkout"]
        self.assertEqual(self.webhook(order["order_id"], 150000, secret="wrong").status_code, 400)
        self.assertEqual(self.webhook("order_unknown", 5).status_code, 200)
        self.assertEqual(self.webhook(order["order_id"], 150000, event="refund.created").status_code, 200)
        self.assertEqual(self.paid(), 0)

    def test_receipt_pdf_is_only_for_its_owner(self):
        order = self.start().json()["checkout"]
        self.razorpay.pay(order["order_id"])
        receipt = self.verify(order["order_id"]).json()["receipt"]["id"]
        url = f"/api/me/fees/receipts/{receipt}/pdf/"
        r = self.client.get(url)
        self.assertEqual((r.status_code, r.content[:5]), (200, b"%PDF-"))
        self.client.force_authenticate(self.bina.user)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_simulated_gateway_records_a_demo_payment(self):
        with override_settings(PAYMENT_GATEWAY="simulated"):
            r = self.start(amount=1000)
            self.assertEqual(r.status_code, 201, r.content)
            self.assertTrue(r.json()["receipt"]["is_demo"])

    def test_fees_switched_off_means_not_found(self):
        with override_settings(FEATURE_FEES=False):
            self.assertEqual(self.client.get("/api/me/fees/").status_code, 404)
            self.assertEqual(self.start().status_code, 404)

    def test_results_can_be_held_for_dues_only_when_asked(self):
        self.assertNotEqual(self.client.get("/api/me/semesters/").status_code, 403)
        SchoolSetting.objects.create(school=self.school, key="fees.block_results", value=True)
        self.assertEqual(self.client.get("/api/me/semesters/").status_code, 403)
