"""REP specialists mode + Grok 4.3 task routing (smallest-effort revival)."""

from __future__ import annotations

import pytest

from pipeline.graph.phase2_node_rep import (
    _frame_contract_schema,
    _per_cast_bundle_schema,
    _phase2_model,
    _rep_specialists_mode,
)
from pipeline.llm.task_routes import (
    model_for_task,
    rep_specialists_mode,
    specialist_model,
    task_routing_enabled,
)
from pipeline.llm.xai_client import resolve_model_alias


def test_specialists_default_full(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_REP_SPECIALISTS", raising=False)
    assert rep_specialists_mode() == "full"
    assert _rep_specialists_mode() == "full"
    monkeypatch.setenv("MORPHEUSWIRE_REP_SPECIALISTS", "consolidated")
    assert rep_specialists_mode() == "consolidated"


def test_task_routing_specialist_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_TASK_ROUTING", "1")
    monkeypatch.setenv("MORPHEUSWIRE_GROK_SPECIALIST_MODEL", "grok-4.3")
    monkeypatch.setenv("MORPHEUSWIRE_GROK_SHELL_MODEL", "grok-4.3")
    assert task_routing_enabled() is True
    assert specialist_model() == "grok-4.3"
    assert model_for_task("phase2.cast_bundle") == "grok-4.3"
    assert model_for_task("phase2.frame_shell") == "grok-4.3"
    assert _phase2_model("phase2.prop_bundle") == "grok-4.3"
    assert resolve_model_alias("grok-latest", task_hint="phase2.cast_bundle") == "grok-4.3"


def test_phase2_provider_pinned_xai_even_under_deepseek_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Global DeepSeek must not steal Grok specialist seats (live E2E finding)."""
    from pipeline.llm.task_routes import (
        get_async_phase2_client,
        looks_like_grok_model,
        provider_for_task,
        specialist_provider,
    )

    monkeypatch.setenv("MORPHEUSWIRE_LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("MORPHEUSWIRE_TASK_ROUTING", "1")
    assert looks_like_grok_model("grok-4.3") is True
    assert provider_for_task("phase2.cast_bundle") == "xai"
    assert provider_for_task("phase2.frame_shell", model="grok-4.3") == "xai"
    assert specialist_provider() == "xai"
    # Client construction pins profile to xAI (needs a dummy key).
    monkeypatch.setenv("XAI_API_KEY", "test-xai-key-not-real")
    client = get_async_phase2_client(api_key="test-xai-key-not-real")
    assert client.profile.name == "xai"


def test_shell_schema_omits_required_bundles() -> None:
    shell = _frame_contract_schema(shell_only=True)
    fat = _frame_contract_schema(shell_only=False)
    assert "cast_bundles" not in shell["required"]
    assert "prop_bundles" not in shell["required"]
    assert "cast_bundles" in fat["required"]
    assert "composition" in shell["required"]
    assert "field_sensitivities" in shell["required"]
    # Rich frame fields still present on shell
    assert "camera_intent" in shell["properties"]
    assert "frame_state" in shell["required"]


def test_per_cast_schema_locks_id_and_rich_fields() -> None:
    schema = _per_cast_bundle_schema("cast_mei")
    assert schema["properties"]["cast_id"]["enum"] == ["cast_mei"]
    fields = schema["properties"]["fields"]["properties"]
    # Rich FrameNode surface (not the thin May-era 7-field only set)
    assert "screen_position" in fields
    assert "depth" in fields or "action" in fields
    assert "acting_cue" in fields
