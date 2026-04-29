from __future__ import annotations

import json

import pytest

from pathlib import Path

from llm.xai_client import (
    DEFAULT_REASONING_MODEL,
    DEFAULT_STAGE1_REASONING_MODEL,
    XAIClient,
    _parse_json_response,
    resolve_model_alias,
)


class _FakeCompletions:
    def __init__(self) -> None:
        self.requests: list[dict] = []

    async def create(self, **kwargs):
        self.requests.append(kwargs)

        class _Message:
            content = '{"description":"aligned"}'

        class _Choice:
            message = _Message()

        class _Response:
            choices = [_Choice()]

        return _Response()


def test_generate_json_with_image_builds_multimodal_request(tmp_path: Path) -> None:
    image_path = tmp_path / "sample.png"
    image_path.write_bytes(b"\x89PNG\r\n\x1a\n")

    client = XAIClient(api_key="test-key")
    fake = _FakeCompletions()
    client.client.chat.completions = fake

    import asyncio

    result = asyncio.run(
        client.generate_json_with_image(
            image_path=image_path,
            prompt="Align this entity to the uploaded reference.",
            schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {"description": {"type": "string"}},
                "required": ["description"],
            },
            system_prompt="Return concise JSON only.",
            model="grok-4-1-fast-reasoning",
            task_hint="entity_review_alignment",
        )
    )

    assert result == {"description": "aligned"}
    request = fake.requests[0]
    user_content = request["messages"][1]["content"]
    assert user_content[0]["type"] == "image_url"
    assert user_content[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert user_content[1]["type"] == "text"


def test_model_aliases_keep_phase_models_distinct() -> None:
    assert resolve_model_alias(DEFAULT_STAGE1_REASONING_MODEL, task_hint="creative_coordinator") == DEFAULT_STAGE1_REASONING_MODEL
    assert resolve_model_alias(DEFAULT_REASONING_MODEL, task_hint="prose_worker_scene_01") == DEFAULT_REASONING_MODEL


class TestParseJsonResponse:
    """_parse_json_response exists because Grok sometimes returns valid JSON
    followed by extra text or wraps the payload in markdown fences despite
    strict json_schema mode. Phase 2b frame enrichment was failing across
    every frame on production with `Extra data: line 2 column 1` until this
    helper was introduced."""

    def test_plain_json(self) -> None:
        assert _parse_json_response('{"a": 1}') == {"a": 1}

    def test_object_followed_by_trailing_prose(self) -> None:
        # This is the exact shape that broke production frame enrichment:
        # a complete JSON object, then a newline, then extra text.
        raw = '{"frame_id": "f_001", "composition": {"shot": "medium"}}\nThanks for the request!'
        assert _parse_json_response(raw) == {
            "frame_id": "f_001",
            "composition": {"shot": "medium"},
        }

    def test_object_followed_by_second_object(self) -> None:
        raw = '{"first": 1}\n{"second": 2}'
        assert _parse_json_response(raw) == {"first": 1}

    def test_markdown_json_fence(self) -> None:
        raw = "```json\n{\"framing\": \"wide\"}\n```"
        assert _parse_json_response(raw) == {"framing": "wide"}

    def test_markdown_bare_fence(self) -> None:
        raw = "```\n{\"framing\": \"wide\"}\n```"
        assert _parse_json_response(raw) == {"framing": "wide"}

    def test_leading_whitespace(self) -> None:
        raw = "   \n\n{\"ok\": true}\n"
        assert _parse_json_response(raw) == {"ok": True}

    def test_unrecoverable_garbage_raises(self) -> None:
        with pytest.raises(json.JSONDecodeError):
            _parse_json_response("not json at all")

    def test_bare_list_without_recoverable_dict_re_raises(self) -> None:
        # No recoverable dict embedded; original error surfaces so the caller
        # can retry rather than silently accepting a partial list.
        with pytest.raises(json.JSONDecodeError):
            _parse_json_response('[1, 2, 3]\nextra')

    def test_preamble_string_then_json_object(self) -> None:
        # This is the exact shape we saw in production frame enrichment:
        # a ~200-char bare string followed by a newline and the real JSON
        # object. Previous helper version re-raised because raw_decode saw a
        # string at position 0; new helper walks to the first `{` and parses
        # the embedded object.
        preamble = '"Let me analyze this frame carefully before returning structured data."'
        obj = '{"frame_id": "f_001", "composition": {"shot": "medium"}}'
        raw = f"{preamble}\n{obj}\nAll done!"
        result = _parse_json_response(raw)
        assert result == {"frame_id": "f_001", "composition": {"shot": "medium"}}

    def test_reasoning_preamble_then_json(self) -> None:
        raw = "I need to consider the character staging. Here's the answer:\n{\"ok\": true}"
        assert _parse_json_response(raw) == {"ok": True}

    def test_preamble_list_then_json_object(self) -> None:
        raw = '[1, 2, 3]\n{"ok": true}'
        assert _parse_json_response(raw) == {"ok": True}
