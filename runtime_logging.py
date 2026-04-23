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

# Pluggable persistent-event sink. When set, every log_event / log_exception
# call with level >= WARNING is forwarded fire-and-forget into Supabase via
# SupabasePersistence.append_pipeline_event. Defined as a callable so this
# module has zero import dependency on supabase_persistence (supabase_persistence
# imports runtime_logging; the reverse would be circular).
_PERSIST_SINK: Callable[[dict[str, Any]], None] | None = None


def set_persistent_event_sink(sink: Callable[[dict[str, Any]], None] | None) -> None:
    """Register (or clear) the write-through sink that forwards structured
    log events to Supabase. Called once at worker/web startup after the
    persistence client is ready."""
    global _PERSIST_SINK
    _PERSIST_SINK = sink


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
        # that path and still surfaces the failure when SCREENWIRE_LOG_LEVEL=DEBUG.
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
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return str(value)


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
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        if self.as_json:
            return json.dumps(payload, ensure_ascii=True)

        field_suffix = ""
        if "fields" in payload:
            field_suffix = f" fields={json.dumps(payload['fields'], ensure_ascii=True, sort_keys=True)}"
        request_suffix = f" request_id={payload['request_id']}" if "request_id" in payload else ""
        project_suffix = f" project_id={payload['project_id']}" if "project_id" in payload else ""
        event_suffix = f" event={payload['event']}" if "event" in payload else ""
        line = (
            f"{payload['ts']} level={payload['level']} service={self.service_name} "
            f"logger={payload['logger']}{event_suffix}{request_suffix}{project_suffix} "
            f"message={payload['message']}{field_suffix}"
        )
        if "exception" in payload:
            return f"{line}\n{payload['exception']}"
        return line


def configure_logging(service_name: str) -> logging.Logger:
    global _ROOT_CONFIGURED
    root = logging.getLogger()
    if service_name in _CONFIGURED:
        return logging.getLogger(service_name)

    if _ROOT_CONFIGURED:
        _CONFIGURED.add(service_name)
        return logging.getLogger(service_name)

    level_name = str(os.getenv("SCREENWIRE_LOG_LEVEL") or "INFO").strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    root.setLevel(level)

    as_json = str(os.getenv("SCREENWIRE_LOG_JSON") or "1").strip().lower() not in {"0", "false", "no", "off"}
    formatter = StructuredFormatter(service_name=service_name, as_json=as_json)

    root.handlers.clear()

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    log_dir_value = str(os.getenv("SCREENWIRE_LOG_DIR") or "").strip()
    if log_dir_value:
        log_dir = Path(log_dir_value).expanduser().resolve()
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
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
        _persist_event_safely(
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
        _persist_event_safely(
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
