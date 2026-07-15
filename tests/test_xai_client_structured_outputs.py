from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest

from pipeline.llm.xai_client import (
    _completed_usage_metadata,
    STRUCTURED_TEXT_SCHEMA,
    StructuredOutputSchemaError,
    StructuredOutputValidationError,
    SyncXAIClient,
    _request_usage_metadata,
)


def test_completed_usage_metadata_prefers_provider_charge_over_estimate() -> None:
    response = {
        "id": "call-1",
        "model": "grok-4.3",
        "usage": {
            "prompt_tokens": 1000,
            "completion_tokens": 200,
            "total_tokens": 1200,
            "charged_amount_usd": 0.0042,
        },
    }
    usage = _completed_usage_metadata(
        response,
        provider="xai",
        model="grok-4.3",
        metadata={"phase": "phase_1_outline"},
    )
    assert usage["total_tokens"] == 1200
    assert usage["provider_reported_cost_usd"] == 0.0042
    assert usage["cost_source"] == "provider_reported"
    assert usage["estimated_cost_usd"] > 0


def _chat_response(content: str):
    return SimpleNamespace(
        id="chatcmpl_test",
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
    )


class _FakeCompletions:
    def __init__(self, content: str):
        self.content = content
        self.request: dict = {}

    def create(self, **request):
        self.request = request
        return _chat_response(self.content)


class _FakeChat:
    def __init__(self, content: str):
        self.completions = _FakeCompletions(content)


class _FakeSDK:
    def __init__(self, *, chat_content: str = ""):
        self.chat = _FakeChat(chat_content)


def test_generate_text_uses_strict_json_schema_and_extracts_text() -> None:
    client = SyncXAIClient(api_key="test")
    fake = _FakeSDK(chat_content=json.dumps({"text": "hello from wrapper"}))
    client.client = fake  # type: ignore[assignment]

    result = client.generate_text(
        prompt="Say hello.",
        system_prompt="System contract.",
        model="grok-4.3",
        task_hint="unit-test",
        cache_key="cache-key",
    )

    assert result == "hello from wrapper"
    request = fake.chat.completions.request
    assert request["model"] == "grok-4.3"
    assert request["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "morpheuswire_text_response",
            "schema": STRUCTURED_TEXT_SCHEMA,
            "strict": True,
        },
    }
    assert "Runtime output contract" in request["messages"][0]["content"]
    assert request["extra_headers"] == {"x-grok-conv-id": "cache-key"}


def test_generate_json_uses_strict_xai_json_schema() -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
    }
    client = SyncXAIClient(api_key="test")
    fake = _FakeSDK(chat_content=json.dumps({"ok": True}))
    client.client = fake  # type: ignore[assignment]

    result = client.generate_json(
        prompt="Return ok.",
        system_prompt="System contract.",
        schema=schema,
        schema_name="unit_schema",
        model="grok-4.3",
        cache_key="cache-key",
    )

    assert result == {"ok": True}
    request = fake.chat.completions.request
    assert request["model"] == "grok-4.3"
    assert request["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "unit_schema",
            "schema": schema,
            "strict": True,
        },
    }
    assert "schema named 'unit_schema'" in request["messages"][0]["content"]
    assert request["extra_headers"] == {"x-grok-conv-id": "cache-key"}


def test_generate_json_succeeds_when_agent_telemetry_is_unavailable(monkeypatch) -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
    }
    client = SyncXAIClient(api_key="test")
    client.client = _FakeSDK(chat_content=json.dumps({"ok": True}))  # type: ignore[assignment]
    monkeypatch.setitem(sys.modules, "observability.agent_telemetry", None)

    result = client.generate_json(
        prompt="Return ok.",
        schema=schema,
        schema_name="unit_schema",
        model="grok-4.3",
    )

    assert result == {"ok": True}


def test_generate_json_rejects_invalid_schema_before_provider_contact() -> None:
    client = SyncXAIClient(api_key="test")
    fake = _FakeSDK(chat_content=json.dumps({"ok": True}))
    client.client = fake  # type: ignore[assignment]

    with pytest.raises(StructuredOutputSchemaError, match="not valid Draft 2020-12"):
        client.generate_json(
            prompt="Return ok.",
            schema={"type": "definitely_not_a_json_schema_type"},
            schema_name="invalid_contract",
            model="grok-4.3",
        )

    assert fake.chat.completions.request == {}


def test_generate_json_rejects_schema_invalid_provider_payload() -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
    }
    client = SyncXAIClient(api_key="test")
    fake = _FakeSDK(chat_content=json.dumps({"ok": "yes", "extra": 1}))
    client.client = fake  # type: ignore[assignment]

    with pytest.raises(StructuredOutputValidationError, match="violates JSON Schema"):
        client.generate_json(
            prompt="Return ok.",
            schema=schema,
            schema_name="unit_schema",
            model="grok-4.3",
        )


def test_request_usage_metadata_counts_prompt_schema_and_images() -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
    }
    metadata = _request_usage_metadata(
        [
            {"role": "system", "content": "System contract."},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Describe the frame."},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
                ],
            },
        ],
        schema_name="unit_schema",
        schema=schema,
        structured_output=True,
        max_tokens=123,
    )

    assert metadata["request_input_chars"] == len("System contract.") + len("Describe the frame.")
    assert metadata["request_message_count"] == 2
    assert metadata["request_image_count"] == 1
    assert metadata["request_image_bytes_estimate"] == 3
    assert metadata["request_json_schema_chars"] > 0
    assert len(metadata["request_json_schema_sha256"]) == 64
    assert metadata["request_json_schema_draft"] == "2020-12"
    assert metadata["schema_name"] == "unit_schema"
    assert metadata["structured_output"] is True
    assert metadata["max_output_tokens"] == 123


def test_legacy_generate_multi_agent_fails_closed() -> None:
    client = SyncXAIClient(api_key="test")
    fake = _FakeSDK(chat_content=json.dumps({"text": "healer result"}))
    client.client = fake  # type: ignore[assignment]

    with pytest.raises(RuntimeError, match="multi-agent model path is retired"):
        client.generate_multi_agent(
            prompt="Patch the graph.",
            system_prompt="Healer system prompt.",
            model="grok-latest",
            cache_key="healer-cache",
            previous_response_id="resp_prev",
        )

    assert fake.chat.completions.request == {}
