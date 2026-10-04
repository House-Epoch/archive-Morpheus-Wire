"""Skeleton-era artifact counters for UI phase reports."""

from __future__ import annotations

from pathlib import Path

from web.workspace_ui_report import _artifact_stats, _count_frame_intent_frames, _count_manifest_marker_blocks


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_frame_intent_and_manifest_marker_counts(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    _write(
        project / "creative_output" / "frame_intent.json",
        '{"f_001": {"camera": {}}, "f_002": {"camera": {}}, "meta": "skip"}',
    )
    assert _count_frame_intent_frames(project) == 2

    _write(
        project / "creative_output" / "manifest.md",
        "\n".join(
            [
                "///Project",
                "/:id=x",
                "///Cast",
                "/:id=cast_a",
                "///Cast",
                "/:id=cast_b",
                "///Locations",
                "/:id=loc_a",
                "///Beats",
                "/:id=beat_1",
                "///Beats",
                "/:id=beat_2",
                "///Props",
                "/:id=prop_a",
            ]
        ),
    )
    assert _count_manifest_marker_blocks(project, "///Cast") == 2
    assert _count_manifest_marker_blocks(project, "///Beats") == 2
    assert _count_manifest_marker_blocks(project, "///Locations") == 1
    assert _count_manifest_marker_blocks(project, "///Props") == 1


def test_artifact_stats_skeleton_fallback_without_graph(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    _write(project / "source_files" / "onboarding_config.json", "{}")
    _write(project / "dialogue.json", "[]")
    _write(
        project / "creative_output" / "frame_intent.json",
        '{"f_001": {}, "f_002": {}, "f_003": {}}',
    )
    _write(
        project / "creative_output" / "manifest.md",
        "///Project\n///Beats\n/:id=b1\n///Beats\n/:id=b2\n///Cast\n/:id=c1\n",
    )
    stats = _artifact_stats(project, graph={}, manifest={"frames": []})
    assert stats["hasSkeleton"] is True
    assert stats["frameCount"] == 3
    assert stats["expectedFrameCount"] == 3
    assert stats["frameIntentCount"] == 3
    assert stats["sceneCount"] == 2
    assert stats["beatCount"] == 2
    assert stats["skeletonCastCount"] == 1


def test_native_graph_counts_override_stale_manifest_markers(tmp_path: Path) -> None:
    project = tmp_path / "native"
    _write(
        project / "creative_output" / "manifest.md",
        "///Beats\n/:id=stale_1\n///Beats\n/:id=stale_2\n///Cast\n/:id=stale_cast\n///Props\n",
    )
    graph = {
        "world": {"cid": "world_main"},
        "cast": {"cast_ada": {"cid": "cast_ada"}},
        "locations": {"loc_harbor": {"cid": "loc_harbor"}},
        "props": {},
        "scenes": {"scene_1": {"cid": "scene_1"}},
        "beats": {"beat_1": {"cid": "beat_1", "act": {"status": "compiled"}}},
        "frames": {},
    }

    stats = _artifact_stats(project, graph=graph, manifest={"frames": []})

    assert stats["beatCount"] == 1
    assert stats["sceneCount"] == 1
    assert stats["skeletonCastCount"] == 1
    assert stats["skeletonLocationCount"] == 1
    assert stats["skeletonPropCount"] == 0
