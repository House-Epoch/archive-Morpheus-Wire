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

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.handlers.frame import _assert_cast_ref_strict
from pipeline.handlers.reference_pack import build_reference_pack


def _img(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 18), (90, 40, 110)).save(path)
    return path


def _runtime(project_dir: Path) -> EnsembleMediaRuntime:
    """Bare instance: _frame_reference_images only needs project_dir."""
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime.project_dir = project_dir
    return runtime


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


def test_exact_state_variant_still_wins(tmp_path: Path) -> None:
    """The happy path is unchanged: the bound state's own plate is the ref."""
    graph, frame = _graph_and_frame()
    variant = _img(tmp_path / "cast/variants/cast_nova_age_1_state_on_duty.png")
    _img(tmp_path / "cast/composites/cast_nova_ref.png")

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert variant in refs
    assert _packed_cast_count(tmp_path, refs) == 1


def test_missing_variant_falls_back_to_base_state_not_composite(tmp_path: Path) -> None:
    """No plate for the bound state -> the BASE state image, which ships.

    This is the sole-identity cast: a wardrobe-less state never gets its own
    variant rendered, so the cascade must reach a cast/variants/ base rather
    than the composite the pack refuses.
    """
    graph, frame = _graph_and_frame()
    base = _img(tmp_path / "cast/variants/cast_nova_base.png")
    composite = _img(tmp_path / "cast/composites/cast_nova_ref.png")

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert base in refs, "must fall back to the base STATE image"
    assert composite not in refs, "cast/composites/ is refused by the pack"
    assert _packed_cast_count(tmp_path, refs) == 1, (
        "the frame must ship exactly one cast identity reference"
    )


def test_age_token_mismatch_still_resolves_a_state_image(tmp_path: Path) -> None:
    """Renderer wrote the ageless path; the binding carries an age token.

    ``_render_cast_state_reference`` names the variant from the AGE node's
    ``source_age_id``, which is not always the token on the frame binding. The
    cascade must try both spellings instead of missing the file that is sitting
    right there and dropping to a composite.
    """
    graph, frame = _graph_and_frame()
    ageless = _img(tmp_path / "cast/variants/cast_nova_state_on_duty.png")
    _img(tmp_path / "cast/composites/cast_nova_ref.png")

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert ageless in refs
    assert _packed_cast_count(tmp_path, refs) == 1


def test_recorded_state_stamp_is_used_when_path_convention_misses(tmp_path: Path) -> None:
    """A state image stamped on the node resolves even off the naming convention."""
    graph, frame = _graph_and_frame()
    stamped = _img(tmp_path / "cast/states/cast_nova_custom_plate.png")
    graph.cast[0].states[0].reference_artifact_ids = [
        "cast/composites/cast_nova_ref.png",  # refused: must not be chosen
        "cast/states/cast_nova_custom_plate.png",
    ]
    _img(tmp_path / "cast/composites/cast_nova_ref.png")

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert stamped in refs
    assert _packed_cast_count(tmp_path, refs) == 1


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


def test_sole_identity_state_materializes_a_variant_from_the_composite(
    tmp_path: Path,
) -> None:
    """The renderer half: a wardrobe-less sole state gets a real state image.

    ``_render_cast_state_reference`` deliberately skips GENERATING a plate here
    -- the composite already is that identity and a second render would be
    identical spend. But the state still needs a cast/variants/ file to exist,
    or every frame this cast appears in ships without them. Copy, don't render.
    """
    composite_rel = "cast/composites/cast_nova_ref.png"
    _img(tmp_path / composite_rel)
    cast = SimpleNamespace(cast_id="cast_nova")
    state = SimpleNamespace(
        state_id="base", age_id="default", reference_artifact_ids=[]
    )

    variant_rel = _runtime(tmp_path)._materialize_base_state_variant(
        cast, state, source_age="default", composite_rel=composite_rel
    )

    assert variant_rel == "cast/variants/cast_nova_base.png"
    assert (tmp_path / variant_rel).is_file()
    assert variant_rel in state.reference_artifact_ids
    assert _packed_cast_count(tmp_path, [tmp_path / variant_rel]) == 1


def test_materialize_base_state_variant_is_a_no_op_without_a_composite(
    tmp_path: Path,
) -> None:
    """Nothing to copy -> no empty file, no bogus stamp."""
    cast = SimpleNamespace(cast_id="cast_nova")
    state = SimpleNamespace(
        state_id="base", age_id="default", reference_artifact_ids=[]
    )

    variant_rel = _runtime(tmp_path)._materialize_base_state_variant(
        cast, state, source_age="default", composite_rel="cast/composites/missing.png"
    )

    assert variant_rel == ""
    assert not (tmp_path / "cast/variants").exists()
    assert state.reference_artifact_ids == []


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
