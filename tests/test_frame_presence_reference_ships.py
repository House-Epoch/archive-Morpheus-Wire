"""Extras and crowds a frame binds as ``presence`` must ship in the request.

Extras (``xtr_``) and crowds (``crd_``) have no wardrobe states; their only
rendered plate is the ``cast/composites/`` composite. ``build_reference_pack``
refuses composites for cast — identity composites are Phase 4 source assets —
and that refusal also swallowed every presence plate: on the 2026-09-03
Strangers in the Night run, 13 of 43 frames resolved a publisher, engineer or
session-musician plate that never reached the renderer, and nothing failed
because the strict guard is off in production. These tests pin that a
presence composite ships in its own slot after the leads, that a real cast
composite is still refused, and that the protocol preamble names the slot.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from media.paths import is_presence_reference_path
from pipeline.handlers.reference_pack import PRESENCE_MAX_SLOTS, build_reference_pack


def _img(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 18), (90, 40, 110)).save(path)
    return path


def _packed(pack, bucket: str) -> list[dict]:
    return [e for e in pack.provenance if e.get("bucket") == bucket and e.get("packed")]


def test_presence_path_class_is_extras_and_crowds_only() -> None:
    assert is_presence_reference_path("cast/composites/xtr_publisher_ref.png")
    assert is_presence_reference_path("cast/composites/crd_session_musicians_ref.png")
    assert not is_presence_reference_path("cast/composites/cast_nova_ref.png")
    assert not is_presence_reference_path("cast/variants/xtr_publisher_state.png")


def test_presence_composites_ship_after_the_leads(tmp_path: Path) -> None:
    lead = _img(tmp_path / "cast/variants/cast_nova_age_adult_state_on_duty.png")
    publisher = _img(tmp_path / "cast/composites/xtr_publisher_ref.png")
    crowd = _img(tmp_path / "cast/composites/crd_session_musicians_ref.png")
    place = _img(tmp_path / "locations/variants/subloc_martonis_rad_000.png")

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="shot",
        reference_images=[publisher, lead, crowd, place],
        reference_mode="frame",
    )

    presence = _packed(pack, "presence")
    assert [Path(e["sources"][0]).name for e in presence] == [
        "xtr_publisher_ref.png",
        "crd_session_musicians_ref.png",
    ]
    assert not [e for e in pack.provenance if e.get("dropped")], "nothing may be dropped"
    names = [p.name for p in pack.reference_images]
    assert names.index("cast.jpg") < names.index("presence_01.jpg") < names.index("presence_02.jpg")
    assert names.index("location.jpg") < names.index("cast.jpg")
    assert "background presence reference 1" in pack.prompt_text
    assert "background presence reference 2" in pack.prompt_text


def test_cast_composite_is_still_refused_next_to_a_presence_plate(tmp_path: Path) -> None:
    composite = _img(tmp_path / "cast/composites/cast_nova_ref.png")
    publisher = _img(tmp_path / "cast/composites/xtr_publisher_ref.png")

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="shot",
        reference_images=[composite, publisher],
        reference_mode="frame",
    )

    assert [Path(e["sources"][0]).name for e in _packed(pack, "presence")] == ["xtr_publisher_ref.png"]
    dropped = [e for e in pack.provenance if e.get("bucket") == "cast" and e.get("dropped")]
    assert dropped and str(composite) in dropped[0]["sources"]


def test_presence_slots_are_capped_and_recorded(tmp_path: Path) -> None:
    plates = [
        _img(tmp_path / f"cast/composites/xtr_guest_{index}_ref.png")
        for index in range(PRESENCE_MAX_SLOTS + 2)
    ]

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="shot",
        reference_images=plates,
        reference_mode="frame",
    )

    assert len(_packed(pack, "presence")) == PRESENCE_MAX_SLOTS
    dropped = [e for e in pack.provenance if e.get("bucket") == "presence" and e.get("dropped")]
    assert dropped and len(dropped[0]["sources"]) == 2
