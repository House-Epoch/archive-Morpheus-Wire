"""Economy persistence — Supabase CRUD for credit wallets, transactions,
holds, subscriptions, tiers, and packs.

Follows the same mixin pattern as ``persistence/usage.py``.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from persistence.usage import Usage

SUBSCRIPTION_TIERS_TABLE = "morpheuswire_subscription_tiers"
CREDIT_PACKS_TABLE = "morpheuswire_credit_packs"
USER_SUBSCRIPTIONS_TABLE = "morpheuswire_user_subscriptions"
CREDIT_WALLETS_TABLE = "morpheuswire_credit_wallets"
CREDIT_TRANSACTIONS_TABLE = "morpheuswire_credit_transactions"
CREDIT_HOLDS_TABLE = "morpheuswire_credit_holds"
PAYMENT_ORDERS_TABLE = "morpheuswire_payment_orders"

PAYMENT_ORDER_COLUMNS = (
    "id,user_id,order_type,target_id,provider,provider_session_id,"
    "provider_payment_id,provider_customer_id,idempotency_key,amount_usd,"
    "currency,credits,status,failure_reason,credits_granted,fulfillment_txn_id,"
    "metadata,created_at,updated_at,completed_at"
)

WALLET_COLUMNS = "user_id,balance_credits,lifetime_purchased,lifetime_spent,lifetime_granted,updated_at"
TRANSACTION_COLUMNS = (
    "id,user_id,kind,credits,balance_after,reference_id,reference_kind,"
    "tier_id,api_markup_rate,description,metadata,created_at"
)
HOLD_COLUMNS = (
    "id,user_id,pipeline_job_id,hold_credits,status,estimated_cost_usd,"
    "actual_cost_usd,settled_credits,tier_id,api_markup_rate,created_at,settled_at"
)
SUBSCRIPTION_COLUMNS = (
    "id,user_id,tier_id,status,current_period_start,current_period_end,"
    "stripe_subscription_id,stripe_customer_id,metadata,created_at,updated_at"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Economy(Usage):
    """Economy persistence mixin — adds credit/wallet CRUD on top of Usage."""

    # -- Tiers & Packs (read-only reference) ----------------------------------

    async def list_subscription_tiers(self, *, active_only: bool = True) -> list[dict[str, Any]]:
        filters: dict[str, str] = {"order": "display_order.asc"}
        if active_only:
            filters["active"] = "eq.true"
        return await self.select_rows(SUBSCRIPTION_TIERS_TABLE, filters=filters)

    async def get_subscription_tier(self, tier_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            SUBSCRIPTION_TIERS_TABLE,
            filters={"id": f"eq.{tier_id}", "limit": "1"},
        )
        return rows[0] if rows else None

    async def list_credit_packs(self, *, active_only: bool = True) -> list[dict[str, Any]]:
        filters: dict[str, str] = {"order": "display_order.asc"}
        if active_only:
            filters["active"] = "eq.true"
        return await self.select_rows(CREDIT_PACKS_TABLE, filters=filters)

    async def get_credit_pack(self, pack_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            CREDIT_PACKS_TABLE,
            filters={"id": f"eq.{pack_id}", "limit": "1"},
        )
        return rows[0] if rows else None

    # -- Wallet ----------------------------------------------------------------

    async def get_wallet(self, user_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            CREDIT_WALLETS_TABLE,
            filters={"user_id": f"eq.{user_id}", "limit": "1"},
            columns=WALLET_COLUMNS,
        )
        return rows[0] if rows else None

    async def credit_credits(
        self,
        user_id: str,
        credits: float,
        kind: str,
        *,
        reference_id: str | None = None,
        reference_kind: str | None = None,
        tier_id: str | None = None,
        description: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.rpc(
            "economy_credit_credits",
            payload={
                "p_user_id": user_id,
                "p_credits": credits,
                "p_kind": kind,
                "p_reference_id": reference_id,
                "p_reference_kind": reference_kind,
                "p_tier_id": tier_id,
                "p_description": description,
                "p_metadata": metadata or {},
            },
        )

    async def debit_credits(
        self,
        user_id: str,
        credits: float,
        kind: str,
        *,
        reference_id: str | None = None,
        reference_kind: str | None = None,
        tier_id: str | None = None,
        markup_rate: float | None = None,
        description: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.rpc(
            "economy_debit_credits",
            payload={
                "p_user_id": user_id,
                "p_credits": credits,
                "p_kind": kind,
                "p_reference_id": reference_id,
                "p_reference_kind": reference_kind,
                "p_tier_id": tier_id,
                "p_markup_rate": markup_rate,
                "p_description": description,
                "p_metadata": metadata or {},
            },
        )

    # -- Transactions (ledger reads) -------------------------------------------

    async def list_transactions(
        self,
        user_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        kind: str | None = None,
    ) -> list[dict[str, Any]]:
        filters: dict[str, str] = {
            "user_id": f"eq.{user_id}",
            "order": "created_at.desc",
            "limit": str(min(max(1, limit), 500)),
            "offset": str(max(0, offset)),
        }
        if kind:
            filters["kind"] = f"eq.{kind}"
        return await self.select_rows(
            CREDIT_TRANSACTIONS_TABLE,
            filters=filters,
            columns=TRANSACTION_COLUMNS,
        )

    # -- Holds -----------------------------------------------------------------

    async def create_hold(
        self,
        user_id: str,
        pipeline_job_id: str,
        hold_credits: float,
        estimated_cost_usd: float,
        tier_id: str,
        api_markup_rate: float,
    ) -> dict[str, Any]:
        rows = await self.upsert_rows(
            CREDIT_HOLDS_TABLE,
            {
                "user_id": user_id,
                "pipeline_job_id": pipeline_job_id,
                "hold_credits": hold_credits,
                "estimated_cost_usd": estimated_cost_usd,
                "tier_id": tier_id,
                "api_markup_rate": api_markup_rate,
                "status": "held",
            },
            on_conflict="id",
        )
        return rows[0]

    async def get_hold(self, hold_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            CREDIT_HOLDS_TABLE,
            filters={"id": f"eq.{hold_id}", "limit": "1"},
            columns=HOLD_COLUMNS,
        )
        return rows[0] if rows else None

    async def get_active_hold_for_job(self, pipeline_job_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            CREDIT_HOLDS_TABLE,
            filters={
                "pipeline_job_id": f"eq.{pipeline_job_id}",
                "status": "eq.held",
                "limit": "1",
            },
            columns=HOLD_COLUMNS,
        )
        return rows[0] if rows else None

    async def settle_hold(
        self,
        hold_id: str,
        actual_cost_usd: float,
        settled_credits: float,
    ) -> list[dict[str, Any]]:
        return await self.upsert_rows(
            CREDIT_HOLDS_TABLE,
            {
                "id": hold_id,
                "status": "settled",
                "actual_cost_usd": actual_cost_usd,
                "settled_credits": settled_credits,
                "settled_at": _utc_now(),
            },
            on_conflict="id",
        )

    async def release_hold(self, hold_id: str) -> list[dict[str, Any]]:
        return await self.upsert_rows(
            CREDIT_HOLDS_TABLE,
            {
                "id": hold_id,
                "status": "released",
                "actual_cost_usd": 0,
                "settled_credits": 0,
                "settled_at": _utc_now(),
            },
            on_conflict="id",
        )

    # -- Subscriptions ---------------------------------------------------------

    async def get_active_subscription(self, user_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            USER_SUBSCRIPTIONS_TABLE,
            filters={
                "user_id": f"eq.{user_id}",
                "status": "in.(active,trialing,past_due)",
                "order": "created_at.desc",
                "limit": "1",
            },
            columns=SUBSCRIPTION_COLUMNS,
        )
        return rows[0] if rows else None

    async def create_subscription(
        self,
        user_id: str,
        tier_id: str,
        *,
        period_end: str,
        status: str = "active",
        stripe_subscription_id: str | None = None,
        stripe_customer_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        rows = await self.upsert_rows(
            USER_SUBSCRIPTIONS_TABLE,
            {
                "user_id": user_id,
                "tier_id": tier_id,
                "status": status,
                "current_period_start": _utc_now(),
                "current_period_end": period_end,
                "stripe_subscription_id": stripe_subscription_id,
                "stripe_customer_id": stripe_customer_id,
                "metadata": metadata or {},
            },
            on_conflict="id",
        )
        return rows[0]

    async def cancel_subscription(self, subscription_id: str) -> list[dict[str, Any]]:
        return await self.upsert_rows(
            USER_SUBSCRIPTIONS_TABLE,
            {
                "id": subscription_id,
                "status": "cancelled",
                "updated_at": _utc_now(),
            },
            on_conflict="id",
        )

    # -- Payment orders (purchase lifecycle) -----------------------------------

    async def create_payment_order(
        self,
        user_id: str,
        order_type: str,
        target_id: str,
        *,
        amount_usd: float,
        credits: float,
        provider: str = "stripe",
        currency: str = "usd",
        idempotency_key: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        rows = await self.upsert_rows(
            PAYMENT_ORDERS_TABLE,
            {
                "user_id": user_id,
                "order_type": order_type,
                "target_id": target_id,
                "provider": provider,
                "currency": currency,
                "amount_usd": amount_usd,
                "credits": credits,
                "idempotency_key": idempotency_key,
                "status": "pending",
                "metadata": metadata or {},
            },
            on_conflict="id",
        )
        return rows[0]

    async def get_payment_order(self, order_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            PAYMENT_ORDERS_TABLE,
            filters={"id": f"eq.{order_id}", "limit": "1"},
            columns=PAYMENT_ORDER_COLUMNS,
        )
        return rows[0] if rows else None

    async def get_payment_order_by_session(self, session_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            PAYMENT_ORDERS_TABLE,
            filters={"provider_session_id": f"eq.{session_id}", "limit": "1"},
            columns=PAYMENT_ORDER_COLUMNS,
        )
        return rows[0] if rows else None

    async def update_payment_order(
        self,
        order_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        payload = {"updated_at": _utc_now(), **fields}
        rows = await self.update_rows(
            PAYMENT_ORDERS_TABLE,
            filters={"id": f"eq.{order_id}"},
            payload=payload,
        )
        return rows[0]

    # -- Sum job cost for settlement -------------------------------------------

    async def sum_job_cost(self, pipeline_job_id: str) -> float:
        """Sum estimated_cost_usd from token_usage rows for a pipeline job."""
        rows = await self.select_rows(
            "morpheuswire_token_usage",
            filters={
                "usage_job_id": f"eq.{pipeline_job_id}",
                "select": "estimated_cost_usd",
            },
            columns="estimated_cost_usd",
        )
        total = 0.0
        for row in rows:
            try:
                total += float(row.get("estimated_cost_usd") or 0)
            except (TypeError, ValueError):
                pass
        return total
