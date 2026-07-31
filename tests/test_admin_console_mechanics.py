from __future__ import annotations

import json
from pathlib import Path

from web.admin_console_mechanics import build_mechanical_breakdown, collect_project_mechanics


def test_collect_project_mechanics_counts_onboarding_source_and_graph(tmp_path: Path) -> None:
    project_dir = tmp_path / "owner-a" / "project-a"
    (project_dir / "source_files").mkdir(parents=True)
    (project_dir / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectName": "Signal", "extraDetails": "A subway signal wakes up."}),
        encoding="utf-8",
    )
    (project_dir / "source_files" / "story.txt").write_text("Scene one.\nScene two.\n", encoding="utf-8")
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"frames": [{"frameId": "f_001"}, {"frameId": "f_002"}]}),
        encoding="utf-8",
    )
    (project_dir / "graph").mkdir()
    (project_dir / "graph" / "narrative_graph.json").write_text(
        json.dumps({
            "frames": {"f_001": {}, "f_002": {}},
            "frame_prompt_nodes": {"f_001": {}, "f_002": {}},
            "cast": {"cast_a": {}},
            "locations": {"loc_a": {}},
            "props": {"prop_a": {}},
        }),
        encoding="utf-8",
    )
    (project_dir / "frames" / "composed").mkdir(parents=True)
    (project_dir / "frames" / "composed" / "f_001_gen.png").write_bytes(b"png")

    metrics = collect_project_mechanics(project_dir)

    assert metrics["local_project_available"] is True
    assert metrics["source_file_count"] == 1
    assert metrics["manifest_frame_count"] == 2
    assert metrics["graph_frame_count"] == 2
    assert metrics["frame_prompt_packet_count"] == 2
    assert metrics["composed_frame_count"] == 1
    assert metrics["total_input_text_bytes"] > metrics["source_text_bytes"]


def test_build_mechanical_breakdown_joins_usage_cost_and_observability(tmp_path: Path) -> None:
    project_dir = tmp_path / "owner-a" / "project-a"
    (project_dir / "source_files").mkdir(parents=True)
    (project_dir / "source_files" / "onboarding_config.json").write_text('{"extraDetails":"Pitch"}', encoding="utf-8")
    (project_dir / "source_files" / "script.md").write_text("Script text", encoding="utf-8")

    report = build_mechanical_breakdown(
        project_rows=[
            {
                "id": "project-a",
                "name": "Project A",
                "status": "running",
                "owner_user_id": "owner-a",
                "owner_email": "owner@example.com",
            }
        ],
        token_rows=[
            {
                "project_id": "project-a",
                "provider": "xai",
                "model": "grok-latest",
                "input_tokens": 1000,
                "output_tokens": 200,
                "reasoning_tokens": 50,
                "cached_input_tokens": 100,
                "estimated_cost_usd": 0.5,
                "canonical_cost_usd": 0.45,
                "metadata": {"request_input_chars": 1200, "request_message_count": 4},
            },
            {
                "project_id": "project-a",
                "provider": "replicate",
                "model": "xai/grok-imagine-r2v",
                "request_kind": "video",
                "estimated_cost_usd": 0.25,
                "metadata": {
                    "media_generation": True,
                    "generation_kind": "video",
                    "request_prompt_chars": 800,
                    "reference_image_count": 3,
                    "duration_seconds": 5,
                },
            }
        ],
        usage_job_rows=[{"project_id": "project-a", "status": "failed"}],
        pipeline_event_rows=[
            {"project_id": "project-a", "level": "warning"},
            {"project_id": "project-a", "level": "error"},
        ],
        infra_rows=[{"project_id": "project-a", "service_kind": "sidecar", "total_cost_usd": 0.25}],
        projects_root=tmp_path,
    )

    entry = report["projects"][0]
    assert entry["project_name"] == "Project A"
    assert entry["cost"]["xai"] == 0.45
    assert entry["cost"]["infra"] == 0.25
    assert entry["cost"]["total"] == 0.95
    assert entry["usage"]["input_tokens"] == 1000
    assert entry["usage"]["observed_input_chars"] == 1200
    assert entry["usage"]["media_generation_calls"] == 1
    assert entry["usage"]["video_generations"] == 1
    assert entry["usage"]["media_prompt_chars"] == 800
    assert entry["usage"]["reference_images"] == 3
    assert entry["usage"]["video_duration_seconds"] == 5
    assert entry["observability"]["failed_usage_jobs"] == 1
    assert entry["observability"]["warning_events"] == 1
    assert entry["observability"]["error_events"] == 1
    assert entry["bars"]["cost_percent"] == 100.0
    assert report["totals"]["total_cost"] == 0.95
    assert report["totals"]["media_generation_calls"] == 1
    assert report["totals"]["local_project_count"] == 1
