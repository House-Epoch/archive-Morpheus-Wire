"""Payments package — provider abstraction + config + factory.

Stripe credentials are read from the canonical environment names in every
deployment mode:

    STRIPE_SECRET_KEY       (sk_test_... / sk_live_...) — server only
    STRIPE_PUBLISHABLE_KEY  (pk_test_... / pk_live_...) — browser safe
    STRIPE_WEBHOOK_SECRET   (whsec_...)                  — production webhooks

The former ``STRIPE_TEST_SANDBOX_*`` names remain fallback aliases so existing
test and development environments do not break during migration.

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
SECRET_KEY_ENV = "STRIPE_SECRET_KEY"
PUBLISHABLE_KEY_ENV = "STRIPE_PUBLISHABLE_KEY"
LEGACY_SECRET_KEY_ENV = "STRIPE_TEST_SANDBOX_SECRET"
LEGACY_PUBLISHABLE_KEY_ENV = "STRIPE_TEST_SANDBOX_PUBLISHABLE"
WEBHOOK_SECRET_ENV = "STRIPE_WEBHOOK_SECRET"
PUBLIC_APP_URL_ENVS = (
    "MORPHEUSWIRE_PUBLIC_APP_URL",
    "PUBLIC_APP_URL",
    "RAILWAY_PUBLIC_DOMAIN",
)


def payment_provider() -> str:
    return (os.getenv(PROVIDER_ENV) or "stripe").strip().lower() or "stripe"


def stripe_secret_key() -> str:
    return (
        os.getenv(SECRET_KEY_ENV)
        or os.getenv(LEGACY_SECRET_KEY_ENV)
        or ""
    ).strip()


def stripe_publishable_key() -> str:
    return (
        os.getenv(PUBLISHABLE_KEY_ENV)
        or os.getenv(LEGACY_PUBLISHABLE_KEY_ENV)
        or ""
    ).strip()


def stripe_webhook_secret() -> str:
    return (os.getenv(WEBHOOK_SECRET_ENV) or "").strip()


def public_app_url() -> str:
    """Canonical browser origin used for hosted Stripe return URLs."""
    raw = ""
    for key in PUBLIC_APP_URL_ENVS:
        raw = (os.getenv(key) or "").strip()
        if raw:
            break
    if raw and not raw.startswith(("http://", "https://")):
        raw = f"https://{raw}"
    return raw.rstrip("/")


def payments_enabled() -> bool:
    """True when the selected provider has a matching test or live key pair."""
    if payment_provider() == "stripe":
        secret_key = stripe_secret_key()
        publishable_key = stripe_publishable_key()
        return (
            secret_key.startswith("sk_test_")
            and publishable_key.startswith("pk_test_")
        ) or (
            secret_key.startswith("sk_live_")
            and publishable_key.startswith("pk_live_")
        )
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
    "public_app_url",
    "stripe_publishable_key",
]
