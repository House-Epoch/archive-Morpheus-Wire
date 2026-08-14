"""Story Atom's LLM usage must reach the billing tables.

Story Atom keeps complete per-call, rate-card-priced accounting in
``story_atom/<pid>/usage.json`` and mirrors it to
``reports/storyatom_usage_<stage>.json``. Nothing bridged that into
``morpheuswire_token_usage``, so every outline was billed at zero.

Measured live on a 4-beat comic outline: 12 ``xai/grok-4.3`` calls, 77,704
tokens, $0.039746 across 36 invoice lines -- and a wallet reading $0.
"""
from __future__ import annotations

import pytest

from pipeline.storyatom import observability


@pytest.mark.parametrize(
    "raw, expected",
    [
        ({"model": "xai/grok-4.3"}, ("xai", "grok-4.3")),
        ({"model": "grok-4.3", "provider": "xai"}, ("xai", "grok-4.3")),
        ({"model": "deepseek/deepseek-v4-flash"}, ("deepseek", "deepseek-v4-flash")),
        # Provider column wins nothing when the model already namespaces it.
        ({"model": "xai/grok-4.5", "provider": "XAI"}, ("xai", "grok-4.5")),
        # No provider anywhere: Story Atom is xAI-backed, so default there
        # rather than writing an unpriceable row.
        ({"model": "grok-4.3"}, ("xai", "grok-4.3")),
    ],
)
def test_provider_and_model_are_split_for_the_rate_card(raw, expected):
    assert observability._split_provider_model(raw) == expected


def test_harvested_call_is_recorded_with_its_token_breakdown(monkeypatch):
    recorded: list[dict] = []
    monkeypatch.setattr(
        observability,
        "_split_provider_model",
        observability._split_provider_model,
    )
    import core.usage_tracking as usage_tracking

    monkeypatch.setattr(
        usage_tracking,
        "record_token_usage_sync",
        lambda **kwargs: recorded.append(kwargs),
    )

    observability._record_storyatom_billing_row(
        {
            "model": "xai/grok-4.3",
            "role": "world",
            "input_tokens": 7133,
            "output_tokens": 1367,
            "reasoning_tokens": 120,
            "cache_hit_tokens": 4096,
        },
        identity="WORLD|grok-4.3|7133|1367",
        stage="stage1",
        project_id="project-a",
        output_asset_path="reports/agent_outputs/storyatom_stage1_001_world.json",
    )

    assert len(recorded) == 1
    row = recorded[0]
    assert row["provider"] == "xai"
    assert row["model"] == "grok-4.3"
    assert row["input_tokens"] == 7133
    assert row["output_tokens"] == 1367
    assert row["reasoning_tokens"] == 120
    assert row["cached_input_tokens"] == 4096
    assert row["request_id"] == "WORLD|grok-4.3|7133|1367"
    assert row["project_id"] == "project-a"
    assert row["metadata"]["source"] == "storyatom_harvest"
    assert row["metadata"]["stage"] == "stage1"
    assert row["metadata"]["output_asset_path"] == (
        "reports/agent_outputs/storyatom_stage1_001_world.json"
    )


def test_a_row_without_a_model_is_not_billed(monkeypatch):
    """An unpriceable row would settle as $0 anyway and pollute the ledger."""
    recorded: list[dict] = []
    import core.usage_tracking as usage_tracking

    monkeypatch.setattr(
        usage_tracking,
        "record_token_usage_sync",
        lambda **kwargs: recorded.append(kwargs),
    )

    observability._record_storyatom_billing_row({}, identity="x", stage="stage1")

    assert recorded == []


def test_billing_failure_never_breaks_the_harvest(monkeypatch):
    """Cost tracking is advisory — a broken tracker must not fail a pipeline."""
    import core.usage_tracking as usage_tracking

    def boom(**_kwargs):
        raise RuntimeError("supabase down")

    monkeypatch.setattr(usage_tracking, "record_token_usage_sync", boom)

    observability._record_storyatom_billing_row(
        {"model": "xai/grok-4.3", "input_tokens": 10},
        identity="x",
        stage="stage1",
    )
