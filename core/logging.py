from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Callable


_CONFIGURED: set[str] = set()
_ROOT_CONFIGURED = False


def uvicorn_logging_config(service_name: str) -> dict[str, Any]:
    """Carry actual severity in JSON rather than letting stderr imply error."""
    return {
        "version": 1, "disable_existing_loggers": False,
        "formatters": {"structured": {"()": StructuredFormatter,
            "service_name": service_name, "as_json": True}},
        "handlers": {"console": {"class": "logging.StreamHandler",
            "formatter": "structured", "stream": "ext://sys.stdout"}},
        "loggers": {
            "uvicorn": {"handlers": ["console"], "level": "INFO", "propagate": False},
            "uvicorn.error": {"handlers": ["console"], "level": "INFO", "propagate": False},
            "uvicorn.access": {"handlers": ["console"], "level": "INFO", "propagate": False},
        },
    }


class _ContentionTolerantRotatingFileHandler(RotatingFileHandler):
    """Keep logging when another Windows process owns the rollover file.

    Gateway, sidecar, and worker processes can share the same runtime log.
    ``RotatingFileHandler`` closes its stream and then renames the file; on
    Windows another process's open handle can make that rename fail with
    ``WinError 32``. A rollover miss should not print an internal logging
    traceback or discard the application event. Reopen the active file and
    retry rotation on a later record instead.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if self.shouldRollover(record):
                try:
                    self.doRollover()
                except PermissionError:
                    if self.stream is None:
                        self.stream = self._open()
                except OSError as exc:
                    if getattr(exc, "winerror", None) not in {32, 33}:
                        raise
                    if self.stream is None:
                        self.stream = self._open()
            logging.FileHandler.emit(self, record)
        except Exception:
            self.handleError(record)

# Pluggable persistent-event sink. When set, every log_event / log_exception
# call with level >= WARNING is forwarded fire-and-forget into Supabase via
# SupabasePersistence.append_pipeline_event. Defined as a callable so this
# module has zero import dependency on persistence.runtime (persistence.runtime
# imports core.logging; the reverse would be circular).
_PERSIST_SINK: Callable[[dict[str, Any]], None] | None = None


def set_persistent_event_sink(sink: Callable[[dict[str, Any]], None] | None) -> None:
    """Register (or clear) the write-through sink that forwards structured
    log events to Supabase. Called once at worker/web startup after the
    persistence client is ready."""
    global _PERSIST_SINK
    _PERSIST_SINK = sink


# Dedup window: identical (event, level, project_id, job_key, phase, error_type)
# emissions within this many seconds are collapsed into a single payload with
# `repeat_count` and `last_seen_at` populated. The window resets on flush, so a
# truly long-running noisy condition still produces one row per window instead
# of one row per emission. Pulled from env so noisy environments can shorten or
# disable it (set to 0 to bypass dedup entirely).
_LOG_DEDUP_WINDOW_SECONDS = max(0, int(os.getenv("MORPHEUSWIRE_LOG_DEDUP_WINDOW", "30") or 0))
_LOG_DEDUP_MAX_BURST = max(1, int(os.getenv("MORPHEUSWIRE_LOG_DEDUP_MAX_BURST", "200") or 1))

_DEDUP_LOCK = threading.Lock()
_DEDUP_BUCKETS: dict[str, dict[str, Any]] = {}


def _dedup_key(payload: dict[str, Any]) -> str:
    fields = payload.get("fields") or {}
    return "|".join(
        str(part or "")
        for part in (
            payload.get("event"),
            payload.get("level"),
            payload.get("project_id"),
            fields.get("job_key") or fields.get("run_id"),
            fields.get("phase"),
            payload.get("error_type") or fields.get("error_type"),
        )
    )


def _flush_dedup_bucket(bucket: dict[str, Any]) -> None:
    sink = _PERSIST_SINK
    if sink is None:
        return
    final = dict(bucket["payload"])
    final["repeat_count"] = int(bucket["count"])
    final["last_seen_at"] = bucket["last_seen_at"]
    final["dedup_key"] = bucket["key"]
    try:
        sink(final)
    except Exception as exc:  # pragma: no cover - observability path
        logging.getLogger(__name__).debug(
            "persist_event_sink_failed",
            extra={
                "event": "persist_event_sink_failed",
                "fields": {"error_type": type(exc).__name__, "error": str(exc)[:300]},
            },
        )


def _route_through_dedup(payload: dict[str, Any]) -> None:
    """Collapse identical bursts into one row + counter inside the window.

    First emission of a (key) flushes immediately so the operator sees the
    error in real time. Subsequent emissions within the window only bump the
    counter and the last_seen_at; on window expiry (or burst cap) the bucket
    is flushed as a fresh aggregate row.
    """
    if _LOG_DEDUP_WINDOW_SECONDS <= 0:
        _persist_event_safely(payload)
        return

    key = _dedup_key(payload)
    now = datetime.now(timezone.utc)
    flush_targets: list[dict[str, Any]] = []
    immediate: dict[str, Any] | None = None

    with _DEDUP_LOCK:
        # Opportunistic GC: flush any expired buckets so we don't leak memory
        # on a process that emits a wide variety of one-off warnings.
        expired_keys = [
            k
            for k, b in _DEDUP_BUCKETS.items()
            if (now - b["window_start"]).total_seconds() >= _LOG_DEDUP_WINDOW_SECONDS
        ]
        for k in expired_keys:
            flush_targets.append(_DEDUP_BUCKETS.pop(k))

        bucket = _DEDUP_BUCKETS.get(key)
        if bucket is None:
            bucket = {
                "key": key,
                "payload": payload,
                "count": 1,
                "window_start": now,
                "last_seen_at": now.isoformat(),
                "first_seen_emitted": True,
            }
            _DEDUP_BUCKETS[key] = bucket
            immediate = dict(payload)
            immediate["repeat_count"] = 1
            immediate["last_seen_at"] = bucket["last_seen_at"]
            immediate["dedup_key"] = key
        else:
            bucket["count"] += 1
            bucket["last_seen_at"] = now.isoformat()
            bucket["payload"] = payload
            if bucket["count"] >= _LOG_DEDUP_MAX_BURST:
                flush_targets.append(_DEDUP_BUCKETS.pop(key))

    for expired in flush_targets:
        if expired.get("count", 0) > 1:
            _flush_dedup_bucket(expired)
    if immediate is not None:
        try:
            sink = _PERSIST_SINK
            if sink is not None:
                sink(immediate)
        except Exception as exc:  # pragma: no cover - observability path
            logging.getLogger(__name__).debug(
                "persist_event_sink_failed",
                extra={
                    "event": "persist_event_sink_failed",
                    "fields": {"error_type": type(exc).__name__, "error": str(exc)[:300]},
                },
            )


def flush_log_dedup_buckets() -> None:
    """Force-flush every open dedup bucket. Call on graceful shutdown so
    in-flight aggregates aren't lost when the worker stops."""
    with _DEDUP_LOCK:
        pending = list(_DEDUP_BUCKETS.values())
        _DEDUP_BUCKETS.clear()
    for bucket in pending:
        if bucket.get("count", 0) > 1:
            _flush_dedup_bucket(bucket)


def _persist_event_safely(payload: dict[str, Any]) -> None:
    """Invoke the sink, swallowing any exception so logging failures never
    propagate to the caller. The sink itself is expected to be non-blocking."""
    sink = _PERSIST_SINK
    if sink is None:
        return
    try:
        sink(payload)
    except Exception as exc:  # pragma: no cover - pure observability path
        # Log at DEBUG via the stdlib logger directly. Going through log_event /
        # log_exception here would re-enter this sink (level >= WARNING) and
        # can recurse if the sink itself is the failure source. DEBUG bypasses
        # that path and still surfaces the failure when MORPHEUSWIRE_LOG_LEVEL=DEBUG.
        logging.getLogger(__name__).debug(
            "persist_event_sink_failed",
            extra={
                "event": "persist_event_sink_failed",
                "fields": {"error_type": type(exc).__name__, "error": str(exc)[:300]},
            },
        )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return str(value)


_PII_REDACTION_ENABLED = str(
    os.getenv("MORPHEUSWIRE_PII_REDACTION", "1"),
).strip().lower() not in {"0", "false", "no", "off"}


def _apply_pii_redaction(payload: dict[str, Any]) -> dict[str, Any]:
    """Apply PII redaction to log payloads when enabled."""
    if not _PII_REDACTION_ENABLED:
        return payload
    try:
        from observability.pii_redactor import redact_payload
        return redact_payload(payload)
    except ImportError:
        return payload


class StructuredFormatter(logging.Formatter):
    def __init__(self, *, service_name: str, as_json: bool) -> None:
        super().__init__()
        self.service_name = service_name
        self.as_json = as_json

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": _utc_now(),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": record.getMessage(),
        }
        event = getattr(record, "event", None)
        if event:
            payload["event"] = event
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict) and fields:
            payload["fields"] = _json_safe(fields)
        request_id = getattr(record, "request_id", None)
        if request_id:
            payload["request_id"] = request_id
        project_id = getattr(record, "project_id", None)
        if project_id:
            payload["project_id"] = project_id
        # Promote trace-correlation keys stamped by CorrelationLogFilter
        # (graph/api.py) to top-level JSON so log aggregators can index them
        # directly without parsing nested JSONB.
        correlation_id = getattr(record, "correlation_id", None)
        if correlation_id:
            payload["correlation_id"] = correlation_id
        trace_id = getattr(record, "trace_id", None)
        if trace_id:
            payload["trace_id"] = trace_id
        span_id = getattr(record, "span_id", None)
        if span_id:
            payload["span_id"] = span_id
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        payload = _apply_pii_redaction(payload)

        if self.as_json:
            return json.dumps(payload, ensure_ascii=True)

        field_suffix = ""
        if "fields" in payload:
            field_suffix = f" fields={json.dumps(payload['fields'], ensure_ascii=True, sort_keys=True)}"
        request_suffix = f" request_id={payload['request_id']}" if "request_id" in payload else ""
        project_suffix = f" project_id={payload['project_id']}" if "project_id" in payload else ""
        event_suffix = f" event={payload['event']}" if "event" in payload else ""
        cid_suffix = f" correlation_id={payload['correlation_id']}" if "correlation_id" in payload else ""
        tid_suffix = f" trace_id={payload['trace_id']}" if "trace_id" in payload else ""
        line = (
            f"{payload['ts']} level={payload['level']} service={self.service_name} "
            f"logger={payload['logger']}{event_suffix}{request_suffix}{project_suffix}"
            f"{cid_suffix}{tid_suffix} message={payload['message']}{field_suffix}"
        )
        if "exception" in payload:
            return f"{line}\n{payload['exception']}"
        return line


def _quiet_http_client_loggers() -> None:
    # httpx INFO is one line per Supabase poll (~2s). On Railway that flood
    # hits the log rate limit and drops the pipeline errors we need
    # (live 2026-08-12 worker: 65–68 messages dropped per burst).
    for noisy in ("httpx", "httpcore", "httpcore.http11", "httpcore.connection"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def configure_logging(service_name: str) -> logging.Logger:
    global _ROOT_CONFIGURED
    root = logging.getLogger()
    _quiet_http_client_loggers()
    if service_name in _CONFIGURED:
        return logging.getLogger(service_name)

    if _ROOT_CONFIGURED:
        _CONFIGURED.add(service_name)
        return logging.getLogger(service_name)

    level_name = str(os.getenv("MORPHEUSWIRE_LOG_LEVEL") or "INFO").strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    root.setLevel(level)

    as_json = str(os.getenv("MORPHEUSWIRE_LOG_JSON") or "1").strip().lower() not in {"0", "false", "no", "off"}
    formatter = StructuredFormatter(service_name=service_name, as_json=as_json)

    root.handlers.clear()

    # stderr, never stdout: the desktop app reads each CLI command's single
    # JSON answer from stdout, and a log line there corrupts it.
    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    # Attach external log aggregator if configured.  Fail-open: any import
    # or configuration error is logged at WARNING then ignored so the rest
    # of configure_logging() completes normally.
    aggregator = os.getenv("MORPHEUSWIRE_LOG_AGGREGATOR", "").strip().lower()
    if aggregator and aggregator != "stdout":
        try:
            from observability.log_shipper import configure_log_shipping
            shipper = configure_log_shipping(destination=aggregator, service_name=service_name)
            shipper.setLevel(level)
            shipper.setFormatter(formatter)
            root.addHandler(shipper)
        except Exception as _ship_exc:  # pragma: no cover - defensive
            logging.getLogger(__name__).warning(
                "log_shipper_attach_failed aggregator=%s error=%s",
                aggregator,
                _ship_exc,
            )

    log_dir_value = str(os.getenv("MORPHEUSWIRE_LOG_DIR") or "").strip()
    if log_dir_value:
        log_dir = Path(log_dir_value).expanduser().resolve()
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = _ContentionTolerantRotatingFileHandler(
            log_dir / f"{service_name}.log",
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    logging.captureWarnings(True)
    _ROOT_CONFIGURED = True
    _CONFIGURED.add(service_name)
    logger = logging.getLogger(service_name)
    logger.propagate = True
    return logger


def _build_extra(fields: dict[str, Any]) -> tuple[str | None, str | None, dict[str, Any]]:
    request_id = fields.pop("request_id", None)
    project_id = fields.pop("project_id", None)
    return (
        str(request_id).strip() if request_id else None,
        str(project_id).strip() if project_id else None,
        fields,
    )


def log_event(logger: logging.Logger, level: int, event: str, /, **fields: Any) -> None:
    message = str(fields.pop("message", event) or event)
    request_id, project_id, payload_fields = _build_extra(fields)
    extra: dict[str, Any] = {"event": event, "fields": payload_fields}
    if request_id:
        extra["request_id"] = request_id
    if project_id:
        extra["project_id"] = project_id
    logger.log(level, message, extra=extra)
    # Write-through: at WARNING or higher, forward to the persistent sink so
    # every structured problem across the stack lands in one queryable table.
    # DEBUG/INFO events stay local to stdout so the sink doesn't drown in noise.
    if level >= logging.WARNING and _PERSIST_SINK is not None:
        _route_through_dedup(
            {
                "event": event,
                "level": _level_to_label(level),
                "message": message,
                "fields": payload_fields,
                "project_id": project_id,
                "request_id": request_id,
            }
        )


def log_exception(
    logger: logging.Logger,
    event: str,
    exc: BaseException,
    /,
    *,
    level: int = logging.ERROR,
    **fields: Any,
) -> None:
    message = str(fields.pop("message", str(exc) or event) or event)
    request_id, project_id, payload_fields = _build_extra(fields)
    extra: dict[str, Any] = {"event": event, "fields": payload_fields}
    if request_id:
        extra["request_id"] = request_id
    if project_id:
        extra["project_id"] = project_id
    logger.log(level, message, exc_info=(type(exc), exc, exc.__traceback__), extra=extra)
    if level >= logging.WARNING and _PERSIST_SINK is not None:
        _route_through_dedup(
            {
                "event": event,
                "level": _level_to_label(level),
                "message": message,
                "fields": payload_fields,
                "project_id": project_id,
                "request_id": request_id,
                "error_type": type(exc).__name__,
            }
        )


def _level_to_label(level: int) -> str:
    if level >= logging.CRITICAL:
        return "critical"
    if level >= logging.ERROR:
        return "error"
    if level >= logging.WARNING:
        return "warning"
    if level >= logging.INFO:
        return "info"
    return "debug"
