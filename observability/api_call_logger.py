"""Content-free API operations logging plus beta-gated improvement samples."""

from __future__ import annotations

import asyncio
import hashlib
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
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from core.logging import configure_logging

LOGGER = configure_logging("morpheuswire-runtime")

API_CALL_LOGS_TABLE = "morpheuswire_api_call_logs"
IMPROVEMENT_RECORD_RPC = "morpheuswire_record_improvement_sample"
IMPROVEMENT_POLICY_VERSION = "improvement-v1"
_API_CALL_LOGS_DISABLED_UNTIL: float = 0.0
_API_CALL_LOGS_COOLDOWN_SECONDS = 300
_DEFAULT_RETENTION_DAYS = 30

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
        return bool(
            context.get("enabled")
            and _nonempty(context.get("user_id"))
            and _nonempty(context.get("consent_event_id"))
            and context.get("policy_version") == IMPROVEMENT_POLICY_VERSION
        )
    # A subprocess may receive a trusted decision from its worker. The legacy
    # operator flag alone can never enable content capture.
    return bool(
        _bool_env("MORPHEUSWIRE_IMPROVEMENT_CAPTURE")
        and _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_USER_ID"))
        and _nonempty(os.getenv("MORPHEUSWIRE_IMPROVEMENT_CONSENT_EVENT_ID"))
        and os.getenv("MORPHEUSWIRE_IMPROVEMENT_POLICY_VERSION") == IMPROVEMENT_POLICY_VERSION
    )


def current_observability_context() -> dict[str, Any]:
    context = dict(_FULL_OBSERVABILITY_CONTEXT.get() or {})
    if context:
        return context
    return {
        key: value
        for key, value in {
            "enabled": _bool_env("MORPHEUSWIRE_IMPROVEMENT_CAPTURE"),
            "project_id": _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_PROJECT_ID")),
            "job_key": _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_JOB_KEY")),
            "run_id": _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID")),
            "team_id": _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_TEAM_ID")),
            "user_id": _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_USER_ID")),
            "consent_event_id": _nonempty(
                os.getenv("MORPHEUSWIRE_IMPROVEMENT_CONSENT_EVENT_ID")
            ),
            "policy_version": _nonempty(
                os.getenv("MORPHEUSWIRE_IMPROVEMENT_POLICY_VERSION")
            ),
        }.items()
        if value is not None
    }


@contextmanager
def activate_full_pipeline_observability(
    enabled: bool,
    *,
    project_id: str | None = None,
    job_key: str | None = None,
    run_id: str | None = None,
    team_id: str | None = None,
    user_id: str | None = None,
    consent_event_id: str | None = None,
    policy_version: str | None = None,
) -> Iterator[dict[str, Any]]:
    context = {
        "enabled": bool(enabled),
        "project_id": _nonempty(project_id),
        "job_key": _nonempty(job_key),
        "run_id": _nonempty(run_id),
        "team_id": _nonempty(team_id),
        "user_id": _nonempty(user_id),
        "consent_event_id": _nonempty(consent_event_id),
        "policy_version": _nonempty(policy_version),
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


_SECRET_FIELDS = frozenset(
    {
        "authorization",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "password",
        "secret",
        "token",
    }
)
_URL_SECRET_FIELDS = frozenset(
    {
        "access_token",
        "api_key",
        "apikey",
        "authorization",
        "key",
        "sig",
        "signature",
        "token",
        "x-amz-credential",
        "x-amz-security-token",
        "x-amz-signature",
        "x-goog-credential",
        "x-goog-signature",
    }
)


def _mask_url_secrets(value: str) -> str:
    if not value.lower().startswith(("http://", "https://")):
        return value
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname or ""
        parsed_port = parsed.port
    except ValueError:
        return value
    if not hostname:
        return value
    port = f":{parsed_port}" if parsed_port else ""
    netloc = f"{hostname}{port}"
    if parsed.username is not None or parsed.password is not None:
        netloc = f"[REDACTED_SECRET]@{netloc}"
    query = urlencode(
        [
            (key, "[REDACTED_SECRET]" if key.lower() in _URL_SECRET_FIELDS else child)
            for key, child in parse_qsl(parsed.query, keep_blank_values=True)
        ],
        doseq=True,
    )
    return urlunsplit((parsed.scheme, netloc, parsed.path, query, parsed.fragment))


def _safe_payload(value: Any, *, capture_raw: bool) -> Any | None:
    """Make opted-in content JSON-safe while preserving user-authored data.

    This is not an operational-log sanitizer: the result is written only to
    the service-only improvement table after a database consent check. Provider
    credentials are always removed, even from an opted-in sample.
    """
    if not capture_raw:
        return None
    if value is None:
        return None

    def normalize(item: Any, depth: int = 0) -> Any:
        if depth > 20:
            return "<max-depth>"
        if isinstance(item, dict):
            normalized: dict[str, Any] = {}
            for key, child in item.items():
                text_key = str(key)
                if text_key.lower().strip() in _SECRET_FIELDS:
                    normalized[text_key] = "[REDACTED_SECRET]"
                else:
                    normalized[text_key] = normalize(child, depth + 1)
            return normalized
        if isinstance(item, (list, tuple)):
            return [normalize(v, depth + 1) for v in item]
        if isinstance(item, bytes):
            return {
                "_binary_bytes": len(item),
                "sha256": hashlib.sha256(item).hexdigest(),
            }
        if isinstance(item, str):
            return _mask_url_secrets(item)
        if item is None or isinstance(item, (bool, int, float)):
            return item
        model_dump = getattr(item, "model_dump", None)
        if callable(model_dump):
            try:
                return normalize(model_dump(mode="json"), depth + 1)
            except Exception:  # noqa: BLE001
                pass
        return str(item)

    normalized = normalize(value)
    try:
        json.dumps(normalized, ensure_ascii=False, default=str)
    except Exception:
        return {"value": "<unserializable>"}
    return normalized


def _content_hash(value: Any) -> str | None:
    if value is None:
        return None
    try:
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode(
            "utf-8"
        )
    except Exception:
        return None
    return hashlib.sha256(encoded).hexdigest()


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


async def _write_improvement_sample(
    sample: dict[str, Any] | None,
    *,
    writer: Writer | None = None,
) -> None:
    if not sample:
        return
    if not all(
        _nonempty(sample.get(key))
        for key in ("user_id", "consent_event_id", "policy_version")
    ):
        return
    if writer is not None:
        result = writer(sample)
        if inspect.isawaitable(result):
            await result
        return
    try:
        from persistence import get_pipeline_events_persistence

        persistence = get_pipeline_events_persistence()
        if persistence is None:
            return
        # Authorization and insert occur inside one database transaction, so an
        # opt-out racing this write cannot pass a stale application-side check.
        await persistence.rpc(IMPROVEMENT_RECORD_RPC, {"p_sample": sample})
    except Exception as exc:  # noqa: BLE001 - observability cannot break a run
        # Never include the sample or exception body: provider errors can echo
        # user content. The event name is sufficient for the health dashboard.
        LOGGER.warning("improvement_sample_write_failed: %s", type(exc).__name__)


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
    capture_context: dict[str, Any] = field(default_factory=dict)
    content_context: dict[str, Any] = field(default_factory=dict)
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
        self.error_message = "Provider call failed; use status and request ID for investigation."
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
        # Content is never copied into the operational row. Capture state is
        # represented by a separate, service-only sample linked via attempt_id.
        finished["raw_payload_captured"] = False
        return finished

    def finish_sample(self) -> dict[str, Any] | None:
        if not self.capture_raw:
            return None
        request_payload = _safe_payload(self.request_payload, capture_raw=True)
        response_payload = _safe_payload(self.response_payload, capture_raw=True)
        prompt_text = _nonempty(self.content_context.get("prompt_text"))
        input_assets = self.content_context.get("input_assets")
        safe_input_assets = _safe_payload(input_assets, capture_raw=True)
        if request_payload is None and response_payload is None and not prompt_text and not safe_input_assets:
            return None
        model = None
        if isinstance(request_payload, dict):
            model = _nonempty(request_payload.get("model"))
        model = model or _nonempty((self.row.get("metadata") or {}).get("model"))
        hashes = {
            key: digest
            for key, digest in {
                "request_sha256": _content_hash(request_payload),
                "response_sha256": _content_hash(response_payload),
                "prompt_sha256": hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
                if prompt_text
                else None,
                "input_assets_sha256": _content_hash(safe_input_assets),
            }.items()
            if digest
        }
        return {
            "id": str(uuid.uuid4()),
            "consent_event_id": _nonempty(self.capture_context.get("consent_event_id")),
            "policy_version": _nonempty(self.capture_context.get("policy_version")),
            "user_id": _nonempty(self.capture_context.get("user_id")),
            "project_id": self.row.get("project_id"),
            "execution_id": self.row.get("run_id"),
            "stage_key": self.row.get("phase"),
            "attempt_id": self.row.get("id"),
            "provider_request_id": self.request_id,
            "provider": self.row.get("provider") or "unknown",
            "model": model,
            "api_name": self.row.get("api_name"),
            "request_payload": request_payload,
            "response_payload": response_payload,
            "prompt_text": prompt_text,
            "input_assets": safe_input_assets,
            "content_hashes": hashes,
        }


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
    # Content remains in the ambient ledger only long enough to build a gated
    # improvement sample. Operational rows retain non-reversible fingerprints
    # and counts so staff can correlate attempts without seeing user content.
    phase = (
        _nonempty(meta.pop("phase", None))
        or _nonempty(ledger.get("phase"))
        or _nonempty(trace.get("phase"))
        or _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_PHASE"))
    )
    input_assets = meta.pop("input_assets", None) or ledger.get("input_assets")
    prompt_text = _nonempty(meta.pop("prompt_text", None)) or _nonempty(ledger.get("prompt_text"))
    output_asset_path = _nonempty(meta.pop("output_asset_path", None)) or _nonempty(
        ledger.get("output_asset_path")
    )
    fingerprints: dict[str, Any] = {}
    if prompt_text:
        fingerprints["prompt_sha256"] = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
        fingerprints["prompt_chars"] = len(prompt_text)
    if isinstance(input_assets, list):
        fingerprints["input_asset_count"] = len(input_assets)
        fingerprints["input_assets_sha256"] = _content_hash(
            _safe_payload(input_assets, capture_raw=True)
        )
    if fingerprints:
        meta["content_fingerprints"] = fingerprints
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
        "input_assets": None,
        "prompt_text": None,
        "output_asset_path": output_asset_path,
        "raw_payload_captured": False,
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
    improvement_writer: Writer | None = None,
) -> AsyncIterator[ApiCallHandle]:
    capture = full_pipeline_observability_enabled() and capture_raw is not False
    capture_context = current_observability_context()
    content_context = current_generation_ledger()
    if isinstance(metadata, dict):
        content_context.setdefault("prompt_text", metadata.get("prompt_text"))
        content_context.setdefault("input_assets", metadata.get("input_assets"))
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
        capture_context=capture_context,
        content_context=content_context,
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
        await _write_improvement_sample(
            handle.finish_sample(),
            writer=improvement_writer,
        )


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
    improvement_writer: Writer | None = None,
) -> Iterator[ApiCallHandle]:
    capture = full_pipeline_observability_enabled() and capture_raw is not False
    capture_context = current_observability_context()
    content_context = current_generation_ledger()
    if isinstance(metadata, dict):
        content_context.setdefault("prompt_text", metadata.get("prompt_text"))
        content_context.setdefault("input_assets", metadata.get("input_assets"))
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
        capture_context=capture_context,
        content_context=content_context,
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
        _schedule(
            _write_improvement_sample(
                handle.finish_sample(),
                writer=improvement_writer,
            )
        )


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
