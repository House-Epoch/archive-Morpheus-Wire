"""Northstar Stage-4 reference send order, end-to-end from a synthetic frame plan.

The collection layer (``media_runtime._frame_reference_images``) gathers refs
as previs -> location view -> cast state -> prop and the continuity ladder
appends prior frames; the send layer (``build_reference_pack``) is the single
ordering authority (REBUILD_PLAN Decision 5) and must ship
previs -> location(s) -> cast_state -> prop -> prior frames -> prompt_sheet(s)
regardless of the order refs arrive in. These tests assert the shipped
order through the provenance manifest — the same record the admin Debug View
replays — instead of guessing from filenames.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from pipeline.handlers.reference_pack import (
    LOCATION_MAX_SLOTS,
    build_reference_pack,
    input_asset_manifest,
)


def _write_image(path: Path, color: tuple[int, int, int] = (40, 80, 120)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 36), color).save(path)
    return path


def _synthetic_frame_plan(project_dir: Path) -> dict[str, list[Path]]:
    """The reference set a fully-dressed frame plan collects: one previs POV,
    two location views, two cast states, a prop, a misc board, two priors."""
    return {
        "previs": [_write_image(project_dir / "frames" / "grounding" / "f_010_cam.png")],
        "locations": [
            _write_image(project_dir / "locations" / "variants" / "loc_lab_east.png"),
            _write_image(project_dir / "locations" / "variants" / "loc_lab_west.png"),
        ],
        "cast": [
            _write_image(project_dir / "cast" / "variants" / "cast_nova_alert.png"),
            _write_image(project_dir / "cast" / "states" / "cast_orion_calm.png"),
        ],
        "props": [_write_image(project_dir / "props" / "generated" / "prop_key.png")],
        "misc": [_write_image(project_dir / "references" / "style_board.png")],
        "previous": [
            _write_image(project_dir / "frames" / "composed" / "f_009_gen.png"),
            _write_image(project_dir / "frames" / "composed" / "f_008_gen.png"),
        ],
    }


def test_send_order_matches_northstar_from_synthetic_frame_plan(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1")
    plan = _synthetic_frame_plan(tmp_path / "proj")
    # Deliberately scrambled arrival order: the SEND layer owns the sequence.
    arrival = [
        plan["cast"][0],
        plan["previous"][0],
        plan["locations"][0],
        plan["props"][0],
        plan["previs"][0],
        plan["misc"][0],
        plan["cast"][1],
        plan["previous"][1],
        plan["locations"][1],
    ]

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Generate one final cinematic frame.",
        reference_images=arrival,
        prompt_sheet_nodes_text="FRAME PACKET\npositions and camera",
    )

    # Product (docs/00-overview/Product Outline.md): previs → location → cast → prop → prior → prompt_sheet.
    assert [path.name for path in packed.reference_images] == [
        "directional.jpg",
        "location_01.jpg",
        "location_02.jpg",
        "cast_01.jpg",
        "cast_02.jpg",
        "prop.jpg",
        "misc_1.jpg",
        "previous_1.jpg",
        "previous_2.jpg",
        "prompt_sheet_nodes.png",
    ]
    shipped = [entry for entry in packed.provenance if entry.get("packed")]
    assert [entry["bucket"] for entry in shipped] == [
        "directional",
        "location",
        "location",
        "cast",
        "cast",
        "prop",
        "misc",
        "previous",
        "previous",
        "prompt_sheet_nodes",
    ]
    # Within a bucket, slots keep arrival order (location_01 is the first
    # location encountered, previous_1 the first prior supplied).
    location_sources = [
        entry["sources"] for entry in shipped if entry["bucket"] == "location"
    ]
    assert location_sources == [[str(plan["locations"][0])], [str(plan["locations"][1])]]
    previous_sources = [
        entry["sources"] for entry in shipped if entry["bucket"] == "previous"
    ]
    assert previous_sources == [[str(plan["previous"][0])], [str(plan["previous"][1])]]

    manifest = input_asset_manifest(packed.provenance)
    positioned = [item for item in manifest if not item.get("dropped")]
    assert [item["position"] for item in positioned] == list(range(1, len(shipped) + 1))
    assert [item["kind"] for item in positioned] == [entry["bucket"] for entry in shipped]


def test_protocol_preamble_names_slots_in_send_order(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1")
    plan = _synthetic_frame_plan(tmp_path / "proj")
    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Generate one final cinematic frame.",
        reference_images=[path for group in plan.values() for path in group],
        prompt_sheet_nodes_text="FRAME PACKET\npositions and camera",
    )

    protocol = packed.prompt_text
    markers = [
        "clean native 3D camera POV",
        "location view reference 1",
        "location view reference 2",
        "cast state reference 1",
        "cast state reference 2",
        "prop reference",
        "additional context reference 1",
        "previous-frame continuity guide (most recent",
        "previous-frame continuity guide (2 back",
        "frame packet sheet",
    ]
    indexes = [protocol.find(marker) for marker in markers]
    assert all(index >= 0 for index in indexes), list(zip(markers, indexes))
    assert indexes == sorted(indexes)
    # Last numbered slot is the frame packet prompt sheet.
    assert f"  {len(markers)}. frame packet sheet" in protocol


def test_send_order_drops_prior_frames_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_PRIOR_FRAME_REF", raising=False)
    prior = _write_image(tmp_path / "frames" / "composed" / "f_009_gen.png")
    cast = _write_image(tmp_path / "cast" / "states" / "cast_nova_state.png")

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Generate one final frame.",
        reference_images=[prior, cast],
    )

    assert all("previous" not in path.name for path in packed.reference_images)
    assert all(entry.get("bucket") != "previous" for entry in packed.provenance if entry.get("packed"))
    assert any(entry.get("dropped") and entry.get("bucket") == "previous" for entry in packed.provenance)


def test_location_slots_capped_and_recorded_never_silent(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj"
    locations = [
        _write_image(
            project_dir / "locations" / "variants" / f"loc_lab_view_{index}.png",
            (index * 30, 20, 20),
        )
        for index in range(LOCATION_MAX_SLOTS + 2)
    ]

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Generate one final cinematic frame.",
        reference_images=locations,
    )

    shipped = [entry for entry in packed.provenance if entry.get("packed")]
    assert len(shipped) == LOCATION_MAX_SLOTS
    assert [entry["sources"] for entry in shipped] == [
        [str(path)] for path in locations[:LOCATION_MAX_SLOTS]
    ]
    dropped = [entry for entry in packed.provenance if entry.get("dropped")]
    assert len(dropped) == 1
    assert dropped[0]["bucket"] == "location"
    assert dropped[0]["sources"] == [str(path) for path in locations[LOCATION_MAX_SLOTS:]]
    # The manifest surfaces the drop for the admin Debug View.
    manifest = input_asset_manifest(packed.provenance)
    assert [item.get("dropped") for item in manifest].count(True) == 1
