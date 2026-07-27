"""The location reference sent with a frame must be the SINGLE sublocation cell
matching that frame's camera facing -- never the full 2x3 grid plate.

A grid plate is a contact sheet: six viewpoints, separator gutters and baked
corner labels. Sending it as the environment reference asks the image model to
reconcile the shot's direction against five wrong ones, and invites grid seams
and label chips into the render.

_frame_reference_images used to append every ``spatial.grid_artifact_ids`` entry
unconditionally -- its comment read "Full grid plate after (or instead of) the
facing cell" -- so even a correctly-cut location sent both. Confirmed live
2026-07-26 on a project whose only location assets were ``<id>_grid.png``
plates.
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
    """A camera_view resolves the facing just as well as a cut cell.

    It does not necessarily live under locations/variants, so inferring
    "did we resolve a view?" from a path substring missed this case and
    re-appended the plate next to the correct single view.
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


def test_plate_cannot_return_via_the_tail_fallback(tmp_path: Path) -> None:
    """The tail fallback appends the same contact sheet by a different route.

    Its guards test the ACCUMULATED refs for a 'locations' path, not whether a
    facing view resolved. A camera_view stored outside a locations/ directory
    satisfies the facing but leaves those guards open, so the plate came back
    in at the tail -- undoing the suppression above.
    """
    graph, frame = _graph_and_frame(facing="north")
    grid = _img(tmp_path / "locations" / "subloc_001_grid.png")
    view = _img(tmp_path / "references" / "subloc_001_north_view.png")
    graph.sublocations[0].camera_views = [
        SimpleNamespace(
            role="north",
            asset_path="references/subloc_001_north_view.png",
            view_id="v1",
        )
    ]

    refs = _runtime(tmp_path)._frame_reference_images(graph, frame)

    assert view in refs
    assert grid not in refs, (
        "the plate returned through the tail fallback despite a resolved facing"
    )


def test_external_view_suppresses_identity_and_primary_too(tmp_path: Path) -> None:
    """A resolved view outside locations/ must not drag in the whole tail block.

    The tail's own guard tests the ACCUMULATED refs for a 'locations' path, so
    an externally-stored view left it open and the block appended parent
    identity, the primary plate AND the contact sheet beside the correct view.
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
    for unwanted, why in ((grid, "contact sheet"), (primary, "primary plate"), (identity, "identity")):
        assert unwanted not in refs, f"{why} added despite a resolved facing view"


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
