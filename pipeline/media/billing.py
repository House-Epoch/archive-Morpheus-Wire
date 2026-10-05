"""Atomic post-paid billing at the provider-call boundary.

Stage plans remain estimates and consent records.  Wallet movement belongs to
the canonical provider-call item, so deterministic tails, supplied media and
reused artifacts never require a payable plan or a credit reservation.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.financials import unit_credits_billed
from core.usage_tracking import activate_usage_context, get_current_context
from persistence.runtime import get_persistence_client


PER_ITEM_BILLING_MODE = "per_item"
MEDIA_BILLING_MODE_ENV = "MORPHEUSWIRE_MEDIA_BILLING_MODE"
_STALE_RESERVATION_SECONDS = 15 * 60
_AUTH_NAMESPACE = uuid.UUID("48a9c8cb-f49d-47f0-b5c7-e29884eaf554")


def media_billing_mode() -> str:
    return str(os.getenv(MEDIA_BILLING_MODE_ENV) or "legacy").strip().lower()


def per_item_media_billing_enabled() -> bool:
    return media_billing_mode() == PER_ITEM_BILLING_MODE


def _digest(value: str) -> str:
    text = str(value or "").strip()
    if len(text) == 64 and all(char in "0123456789abcdef" for char in text.lower()):
        return text.lower()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _current_revision(project_dir: Path | str, *, expected_authoring_revision: str | None = None) -> str:
    try:
        from pipeline.storyatom.adapter import current_authoring_revision

        return str(
            current_authoring_revision(
                project_dir,
                expected_authoring_revision=expected_authoring_revision,
            ) or ""
        ).strip()
    except Exception:
        return ""


def _current_fence_token() -> str:
    """The project execution fence token the worker handed this attempt."""
    return str(os.getenv("MORPHEUSWIRE_PROJECT_FENCE_TOKEN") or "").strip()


def _pipeline_job_id(project_id: str) -> str:
    context = get_current_context()
    job_key = (
        str(getattr(context, "run_id", "") or "").strip()
        or str(os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID") or "").strip()
        or "media"
    )
    return f"{project_id}:{job_key}"


def _durable_artifact(
    project_dir: Path,
    artifact_path: Path | str | None,
) -> tuple[Path | None, str]:
    text = str(artifact_path or "").strip()
    if not text:
        return None, ""
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = project_dir / candidate
    try:
        resolved = candidate.resolve()
        resolved.relative_to(project_dir.resolve())
    except (OSError, ValueError):
        return None, ""
    if not resolved.is_file() or resolved.stat().st_size <= 0:
        return None, ""
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return resolved, digest.hexdigest()


def _relative_artifact_path(
    project_dir: Path,
    artifact_path: Path | str | None,
) -> str:
    text = str(artifact_path or "").strip()
    if not text:
        return ""
    candidate = Path(text)
    if not candidate.is_absolute():
        return candidate.as_posix().lstrip("./")
    try:
        return candidate.resolve().relative_to(project_dir.resolve()).as_posix()
    except (OSError, ValueError):
        return ""


class MediaItemBillingError(RuntimeError):
    # Package executors normally isolate one failed render and continue. A
    # billing fence must stop before any later provider call can run unpaid.
    fatal_execution_fence = True


class MediaItemReservationBusy(MediaItemBillingError):
    """One item is still owned by another live/recent attempt.

    This is an item-local wait, not proof that billing authorization for every
    later sibling is invalid.  Package execution records this item and keeps
    rendering unrelated clips; a fenced recovery claim can reconcile it.
    """

    fatal_execution_fence = False


class InsufficientMediaCredits(MediaItemBillingError):
    def __init__(
        self,
        *,
        item_id: str,
        balance_credits: float,
        required_credits: float,
        shortfall_credits: float,
    ) -> None:
        self.item_id = item_id
        self.balance_credits = balance_credits
        self.required_credits = required_credits
        self.shortfall_credits = shortfall_credits
        super().__init__(
            "insufficient_credits: "
            f"item={item_id} balance={balance_credits:g} "
            f"required={required_credits:g} shortfall={shortfall_credits:g}"
        )


@dataclass(frozen=True, slots=True)
class MediaItemRate:
    provider: str
    model: str
    max_cost_usd: float


def media_item_rate(
    stage: str,
    *,
    duration_seconds: float | None = None,
) -> MediaItemRate:
    """Resolve the stage's route and the ceiling ONE item may have to settle.

    Deliberately not the gate estimate's ceiling. The estimate prices the
    primary model because that is the number the user consents to; this one has
    to cover the dearest model the route may fall back to, because settlement
    refuses anything above the reservation and the provider has already been
    paid by then.
    """
    from pipeline.ensemble.spend import (
        SpendAuthorizationError,
        _clip_second_price_ceiling,
        _item_price,
        _stage_route_primary,
        _stage_route_provider,
    )

    normalized = str(stage or "").strip().lower()
    model = str(_stage_route_primary(normalized) or "").strip()
    provider = str(_stage_route_provider(normalized) or "").strip()
    if not model or not provider:
        raise SpendAuthorizationError(
            f"no provider route configured for media stage {normalized or 'unknown'}"
        )
    if normalized == "clips" and duration_seconds is not None:
        per_second = _clip_second_price_ceiling()
        if per_second is not None:
            maximum = round(
                float(per_second) * max(1.0, float(duration_seconds)),
                6,
            )
        else:
            maximum = float(_item_price(normalized))
    else:
        maximum = float(_item_price(normalized))
    return MediaItemRate(
        provider=provider,
        model=model,
        max_cost_usd=maximum,
    )


async def create_media_execution_authorization(
    *,
    project_dir: Path | str,
    stage: str,
    actor_id: str,
    idempotency_key: str,
    estimated_max_usd: float = 0.0,
    authoring_revision: str | None = None,
    defer_authoring_binding: bool = False,
    metadata: dict[str, Any] | None = None,
    persistence: Any | None = None,
) -> dict[str, Any] | None:
    """Persist the gate/retry consent consumed by per-item reservations."""
    if not per_item_media_billing_enabled():
        return None
    root = Path(project_dir)
    project_id = root.name
    revision = str(authoring_revision or "").strip() or _current_revision(
        root,
        expected_authoring_revision=str(authoring_revision or "").strip() or None,
    )
    key = str(idempotency_key or "").strip()
    if not key:
        raise MediaItemBillingError("media execution authorization requires idempotency_key")
    persistence = persistence or get_persistence_client()
    if persistence is None:
        raise MediaItemBillingError("media execution authorization persistence unavailable")
    authorization_id = str(
        uuid.uuid5(
            _AUTH_NAMESPACE,
            f"{project_id}:{stage}:{revision}:{key}",
        )
    )
    return await persistence.create_media_execution_authorization(
        authorization_id=authorization_id,
        project_id=project_id,
        stage=stage,
        authoring_revision=revision,
        actor_id=actor_id,
        estimated_max_usd=estimated_max_usd,
        defer_authoring_binding=defer_authoring_binding,
        idempotency_key=key[:240],
        metadata=metadata,
    )


@dataclass
class MediaItemLease:
    enabled: bool
    should_execute: bool = True
    item_charge_id: str = ""
    lease_token: str = ""
    item_id: str = ""
    stage: str = ""
    max_cost_usd: float = 0.0
    reserved_credits: int = 0
    reconciled_artifact_hash: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    _closed: bool = False

    @contextmanager
    def usage_context(self):
        if not self.enabled or not self.item_charge_id:
            yield
            return
        with ExitStack() as stack:
            stack.enter_context(activate_usage_context(billing_item_id=self.item_charge_id))
            if self.stage == "references" and self.metadata.get("reference_purchase"):
                from pipeline.media.reference_purchase import activate_reference_purchase
                stack.enter_context(activate_reference_purchase(self))
            yield

    async def _routed_usage_cost(self, persistence: Any) -> tuple[float, int, dict[str, Any]]:
        try:
            from core.usage_tracking import get_usage_tracker

            tracker = get_usage_tracker()
            if tracker is not None:
                await tracker.drain_pending()
        except Exception:
            # Cross-process sidecar calls may have already persisted the row;
            # local queue draining is only a latency optimization.
            pass

        rows: list[dict[str, Any]] = []
        for attempt in range(4):
            rows = await persistence.list_media_item_usage_costs(self.item_charge_id)
            if rows:
                break
            if attempt < 3:
                await asyncio.sleep(0.1 * (attempt + 1))
        if not rows:
            raise MediaItemBillingError(
                f"media item usage attribution unavailable: {self.item_id}"
            )
        if self.stage == "references":
            from pipeline.media.reference_purchase import ReferenceBinding, ReferencePurchase
            purchase = ReferencePurchase(persistence, ReferenceBinding.from_lease(self))
            bought = await purchase.step("read")
            if bought.get("state") != "response_received" or bought.get("response_status") != "succeeded":
                raise MediaItemBillingError("reference usage has no original terminal purchase")
            if any((row.get("metadata") or {}).get("reference_purchase_id") != bought["id"]
                or (row.get("metadata") or {}).get("prediction_id") != bought["provider_request_id"]
                or (row.get("request_id") and row["request_id"] != bought["provider_request_id"])
                or row.get("provider") != bought["provider"] or row.get("model") != bought["model"]
                for row in rows):
                raise MediaItemBillingError("reference usage differs from original purchase")

        from core.cost_router import route

        routed = route(rows, rule="job")
        if routed.unpriced_rows:
            raise MediaItemBillingError(
                f"media item usage is unpriceable: {self.item_id}"
            )
        request_ids = [
            str(row.get("request_id") or (row.get("metadata") or {}).get("prediction_id") or "").strip()
            for row in rows
            if str(row.get("request_id") or (row.get("metadata") or {}).get("prediction_id") or "").strip()
        ]
        return (
            float(routed.billable_usd),
            int(routed.credits),
            {
                "cost_basis": routed.basis,
                "usage_row_count": len(rows),
                "provider_request_ids": request_ids,
            },
        )

    async def settle(
        self,
        *,
        actual_cost_usd: float | None = None,
        provider_request_id: str | None = None,
        artifact_content_hash: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if not self.enabled or self._closed or not self.item_charge_id:
            return None
        persistence = get_persistence_client()
        if persistence is None:
            raise MediaItemBillingError("media item settlement persistence unavailable")
        routed_metadata: dict[str, Any] = {}
        if self.stage == "references" and actual_cost_usd is not None:
            raise MediaItemBillingError("reference settlement requires its observed usage ledger")
        if actual_cost_usd is None:
            try:
                actual, settled_credits, routed_metadata = await self._routed_usage_cost(
                    persistence
                )
            except MediaItemBillingError:
                if self.stage == "references":
                    # A bought reference with unknown usage stays unsettled.
                    # The reserved ceiling is never evidence of actual spend.
                    raise
                durable = str(
                    artifact_content_hash or self.reconciled_artifact_hash or ""
                ).strip()
                if not durable:
                    raise
                # Live 0824 clip_scene_0003_0001: the mp4 was already written,
                # then usage rows lagged and settlement aborted the whole
                # video job. Keep the durable media and settle the reserved
                # ceiling so siblings can continue.
                actual = max(0.0, float(self.max_cost_usd or 0.0))
                settled_credits = unit_credits_billed(actual)
                routed_metadata = {
                    "usage_attribution": "deferred_reserved_ceiling",
                    "usage_row_count": 0,
                }
            if not provider_request_id:
                request_ids = routed_metadata.get("provider_request_ids") or []
                provider_request_id = str(request_ids[-1] if request_ids else "") or None
            if self.stage == "references":
                request_ids = routed_metadata.get("provider_request_ids") or []
                if len(set(request_ids)) != 1 or provider_request_id != request_ids[0]:
                    raise MediaItemBillingError("reference settlement differs from its original provider identity")
        else:
            actual = max(0.0, float(actual_cost_usd))
            settled_credits = unit_credits_billed(actual)
        result = await persistence.settle_media_item(
            item_charge_id=self.item_charge_id,
            lease_token=self.lease_token,
            actual_cost_usd=actual,
            settled_credits=settled_credits,
            provider_request_id=provider_request_id,
            artifact_content_hash=artifact_content_hash,
            metadata={
                **self.metadata,
                **routed_metadata,
                **(metadata or {}),
            },
        )
        reason = str((result or {}).get("reason") or "")
        if reason not in {"settled", "already_settled"}:
            raise MediaItemBillingError(
                f"media item settlement failed: {reason or 'unknown'}"
            )
        self._closed = True
        return result

    async def release(
        self,
        reason: str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if not self.enabled or self._closed or not self.item_charge_id:
            return None
        persistence = get_persistence_client()
        if persistence is None:
            raise MediaItemBillingError("media item release persistence unavailable")
        if self.stage == "references" and self.metadata.get("reference_purchase"):
            from pipeline.media.reference_purchase import ReferenceBinding, ReferencePurchase
            purchase = ReferencePurchase(persistence, ReferenceBinding.from_lease(self))
            row = await purchase.step("read")
            if row.get("state") not in {"absent", "prepared"}:
                # A replaceable lease cannot erase an ambiguous/accepted POST.
                return {"reason": "purchase_pending", "item_charge_id": self.item_charge_id}
        result = await persistence.release_media_item(
            item_charge_id=self.item_charge_id,
            lease_token=self.lease_token,
            reason=reason,
            metadata={**self.metadata, **(metadata or {})},
        )
        transition_reason = str((result or {}).get("reason") or "")
        if transition_reason not in {"released", "already_transitioned"}:
            raise MediaItemBillingError(
                f"media item release failed: {transition_reason or 'unknown'}"
            )
        self._closed = True
        return result


def _reservation_is_stale(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - parsed).total_seconds() >= _STALE_RESERVATION_SECONDS


async def reserve_media_item(
    *,
    project_dir: Path | str,
    stage: str,
    item_id: str,
    input_hash: str,
    provider: str,
    model: str,
    max_cost_usd: float,
    durable_artifact_path: Path | str | None = None,
    recover_interrupted_reservation: bool = False,
    metadata: dict[str, Any] | None = None,
    _stale_retry: bool = False,
) -> MediaItemLease:
    """Claim an idempotent execution lease without moving wallet credits.

    The matching settlement charges the actual routed cost only after the
    provider response has produced a durable artifact.  ``reserved_credits``
    remains an upper-bound field for compatibility with older rows; it is not
    removed from the wallet.
    """
    if not per_item_media_billing_enabled():
        return MediaItemLease(enabled=False, item_id=item_id, stage=stage)

    root = Path(project_dir)
    project_id = root.name
    context = get_current_context()
    user_id = (
        str(getattr(context, "user_id", "") or "").strip()
        or str(os.getenv("MORPHEUSWIRE_CURRENT_USER_ID") or "").strip()
    )
    if not user_id:
        raise MediaItemBillingError("media item billing user is unavailable")
    revision = _current_revision(root)
    persistence = get_persistence_client()
    if persistence is None:
        raise MediaItemBillingError("media item billing persistence unavailable")
    charge_metadata = metadata or {}
    director_run_id = ""
    if charge_metadata.get("mode") == "ms.director":
        director_run_id = str(charge_metadata.get("production_run_id") or "").strip()
    authorization = await persistence.get_media_execution_authorization(
        project_id,
        stage,
        authoring_revision=revision,
        production_run_id=director_run_id or None,
    )
    if not authorization:
        raise MediaItemBillingError(
            f"media execution authorization missing: stage={stage} revision={revision or 'missing'}"
        )

    from core.economy import resolve_user_tier

    tier_id, markup_rate = await resolve_user_tier(user_id)
    maximum = max(0.0, float(max_cost_usd))
    reserved_credits = unit_credits_billed(maximum)
    artifact_path = _relative_artifact_path(root, durable_artifact_path)
    _existing_path, preexisting_artifact_hash = _durable_artifact(
        root,
        durable_artifact_path,
    )
    # The project execution fence token names this claim attempt. Only one
    # attempt runs per project at a time, so a lease stamped with a different
    # token was taken by an attempt that no longer runs (a redeploy killed it
    # mid-render, live 2026-09-02 frame 14/18). That lease is recoverable at
    # once; the 15-minute clock below stays for leases with no token.
    fence_token = _current_fence_token() or str(os.getenv("MORPHEUSWIRE_PROJECT_FENCE_TOKEN") or "").strip()
    fence_version = int(os.getenv("MORPHEUSWIRE_PROJECT_FENCE_VERSION") or 0)
    usage_job_id = (
        str(getattr(context, "usage_job_id", "") or "").strip()
        or str(os.getenv("MORPHEUSWIRE_CURRENT_USAGE_JOB_ID") or "").strip()
    )
    billing_metadata = {
        "authoring_revision": revision,
        "billing_mode": PER_ITEM_BILLING_MODE,
        **({"fence_token": fence_token} if fence_token else {}),
        **({"fence_version": fence_version} if fence_version else {}),
        **({"artifact_path": artifact_path} if artifact_path else {}),
        **(
            {"preexisting_artifact_hash": preexisting_artifact_hash}
            if preexisting_artifact_hash
            else {}
        ),
        **(metadata or {}),
    }
    if stage == "references":
        billing_metadata["reference_purchase"] = {
            "project_id": project_id,
            "owner_user_id": user_id,
            "usage_job_id": usage_job_id,
            "source_revision": revision,
            "input_hash": _digest(input_hash),
            "fence_token": fence_token,
            "fence_version": fence_version,
        }
    result = await persistence.reserve_media_item(
        authorization_id=str(authorization.get("id") or ""),
        user_id=user_id,
        pipeline_job_id=_pipeline_job_id(project_id),
        stage=stage,
        item_id=str(item_id),
        input_hash=_digest(input_hash),
        provider=str(provider or ""),
        model=str(model or ""),
        max_cost_usd=maximum,
        reserved_credits=reserved_credits,
        tier_id=tier_id,
        api_markup_rate=markup_rate,
        usage_job_id=usage_job_id or None,
        metadata=billing_metadata,
    )
    reason = str((result or {}).get("reason") or "")
    if reason == "already_settled":
        settled_artifact_missing = False
        if durable_artifact_path:
            durable_path, _artifact_hash = _durable_artifact(
                root,
                durable_artifact_path,
            )
            if durable_path is None:
                # The provider call was already paid and settled, but its
                # output was lost before it reached durable project storage
                # (for example across a container/volume hand-off). Re-run
                # only this item without reserving or charging it again. The
                # closed lease makes settle/release no-ops while the normal
                # executor writes the recovered artifact.
                settled_artifact_missing = True
        return MediaItemLease(
            enabled=True,
            should_execute=settled_artifact_missing,
            item_charge_id=str(result.get("item_charge_id") or ""),
            item_id=item_id,
            stage=stage,
            max_cost_usd=maximum,
            reserved_credits=int(float(result.get("settled_credits") or 0)),
            metadata={
                **billing_metadata,
                **(
                    {"settled_artifact_recovery": True}
                    if settled_artifact_missing
                    else {}
                ),
            },
            _closed=True,
        )
    if reason == "already_reserved":
        reserved = MediaItemLease(
            enabled=True,
            item_charge_id=str(result.get("item_charge_id") or ""),
            lease_token=str(result.get("lease_token") or ""),
            item_id=item_id,
            stage=stage,
            max_cost_usd=maximum,
            reserved_credits=int(
                float(result.get("reserved_credits") or reserved_credits)
            ),
            metadata=billing_metadata,
        )
        durable_path, artifact_hash = _durable_artifact(
            root,
            durable_artifact_path or billing_metadata.get("artifact_path"),
        )
        stored_metadata = (
            result.get("metadata")
            if isinstance(result.get("metadata"), dict)
            else {}
        )
        baseline_hash = str(
            stored_metadata.get("preexisting_artifact_hash") or ""
        ).strip()
        if baseline_hash and artifact_hash == baseline_hash:
            durable_path = None
        if durable_path is not None:
            reserved.should_execute = False
            reserved.reconciled_artifact_hash = artifact_hash
            reserved.metadata.update(
                {
                    "crash_reconciled": True,
                    "artifact_path": artifact_path,
                }
            )
            return reserved
        if stage == "references":
            # Recovery keeps the exact economic item and its purchase slot.
            # It never releases/re-reserves to manufacture fresh POST authority.
            reserved.metadata["reference_purchase_recovery"] = True
            return reserved
        stored_token = str(stored_metadata.get("fence_token") or "").strip()
        held_by_dead_attempt = bool(
            fence_token and stored_token and stored_token != fence_token
        )
        if not _stale_retry and (
            recover_interrupted_reservation
            or held_by_dead_attempt
            or _reservation_is_stale(result.get("reserved_at"))
        ):
            await reserved.release(
                "dead_attempt_reservation_recovered"
                if held_by_dead_attempt
                else "stale_reservation_recovered"
            )
            return await reserve_media_item(
                project_dir=root,
                stage=stage,
                item_id=item_id,
                input_hash=input_hash,
                provider=provider,
                model=model,
                max_cost_usd=maximum,
                durable_artifact_path=durable_artifact_path,
                recover_interrupted_reservation=False,
                metadata=metadata,
                _stale_retry=True,
            )
        raise MediaItemReservationBusy(f"media item already reserved: {item_id}")
    if reason == "insufficient_credits":
        raise InsufficientMediaCredits(
            item_id=item_id,
            balance_credits=float(result.get("balance_credits") or 0),
            required_credits=float(result.get("required_credits") or reserved_credits),
            shortfall_credits=float(result.get("shortfall_credits") or 0),
        )
    if reason != "reserved":
        raise MediaItemBillingError(
            f"media item reservation failed: {reason or 'unknown'}"
        )
    return MediaItemLease(
        enabled=True,
        item_charge_id=str(result.get("item_charge_id") or ""),
        lease_token=str(result.get("lease_token") or ""),
        item_id=item_id,
        stage=stage,
        max_cost_usd=maximum,
        reserved_credits=int(float(result.get("reserved_credits") or reserved_credits)),
        metadata=billing_metadata,
    )


__all__ = [
    "InsufficientMediaCredits",
    "MEDIA_BILLING_MODE_ENV",
    "MediaItemBillingError",
    "MediaItemReservationBusy",
    "MediaItemRate",
    "MediaItemLease",
    "create_media_execution_authorization",
    "media_item_rate",
    "media_billing_mode",
    "per_item_media_billing_enabled",
    "reserve_media_item",
]
