"""Stripe payment gateway.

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


def _settlement_truth(session: Any) -> dict[str, Any]:
    """Extract Stripe's actual balance-transaction fee/net from an expanded session."""
    mode = str(_attr(session, "mode") or "")
    invoice = None
    if mode == "subscription":
        subscription = _attr(session, "subscription")
        invoice = _attr(subscription, "latest_invoice")
        payment_intent = _attr(invoice, "payment_intent")
        charge = _attr(payment_intent, "latest_charge") or _attr(invoice, "charge")
    else:
        payment_intent = _attr(session, "payment_intent")
        charge = _attr(payment_intent, "latest_charge")
    balance_txn = _attr(charge, "balance_transaction")
    if balance_txn is None:
        return {
            "provider_fee_usd": None,
            "net_revenue_usd": None,
            "balance_transaction_id": None,
            "invoice_id": str(_attr(invoice, "id") or "") or None,
        }
    fee = _attr(balance_txn, "fee")
    net = _attr(balance_txn, "net")
    return {
        "provider_fee_usd": round(float(fee) / 100.0, 6) if fee is not None else None,
        "net_revenue_usd": round(float(net) / 100.0, 6) if net is not None else None,
        "balance_transaction_id": str(_attr(balance_txn, "id") or "") or None,
        "invoice_id": str(_attr(invoice, "id") or "") or None,
    }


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

        params = checkout_session_params(request, price_data)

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
            try:
                session = await self._client.checkout.sessions.retrieve_async(
                    session_id,
                    params={
                        "expand": [
                            "payment_intent.latest_charge.balance_transaction",
                            # Stripe caps expansions at four levels. The daily
                            # reconciler follows the subscription invoice to
                            # its PaymentIntent separately.
                            "subscription.latest_invoice",
                        ]
                    },
                )
            except stripe.StripeError:
                # API-version differences can reject a deep invoice expansion.
                # Payment fulfillment must still proceed; the daily
                # reconciliation job will retrieve the fee separately.
                logger.info("stripe_checkout_fee_expand_unavailable session=%s", session_id)
                session = await self._client.checkout.sessions.retrieve_async(session_id)
        except stripe.StripeError as exc:  # pragma: no cover - network/credential errors
            logger.warning("stripe_checkout_retrieve_failed session=%s err=%s", session_id, exc)
            raise PaymentError(f"Stripe checkout retrieval failed: {exc}") from exc

        payment_status = str(_attr(session, "payment_status") or "")
        mode = str(_attr(session, "mode") or "")
        payment_object = (
            _attr(session, "subscription")
            if mode == "subscription"
            else _attr(session, "payment_intent")
        )
        payment_id = _attr(payment_object, "id") or payment_object
        settlement = _settlement_truth(session)
        return CheckoutStatus(
            session_id=session_id,
            paid=payment_status == "paid",
            payment_id=str(payment_id) if payment_id else None,
            customer_id=(str(_attr(session, "customer")) if _attr(session, "customer") else None),
            status=payment_status or _attr(session, "status"),
            **settlement,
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


def checkout_session_params(
    request: CheckoutRequest,
    price_data: dict[str, Any],
) -> dict[str, Any]:
    """Build Stripe Checkout session params for one order.

    Hosted Checkout is the live path: Embedded Checkout creates a session
    but the iframe never completes on app.morpheuswire.io (four live
    orders on 2026-08-26 stayed ``processing`` with a ``cs_live_*`` id
    and no PaymentIntent). Hosted checkout does not need a registered
    embedded domain. Local/dev without a public origin keeps the
    in-studio embedded form.
    """
    from core.payments import public_app_url

    metadata = {
        "order_id": request.order_id,
        "order_type": request.order_type,
        "target_id": str(request.metadata.get("target_id") or ""),
    }
    params: dict[str, Any] = {
        "mode": "subscription" if request.recurring else "payment",
        "line_items": [{"price_data": price_data, "quantity": 1}],
        "metadata": metadata,
        "client_reference_id": request.order_id,
    }
    return_base = public_app_url()
    if return_base:
        params["success_url"] = (
            f"{return_base}/?billing=success"
            f"&order_id={request.order_id}"
            "&session_id={CHECKOUT_SESSION_ID}"
        )
        params["cancel_url"] = f"{return_base}/?billing=cancelled"
    else:
        params["ui_mode"] = "embedded"
        params["redirect_on_completion"] = "never"
    return params


__all__ = ["StripePaymentGateway", "checkout_session_params"]
