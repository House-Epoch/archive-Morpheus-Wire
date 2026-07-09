"""Payments package — provider abstraction + config + factory.

New code uses the ``morpheus``/Stripe naming. The Stripe test sandbox keys are
read from the environment the deployment already provides:

    STRIPE_TEST_SANDBOX_SECRET        (sk_test_...)   — server only
    STRIPE_TEST_SANDBOX_PUBLISHABLE   (pk_test_...)   — safe to expose to browser
    STRIPE_WEBHOOK_SECRET             (whsec_...)      — optional, prod webhooks

``MORPHEUS_PAYMENTS_PROVIDER`` selects the provider (default ``stripe``).
"""
from __future__ import annotations

import os

from core.payments.gateway import (
    CheckoutRequest,
    CheckoutSession,
    CheckoutStatus,
    PaymentError,
    PaymentGateway,
    WebhookEvent,
)

PROVIDER_ENV = "MORPHEUS_PAYMENTS_PROVIDER"
SECRET_KEY_ENV = "STRIPE_TEST_SANDBOX_SECRET"
PUBLISHABLE_KEY_ENV = "STRIPE_TEST_SANDBOX_PUBLISHABLE"
WEBHOOK_SECRET_ENV = "STRIPE_WEBHOOK_SECRET"


def payment_provider() -> str:
    return (os.getenv(PROVIDER_ENV) or "stripe").strip().lower() or "stripe"


def stripe_secret_key() -> str:
    return (os.getenv(SECRET_KEY_ENV) or "").strip()


def stripe_publishable_key() -> str:
    return (os.getenv(PUBLISHABLE_KEY_ENV) or "").strip()


def stripe_webhook_secret() -> str:
    return (os.getenv(WEBHOOK_SECRET_ENV) or "").strip()


def payments_enabled() -> bool:
    """True when the selected provider has the credentials it needs."""
    if payment_provider() == "stripe":
        return bool(stripe_secret_key() and stripe_publishable_key())
    return False


_gateway: PaymentGateway | None = None


def get_payment_gateway() -> PaymentGateway | None:
    """Return the configured gateway, or None when payments aren't configured.

    Cached per-process. Tests monkeypatch this (or set ``_gateway``) to inject a
    fake gateway without touching the real Stripe API.
    """
    global _gateway
    if _gateway is not None:
        return _gateway
    if not payments_enabled():
        return None

    provider = payment_provider()
    if provider == "stripe":
        from core.payments.stripe_gateway import StripePaymentGateway

        _gateway = StripePaymentGateway(
            secret_key=stripe_secret_key(),
            publishable_key=stripe_publishable_key(),
            webhook_secret=stripe_webhook_secret() or None,
        )
        return _gateway

    return None


def reset_payment_gateway() -> None:
    """Drop the cached gateway (used by tests / after config changes)."""
    global _gateway
    _gateway = None


__all__ = [
    "CheckoutRequest",
    "CheckoutSession",
    "CheckoutStatus",
    "WebhookEvent",
    "PaymentError",
    "PaymentGateway",
    "get_payment_gateway",
    "reset_payment_gateway",
    "payments_enabled",
    "payment_provider",
    "stripe_publishable_key",
]
