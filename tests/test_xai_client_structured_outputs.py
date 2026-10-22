from __future__ import annotations

import json
import sys
import base64
from types import SimpleNamespace

import pytest

from pipeline.llm.xai_client import (
    _cli_route_chat_create,
    _build_provider_profile,
    _completed_usage_metadata,
    STRUCTURED_TEXT_SCHEMA,
    StructuredOutputSchemaError,
    StructuredOutputValidationError,
    SyncXAIClient,
    _request_usage_metadata,
    validate_response_payload,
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


def test_completed_usage_metadata_prefers_exact_ticks_over_generic_cost() -> None:
    usage = _completed_usage_metadata(
        {
            "id": "call-ticks",
            "model": "grok-4.5",
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "cost": 99,
                "cost_in_usd_ticks": 123_456_789,
            },
        },
        provider="xai",
        model="grok-4.5",
        metadata=None,
    )
    assert usage["provider_cost_ticks"] == 123_456_789
    assert usage["provider_reported_cost_usd"] == pytest.approx(0.0123456789)


def _chat_response(content: str):
    return SimpleNamespace(
        id="chatcmpl_test",
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
    )


def _offline_route(content: str):
    """Inject a deterministic cli-route boundary; tests must never invoke Grok."""
    calls = []
    def route(provider, prompt, **options):
        calls.append({"provider": provider, "prompt": prompt, **options})
        return {"provider": provider, "text": content}
    return route, calls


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
    fake = _FakeSDK(chat_content=json.dumps({"text": "hello from wrapper"}))
    route, calls = _offline_route(fake.chat.completions.content)
    client = SyncXAIClient(api_key="test", route_call=route)

    result = client.generate_text(
        prompt="Say hello.",
        system_prompt="System contract.",
        model="grok-4.3",
        task_hint="unit-test",
        cache_key="cache-key",
    )

    assert result == "hello from wrapper"
    request = calls[0]
    assert request["provider"] == "grok"
    assert request["model"] == "grok-4.3"
    assert "Say hello." in request["prompt"]
    assert "Runtime output contract" in request["system"]
    assert "Return output matching this JSON contract" in request["system"]


def test_generate_json_uses_strict_xai_json_schema() -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
    }
    fake = _FakeSDK(chat_content=json.dumps({"ok": True}))
    route, calls = _offline_route(fake.chat.completions.content)
    client = SyncXAIClient(api_key="test", route_call=route)

    result = client.generate_json(
        prompt="Return ok.",
        system_prompt="System contract.",
        schema=schema,
        schema_name="unit_schema",
        model="grok-4.3",
        cache_key="cache-key",
    )

    assert result == {"ok": True}
    request = calls[0]
    assert request["provider"] == "grok"
    assert request["model"] == "grok-4.3"
    assert "Return output matching this JSON contract" in request["system"]
    assert "unit_schema" in request["system"]


def test_generate_json_succeeds_when_agent_telemetry_is_unavailable(monkeypatch) -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
    }
    route, _calls = _offline_route(json.dumps({"ok": True}))
    client = SyncXAIClient(api_key="test", route_call=route)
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
    fake = _FakeSDK(chat_content=json.dumps({"ok": "yes", "extra": 1}))
    route, _calls = _offline_route(fake.chat.completions.content)
    client = SyncXAIClient(api_key="test", route_call=route)

    with pytest.raises(StructuredOutputValidationError, match="violates JSON Schema"):
        client.generate_json(
            prompt="Return ok.",
            schema=schema,
            schema_name="unit_schema",
            model="grok-4.3",
        )


def test_legacy_external_provider_setting_fails_closed_before_route_call() -> None:
    called = False
    def route(*_args, **_kwargs):
        nonlocal called
        called = True
        return {"text": "should not run"}

    with pytest.raises(RuntimeError, match="not available through the local cli-route catalog"):
        _cli_route_chat_create({"messages": [{"role": "user", "content": "hello"}]},
                               _build_provider_profile("deepseek"), route_call=route)
    assert called is False


def test_legacy_image_request_becomes_cli_route_local_media(tmp_path, monkeypatch) -> None:
    from pathlib import Path

    monkeypatch.chdir(tmp_path)
    observed = {}
    def route(provider, prompt, **options):
        observed.update(provider=provider, prompt=prompt, **options)
        media = [Path(item) for item in options["media"]]
        assert len(media) == 1
        assert media[0].read_bytes() == b"test image"
        return {"text": "image reviewed"}

    result = _cli_route_chat_create({
        "model": "grok-4.3",
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b"test image").decode("ascii")}},
            {"type": "text", "text": "Describe this image."},
        ]}],
    }, _build_provider_profile("xai"), route_call=route)
    assert result.choices[0].message.content == "image reviewed"
    assert observed["prompt"] == "Describe this image."
    assert observed["provider"] == "grok"


def test_bounded_coercion_clamps_and_truncates_nested_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "barriers": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "x1": {"type": "number", "minimum": -1.0, "maximum": 1.0},
                        "blocking": {"type": "string", "minLength": 1, "maxLength": 16},
                    },
                    "required": ["x1", "blocking"],
                },
            },
        },
        "required": ["barriers"],
    }
    payload = {
        "barriers": [
            {
                "x1": -1.2,
                "blocking": "foreground courier crosses frame",
            }
        ]
    }

    result = validate_response_payload(
        payload,
        schema=schema,
        schema_name="bounded_contract",
    )

    assert result == {
        "barriers": [{"x1": -1.0, "blocking": "foreground"}]
    }
    assert "mechanically repaired 2 bounded field(s)" in caplog.text
    assert "foreground courier" not in caplog.text


def test_bounded_coercion_kill_switch_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STRUCTURED_OUTPUT_COERCE", "0")
    payload = {"x": 1.2}

    with pytest.raises(StructuredOutputValidationError, match="maximum"):
        validate_response_payload(
            payload,
            schema={
                "type": "object",
                "properties": {
                    "x": {"type": "number", "minimum": -1.0, "maximum": 1.0}
                },
                "required": ["x"],
                "additionalProperties": False,
            },
            schema_name="kill_switch_contract",
        )

    assert payload == {"x": 1.2}


@pytest.mark.parametrize(
    ("property_schema", "value", "error_fragment"),
    [
        ({"type": "integer", "minimum": 0}, -1.2, "minimum"),
        (
            {"type": "string", "enum": ["approved"], "maxLength": 8},
            "approvedx",
            "approved",
        ),
        ({"type": "string", "minLength": 1, "maxLength": 8}, "", "non-empty"),
    ],
)
def test_bounded_coercion_does_not_rescue_closed_constraints(
    property_schema: dict[str, object],
    value: object,
    error_fragment: str,
) -> None:
    payload = {"value": value}

    with pytest.raises(StructuredOutputValidationError, match=error_fragment):
        validate_response_payload(
            payload,
            schema={
                "type": "object",
                "properties": {"value": property_schema},
                "required": ["value"],
                "additionalProperties": False,
            },
            schema_name="closed_constraint_contract",
        )

    assert payload == {"value": value}


def test_bounded_coercion_does_not_rescue_composed_enum_constraint() -> None:
    payload = {"value": "approvedx"}

    with pytest.raises(StructuredOutputValidationError, match="approved"):
        validate_response_payload(
            payload,
            schema={
                "type": "object",
                "properties": {
                    "value": {
                        "type": "string",
                        "maxLength": 8,
                        "allOf": [{"enum": ["approved"]}],
                    }
                },
                "required": ["value"],
                "additionalProperties": False,
            },
            schema_name="composed_enum_contract",
        )

    assert payload == {"value": "approvedx"}


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_structured_output_rejects_non_finite_numbers(value: float) -> None:
    payload = {"value": value}

    with pytest.raises(StructuredOutputValidationError, match="non-finite number"):
        validate_response_payload(
            payload,
            schema={
                "type": "object",
                "properties": {
                    "value": {"type": "number", "minimum": -1.0, "maximum": 1.0}
                },
                "required": ["value"],
                "additionalProperties": False,
            },
            schema_name="finite_number_contract",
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
