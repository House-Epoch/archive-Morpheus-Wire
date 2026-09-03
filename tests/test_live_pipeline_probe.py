from __future__ import annotations

import json
from pathlib import Path

from scripts.live_pipeline_probe import (
    ContactLog,
    analyze_project_graph,
    redact_for_report,
    redis_degradation_profile,
    render_markdown_summary,
    summarize_assets,
    summarize_costs,
    summarize_trace_coverage,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_redaction_strips_tokens_and_secret_keys() -> None:
    report = redact_for_report(
        {
            "access_token": "fake-access-token",
            "nested": {"Authorization": "Bearer super-secret"},
            "url": "ws://example.test/path?access_token=fake-token-value&next=1",
            "safe": "project_id",
        }
    )

    assert report["access_token"] == "[redacted]"
    assert report["nested"]["Authorization"] == "[redacted]"
    assert "access_token=[redacted]" in report["url"]
    assert report["safe"] == "project_id"


def test_redis_degradation_profile_records_absent_fallback(monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("VALKEY_URL", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_FEATURE_REDIS_CONTROL_PLANE", raising=False)

    profile = redis_degradation_profile(requested=True)

    assert profile["profile"] == "redis_absent"
    assert profile["requested"] is True
    assert profile["redis_configured"] is False
    assert "fall back" in profile["expected_behavior"]


def test_markdown_summary_includes_degradation_profile() -> None:
    summary = render_markdown_summary({
        "run_id": "probe-1",
        "project_id": "project-a",
        "target_phase": 4,
        "phase_results": {},
        "degradation_profiles": {"redis": {"profile": "redis_absent"}},
        "failure_points": [],
    })

    assert "- Redis degradation profile: `redis_absent`" in summary
    assert "- Trace coverage: `events 0/0 contextualized, usage 0/0 contextualized`" in summary


def test_summarize_costs_counts_media_generations() -> None:
    rows = {
        "morpheuswire_token_usage": [
            {
                "provider": "xai",
                "request_kind": "chat",
                "input_tokens": 100,
                "output_tokens": 25,
                "estimated_cost_usd": 0.001,
                "metadata": {},
            },
            {
                "provider": "replicate",
                "request_kind": "image",
                "estimated_cost_usd": 0.05,
                "metadata": {"media_generation": True, "generation_kind": "image"},
            },
            {
                "provider": "replicate",
                "request_kind": "video",
                "estimated_cost_usd": 0.25,
                "metadata": {"media_generation": True, "generation_kind": "video"},
            },
        ],
        "morpheuswire_usage_jobs": [{"id": "job_1"}],
    }

    summary = summarize_costs(rows)

    assert summary["totals"]["token_rows"] == 3
    assert summary["totals"]["input_tokens"] == 100
    assert summary["totals"]["image_generations"] == 1
    assert summary["totals"]["video_generations"] == 1
    assert summary["totals"]["estimated_cost_usd"] == 0.301


def test_summarize_trace_coverage_counts_event_and_usage_trace_fields() -> None:
    summary = summarize_trace_coverage(
        {
            "morpheuswire_pipeline_events": [
                {"details": {"correlation_id": "corr-1", "traceparent": "00-abc"}, "run_id": "run-1"},
                {"details": {}},
            ],
            "morpheuswire_token_usage": [
                {"request_id": "req-1", "metadata": {"run_id": "run-1", "correlation_id": "corr-1"}},
                {"metadata": {}},
            ],
        }
    )

    assert summary["events"]["sampled_rows"] == 2
    assert summary["events"]["with_correlation_id"] == 1
    assert summary["events"]["with_otel_trace"] == 1
    assert summary["events"]["with_trace_context"] == 1
    assert summary["token_usage"]["with_run_id"] == 1
    assert summary["token_usage"]["with_request_id"] == 1
    assert summary["token_usage"]["with_trace_context"] == 1


