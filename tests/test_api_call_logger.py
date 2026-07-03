from __future__ import annotations

import asyncio

from observability.api_call_logger import (
    activate_full_pipeline_observability,
    full_pipeline_observability_enabled,
    record_api_call,
    record_api_call_async,
)


def test_api_call_logger_omits_payload_without_beta_capture() -> None:
    rows = []

    with activate_full_pipeline_observability(False):
        with record_api_call(
            provider="xai",
            api_name="chat.completions",
            method="POST",
            endpoint="/chat/completions",
            request_payload={"prompt": "hello", "api_key": "secret"},
            writer=rows.append,
        ) as call:
            call.set_response({"ok": True}, status_code=200, request_id="req_1")

    row = rows[0]
    assert row["success"] is True
    assert row["raw_payload_captured"] is False
    assert "request_payload_sanitized" not in row
    assert row["request_id"] == "req_1"


def test_api_call_logger_captures_sanitized_payload_when_beta_enabled() -> None:
    rows = []

    with activate_full_pipeline_observability(True, project_id="project-a", job_key="job-a"):
        assert full_pipeline_observability_enabled() is True
        with record_api_call(
            provider="replicate",
            api_name="predictions.create",
            method="POST",
            endpoint="/v1/models/test/predictions",
            request_payload={
                "input": {
                    "prompt": "contact test@example.com",
                    "authorization": "Bearer abcdefghijklmnopqrstuvwxyz",
                    "image": "data:image/png;base64," + "a" * 2000,
                }
            },
            writer=rows.append,
        ) as call:
            call.set_response({"id": "pred_1", "status": "succeeded"}, status_code=201)

    row = rows[0]
    assert row["project_id"] == "project-a"
    assert row["job_key"] == "job-a"
    assert row["raw_payload_captured"] is True
    request_payload = row["request_payload_sanitized"]
    assert request_payload["input"]["prompt"] == "contact [EMAIL]"
    assert request_payload["input"]["authorization"] == "[REDACTED]"
    assert str(request_payload["input"]["image"]).startswith("<data-image:")


def test_api_call_logger_async_marks_exception_failure() -> None:
    rows = []

    async def exercise() -> None:
        try:
            async with record_api_call_async(
                provider="xai",
                api_name="images.generations",
                method="POST",
                endpoint="/images/generations",
                writer=rows.append,
            ):
                raise RuntimeError("upstream down")
        except RuntimeError:
            pass

    asyncio.run(exercise())

    assert rows[0]["success"] is False
    assert rows[0]["error_type"] == "RuntimeError"
    assert "upstream down" in rows[0]["error_message"]
