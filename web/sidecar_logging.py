from __future__ import annotations

import contextvars
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class SidecarLoggingDependencies:
    request_id_var: contextvars.ContextVar[str | None]
    project_dir_var: contextvars.ContextVar[Path | None]
    trace_fields: Callable[[], dict[str, Any]]
    raw_log_event: Callable[..., None]
    raw_log_exception: Callable[..., None]


@dataclass(frozen=True)
class SidecarLogHelpers:
    inject_trace_fields: Callable[[dict[str, Any]], dict[str, Any]]
    log_event: Callable[..., None]
    log_exception: Callable[..., None]
    log: Callable[..., None]
    log_exception_with_context: Callable[..., None]


def create_sidecar_log_helpers(deps: SidecarLoggingDependencies) -> SidecarLogHelpers:
    def inject_trace_fields(fields: dict[str, Any]) -> dict[str, Any]:
        bundle = deps.trace_fields()
        for key, value in bundle.items():
            if fields.get(key) in (None, "") and value:
                fields[key] = value
        if not fields.get("service_origin"):
            fields["service_origin"] = "web"
        if not fields.get("timestamp_utc"):
            fields["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
        return fields

    def sidecar_log_event(logger, level, event, /, **fields):  # type: ignore[no-untyped-def]
        deps.raw_log_event(logger, level, event, **inject_trace_fields(dict(fields)))

    def sidecar_log_exception(
        logger,
        event,
        exc,
        /,
        *,
        level: int = logging.ERROR,
        **fields,
    ):  # type: ignore[no-untyped-def]
        deps.raw_log_exception(logger, event, exc, level=level, **inject_trace_fields(dict(fields)))

    def log(module: str, message: str, **fields: Any) -> None:
        logger = logging.getLogger(module)
        request_id = fields.pop("request_id", None) or deps.request_id_var.get()
        project_dir = deps.project_dir_var.get()
        project_id = fields.pop("project_id", None) or (project_dir.name if project_dir else None)
        sidecar_log_event(
            logger,
            logging.INFO,
            module,
            message=message,
            request_id=request_id,
            project_id=project_id,
            **fields,
        )

    def log_exception_with_context(
        module: str,
        event: str,
        exc: BaseException,
        *,
        level: int = logging.ERROR,
        **fields: Any,
    ) -> None:
        logger = logging.getLogger(module)
        request_id = fields.pop("request_id", None) or deps.request_id_var.get()
        project_dir = deps.project_dir_var.get()
        project_id = fields.pop("project_id", None) or (project_dir.name if project_dir else None)
        sidecar_log_exception(
            logger,
            event,
            exc,
            level=level,
            request_id=request_id,
            project_id=project_id,
            **fields,
        )

    return SidecarLogHelpers(
        inject_trace_fields=inject_trace_fields,
        log_event=sidecar_log_event,
        log_exception=sidecar_log_exception,
        log=log,
        log_exception_with_context=log_exception_with_context,
    )


def tail_text(value: str | bytes | None, *, max_lines: int = 40, max_chars: int = 4000) -> str:
    if value is None:
        return ""
    text = value.decode(errors="ignore") if isinstance(value, bytes) else str(value)
    text = text.strip()
    if not text:
        return ""
    lines = text.splitlines()
    if len(lines) > max_lines:
        text = "\n".join(lines[-max_lines:])
    if len(text) > max_chars:
        text = f"...<truncated {len(text) - max_chars} chars>\n{text[-max_chars:]}"
    return text


def replicate_trace_fields(headers: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    payload = dict(fields)
    headers = headers or {}
    run_id = str(headers.get("X-MorpheusWire-Run-Id") or "").strip()
    phase = str(headers.get("X-MorpheusWire-Phase") or "").strip()
    frame_id = str(headers.get("X-MorpheusWire-Frame-Id") or "").strip()
    asset_id = str(headers.get("X-MorpheusWire-Asset-Id") or "").strip()
    if run_id:
        payload["run_id"] = run_id
    if phase:
        payload["phase"] = phase
    if frame_id:
        payload["frame_id"] = frame_id
    if asset_id:
        payload["asset_id"] = asset_id
    return payload
