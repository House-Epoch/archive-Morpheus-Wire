import json
from types import SimpleNamespace

import pytest

from pipeline.llm.xai_client import SyncXAIClient, _parse_json_response


def test_parse_json_response_recovers_top_level_object_after_preamble() -> None:
    payload = _parse_json_response('reasoning text\n{"ok": true}', context="unit")
    assert payload == {"ok": True}


def test_parse_json_response_does_not_recover_nested_object_from_malformed_wrapper() -> None:
    raw = (
        '{"source_line_count":10,"scene_count":1,"arc_notes":"x","scenes":'
        '[{"scene_number":1,"title":"Opening"}]'
    )

    with pytest.raises(json.JSONDecodeError):
        _parse_json_response(raw, context="scene_map")


class _FakeChatCompletions:
    def __init__(self) -> None:
        self.request: dict | None = None

    def create(self, **request):
        self.request = request
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
            usage=None,
            id="chat-test",
        )


class _FakeResponses:
    def __init__(self) -> None:
        self.request: dict | None = None

    def create(self, **request):
        self.request = request
        return SimpleNamespace(output_text="ok", output=[], usage=None, id="responses-test")


def _sync_client_with_fake_transport() -> tuple[SyncXAIClient, _FakeChatCompletions, _FakeResponses]:
    client = SyncXAIClient.__new__(SyncXAIClient)
    chat_completions = _FakeChatCompletions()
    responses = _FakeResponses()
    client.client = SimpleNamespace(
        chat=SimpleNamespace(completions=chat_completions),
        responses=responses,
    )
    return client, chat_completions, responses


def test_sync_chat_disables_grok43_reasoning_by_default() -> None:
    client, chat_completions, _responses = _sync_client_with_fake_transport()

    assert client.generate_text(prompt="hello", model="grok-4.3-latest") == "ok"

    assert chat_completions.request is not None
    assert chat_completions.request["reasoning_effort"] == "none"


def test_sync_responses_disables_grok43_reasoning_by_default() -> None:
    client, _chat_completions, responses = _sync_client_with_fake_transport()

    text, _response_id = client.generate_multi_agent(prompt="hello", model="grok-4.3-latest")

    assert text == "ok"
    assert responses.request is not None
    assert responses.request["reasoning"] == {"effort": "none"}
