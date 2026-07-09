"""Graph-edit → Grok (xAI); field enrichment → DeepSeek."""

from __future__ import annotations

import os

import pytest


def test_graph_edit_routing_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LLM_PROVIDER", "deepseek")
    monkeypatch.delenv("MORPHEUSWIRE_GRAPH_EDIT_PROVIDER", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_GRAPH_EDIT_MODEL", raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_GROK_MODEL", "grok-latest")
    monkeypatch.setenv("XAI_API_KEY", "test-xai-key-not-real")

    # Reload routing + client profile builders with env applied
    import importlib

    import pipeline.llm.task_routing as tr
    import pipeline.llm.xai_client as xc

    importlib.reload(xc)
    importlib.reload(tr)

    assert tr.graph_edit_provider() == "xai"
    assert tr.graph_edit_model() == "grok-latest"
    client = tr.get_sync_graph_edit_client()
    assert client.profile.label == "xai"
    assert client.profile.default_model == "grok-latest"
    assert "x.ai" in client.profile.base_url


def test_enrich_routing_defaults_to_deepseek(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LLM_PROVIDER", "xai")
    monkeypatch.delenv("MORPHEUSWIRE_ENRICH_PROVIDER", raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_DEEPSEEK_MODEL", "deepseek-v4-flash")
    monkeypatch.setenv("DEEPSEEK_API", "test-deepseek-key-not-real")

    import importlib

    import pipeline.llm.task_routing as tr
    import pipeline.llm.xai_client as xc

    importlib.reload(xc)
    importlib.reload(tr)

    assert tr.enrich_provider() == "deepseek"
    assert tr.enrich_model() == "deepseek-v4-flash"
    assert tr.enrich_keys_configured() is True
    client = tr.get_sync_enrich_client()
    assert client.profile.label == "deepseek"
    assert "deepseek" in client.profile.base_url
