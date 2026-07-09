"""O3: act_frame.json write/read + Phase 5 load policy (Q-E)."""

from __future__ import annotations

from pathlib import Path

from pipeline.graph.schema import FrameNode, Provenance
from pipeline.spatial.act_frame import (
    ActFramePayload,
    ActFrameRef,
    act_frame_path,
    load_act_frame,
    load_act_frame_for_generation,
    write_act_frame,
)


def _prov() -> Provenance:
    return Provenance(source_prose_chunk="(o3)", generated_by="test_o3")


def test_write_read_act_frame_roundtrip(tmp_path: Path) -> None:
    payload = ActFramePayload(
        frame_id="f_001",
        beat_id="beat_01",
        scene_id="scene_01",
        shot_description="Lin locks the iron safe.",
        lighting="low-key fog",
        camera_facing="east",
        cast_ids=["cast_lin"],
        location_id="loc_harbor_desk",
        source="mapcog",
        world_version="wv1",
        act_place_ref="place_1",
    )
    ref = write_act_frame(tmp_path, payload)
    assert ref.frame_id == "f_001"
    assert ref.act_frame_path
    assert (tmp_path / ref.act_frame_path).is_file()

    loaded = load_act_frame(
        tmp_path,
        scene_id="scene_01",
        beat_id="beat_01",
        frame_id="f_001",
    )
    assert loaded is not None
    assert loaded.shot_description.startswith("Lin locks")
    assert loaded.camera_facing == "east"
    assert loaded.cast_ids == ["cast_lin"]

    via_ref = load_act_frame(tmp_path, ref=ref)
    assert via_ref is not None
    assert via_ref.frame_id == "f_001"


def test_act_frame_path_layout(tmp_path: Path) -> None:
    path = act_frame_path(
        tmp_path,
        scene_id="scene_01",
        beat_id="beat_01",
        frame_id="f_001",
    )
    assert path.name == "act_frame.json"
    assert "spatial" in path.parts
    assert "acts" in path.parts


def test_phase5_load_fcw_only_when_missing(tmp_path: Path) -> None:
    frame = FrameNode(
        frame_id="f_099",
        scene_id="scene_x",
        sequence_index=0,
        parent_beat_id="beat_x",
        shot_description="fallback shot",
        lighting="soft",
        provenance=_prov(),
    )
    result = load_act_frame_for_generation(
        tmp_path,
        frame_id="f_099",
        scene_id="scene_x",
        beat_id="beat_x",
        frame_node=frame,
    )
    assert result["mode"] == "fcw_only"
    assert result["blocking"] is False
    assert result["act_frame"] is None
    assert "fallback" in result["prompt_seed"]["shot_description"]


def test_phase5_load_prefers_act_frame(tmp_path: Path) -> None:
    write_act_frame(
        tmp_path,
        ActFramePayload(
            frame_id="f_002",
            beat_id="beat_02",
            scene_id="scene_02",
            shot_description="from act_frame",
            lighting="hard",
            source="mapcog",
        ),
    )
    frame = FrameNode(
        frame_id="f_002",
        scene_id="scene_02",
        sequence_index=1,
        parent_beat_id="beat_02",
        shot_description="from frame node",
        provenance=_prov(),
    )
    result = load_act_frame_for_generation(
        tmp_path,
        frame_id="f_002",
        scene_id="scene_02",
        beat_id="beat_02",
        frame_node=frame,
    )
    assert result["mode"] == "act_frame"
    assert result["blocking"] is False
    assert result["prompt_seed"]["shot_description"] == "from act_frame"


def test_frame_node_accepts_act_frame_ref() -> None:
    ref = ActFrameRef(
        frame_id="f_001",
        scene_id="s",
        beat_id="b",
        act_frame_path="spatial/acts/s/b/f_001/act_frame.json",
        status="stamped",
    )
    frame = FrameNode(
        frame_id="f_001",
        scene_id="s",
        sequence_index=0,
        parent_beat_id="b",
        act_frame=ref.model_dump(),
        provenance=_prov(),
    )
    assert frame.act_frame is not None
    assert frame.act_frame["status"] == "stamped"
