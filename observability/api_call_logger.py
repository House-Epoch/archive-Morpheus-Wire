"""Structured API call logging with beta-gated sanitized payload capture."""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Callable, Iterator

from core.logging import configure_logging
from observability.pii_redactor import redact_payload

LOGGER = configure_logging("morpheuswire-runtime")

API_CALL_LOGS_TABLE = "morpheuswire_api_call_logs"
_API_CALL_LOGS_DISABLED_UNTIL: float = 0.0
_API_CALL_LOGS_COOLDOWN_SECONDS = 300
_MAX_PAYLOAD_JSON_CHARS = 4096
_MAX_PROMPT_TEXT_CHARS = 20000
_DEFAULT_RETENTION_DAYS = 90

# Generation-ledger fields promoted from `metadata` into dedicated columns
# (migration 20260708090000_debug_io_recording.sql). When the columns are
# missing on an older deployment the write is retried with these folded back
# into `metadata`, and the fold sticks for the process lifetime.
_LEDGER_COLUMNS = ("phase", "input_assets", "prompt_text", "output_asset_path")
_LEDGER_COLUMNS_SUPPORTED = True

_FULL_OBSERVABILITY_CONTEXT: ContextVar[dict[str, Any]] = ContextVar(
    "morpheuswire_full_pipeline_observability",
    default={},
)

# Ambient generation-ledger context: media handlers set the ordered
# input-image manifest + assembled prompt around their model calls so every
# api_call_logs row written inside (including retries/rescues in the model
# chain) carries the ledger without threading params through call chains.
_GENERATION_LEDGER_CONTEXT: ContextVar[dict[str, Any]] = ContextVar(
    "morpheuswire_generation_ledger",
    default={},
)

Writer = Callable[[dict[str, Any]], Any]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _nonempty(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _bool_env(name: str) -> bool:
    value = str(os.getenv(name) or "").strip().lower()
    return value in {"1", "true", "yes", "on", "enabled"}


def full_pipeline_observability_enabled() -> bool:
    context = _FULL_OBSERVABILITY_CONTEXT.get() or {}
    if "enabled" in context:
        return bool(context.get("enabled"))
    return _bool_env("MORPHEUSWIRE_FULL_PIPELINE_OBSERVABILITY")


def current_observability_context() -> dict[str, Any]:
    return dict(_FULL_OBSERVABILITY_CONTEXT.get() or {})


@contextmanager
def activate_full_pipeline_observability(
    enabled: bool,
    *,
    project_id: str | None = None,
    job_key: str | None = None,
    run_id: str | None = None,
    team_id: str | None = None,
    user_id: str | None = None,
) -> Iterator[dict[str, Any]]:
    context = {
        "enabled": bool(enabled),
        "project_id": _nonempty(project_id),
        "job_key": _nonempty(job_key),
        "run_id": _nonempty(run_id),
        "team_id": _nonempty(team_id),
        "user_id": _nonempty(user_id),
    }
    token = _FULL_OBSERVABILITY_CONTEXT.set({k: v for k, v in context.items() if v is not None})
    try:
        yield current_observability_context()
    finally:
        _FULL_OBSERVABILITY_CONTEXT.reset(token)


@contextmanager
def generation_ledger(
    *,
    input_assets: list[dict[str, Any]] | None = None,
    prompt_text: str | None = None,
    output_asset_path: str | None = None,
    phase: str | None = None,
) -> Iterator[None]:
    """Stamp the generation ledger (ordered input images exactly as sent,
    final assembled prompt, produced asset path) onto every API call recorded
    within the block. Values are observability-only and never raise."""
    entry: dict[str, Any] = {}
    if isinstance(input_assets, list) and input_assets:
        entry["input_assets"] = input_assets
    if _nonempty(prompt_text):
        entry["prompt_text"] = str(prompt_text)
    if _nonempty(output_asset_path):
        entry["output_asset_path"] = str(output_asset_path)
    if _nonempty(phase):
        entry["phase"] = str(phase)
    token = _GENERATION_LEDGER_CONTEXT.set(entry)
    try:
        yield
    finally:
        _GENERATION_LEDGER_CONTEXT.reset(token)


def current_generation_ledger() -> dict[str, Any]:
    return dict(_GENERATION_LEDGER_CONTEXT.get() or {})


def _trace_fields() -> dict[str, str]:
    try:
        from pipeline.graph.api import trace_fields

        bundle = trace_fields()
    except Exception:
        bundle = {}
    return {str(k): str(v) for k, v in bundle.items() if v}


def _attribution() -> tuple[str | None, str | None, str | None]:
    try:
        from core.cost_tracking import resolve_attribution

        project_id, team_id, user_id, _tier = resolve_attribution(None)
        return project_id, team_id, user_id
    except Exception:
        return (
            _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_PROJECT_ID")),
            _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_TEAM_ID")),
            _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_USER_ID")),
        )


def _safe_payload(value: Any, *, capture_raw: bool) -> dict[str, Any] | None:
    if not capture_raw:
        return None
    if value is None:
        return None

    def normalize(item: Any, depth: int = 0) -> Any:
        if depth > 5:
            return "<max-depth>"
        if isinstance(item, dict):
            return {str(k): normalize(v, depth + 1) for k, v in item.items()}
        if isinstance(item, (list, tuple)):
            return [normalize(v, depth + 1) for v in item[:100]]
        if isinstance(item, bytes):
            return f"<bytes:{len(item)}>"
        if isinstance(item, str):
            if item.startswith("data:image/"):
                return f"<data-image:{len(item)} chars>"
            if len(item) > 1000:
                return item[:1000] + f"...<truncated {len(item) - 1000} chars>"
            return item
        if item is None or isinstance(item, (bool, int, float)):
            return item
        return str(item)

    normalized = normalize(value)
    if not isinstance(normalized, dict):
        normalized = {"value": normalized}
    redacted = redact_payload(normalized)
    try:
        encoded = json.dumps(redacted, ensure_ascii=False, default=str)
    except Exception:
        return {"value": "<unserializable>"}
    if len(encoded) <= _MAX_PAYLOAD_JSON_CHARS:
        return redacted
    return {
        "_truncated": True,
        "_original_len": len(encoded),
        "preview": encoded[:_MAX_PAYLOAD_JSON_CHARS],
    }


def _fold_ledger_columns(row: dict[str, Any]) -> dict[str, Any]:
    """Move the generation-ledger columns back into `metadata` for deployments
    that predate the debug_io_recording migration."""
    folded = dict(row)
    metadata = dict(folded.get("metadata") or {})
    for column in _LEDGER_COLUMNS:
        value = folded.pop(column, None)
        if value is not None and column not in metadata:
            metadata[column] = value
    folded["metadata"] = metadata
    return folded


async def _write_api_call(row: dict[str, Any], *, writer: Writer | None = None) -> None:
    global _API_CALL_LOGS_DISABLED_UNTIL, _LEDGER_COLUMNS_SUPPORTED
    if writer is not None:
        result = writer(row)
        if inspect.isawaitable(result):
            await result
        return
    if time.monotonic() < _API_CALL_LOGS_DISABLED_UNTIL:
        return
    if not _LEDGER_COLUMNS_SUPPORTED:
        row = _fold_ledger_columns(row)
    try:
        from persistence import get_pipeline_events_persistence

        persistence = get_pipeline_events_persistence()
        if persistence is None:
            return
        await persistence._request(  # noqa: SLF001
            "POST",
            f"/rest/v1/{API_CALL_LOGS_TABLE}",
            headers=persistence._headers({"Prefer": "return=minimal"}),  # noqa: SLF001
            json=row,
            suppress_error_log=True,
        )
    except RuntimeError as exc:
        text = str(exc)
        if "relation" in text and API_CALL_LOGS_TABLE in text:
            _API_CALL_LOGS_DISABLED_UNTIL = time.monotonic() + _API_CALL_LOGS_COOLDOWN_SECONDS
            LOGGER.warning(
                "morpheuswire_api_call_logs table missing; pausing API call logs for %ds.",
                _API_CALL_LOGS_COOLDOWN_SECONDS,
            )
            return
        if _LEDGER_COLUMNS_SUPPORTED and (
            "PGRST204" in text or "does not exist" in text
        ) and any(column in text for column in _LEDGER_COLUMNS):
            _LEDGER_COLUMNS_SUPPORTED = False
            LOGGER.warning(
                "morpheuswire_api_call_logs ledger columns missing; folding into metadata."
            )
            await _write_api_call(_fold_ledger_columns(row), writer=writer)
            return
        LOGGER.warning("api_call_log_write_failed: %s", text)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("api_call_log_write_exception: %s", exc)


def _schedule(coro: Any) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("api_call_log_sync_write_failed: %s", exc)
        return
    loop.create_task(coro)


@dataclass
class ApiCallHandle:
    row: dict[str, Any]
    capture_raw: bool
    request_payload: Any = None
    response_payload: Any = None
    started_monotonic: float = field(default_factory=time.monotonic)
    status_code: int | None = None
    request_id: str | None = None
    error_type: str | None = None
    error_message: str | None = None

    def set_response(
        self,
        response_payload: Any = None,
        *,
        status_code: int | None = None,
        request_id: str | None = None,
    ) -> None:
        self.response_payload = response_payload
        if status_code is not None:
            self.status_code = int(status_code)
        if request_id:
            self.request_id = str(request_id)

    def fail(self, exc: BaseException, *, status_code: int | None = None) -> None:
        self.error_type = type(exc).__name__
        self.error_message = str(exc)[:1000]
        if status_code is not None:
            self.status_code = int(status_code)

    def finish_row(self) -> dict[str, Any]:
        finished = dict(self.row)
        finished["status_code"] = self.status_code
        finished["success"] = bool(self.error_type is None and (self.status_code is None or self.status_code < 400))
        finished["latency_ms"] = max(0, int((time.monotonic() - self.started_monotonic) * 1000))
        finished["request_id"] = self.request_id
        if self.error_type:
            finished["error_type"] = self.error_type
        if self.error_message:
            finished["error_message"] = self.error_message
        request_payload = _safe_payload(self.request_payload, capture_raw=self.capture_raw)
        response_payload = _safe_payload(self.response_payload, capture_raw=self.capture_raw)
        if request_payload is not None:
            finished["request_payload_sanitized"] = request_payload
        if response_payload is not None:
            finished["response_payload_sanitized"] = response_payload
        finished["raw_payload_captured"] = bool(request_payload is not None or response_payload is not None)
        return finished


def _build_row(
    *,
    provider: str,
    api_name: str | None = None,
    method: str | None = None,
    endpoint: str | None = None,
    project_id: str | None = None,
    team_id: str | None = None,
    user_id: str | None = None,
    job_key: str | None = None,
    run_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = current_observability_context()
    context_project, context_team, context_user = _attribution()
    trace = _trace_fields()
    resolved_run_id = (
        _nonempty(run_id)
        or _nonempty(context.get("run_id"))
        or _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID"))
        or _nonempty(trace.get("run_id"))
    )
    resolved_job_key = _nonempty(job_key) or _nonempty(context.get("job_key")) or resolved_run_id
    correlation_id = _nonempty(trace.get("correlation_id")) or _nonempty(
        os.getenv("MORPHEUSWIRE_CORRELATION_ID")
    )
    meta = dict(metadata or {})
    ledger = current_generation_ledger()
    # Generation-ledger promotion: callers stamp phase / input_assets /
    # prompt_text / output_asset_path into metadata (or the ambient
    # generation_ledger() context); lift them into their dedicated columns so
    # the admin Debug View can group by stage and render the input-images ->
    # prompt -> output ledger without unpacking jsonb.
    phase = (
        _nonempty(meta.pop("phase", None))
        or _nonempty(ledger.get("phase"))
        or _nonempty(trace.get("phase"))
        or _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_PHASE"))
    )
    input_assets = meta.pop("input_assets", None) or ledger.get("input_assets")
    prompt_text = _nonempty(meta.pop("prompt_text", None)) or _nonempty(ledger.get("prompt_text"))
    if prompt_text and len(prompt_text) > _MAX_PROMPT_TEXT_CHARS:
        prompt_text = prompt_text[:_MAX_PROMPT_TEXT_CHARS] + "...<truncated>"
    output_asset_path = _nonempty(meta.pop("output_asset_path", None)) or _nonempty(
        ledger.get("output_asset_path")
    )
    try:
        retention_days = int(os.getenv("MORPHEUSWIRE_API_LOG_RETENTION_DAYS") or _DEFAULT_RETENTION_DAYS)
    except ValueError:
        retention_days = _DEFAULT_RETENTION_DAYS
    return {
        "id": str(uuid.uuid4()),
        "project_id": _nonempty(project_id) or _nonempty(context.get("project_id")) or context_project,
        "team_id": _nonempty(team_id) or _nonempty(context.get("team_id")) or context_team,
        "user_id": _nonempty(user_id) or _nonempty(context.get("user_id")) or context_user,
        "job_key": resolved_job_key,
        "run_id": resolved_run_id,
        "correlation_id": correlation_id,
        "provider": (provider or "unknown")[:100],
        "api_name": _nonempty(api_name),
        "method": (_nonempty(method) or "GET")[:20],
        "endpoint": _nonempty(endpoint),
        "success": False,
        "metadata": meta,
        "phase": phase,
        "input_assets": input_assets if isinstance(input_assets, list) else None,
        "prompt_text": prompt_text,
        "output_asset_path": output_asset_path,
        "expires_at": _iso(_utc_now() + timedelta(days=retention_days)),
        "created_at": _iso(_utc_now()),
    }


@asynccontextmanager
async def record_api_call_async(
    *,
    provider: str,
    api_name: str | None = None,
    method: str | None = None,
    endpoint: str | None = None,
    request_payload: Any = None,
    project_id: str | None = None,
    team_id: str | None = None,
    user_id: str | None = None,
    job_key: str | None = None,
    run_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    capture_raw: bool | None = None,
    writer: Writer | None = None,
) -> AsyncIterator[ApiCallHandle]:
    capture = full_pipeline_observability_enabled() if capture_raw is None else bool(capture_raw)
    handle = ApiCallHandle(
        _build_row(
            provider=provider,
            api_name=api_name,
            method=method,
            endpoint=endpoint,
            project_id=project_id,
            team_id=team_id,
            user_id=user_id,
            job_key=job_key,
            run_id=run_id,
            metadata=metadata,
        ),
        capture_raw=capture,
        request_payload=request_payload,
    )
    try:
        yield handle
    except BaseException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        handle.fail(exc, status_code=status_code)
        raise
    finally:
        await _write_api_call(handle.finish_row(), writer=writer)


@contextmanager
def record_api_call(
    *,
    provider: str,
    api_name: str | None = None,
    method: str | None = None,
    endpoint: str | None = None,
    request_payload: Any = None,
    project_id: str | None = None,
    team_id: str | None = None,
    user_id: str | None = None,
    job_key: str | None = None,
    run_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    capture_raw: bool | None = None,
    writer: Writer | None = None,
) -> Iterator[ApiCallHandle]:
    capture = full_pipeline_observability_enabled() if capture_raw is None else bool(capture_raw)
    handle = ApiCallHandle(
        _build_row(
            provider=provider,
            api_name=api_name,
            method=method,
            endpoint=endpoint,
            project_id=project_id,
            team_id=team_id,
            user_id=user_id,
            job_key=job_key,
            run_id=run_id,
            metadata=metadata,
        ),
        capture_raw=capture,
        request_payload=request_payload,
    )
    try:
        yield handle
    except BaseException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        handle.fail(exc, status_code=status_code)
        raise
    finally:
        _schedule(_write_api_call(handle.finish_row(), writer=writer))


__all__ = [
    "API_CALL_LOGS_TABLE",
    "ApiCallHandle",
    "activate_full_pipeline_observability",
    "current_generation_ledger",
    "current_observability_context",
    "full_pipeline_observability_enabled",
    "generation_ledger",
    "record_api_call",
    "record_api_call_async",
]
