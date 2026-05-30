"""Production-path wiring for the per-frame LOCATION + directional references.

These close the blind spot the prior suite had: they assert the cardinal
sub-location view AND the camera-POV render are ATTACHED to the prompt the
generator actually consumes (``frame_prompt_node_to_handler_prompt`` ->
``reference_images``) — not the orphaned ``get_flat_reference_list``. They run
WITHOUT the Node engine (authored ``camera_facing`` text + pre-written renders),
so they execute in CI.

Covered:
  * the photographic cardinal variant is attached for the frame's facing EVEN
    when the frame carries no ``scene_intent`` (the scene_intent gate removal);
  * a vertical (above/low) engine facing snaps to the horizontal look-cardinal
    so the location reference never silently drops to the grid;
  * the directional camera-POV render is attached only when it is a TRUE capture
    and the operator flag is on (never the top-down SVG fallback);
  * the reference pack gives the directional render its own slot + preamble;
  * the canonical media-path helpers + reference category.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from media.paths import (
    frame_blocking_path,
    location_variant_path,
    reference_category_for_path,
)
from pipeline.graph.prompt_assembler import frame_prompt_node_to_handler_prompt
from pipeline.graph.schema import (
    BeatNode,
    CastNode,
    FrameNode,
    LocationNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
)
from pipeline.graph.schema_support import FrameCastVisible

_LOC = "loc_studio"
_VARIANT_COLOR: dict[str, tuple[int, int, int]] = {
    "north": (200, 30, 30),
    "east": (30, 200, 30),
    "west": (30, 30, 200),
    "south": (200, 200, 30),
}


def _write_variants(project_dir: Path, location_id: str = _LOC) -> None:
    for facing, color in _VARIANT_COLOR.items():
        path = project_dir / location_variant_path(location_id, facing)
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 32), color).save(path)


def _build_graph(*, camera_facing: str = "east", scene_intent=None) -> NarrativeGraph:
    prov = Provenance(source_prose_chunk="chunk", generated_by="test")
    return NarrativeGraph(
        project=ProjectNode(project_id="p", title="t"),
        beats={"b": BeatNode(beat_id="b", provenance=prov)},
        cast={"cast_a": CastNode(cast_id="cast_a", name="Mei", provenance=prov)},
        locations={_LOC: LocationNode(location_id=_LOC, name="Studio", provenance=prov)},
        frames={
            "f_001": FrameNode(
                frame_id="f_001",
                scene_id="b",
                parent_beat_id="b",
                sequence_index=0,
                location_id=_LOC,
                camera_facing=camera_facing,
                scene_intent=scene_intent,
                cast_visible=[FrameCastVisible(cast_id="cast_a")],
                cast_ids=["cast_a"],
                shot_description="Mei in the studio.",
                provenance=prov,
            )
        },
        frame_order=["f_001"],
    )


def _location_refs(prompt: dict) -> list[str]:
    return [
        str(r)
        for r in prompt.get("reference_images", [])
        if "locations/variants/" in str(r).replace("\\", "/")
    ]


# ── (1) cardinal attached without scene_intent (gate removal) ───────────────────


def test_authored_facing_attaches_cardinal_without_scene_intent(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)

    # No scene_intent -> the engine is never consulted; the authored camera_facing
    # text must still drive a direction-correct cardinal into the prompt.
    graph = _build_graph(camera_facing="east", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)

    refs = _location_refs(prompt)
    assert refs, "a cardinal location reference must be attached without scene_intent"
    chosen = Path(refs[0])
    assert chosen.name == f"{_LOC}_east.png"
    abs_path = chosen if chosen.is_absolute() else project_dir / chosen
    with Image.open(abs_path) as img:
        assert img.convert("RGB").getpixel((16, 16)) == _VARIANT_COLOR["east"]


def test_different_authored_facing_picks_different_cardinal(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)

    graph = _build_graph(camera_facing="north", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)
    refs = _location_refs(prompt)
    assert refs and Path(refs[0]).name == f"{_LOC}_north.png"


# ── (2) vertical facing snaps to the horizontal look-cardinal ───────────────────


def test_vertical_facing_snaps_to_horizontal_cardinal(tmp_path: Path, monkeypatch) -> None:
    from pipeline.graph import directional_bridge
    from pipeline.graph.reference_collector import ReferenceImageCollector
    from pipeline.graph.schema_support import CameraIntent, EntityPlacement, FrameSceneIntent

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)

    # An overhead shot: the engine solves camera_facing "above" but still reports
    # the horizontal look-cardinal on camera.cardinal. The location lookup must use
    # the horizontal cardinal (east) -> a real variant, not {id}_above.png (none).
    def _fake_solve(loc, frame, *a, **k):
        return {"camera_facing": "above", "camera": {"cardinal": "east"}, "entities": []}

    monkeypatch.setattr(directional_bridge, "solve_frame_geometry", _fake_solve)

    scene_intent = FrameSceneIntent(
        placements=[EntityPlacement(entity_id="cast_a", x=0.0, z=0.0, facing="north")],
        camera=CameraIntent(mode="global", x=0.0, z=0.0, facing="above"),
    )
    graph = _build_graph(camera_facing="", scene_intent=scene_intent)
    resolved = ReferenceImageCollector(graph, project_dir)._resolve_location("f_001")
    assert resolved is not None and resolved.name == f"{_LOC}_east.png"


# ── (3) directional camera-POV render attachment (capture-only + flag) ──────────


def _patch_render(monkeypatch, project_dir: Path, frame_id: str, renderer: str) -> None:
    """Patch ``render_frame_blocking`` to emit a cam render + provenance THIS call.

    Mirrors the real engine path (the CURRENT render produces the PNG + provenance
    sidecar and returns its path), so the tests exercise the fail-closed flow — the
    attachment depends on the live render, never on an on-disk leftover.
    """
    from pipeline.graph import directional_bridge

    def _fake(graph, fid, pdir, *, registry=None):
        blocking = Path(pdir) / "frames" / "blocking"
        blocking.mkdir(parents=True, exist_ok=True)
        cam = Path(pdir) / frame_blocking_path(fid, "cam")
        Image.new("RGB", (48, 27), (90, 90, 90)).save(cam)
        (blocking / f"{fid}.renderers.json").write_text(json.dumps({"cam": renderer}))
        return {"cam": str(cam)}

    monkeypatch.setattr(directional_bridge, "render_frame_blocking", _fake)


def test_pov_render_attached_when_capture_and_enabled(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)
    _patch_render(monkeypatch, project_dir, "f_001", "capture")

    graph = _build_graph(camera_facing="east", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)
    refs = [str(r).replace("\\", "/") for r in prompt["reference_images"]]
    assert any("frames/blocking/f_001_cam.png" in r for r in refs)
    assert reference_category_for_path("frames/blocking/f_001_cam.png") == "directional"


def test_pov_render_attached_by_default(tmp_path: Path, monkeypatch) -> None:
    # Default (no flag set) is ON: a true capture attaches without opt-in.
    monkeypatch.delenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", raising=False)
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)
    _patch_render(monkeypatch, project_dir, "f_001", "capture")

    graph = _build_graph(camera_facing="east", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)
    refs = [str(r).replace("\\", "/") for r in prompt["reference_images"]]
    assert any("frames/blocking/f_001_cam.png" in r for r in refs)


def test_pov_render_not_attached_when_svg_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)
    # SVG top-down fallback must NEVER reach the generator.
    _patch_render(monkeypatch, project_dir, "f_001", "svg")

    graph = _build_graph(camera_facing="east", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)
    refs = [str(r).replace("\\", "/") for r in prompt["reference_images"]]
    assert not any("frames/blocking/" in r for r in refs)


def test_pov_render_not_attached_when_disabled(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "0")
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)
    _patch_render(monkeypatch, project_dir, "f_001", "capture")

    graph = _build_graph(camera_facing="east", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)
    refs = [str(r).replace("\\", "/") for r in prompt["reference_images"]]
    assert not any("frames/blocking/" in r for r in refs)


def test_stale_pov_render_not_reused(tmp_path: Path, monkeypatch) -> None:
    """Fail-closed: a leftover cam.png + 'capture' sidecar from a PRIOR run must
    not be attached when the current render produces nothing (e.g. the frame no
    longer qualifies). Guards against conditioning on a stale blocking POV.
    """
    from pipeline.graph import directional_bridge

    monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)

    # A stale capture render + provenance left on disk by a previous run.
    blocking = project_dir / "frames" / "blocking"
    blocking.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (48, 27), (90, 90, 90)).save(project_dir / frame_blocking_path("f_001", "cam"))
    (blocking / "f_001.renderers.json").write_text(json.dumps({"cam": "capture"}))

    # The current render produces nothing for this graph.
    monkeypatch.setattr(directional_bridge, "render_frame_blocking", lambda *a, **k: {})

    graph = _build_graph(camera_facing="east", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)
    refs = [str(r).replace("\\", "/") for r in prompt["reference_images"]]
    assert not any("frames/blocking/" in r for r in refs)


# ── (4) reference pack gives the directional render its own slot + preamble ──────


def test_reference_pack_buckets_directional_with_preamble(tmp_path: Path) -> None:
    from pipeline.handlers.reference_pack import build_reference_pack

    project_dir = tmp_path / "proj"
    (project_dir / "locations" / "variants").mkdir(parents=True, exist_ok=True)
    (project_dir / "frames" / "blocking").mkdir(parents=True, exist_ok=True)
    loc = project_dir / location_variant_path(_LOC, "east")
    Image.new("RGB", (64, 64), _VARIANT_COLOR["east"]).save(loc)
    pov = project_dir / frame_blocking_path("f_001", "cam")
    Image.new("RGB", (48, 27), (90, 90, 90)).save(pov)

    packed = build_reference_pack(
        pack_dir=project_dir / "pack",
        prompt_text="a shot",
        reference_images=[loc, pov],
    )
    names = {p.name for p in packed.reference_images}
    assert "location.jpg" in names
    assert "directional.jpg" in names
    assert "directional blocking guide" in packed.prompt_text.lower()


# ── (5) canonical media-path helpers + category ─────────────────────────────────


def test_media_path_helpers_and_category() -> None:
    assert location_variant_path("loc_x", "North") == "locations/variants/loc_x_north.png"
    assert frame_blocking_path("f_9", "cam") == "frames/blocking/f_9_cam.png"
    assert reference_category_for_path("locations/variants/loc_x_north.png") == "location"
    assert reference_category_for_path("frames/blocking/f_9_cam.png") == "directional"
    assert reference_category_for_path("frames/composed/f_9_gen.png") == "previous"
