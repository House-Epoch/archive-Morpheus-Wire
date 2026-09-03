from __future__ import annotations

from pathlib import Path

from pipeline.export_archives import (
    entity_reference_entries,
    frame_image_entries,
    video_clip_entries,
)
from pipeline.storyatom.graph_handle import open_story_atom_graph
from tests.support.storyatom_project import make_project


def test_export_walkers_include_only_durable_partial_renders(tmp_path: Path) -> None:
    project = make_project(
        tmp_path,
        frames=2,
        rendered={
            "frame_0001",
            "video_frame_0001",
            "age_ada_adult",
            "state_ada_ready",
            "loc_workshop",
            "mode_key_held",
        },
    )
    graph = open_story_atom_graph(project)

    assert [entry.row["frameId"] for entry in frame_image_entries(graph)] == [
        "frame_0001"
    ]
    assert [entry.row["clipId"] for entry in video_clip_entries(graph)] == [
        "video_frame_0001"
    ]
    references = entity_reference_entries(graph)
    assert {entry.source_rel for entry in references} == {
        "cast/composites/cast_ada_age_ada_adult_ref.png",
        "cast/variants/cast_ada_age_ada_adult_state_ada_ready.png",
        "locations/primary/loc_workshop.png",
        "props/variants/prop_key_mode_key_held.png",
    }


def test_comic_builder_authors_pages_and_panels(tmp_path: Path) -> None:
    graph = open_story_atom_graph(make_project(tmp_path, scope="comic", frames=0, pages=2))

    assert [row["cid"] for row in graph.pages()] == ["page_0001", "page_0002"]
    assert [picture.cid for picture in graph.panels()] == ["panel_0001", "panel_0002"]
    assert [picture.fields["page_id"] for picture in graph.panels()] == [
        "page_0001",
        "page_0002",
    ]


def test_comic_builder_uses_explicit_page_count_without_dangling_panels(
    tmp_path: Path,
) -> None:
    graph = open_story_atom_graph(make_project(tmp_path, scope="comic", pages=1))

    assert [row["cid"] for row in graph.pages()] == ["page_0001"]
    assert [picture.cid for picture in graph.panels()] == ["panel_0001"]
