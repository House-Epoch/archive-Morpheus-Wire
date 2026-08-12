"""The cut Story Atom wrote decides how long each clip runs.

Wave 9 packages a `video_` node stating every clip: its window, its length, the
frame it animates and the dialogue it carries. Morpheus was reading none of it
and falling back to a 10s worst case.

Measured on the first film through this path: Story Atom asked for
``clip_s=2.00`` on all 34 clips — a 68 second cut — while the fallback would
have priced 340 seconds. A five-fold overcharge for work nobody asked for, and
a renderer requesting clips five times longer than the edit calls for.
"""

from __future__ import annotations

from pipeline.media.clip_plan import clip_seconds_by_frame, parse_clip_plan

# The real shape, trimmed: header, a group, then the clip block beneath it.
PROMPT = """video_prompt container=scene_0001 title=ledger_and_wreck frames=3 duration_s=6.00 clip_s=2.00 max_group_s=10.00 groups=2
# t=START-ENDs clip_s=DUR frame=ID delivery=N dlg=dlg_…

group=1 continuous=false t=0.00-2.00s duration_s=2.00 frames=1
frames=frame_scene_0001_0001 delivery=1
dlg=—

  t=0.00-2.00s clip_s=2.00 frame=frame_scene_0001_0001 delivery=1 dlg=—
  continuous_with_prev=false
  transition=open

group=2 continuous=true t=2.00-6.00s duration_s=4.00 frames=2

  t=2.00-4.00s clip_s=2.00 frame=frame_scene_0001_0002 delivery=2 dlg=dlg_0001
  continuous_with_prev=true
  transition=hold

  t=4.00-6.00s clip_s=2.00 frame=frame_scene_0001_0003 delivery=3 dlg=dlg_0002,dlg_0003
  continuous_with_prev=true
  transition=cut
"""


class _FakeGraph:
    """Only what `clip_seconds_by_frame` reads off a StoryAtomGraph."""

    def __init__(self, prompts: dict[str, str]) -> None:
        self._prompts = prompts

    def nodes(self, prefix: str) -> list[dict]:
        if prefix != "video_":
            return []
        return [
            {"cid": cid, "video_prompt": prompt} for cid, prompt in self._prompts.items()
        ]


def test_the_header_states_the_shape_of_the_cut() -> None:
    plan = parse_clip_plan(PROMPT)
    assert plan.container == "scene_0001"
    assert plan.total_seconds == 6.0
    assert plan.default_clip_seconds == 2.0
    assert plan.max_group_seconds == 10.0


def test_every_clip_is_read_once_with_its_own_length() -> None:
    """A clip is stated twice — in its group header and its own block."""
    plan = parse_clip_plan(PROMPT)
    assert [clip.frame_id for clip in plan.clips] == [
        "frame_scene_0001_0001",
        "frame_scene_0001_0002",
        "frame_scene_0001_0003",
    ]
    assert [clip.seconds for clip in plan.clips] == [2.0, 2.0, 2.0]
    assert plan.clips[1].start == 2.0 and plan.clips[1].end == 4.0


def test_dialogue_is_edged_to_the_clip_that_speaks_it() -> None:
    plan = parse_clip_plan(PROMPT)
    assert plan.clips[0].dialogue_ids == ()
    assert plan.clips[0].has_dialogue is False
    assert plan.clips[1].dialogue_ids == ("dlg_0001",)
    assert plan.clips[2].dialogue_ids == ("dlg_0002", "dlg_0003")
    assert plan.dialogue_for("frame_scene_0001_0002") == ("dlg_0001",)


def test_an_em_dash_means_no_dialogue_not_a_dialogue_named_dash() -> None:
    plan = parse_clip_plan(PROMPT)
    assert all("—" not in "".join(clip.dialogue_ids) for clip in plan.clips)


def test_a_prompt_with_no_clips_states_nothing_rather_than_guessing() -> None:
    """Pricing keys on these numbers; inventing a duration is inventing a bill."""
    plan = parse_clip_plan("video_prompt container=scene_0009 duration_s=0.00")
    assert plan.ready is False
    assert plan.clips == []
    # And the caller's default survives rather than being overwritten with 0.
    assert plan.seconds_for("frame_missing", default=7.5) == 7.5


def test_the_stated_length_replaces_the_worst_case() -> None:
    seconds = clip_seconds_by_frame(_FakeGraph({"video_a": PROMPT}))
    assert seconds == {
        "frame_scene_0001_0001": 2.0,
        "frame_scene_0001_0002": 2.0,
        "frame_scene_0001_0003": 2.0,
    }
    # The whole point, in one number: 3 clips at the 10s worst case is 30
    # seconds of video priced against a cut that runs 6.
    assert sum(seconds.values()) == 6.0


def test_containers_that_state_the_same_frame_agree() -> None:
    """Every video node in a container repeats the container's cut."""
    seconds = clip_seconds_by_frame(
        _FakeGraph({"video_a": PROMPT, "video_b": PROMPT})
    )
    assert seconds["frame_scene_0001_0001"] == 2.0


def test_v2_frame_local_prompt_parses_primary_clip_without_scene_clock() -> None:
    prompt = """video_prompt format=storyatom.video_prompt.v2 container=scene_0007 frame=frame_scene_0007_0003 delivery=3 clip=1/2 duration_s=10.00 total_duration_s=14.00 clip_s=10.00 max_clip_s=10.00 source=initial_frame
t=0.00-10.00s clip_s=10.00 frame=frame_scene_0007_0003 delivery=3 dlg=dlg_0042
action_timeline
  action_t=0.00-8.00s detail=grounded action
dialogue_timeline
  dialogue_t=0.90-9.80s text=Mara: authored words
"""

    plan = parse_clip_plan(prompt)

    assert plan.ready
    assert plan.container == "scene_0007"
    assert plan.total_seconds == 10.0
    assert plan.default_clip_seconds == 10.0
    assert plan.seconds_for("frame_scene_0007_0003", 2.0) == 10.0
    assert plan.dialogue_for("frame_scene_0007_0003") == ("dlg_0042",)
