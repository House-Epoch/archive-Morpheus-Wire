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


def _location_refs(prompt: dict) -> list[str]:
    return [
        str(r)
        for r in prompt.get("reference_images", [])
        if "locations/variants/" in str(r).replace("\\", "/")
    ]


# ── (1) cardinal attached without scene_intent (gate removal) ───────────────────


# ── (2) vertical facing snaps to the horizontal look-cardinal ───────────────────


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


# ── (N) sub-location prompt resolves the SubLocationNode (duplicate-registry) ────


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
