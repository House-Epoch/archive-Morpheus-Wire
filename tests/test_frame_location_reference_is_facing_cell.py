"""The location reference sent with a frame must be the SINGLE sublocation cell
matching that frame's camera facing -- never the full 2x3 grid plate.

A grid plate is a contact sheet: six viewpoints, separator gutters and baked
corner labels. Sending it as the environment reference asks the image model to
reconcile the shot's direction against five wrong ones, and invites grid seams
and label chips into the render.

_frame_reference_images used to append every ``spatial.grid_artifact_ids`` entry
unconditionally -- its comment read "Full grid plate after (or instead of) the
facing cell" -- so even a correctly-cut location sent both.

Verified live 2026-07-26: the producer WAS already cutting cells correctly (24
of them, six per location, ``locations/variants/<id>_{northwest,north,northeast,
southwest,south,southeast}.png``). So the real pre-change behaviour was cell
PLUS plate -- the correct view was always found, and the contact sheet was
stapled on top. The plate remains the fallback for a frame that resolves no
single view, and for a view that cannot classify as a location reference.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime


def _img(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 18), (30, 60, 90)).save(path)
    return path


def _runtime(project_dir: Path) -> EnsembleMediaRuntime:
    """Bare instance: _frame_reference_images only needs project_dir."""
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime.project_dir = project_dir
    return runtime


def _graph_and_frame(*, facing: str = "north", location_id: str = "subloc_001"):
    location = SimpleNamespace(
        location_id=location_id,
        camera_views=[],
        spatial=SimpleNamespace(
            grid_artifact_ids=[f"locations/{location_id}_grid.png"]
        ),
        uploaded_base_identity="",
        parent_location_id="",
    )
    frame = SimpleNamespace(
        previs_artifact_id="",
        act_frame=None,
        beat_id="beat_001",
        sublocation_id=location_id,
        location_id=location_id,
        authored_camera=SimpleNamespace(facing_direction=facing),
        selected_location_view_ids=[],
        bound_states=[],
        cast_blocking=[],
        prop_blocking=[],
        visible_entity_ids=[],
        frame_id="f_001",
    )
    graph = SimpleNamespace(
        sublocations=[location],
        locations=[],
        beats=[SimpleNamespace(beat_id="beat_001", sublocation_id=location_id)],
        cast=[],
        props=[],
        frames={},
    )
    return graph, frame


def test_facing_cell_replaces_the_grid_plate(tmp_path: Path) -> None:
    """With the facing cell cut, ONLY the cell is sent -- not the plate."""
    graph, frame = _graph_and_frame(facing="north")
    grid = _img(tmp_path / "locations" / "subloc_001_grid.png")
    cell = _img(tmp_path / "locations" / "variants" / "subloc_001_north.png")

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert cell in refs, "the camera-facing cell must be the location reference"
    assert grid not in refs, (
        "the full 2x3 contact sheet must NOT be sent once the facing cell "
        "resolved -- five of its six panels are the wrong viewpoint"
    )


def test_each_facing_selects_its_own_cell(tmp_path: Path) -> None:
    """All six Story Atom directions resolve to their own cell, plate excluded."""
    grid = _img(tmp_path / "locations" / "subloc_001_grid.png")
    for facing in (
        "northwest",
        "north",
        "northeast",
        "southwest",
        "south",
        "southeast",
    ):
        _img(tmp_path / "locations" / "variants" / f"subloc_001_{facing}.png")

    for facing in (
        "northwest",
        "north",
        "northeast",
        "southwest",
        "south",
        "southeast",
    ):
        graph, frame = _graph_and_frame(facing=facing)
        refs = _runtime(tmp_path)._frame_reference_images(graph, frame)
        expected = tmp_path / "locations" / "variants" / f"subloc_001_{facing}.png"
        assert expected in refs, f"{facing} did not resolve to its own cell"
        assert grid not in refs, f"{facing} still sent the full grid plate"


def test_role_tagged_camera_view_also_suppresses_the_plate(tmp_path: Path) -> None:
    """A camera_view under locations/ resolves the facing like a cut cell.

    Inferring "did we resolve a view?" from a path substring over the
    accumulated refs missed this route and re-appended the plate next to the
    correct single view.
    """
    graph, frame = _graph_and_frame(facing="north")
    grid = _img(tmp_path / "locations" / "subloc_001_grid.png")
    view = _img(tmp_path / "locations" / "views" / "subloc_001_north_view.png")
    graph.sublocations[0].camera_views = [
        SimpleNamespace(
            role="north",
            asset_path="locations/views/subloc_001_north_view.png",
            view_id="v1",
        )
    ]

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert view in refs
    assert grid not in refs, (
        "a role-tagged camera_view resolved the facing, so the contact sheet "
        "must not be sent alongside it"
    )


def test_view_outside_a_location_dir_keeps_the_plate_for_the_bucket(
    tmp_path: Path,
) -> None:
    """A view that cannot classify as a location must NOT suppress the plate.

    build_reference_pack buckets by path, so a view stored outside a location
    directory packs as `misc`. Suppressing the plate on the strength of it
    would leave the frame with zero location references -- which
    _assert_location_ref_strict rejects under MORPHEUSWIRE_DIRECTIONAL_STRICT=1,
    and which mislabels the view as generic context even when strict is off.

    The plate stays so the location bucket is populated; it then satisfies the
    substring guards, so the tail still cannot pile on identity and primary.
    """
    graph, frame = _graph_and_frame(facing="north")
    grid = _img(tmp_path / "locations" / "subloc_001_grid.png")
    primary = _img(tmp_path / "locations" / "primary" / "subloc_001.png")
    identity = _img(tmp_path / "uploads" / "base.png")
    view = _img(tmp_path / "references" / "subloc_001_north_view.png")
    graph.sublocations[0].uploaded_base_identity = "uploads/base.png"
    graph.sublocations[0].camera_views = [
        SimpleNamespace(
            role="north",
            asset_path="references/subloc_001_north_view.png",
            view_id="v1",
        )
    ]

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert view in refs
    assert grid in refs, "the location bucket would otherwise be empty"
    assert primary not in refs and identity not in refs, (
        "the plate already satisfies the location bucket; the tail must not "
        "also add primary and identity"
    )


def test_structured_cast_blocking_controls_variant_and_order(tmp_path: Path) -> None:
    """Frame refs must match the cast blocking used by the prompt.

    A legacy bound state can be stale after Story Atom rewrites a beat. The
    structured cast blocking is authoritative and its order must be preserved
    so image slots cannot silently swap Petey and Watanabe.
    """
    petey = SimpleNamespace(
        cast_id="cast_petey",
        states=[
            SimpleNamespace(state_id="calm", age_id="adult"),
            SimpleNamespace(state_id="alert", age_id="adult"),
        ],
    )
    watanabe = SimpleNamespace(cast_id="cast_watanabe", states=[])
    calm = _img(tmp_path / "cast" / "variants" / "cast_petey_adult_calm.png")
    alert = _img(tmp_path / "cast" / "variants" / "cast_petey_adult_alert.png")
    watanabe_ref = _img(tmp_path / "cast" / "composites" / "cast_watanabe_ref.png")

    frame = SimpleNamespace(
        previs_artifact_id="",
        act_frame=None,
        beat_id="beat_001",
        sublocation_id="",
        location_id="",
        authored_camera=SimpleNamespace(facing_direction=""),
        selected_location_view_ids=[],
        # Deliberately reversed legacy order and stale Petey state.
        visible_entity_ids=["cast_watanabe", "cast_petey"],
        bound_states=[
            SimpleNamespace(entity_id="cast_petey", state_id="alert", age_id="adult")
        ],
        cast_blocking=[
            SimpleNamespace(cast_id="cast_petey", state_id="calm", age_id="adult"),
            SimpleNamespace(cast_id="cast_watanabe", state_id="", age_id=""),
        ],
        prop_blocking=[],
        frame_id="f_001",
    )
    graph = SimpleNamespace(
        sublocations=[],
        locations=[],
        beats=[SimpleNamespace(beat_id="beat_001", sublocation_id="")],
        cast=[petey, watanabe],
        props=[],
        frames=[],
    )

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert refs == [calm, watanabe_ref]
    assert alert not in refs


def test_selected_views_beat_the_plate_when_no_facing_is_authored(tmp_path: Path) -> None:
    """An explicit authorial selection must win over the contact sheet.

    The plate used to be appended first, and the 'locations' guard then skipped
    the selected-view block entirely, so a frame carrying an explicit
    selected_location_view_ids never received the views its author picked.
    """
    graph, frame = _graph_and_frame(facing="")
    grid = _img(tmp_path / "locations" / "subloc_001_grid.png")
    chosen = _img(tmp_path / "locations" / "views" / "subloc_001_chosen.png")
    graph.sublocations[0].camera_views = [
        SimpleNamespace(
            role="", asset_path="locations/views/subloc_001_chosen.png", view_id="v_sel"
        )
    ]
    frame.selected_location_view_ids = ["v_sel"]

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert chosen in refs, "the explicitly selected view was not used"
    assert grid not in refs, "the contact sheet outranked an explicit selection"


def test_grid_plate_is_still_the_fallback_when_no_cell_exists(tmp_path: Path) -> None:
    """Uncut location: the plate is better than no environment reference at all.

    This is the pre-existing behaviour and must be preserved -- the change is
    that the plate is a FALLBACK, not an unconditional addition.
    """
    graph, frame = _graph_and_frame(facing="north")
    grid = _img(tmp_path / "locations" / "subloc_001_grid.png")

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert grid in refs


def test_exact_facing_outranks_the_45_degree_alias(tmp_path: Path) -> None:
    """An exact cell must beat the alias substitution.

    west/east alias onto northwest/northeast because a 2x3 tour has no
    due-west or due-east cell. That substitution is 45 degrees off, so it must
    never outrank a cell that genuinely faces the way the shot does -- and a
    cardinal 2x2 location does publish <id>_east.png.
    """
    graph, frame = _graph_and_frame(facing="east")
    exact = _img(tmp_path / "locations" / "variants" / "subloc_001_east.png")
    alias = _img(tmp_path / "locations" / "variants" / "subloc_001_northeast.png")

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert exact in refs, "the exact east cell exists and must win"
    assert alias not in refs, "the 45-degree alias outranked an exact facing"


def test_alias_still_covers_a_tour_without_an_exact_cell(tmp_path: Path) -> None:
    """With no due-east cell (the 2x3 case), the adjacent cell is still used."""
    graph, frame = _graph_and_frame(facing="east")
    grid = _img(tmp_path / "locations" / "subloc_001_grid.png")
    alias = _img(tmp_path / "locations" / "variants" / "subloc_001_northeast.png")

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert alias in refs
    assert grid not in refs
