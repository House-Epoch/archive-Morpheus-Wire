from __future__ import annotations

from types import SimpleNamespace

from core.usage_tracking import (
    activate_usage_context,
    estimate_per_call_cost,
    estimate_token_cost,
    extract_usage_from_response,
    get_current_context,
)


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
    assert estimate_token_cost(
        provider="xai",
        model="grok-latest",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cached_input_tokens=1_000_000,
    ) == 3.95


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
