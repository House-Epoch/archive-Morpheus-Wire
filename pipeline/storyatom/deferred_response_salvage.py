"""Salvage a paid deferred xAI response stuck mid-retrieval.

Story Atom ``deliver()`` refuses to replay ``retrieval_started`` (one-shot GET
ambiguity). After ``provider_transport_timeout``, the worker must not
automatic-checkpoint-retry into that dead end. This helper:

1. Allows retry when a response is already durable (``response_received``+).
2. GETs the deferred completion once (never POST) when ``retrieval_started``
   (or single-use ``provider_acknowledged``) still has a request id and no
   response reference, then journals ``response_received`` via the original
   transport job path.
3. Returns False on 404 / failure so the worker leaves
   ``storyatom_outcome_unknown`` for operator reconciliation instead of
   auto-retrying into ``SEMANTIC_OUTCOME_UNKNOWN``.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx

LOGGER = logging.getLogger(__name__)

_TERMINAL_RESPONSE_STATES = frozenset({"response_received", "validated", "accepted"})
_SALVAGEABLE_STATES = frozenset({"retrieval_started", "provider_acknowledged"})


def _capability(row: dict[str, Any]) -> dict[str, Any]:
    raw = row.get("capability")
    return raw if isinstance(raw, dict) else {}


def submissions_need_salvage(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows that block safe automatic retry until salvaged or reconciled."""
    needed: list[dict[str, Any]] = []
    for row in rows:
        state = str(row.get("state") or "")
        if state in _TERMINAL_RESPONSE_STATES:
            continue
        if state not in _SALVAGEABLE_STATES:
            if state in {"prepared", "submission_started"}:
                needed.append(row)
            continue
        caps = _capability(row)
        if state == "provider_acknowledged" and caps.get("retrieval") != "single_use":
            continue
        if row.get("response_reference"):
            continue
        if not str(row.get("provider_request_id") or "").strip():
            needed.append(row)
            continue
        needed.append(row)
    return needed


def salvage_gate_for_timeout_retry(rows: list[dict[str, Any]]) -> str:
    """Return ``allow``, ``salvage``, or ``block`` for timeout auto-retry."""
    pending = submissions_need_salvage(rows)
    if not pending:
        return "allow"
    for row in pending:
        state = str(row.get("state") or "")
        request_id = str(row.get("provider_request_id") or "").strip()
        caps = _capability(row)
        if (
            state in _SALVAGEABLE_STATES
            and request_id
            and not row.get("response_reference")
            and (state == "retrieval_started" or caps.get("retrieval") == "single_use")
        ):
            return "salvage"
        return "block"
    return "block"


async def fetch_deferred_completion(*, request_id: str, api_key: str, base_url: str = "https://api.x.ai/v1",
                                    client: httpx.AsyncClient | None = None) -> tuple[int, bytes]:
    """GET once. Never POST. Caller owns ambiguity on non-200."""
    if not request_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in request_id):
        raise ValueError("invalid deferred request id")
    url = base_url.rstrip("/") + "/chat/deferred-completion/" + request_id
    headers = {"Authorization": "Bearer " + api_key, "Accept": "application/json"}
    own = client is None
    http = client or httpx.AsyncClient(timeout=60.0)
    try:
        response = await http.get(url, headers=headers)
        return response.status_code, response.content
    finally:
        if own:
            await http.aclose()


async def journal_response_received(*, persistence, project_id: str, owner_user_id: str,
                                    job_key: str, row: dict[str, Any], body: bytes) -> dict[str, Any]:
    """Persist bytes and transition via Journal.receive (transport-owner path)."""
    from pipeline.storyatom.submissions import SubmissionHost

    fence_token = "00000000-0000-0000-0000-000000000000"
    fence_version = 0
    host = SubmissionHost(
        persistence,
        project=project_id,
        owner=owner_user_id,
        job_key=job_key,
        fence_token=fence_token,
        fence_version=fence_version,
    )
    journal = host.journal(store=None, identity=row.get("identity") or {})
    return await journal.receive(row, body, None)


async def salvage_project_deferred_timeouts(*, persistence, project_id: str, owner_user_id: str,
                                            job_key: str, api_key: str | None = None,
                                            assets=None) -> bool:
    """Return True when automatic timeout retry is safe after salvage/reuse.

    False means do not auto-retry (leave terminal outcome-unknown).

    ``persistence`` may be the worker client; journal writes always go through
    ``Assets`` so CloudArtifacts identity/storage matches hosted CLI submissions.
    """
    key = (api_key if api_key is not None else os.getenv("XAI_API_KEY") or "").strip()
    if assets is None:
        from persistence.assets import Assets
        from persistence.client import SupabaseSettings

        settings = SupabaseSettings.from_env()
        if settings is None:
            LOGGER.warning("deferred_salvage_missing_supabase project=%s", project_id)
            return False
        assets = Assets(settings)
    listing = persistence if hasattr(persistence, "select_rows") else assets
    rows = await listing.select_rows(
        "morpheuswire_semantic_submissions",
        filters={"project_id": f"eq.{project_id}", "order": "created_at.asc"},
    )
    if not isinstance(rows, list):
        rows = []
    gate = salvage_gate_for_timeout_retry(rows)
    if gate == "allow":
        return True
    if gate == "block":
        return False
    if not key:
        LOGGER.warning("deferred_salvage_missing_xai_key project=%s", project_id)
        return False
    for row in submissions_need_salvage(rows):
        state = str(row.get("state") or "")
        request_id = str(row.get("provider_request_id") or "").strip()
        if state not in _SALVAGEABLE_STATES or not request_id or row.get("response_reference"):
            return False
        try:
            status, body = await fetch_deferred_completion(request_id=request_id, api_key=key)
        except Exception:  # noqa: BLE001 - fail closed to operator reconciliation
            LOGGER.warning("deferred_salvage_get_failed project=%s attempt=%s", project_id, row.get("id"), exc_info=True)
            return False
        if status == 202:
            # Still pending; not a durable response. Do not auto-retry into deliver().
            LOGGER.warning("deferred_salvage_still_pending project=%s attempt=%s", project_id, row.get("id"))
            return False
        if status != 200 or not body:
            LOGGER.warning("deferred_salvage_http_%s project=%s attempt=%s", status, project_id, row.get("id"))
            return False
        try:
            await journal_response_received(
                persistence=assets,
                project_id=project_id,
                owner_user_id=owner_user_id,
                job_key=job_key,
                row=row,
                body=body,
            )
        except Exception:  # noqa: BLE001
            LOGGER.warning("deferred_salvage_journal_failed project=%s attempt=%s", project_id, row.get("id"), exc_info=True)
            return False
    return True
