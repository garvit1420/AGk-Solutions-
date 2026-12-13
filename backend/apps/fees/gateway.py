"""Where the system hands a parent's payment to a payment provider.

Everything the rest of the code knows about taking money is this one method:
``charge`` returns whether it worked and a transaction reference. Swapping the
provider means adding one class here and setting ``PAYMENT_GATEWAY``.

``SimulatedGateway`` is the only gateway shipped. It approves every charge and
moves **no real money**. Receipts made through it are flagged ``is_demo`` so
they can never be mistaken for real collections, and the parent portal shows a
banner saying so.

A real provider (Razorpay, PayU, ...) needs the school's own merchant account
and keys, and is normally asynchronous: the parent is redirected to the
provider, and the payment is confirmed later by a signed webhook. When adding
one, record the payment from the verified webhook, not from the browser's
return, so a closed tab or a forged redirect cannot lose or invent a payment.
"""

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class ChargeResult:
    success: bool
    reference: str = ""
    message: str = ""


class GatewayError(Exception):
    """The provider could not be reached or rejected the request."""


class SimulatedGateway:
    name = "simulated"
    is_simulated = True
    needs_checkout = False

    def charge(self, *, amount, payer, description):
        return ChargeResult(success=True, reference=f"SIM-{uuid.uuid4().hex[:12].upper()}")


class RazorpayGateway:
    """Razorpay Standard Checkout.

    Flow: the server creates an *order* (``create_order``); the browser opens
    Razorpay's checkout popup for it; on success the browser sends back the
    order id, payment id and a signature. The server then trusts nothing from
    the browser: it checks the signature with the secret key and re-reads the
    order from Razorpay to learn the real amount paid.
    """

    name = "razorpay"
    is_simulated = False
    needs_checkout = True
    API = "https://api.razorpay.com/v1"

    def __init__(self):
        self.key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
        self.key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        if not self.key_id or not self.key_secret:
            raise ImproperlyConfigured(
                "PAYMENT_GATEWAY is 'razorpay' but RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET are not set."
            )
        if settings.DEBUG and not self.key_id.startswith("rzp_test_"):
            raise ImproperlyConfigured("Only rzp_test_ keys may be used while DEBUG is on.")

    def _request(self, method, path, payload=None):
        token = base64.b64encode(f"{self.key_id}:{self.key_secret}".encode()).decode()
        request = urllib.request.Request(
            f"{self.API}{path}",
            data=json.dumps(payload).encode() if payload is not None else None,
            method=method,
            headers={"Authorization": f"Basic {token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310 - fixed https host
                return json.loads(response.read().decode())
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise GatewayError("Could not reach the payment provider.") from exc

    def create_order(self, *, amount, receipt, notes):
        """``amount`` is a Decimal in rupees; Razorpay wants whole paise."""
        paise = int((Decimal(amount) * 100).quantize(Decimal("1")))
        order = self._request(
            "POST",
            "/orders",
            {"amount": paise, "currency": "INR", "receipt": receipt[:40], "notes": notes},
        )
        return {"key_id": self.key_id, "order_id": order["id"], "amount": order["amount"], "currency": "INR"}

    def verify(self, *, order_id, payment_id, signature):
        """Returns the order as Razorpay holds it, or None if the signature is wrong."""
        expected = hmac.new(
            self.key_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, str(signature)):
            return None
        return self._request("GET", f"/orders/{order_id}")


def get_gateway():
    name = getattr(settings, "PAYMENT_GATEWAY", "simulated")
    if name == "simulated":
        return SimulatedGateway()
    if name == "razorpay":
        return RazorpayGateway()
    raise ImproperlyConfigured(
        f"Unknown PAYMENT_GATEWAY '{name}'. Built in: 'simulated', 'razorpay'; add a gateway "
        f"class to apps/fees/gateway.py to support another."
    )
