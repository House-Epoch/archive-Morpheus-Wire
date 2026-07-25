"""Location camera views must be the six 2x3 tour cells, in grid order.

The descriptive fallback used to emit the nine WALKTHROUGH_ROLES slots
(orbital_close / structure_focus / skyline / ...), which location_contract
already marks legacy as SHOT_SPECTRUM_3X3. The delivered artifact is a 2x3
tour with six cells, so nine slots could never map one-to-one and the caller
filled them with `variants[index % len(variants)]`.

Observed live on railway-dev 2026-07-24 (stamp_verify_0724_1450): every
location and sublocation carried nine views where slots 6-8 re-pointed at the
same north / northeast / northwest crops as slots 0-2, the assets were bound
in alphabetical order rather than row-major grid order, and an *interior*
sublocation carried slots tagged `exterior` and `environment`.
"""

from __future__ import annotations

from pipeline.spatial.location_contract import SIX_DIR_VIEW_KEYS
from pipeline.spatial.location_views import build_descriptive_views


def _views(space_kind: str = "interior"):
    return build_descriptive_views(
        "subloc_001a",
        label="main console bay",
        description="Racks of relay panels. A central operator console.",
        space_kind=space_kind,
    )


def test_emits_exactly_six_cells() -> None:
    assert len(_views()) == 6, "a 2x3 tour has six cells, not nine"


def test_roles_are_the_six_dir_keys_in_row_major_order() -> None:
    assert [view.role for view in _views()] == list(SIX_DIR_VIEW_KEYS)
    # Row-major: top row NW/N/NE, bottom row SW/S/SE.
    assert list(SIX_DIR_VIEW_KEYS) == [
        "northwest",
        "north",
        "northeast",
        "southwest",
        "south",
        "southeast",
    ]


def test_view_ids_are_direction_keyed_and_unique() -> None:
    views = _views()
    ids = [view.view_id for view in views]
    assert len(set(ids)) == len(ids), "duplicate view ids"
    assert ids[0].endswith("_northwest")


def test_view_class_follows_the_space_kind() -> None:
    assert {view.view_class for view in _views("interior")} == {"interior"}
    assert {view.view_class for view in _views("exterior")} == {"exterior"}
    # An interior sublocation must never carry environment/exterior slots.
    assert "environment" not in {view.view_class for view in _views("interior")}


def test_legacy_spectrum_roles_are_gone() -> None:
    roles = {view.role for view in _views()}
    for legacy in ("orbital_close", "orbital_wide", "structure_focus", "skyline", "approach"):
        assert legacy not in roles
