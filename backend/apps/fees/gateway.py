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

import uuid
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class ChargeResult:
    success: bool
    reference: str = ""
    message: str = ""


class SimulatedGateway:
    name = "simulated"
    is_simulated = True

    def charge(self, *, amount, payer, description):
        return ChargeResult(success=True, reference=f"SIM-{uuid.uuid4().hex[:12].upper()}")


def get_gateway():
    name = getattr(settings, "PAYMENT_GATEWAY", "simulated")
    if name == "simulated":
        return SimulatedGateway()
    raise ImproperlyConfigured(
        f"Unknown PAYMENT_GATEWAY '{name}'. Only 'simulated' is built in; add a gateway "
        f"class to apps/fees/gateway.py to support another."
    )
