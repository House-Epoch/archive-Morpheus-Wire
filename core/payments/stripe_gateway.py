"""Stripe payment gateway (test sandbox).

Implements :class:`PaymentGateway` against Stripe Checkout in embedded mode so
the purchase UI stays inside the studio. Fulfillment is driven by retrieving the
Checkout Session (works without an inbound webhook URL); ``verify_webhook`` is
provided for production where Stripe can reach a public endpoint.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import stripe
from stripe import StripeClient

from core.payments.gateway import (
    CheckoutRequest,
    CheckoutSession,
    CheckoutStatus,
    PaymentError,
    PaymentGateway,
    WebhookEvent,
)

logger = logging.getLogger("core.payments.stripe")


def _attr(obj: Any, key: str) -> Any:
    """Read a field from a Stripe object (supports attr and dict access)."""
    if obj is None:
        return None
    try:
        return obj[key]  # StripeObject is dict-like
    except (KeyError, TypeError):
        return getattr(obj, key, None)


class StripePaymentGateway(PaymentGateway):
    name = "stripe"

    def __init__(
        self,
        *,
        secret_key: str,
        publishable_key: str,
        webhook_secret: str | None = None,
    ) -> None:
        if not secret_key:
            raise PaymentError("Stripe secret key is not configured")
        self._secret_key = secret_key
        self._publishable_key = publishable_key
        self._webhook_secret = webhook_secret or ""
        # Behind a TLS-intercepting egress proxy, the bundled cert won't trust
        # the proxy CA. Honor a CA bundle from the env when one is provided
        # (no-op in production, where direct egress uses the default bundle).
        ca_bundle = next(
            (
                p for p in (
                    os.getenv("STRIPE_CA_BUNDLE"),
                    os.getenv("SSL_CERT_FILE"),
                    os.getenv("REQUESTS_CA_BUNDLE"),
                )
                if p and os.path.exists(p)
            ),
            None,
        )
        if ca_bundle:
            stripe.ca_bundle_path = ca_bundle
        self._client = StripeClient(secret_key)

    @property
    def publishable_key(self) -> str:
        return self._publishable_key

    async def create_checkout(self, request: CheckoutRequest) -> CheckoutSession:
        unit_amount = int(round(request.amount_usd * 100))
        if unit_amount <= 0:
            raise PaymentError(f"invalid amount for order {request.order_id}")

        price_data: dict[str, Any] = {
            "currency": request.currency,
            "product_data": {"name": request.description},
            "unit_amount": unit_amount,
        }
        if request.recurring:
            price_data["recurring"] = {"interval": "month"}

        params: dict[str, Any] = {
            # 'embedded' is the value the default Stripe API version accepts and
            # that @stripe/react-stripe-js EmbeddedCheckout expects. 'embedded_page'
            # is only valid under API version 2026-03-25.dahlia (which we do not
            # pin), where the live API rejects it — verified against the sandbox.
            "ui_mode": "embedded",
            "mode": "subscription" if request.recurring else "payment",
            "line_items": [{"price_data": price_data, "quantity": 1}],
            "redirect_on_completion": "never",
            "metadata": {
                "order_id": request.order_id,
                "order_type": request.order_type,
                "target_id": str(request.metadata.get("target_id") or ""),
            },
        }

        try:
            session = await self._client.checkout.sessions.create_async(params=params)
        except stripe.StripeError as exc:  # pragma: no cover - network/credential errors
            logger.warning("stripe_checkout_create_failed order=%s err=%s", request.order_id, exc)
            raise PaymentError(f"Stripe checkout creation failed: {exc}") from exc

        return CheckoutSession(
            session_id=str(_attr(session, "id") or ""),
            client_secret=_attr(session, "client_secret"),
            url=_attr(session, "url"),
        )

    async def retrieve_checkout(self, session_id: str) -> CheckoutStatus:
        try:
            session = await self._client.checkout.sessions.retrieve_async(session_id)
        except stripe.StripeError as exc:  # pragma: no cover - network/credential errors
            logger.warning("stripe_checkout_retrieve_failed session=%s err=%s", session_id, exc)
            raise PaymentError(f"Stripe checkout retrieval failed: {exc}") from exc

        payment_status = str(_attr(session, "payment_status") or "")
        mode = str(_attr(session, "mode") or "")
        payment_id = _attr(session, "subscription") if mode == "subscription" else _attr(session, "payment_intent")
        return CheckoutStatus(
            session_id=session_id,
            paid=payment_status == "paid",
            payment_id=str(payment_id) if payment_id else None,
            customer_id=(str(_attr(session, "customer")) if _attr(session, "customer") else None),
            status=payment_status or _attr(session, "status"),
        )

    def verify_webhook(self, payload: bytes, signature: str) -> WebhookEvent:
        if not self._webhook_secret:
            raise PaymentError("Stripe webhook secret is not configured")
        try:
            event = stripe.Webhook.construct_event(payload, signature, self._webhook_secret)
        except (ValueError, stripe.SignatureVerificationError) as exc:
            raise PaymentError(f"Stripe webhook verification failed: {exc}") from exc

        event_type = str(event.get("type") or "")
        obj = (event.get("data") or {}).get("object") or {}
        mode = str(obj.get("mode") or "")
        payment_id = obj.get("subscription") if mode == "subscription" else obj.get("payment_intent")
        return WebhookEvent(
            event_type=event_type,
            session_id=obj.get("id"),
            payment_id=str(payment_id) if payment_id else None,
            customer_id=(str(obj.get("customer")) if obj.get("customer") else None),
            paid=str(obj.get("payment_status") or "") == "paid",
            raw=dict(event),
        )


__all__ = ["StripePaymentGateway"]
