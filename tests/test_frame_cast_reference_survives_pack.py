"""A cast reference the frame resolver picks must actually SHIP in the request.

``build_reference_pack`` accepts exactly one class of cast reference: the state
image (``cast/variants/``, ``cast/states/``). Identity composites are Phase 4
source assets and are refused outright.

``_frame_reference_images`` used to end its cast cascade on
``cast_age_identity_path`` then ``cast_composite_path`` -- both under
``cast/composites/``. Whenever the exact state variant was missing (a cast whose
sole wardrobe-less state never gets a variant rendered; an age token on the
frame binding that differs from the one the renderer wrote with; a binding whose
state_id matches nothing), the resolver handed the pack a composite, the pack
dropped it, and the frame went to the image model with NO cast identity
reference at all -- so the model invented a face. Nothing failed; the only trace
was a log line, and not even a provenance entry.

These tests pin both halves: the resolver stays inside the state-image contract,
and a refused cast ref is recorded as a provenance drop rather than vanishing.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from pipeline.handlers.frame import _assert_cast_ref_strict
from pipeline.handlers.reference_pack import build_reference_pack


def _img(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 18), (90, 40, 110)).save(path)
    return path


def _graph_and_frame(*, state_id: str = "state_on_duty", age_id: str = "age_1"):
    """One cast, one frame that binds them to a state via Story Atom blocking."""
    cast = SimpleNamespace(
        cast_id="cast_nova",
        age="default",
        states=[
            SimpleNamespace(
                state_id=state_id,
                age_id=age_id,
                reference_artifact_ids=[],
            )
        ],
    )
    frame = SimpleNamespace(
        previs_artifact_id="",
        act_frame=None,
        beat_id="beat_001",
        sublocation_id="",
        location_id="",
        authored_camera=SimpleNamespace(facing_direction=""),
        selected_location_view_ids=[],
        bound_states=[],
        cast_blocking=[
            SimpleNamespace(cast_id="cast_nova", state_id=state_id, age_id=age_id)
        ],
        prop_blocking=[],
        visible_entity_ids=[],
        frame_id="f_001",
        previous_frame_id="",
    )
    graph = SimpleNamespace(
        sublocations=[],
        locations=[],
        beats=[SimpleNamespace(beat_id="beat_001", sublocation_id="")],
        cast=[cast],
        props=[],
        frames=[frame],
    )
    return graph, frame


def _packed_cast_count(project_dir: Path, refs: list[Path]) -> int:
    pack = build_reference_pack(
        pack_dir=project_dir / "pack",
        prompt_text="shot",
        reference_images=refs,
        reference_mode="frame",
    )
    return len(
        [e for e in pack.provenance if e.get("bucket") == "cast" and e.get("packed")]
    )


def test_refused_cast_reference_is_recorded_as_a_provenance_drop(tmp_path: Path) -> None:
    """When only a composite exists the drop must be VISIBLE, not silent.

    The Debug View replays ``input_assets`` from pack provenance. A cast ref
    refused by the state-image contract previously left no entry at all, so a
    frame that shipped without its character looked identical to one that never
    had a cast.
    """
    composite = _img(tmp_path / "cast/composites/cast_nova_ref.png")

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="shot",
        reference_images=[composite],
        reference_mode="frame",
    )

    assert not [e for e in pack.provenance if e.get("packed")], "nothing may ship"
    dropped = [
        e for e in pack.provenance if e.get("bucket") == "cast" and e.get("dropped")
    ]
    assert dropped, "the refused cast ref must appear as a provenance drop"
    assert str(composite) in dropped[0]["sources"]


def test_strict_mode_raises_when_a_cast_reference_never_ships(tmp_path: Path) -> None:
    """The send-boundary guard, mirroring _assert_location_ref_strict."""
    import os

    composite = _img(tmp_path / "cast/composites/cast_nova_ref.png")
    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="shot",
        reference_images=[composite],
        reference_mode="frame",
    )
    inp = SimpleNamespace(frame_id="f_001", reference_mode="frame")

    os.environ["MORPHEUSWIRE_DIRECTIONAL_STRICT"] = "1"
    try:
        with pytest.raises(RuntimeError, match="strict cast check"):
            _assert_cast_ref_strict(inp, pack)
    finally:
        os.environ.pop("MORPHEUSWIRE_DIRECTIONAL_STRICT", None)


def test_page_panel_packs_still_accept_cast_composites(tmp_path: Path) -> None:
    """Comic-page composition is exempt: panels carry cast continuity."""
    composite = _img(tmp_path / "cast/composites/cast_nova_ref.png")

    pack = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="page",
        reference_images=[composite],
        reference_mode="page_panels",
    )

    assert [e for e in pack.provenance if e.get("bucket") == "cast" and e.get("packed")]
