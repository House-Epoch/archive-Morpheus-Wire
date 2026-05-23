from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from pipeline.llm.xai_client import STRUCTURED_TEXT_SCHEMA, SyncXAIClient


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
    assert request["model"] == "grok-latest"
    assert request["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "screenwire_text_response",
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
    assert request["model"] == "grok-latest"
    assert request["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "unit_schema",
            "schema": schema,
            "strict": True,
        },
    }
    assert request["extra_headers"] == {"x-grok-conv-id": "cache-key"}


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
