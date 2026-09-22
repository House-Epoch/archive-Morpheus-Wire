"""Economy persistence — Supabase CRUD for credit wallets, transactions,
holds, subscriptions, tiers, and packs.

Follows the same mixin pattern as ``persistence/usage.py``.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from persistence.usage import Usage

logger = logging.getLogger("persistence.economy")

SUBSCRIPTION_TIERS_TABLE = "morpheuswire_subscription_tiers"
CREDIT_PACKS_TABLE = "morpheuswire_credit_packs"
USER_SUBSCRIPTIONS_TABLE = "morpheuswire_user_subscriptions"
CREDIT_WALLETS_TABLE = "morpheuswire_credit_wallets"
CREDIT_TRANSACTIONS_TABLE = "morpheuswire_credit_transactions"
CREDIT_HOLDS_TABLE = "morpheuswire_credit_holds"
MEDIA_EXECUTION_AUTHORIZATIONS_TABLE = "morpheuswire_media_execution_authorizations"


def select_media_execution_authorization(
    rows: list[dict[str, Any]],
    *,
    authoring_revision: str | None = None,
    production_run_id: str | None = None,
) -> dict[str, Any] | None:
    """Pick the grant that actually funds this call.

    A newer legacy retry consent shares the stage and revision. It is not the
    director grant for the production run, and it must not hide that grant.
    """
    revision = str(authoring_revision or "").strip()
    run_id = str(production_run_id or "").strip()
    for row in rows:
        if not isinstance(row, dict):
            continue
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        if run_id:
            if metadata.get("mode") != "ms.director" or metadata.get("production_run_id") != run_id:
                continue
            if bool(row.get("defer_authoring_binding")):
                continue
        elif bool(row.get("defer_authoring_binding")):
            return row
        if not revision or str(row.get("authoring_revision") or "").strip() == revision:
            return row
    return None


MEDIA_ITEM_CHARGES_TABLE = "morpheuswire_media_item_charges"
PAYMENT_ORDERS_TABLE = "morpheuswire_payment_orders"

PAYMENT_ORDER_COLUMNS = (
    "id,user_id,order_type,target_id,provider,provider_session_id,"
    "provider_payment_id,provider_customer_id,idempotency_key,amount_usd,"
    "currency,credits,status,failure_reason,credits_granted,fulfillment_txn_id,"
    "provider_fee_usd,net_revenue_usd,provider_balance_transaction_id,"
    "provider_invoice_id,fee_reconciled_at,metadata,created_at,updated_at,completed_at"
)

WALLET_COLUMNS = "user_id,balance_credits,lifetime_purchased,lifetime_spent,lifetime_granted,updated_at"
TRANSACTION_COLUMNS = (
    "id,user_id,kind,credits,balance_after,reference_id,reference_kind,"
    "tier_id,api_markup_rate,description,metadata,created_at"
)
HOLD_COLUMNS = (
    "id,user_id,pipeline_job_id,hold_credits,status,estimated_cost_usd,"
    "actual_cost_usd,settled_credits,tier_id,api_markup_rate,authoring_revision,"
    "billing_mode,created_at,settled_at"
)
MEDIA_EXECUTION_AUTHORIZATION_COLUMNS = (
    "id,project_id,stage,authoring_revision,actor_id,estimated_max_usd,"
    "defer_authoring_binding,idempotency_key,status,metadata,authorized_at,updated_at"
)
MEDIA_ITEM_CHARGE_COLUMNS = (
    "id,authorization_id,user_id,project_id,pipeline_job_id,stage,item_id,"
    "input_hash,status,provider,model,max_cost_usd,actual_cost_usd,"
    "reserved_credits,settled_credits,tier_id,api_markup_rate,usage_job_id,"
    "provider_request_id,artifact_content_hash,lease_token,attempt_count,"
    "last_failure,metadata,reserved_at,settled_at,created_at,updated_at"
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

    async def apply_incremental_charge(
        self,
        *,
        user_id: str,
        usage_job_id: str,
        project_id: str,
        total_credits_now: int,
        description: str | None = None,
        metadata: dict[str, Any] | None = None,
        tier_id: str | None = None,
        markup_rate: float | None = None,
    ) -> dict[str, Any]:
        """Debit only the not-yet-charged delta for one usage attempt."""
        return await self.rpc(
            "economy_apply_incremental_charge",
            payload={
                "p_user_id": user_id,
                "p_usage_job_id": usage_job_id,
                "p_project_id": project_id,
                "p_total_credits_now": total_credits_now,
                "p_description": description,
                "p_metadata": metadata or {},
                "p_tier_id": tier_id,
                "p_markup_rate": markup_rate,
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

    async def list_all_transactions(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        kind: str | None = None,
        user_id: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[dict[str, Any]]:
        """Every user's ledger rows, newest first — the staff-facing read.

        Deliberately a separate method rather than a nullable ``user_id`` on
        :meth:`list_transactions`: that one is what a customer may see, and it
        must never become callable without a user by accident.
        """
        filters: dict[str, str] = {
            "order": "created_at.desc",
            "limit": str(min(max(1, limit), 1000)),
            "offset": str(max(0, offset)),
        }
        if kind:
            filters["kind"] = f"eq.{kind}"
        if user_id:
            filters["user_id"] = f"eq.{user_id}"
        # Two bounds on one column need PostgREST's `and=` form; one bound is a
        # plain predicate.
        if since and until:
            filters["and"] = f"(created_at.gte.{since},created_at.lte.{until})"
        elif since:
            filters["created_at"] = f"gte.{since}"
        elif until:
            filters["created_at"] = f"lte.{until}"
        return await self.select_rows(
            CREDIT_TRANSACTIONS_TABLE,
            filters=filters,
            columns=TRANSACTION_COLUMNS,
        )

    async def get_project_credit_spend(
        self,
        user_id: str,
        project_id: str,
    ) -> dict[str, Any]:
        """Transaction-authoritative running credit total for one project.

        The aggregate runs in Postgres so it is never truncated by the
        customer transaction page or the usage-history page. A hold debit is
        included immediately; its settlement refund is naturally subtracted
        by the positive ledger row.
        """
        try:
            result = await self.rpc(
                "morpheuswire_project_credit_spend",
                payload={"p_user_id": user_id, "p_project_id": project_id},
            )
            if isinstance(result, dict):
                return result
        except Exception as exc:  # noqa: BLE001 - rolling migration fallback
            logger.info(
                "project_credit_spend_rpc_unavailable project=%s err=%s; using paged ledger",
                project_id,
                exc,
            )

        # Rolling-deploy fallback while the RPC migration reaches Supabase.
        # This remains transaction-authoritative and pages until exhaustion.
        page_size = 500
        offset = 0
        project_rows: list[dict[str, Any]] = []
        while True:
            page = await self.list_transactions(
                user_id,
                limit=page_size,
                offset=offset,
            )
            for row in page:
                metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
                attributed = str(metadata.get("project_id") or "").strip()
                metadata_pipeline_job_id = str(metadata.get("pipeline_job_id") or "").strip()
                reference_id = str(row.get("reference_id") or "").strip()
                reference_kind = str(row.get("reference_kind") or "").strip()
                if not attributed and ":" in metadata_pipeline_job_id:
                    attributed = metadata_pipeline_job_id.split(":", 1)[0]
                elif not attributed and reference_kind == "pipeline_job" and ":" in reference_id:
                    attributed = reference_id.split(":", 1)[0]
                elif not attributed and reference_kind == "project":
                    attributed = reference_id
                if attributed == project_id:
                    project_rows.append(row)
            if len(page) < page_size:
                break
            offset += page_size

        values = [float(row.get("credits") or 0) for row in project_rows]
        debited = sum(-value for value in values if value < 0)
        credited = sum(value for value in values if value > 0)
        return {
            "project_id": project_id,
            "net_credits": max(0.0, -sum(values)),
            "debited_credits": debited,
            "credited_credits": credited,
            "transaction_count": len(project_rows),
        }

    # -- Holds -----------------------------------------------------------------

    async def create_hold(
        self,
        user_id: str,
        pipeline_job_id: str,
        hold_credits: float,
        estimated_cost_usd: float,
        tier_id: str,
        api_markup_rate: float,
        authoring_revision: str | None = None,
        billing_mode: str = "legacy_prepaid",
    ) -> dict[str, Any]:
        revision = str(authoring_revision or "").strip() or None
        rows = await self.upsert_rows(
            CREDIT_HOLDS_TABLE,
            {
                "user_id": user_id,
                "pipeline_job_id": pipeline_job_id,
                "hold_credits": hold_credits,
                "estimated_cost_usd": estimated_cost_usd,
                "tier_id": tier_id,
                "api_markup_rate": api_markup_rate,
                "authoring_revision": revision,
                "billing_mode": str(billing_mode or "legacy_prepaid"),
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

    async def get_active_hold_for_job(
        self,
        pipeline_job_id: str,
        *,
        authoring_revision: str | None = None,
    ) -> dict[str, Any] | None:
        filters = {
            "pipeline_job_id": f"eq.{pipeline_job_id}",
            "status": "eq.held",
            "limit": "1",
        }
        revision = str(authoring_revision or "").strip()
        if revision:
            filters["authoring_revision"] = f"eq.{revision}"
        rows = await self.select_rows(
            CREDIT_HOLDS_TABLE,
            filters=filters,
            columns=HOLD_COLUMNS,
        )
        return rows[0] if rows else None

    # Hold status transitions are filtered PATCHes, never upserts. The old
    # upsert_rows(..., on_conflict="id") could not possibly succeed: a
    # PostgREST upsert is an INSERT with a conflict clause, and the INSERT half
    # must satisfy every NOT NULL column -- user_id, pipeline_job_id,
    # hold_credits, tier_id, api_markup_rate have no defaults and were absent
    # from the partial payload, so Postgres rejected EVERY settle and release
    # with a 23502 before the conflict clause was ever considered. The caller
    # swallowed the error into a warning, which is why the live table held 101
    # rows / 1318 credits with status='held' and not one settled or released
    # row ever written (measured 2026-07-28).
    #
    # The `status=eq.held` filter doubles as an optimistic lock: only the one
    # caller that actually flips the row gets it back, so callers can make the
    # wallet mutation conditional on winning the transition and a concurrent
    # settle/release cannot refund the same hold twice. Zero rows returned
    # means the hold was already transitioned (or never existed) -- callers
    # must treat that as "not mine to refund".

    async def settle_hold(
        self,
        hold_id: str,
        actual_cost_usd: float,
        settled_credits: float,
    ) -> list[dict[str, Any]]:
        return await self.update_rows(
            CREDIT_HOLDS_TABLE,
            payload={
                "status": "settled",
                "actual_cost_usd": actual_cost_usd,
                "settled_credits": settled_credits,
                "settled_at": _utc_now(),
            },
            filters={"id": f"eq.{hold_id}", "status": "eq.held"},
        )

    async def settle_hold_atomic(
        self,
        hold_id: str,
        *,
        actual_cost_usd: float,
        settled_credits: float,
        release: bool = False,
        description: str | None = None,
    ) -> dict[str, Any]:
        """Atomically transition hold, adjust wallet, and append ledger row."""
        return await self.rpc(
            "economy_settle_credit_hold",
            payload={
                "p_hold_id": hold_id,
                "p_actual_cost_usd": actual_cost_usd,
                "p_settled_credits": settled_credits,
                "p_release": release,
                "p_description": description,
            },
        )

    async def settle_postpaid_meter_atomic(
        self,
        hold_id: str,
        *,
        actual_cost_usd: float,
        settled_credits: float,
        release: bool = False,
        description: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Atomically close a post-paid meter and debit only completed work."""
        return await self.rpc(
            "economy_settle_postpaid_meter",
            payload={
                "p_hold_id": hold_id,
                "p_actual_cost_usd": actual_cost_usd,
                "p_settled_credits": settled_credits,
                "p_release": release,
                "p_description": description,
                "p_metadata": metadata or {},
            },
        )

    async def release_hold(self, hold_id: str) -> list[dict[str, Any]]:
        return await self.update_rows(
            CREDIT_HOLDS_TABLE,
            payload={
                "status": "released",
                "actual_cost_usd": 0,
                "settled_credits": 0,
                "settled_at": _utc_now(),
            },
            filters={"id": f"eq.{hold_id}", "status": "eq.held"},
        )

    # -- Per-item media billing -----------------------------------------------

    async def create_media_execution_authorization(
        self,
        *,
        authorization_id: str,
        project_id: str,
        stage: str,
        authoring_revision: str,
        actor_id: str,
        estimated_max_usd: float,
        defer_authoring_binding: bool,
        idempotency_key: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        rows = await self.upsert_rows(
            MEDIA_EXECUTION_AUTHORIZATIONS_TABLE,
            {
                "id": authorization_id,
                "project_id": str(project_id).strip(),
                "stage": str(stage).strip(),
                "authoring_revision": str(authoring_revision or "").strip(),
                "actor_id": str(actor_id).strip(),
                "estimated_max_usd": round(max(0.0, float(estimated_max_usd)), 6),
                "defer_authoring_binding": bool(defer_authoring_binding),
                "idempotency_key": str(idempotency_key).strip(),
                "status": "authorized",
                "metadata": metadata or {},
                "updated_at": _utc_now(),
            },
            on_conflict="project_id,stage,idempotency_key",
        )
        return rows[0]

    async def get_media_execution_authorization(
        self,
        project_id: str,
        stage: str,
        *,
        authoring_revision: str | None = None,
        production_run_id: str | None = None,
    ) -> dict[str, Any] | None:
        filters: dict[str, str] = {
            "project_id": f"eq.{str(project_id).strip()}",
            "stage": f"eq.{str(stage).strip()}",
            "status": "eq.authorized",
            "order": "authorized_at.desc",
            "limit": "10",
        }
        run_id = str(production_run_id or "").strip()
        if run_id:
            filters["metadata->>mode"] = "eq.ms.director"
            filters["metadata->>production_run_id"] = f"eq.{run_id}"
        rows = await self.select_rows(
            MEDIA_EXECUTION_AUTHORIZATIONS_TABLE,
            filters=filters,
            columns=MEDIA_EXECUTION_AUTHORIZATION_COLUMNS,
        )
        return select_media_execution_authorization(
            rows,
            authoring_revision=authoring_revision,
            production_run_id=run_id or None,
        )

    async def reserve_media_item(
        self,
        *,
        authorization_id: str,
        user_id: str,
        pipeline_job_id: str,
        stage: str,
        item_id: str,
        input_hash: str,
        provider: str,
        model: str,
        max_cost_usd: float,
        reserved_credits: int,
        tier_id: str,
        api_markup_rate: float,
        usage_job_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.rpc(
            "economy_reserve_media_item",
            payload={
                "p_authorization_id": authorization_id,
                "p_user_id": user_id,
                "p_pipeline_job_id": pipeline_job_id,
                "p_stage": stage,
                "p_item_id": item_id,
                "p_input_hash": input_hash,
                "p_provider": provider,
                "p_model": model,
                "p_max_cost_usd": max_cost_usd,
                "p_reserved_credits": reserved_credits,
                "p_tier_id": tier_id,
                "p_api_markup_rate": api_markup_rate,
                "p_usage_job_id": usage_job_id,
                "p_metadata": metadata or {},
            },
        )

    async def settle_media_item(
        self,
        *,
        item_charge_id: str,
        lease_token: str,
        actual_cost_usd: float,
        settled_credits: int,
        provider_request_id: str | None = None,
        artifact_content_hash: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.rpc(
            "economy_settle_media_item",
            payload={
                "p_item_charge_id": item_charge_id,
                "p_lease_token": lease_token,
                "p_actual_cost_usd": actual_cost_usd,
                "p_settled_credits": settled_credits,
                "p_provider_request_id": provider_request_id,
                "p_artifact_content_hash": artifact_content_hash,
                "p_metadata": metadata or {},
            },
        )

    async def release_media_item(
        self,
        *,
        item_charge_id: str,
        lease_token: str,
        reason: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.rpc(
            "economy_release_media_item",
            payload={
                "p_item_charge_id": item_charge_id,
                "p_lease_token": lease_token,
                "p_reason": reason,
                "p_metadata": metadata or {},
            },
        )

    async def list_media_item_charges(
        self,
        *,
        project_id: str,
        stage: str | None = None,
        status: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        filters: dict[str, str] = {
            "project_id": f"eq.{str(project_id).strip()}",
            "order": "created_at.asc",
            "limit": str(min(max(1, int(limit)), 1000)),
        }
        if stage:
            filters["stage"] = f"eq.{str(stage).strip()}"
        if status:
            filters["status"] = f"eq.{str(status).strip()}"
        return await self.select_rows(
            MEDIA_ITEM_CHARGES_TABLE,
            filters=filters,
            columns=MEDIA_ITEM_CHARGE_COLUMNS,
        )

    async def get_media_item_charge(
        self,
        item_charge_id: str,
    ) -> dict[str, Any] | None:
        rows = await self.select_rows(
            MEDIA_ITEM_CHARGES_TABLE,
            filters={
                "id": f"eq.{str(item_charge_id).strip()}",
                "limit": "1",
            },
            columns=MEDIA_ITEM_CHARGE_COLUMNS,
        )
        return rows[0] if rows else None

    async def list_media_item_usage_costs(
        self,
        item_charge_id: str,
    ) -> list[dict[str, Any]]:
        """Provider-cost rows attributed to one item billing lease."""
        item_id = str(item_charge_id or "").strip()
        if not item_id:
            return []
        return await self.select_rows(
            "morpheuswire_token_usage",
            filters={
                "billing_item_id": f"eq.{item_id}",
                "order": "created_at.asc",
            },
            columns=(
                "id,billing_item_id,provider,model,request_kind,"
                "canonical_cost_usd,canonical_cost_source,"
                "provider_reported_cost_usd,estimated_cost_usd,"
                "request_id,metadata,created_at"
            ),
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
        """Flip one active/trialing/past_due subscription to ``cancelled``.

        A filtered PATCH, never an upsert: ``user_id``, ``tier_id`` and
        ``current_period_end`` are NOT NULL with no default, and a PostgREST
        upsert is an INSERT whose NOT NULL check runs before the conflict
        clause, so the previous partial upsert failed every cancel with
        23502 and renewals kept charging (2026-09-04 Production Audit, D-5;
        the same class as the settle_hold bug above). Returns the updated
        rows; empty means no row was active for that id.
        """
        clean_id = (subscription_id or "").strip()
        if not clean_id:
            raise ValueError("subscription_id is required")
        return await self.update_rows(
            USER_SUBSCRIPTIONS_TABLE,
            payload={"status": "cancelled", "updated_at": _utc_now()},
            filters={"id": f"eq.{clean_id}", "status": "in.(active,trialing,past_due)"},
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

    async def list_open_payment_orders(
        self,
        *,
        updated_before: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Return a bounded oldest-first batch of stale, non-terminal orders."""
        return await self.select_rows(
            PAYMENT_ORDERS_TABLE,
            filters={
                "status": "in.(pending,processing)",
                "updated_at": f"lt.{updated_before}",
                "order": "updated_at.asc",
                "limit": str(max(1, min(int(limit), 200))),
            },
            columns=PAYMENT_ORDER_COLUMNS,
        )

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

    async def fulfill_payment_order(
        self,
        order_id: str,
        *,
        subscription_period_end: str | None = None,
    ) -> dict[str, Any]:
        """Atomically apply a paid order and return its fulfillment outcome."""
        result = await self.rpc(
            "economy_fulfill_payment_order",
            payload={
                "p_order_id": order_id,
                "p_subscription_period_end": subscription_period_end,
            },
        )
        if not isinstance(result, dict) or not isinstance(result.get("order"), dict):
            raise RuntimeError(f"Invalid payment fulfillment response for order {order_id}")
        return result

    # -- Sum job cost for settlement -------------------------------------------

    # Only the successful attempt is charged to the user. Prior failed /
    # interrupted / canceled attempts for the same run_id are platform loss
    # (error-recovery redos, deploy interrupts, transient requeues).
    BILLABLE_USAGE_JOB_STATUSES = frozenset({"succeeded"})
    PLATFORM_LOSS_USAGE_JOB_STATUSES = frozenset({
        "failed",
        "error",
        "interrupted",
        "canceled",
    })

    async def resolve_usage_job_ids(
        self,
        pipeline_job_id: str,
        *,
        statuses: frozenset[str] | set[str] | None = None,
        since: str | None = None,
    ) -> list[str]:
        """Map a hold's composite pipeline job key to usage_jobs UUIDs.

        Holds are keyed by ``"{project_id}:{job_key}"`` (sidecar preflight),
        while token_usage rows carry a ``usage_job_id`` UUID pointing at the
        usage_jobs row the worker opened via ``start_job(run_id=job_key)``.
        The join is (project_id, run_id) — retries open a fresh usage_jobs
        row per attempt with the same run_id.

        When *statuses* is set, only matching usage_jobs rows are returned
        (used to charge succeeded attempts and log failed redos as loss).
        """
        composite = str(pipeline_job_id or "").strip()
        if ":" not in composite:
            return []
        project_id, _, run_id = composite.partition(":")
        if not project_id or not run_id:
            return []
        filters: dict[str, str] = {
            "project_id": f"eq.{project_id}",
            "run_id": f"eq.{run_id}",
        }
        # `run_id` is the job_key -- a stable per-phase string like
        # "video_generation" -- so (project_id, run_id) matches EVERY run of
        # that stage the project has ever had, not just the one being settled.
        # Re-running a stage therefore summed runs 1..N and charged the user
        # for all of them again, compounding linearly with each regenerate.
        # `since` is the settling hold's created_at: usage recorded before the
        # hold was placed belongs to an earlier run that already settled.
        since_text = str(since or "").strip()
        if since_text:
            filters["created_at"] = f"gte.{since_text}"
        rows = await self.select_rows(
            "morpheuswire_usage_jobs",
            filters=filters,
            columns="id,status",
        )
        out: list[str] = []
        for row in rows:
            job_id = row.get("id")
            if not job_id:
                continue
            if statuses is not None:
                status = str(row.get("status") or "").strip().lower()
                if status not in statuses:
                    continue
            out.append(str(job_id))
        return out

    async def _select_all_token_usage(
        self,
        *,
        filters: dict[str, str],
        columns: str,
        page_size: int = 1000,
    ) -> list[dict[str, Any]]:
        """Every matching token_usage row, paged past PostgREST's 1,000-row cap.

        A single select silently truncated runs with more than 1,000
        priced calls, so settlement summed a prefix of the ledger and
        under-billed the rest (2026-09-04 Production Audit, L-7).
        """
        rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            page = await self.select_rows(
                "morpheuswire_token_usage",
                filters={
                    **filters,
                    "order": "created_at.asc,id.asc",
                    "limit": str(page_size),
                    "offset": str(offset),
                },
                columns=columns,
            )
            rows.extend(page)
            if len(page) < page_size:
                return rows
            offset += page_size

    async def _sum_token_cost_for_usage_jobs(self, usage_job_ids: list[str]) -> float:
        ids = [str(j).strip() for j in usage_job_ids if str(j or "").strip()]
        if not ids:
            return 0.0
        rows = await self._select_all_token_usage(
            filters={"usage_job_id": f"in.({','.join(ids)})"},
            columns="canonical_cost_usd,estimated_cost_usd",
        )
        total = 0.0
        for row in rows:
            try:
                value = row.get("canonical_cost_usd")
                total += float(value if value is not None else row.get("estimated_cost_usd") or 0)
            except (TypeError, ValueError):
                pass
        return total

    async def _token_costs_for_usage_jobs(self, usage_job_ids: list[str]) -> list[dict[str, Any]]:
        """Per-generation billable rows: {"cost_usd", "request_kind"}.

        Settlement bills media units per generation but text by aggregate, so
        it needs the request_kind alongside the cost -- see
        core.financials.unit_credits_billed.
        """
        ids = [str(j).strip() for j in usage_job_ids if str(j or "").strip()]
        if not ids:
            return []
        rows = await self._select_all_token_usage(
            filters={"usage_job_id": f"in.({','.join(ids)})"},
            columns=(
                "provider,model,canonical_cost_usd,canonical_cost_source,"
                "provider_reported_cost_usd,estimated_cost_usd,"
                "request_kind,metadata,project_id,billing_item_id"
            ),
        )
        units: list[dict[str, Any]] = []
        for row in rows:
            try:
                value = row.get("canonical_cost_usd")
                cost = float(value if value is not None else row.get("estimated_cost_usd") or 0)
            except (TypeError, ValueError):
                continue
            source = str(row.get("canonical_cost_source") or "").strip().lower()
            provider_reported = row.get("provider_reported_cost_usd")
            # Invoice-reconciled cost is also observed provider truth for the
            # router's reported-vs-estimated distinction. Older rows without
            # source metadata keep their explicit provider amount when present.
            if source == "invoice_reconciled":
                provider_reported = value
            estimated = row.get("estimated_cost_usd")
            if source == "rate_card_estimate":
                estimated = value
                provider_reported = None
            units.append(
                {
                    "cost_usd": cost,
                    "provider_reported_cost_usd": (
                        float(provider_reported)
                        if provider_reported is not None
                        else None
                    ),
                    "estimated_cost_usd": estimated,
                    "provider": str(row.get("provider") or "").strip().lower(),
                    "model": str(row.get("model") or "").strip(),
                    "request_kind": str(row.get("request_kind") or "").strip().lower(),
                    "metadata": row.get("metadata") if isinstance(row.get("metadata"), dict) else {},
                    "project_id": str(row.get("project_id") or "").strip(),
                    "billing_item_id": str(row.get("billing_item_id") or "").strip(),
                }
            )
        return units

    async def list_durable_usage_unit_costs(
        self,
        usage_job_id: str,
        project_id: str,
    ) -> list[dict[str, Any]]:
        """Priced calls whose output survived a failed pipeline attempt.

        A failed stage can still finish and upload useful images or clips
        before a later item fails. Those durable outputs belong to the user
        and their provider charges must settle; calls with no Storage-backed
        output remain platform loss.
        """
        units = await self._token_costs_for_usage_jobs([usage_job_id])
        if not units:
            return []
        # The concrete Supabase runtime implements Assets as a subclass of
        # Economy. Keep the guard for isolated tests and older deployments.
        list_assets = getattr(self, "list_project_assets", None)
        if not callable(list_assets):
            return []
        assets = await list_assets(project_id)

        def normalized(value: Any) -> str:
            return str(value or "").strip().replace("\\", "/").lstrip("./").lower()

        durable_paths = {
            normalized(row.get("logical_path"))
            for row in assets
            if normalized(row.get("logical_path"))
        }
        out: list[dict[str, Any]] = []
        for unit in units:
            if unit.get("project_id") and unit.get("project_id") != project_id:
                continue
            metadata = unit.get("metadata") if isinstance(unit.get("metadata"), dict) else {}
            output_path = normalized(metadata.get("output_asset_path"))
            if not output_path:
                continue
            candidate_paths = {output_path}
            # Page providers first write a handler scratch file named
            # ``page_0001_page_gen.png``; the workflow then promotes it to the
            # authored page CID at ``comic/pages/page_0001.png``. Preserve
            # that exact CID mapping so cancel/failure settlement recognizes
            # the durable final page without treating arbitrary images as
            # billable output.
            frame_id = normalized(metadata.get("frame_id"))
            if unit.get("request_kind") == "image" and frame_id.endswith("_page"):
                page_id = frame_id.removesuffix("_page")
                if page_id.startswith("page_"):
                    candidate_paths.add(f"comic/pages/{page_id}.png")
            if candidate_paths & durable_paths or any(
                candidate.endswith(f"/{path}") or path.endswith(f"/{candidate}")
                for candidate in candidate_paths
                for path in durable_paths
            ):
                out.append(unit)
        return out

    async def list_usage_unit_costs(self, usage_job_id: str) -> list[dict[str, Any]]:
        """Provider-cost rows for one worker-confirmed successful attempt.

        This exact-id reader deliberately does not re-check usage_jobs.status:
        the terminal worker is the authority calling settlement, and a failed
        best-effort status PATCH must not turn real provider spend into a full
        wallet refund.
        """
        return await self._token_costs_for_usage_jobs([usage_job_id])

    async def list_job_unit_costs(
        self,
        pipeline_job_id: str,
        *,
        since: str | None = None,
    ) -> list[dict[str, Any]]:
        """Billable per-generation rows for a pipeline job.

        Same resolution rules as :meth:`sum_job_cost` -- only succeeded
        usage_jobs count; error-recovery redos are platform loss.
        """
        usage_job_ids = await self._resolve_billable_usage_job_ids(pipeline_job_id, since=since)
        return await self._token_costs_for_usage_jobs(usage_job_ids)

    async def _resolve_billable_usage_job_ids(
        self,
        pipeline_job_id: str,
        *,
        since: str | None = None,
    ) -> list[str]:
        usage_job_ids = await self.resolve_usage_job_ids(
            pipeline_job_id,
            statuses=self.BILLABLE_USAGE_JOB_STATUSES,
            since=since,
        )
        if usage_job_ids:
            return usage_job_ids
        # Raw UUID path: only bill if that usage_job itself is billable.
        raw = str(pipeline_job_id or "").strip()
        if not raw or ":" in raw:
            return []
        rows = await self.select_rows(
            "morpheuswire_usage_jobs",
            filters={"id": f"eq.{raw}", "limit": "1"},
            columns="id,status",
        )
        if rows:
            status = str(rows[0].get("status") or "").strip().lower()
            return [raw] if status in self.BILLABLE_USAGE_JOB_STATUSES else []
        # Unknown row (tests \ legacy): treat raw id as billable.
        return [raw]

    async def sum_job_cost(
        self,
        pipeline_job_id: str,
        *,
        since: str | None = None,
    ) -> float:
        """Sum **billable** API cost for a pipeline job (succeeded usage_jobs).

        Accepts either a composite ``"{project_id}:{job_key}"`` key (the hold
        namespace) or a raw usage_jobs UUID. Composite keys resolve to
        usage_jobs UUIDs first — token_usage.usage_job_id is a UUID FK.

        Error-recovery redos (failed / interrupted / canceled attempts) are
        excluded here and counted via :meth:`sum_job_loss_cost` instead so
        users are not charged for recoveries.
        """
        usage_job_ids = await self.resolve_usage_job_ids(
            pipeline_job_id,
            statuses=self.BILLABLE_USAGE_JOB_STATUSES,
            since=since,
        )
        if not usage_job_ids:
            # Raw UUID path: only bill if that usage_job itself is billable.
            raw = str(pipeline_job_id or "").strip()
            if raw and ":" not in raw:
                rows = await self.select_rows(
                    "morpheuswire_usage_jobs",
                    filters={"id": f"eq.{raw}", "limit": "1"},
                    columns="id,status",
                )
                if rows:
                    status = str(rows[0].get("status") or "").strip().lower()
                    if status in self.BILLABLE_USAGE_JOB_STATUSES:
                        usage_job_ids = [raw]
                else:
                    # Unknown row (tests / legacy): treat raw id as billable.
                    usage_job_ids = [raw]
        return await self._sum_token_cost_for_usage_jobs(usage_job_ids)

    async def sum_job_loss_cost(
        self,
        pipeline_job_id: str,
        *,
        since: str | None = None,
    ) -> float:
        """Sum platform-loss API spend for failed / interrupted / canceled redos."""
        usage_job_ids = await self.resolve_usage_job_ids(
            pipeline_job_id,
            statuses=self.PLATFORM_LOSS_USAGE_JOB_STATUSES,
            since=since,
        )
        if not usage_job_ids:
            raw = str(pipeline_job_id or "").strip()
            if raw and ":" not in raw:
                rows = await self.select_rows(
                    "morpheuswire_usage_jobs",
                    filters={"id": f"eq.{raw}", "limit": "1"},
                    columns="id,status",
                )
                if rows:
                    status = str(rows[0].get("status") or "").strip().lower()
                    if status in self.PLATFORM_LOSS_USAGE_JOB_STATUSES:
                        usage_job_ids = [raw]
        return await self._sum_token_cost_for_usage_jobs(usage_job_ids)

    async def sum_job_total_api_cost(self, pipeline_job_id: str) -> float:
        """Sum all API spend for a run (billable + platform loss)."""
        usage_job_ids = await self.resolve_usage_job_ids(pipeline_job_id)
        if not usage_job_ids:
            raw = str(pipeline_job_id or "").strip()
            if raw:
                usage_job_ids = [raw]
        return await self._sum_token_cost_for_usage_jobs(usage_job_ids)

    # -- Per-user usage (jobs + token totals for the Usage panel) ---------------

    async def get_monthly_usage_summary(self, user_id: str) -> dict[str, Any]:
        """Unpaged ledger totals; unavailable accounting must not become zero."""
        result = await self.rpc(
            "morpheuswire_monthly_usage_summary", payload={"p_user_id": user_id}
        )
        required = {"month_jobs", "month_credits", "month_cost_usd", "pending_credits"}
        if not isinstance(result, dict) or not required.issubset(result):
            raise RuntimeError("Monthly usage accounting is unavailable")
        return result

    async def list_usage_jobs_for_user(
        self,
        user_id: str,
        *,
        limit: int = 25,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Pipeline-run usage jobs for one user, newest first.

        Only top-level ``pipeline_run`` rows — child media/LLM jobs roll up
        under the parent via token_usage.usage_job_id.
        """
        return await self.select_rows(
            "morpheuswire_usage_jobs",
            filters={
                "user_id": f"eq.{user_id}",
                "job_type": "eq.pipeline_run",
                "order": "started_at.desc",
                "limit": str(min(max(1, limit), 100)),
                "offset": str(max(0, offset)),
            },
            columns=(
                "id,project_id,run_id,job_type,phase,status,started_at,"
                "completed_at,duration_ms,estimated_cost_usd,metadata"
            ),
        )

    async def sum_token_usage_by_job(self, usage_job_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Aggregate token_usage rows per usage_job_id: calls, tokens, cost."""
        totals: dict[str, dict[str, Any]] = {}
        clean_ids = [str(i).strip() for i in usage_job_ids if str(i or "").strip()]
        if not clean_ids:
            return totals
        rows = await self._select_all_token_usage(
            filters={"usage_job_id": f"in.({','.join(clean_ids)})"},
            columns="usage_job_id,input_tokens,output_tokens,reasoning_tokens,total_tokens,canonical_cost_usd,estimated_cost_usd,request_kind",
        )
        for row in rows:
            job_id = str(row.get("usage_job_id") or "")
            if not job_id:
                continue
            bucket = totals.setdefault(job_id, {
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
                "media_calls": 0,
                "cost_usd": 0.0,
            })
            bucket["calls"] += 1
            for key in ("input_tokens", "output_tokens", "reasoning_tokens", "total_tokens"):
                try:
                    bucket[key] += int(row.get(key) or 0)
                except (TypeError, ValueError):
                    pass
            if str(row.get("request_kind") or "") in ("image", "video", "audio"):
                bucket["media_calls"] += 1
            try:
                value = row.get("canonical_cost_usd")
                bucket["cost_usd"] += float(
                    value if value is not None else row.get("estimated_cost_usd") or 0
                )
            except (TypeError, ValueError):
                pass
        return totals

    async def list_holds_for_user(self, user_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        return await self.select_rows(
            CREDIT_HOLDS_TABLE,
            filters={
                "user_id": f"eq.{user_id}",
                "order": "created_at.desc",
                "limit": str(min(max(1, limit), 500)),
            },
            columns=HOLD_COLUMNS,
        )

    async def list_all_holds_for_user(self, user_id: str) -> list[dict[str, Any]]:
        """All hold rows for accurate usage attribution and pending totals."""
        page_size = 500
        offset = 0
        rows: list[dict[str, Any]] = []
        while True:
            page = await self.select_rows(
                CREDIT_HOLDS_TABLE,
                filters={
                    "user_id": f"eq.{user_id}",
                    "order": "created_at.desc",
                    "limit": str(page_size),
                    "offset": str(offset),
                },
                columns=HOLD_COLUMNS,
            )
            rows.extend(page)
            if len(page) < page_size:
                break
            offset += page_size
        return rows

    async def get_project_names(self, project_ids: list[str]) -> dict[str, str]:
        clean_ids = [str(i).strip() for i in project_ids if str(i or "").strip()]
        if not clean_ids:
            return {}
        rows = await self.select_rows(
            "morpheuswire_projects",
            filters={"id": f"in.({','.join(clean_ids)})"},
            columns="id,name",
        )
        return {str(row.get("id")): str(row.get("name") or "") for row in rows if row.get("id")}
