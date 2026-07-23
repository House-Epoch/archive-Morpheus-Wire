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


def test_api_call_logger_separates_opted_in_content_from_operational_row() -> None:
    rows = []
    samples = []

    with activate_full_pipeline_observability(
        True,
        project_id="project-a",
        job_key="job-a",
        user_id="00000000-0000-0000-0000-000000000001",
        consent_event_id="00000000-0000-0000-0000-000000000002",
        policy_version="improvement-v1",
    ):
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
                    "signed_url": "https://assets.example/frame.png?token=private&variant=clean",
                }
            },
            writer=rows.append,
            improvement_writer=samples.append,
        ) as call:
            call.set_response({"id": "pred_1", "status": "succeeded"}, status_code=201)

    row = rows[0]
    assert row["project_id"] == "project-a"
    assert row["job_key"] == "job-a"
    assert row["raw_payload_captured"] is False
    assert "request_payload_sanitized" not in row
    assert row["prompt_text"] is None
    assert row["input_assets"] is None

    sample = samples[0]
    request_payload = sample["request_payload"]
    assert request_payload["input"]["prompt"] == "contact test@example.com"
    assert request_payload["input"]["authorization"] == "[REDACTED_SECRET]"
    assert request_payload["input"]["image"] == "data:image/png;base64," + "a" * 2000
    assert request_payload["input"]["signed_url"] == (
        "https://assets.example/frame.png?token=%5BREDACTED_SECRET%5D&variant=clean"
    )
    assert sample["consent_event_id"] == "00000000-0000-0000-0000-000000000002"


def test_explicit_capture_flag_cannot_bypass_missing_consent_context() -> None:
    rows = []
    samples = []

    with record_api_call(
        provider="xai",
        request_payload={"prompt": "private"},
        capture_raw=True,
        writer=rows.append,
        improvement_writer=samples.append,
    ):
        pass

    assert rows[0]["raw_payload_captured"] is False
    assert samples == []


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
    assert rows[0]["error_message"] == "Provider call failed; use status and request ID for investigation."
