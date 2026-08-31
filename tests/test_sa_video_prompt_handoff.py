"""SA wave-9 video_prompt parse + granular MW ship handoff."""

from __future__ import annotations

from pathlib import Path

from pipeline.graph.v5.models import (
    BeatNode,
    CastNode,
    FrameAuthoredCamera,
    FrameNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
)
from pipeline.storyatom.sa_video_prompt import (
    docs_from_export,
    granular_motion_windows,
    index_beats_by_frame,
    load_sa_video_prompt_export,
    parse_sa_video_prompt,
)
from pipeline.video_clip_plan import pack_frames_into_clips

_REPO = Path(__file__).resolve().parents[1]
_ORCHID = _REPO / "tests" / "fixtures" / "storyatom_sandbox" / "orchid_florist_v15"

SAMPLE_PROMPT = """\
video_prompt container=scene_0001 title=test frames=3 duration_s=6.00 clip_s=2.00 max_group_s=10.00 groups=2

group=1 continuous=true t=0.00-4.00s duration_s=4.00 frames=2
frames=frame_a,frame_b delivery=1-2
dlg=dlg_1
location=plaza
camera_shot=medium|level|north
continuous_ok=true
enter_transition=open

  t=0.00-2.00s clip_s=2.00 frame=frame_a delivery=1 dlg=dlg_1
  continuous_with_prev=false
  camera_shot=medium|level|north
  transition=open
  evt_id=evt_1
  event=She lifts the wire into the light.
  motion=Hands rise; fingers adjust the earphones.
  composition
  Medium shot at the fountain edge.
  focus=hands and wire
  position / staging
  staging=Subject at fountain facing camera
  movements
    mov_1 kind=gesture
      action=raise arms
      phases
        anticipation=elbows float up
        execution=hands meet the wire
        aftermath=wire settles in place

  t=2.00-4.00s clip_s=2.00 frame=frame_b delivery=2 dlg=—
  continuous_with_prev=true
  camera_shot=medium|level|north
  transition=hold
  evt_id=evt_2
  event=She turns away from the camera.
  motion=180-degree turn with a slow hip sway.

group=2 continuous=false t=4.00-6.00s duration_s=2.00 frames=1
frames=frame_c delivery=3
dlg=—
location=plaza
camera_shot=wide|level|south
continuous_ok=false
enter_transition=cut

  t=4.00-6.00s clip_s=2.00 frame=frame_c delivery=3 dlg=—
  continuous_with_prev=false
  camera_shot=wide|level|south
  transition=cut
  evt_id=evt_3
  event=A wide hold on the empty path.
  motion=Camera holds while dust settles.
"""


def test_parse_sa_video_prompt_events_and_motion() -> None:
    doc = parse_sa_video_prompt(SAMPLE_PROMPT)
    assert doc is not None
    assert doc.container_id == "scene_0001"
    assert len(doc.groups) == 2
    assert doc.groups[0].continuous is True
    assert doc.groups[0].frame_ids == ["frame_a", "frame_b"]
    beats = doc.beat_by_frame()
    assert "frame_a" in beats
    a = beats["frame_a"]
    assert a.event.startswith("She lifts the wire")
    assert "earphones" in a.motion
    assert a.phases.get("anticipation")
    assert a.phases.get("execution")
    assert a.dlg_ids == ["dlg_1"]
    b = beats["frame_b"]
    assert b.continuous_with_prev is True
    assert "180-degree" in b.motion


def test_parse_v2_frame_local_prompt_as_one_local_group() -> None:
    prompt = """video_prompt format=storyatom.video_prompt.v2 container=scene_0007 frame=frame_scene_0007_0003 delivery=3 clip=1/2 duration_s=10.00 total_duration_s=14.00 clip_s=10.00 max_clip_s=10.00 source=initial_frame
t=0.00-10.00s clip_s=10.00 frame=frame_scene_0007_0003 delivery=3 dlg=dlg_0042
event=Mara crosses to the radio.
movement_action_grounding
  mov_chr_0007_0001 kind=action
    performance=Urgent but controlled.
    phases
      anticipation=Her focus snaps to the radio.
      execution=She crosses and reaches.
      aftermath=Her fingers close around it.
"""

    doc = parse_sa_video_prompt(prompt)

    assert doc is not None
    assert doc.container_id == "scene_0007"
    assert doc.frames == 1
    beat = doc.beat_by_frame()["frame_scene_0007_0003"]
    assert beat.t0 == 0.0
    assert beat.t1 == 10.0
    assert beat.dlg_ids == ["dlg_0042"]
    assert beat.event == "Mara crosses to the radio."
    assert beat.phases["execution"] == "She crosses and reaches."


def test_v2_export_reads_each_frame_primary_prompt() -> None:
    primary_a = (
        "video_prompt format=storyatom.video_prompt.v2 container=scene_0007 "
        "frame=frame_a duration_s=2.00 clip_s=2.00 max_clip_s=10.00\n"
        "t=0.00-2.00s clip_s=2.00 frame=frame_a delivery=1 dlg=—\n"
    )
    primary_b = (
        "video_prompt format=storyatom.video_prompt.v2 container=scene_0007 "
        "frame=frame_b duration_s=4.00 clip_s=4.00 max_clip_s=10.00\n"
        "t=0.00-4.00s clip_s=4.00 frame=frame_b delivery=2 dlg=dlg_2\n"
    )
    export = {
        "format": "storyatom.video_prompt.v2",
        "by_container": {
            "scene_0007": {
                "by_frame": {
                    "frame_a": {"primary_prompt": primary_a},
                    "frame_b": {"primary_prompt": primary_b},
                }
            }
        },
    }

    docs = docs_from_export(export)

    assert len(docs) == 2
    assert set(index_beats_by_frame(docs)) == {"frame_a", "frame_b"}


def test_granular_phases_subdivide_frame_window() -> None:
    doc = parse_sa_video_prompt(SAMPLE_PROMPT)
    assert doc is not None
    a = doc.beat_by_frame()["frame_a"]
    windows = granular_motion_windows(a, clip_t0=0.0)
    assert len(windows) == 3
    assert windows[0][0] == 0.0
    assert windows[-1][1] == 2.0
    assert "Anticipation:" in windows[0][2]
    assert "Execution:" in windows[1][2]
    assert "Aftermath:" in windows[2][2]
    # Event only on first sub-window
    assert "Event:" in windows[0][2]
    assert "Event:" not in windows[1][2]


def test_pack_prefers_sa_event_motion_and_source_field() -> None:
    doc = parse_sa_video_prompt(SAMPLE_PROMPT)
    assert doc is not None
    frames = [
        FrameNode(
            frame_id="frame_a",
            beat_id="beat_1",
            scene_id="scene_1",
            source_frame_id="frame_a",
            source_event_id="evt_1",
            source_ordinal=1,
            image_prompt="still description only",
            authored_camera=FrameAuthoredCamera(
                angle="medium", focus="subject", facing_direction="north"
            ),
        ),
        FrameNode(
            frame_id="frame_b",
            beat_id="beat_1",
            scene_id="scene_1",
            source_frame_id="frame_b",
            source_event_id="evt_2",
            source_ordinal=2,
            image_prompt="still description only",
            authored_camera=FrameAuthoredCamera(
                angle="medium", focus="subject", facing_direction="north"
            ),
        ),
        FrameNode(
            frame_id="frame_c",
            beat_id="beat_1",
            scene_id="scene_1",
            source_frame_id="frame_c",
            source_event_id="evt_3",
            source_ordinal=3,
            image_prompt="still description only",
            authored_camera=FrameAuthoredCamera(
                angle="wide", focus="path", facing_direction="south"
            ),
        ),
    ]
    graph = NarrativeGraphV5(
        project=ProjectNode(
            project_id="sa_vp",
            title="sa vp",
            scope="short_story",
        ),
        scenes=[SceneNode(scene_id="scene_1", ordinal=1, number=1, title="S")],
        beats=[BeatNode(beat_id="beat_1", scene_id="scene_1", ordinal=1)],
        cast=[CastNode(cast_id="cast_a", name="A")],
        frames=frames,
    )
    clips = pack_frames_into_clips(graph, sa_docs=[doc])
    assert clips
    # Video is intentionally one clip per authored frame. SA continuity is
    # consumed by still generation, never used to merge video clips.
    assert [clip.frame_ids for clip in clips] == [
        ["frame_a"],
        ["frame_b"],
        ["frame_c"],
    ]
    first = clips[0]
    assert first.source_sa_video_prompt
    assert "video_prompt container=scene_0001" in first.source_sa_video_prompt
    # Granular phases → more than one segment for frame_a
    assert any("Anticipation:" in s.motion_prompt for s in first.segments)
    assert any("Event:" in s.motion_prompt for s in first.segments)
    # As-sent stamps present
    assert "0.00–" in first.video_prompt
    assert "Event:" in first.video_prompt or "Motion:" in first.video_prompt


def test_orchid_fixture_export_is_project_relative() -> None:
    """Fixture lives under tests/ — load via relative Path, no host abs paths."""
    assert _ORCHID.is_dir(), "orchid fixture missing from repo"
    export = load_sa_video_prompt_export(_ORCHID)
    assert export is not None
    assert str(export.get("format", "")).startswith("storyatom.video_prompt")
    docs = docs_from_export(export)
    assert docs
    beats = index_beats_by_frame(docs)
    assert beats
    # At least one beat has event text
    assert any(b.event for b in beats.values())
    sample = next(iter(beats.values()))
    # Path fields must not appear in SA prose as Windows host paths
    assert "C:\\Users" not in sample.event
    assert "C:\\Users" not in (sample.motion or "")
