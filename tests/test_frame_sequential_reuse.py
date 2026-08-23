"""Story Atom ``position.reuse`` ships the linked still as image1.

Blocking emits the tag only when a shot is >=75% the same picture as an earlier
frame AND names the difference, so it is an authored instruction to continue
from that still. It used to ride the "previous" bucket, which meant it shipped
LAST behind the plates with a "do NOT copy" legend -- and in production, where
MORPHEUSWIRE_PRIOR_FRAME_REF=0, was dropped before it shipped at all.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from pipeline.handlers.reference_pack import build_reference_pack


def _write(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 360), (40, 70, 100)).save(path, format="PNG")
    return path


def test_sequential_reuse_still_ships_first_ahead_of_plates(tmp_path: Path) -> None:
    linked = _write(tmp_path / "frames" / "composed" / "f_001_gen.png")
    cast = _write(tmp_path / "cast" / "states" / "cast_sinatra_state_session.png")
    location = _write(tmp_path / "locations" / "variants" / "loc_studio_north.png")

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Render the next beat.",
        reference_images=[cast, location],
        sequential_refs=[linked],
    )

    names = [p.name for p in packed.reference_images]
    assert names[0] == "sequential_1.jpg", names
    assert "location.jpg" in names and "cast.jpg" in names


def test_sequential_reuse_survives_the_prior_frame_gate(tmp_path: Path, monkeypatch) -> None:
    # The gate exists to drop the speculative prior-frame ladder. An authored
    # reuse tag is not speculative and must not be dropped with it.
    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "0")
    linked = _write(tmp_path / "frames" / "composed" / "f_001_gen.png")
    cast = _write(tmp_path / "cast" / "states" / "cast_sinatra_state_session.png")

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Render the next beat.",
        reference_images=[cast],
        sequential_refs=[linked],
    )

    assert [p.name for p in packed.reference_images][0] == "sequential_1.jpg"


def test_sequential_reuse_is_not_double_shipped(tmp_path: Path, monkeypatch) -> None:
    # media_runtime leaves the still in the plate list as well; the pack must
    # ship it once, as the sequential lead, not also as a "previous" guide.
    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1")
    linked = _write(tmp_path / "frames" / "composed" / "f_001_gen.png")
    cast = _write(tmp_path / "cast" / "states" / "cast_sinatra_state_session.png")

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Render the next beat.",
        reference_images=[cast, linked],
        sequential_refs=[linked],
    )

    names = [p.name for p in packed.reference_images]
    assert names.count("sequential_1.jpg") == 1
    assert not any(name.startswith("previous_") for name in names), names


def test_sequential_legend_reads_as_continuation_not_a_style_hint(tmp_path: Path) -> None:
    linked = _write(tmp_path / "frames" / "composed" / "f_001_gen.png")

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Render the next beat.",
        reference_images=[],
        sequential_refs=[linked],
    )

    protocol = packed.prompt_text
    assert "the frame this shot continues from" in protocol
    assert "change ONLY what the EDIT line below names" in protocol
    # The prior-frame legend's anti-copy language would invert the instruction.
    assert "do NOT copy its camera framing" not in protocol


def test_sequential_reuse_is_recorded_in_provenance_in_send_order(tmp_path: Path) -> None:
    linked = _write(tmp_path / "frames" / "composed" / "f_001_gen.png")
    cast = _write(tmp_path / "cast" / "states" / "cast_sinatra_state_session.png")

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Render the next beat.",
        reference_images=[cast],
        sequential_refs=[linked],
    )

    buckets = [entry.get("bucket") for entry in packed.provenance if entry.get("packed")]
    assert buckets[0] == "sequential", buckets
