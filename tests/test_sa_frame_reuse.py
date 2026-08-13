"""SA reuse tag: last known moment ≥75% becomes a sequential input image."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.storyatom.frame_prompt import assemble_storyatom_frame_slice
from pipeline.storyatom.reuse import parse_reuse, resolve_reuse_frame, reuse_image_rel


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (256, 256), (20, 40, 60)).save(path)
    return path


def test_parse_reuse_rejects_below_the_gate() -> None:
    assert parse_reuse({"reuse": {"of": "frame_a", "same": 70, "difference": "closer"}}) == (
        "",
        0,
        "",
    )


def test_parse_reuse_accepts_75_with_a_difference() -> None:
    assert parse_reuse(
        {"reuse": {"of": "frame_scene_0002_0005", "same": 80, "difference": "tighter crop"}}
    ) == ("frame_scene_0002_0005", 80, "tighter crop")


def test_resolve_reuse_matches_source_frame_id() -> None:
    prior = SimpleNamespace(
        frame_id="frame_beat_1_frame_scene_0002_0005",
        source_frame_id="frame_scene_0002_0005",
        image_artifact_id="",
    )
    graph = SimpleNamespace(frames=[prior])
    assert resolve_reuse_frame(graph, "frame_scene_0002_0005") is prior


def test_reuse_image_is_attached_when_the_prior_still_exists(tmp_path: Path) -> None:
    prior_rel = "frames/composed/frame_a_gen.png"
    _png(tmp_path / prior_rel)
    prior = SimpleNamespace(
        frame_id="frame_a",
        source_frame_id="frame_scene_0002_0005",
        image_artifact_id=prior_rel,
    )
    frame = SimpleNamespace(
        previs_artifact_id="",
        act_frame=None,
        beat_id="beat_001",
        sublocation_id="",
        location_id="",
        authored_camera=None,
        selected_location_view_ids=[],
        bound_states=[],
        cast_blocking=[],
        prop_blocking=[],
        visible_entity_ids=[],
        frame_id="frame_b",
        reuse_of_frame_id="frame_scene_0002_0005",
        reuse_same=80,
        reuse_difference="closer on the knuckles",
        previous_frame_id="",
    )
    graph = SimpleNamespace(
        sublocations=[],
        locations=[],
        beats=[],
        cast=[],
        props=[],
        frames=[prior, frame],
    )
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime.project_dir = tmp_path
    refs = runtime._frame_reference_images(graph, frame)
    assert (tmp_path / prior_rel) in refs


def test_reuse_image_is_not_attached_below_the_gate(tmp_path: Path) -> None:
    prior_rel = "frames/composed/frame_a_gen.png"
    _png(tmp_path / prior_rel)
    prior = SimpleNamespace(
        frame_id="frame_a",
        source_frame_id="frame_scene_0002_0005",
        image_artifact_id=prior_rel,
    )
    frame = SimpleNamespace(
        previs_artifact_id="",
        act_frame=None,
        beat_id="beat_001",
        sublocation_id="",
        location_id="",
        authored_camera=None,
        selected_location_view_ids=[],
        bound_states=[],
        cast_blocking=[],
        prop_blocking=[],
        visible_entity_ids=[],
        frame_id="frame_b",
        reuse_of_frame_id="frame_scene_0002_0005",
        reuse_same=70,
        reuse_difference="closer",
        previous_frame_id="",
    )
    graph = SimpleNamespace(
        sublocations=[],
        locations=[],
        beats=[],
        cast=[],
        props=[],
        frames=[prior, frame],
    )
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime.project_dir = tmp_path
    refs = runtime._frame_reference_images(graph, frame)
    assert (tmp_path / prior_rel) not in refs


def test_prompt_names_the_difference_for_a_legal_reuse() -> None:
    frame = SimpleNamespace(
        image_prompt="knuckles on the door",
        authored_camera=None,
        time_of_day_note="",
        atmosphere="",
        cast_blocking=[],
        reuse_of_frame_id="frame_scene_0002_0005",
        reuse_same=80,
        reuse_difference="closer crop on the knuckles",
    )
    text = assemble_storyatom_frame_slice(frame)
    assert "last known moment" in text
    assert "closer crop on the knuckles" in text
    assert reuse_image_rel(frame, Path(".")) == ""
