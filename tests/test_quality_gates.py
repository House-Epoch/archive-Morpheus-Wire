from __future__ import annotations

import json
from pathlib import Path

from pipeline.graph.schema import CastStateVariant
from pipeline.graph.store import GraphStore
from pipeline.quality_gates import (
    quality_gate_phase_2,
    quality_gate_phase_3,
    quality_gate_phase_4,
    quality_gate_phase_6,
)
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph


def test_phase4_quality_gate_reports_missing_reference_artifacts(tmp_path: Path) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"cast": [{"id": "cast_a", "role": "protagonist"}]}),
        encoding="utf-8",
    )

    issues = quality_gate_phase_4(tmp_path)

    assert "0 composites but 1 non-voice cast members" in issues
    assert "No location images generated" in issues
    assert "Project cover image not generated" in issues


def test_phase3_quality_gate_requires_non_base_cast_state(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    for cast_id, cast_node in graph.cast.items():
        cast_node.state_variants = {
            "base": CastStateVariant(parent_node_id=cast_id, state_tag="base")
        }
        cast_node.age_variants = {}
    GraphStore(tmp_path).save(graph)
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "frames": [
                    {
                        "frameId": f"f_{idx:03d}",
                        "castIds": ["cast_nova"],
                        "locationId": "loc_rooftop",
                    }
                    for idx in range(1, 11)
                ],
                "cast": [{"id": "cast_nova", "role": "lead"}],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "dialogue.json").write_text(
        json.dumps(
            [
                {"speaker": "Nova", "text": "One."},
                {"speaker": "Nova", "text": "Two."},
                {"speaker": "Nova", "text": "Three."},
            ]
        ),
        encoding="utf-8",
    )

    issues = quality_gate_phase_3(tmp_path)

    assert any("declare only base/no non-base state" in issue for issue in issues)


def test_phase3_quality_gate_requires_sublocation_per_root_location(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    graph.cast["cast_nova"].state_variants = {
        "rain_watch": CastStateVariant(parent_node_id="cast_nova", state_tag="rain_watch")
    }
    GraphStore(tmp_path).save(graph)
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "frames": [
                    {
                        "frameId": f"f_{idx:03d}",
                        "castIds": ["cast_nova"],
                        "locationId": "loc_rooftop",
                    }
                    for idx in range(1, 11)
                ],
                "cast": [{"id": "cast_nova", "role": "lead"}],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "dialogue.json").write_text(
        json.dumps(
            [
                {"speaker": "Nova", "text": "One."},
                {"speaker": "Nova", "text": "Two."},
                {"speaker": "Nova", "text": "Three."},
            ]
        ),
        encoding="utf-8",
    )

    issues = quality_gate_phase_3(tmp_path)

    assert any("location(s) declare no sublocations" in issue for issue in issues)


def test_phase2_quality_gate_reports_non_numeric_frame_count(tmp_path: Path) -> None:
    creative_output = tmp_path / "creative_output"
    creative_output.mkdir()
    (creative_output / "phase2_node_rep_summary.json").write_text(
        json.dumps({"writer": "phase2_node_rep", "frames": "many"}),
        encoding="utf-8",
    )
    (creative_output / "phase2_node_rep_frame_contracts.json").write_text(
        json.dumps({"frame_contracts": []}),
        encoding="utf-8",
    )

    issues = quality_gate_phase_2(tmp_path)

    assert "phase2_node_rep_summary.json frames must be an integer" in issues


def test_phase6_quality_gate_accepts_manifest_declared_clip_paths(tmp_path: Path) -> None:
    clip_path = tmp_path / "clips" / "custom.mp4"
    clip_path.parent.mkdir(parents=True)
    clip_path.write_bytes(b"0" * 12000)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "f_001_video.json").write_text("{}", encoding="utf-8")
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"frames": [{"frameId": "f_001", "videoPath": str(clip_path)}]}),
        encoding="utf-8",
    )

    assert quality_gate_phase_6(tmp_path) == []


def test_phase6_quality_gate_requires_transition_attempts_for_adjacent_pairs(tmp_path: Path) -> None:
    clip_dir = tmp_path / "video" / "clips"
    prompt_dir = tmp_path / "video" / "prompts"
    clip_dir.mkdir(parents=True)
    prompt_dir.mkdir(parents=True)
    for frame_id in ("f_001", "f_002"):
        (clip_dir / f"{frame_id}.mp4").write_bytes(b"0" * 12000)
        (prompt_dir / f"{frame_id}_video.json").write_text("{}", encoding="utf-8")
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "frames": [
                    {"frameId": "f_001", "videoPath": "video/clips/f_001.mp4"},
                    {"frameId": "f_002", "videoPath": "video/clips/f_002.mp4"},
                ]
            }
        ),
        encoding="utf-8",
    )

    issues = quality_gate_phase_6(tmp_path)

    assert any("transition pair(s) were never attempted" in issue for issue in issues)


def test_phase6_quality_gate_allows_transition_skipped_failed_after_retries(tmp_path: Path) -> None:
    clip_dir = tmp_path / "video" / "clips"
    prompt_dir = tmp_path / "video" / "prompts"
    transition_dir = tmp_path / "video" / "transitions"
    clip_dir.mkdir(parents=True)
    prompt_dir.mkdir(parents=True)
    transition_dir.mkdir(parents=True)
    for frame_id in ("f_001", "f_002"):
        (clip_dir / f"{frame_id}.mp4").write_bytes(b"0" * 12000)
        (prompt_dir / f"{frame_id}_video.json").write_text("{}", encoding="utf-8")
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "frames": [
                    {"frameId": "f_001", "videoPath": "video/clips/f_001.mp4"},
                    {"frameId": "f_002", "videoPath": "video/clips/f_002.mp4"},
                ]
            }
        ),
        encoding="utf-8",
    )
    (transition_dir / "manifest.json").write_text(
        json.dumps(
            {
                "transitions": [
                    {
                        "pairId": "f_001__f_002",
                        "status": "skipped_failed",
                        "attemptCount": 3,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert quality_gate_phase_6(tmp_path) == []
