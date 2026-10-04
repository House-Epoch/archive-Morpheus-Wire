"""Narrow integration seam for the observer-owned registered sidecar guard.

This module does not enable a policy. The guard must call admission after its
existing claim validation and bind the returned lease before call_next.
"""
from pipeline.media.billing import MediaItemLease
from pipeline.media.reference_purchase import ProviderOutcomeUncertain, ReferenceBatchLease
from uuid import UUID

REFERENCE_ROUTES = frozenset({
    "/internal/generate-image", "/internal/generate-location-grid",
    "/internal/batch-generate-image", "/internal/batch-generate-location-grid",
})


class ReferenceAdmissionError(ProviderOutcomeUncertain):
    """Stable denial contract for this admission seam, without changing transport errors."""
    def __init__(self, detail):
        super().__init__("registered_internal_route_has_no_paid_attempt_authority: " + detail)


async def _authority_rows(persistence, table, **kwargs):
    try:
        rows = await persistence.select_rows(table, **kwargs)
    except Exception as exc:
        raise ReferenceAdmissionError("Reference admission authority is unavailable") from exc
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ReferenceAdmissionError("Reference admission authority is malformed")
    return rows


def _callback_ids(path, headers, body):
    if "batch-" not in path:
        values = [headers.get("X-MorpheusWire-Billing-Item-Id")]
    else:
        items = body.get("items") if isinstance(body, dict) else None
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise ReferenceAdmissionError("Reference batch needs one billing identity per child")
        values = [item.get("billing_item_id") if isinstance(item, dict) else None for item in items]
        forwarded = headers.get("X-MorpheusWire-Billing-Item-Id")
        if forwarded and forwarded not in values:
            raise ReferenceAdmissionError("Reference batch billing header conflicts with its children")
    if any(not isinstance(value, str) or not value for value in values) or len(set(values)) != len(values):
        raise ReferenceAdmissionError("Reference callback needs distinct real billing identities")
    try:
        if any(str(UUID(value)) != value for value in values):
            raise ValueError("noncanonical")
    except (TypeError, ValueError, AttributeError) as exc:
        raise ReferenceAdmissionError("Reference callback billing identity is malformed") from exc
    return values


async def _recovery_proof(claim, usage_id, charge_ids, persistence):
    try:
        result = await persistence.rpc("morpheuswire_validate_reference_recovery_claim", {
            "p_claim": claim, "p_usage_job_id": usage_id, "p_billing_item_ids": charge_ids,
        })
    except Exception as exc:
        raise ReferenceAdmissionError("Reference recovery authority is unavailable") from exc
    if (not isinstance(result, dict) or result.get("mode") != "settled_recovery"
            or result.get("may_submit") is not False or result.get("usage_job_id") != usage_id
            or result.get("billing_item_ids") != charge_ids):
        raise ReferenceAdmissionError("Reference recovery requires its original settled purchase")
    return result


async def resolve_reference_or_registered_claim(headers, body, *, path, persistence,
        projects_root, internal_secret_verified, server_project_dir=None,
        require_server_authority=False):
    """Keep the generic validator unchanged; recover only proven settled purchases.

    The original usage header is verified, never dropped or replaced by a new
    running usage job. SQL checks current claim/source separately from that
    historical attribution. This grants no submission or billing permission.
    """
    from core.registered_claim_context import claim_from_headers, registered_claim_root
    from web.registered_internal_claim import (RegisteredInternalClaimError,
        resolve_registered_internal_claim, assert_claim_tree, _assert_claim_outputs)
    claim = claim_from_headers(headers)
    if (claim is not None and path in REFERENCE_ROUTES
            and internal_secret_verified and persistence is not None):
        ids = _callback_ids(path, headers, body)
        statuses = []
        for charge_id in ids:
            rows = await _authority_rows(persistence, "morpheuswire_media_item_charges",
                filters={"id": "eq." + charge_id, "limit": "1"}, columns="status")
            if len(rows) != 1:
                raise ReferenceAdmissionError("Reference billing item is unavailable")
            statuses.append(rows[0].get("status"))
        if "settled" in statuses:
            if not internal_secret_verified or persistence is None or set(statuses) != {"settled"}:
                raise ReferenceAdmissionError("Reference recovery cannot mix settled and new-spend items")
            usage_id = str(headers.get("X-MorpheusWire-Usage-Job-Id") or "")
            await _recovery_proof(claim, usage_id, ids, persistence)
            for name, actual in (("X-MorpheusWire-User-Id", claim["owner_id"]),
                                 ("X-MorpheusWire-Project-Id", claim["project_id"])):
                if headers.get(name) is not None and headers.get(name) != actual:
                    raise RegisteredInternalClaimError("registered callback auxiliary identity conflicts")
            if server_project_dir is not None and server_project_dir.name != claim["project_id"]:
                raise RegisteredInternalClaimError("registered callback targets a different project")
            root = registered_claim_root(projects_root, job_id=claim["job_id"],
                owner_id=claim["owner_id"], fence_token=claim["fence_token"],
                fence_version=int(claim["fence_version"]))
            project_dir = root / claim["project_id"]
            assert_claim_tree(projects_root, project_dir)
            if project_dir.resolve().parent != root.resolve() or not project_dir.is_dir():
                raise RegisteredInternalClaimError("registered claim tree is unavailable")
            _assert_claim_outputs(body, project_dir)
            return project_dir
    return await resolve_registered_internal_claim(headers, body, persistence=persistence,
        projects_root=projects_root, internal_secret_verified=internal_secret_verified,
        server_project_dir=server_project_dir, require_server_authority=require_server_authority)


async def reference_callback_lease(*, path, headers, body, claim, persistence):
    if path not in REFERENCE_ROUTES:
        raise ReferenceAdmissionError("Registered paid route is closed outside References")
    usage_id = str(headers.get("X-MorpheusWire-Usage-Job-Id") or "")
    if not usage_id:
        raise ReferenceAdmissionError("Reference callback requires its real billing item and usage job")
    jobs = await _authority_rows(persistence, "morpheuswire_pipeline_jobs",
        filters={"id": "eq." + claim["job_id"], "limit": "1"}, columns="job_key")
    if len(jobs) != 1 or jobs[0].get("job_key") != "reference_build":
        raise ReferenceAdmissionError("Registered paid route requires the References producer")
    if "batch-" in path:
        items = body.get("items") if isinstance(body, dict) else None
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise ReferenceAdmissionError("Reference batch callback needs one billing item per child")
        ids = [item.get("billing_item_id") if isinstance(item, dict) else None for item in items]
        if any(not value for value in ids) or len(set(ids)) != len(ids):
            raise ReferenceAdmissionError("Reference batch callback needs one billing item per child")
        forwarded = headers.get("X-MorpheusWire-Billing-Item-Id")
        if forwarded and forwarded not in ids:
            raise ReferenceAdmissionError("Reference batch billing header conflicts with its children")
        leases = []
        for item, charge_id in zip(items, ids):
            leases.append(await _item_lease(charge_id, usage_id, claim, persistence))
        return ReferenceBatchLease(tuple(leases))
    charge_id = str(headers.get("X-MorpheusWire-Billing-Item-Id") or "")
    return await _item_lease(charge_id, usage_id, claim, persistence)


async def _item_lease(charge_id, usage_id, claim, persistence):
    try:
        if str(UUID(charge_id)) != charge_id:
            raise ValueError("noncanonical")
    except (TypeError, ValueError, AttributeError) as exc:
        raise ReferenceAdmissionError("Reference callback requires its real billing item") from exc
    rows = await _authority_rows(persistence, "morpheuswire_media_item_charges",
        filters={"id": "eq." + charge_id, "limit": "1"})
    if len(rows) != 1:
        raise ReferenceAdmissionError("Reference billing item is unavailable")
    charge = rows[0]
    info = charge.get("metadata") or {}
    if (charge.get("stage") != "references" or charge.get("status") not in {"reserved", "settled"}
        or charge.get("project_id") != claim["project_id"] or charge.get("user_id") != claim["owner_id"]
        or charge.get("usage_job_id") != usage_id
        or info.get("authoring_revision") != claim["input_revision"]):
        raise ReferenceAdmissionError("Reference callback billing authority differs")
    settled = charge.get("status") == "settled"
    if settled:
        await _recovery_proof(claim, usage_id, [charge_id], persistence)
    # SQL prepare/begin additionally bind the canonical reference_build job,
    # charge lease, current input, owner and actual exact provider request.
    return MediaItemLease(enabled=True, item_charge_id=charge_id,
        lease_token=str(charge.get("lease_token") or ""), stage="references",
        item_id=charge["item_id"], metadata={"reference_purchase": {
            "project_id": charge["project_id"], "owner_user_id": charge["user_id"],
            "usage_job_id": usage_id, "source_revision": info["authoring_revision"],
            "input_hash": charge["input_hash"],
            "fence_token": claim["fence_token"], "fence_version": int(claim["fence_version"]),
        }}, _closed=settled)
