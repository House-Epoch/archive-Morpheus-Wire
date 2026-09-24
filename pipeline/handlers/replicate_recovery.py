"""Reconcile an uncertain Replicate create before another billable POST.

Replicate can create a prediction and still answer the caller with a 502. The
provider's predictions list is the only read path for that accepted request.
Match the exact model and input within the durable media item's reservation
window; never infer ownership from a prompt fragment or a worker-local file.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import NAMESPACE_URL, uuid5


class ProviderOutcomeUncertain(RuntimeError):
    """A create might have succeeded; a replacement POST is not authorized."""


def input_digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _time(value: Any) -> datetime:
    parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Provider/reservation timestamp has no timezone")
    return parsed.astimezone(timezone.utc)


def choose_existing(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Reuse a unique delivered answer or a unique live attempt.

    Several identical successful predictions indicate a prior duplicate bill.
    They require explicit diagnosis; choosing arbitrarily would hide it.
    """
    successful = [row for row in rows if row.get("status") == "succeeded" and row.get("output") and not row.get("data_removed")]
    if len(successful) > 1:
        raise ProviderOutcomeUncertain("Multiple matching paid predictions exist")
    if successful:
        return successful[0]
    active = [row for row in rows if row.get("status") in {"starting", "processing"}]
    if len(active) > 1:
        raise ProviderOutcomeUncertain("Multiple matching live predictions exist")
    if active:
        return active[0]
    expired = [row for row in rows if row.get("status") == "succeeded" and row.get("data_removed")]
    if expired:
        raise ProviderOutcomeUncertain("Matching paid prediction output has expired upstream")
    if any(row.get("status") == "succeeded" for row in rows):
        raise ProviderOutcomeUncertain("Matching paid prediction has no recoverable output")
    terminal = [row for row in rows if row.get("status") in {"failed", "canceled", "aborted"}]
    if terminal:
        return max(terminal, key=lambda row: _time(row.get("created_at")))
    return None


async def reservation_window(persistence: Any, billing_item_id: str) -> tuple[datetime, str, set[str]]:
    """Earliest matching charge in the current hour, including a prior lease.

    A worker restart can replace the reservation row. The project, stage,
    exact package item and authoring input hash fence the predecessor search.
    """
    rows = await persistence.select_rows("morpheuswire_media_item_charges", filters={
        "id": "eq." + billing_item_id, "limit": "1",
    }, columns="project_id,stage,item_id,input_hash,reserved_at,created_at")
    if len(rows) != 1:
        raise ProviderOutcomeUncertain("Current media reservation is unavailable")
    charge = rows[0]
    predecessors = await persistence.select_rows("morpheuswire_media_item_charges", filters={
        "project_id": "eq." + str(charge["project_id"]),
        "stage": "eq." + str(charge["stage"]),
        "item_id": "eq." + str(charge["item_id"]),
        "input_hash": "eq." + str(charge["input_hash"]),
        "order": "reserved_at.asc", "limit": "50",
    }, columns="id,reserved_at,created_at")
    if not predecessors:
        raise ProviderOutcomeUncertain("Media reservation history is unavailable")
    # Releasing an item resets reserved_at to NULL, but its original create
    # time remains durable. Include that earlier frontier so a replacement
    # lease cannot hide an ambiguous paid POST from provider reconciliation.
    earliest = min(_time(value) for row in predecessors
                   for value in (row.get("created_at"), row.get("reserved_at")) if value)
    charge_ids = {str(row["id"]) for row in predecessors}
    # Replicate API output is retained for one hour; an older unknown response
    # cannot safely be regenerated just because the listing no longer shows it.
    if earliest < datetime.now(timezone.utc) - timedelta(minutes=58):
        raise ProviderOutcomeUncertain("Earlier provider outcome exceeds recovery retention")
    return earliest - timedelta(seconds=3), str(charge["project_id"]), charge_ids


async def prior_create_receipts(
    persistence: Any, *, project_id: str, model: str,
    pred_input: dict[str, Any], since: datetime, legacy_asset_id: str = "",
    charge_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Find durable accepted/uncertain POSTs for this exact provider input."""
    rows: list[dict[str, Any]] = []
    for api_name in ("predictions.intent", "predictions.create"):
        found = await persistence.select_rows("morpheuswire_api_call_logs", filters={
            "project_id": "eq." + project_id,
            "provider": "eq.replicate",
            "api_name": "eq." + api_name,
            "created_at": "gte." + since.isoformat(),
            "order": "created_at.asc", "limit": "1000",
        }, columns="request_id,status_code,metadata")
        if len(found) >= 1000:
            raise ProviderOutcomeUncertain("Provider create audit exceeds bounded read")
        rows.extend(found)
    target = input_digest(pred_input)
    related = [row for row in rows if isinstance(row.get("metadata"), dict)
               and row["metadata"].get("model") == model
               and (row["metadata"].get("billing_item_id") in (charge_ids or set())
                    or (legacy_asset_id and row["metadata"].get("asset_id") == legacy_asset_id))]
    for row in related:
        recorded = row["metadata"].get("input_sha256")
        if recorded and recorded != target:
            raise ProviderOutcomeUncertain("Earlier provider create has changed exact input")
    return [row for row in related if row["metadata"].get("input_sha256") == target
            or not row["metadata"].get("input_sha256")]


async def record_create_intent(
    persistence: Any, *, project_id: str, billing_item_id: str,
    model: str, pred_input: dict[str, Any], asset_id: str = "",
) -> None:
    """Commit content-free submission intent before the paid HTTP POST."""
    digest = input_digest(pred_input)
    identity = str(uuid5(NAMESPACE_URL, f"replicate-create:{billing_item_id}:{model}:{digest}"))
    await persistence.upsert_rows("morpheuswire_api_call_logs", {
        "id": identity,
        "project_id": project_id,
        "provider": "replicate",
        "api_name": "predictions.intent",
        "method": "POST",
        "endpoint": f"/v1/models/{model}/predictions",
        "success": False,
        "metadata": {
            "model": model,
            "billing_item_id": billing_item_id,
            "input_sha256": digest,
            "asset_id": asset_id or None,
        },
    }, on_conflict="id", return_representation=False)


async def matching_predictions(
    http: Any, *, token: str, model: str, pred_input: dict[str, Any], since: datetime,
) -> list[dict[str, Any]]:
    """Scan provider-owned records until the reservation frontier is reached."""
    target = input_digest(pred_input)
    url = "https://api.replicate.com/v1/predictions"
    matches: list[dict[str, Any]] = []
    for _ in range(20):
        response = await http.get(url, headers={"Authorization": "Bearer " + token})
        response.raise_for_status()
        page = response.json()
        results = page.get("results")
        if not isinstance(results, list):
            raise ProviderOutcomeUncertain("Provider prediction listing is malformed")
        past = False
        for row in results:
            if not isinstance(row, dict):
                raise ProviderOutcomeUncertain("Provider prediction row is malformed")
            created = _time(row.get("created_at"))
            if created < since:
                past = True
                continue
            if row.get("model") == model and input_digest(row.get("input")) == target:
                matches.append(row)
        if past or not page.get("next"):
            break
        url = str(page["next"])
        if not url.startswith("https://api.replicate.com/v1/predictions?"):
            raise ProviderOutcomeUncertain("Provider pagination left the trusted API")
    else:
        raise ProviderOutcomeUncertain("Provider prediction listing exceeded the bounded audit window")
    # The list endpoint can lag the individual prediction endpoint. Live C's
    # list still said `starting` after GET-by-id had returned `succeeded` and
    # `canceled`; decisions must use the fresh record for each candidate.
    current: list[dict[str, Any]] = []
    for row in matches:
        identity = str(row.get("id") or "")
        if not identity.isalnum() or len(identity) > 64:
            raise ProviderOutcomeUncertain("Provider prediction identity is invalid")
        response = await http.get(
            "https://api.replicate.com/v1/predictions/" + identity,
            headers={"Authorization": "Bearer " + token},
        )
        response.raise_for_status()
        refreshed = response.json()
        if (not isinstance(refreshed, dict) or refreshed.get("id") != identity
                or refreshed.get("model") != model
                or input_digest(refreshed.get("input")) != target
                or _time(refreshed.get("created_at")) < since):
            raise ProviderOutcomeUncertain("Provider prediction detail differs from matching listing")
        current.append(refreshed)
    return current
