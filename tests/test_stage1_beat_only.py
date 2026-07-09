"""O1b / G-C2: Stage 1 beat-only hermetic path (no story frame invent wave)."""

from __future__ import annotations

from pipeline.manifest_language import (
    _manifest_extract_beat_blocks,
    _manifest_frame_block_count,
    _manifest_stitch_frame_outputs,
    synthesize_stage1_camera_shells,
)
from pipeline.phases.stage1_flags import stage1_beat_only_enabled


def test_stage1_beat_only_defaults_on(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STAGE1_BEAT_ONLY", raising=False)
    assert stage1_beat_only_enabled() is True


def test_stage1_beat_only_opt_out(monkeypatch) -> None:
    for raw in ("0", "false", "no", "off", "FALSE"):
        monkeypatch.setenv("MORPHEUSWIRE_STAGE1_BEAT_ONLY", raw)
        assert stage1_beat_only_enabled() is False, raw


def test_stage1_beat_only_explicit_on(monkeypatch) -> None:
    for raw in ("1", "true", "yes", "on"):
        monkeypatch.setenv("MORPHEUSWIRE_STAGE1_BEAT_ONLY", raw)
        assert stage1_beat_only_enabled() is True, raw


_SKELETON = """\
///Project
/:project_id=beat_only_test
///StorySpine
/:logline=Nova enters a dark alley and warns herself they are early.
/:arc=Nova steps into the alley mouth.
/:arc=She realizes the rendezvous is compromised.
/:arc=She whispers a warning and holds still.
/:throughline=Will Nova escape the early trap?
///World
/:era=modern
///Beats
/:id=beat_01
/:title=Nova enters
/:time_of_day=night
/:cast_present::cast_nova
/:primary_location::loc_alley_mouth
/:props_present
/:source_anchor=Nova stepped into the alley mouth.
/:beat_intent=Establish Nova entering hostile ground.
/:entry_state=Street light behind her; alley ahead empty.
/:exit_state=Nova is inside the alley mouth, listening.
/:arc_position=Nova steps into the alley mouth.
/:kind_hint=establish
/:line=Nova steps into the dark alley mouth.
/:has_dialogue=false
/:frame_count_hint=1
/:id=beat_02
/:title=Warning
/:time_of_day=night
/:cast_present::cast_nova
/:primary_location::loc_alley_mouth
/:source_anchor=They are early she whispered.
/:beat_intent=Signal that the meet is compromised.
/:entry_state=Nova is inside the alley mouth, listening.
/:exit_state=Nova has warned herself and freezes in place.
/:arc_position=She whispers a warning and holds still.
/:kind_hint=dialogue
/:line=Nova whispers that they are early.
/:has_dialogue=true
/:dialogue_gist=They're early.
/:frame_count_hint=2
"""


def test_extract_beat_blocks_captures_story_atom_fields() -> None:
    beats = _manifest_extract_beat_blocks(_SKELETON)
    assert [b["id"] for b in beats] == ["beat_01", "beat_02"]
    assert beats[0]["kind_hint"] == "establish"
    assert "alley" in beats[0]["line"].lower()
    assert beats[0]["primary_location"] == "loc_alley_mouth"
    assert beats[0]["cast_present"] == ["cast_nova"]
    assert beats[0]["frame_count_hint"] == 1
    assert beats[0]["beat_intent"]
    assert beats[0]["entry_state"]
    assert beats[0]["exit_state"]
    assert beats[1]["has_dialogue"] is True
    assert "early" in beats[1]["dialogue_gist"].lower()
    assert beats[1]["frame_count_hint"] == 2
    assert beats[1]["entry_state"]  # reciprocal chain present


def test_synthesize_camera_shells_empty_shot_description() -> None:
    beats = _manifest_extract_beat_blocks(_SKELETON)
    shells = synthesize_stage1_camera_shells(beats[0], target_count=1)
    assert _manifest_frame_block_count(shells) == 1
    assert "shot_description" not in shells  # empty field not emitted
    assert "/:location::loc_alley_mouth" in shells
    assert "cast_nova" in shells

    multi = synthesize_stage1_camera_shells(beats[1], target_count=2)
    assert _manifest_frame_block_count(multi) == 2
    # No invented dialogue or story prose on shells
    assert "/:dialogue" not in multi
    assert "They're early" not in multi


def test_beat_only_path_does_not_invent_second_story_topology() -> None:
    """Stitch shells: beat count is story atom count; frames are cameras only."""
    beats = _manifest_extract_beat_blocks(_SKELETON)
    frame_outputs = {
        str(beat["id"]): synthesize_stage1_camera_shells(
            beat,
            target_count=max(1, int(beat.get("frame_count_hint") or 1)),
        )
        for beat in beats
    }
    stitched = _manifest_stitch_frame_outputs(_SKELETON, beats, frame_outputs)
    # Story fields remain on beats
    assert "/:kind_hint=establish" in stitched
    assert "/:line=Nova steps into the dark alley mouth." in stitched
    assert "/:dialogue_gist=They're early." in stitched
    # Exactly 1 + 2 camera shells
    assert _manifest_frame_block_count(stitched) == 3
    # Shells carry no full shot invent prose
    assert "driving visual prompt" not in stitched
    for line in stitched.splitlines():
        if line.startswith("/:shot_description"):
            raise AssertionError(f"unexpected story shot invent on shell: {line}")


def test_zero_target_yields_no_shells() -> None:
    assert synthesize_stage1_camera_shells({"id": "x"}, target_count=0) == ""
