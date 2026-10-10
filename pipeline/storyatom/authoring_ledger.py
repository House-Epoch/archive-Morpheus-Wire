"""Durable local per-call ledger for Story Atom authoring recovery.

The vendor Store is intentionally not altered here. Events are append-only and
sanitized, so an interrupted provider call can be distinguished from a call
whose authored output and local artifacts were durably applied.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_FILENAME = "morpheuswire_authoring_calls.jsonl"


def _path(sandbox: Path | str) -> Path:
    return Path(sandbox) / _FILENAME


def call_key(*, run: str, wave: str, agent: str, target: str | None,
             scope: str | None = None) -> str:
    return json.dumps(
        {"run": str(run), "wave": str(wave), "agent": str(agent),
         "target": target or "", "scope": str(scope or "")},
        sort_keys=True,
        separators=(",", ":"),
    )


def digest_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def _append(sandbox: Path | str, event: dict[str, Any]) -> None:
    path = _path(sandbox)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    with _LOCK, path.open("ab") as stream:
        stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())


def record_started(*, sandbox: Path | str, run: str, wave: str, agent: str,
                   target: str | None, selected_provider: str,
                   selected_model: str, transport_provider: str,
                   transport_model: str, scope: str | None = None) -> str:
    key = call_key(run=run, wave=wave, agent=agent, target=target, scope=scope)
    _append(sandbox, {"ts": time.time(), "status": "in_progress", "key": key,
                      "run": str(run), "wave": str(wave), "agent": str(agent),
                      "target": target or "", "scope": str(scope or ""),
                      "selected_provider": str(selected_provider),
                      "selected_model": str(selected_model),
                      "transport_provider": str(transport_provider),
                      "transport_model": str(transport_model)})
    return key


def record_completed(*, sandbox: Path | str, key: str, response: str,
                     artifacts: list[str], usage: dict[str, Any] | None = None) -> None:
    identity = json.loads(key)
    _append(sandbox, {"ts": time.time(), "status": "completed", "key": key,
                      **{field: identity.get(field, "") for field in ("run", "wave", "agent", "target", "scope")},
                      "response_sha256": digest_text(response),
                      "artifact_sha256": [digest_text(item) for item in artifacts],
                      "usage": {k: v for k, v in (usage or {}).items()
                                if k in {"input_tokens", "output_tokens", "total_tokens"}}})


def record_failed(*, sandbox: Path | str, key: str, error: str,
                  response: str | None = None, artifacts: list[str] | None = None,
                  usage: dict[str, Any] | None = None) -> None:
    identity = json.loads(key)
    event = {"ts": time.time(), "status": "failed", "key": key,
             **{field: identity.get(field, "") for field in ("run", "wave", "agent", "target", "scope")},
             "error": str(error)[:1000]}
    if response is not None:
        event["response_sha256"] = digest_text(response)
    if artifacts is not None:
        event["artifact_sha256"] = [digest_text(item) for item in artifacts]
    if usage is not None:
        event["usage"] = {k: v for k, v in usage.items()
                          if k in {"input_tokens", "output_tokens", "total_tokens"}}
    _append(sandbox, event)


def record_attribution_reconciled(*, sandbox: Path | str, selected_provider: str,
                                  selected_model: str, transport_provider: str,
                                  transport_model: str, basis: str) -> None:
    """Preserve a post-run route reconciliation without changing call status."""
    _append(sandbox, {"ts": time.time(), "event": "attribution_reconciled",
                      "selected_provider": str(selected_provider),
                      "selected_model": str(selected_model),
                      "transport_provider": str(transport_provider),
                      "transport_model": str(transport_model),
                      "basis": str(basis)[:500]})


def read_events(sandbox: Path | str) -> list[dict[str, Any]]:
    path = _path(sandbox)
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and value.get("key") and value.get("status"):
            events.append(value)
    return events


def latest_calls(sandbox: Path | str) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for event in read_events(sandbox):
        latest[str(event["key"])] = event
    return latest


def recovery_summary(sandbox: Path | str) -> dict[str, Any]:
    latest = latest_calls(sandbox)
    return {
        "total": len(latest),
        "completed": sum(e.get("status") == "completed" for e in latest.values()),
        "in_progress": sum(e.get("status") == "in_progress" for e in latest.values()),
        "failed": sum(e.get("status") == "failed" for e in latest.values()),
        "safe_completed_keys": sorted(k for k, e in latest.items() if e.get("status") == "completed"),
        "unsafe_keys": sorted(k for k, e in latest.items() if e.get("status") != "completed"),
    }


def resume_plan(sandbox: Path | str, *, artifact_hashes_by_key: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """Classify calls for a continuation without issuing provider work.

    A completed event is reusable only when the caller supplies the current
    durable artifact hashes and they match exactly. Failed calls are retryable
    only as explicit failures; in-progress calls remain indeterminate.
    """
    supplied = artifact_hashes_by_key or {}
    latest = latest_calls(sandbox)
    reuse: list[str] = []
    retry: list[str] = []
    indeterminate: list[str] = []
    for key, event in latest.items():
        status = event.get("status")
        if status == "completed":
            expected = list(event.get("artifact_sha256") or [])
            actual = list(supplied.get(key) or [])
            if expected and actual == expected:
                reuse.append(key)
            else:
                indeterminate.append(key)
        elif status == "failed":
            retry.append(key)
        else:
            indeterminate.append(key)
    return {"reuse": sorted(reuse), "retry": sorted(retry),
            "indeterminate": sorted(indeterminate),
            "safe": not indeterminate}


def safe_wave_suffix(sandbox: Path | str, waves: tuple[str, ...], *,
                     scope: str | None = None,
                     run: str | None = None) -> tuple[str, ...] | None:
    """Return a suffix safe to execute when ledger states are authoritative.

    This is intentionally conservative: a wave is skippable only when it has
    ledger completions and no latest non-completed call. Missing evidence keeps
    the result ``None`` rather than authorizing a duplicate or a silent skip.
    """
    latest = latest_calls(sandbox)
    if run is not None:
        latest = {key: event for key, event in latest.items()
                  if event.get("run") == str(run)}
    if scope is not None:
        # Historical events without scope cannot prove they belong to this
        # execution context. Keep them in the ledger, but do not use them to
        # skip or resume work for a different (or unknown) scope.
        latest = {key: event for key, event in latest.items()
                  if event.get("scope") == str(scope)}
    if not latest:
        return None
    statuses: dict[str, list[str]] = {wave: [] for wave in waves}
    for event in latest.values():
        wave = str(event.get("wave") or "")
        if wave in statuses:
            statuses[wave].append(str(event.get("status") or ""))
    first_incomplete = None
    for index, wave in enumerate(waves):
        values = statuses[wave]
        if any(value == "in_progress" for value in values):
            return None
        if not values or any(value != "completed" for value in values):
            first_incomplete = index
            break
    if first_incomplete is None:
        return ()
    if any(not statuses[wave] or any(value != "completed" for value in statuses[wave])
           for wave in waves[:first_incomplete]):
        return None
    return waves[first_incomplete:]
