"""Grok Imagine 1.5 clip packing + timed video_prompt assembly."""

from __future__ import annotations

from pipeline.graph.v5.models import (
    BeatNode,
    CastNode,
    DialogueLine,
    FrameAuthoredCamera,
    FrameCastBlocking,
    FrameNode,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    VideoClipSegment,
)
from pipeline.video_clip_plan import (
    MAX_CLIP_SECONDS,
    assemble_timed_video_prompt,
    pack_frames_into_clips,
)


def _frame(
    n: int,
    *,
    facing: str = "north",
    angle: str = "medium",
    beat: str = "beat_1",
    dialogue_ids: list[str] | None = None,
) -> FrameNode:
    return FrameNode(
        frame_id=f"frame_{n:03d}",
        beat_id=beat,
        scene_id="scene_1",
        location_id="loc_plaza",
        sublocation_id="subloc_plaza",
        source_ordinal=n,
        image_prompt=f"Subject continues action in segment {n}",
        authored_camera=FrameAuthoredCamera(
            angle=angle,
            focus="subject",
            facing_direction=facing,
        ),
        cast_blocking=[
            FrameCastBlocking(
                cast_id="cast_dancer",
                age_id="age_adult",
                state_id="state_dance",
                action=f"moves in segment {n}",
            )
        ],
        dialogue_ids=list(dialogue_ids or []),
    )


def _graph(frames: list[FrameNode]) -> NarrativeGraphV5:
    return NarrativeGraphV5(
        project=ProjectNode(
            project_id="clip_demo",
            title="clip demo",
            scope="short_story",
        ),
        scenes=[SceneNode(scene_id="scene_1", ordinal=1, number=1, title="plaza")],
        beats=[
            BeatNode(beat_id="beat_1", scene_id="scene_1", ordinal=1),
            BeatNode(beat_id="beat_2", scene_id="scene_1", ordinal=2),
        ],
        cast=[
            CastNode(
                cast_id="cast_dancer",
                name="the dancer",
                role="protagonist",
                description="plaza dancer",
            )
        ],
        locations=[LocationNode(location_id="loc_plaza", name="urban plaza")],
        dialogue=[
            DialogueLine(
                dialogue_id="dlg_1",
                speaker_id="cast_dancer",
                speaker_name="the dancer",
                text="Hold the wire.",
            )
        ],
        frames=frames,
    )


def test_timed_prompt_puts_dialogue_in_window() -> None:
    segs = [
        VideoClipSegment(
            frame_id="frame_001",
            t_start=0.0,
            t_end=2.0,
            duration_seconds=2.0,
            motion_prompt="Subject adjusts earphones at the fountain",
            dialogue_text='the dancer: "Hold the wire."',
        ),
        VideoClipSegment(
            frame_id="frame_002",
            t_start=2.0,
            t_end=4.0,
            duration_seconds=2.0,
            motion_prompt="Subject turns 180 degrees away from camera",
        ),
    ]
    text = assemble_timed_video_prompt(segs)
    assert text.startswith("0.00–2.00s:")
    assert 'Dialogue: the dancer: "Hold the wire."' in text
    assert "2.00–4.00s: Subject turns 180 degrees" in text


def test_continuous_frames_pack_under_max_clip_seconds() -> None:
    # 4 × 2s same camera = one 8s clip
    frames = [_frame(i) for i in range(1, 5)]
    # cut (facing change) starts new pack
    frames += [_frame(i, facing="south") for i in range(5, 8)]
    # long continuous 9 × 2s = 18s → two clips (10 + 8)
    frames += [_frame(i, facing="east", angle="wide", beat="beat_2") for i in range(8, 17)]
    clips = pack_frames_into_clips(_graph(frames))
    assert all(c.duration_seconds <= MAX_CLIP_SECONDS for c in clips)
    assert clips[0].frame_ids == [
        "frame_001",
        "frame_002",
        "frame_003",
        "frame_004",
    ]
    assert clips[0].duration_seconds == 8.0
    assert clips[0].continuous_pack is True
    assert clips[0].cast_states
    assert clips[0].cast_states[0].entity_id == "cast_dancer"
    assert "0.00–2.00s:" in clips[0].video_prompt
    # 18s continuous must not be a single clip
    long_packs = [c for c in clips if c.frame_ids[0] == "frame_008"]
    assert long_packs
    assert long_packs[0].duration_seconds == 10.0
    assert len(long_packs[0].frame_ids) == 5  # 5 × 2s


def test_dialogue_lands_on_first_segment() -> None:
    frames = [_frame(1, dialogue_ids=["dlg_1"]), _frame(2), _frame(3)]
    clips = pack_frames_into_clips(_graph(frames))
    assert len(clips) == 1
    assert "Hold the wire" in clips[0].video_prompt
    assert clips[0].segments[0].dialogue_ids == ["dlg_1"]
    assert clips[0].segments[1].dialogue_text == ""
