from __future__ import annotations

from types import SimpleNamespace

from core.usage_tracking import (
    TOKEN_USAGE_TABLE,
    UsageTracker,
    activate_usage_context,
    estimate_per_call_cost,
    estimate_token_cost,
    extract_usage_from_response,
    get_current_context,
)
from pipeline.graph.api import bind_correlation_id, reset_correlation_id


def test_fallback_pricing_helpers_return_known_costs() -> None:
    assert estimate_per_call_cost(
        provider="replicate",
        model="xai/grok-imagine-video",
        multiplier=3,
    ) == 0.15
    assert estimate_token_cost(
        provider="xai",
        model="grok-4",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    ) == 18.0
    # Cached tokens are a subset of input — fully-cached 1M prompt + 1M output
    # = 1M * $0.20 cached + 1M * $2.50 output = $2.70 (not $1.25+$0.20+$2.50).
    assert estimate_token_cost(
        provider="xai",
        model="grok-latest",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cached_input_tokens=1_000_000,
    ) == 2.70
    # Half-cached input: 500k uncached @ $1.25 + 500k cached @ $0.20 + 1M out.
    assert estimate_token_cost(
        provider="xai",
        model="grok-4.3",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cached_input_tokens=500_000,
    ) == round(0.5 * 1.25 + 0.5 * 0.20 + 2.50, 6)
    # Reasoning is a subset of output — do not double-count.
    assert estimate_token_cost(
        provider="xai",
        model="grok-4.3",
        input_tokens=0,
        output_tokens=1_000_000,
        reasoning_tokens=400_000,
    ) == 2.50
    assert estimate_token_cost(
        provider="deepseek",
        model="deepseek-v4-flash",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    ) == 0.42
    assert estimate_token_cost(
        provider="deepseek",
        model="deepseek-v4-flash",
        input_tokens=0,
        output_tokens=0,
        cached_input_tokens=1_000_000,
    ) == 0.0028
    # DeepSeek Pro cache-hit rate is $0.003625 / 1M (not the old 0.0145 typo).
    assert estimate_token_cost(
        provider="deepseek",
        model="deepseek-v4-pro",
        input_tokens=0,
        output_tokens=0,
        cached_input_tokens=1_000_000,
    ) == 0.003625
    # Image quality + pro alias both $0.05 (docs.x.ai).
    assert estimate_per_call_cost(provider="xai", model="grok-imagine-image-quality") == 0.05
    assert estimate_per_call_cost(provider="xai", model="grok-imagine-image-pro") == 0.05
    # Version pin on Replicate slug still prices.
    assert estimate_per_call_cost(
        provider="replicate",
        model="google/nano-banana-pro:deadbeef",
    ) == 0.15
    # Grok 4.5 card.
    assert estimate_token_cost(
        provider="xai",
        model="grok-4.5",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    ) == 8.0


def test_extract_usage_from_response_supports_dict_and_sdk_shapes() -> None:
    assert extract_usage_from_response(
        {
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "completion_tokens_details": {"reasoning_tokens": 2},
                "prompt_tokens_details": {"cached_tokens": 3},
            }
        }
    ) == {
        "input_tokens": 10,
        "output_tokens": 5,
        "reasoning_tokens": 2,
        "cached_input_tokens": 3,
    }

    response = SimpleNamespace(
        usage=SimpleNamespace(
            input_tokens=7,
            output_tokens=4,
            output_tokens_details=SimpleNamespace(reasoning_tokens=1),
            input_tokens_details=SimpleNamespace(cached_tokens=6),
        )
    )
    assert extract_usage_from_response(response) == {
        "input_tokens": 7,
        "output_tokens": 4,
        "reasoning_tokens": 1,
        "cached_input_tokens": 6,
    }


def test_activate_usage_context_restores_previous_context() -> None:
    original = get_current_context()

    with activate_usage_context(project_id="project-a", user_id="user-a") as active:
        assert active.project_id == "project-a"
        assert get_current_context().user_id == "user-a"

    assert get_current_context() is original


def test_usage_tracker_token_rows_include_context_trace_metadata() -> None:
    class _Persistence:
        async def select_rows(self, *args, **kwargs):
            return []

    tracker = UsageTracker(_Persistence())
    captured = []

    async def fake_enqueue(table, row):
        captured.append((table, row))

    tracker._enqueue = fake_enqueue
    tokens = bind_correlation_id("corr-usage", "worker", trusted=True)
    try:
        with activate_usage_context(project_id="project-a", run_id="run-a", phase="phase_5", handler="frames"):
            import asyncio

            asyncio.run(
                tracker.record_token_usage(
                    provider="xai",
                    model="grok-latest",
                    request_kind="chat",
                    input_tokens=10,
                    metadata={"source": "test"},
                )
            )
    finally:
        reset_correlation_id(tokens)

    table, row = captured[0]
    assert table == TOKEN_USAGE_TABLE
    assert row["metadata"]["source"] == "test"
    assert row["metadata"]["run_id"] == "run-a"
    assert row["metadata"]["phase"] == "phase_5"
    assert row["metadata"]["handler"] == "frames"
    assert row["metadata"]["correlation_id"] == "corr-usage"
    assert row["metadata"]["service_origin"] == "worker"
