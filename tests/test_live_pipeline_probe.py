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


def test_graph_analysis_flags_state_media_and_reference_failures(tmp_path: Path) -> None:
    (tmp_path / "cast/variants").mkdir(parents=True)
    (tmp_path / "cast/variants/cast_mara_school_uniform.png").write_bytes(b"png")
    (tmp_path / "props/generated").mkdir(parents=True)
    (tmp_path / "props/generated/prop_locket.png").write_bytes(b"png")

    _write_json(
        tmp_path / "project_manifest.json",
        {"phases": {"phase_3": {"status": "complete"}}, "frames": [{"frameId": "f_001"}]},
    )
    _write_json(
        tmp_path / "graph" / "narrative_graph.json",
        {
            "cast": {
                "cast_mara": {
                    "name": "Mara",
                    "species": "human",
                    "composite_path": "cast/composites/cast_mara_ref.png",
                    "state_variants": {
                        "school_uniform": {
                            "media_path": "cast/variants/cast_mara_school_uniform.png",
                            "description": "navy blazer",
                        },
                        "rain_jacket": {
                            "media_path": "cast/variants/cast_mara_rain_jacket.png",
                            "description": "yellow rain jacket",
                        },
                    },
                }
            },
            "props": {
                "prop_locket": {
                    "name": "Locket",
                    "image_path": "props/generated/prop_locket.png",
                    "state_variants": {
                        "open_photo_visible": {
                            "media_path": "",
                            "description": "open with photo",
                        }
                    },
                }
            },
            "locations": {"loc_station": {"name": "Station"}},
            "sublocations": {
                "loc_station_platform": {
                    "parent_location_id": "loc_station",
                    "media_path": "locations/primary/loc_station_platform.png",
                }
            },
            "frames": {
                "f_001": {
                    "frame_id": "f_001",
                    "location_id": "loc_station_platform",
                    "cast_visible": [
                        {
                            "cast_id": "cast_mara",
                            "active_state_tag": "rain_jacket",
                            "media_path": "cast/composites/cast_mara_ref.png",
                        }
                    ],
                    "prop_visible": [
                        {
                            "prop_id": "prop_locket",
                            "active_state_tag": "open_photo_visible",
                            "media_path": "props/generated/prop_locket.png",
                        }
                    ],
                }
            },
            "frame_prompt_nodes": {
                "f_001": {
                    "visible_cast_ids": ["cast_mara"],
                    "visible_prop_ids": ["prop_locket"],
                    "location_id": "loc_station_platform",
                    "cast_media_paths": {"cast_mara": "cast/composites/cast_mara_ref.png"},
                    "prop_media_paths": {"prop_locket": "props/generated/prop_locket.png"},
                    "location_media_paths": {},
                }
            },
        },
    )
    _write_json(
        tmp_path / "frames" / "prompts" / "f_001_image.json",
        {"reference_images": ["cast/composites/cast_mara_ref.png", "props/generated/prop_locket.png"]},
    )

    report = analyze_project_graph(tmp_path, ContactLog())

    failures = report["failure_points"]
    assert "cast_declared_state_media_missing:cast_mara:1" in failures
    assert "cast_state_base_composite_fallback:cast_mara:1" in failures
    assert "prop_declared_state_media_missing:prop_locket:1" in failures
    assert "prop_state_base_image_fallback:prop_locket:1" in failures
    assert "sublocation_prompt_media_missing:loc_station_platform:1" in failures
    assert "frame_reference_reference_images_missing_on_disk:1" in failures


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


def test_summarize_assets_counts_storage_frame_images() -> None:
    rows = {
        "morpheuswire_project_assets": [
            {
                "logical_path": "frames/composed/f_001_gen.png",
                "asset_kind": "frame_image",
                "content_type": "image/png",
                "byte_size": 100,
            },
            {
                "logical_path": "video/clips/f_001.mp4",
                "asset_kind": "video_clip",
                "content_type": "video/mp4",
                "byte_size": 300,
            },
            {
                "logical_path": "graph/narrative_graph.json",
                "asset_kind": "graph_artifact",
                "content_type": "application/json",
                "byte_size": 20,
            },
        ]
    }

    summary = summarize_assets(rows)

    assert summary["total_assets"] == 3
    assert summary["media_asset_count"] == 2
    assert summary["frame_image_count"] == 1
    assert summary["by_kind"]["frame_image"]["bytes"] == 100
    assert summary["by_root"]["frames"]["count"] == 1
