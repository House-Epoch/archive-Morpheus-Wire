"""Payment provider abstraction.

Every purchase flows through a ``PaymentGateway``. The order lifecycle service
(``core.economy_orders``) and the API layer never import a concrete provider —
they depend only on this interface, so swapping or adding a provider is a matter
of implementing ``PaymentGateway`` and registering it in ``get_payment_gateway``.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class CheckoutRequest:
    """Everything a provider needs to open a checkout for one order."""

    order_id: str
    order_type: str           # 'pack' | 'subscription'
    description: str          # human label, e.g. "Blaze pack" / "Creator plan"
    amount_usd: float
    currency: str = "usd"
    recurring: bool = False   # True for subscription tiers (monthly price)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class CheckoutSession:
    """Provider handle for an opened checkout. ``client_secret`` drives the
    embedded UI; ``session_id`` is what we retrieve later to confirm payment."""

    session_id: str
    client_secret: str | None = None
    url: str | None = None


@dataclass(slots=True)
class CheckoutStatus:
    """Snapshot of a checkout retrieved from the provider during fulfillment."""

    session_id: str
    paid: bool
    payment_id: str | None = None     # PaymentIntent or Subscription id
    customer_id: str | None = None
    status: str | None = None         # raw provider status (debugging)
    provider_fee_usd: float | None = None
    net_revenue_usd: float | None = None
    balance_transaction_id: str | None = None
    invoice_id: str | None = None


@dataclass(slots=True)
class WebhookEvent:
    """Normalized provider webhook event."""

    event_type: str
    session_id: str | None = None
    payment_id: str | None = None
    customer_id: str | None = None
    paid: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


class PaymentError(RuntimeError):
    """Raised when a provider call fails in a way the caller should surface."""


class CheckoutNotFound(PaymentError):
    """The provider no longer has the checkout session for an open order."""


class PaymentGateway(ABC):
    """Provider-agnostic payment operations."""

    name: str = "abstract"

    @property
    @abstractmethod
    def publishable_key(self) -> str:
        """Public client key, safe to expose to the browser."""

    @abstractmethod
    async def create_checkout(self, request: CheckoutRequest) -> CheckoutSession:
        """Open a checkout for an order and return the client-facing handle."""

    @abstractmethod
    async def retrieve_checkout(self, session_id: str) -> CheckoutStatus:
        """Fetch current checkout state so an order can be fulfilled."""

    @abstractmethod
    def verify_webhook(self, payload: bytes, signature: str) -> WebhookEvent:
        """Verify a provider webhook signature and normalize the event.

        Synchronous on purpose: signature verification is pure CPU and runs
        before any awaitable work.
        """


__all__ = [
    "CheckoutRequest",
    "CheckoutSession",
    "CheckoutStatus",
    "WebhookEvent",
    "CheckoutNotFound",
    "PaymentError",
    "PaymentGateway",
]
