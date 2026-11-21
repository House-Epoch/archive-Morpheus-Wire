"""REP specialists mode + Grok 4.3 task routing (smallest-effort revival)."""

from __future__ import annotations

import pytest

from pipeline.llm.task_routes import (
    model_for_task,
    rep_specialists_mode,
    specialist_model,
    task_routing_enabled,
)
from pipeline.llm.xai_client import resolve_model_alias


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


