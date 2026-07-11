"""Admin Console project-debug cost + stage attribution helpers."""

from __future__ import annotations

from web.admin_console.project_debug import (
    _asset_stage,
    _build_stage_summaries,
    _cost_by_phase,
    _token_row_phase,
    _token_totals,
)


def test_asset_stage_maps_creative_output_to_phase_1() -> None:
    assert _asset_stage("creative_output/manifest.md") == 1
    assert _asset_stage("creative_output/frame_intent.json") == 1
    assert _asset_stage("source_files/ep1.txt") == 0
    assert _asset_stage("graph/narrative_graph.json") == 3


def test_cost_by_phase_attributes_via_metadata_when_job_missing() -> None:
    usage_jobs: list[dict] = []
    token_usage = [
        {
            "usage_job_id": None,
            "estimated_cost_usd": 0.12,
            "input_tokens": 1000,
            "output_tokens": 500,
            "metadata": {"phase": "phase_1_outline"},
        },
        {
            "usage_job_id": None,
            "estimated_cost_usd": 0.05,
            "total_tokens": 200,
            "metadata": {},
        },
    ]
    by_phase, total, tokens_by_phase, total_tokens, unattributed = _cost_by_phase(
        usage_jobs, token_usage
    )
    assert round(total, 4) == 0.17
    assert round(by_phase[1], 4) == 0.12
    assert tokens_by_phase[1] == 1500
    assert total_tokens == 1700
    assert round(unattributed, 4) == 0.05


def test_cost_by_phase_prefers_usage_job_phase() -> None:
    usage_jobs = [{"id": "job-a", "phase": "phase_5_frames"}]
    token_usage = [
        {
            "usage_job_id": "job-a",
            "estimated_cost_usd": 1.5,
            "total_tokens": 10,
            "metadata": {"phase": "phase_1"},  # should be ignored when job maps
        }
    ]
    by_phase, total, tokens_by_phase, _tok, unattr = _cost_by_phase(usage_jobs, token_usage)
    assert by_phase[5] == 1.5
    assert tokens_by_phase[5] == 10
    assert total == 1.5
    assert unattr == 0.0


def test_token_row_phase_and_totals_helpers() -> None:
    assert _token_totals({"total_tokens": 42}) == 42
    assert _token_totals({"input_tokens": 3, "output_tokens": 4}) == 7
    assert _token_row_phase({"usage_job_id": "x", "metadata": {"phase": "2"}}, {"x": 4}) == 4
    assert _token_row_phase({"metadata": {"phase": "phase_3_graph"}}, {}) == 3


def test_build_stage_summaries_includes_token_metrics() -> None:
    bundle = {
        "api_logs": [],
        "usage_jobs": [],
        "token_usage": [
            {
                "usage_job_id": None,
                "estimated_cost_usd": 0.2,
                "input_tokens": 100,
                "output_tokens": 50,
                "metadata": {"phase": "phase_1"},
                "created_at": "2026-07-11T00:00:00+00:00",
            }
        ],
        "events": [],
        "assets": [
            {"logical_path": "creative_output/manifest.md", "created_at": "2026-07-11T00:00:01+00:00"}
        ],
        "agent_runs": [],
    }
    stages = _build_stage_summaries(bundle, active_phase=1)
    stage1 = next(s for s in stages if s["index"] == 1)
    assert stage1["status"] in {"active", "complete"}
    assert stage1["cost_usd"] == 0.2
    assert stage1["token_count"] == 150
    assert stage1["token_call_count"] == 1
    assert stage1["asset_count"] == 1
