from __future__ import annotations

import contextvars
import logging
from pathlib import Path
from typing import Any

from web.sidecar_logging import (
    SidecarLoggingDependencies,
    create_sidecar_log_helpers,
    replicate_trace_fields,
    tail_text,
)


def _helpers(calls: list[tuple[str, dict[str, Any]]]):
    request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
    project_dir_var: contextvars.ContextVar[Path | None] = contextvars.ContextVar("project_dir", default=None)

    def raw_log_event(_logger, _level, event, **fields):  # type: ignore[no-untyped-def]
        calls.append((event, fields))

    def raw_log_exception(_logger, event, _exc, *, level=logging.ERROR, **fields):  # type: ignore[no-untyped-def]
        fields["level"] = level
        calls.append((event, fields))

    helpers = create_sidecar_log_helpers(
        SidecarLoggingDependencies(
            request_id_var=request_id_var,
            project_dir_var=project_dir_var,
            trace_fields=lambda: {"correlation_id": "cid-1", "service_origin": "worker"},
            raw_log_event=raw_log_event,
            raw_log_exception=raw_log_exception,
        )
    )
    return helpers, request_id_var, project_dir_var


def test_sidecar_log_event_injects_trace_defaults() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    helpers, _request_id_var, _project_dir_var = _helpers(calls)

    helpers.log_event(logging.getLogger("test"), logging.INFO, "event_name", service_origin="")

    assert calls[0][0] == "event_name"
    assert calls[0][1]["correlation_id"] == "cid-1"
    assert calls[0][1]["service_origin"] == "worker"
    assert calls[0][1]["timestamp_utc"]


def test_log_binds_request_and_project_context() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    helpers, request_id_var, project_dir_var = _helpers(calls)
    request_token = request_id_var.set("req-1")
    project_token = project_dir_var.set(Path("/tmp/project_1"))
    try:
        helpers.log("HTTP", "handled")
    finally:
        project_dir_var.reset(project_token)
        request_id_var.reset(request_token)

    assert calls[0][0] == "HTTP"
    assert calls[0][1]["message"] == "handled"
    assert calls[0][1]["request_id"] == "req-1"
    assert calls[0][1]["project_id"] == "project_1"


def test_tail_text_and_replicate_trace_fields() -> None:
    assert tail_text("a\nb\nc", max_lines=2) == "b\nc"
    assert tail_text("abcdef", max_chars=3).endswith("\ndef")

    fields = replicate_trace_fields(
        {
            "X-MorpheusWire-Run-Id": " run-1 ",
            "X-MorpheusWire-Phase": "5",
            "X-MorpheusWire-Frame-Id": " f1 ",
            "X-MorpheusWire-Asset-Id": " asset1 ",
        },
        existing=True,
    )

    assert fields == {
        "existing": True,
        "run_id": "run-1",
        "phase": "5",
        "frame_id": "f1",
        "asset_id": "asset1",
    }
