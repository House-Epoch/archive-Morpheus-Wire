"""Regression: phase 4/5 must sequence beats by numeric scene/beat ordinals.

Scene IDs are agent-authored strings with no ordering guarantee. Sorting by the
scene_id string shipped final media out of story order whenever the IDs did not
happen to sort alphabetically in narrative order.
"""
from __future__ import annotations

from pipeline.ensemble.media_plan import build_phase5_plan, narrative_beat_order
from pipeline.graph.v5.models import (
    BeatNode,
    CameraIntent,
    FrameNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    TimelineFrameSelection,
    TimelineSlot,
)


_CAMERA_ROLES = (
    "establishing",
    "wide_action",
    "medium_primary",
    "medium_secondary",
    "close_emotion",
    "detail_insert",
)


def _frames(beat_id: str, scene_id: str) -> list[FrameNode]:
    return [
        FrameNode(
            frame_id=f"frame_{beat_id}_{ordinal:02d}",
            beat_id=beat_id,
            scene_id=scene_id,
            camera_ordinal=ordinal,
            camera=CameraIntent(role=_CAMERA_ROLES[ordinal - 1]),
        )
        for ordinal in range(1, 7)
    ]


def _beat(beat_id: str, scene_id: str, ordinal: int) -> BeatNode:
    frame_ids = [f"frame_{beat_id}_{ordinal:02d}" for ordinal in range(1, 7)]
    return BeatNode(
        beat_id=beat_id,
        scene_id=scene_id,
        ordinal=ordinal,
        timeline_slot=TimelineSlot(
            frames=[TimelineFrameSelection(frame_id=frame_ids[0])],
            frame_ids=frame_ids,
        ),
    )


def _graph(scope: str) -> NarrativeGraphV5:
    # Alphabetical scene_id order is the REVERSE of narrative order on purpose.
    scenes = [
        SceneNode(scene_id="scene_zulu_opening", ordinal=1),
        SceneNode(scene_id="scene_alpha_finale", ordinal=2),
    ]
    beats = [
        _beat("beat_finale_only", "scene_alpha_finale", 1),
        _beat("beat_opening_first", "scene_zulu_opening", 1),
        _beat("beat_opening_second", "scene_zulu_opening", 2),
    ]
    frames = [
        frame for item in beats for frame in _frames(item.beat_id, item.scene_id)
    ]
    return NarrativeGraphV5(
        project=ProjectNode(project_id="project_story_order", scope=scope),
        scenes=scenes,
        beats=beats,
        frames=frames,
    )


def test_narrative_beat_order_uses_scene_ordinals_not_scene_id_strings():
    graph = _graph("film")
    assert [item.beat_id for item in narrative_beat_order(graph)] == [
        "beat_opening_first",
        "beat_opening_second",
        "beat_finale_only",
    ]


def test_film_clip_plan_follows_story_order():
    plan = build_phase5_plan(_graph("film"), multi_frame_r2v_verified=False)
    assert [item.beat_id for item in plan.clips] == [
        "beat_opening_first",
        "beat_opening_second",
        "beat_finale_only",
    ]


def test_comic_pages_follow_scene_ordinals():
    plan = build_phase5_plan(_graph("comic"), multi_frame_r2v_verified=False)
    scene_sequence = [item.scene_id for item in plan.pages]
    assert scene_sequence == sorted(
        scene_sequence,
        key=lambda scene_id: {"scene_zulu_opening": 1, "scene_alpha_finale": 2}[scene_id],
    )
    first_page = plan.pages[0]
    assert first_page.scene_id == "scene_zulu_opening"
    assert first_page.beat_ids[0] == "beat_opening_first"
