"""Order lifecycle tests for the payment flow.

These exercise core.economy_orders with an in-memory persistence and a fake
PaymentGateway, so no Stripe network calls happen. They cover the seam that
matters most: an order is fulfilled exactly once, whether fulfillment is driven
by polling (get_order_status) or by a webhook (handle_webhook).
"""
from __future__ import annotations

import asyncio
import uuid

import pytest

from core import economy_orders, economy_subscriptions
from core.payments.gateway import (
    CheckoutNotFound,
    CheckoutSession,
    CheckoutStatus,
    PaymentError,
    WebhookEvent,
)


class FakeGateway:
    name = "fake"

    def __init__(self, *, paid: bool = False) -> None:
        self.paid = paid
        self.status = "open"
        self.missing = False
        self.created: list[str] = []

    @property
    def publishable_key(self) -> str:
        return "pk_test_fake"

    async def create_checkout(self, request):
        self.created.append(request.order_id)
        return CheckoutSession(
            session_id=f"cs_test_{request.order_id}",
            client_secret=f"secret_{request.order_id}",
            url=None,
        )

    async def retrieve_checkout(self, session_id):
        if self.missing:
            raise CheckoutNotFound("gone")
        return CheckoutStatus(
            session_id=session_id,
            paid=self.paid,
            payment_id="pi_test_1" if self.paid else None,
            customer_id="cus_test_1" if self.paid else None,
            status="complete" if self.paid else self.status,
            provider_fee_usd=1.02 if self.paid else None,
            net_revenue_usd=23.97 if self.paid else None,
            balance_transaction_id="txn_test_1" if self.paid else None,
        )

    def verify_webhook(self, payload, signature):
        return WebhookEvent(
            event_type="checkout.session.completed",
            session_id=payload.decode(),
            payment_id="pi_test_wh",
            customer_id="cus_test_wh",
            paid=True,
        )


class FakePersistence:
    def __init__(self) -> None:
        self.packs = {
            "blaze": {
                "id": "blaze",
                "name": "Blaze",
                "price_usd": 24.99,
                "credits": 250.0,
                "active": True,
            }
        }
        self.tiers = {
            "creator": {
                "id": "creator", "name": "Creator", "monthly_price_usd": 59.0,
                "included_credits": 674.0, "api_markup_rate": 1.5, "active": True,
            }
        }
        self.orders: dict[str, dict] = {}
        self.wallet = {"balance_credits": 0.0, "lifetime_purchased": 0.0, "lifetime_granted": 0.0}
        self.subs: list[dict] = []
        self.credit_calls = 0
        self.fulfillment_lock = asyncio.Lock()

    async def get_credit_pack(self, pack_id):
        return self.packs.get(pack_id)

    async def get_subscription_tier(self, tier_id):
        return self.tiers.get(tier_id)

    async def get_active_subscription(self, user_id):
        return self.subs[-1] if self.subs else None

    async def create_payment_order(
        self, user_id, order_type, target_id, *, amount_usd, credits,
        provider="stripe", currency="usd", idempotency_key=None, metadata=None,
    ):
        oid = str(uuid.uuid4())
        row = {
            "id": oid, "user_id": user_id, "order_type": order_type, "target_id": target_id,
            "provider": provider, "amount_usd": amount_usd, "credits": credits,
            "status": "pending", "metadata": metadata or {}, "provider_session_id": None,
            "provider_payment_id": None, "provider_customer_id": None, "credits_granted": None,
        }
        self.orders[oid] = row
        return dict(row)

    async def get_payment_order(self, order_id):
        row = self.orders.get(order_id)
        return dict(row) if row else None

    async def get_payment_order_by_session(self, session_id):
        for row in self.orders.values():
            if row.get("provider_session_id") == session_id:
                return dict(row)
        return None

    async def list_open_payment_orders(self, *, updated_before, limit=50):
        del updated_before
        return [
            dict(row)
            for row in list(self.orders.values())[:limit]
            if row.get("status") in {"pending", "processing"}
        ]

    async def update_payment_order(self, order_id, fields):
        self.orders[order_id].update(fields)
        return dict(self.orders[order_id])

    async def fulfill_payment_order(self, order_id, *, subscription_period_end=None):
        async with self.fulfillment_lock:
            order = self.orders[order_id]
            if order["status"] == "succeeded":
                return {"fulfilled": False, "order": dict(order)}
            if order["order_type"] == "pack":
                txn = await self.credit_credits(
                    order["user_id"],
                    order["credits"],
                    "pack_purchase",
                    reference_id=order_id,
                    reference_kind="payment_order",
                )
            else:
                sub = await self.create_subscription(
                    order["user_id"],
                    order["target_id"],
                    period_end=subscription_period_end or "2099-01-01T00:00:00+00:00",
                    stripe_subscription_id=order.get("provider_payment_id"),
                    stripe_customer_id=order.get("provider_customer_id"),
                )
                txn = await self.credit_credits(
                    order["user_id"],
                    order["credits"],
                    "subscription_grant",
                    reference_id=order_id,
                    reference_kind="payment_order",
                    tier_id=order["target_id"],
                    metadata={"subscription_id": sub["id"]},
                )
            order.update({
                "status": "succeeded",
                "credits_granted": order["credits"],
                "fulfillment_txn_id": txn["id"],
                "completed_at": "2026-08-27T00:00:00+00:00",
            })
            return {"fulfilled": True, "order": dict(order)}

    async def credit_credits(
        self, user_id, credits, kind, *, reference_id=None, reference_kind=None,
        tier_id=None, description=None, metadata=None,
    ):
        self.credit_calls += 1
        self.wallet["balance_credits"] += credits
        if kind == "pack_purchase":
            self.wallet["lifetime_purchased"] += credits
        else:
            self.wallet["lifetime_granted"] += credits
        return {"id": str(uuid.uuid4()), "balance_after": self.wallet["balance_credits"]}

    async def create_subscription(
        self, user_id, tier_id, *, period_end, status="active",
        stripe_subscription_id=None, stripe_customer_id=None, metadata=None,
    ):
        sub = {"id": str(uuid.uuid4()), "user_id": user_id, "tier_id": tier_id, "status": status,
               "current_period_end": period_end, "stripe_subscription_id": stripe_subscription_id,
               "stripe_customer_id": stripe_customer_id}
        self.subs.append(sub)
        return sub


@pytest.fixture
def wired(monkeypatch):
    persistence = FakePersistence()
    gateway = FakeGateway(paid=False)

    monkeypatch.setattr(economy_orders, "get_economy_persistence", lambda: persistence)
    monkeypatch.setattr(economy_orders, "get_payment_gateway", lambda: gateway)
    monkeypatch.setattr(economy_subscriptions, "get_economy_persistence", lambda: persistence)
    return persistence, gateway


def test_pack_checkout_creates_processing_order(wired):
    persistence, gateway = wired
    result = asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "blaze"))

    assert result["client_secret"] == f"secret_{result['order_id']}"
    assert result["publishable_key"] == "pk_test_fake"
    assert result["amount_usd"] == 24.99
    order = persistence.orders[result["order_id"]]
    assert order["status"] == "processing"
    assert order["provider_session_id"] == f"cs_test_{result['order_id']}"
    assert persistence.wallet["balance_credits"] == 0.0  # not granted until paid


def test_pack_fulfillment_grants_credits_and_is_idempotent(wired):
    persistence, gateway = wired
    result = asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "blaze"))
    order_id = result["order_id"]

    gateway.paid = True
    final = asyncio.run(economy_orders.get_order_status("user-1", order_id))
    assert final["status"] == "succeeded"
    assert final["provider_fee_usd"] == 1.02
    assert final["net_revenue_usd"] == 23.97
    assert persistence.wallet["balance_credits"] == 250.0
    assert persistence.credit_calls == 1

    # Re-poll and re-fulfill must not double-credit.
    asyncio.run(economy_orders.get_order_status("user-1", order_id))
    asyncio.run(economy_orders.fulfill_order(order_id))
    assert persistence.wallet["balance_credits"] == 250.0
    assert persistence.credit_calls == 1


def test_unpaid_order_stays_processing(wired):
    persistence, gateway = wired
    result = asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "blaze"))
    status = asyncio.run(economy_orders.get_order_status("user-1", result["order_id"]))
    assert status["status"] == "processing"
    assert persistence.wallet["balance_credits"] == 0.0


@pytest.mark.parametrize(
    ("provider_status", "expected_order_status"),
    [("expired", "cancelled"), ("cancelled", "cancelled"), ("failed", "failed")],
)
def test_terminal_unpaid_checkout_stops_processing(wired, provider_status, expected_order_status):
    persistence, gateway = wired
    result = asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "blaze"))
    gateway.status = provider_status

    final = asyncio.run(economy_orders.get_order_status("user-1", result["order_id"]))

    assert final["status"] == expected_order_status
    assert final["completed_at"]
    assert persistence.wallet["balance_credits"] == 0.0


def test_missing_provider_checkout_fails_order(wired):
    persistence, gateway = wired
    result = asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "blaze"))
    gateway.missing = True

    final = asyncio.run(economy_orders.get_order_status("user-1", result["order_id"]))

    assert final["status"] == "failed"
    assert "no longer available" in final["failure_reason"]
    assert persistence.wallet["balance_credits"] == 0.0


@pytest.mark.parametrize(
    ("provider_status", "expected_status"),
    [("expired", "cancelled"), ("failed", "failed")],
)
def test_stale_order_sweeper_closes_terminal_checkout(
    wired, provider_status, expected_status
):
    persistence, gateway = wired
    result = asyncio.run(
        economy_orders.create_checkout_order("user-1", "pack", "blaze")
    )
    gateway.status = provider_status

    stats = asyncio.run(economy_orders.reconcile_stale_payment_orders())

    assert stats["checked"] == 1
    assert stats[expected_status] == 1
    assert persistence.orders[result["order_id"]]["status"] == expected_status
    assert persistence.wallet["balance_credits"] == 0.0


def test_stale_order_sweeper_fulfills_paid_checkout_once(wired):
    persistence, gateway = wired
    result = asyncio.run(
        economy_orders.create_checkout_order("user-1", "pack", "blaze")
    )
    gateway.paid = True

    first = asyncio.run(economy_orders.reconcile_stale_payment_orders())
    second = asyncio.run(economy_orders.reconcile_stale_payment_orders())

    assert first["succeeded"] == 1
    assert second["checked"] == 0
    assert persistence.orders[result["order_id"]]["status"] == "succeeded"
    assert persistence.credit_calls == 1


def test_stale_order_sweeper_fails_missing_provider_session(wired):
    persistence, _ = wired
    order = asyncio.run(
        persistence.create_payment_order(
            "user-1",
            "pack",
            "blaze",
            amount_usd=24.99,
            credits=250.0,
            provider="fake",
        )
    )

    stats = asyncio.run(economy_orders.reconcile_stale_payment_orders())

    assert stats["failed"] == 1
    assert persistence.orders[order["id"]]["status"] == "failed"
    assert persistence.orders[order["id"]]["completed_at"]


async def test_concurrent_fulfillment_credits_exactly_once(wired):
    persistence, _ = wired
    result = await economy_orders.create_checkout_order("user-1", "pack", "blaze")

    first, second = await asyncio.gather(
        economy_orders.fulfill_order(result["order_id"]),
        economy_orders.fulfill_order(result["order_id"]),
    )

    assert first["status"] == second["status"] == "succeeded"
    assert persistence.credit_calls == 1
    assert persistence.wallet["balance_credits"] == 250.0


def test_subscription_fulfillment_starts_subscription(wired):
    persistence, gateway = wired
    result = asyncio.run(economy_orders.create_checkout_order("user-1", "subscription", "creator"))
    gateway.paid = True
    final = asyncio.run(economy_orders.get_order_status("user-1", result["order_id"]))

    assert final["status"] == "succeeded"
    assert len(persistence.subs) == 1
    sub = persistence.subs[0]
    assert sub["tier_id"] == "creator"
    assert sub["stripe_subscription_id"] == "pi_test_1"  # subscription id captured from checkout
    assert persistence.wallet["balance_credits"] == 674.0  # included credits granted by subscribe()


def test_webhook_fulfills_order(wired):
    persistence, gateway = wired
    result = asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "blaze"))
    session_id = persistence.orders[result["order_id"]]["provider_session_id"]

    out = asyncio.run(economy_orders.handle_webhook(session_id.encode(), "sig"))
    assert out["handled"] is True
    assert persistence.orders[result["order_id"]]["status"] == "succeeded"
    assert persistence.wallet["balance_credits"] == 250.0


def test_invalid_webhook_is_translated_to_order_error(wired, monkeypatch):
    _, gateway = wired

    def reject_webhook(payload, signature):
        raise PaymentError("Stripe webhook verification failed")

    monkeypatch.setattr(gateway, "verify_webhook", reject_webhook)
    with pytest.raises(economy_orders.OrderError, match="verification failed"):
        asyncio.run(economy_orders.handle_webhook(b"{}", "invalid"))


def test_subscriber_pack_quote_is_snapshotted_before_checkout(wired):
    persistence, gateway = wired
    persistence.subs.append(
        {
            "id": str(uuid.uuid4()),
            "user_id": "user-1",
            "tier_id": "creator",
            "status": "active",
            "current_period_end": "2099-01-01T00:00:00+00:00",
        }
    )

    result = asyncio.run(
        economy_orders.create_checkout_order("user-1", "pack", "blaze")
    )
    assert result["amount_usd"] == 24.99
    assert result["credits"] == 286.0
    order = persistence.orders[result["order_id"]]
    assert order["credits"] == 286.0
    assert order["metadata"]["pricing_tier_id"] == "creator"
    assert order["metadata"]["base_credits"] == 250.0

    # The paid order grants its immutable quote even if eligibility changes
    # before Stripe completes.
    persistence.subs[0]["status"] = "cancelled"
    gateway.paid = True
    final = asyncio.run(
        economy_orders.get_order_status("user-1", result["order_id"])
    )
    assert final["credits_granted"] == 286.0
    assert persistence.wallet["balance_credits"] == 286.0


@pytest.mark.parametrize("status", ["past_due", "trialing", "cancelled"])
def test_non_active_subscription_does_not_discount_pack(wired, status):
    persistence, _ = wired
    persistence.subs.append(
        {
            "id": str(uuid.uuid4()),
            "user_id": "user-1",
            "tier_id": "creator",
            "status": status,
            "current_period_end": "2099-01-01T00:00:00+00:00",
        }
    )
    result = asyncio.run(
        economy_orders.create_checkout_order("user-1", "pack", "blaze")
    )
    assert result["credits"] == 250.0


@pytest.mark.parametrize(
    "period_end",
    ["2020-01-01T00:00:00+00:00", "not-a-date", None],
)
def test_non_current_active_subscription_does_not_discount_pack(wired, period_end):
    persistence, _ = wired
    persistence.subs.append(
        {
            "id": str(uuid.uuid4()),
            "user_id": "user-1",
            "tier_id": "creator",
            "status": "active",
            "current_period_end": period_end,
        }
    )
    result = asyncio.run(
        economy_orders.create_checkout_order("user-1", "pack", "blaze")
    )
    assert result["credits"] == 250.0


def test_non_purchasable_target_raises(wired):
    persistence, _ = wired
    persistence.packs["free"] = {"id": "free", "name": "Free", "price_usd": 0.0, "credits": 0.0, "active": True}
    with pytest.raises(economy_orders.OrderError):
        asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "free"))


def test_unknown_pack_raises_not_found(wired):
    with pytest.raises(economy_orders.OrderNotFound):
        asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "nope"))


def test_order_ownership_enforced(wired):
    result = asyncio.run(economy_orders.create_checkout_order("user-1", "pack", "blaze"))
    with pytest.raises(economy_orders.OrderForbidden):
        asyncio.run(economy_orders.get_order_status("intruder", result["order_id"]))


@pytest.fixture
def receipt_capture(monkeypatch):
    """Wire a resolvable buyer email and capture receipt sends."""
    sent: list[dict] = []

    async def _resolve(user_id):
        return f"{user_id}@example.test"

    async def _send(*, to, order):
        sent.append({"to": to, "order": dict(order)})
        return True

    monkeypatch.setattr(economy_orders.email_notifications, "resolve_user_email", _resolve)
    monkeypatch.setattr(
        economy_orders.email_notifications, "send_purchase_receipt_email", _send
    )
    return sent


async def _flush_receipt_tasks() -> None:
    """Receipts are sent off the request path; settle them for assertions."""
    pending = list(economy_orders._receipt_email_tasks)
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


async def test_fulfillment_sends_one_receipt_across_webhook_and_poll(wired, receipt_capture):
    persistence, gateway = wired
    result = await economy_orders.create_checkout_order("user-1", "pack", "blaze")
    session_id = persistence.orders[result["order_id"]]["provider_session_id"]

    await economy_orders.handle_webhook(session_id.encode(), "sig")
    await _flush_receipt_tasks()
    # A duplicate webhook and a late poll both see status=succeeded and
    # return before fulfill_order — no second receipt.
    await economy_orders.handle_webhook(session_id.encode(), "sig")
    gateway.paid = True
    await economy_orders.get_order_status("user-1", result["order_id"])
    await _flush_receipt_tasks()

    assert len(receipt_capture) == 1
    receipt = receipt_capture[0]
    assert receipt["to"] == "user-1@example.test"
    assert receipt["order"]["status"] == "succeeded"
    assert receipt["order"]["credits_granted"] == 250.0


async def test_receipt_email_failure_never_fails_fulfillment(wired, monkeypatch):
    persistence, gateway = wired

    async def _explode(user_id):
        raise RuntimeError("auth admin API down")

    monkeypatch.setattr(economy_orders.email_notifications, "resolve_user_email", _explode)
    result = await economy_orders.create_checkout_order("user-1", "pack", "blaze")
    gateway.paid = True
    final = await economy_orders.get_order_status("user-1", result["order_id"])
    await _flush_receipt_tasks()

    assert final["status"] == "succeeded"
    assert persistence.wallet["balance_credits"] == 250.0
