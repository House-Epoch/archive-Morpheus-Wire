"""SA reuse tag: last known moment ≥75% becomes a sequential input image."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from pipeline.storyatom.frame_prompt import assemble_storyatom_frame_slice
from pipeline.storyatom.reuse import parse_reuse, resolve_reuse_frame, reuse_image_rel


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (256, 256), (20, 40, 60)).save(path)
    return path


def test_parse_reuse_rejects_below_the_gate() -> None:
    assert parse_reuse({"reuse": {"of": "frame_a", "same": 40, "difference": "closer"}}) == (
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
