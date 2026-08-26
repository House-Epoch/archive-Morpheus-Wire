"""Bounded Replicate high-demand leftover retry window.

Durable completion facts outrank leftover attempts. A required missing
``cast_base`` stays incomplete; finished sibling plates are not re-rendered.
This module only decides whether a classified leftover may auto-resume.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any


REPLICATE_RETRY_WINDOW_SECONDS = max(
    60.0,
    float(os.getenv("MORPHEUSWIRE_REPLICATE_RETRY_WINDOW_SECONDS") or "900"),
)
REPLICATE_RETRY_GAP_SECONDS = max(
    5.0,
    float(os.getenv("MORPHEUSWIRE_REPLICATE_RETRY_GAP_SECONDS") or "10"),
)
REPLICATE_RETRY_MAX_ATTEMPTS = max(
    1,
    int(os.getenv("MORPHEUSWIRE_REPLICATE_RETRY_MAX_ATTEMPTS") or "6"),
)

PROVIDER_TRANSIENT_CAUSE = "provider_transient"
WAIT_PROVIDER_RETRY = "wait_provider_retry"

PROVIDER_TRANSIENT_MARKERS: tuple[str, ...] = (
    "modelratelimiterror",
    "service is currently unavailable due to high demand",
    "please try again later",
    "rate limit",
    " 429",
    "\n429",
)

WINDOW_PAYLOAD_KEYS: tuple[str, ...] = (
    "replicateRetryWindowStartedAt",
    "replicateRetryAttempt",
    "replicateRetryLastQueuedAt",
    "failedItemIds",
)

PROVIDER_TRANSIENT_WAIT_COPY = (
    "Things are busy right now. Retrying leftover references shortly."
)
PROVIDER_TRANSIENT_RETRY_COPY = (
    "Things are busy right now. Try again in a minute."
)


def is_provider_transient_text(value: Any) -> bool:
    text = str(value or "").lower()
    if not text:
        return False
    return any(marker in text for marker in PROVIDER_TRANSIENT_MARKERS)


def parse_utc_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _row_payload(row: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(row, dict):
        return {}
    payload = row.get("payload")
    return payload if isinstance(payload, dict) else {}


def _int_field(payload: dict[str, Any], *keys: str) -> int:
    for key in keys:
        raw = payload.get(key)
        if raw is None or raw == "":
            continue
        try:
            return int(raw)
        except (TypeError, ValueError):
            continue
    return 0


def leftover_ids_from_payload(payload: dict[str, Any] | None) -> list[str]:
    if not isinstance(payload, dict):
        return []
    raw_ids = payload.get("failedItemIds") or payload.get("retryTargets")
    ids: list[str] = []
    if isinstance(raw_ids, list):
        ids.extend(str(item).strip() for item in raw_ids if str(item).strip())
    failed_items = payload.get("failedItems")
    if isinstance(failed_items, list):
        for item in failed_items:
            if isinstance(item, str) and item.strip():
                ids.append(item.strip())
                continue
            if isinstance(item, dict):
                ident = str(item.get("id") or "").strip()
                if ident:
                    ids.append(ident)
    return list(dict.fromkeys(ids))


def extract_replicate_retry_stamps(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    stamps: dict[str, Any] = {}
    for key in WINDOW_PAYLOAD_KEYS:
        if key in payload and payload.get(key) not in (None, ""):
            stamps[key] = payload[key]
    if payload.get("failure_cause") == PROVIDER_TRANSIENT_CAUSE:
        stamps["failure_cause"] = PROVIDER_TRANSIENT_CAUSE
    resolution = payload.get("resolutionAction") or payload.get("resolution_action")
    if resolution:
        stamps["resolutionAction"] = resolution
    leftover = leftover_ids_from_payload(payload)
    if leftover:
        stamps["failedItemIds"] = leftover
        stamps["retryTargets"] = leftover
    return stamps


def clear_replicate_retry_window(payload: dict[str, Any]) -> dict[str, Any]:
    for key in (
        *WINDOW_PAYLOAD_KEYS,
        "resolutionAction",
        "resolution_action",
        "retryTargets",
        "retry_targets",
    ):
        payload.pop(key, None)
    if payload.get("failure_cause") == PROVIDER_TRANSIENT_CAUSE:
        payload.pop("failure_cause", None)
    return payload


def stamp_replicate_retry_failure(
    payload: dict[str, Any],
    *,
    prior: dict[str, Any] | None = None,
    leftover_ids: list[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Stamp the leftover window. Start time is set once while the window is open."""
    clock = now or datetime.now(timezone.utc)
    source = prior if isinstance(prior, dict) else {}
    started = str(source.get("replicateRetryWindowStartedAt") or "").strip()
    attempt = _int_field(source, "replicateRetryAttempt")
    started_at = parse_utc_datetime(started)
    window_open = False
    if started_at is not None:
        elapsed = (clock - started_at).total_seconds()
        window_open = 0 <= elapsed < REPLICATE_RETRY_WINDOW_SECONDS
    if not window_open:
        started = clock.isoformat()
        attempt = 0
    if leftover_ids is not None:
        leftover = list(dict.fromkeys(str(item).strip() for item in leftover_ids if str(item).strip()))
    else:
        leftover = leftover_ids_from_payload(payload) or leftover_ids_from_payload(source)
    payload["failure_cause"] = PROVIDER_TRANSIENT_CAUSE
    payload["replicateRetryWindowStartedAt"] = started
    payload["replicateRetryAttempt"] = attempt
    if leftover:
        payload["failedItemIds"] = leftover
        payload["retryTargets"] = leftover
    waiting = replicate_retry_window_is_waiting(payload, now=clock)
    payload["resolutionAction"] = WAIT_PROVIDER_RETRY if waiting else "retry"
    return payload


def increment_replicate_retry_attempt(
    payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> int:
    clock = now or datetime.now(timezone.utc)
    attempt = _int_field(payload, "replicateRetryAttempt") + 1
    payload["replicateRetryAttempt"] = attempt
    payload["replicateRetryLastQueuedAt"] = clock.isoformat()
    return attempt


def maybe_increment_replicate_retry_on_claim(
    payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> bool:
    """Count one job-level resume when a leftover window job is claimed."""
    if not str(payload.get("replicateRetryWindowStartedAt") or "").strip():
        return False
    increment_replicate_retry_attempt(payload, now=now)
    return True


def replicate_retry_window_state(
    row: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    clock = now or datetime.now(timezone.utc)
    payload = _row_payload(row)
    started = parse_utc_datetime(payload.get("replicateRetryWindowStartedAt"))
    attempt = _int_field(payload, "replicateRetryAttempt")
    if started is None:
        return {
            "started": False,
            "open": False,
            "waiting": False,
            "expired": False,
            "capped": False,
            "allows_requeue": False,
            "attempt": attempt,
            "elapsed_seconds": None,
        }
    elapsed = (clock - started).total_seconds()
    expired = elapsed >= REPLICATE_RETRY_WINDOW_SECONDS
    capped = attempt >= REPLICATE_RETRY_MAX_ATTEMPTS
    open_window = not expired
    waiting = open_window and not capped
    updated_at = None
    if isinstance(row, dict):
        updated_at = parse_utc_datetime(row.get("updated_at"))
    last_queued = parse_utc_datetime(payload.get("replicateRetryLastQueuedAt"))
    gap_anchor = last_queued or updated_at
    gap_ready = True
    if gap_anchor is not None:
        gap_ready = (clock - gap_anchor).total_seconds() >= REPLICATE_RETRY_GAP_SECONDS
    return {
        "started": True,
        "open": open_window,
        "waiting": waiting,
        "expired": expired,
        "capped": capped,
        "allows_requeue": waiting and gap_ready,
        "attempt": attempt,
        "elapsed_seconds": elapsed,
    }


def replicate_retry_window_is_waiting(
    row_or_payload: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> bool:
    if not isinstance(row_or_payload, dict):
        return False
    row = (
        row_or_payload
        if isinstance(row_or_payload.get("payload"), dict) or "updated_at" in row_or_payload
        else {"payload": row_or_payload}
    )
    return bool(replicate_retry_window_state(row, now=now)["waiting"])


def replicate_retry_window_allows_requeue(
    row: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> bool:
    return bool(replicate_retry_window_state(row, now=now)["allows_requeue"])


def row_is_provider_transient(row: dict[str, Any] | None) -> bool:
    if not isinstance(row, dict):
        return False
    payload = _row_payload(row)
    cause = str(
        payload.get("failure_cause") or payload.get("failureCause") or ""
    ).strip().lower()
    if cause == PROVIDER_TRANSIENT_CAUSE:
        return True
    message = str(row.get("message") or "")
    return is_provider_transient_text(f"{cause} {message}")
