"""The bible's rendered media is a deliverable too.

Cast, locations and props each carry `reference_artifact_ids`, and cast carry
one set per state and per age — the wardrobe and age variants that make a
character recognisable across a scene. All of it is rendered media the project
paid for, and the only way to get at it was one image at a time through the
entity tabs.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from pipeline.export_archives import (
    ExportArchiveError,
    build_entity_references_zip,
    entity_reference_entries,
)

from pipeline.graph.v5.models import (
    CastNode,
    EntityState,
    CameraPose,
    LocationCameraView,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    PropNode,
    SubLocationNode,
)


def _camera_view(view_id: str, location_id: str, label: str, asset_path: str) -> LocationCameraView:
    """A rendered location view. `view_class` and `camera` are required."""
    return LocationCameraView(
        view_id=view_id,
        location_id=location_id,
        view_class="exterior",
        camera=CameraPose(eye=(0.0, 0.0, 1.0), target=(0.0, 0.0, 0.0)),
        label=label,
        asset_path=asset_path,
    )


def _graph_with_references(*, shared_state_artifact: bool = False) -> NarrativeGraphV5:
    """A bible whose entities carry rendered media, as phase 4 leaves it.

    The media hangs off states and ages, not the entity node: CastNode,
    LocationNode and PropNode carry no artifact of their own.
    """
    wet = "cast/composites/lead_base.png" if shared_state_artifact else "cast/composites/lead_wet.png"
    return NarrativeGraphV5(
        project=ProjectNode(project_id="proj_1", title="Trace", scope="film"),
        cast=[
            CastNode(
                cast_id="cast_lead",
                name="Kaelin",
                states=[
                    EntityState(
                        state_id="state_base",
                        reference_artifact_ids=["cast/composites/lead_base.png"],
                    ),
                    EntityState(state_id="state_wet", reference_artifact_ids=[wet]),
                ],
            )
        ],
        locations=[
            LocationNode(
                location_id="loc_bridge",
                name="Last Living Bridge",
                states=[
                    EntityState(
                        state_id="state_dusk",
                        reference_artifact_ids=["locations/primary/bridge.png"],
                    )
                ],
            )
        ],
        props=[
            PropNode(
                prop_id="prop_scanner",
                name="Neural scanner",
                states=[
                    EntityState(
                        state_id="state_active",
                        reference_artifact_ids=["props/generated/scanner.png"],
                    )
                ],
            )
        ],
    )


def _write_media(project_dir: Path, rels: list[str]) -> None:
    for rel in rels:
        target = project_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x89PNG\r\n\x1a\n" + rel.encode())


def test_every_kind_of_reference_lands_in_its_own_folder() -> None:
    entries = entity_reference_entries(_graph_with_references())

    folders = {entry.entry_name.split("/", 1)[0] for entry in entries}
    assert folders == {"cast", "locations", "props"}
    # The state variant is its own entry, not folded into the base portrait.
    assert any("lead_wet" in (entry.source_rel or "") for entry in entries)


def test_the_same_artifact_is_not_shipped_twice() -> None:
    # A state that was never re-rendered points at the base portrait.
    entries = entity_reference_entries(_graph_with_references(shared_state_artifact=True))
    sources = [entry.source_rel for entry in entries]

    assert len(sources) == len(set(sources))


def test_the_archive_carries_the_media_and_an_index(tmp_path: Path) -> None:
    graph = _graph_with_references()
    rels = [
        "cast/composites/lead_base.png",
        "cast/composites/lead_wet.png",
        "locations/primary/bridge.png",
        "props/generated/scanner.png",
    ]
    _write_media(tmp_path, rels)

    target = tmp_path / "out" / "entities.zip"
    result = build_entity_references_zip(tmp_path, target, graph=graph)

    assert target.is_file()
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        assert "entity_index.json" in names
        index = json.loads(archive.read("entity_index.json"))
    assert index["imageCount"] == result.written
    assert result.written == len(rels)
    assert {row["kind"] for row in index["entities"]} == {"cast", "locations", "props"}


def test_a_sublocation_does_not_take_the_whole_export_down() -> None:
    """SubLocationNode has no `states` — only `camera_views`.

    Walking locations and sublocations as one list raised AttributeError on any
    project that had a sublocation, which is most of them, and the route
    answered 500 (live 2026-08-05, caught by actually pulling the download).
    """
    graph = _graph_with_references()
    graph.sublocations.append(
        SubLocationNode(
            location_id="subloc_hull",
            parent_location_id="loc_bridge",
            name="Hull exterior",
            camera_views=[
                _camera_view("view_hull_wide", "subloc_hull", "wide", "locations/views/hull_wide.png")
            ],
        )
    )

    entries = entity_reference_entries(graph)

    assert any("hull_wide" in (entry.source_rel or "") for entry in entries)


def test_a_location_view_is_exported_alongside_its_states() -> None:
    graph = _graph_with_references()
    graph.locations[0].camera_views = [
        _camera_view("view_bridge_north", "loc_bridge", "north", "locations/views/bridge_north.png")
    ]

    sources = {entry.source_rel for entry in entity_reference_entries(graph)}

    assert "locations/primary/bridge.png" in sources
    assert "locations/views/bridge_north.png" in sources


def test_a_project_with_no_rendered_references_says_so(tmp_path: Path) -> None:
    # Strict: an empty archive on disk reads as a deliverable that exists.
    bare = NarrativeGraphV5(project=ProjectNode(project_id="proj_1", title="Trace", scope="film"))
    with pytest.raises(ExportArchiveError):
        build_entity_references_zip(tmp_path, tmp_path / "out.zip", graph=bare)
