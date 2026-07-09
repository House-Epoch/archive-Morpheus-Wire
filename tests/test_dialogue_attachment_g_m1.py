"""G-M1 dialogue attachment + G-M2 hero camera helpers."""

from __future__ import annotations

from pipeline.graph.dialogue_attachment import (
    attach_dialogue_ids_to_frame,
    configure_camera_rank,
    hero_frames_for_video,
    phase5_image_requires_frame_dialogue_text,
    resolve_dialogue_lines_for_frame,
    set_beat_dialogue_lines,
)
from pipeline.graph.schema import BeatNode, FrameNode, Provenance


def _prov() -> Provenance:
    return Provenance(source_prose_chunk="(gm1)", generated_by="test_gm1")


def test_beat_owns_dialogue_lines() -> None:
    beat = BeatNode(beat_id="beat_01", title="Talk", provenance=_prov())
    lines = set_beat_dialogue_lines(
        beat,
        [
            {"cast_id": "cast_lin", "speaker": "LIN", "text": "They will ask.", "tone": "flat"},
            {"cast_id": "cast_brant", "speaker": "BRANT", "text": "Open the books."},
        ],
    )
    assert len(beat.dialogue_lines) == 2
    assert beat.has_dialogue is True
    assert lines[0]["dialogue_id"]
    assert "They will ask" in beat.dialogue_gist


def test_frame_ids_only_no_required_text_for_phase5() -> None:
    assert phase5_image_requires_frame_dialogue_text() is False
    frame = FrameNode(
        frame_id="f_001",
        scene_id="scene_01",
        sequence_index=0,
        parent_beat_id="beat_01",
        shot_description="Lin at the desk",
        provenance=_prov(),
    )
    # Attach ids only — clear any embedded dialogue text requirement
    attach_dialogue_ids_to_frame(frame, ["dlg_001", "dlg_002"], clear_embedded_text=True)
    assert frame.dialogue_ids == ["dlg_001", "dlg_002"]
    assert frame.dialogue == []
    # Image gen path: empty dialogue list is fine
    assert phase5_image_requires_frame_dialogue_text() is False
    assert not frame.dialogue  # no string inventory required on frame


def test_video_resolves_ids_from_beat() -> None:
    beat = BeatNode(beat_id="beat_01", provenance=_prov())
    set_beat_dialogue_lines(
        beat,
        [
            {"dialogue_id": "dlg_a", "cast_id": "cast_lin", "text": "Line A"},
            {"dialogue_id": "dlg_b", "cast_id": "cast_brant", "text": "Line B"},
        ],
    )
    frame = FrameNode(
        frame_id="f_001",
        scene_id="s",
        sequence_index=0,
        parent_beat_id="beat_01",
        provenance=_prov(),
    )
    attach_dialogue_ids_to_frame(frame, ["dlg_b"])
    resolved = resolve_dialogue_lines_for_frame(
        dialogue_ids=frame.dialogue_ids,
        beats=[beat],
    )
    assert len(resolved) == 1
    assert resolved[0]["text"] == "Line B"
    assert resolved[0]["cast_id"] == "cast_brant"


def test_schema_roundtrip_dialogue_lines() -> None:
    beat = BeatNode(
        beat_id="b1",
        dialogue_lines=[{"dialogue_id": "dlg_1", "text": "hi", "cast_id": "cast_x"}],
        provenance=_prov(),
    )
    dumped = beat.model_dump(mode="json")
    again = BeatNode.model_validate(dumped)
    assert again.dialogue_lines[0]["text"] == "hi"


def test_hero_camera_default_video_filter() -> None:
    p = _prov()
    hero = FrameNode(
        frame_id="f_h",
        scene_id="s",
        sequence_index=0,
        parent_beat_id="b",
        provenance=p,
    )
    configure_camera_rank(hero, rank=1)
    coverage = FrameNode(
        frame_id="f_c",
        scene_id="s",
        sequence_index=1,
        parent_beat_id="b",
        provenance=p,
    )
    configure_camera_rank(coverage, rank=2)
    assert hero.is_hero_camera is True
    assert hero.include_in_video is True
    assert coverage.is_hero_camera is False
    assert coverage.include_in_video is False
    selected = hero_frames_for_video([hero, coverage])
    assert [f.frame_id for f in selected] == ["f_h"]
