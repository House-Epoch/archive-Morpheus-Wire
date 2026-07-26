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
from types import SimpleNamespace

import pytest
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


def test_pov_render_not_attached_by_default(tmp_path: Path, monkeypatch) -> None:
    # The retired ad-hoc blocking plate remains OFF by default. The authoritative
    # ActFrame clean POV uses MORPHEUSWIRE_FRAME_SPATIAL_REFERENCE instead.
    monkeypatch.delenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", raising=False)
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)
    _patch_render(monkeypatch, project_dir, "f_001", "capture")

    graph = _build_graph(camera_facing="east", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)
    refs = [str(r).replace("\\", "/") for r in prompt["reference_images"]]
    assert not any("frames/blocking/f_001_cam.png" in r for r in refs)


def test_pov_render_attached_when_explicitly_enabled(tmp_path: Path, monkeypatch) -> None:
    # Explicit opt-in (MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE=1) still attaches
    # a true capture — the mechanism is intact, just no longer the default.
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")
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
    assert "clean native 3d camera pov" in packed.prompt_text.lower()


def test_reference_pack_provenance_manifest(tmp_path: Path) -> None:
    """API-boundary interceptor ground truth: the pack returns a provenance
    manifest in send order with packed sha256 + the exact source path, so a
    harness can assert the attached location image IS the solved cardinal cell."""
    import hashlib

    from pipeline.handlers.reference_pack import build_reference_pack

    project_dir = tmp_path / "proj"
    (project_dir / "locations" / "variants").mkdir(parents=True, exist_ok=True)
    (project_dir / "frames" / "blocking").mkdir(parents=True, exist_ok=True)
    loc = project_dir / location_variant_path(_LOC, "east")
    Image.new("RGB", (64, 64), _VARIANT_COLOR["east"]).save(loc)
    pov = project_dir / frame_blocking_path("f_001", "cam")
    Image.new("RGB", (48, 27), (90, 90, 90)).save(pov)
    # A SECOND location ref — location is multi-slot; both ship, in input order.
    loc2 = project_dir / location_variant_path(_LOC, "west")
    Image.new("RGB", (64, 64), (1, 2, 3)).save(loc2)

    packed = build_reference_pack(
        pack_dir=project_dir / "pack",
        prompt_text="a shot",
        reference_images=[loc, loc2, pov],
    )

    shipped = [e for e in packed.provenance if e.get("packed")]
    # One manifest entry per shipped reference, aligned with reference_images,
    # in northstar send order: POV previs first, then the location views.
    assert [e["packed"] for e in shipped] == [p.name for p in packed.reference_images]
    assert [e["bucket"] for e in shipped] == ["directional", "location", "location"]

    loc_entries = [e for e in shipped if e["bucket"] == "location"]
    loc_entry = loc_entries[0]
    # The exact source file is named and its sha matches the bytes on disk.
    assert loc_entry["sources"] == [str(loc)]
    assert loc_entry["source_sha256"] == [hashlib.sha256(loc.read_bytes()).hexdigest()]
    # The packed (resized) jpg also carries its own sha + size.
    packed_loc = project_dir / "pack" / "location_01.jpg"
    assert loc_entry["packed_sha256"] == hashlib.sha256(packed_loc.read_bytes()).hexdigest()
    assert loc_entry["packed_bytes"] == packed_loc.stat().st_size
    # The second location view keeps its own slot instead of being dropped.
    assert loc_entries[1]["sources"] == [str(loc2)]

    directional_entry = next(e for e in shipped if e["bucket"] == "directional")
    assert directional_entry["sources"] == [str(pov)]

    # Nothing was dropped: both locations fit within LOCATION_MAX_SLOTS.
    assert [e for e in packed.provenance if e.get("dropped")] == []


def test_reference_pack_location_cap_records_dropped_refs(tmp_path: Path) -> None:
    """Location refs beyond LOCATION_MAX_SLOTS are dropped first-N-kept and
    RECORDED in provenance — capped, never silent."""
    from pipeline.handlers.reference_pack import LOCATION_MAX_SLOTS, build_reference_pack

    project_dir = tmp_path / "proj"
    (project_dir / "locations" / "variants").mkdir(parents=True, exist_ok=True)
    locs = []
    for index in range(LOCATION_MAX_SLOTS + 1):
        path = project_dir / "locations" / "variants" / f"{_LOC}_view_{index}.png"
        Image.new("RGB", (64, 64), (index * 40, 10, 10)).save(path)
        locs.append(path)

    packed = build_reference_pack(
        pack_dir=project_dir / "pack",
        prompt_text="a shot",
        reference_images=locs,
    )

    shipped = [e for e in packed.provenance if e.get("packed")]
    assert [e["bucket"] for e in shipped] == ["location"] * LOCATION_MAX_SLOTS
    assert [e["sources"] for e in shipped] == [[str(p)] for p in locs[:LOCATION_MAX_SLOTS]]
    assert [p.name for p in packed.reference_images] == [
        f"location_{index:02d}.jpg" for index in range(1, LOCATION_MAX_SLOTS + 1)
    ]
    # Every location slot is named in the reference-protocol preamble.
    for index in range(1, LOCATION_MAX_SLOTS + 1):
        assert f"location view reference {index}" in packed.prompt_text

    dropped = [e for e in packed.provenance if e.get("dropped")]
    assert dropped == [
        {"packed": "", "bucket": "location", "dropped": True, "sources": [str(locs[-1])]}
    ]


# ── (5) canonical media-path helpers + category ─────────────────────────────────


def test_media_path_helpers_and_category() -> None:
    assert location_variant_path("loc_x", "North") == "locations/variants/loc_x_north.png"
    # Sub-locations are FIRST-CLASS: a sub id keys its own cardinal cell path, so
    # the per-frame pointer can resolve {sub_id}_{facing}.png when the sub owns a
    # grid (see test_reference_collector_cardinal_pointer for the resolution side).
    assert location_variant_path("subloc_x", "north") == "locations/variants/subloc_x_north.png"
    assert location_variant_path("loc_mall_arcade", "south") == (
        "locations/variants/loc_mall_arcade_south.png"
    )
    assert frame_blocking_path("f_9", "cam") == "frames/blocking/f_9_cam.png"
    assert reference_category_for_path("locations/variants/loc_x_north.png") == "location"
    assert reference_category_for_path("frames/blocking/f_9_cam.png") == "directional"
    assert reference_category_for_path("frames/grounding/f_9_cam.png") == "directional"
    assert reference_category_for_path("frames/composed/f_9_gen.png") == "previous"


# ── (6) STRICT cell-preserving grid prompt when a rough skeleton is attached ─────


def test_build_grid_prompt_requests_separator_preserving_return() -> None:
    """When a rough grid skeleton is attached, build_grid_prompt must instruct the
    model to RETURN a 2x2 PRESERVING the cell layout + bold separator bars + N/E/W/S
    labels, and call out that the panels are mechanically cut along the separator
    boundaries. These stable substrings are the contract the deterministic dissector
    relies on (the model is told the cut geometry it must keep intact)."""
    from pipeline.handlers.location_grid import build_grid_prompt

    prompt = build_grid_prompt(
        base_prompt="a vaulted reading room",
        template_type="cardinal",
        rough_grid_path="/tmp/rough_location_loc_x_grid.png",
    )
    assert "2x2 grid SKELETON" in prompt
    assert "PRESERVE" in prompt
    assert "separator" in prompt
    assert "mechanically cut" in prompt
    assert "N/E/W/S corner label" in prompt

    # Without a rough grid the strict instruction is absent (legacy text-only path).
    legacy = build_grid_prompt(base_prompt="a vaulted reading room", template_type="interior")
    assert "2x2 grid SKELETON" not in legacy
    assert "mechanically cut" not in legacy


# ── (7) the top-down schematic is NEVER attached as a frame reference ────────────


def test_no_topdown_render_ever_in_frame_references(tmp_path: Path, monkeypatch) -> None:
    """A render fake that emits BOTH cam and topdown must still surface only the
    cam render in the prompt's reference_images — the top-down schematic is
    dropped from frame references entirely (it stays on disk for observability)."""
    import json as _json
    from pipeline.graph import directional_bridge

    monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_variants(project_dir)

    def _fake(graph, fid, pdir, *, registry=None):
        blocking = Path(pdir) / "frames" / "blocking"
        blocking.mkdir(parents=True, exist_ok=True)
        cam = Path(pdir) / frame_blocking_path(fid, "cam")
        topdown = Path(pdir) / frame_blocking_path(fid, "topdown")
        Image.new("RGB", (48, 27), (90, 90, 90)).save(cam)
        Image.new("RGB", (48, 48), (20, 20, 20)).save(topdown)
        (blocking / f"{fid}.renderers.json").write_text(
            _json.dumps({"cam": "capture", "topdown": "capture"})
        )
        return {"cam": str(cam), "topdown": str(topdown)}

    monkeypatch.setattr(directional_bridge, "render_frame_blocking", _fake)

    graph = _build_graph(camera_facing="east", scene_intent=None)
    prompt = frame_prompt_node_to_handler_prompt(graph, "f_001", project_dir=project_dir)
    refs = [str(r).replace("\\", "/") for r in prompt["reference_images"]]
    assert any("frames/blocking/f_001_cam.png" in r for r in refs)
    assert not any("_topdown.png" in r for r in refs)


# ── (N) sub-location prompt resolves the SubLocationNode (duplicate-registry) ────


def test_sublocation_prompt_emits_root_floorplan_and_anchor_when_duplicated_in_locations() -> None:
    """Regression (caught by the live API run, 2026-05-30): sub ids are stored in
    BOTH ``graph.locations`` (as a LocationNode, which DROPS parent_location_id /
    position on load) AND ``graph.sublocations``. ``assemble_location_prompt`` must
    resolve the SubLocationNode (sublocations-first) so it emits ``root_floorplan``
    + ``sub_anchor`` for the grid handler's directional skeleton. A pure root must
    NOT get those keys.
    """
    from media.paths import location_primary_path
    from pipeline.graph.prompt_assembler import assemble_location_prompt
    from pipeline.graph.schema import SubLocationNode
    from pipeline.graph.schema_support import Floorplan

    prov = Provenance(source_prose_chunk="chunk", generated_by="test")
    fp = Floorplan(**{
        "grid_width": 8.0, "grid_depth": 8.0,
        "walls": [{"side": "north", "desc": "window wall", "openings": []}],
        "objects": [],
    })
    root, sub = "loc_room", "loc_sub_corner"
    graph = NarrativeGraph(
        project=ProjectNode(project_id="p", title="t"),
        beats={"b": BeatNode(beat_id="b", provenance=prov)},
        locations={
            root: LocationNode(location_id=root, name="Room", floorplan=fp, provenance=prov),
            # The duplicate LocationNode copy of the sub, exactly as it loads:
            # parent_location_id / position are NOT LocationNode fields → dropped.
            sub: LocationNode(location_id=sub, name="Corner", provenance=prov),
        },
        sublocations={
            sub: SubLocationNode(
                location_id=sub, name="Corner", parent_location_id=root,
                position_x=0.5, position_z=-0.4, provenance=prov,
            ),
        },
        frames={},
        frame_order=[],
    )

    pd = assemble_location_prompt(graph, sub)
    assert pd["out_path"] == location_primary_path(sub)
    assert "root_floorplan" in pd, "sub must carry the parent ROOT floorplan"
    assert pd["root_floorplan"].get("grid_width") == 8.0
    assert pd["sub_anchor"] == {"x": 0.5, "z": -0.4}

    # A pure root location must NOT receive sub-only keys.
    root_pd = assemble_location_prompt(graph, root)
    assert "floorplan" in root_pd
    assert "root_floorplan" not in root_pd
    assert "sub_anchor" not in root_pd


# ── (6) strict directional net at the point of send (multi-slot aware) ──────────


def _strict_frame_input() -> SimpleNamespace:
    # _assert_location_ref_strict only reads frame_id from the input.
    return SimpleNamespace(frame_id="f_001")


def _loc_entry(source: str) -> dict:
    return {"bucket": "location", "packed": "location_01.jpg", "sources": [source]}


def test_strict_net_accepts_multi_slot_cardinal_location_packs(monkeypatch) -> None:
    """The pack ships up to LOCATION_MAX_SLOTS location views; the strict net
    must accept every count in [1, LOCATION_MAX_SLOTS] when all slots resolve
    to cardinal variant cells (never demand exactly one)."""
    from pipeline.handlers.frame import _assert_location_ref_strict
    from pipeline.handlers.reference_pack import LOCATION_MAX_SLOTS

    monkeypatch.setenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", "1")
    facings = ["north", "east", "south", "west"]
    for count in range(1, LOCATION_MAX_SLOTS + 1):
        provenance = [
            {"bucket": "directional", "packed": "pov_01.jpg", "sources": ["frames/blocking/f_001_cam.png"]},
            # A dropped (never-shipped) location entry must not count.
            {"bucket": "location", "packed": "", "dropped": True, "sources": ["x.png"]},
            *(
                _loc_entry(f"locations/variants/{_LOC}_{facings[index % 4]}.png")
                for index in range(count)
            ),
        ]
        _assert_location_ref_strict(
            _strict_frame_input(), SimpleNamespace(provenance=provenance)
        )


def test_strict_net_rejects_primary_composite_in_any_location_slot(monkeypatch) -> None:
    """A raw locations/primary/ composite must raise no matter WHICH slot it
    lands in — not just slot 0 (Windows-style separators included)."""
    from pipeline.handlers.frame import _assert_location_ref_strict

    monkeypatch.setenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", "1")
    good = [
        f"locations/variants/{_LOC}_north.png",
        f"locations/variants/{_LOC}_east.png",
        f"locations/variants/{_LOC}_west.png",
    ]
    # Pack provenance records str(path): project-relative or absolute, with a
    # parent segment ahead of locations/ — including Windows separators.
    bad_sources = [
        f"proj/locations/primary/{_LOC}.png",
        "C:\\proj\\locations\\primary\\" + _LOC + ".png",
        f"/abs/proj/locations/primary/{_LOC}.png",
    ]
    for bad_index, bad in enumerate(bad_sources):
        sources = list(good)
        sources[bad_index] = bad
        provenance = [_loc_entry(source) for source in sources]
        with pytest.raises(RuntimeError, match="raw primary/grid composite"):
            _assert_location_ref_strict(
                _strict_frame_input(), SimpleNamespace(provenance=provenance)
            )


def test_strict_net_requires_between_one_and_max_location_slots(monkeypatch) -> None:
    """Zero shipped location refs still raises; so does an over-cap pack (the
    cap is defensive — build_reference_pack already truncates)."""
    from pipeline.handlers.frame import _assert_location_ref_strict
    from pipeline.handlers.reference_pack import LOCATION_MAX_SLOTS

    monkeypatch.setenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", "1")
    with pytest.raises(RuntimeError, match="expected 1 to"):
        _assert_location_ref_strict(
            _strict_frame_input(), SimpleNamespace(provenance=[])
        )
    over_cap = [
        _loc_entry(f"locations/variants/{_LOC}_view_{index}.png")
        for index in range(LOCATION_MAX_SLOTS + 1)
    ]
    with pytest.raises(RuntimeError, match="expected 1 to"):
        _assert_location_ref_strict(
            _strict_frame_input(), SimpleNamespace(provenance=over_cap)
        )
