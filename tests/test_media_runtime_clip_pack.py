"""Story Atom continuous clip plans feed media_runtime render path."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.ensemble.media_plan import ClipRenderPlan
from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.graph.v5.models import (
    BeatNode,
    CastNode,
    FrameAuthoredCamera,
    FrameNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    stamp_content_hash,
)
from pipeline.video_clip_plan import MAX_CLIP_SECONDS


def _graph_with_frames() -> NarrativeGraphV5:
    frames = []
    for i in range(1, 6):
        frames.append(
            FrameNode(
                frame_id=f"frame_{i:03d}",
                beat_id="beat_1",
                scene_id="scene_1",
                location_id="loc_a",
                source_ordinal=i,
                image_prompt=f"Action segment {i}",
                authored_camera=FrameAuthoredCamera(
                    angle="medium", focus="subject", facing_direction="north"
                ),
            )
        )
    # Camera cut → new pack
    for i in range(6, 8):
        frames.append(
            FrameNode(
                frame_id=f"frame_{i:03d}",
                beat_id="beat_1",
                scene_id="scene_1",
                location_id="loc_a",
                source_ordinal=i,
                image_prompt=f"Action segment {i}",
                authored_camera=FrameAuthoredCamera(
                    angle="medium", focus="subject", facing_direction="south"
                ),
            )
        )
    return stamp_content_hash(
        NarrativeGraphV5(
            project=ProjectNode(
                project_id="clip_pack",
                title="clip pack",
                scope="short_story",
                pipeline_engine="ensemble_v0_2_1",
            ),
            scenes=[SceneNode(scene_id="scene_1", ordinal=1, number=1, title="S")],
            beats=[BeatNode(beat_id="beat_1", scene_id="scene_1", ordinal=1)],
            cast=[CastNode(cast_id="cast_a", name="A")],
            frames=frames,
        )
    )


def test_storyatom_pack_clip_plans_builds_timed_prompts(monkeypatch: pytest.MonkeyPatch) -> None:
    graph = _graph_with_frames()
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime.config = {"storyEngine": "storyatom"}
    runtime.project_dir = Path(".")

    plans = EnsembleMediaRuntime._storyatom_pack_clip_plans(runtime, graph)
    assert plans is not None
    assert len(plans) >= 2
    assert all(isinstance(p, ClipRenderPlan) for p in plans)
    assert all(p.duration_seconds <= MAX_CLIP_SECONDS for p in plans)
    assert all(p.clip_id for p in plans)
    assert all(p.prompt and ("–" in p.prompt or "-" in p.prompt) for p in plans)
    # First continuous pack: 5 frames * 2s = 10s facing north
    assert plans[0].frame_ids[0] == "frame_001"
    assert len(plans[0].frame_ids) == 5
    assert plans[0].duration_seconds == 10.0
    # Planned nodes landed on the graph
    assert any(c.clip_id == plans[0].clip_id for c in graph.video_clips)


def test_storyatom_pack_clip_plans_skips_ensemble_engine() -> None:
    graph = _graph_with_frames()
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime.config = {"storyEngine": "ensemble"}
    runtime.project_dir = Path(".")
    assert EnsembleMediaRuntime._storyatom_pack_clip_plans(runtime, graph) is None


def test_storyatom_pack_clip_plans_skips_without_frames() -> None:
    graph = stamp_content_hash(
        NarrativeGraphV5(
            project=ProjectNode(project_id="p", title="t", scope="short_story"),
        )
    )
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime.config = {"storyEngine": "storyatom"}
    runtime.project_dir = Path(".")
    assert EnsembleMediaRuntime._storyatom_pack_clip_plans(runtime, graph) is None
