from __future__ import annotations

import json
import logging as std_logging
from pathlib import Path

from core import logging as core_logging


def test_log_event_routes_warning_to_persistent_sink(monkeypatch) -> None:
    payloads: list[dict[str, object]] = []
    logger = std_logging.getLogger("tests.core_logging.event")
    logger.handlers = [std_logging.NullHandler()]
    logger.propagate = False

    monkeypatch.setattr(core_logging, "_LOG_DEDUP_WINDOW_SECONDS", 0)
    core_logging.set_persistent_event_sink(payloads.append)
    try:
        core_logging.log_event(
            logger,
            std_logging.WARNING,
            "quota_warning",
            project_id="project-a",
            request_id="request-a",
            phase="phase-1",
            message="quota crossed",
        )
    finally:
        core_logging.set_persistent_event_sink(None)

    assert payloads == [
        {
            "event": "quota_warning",
            "level": "warning",
            "message": "quota crossed",
            "fields": {"phase": "phase-1"},
            "project_id": "project-a",
            "request_id": "request-a",
        }
    ]


def test_structured_formatter_serializes_json_safe_fields() -> None:
    logger = std_logging.getLogger("tests.core_logging.formatter")
    record = logger.makeRecord(
        logger.name,
        std_logging.INFO,
        __file__,
        1,
        "formatted",
        args=(),
        exc_info=None,
        extra={
            "event": "event-a",
            "fields": {"path": Path("project/file.txt")},
            "request_id": "request-a",
            "project_id": "project-a",
        },
    )
    formatter = core_logging.StructuredFormatter(
        service_name="morpheuswire-test",
        as_json=True,
    )

    payload = json.loads(formatter.format(record))

    assert payload["event"] == "event-a"
    assert payload["fields"] == {"path": "project/file.txt"}
    assert payload["request_id"] == "request-a"
    assert payload["project_id"] == "project-a"


def test_configure_logging_quiets_httpx_poll_flood() -> None:
    httpx_logger = std_logging.getLogger("httpx")
    previous = httpx_logger.level
    try:
        httpx_logger.setLevel(std_logging.INFO)
        core_logging.configure_logging("morpheuswire-test-httpx")
        assert httpx_logger.level >= std_logging.WARNING
    finally:
        httpx_logger.setLevel(previous)
