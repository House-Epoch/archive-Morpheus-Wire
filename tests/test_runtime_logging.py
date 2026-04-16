from __future__ import annotations

import io
import json
import logging

from runtime_logging import StructuredFormatter, log_event, log_exception


def _build_logger(name: str) -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(StructuredFormatter(service_name="screenwire-test", as_json=True))
    logger = logging.getLogger(name)
    logger.handlers = [handler]
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    return logger, stream


def test_log_event_promotes_request_and_project_ids() -> None:
    logger, stream = _build_logger("test.runtime_logging.event")

    log_event(
        logger,
        logging.INFO,
        "queue_enqueue_failed",
        message="Queue enqueue failed",
        request_id="req-123",
        project_id="project-abc",
        job_name="frame_generation",
    )

    payload = json.loads(stream.getvalue().strip())
    assert payload["event"] == "queue_enqueue_failed"
    assert payload["message"] == "Queue enqueue failed"
    assert payload["request_id"] == "req-123"
    assert payload["project_id"] == "project-abc"
    assert payload["fields"]["job_name"] == "frame_generation"


def test_log_exception_emits_traceback_payload() -> None:
    logger, stream = _build_logger("test.runtime_logging.exception")

    try:
        raise RuntimeError("storage sync unavailable")
    except RuntimeError as exc:
        log_exception(
            logger,
            "supabase_request_failed",
            exc,
            project_id="project-abc",
            method="POST",
            path="/rest/v1/screenwire_projects",
        )

    payload = json.loads(stream.getvalue().strip())
    assert payload["event"] == "supabase_request_failed"
    assert payload["project_id"] == "project-abc"
    assert payload["fields"]["method"] == "POST"
    assert payload["fields"]["path"] == "/rest/v1/screenwire_projects"
    assert "RuntimeError: storage sync unavailable" in payload["exception"]
