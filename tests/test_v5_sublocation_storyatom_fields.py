"""Regression coverage for Story Atom's enriched v5 sub-location payload."""

from pipeline.graph.v5.models import (
    LocationSpatialSpec,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    SubLocationNode,
)


def test_v5_sublocation_accepts_storyatom_space_kind_and_spatial_fields() -> None:
    graph = NarrativeGraphV5(
        project=ProjectNode(project_id="sublocation-test"),
        locations=[LocationNode(location_id="loc_1", name="Mall")],
        sublocations=[
            SubLocationNode(
                location_id="subloc_1",
                parent_location_id="loc_1",
                name="Front terrace",
                space_kind="exterior",
                spatial=LocationSpatialSpec(
                    size="medium",
                    structures=[{"kind": "terrace"}],
                    navigable_areas=["walkway"],
                    build_source="story_atom",
                ),
            )
        ]
    )

    reloaded = NarrativeGraphV5.model_validate_json(graph.model_dump_json())
    sublocation = reloaded.sublocations[0]
    assert sublocation.space_kind == "exterior"
    assert sublocation.spatial.build_source == "story_atom"
    assert sublocation.spatial.structures == [{"kind": "terrace"}]


def test_v5_sublocation_space_kind_coerces_instead_of_hard_failing() -> None:
    """A checkpoint sublocation with a non-canonical space_kind must not strand
    the whole graph load (was: `sublocations.N.space_kind` hard-fail on resume)."""
    payload = {
        "project": {"project_id": "sublocation-coerce"},
        "locations": [{"location_id": "loc_1", "name": "Mall"}],
        "sublocations": [
            {"location_id": "subloc_indoor", "parent_location_id": "loc_1", "space_kind": "Indoor"},
            {"location_id": "subloc_outside", "parent_location_id": "loc_1", "space_kind": "OUTSIDE"},
            {"location_id": "subloc_unknown", "parent_location_id": "loc_1", "space_kind": "mixed"},
            {"location_id": "subloc_interior", "parent_location_id": "loc_1", "space_kind": " interior "},
        ],
    }

    graph = NarrativeGraphV5.model_validate(payload)

    kinds = {sub.location_id: sub.space_kind for sub in graph.sublocations}
    assert kinds == {
        "subloc_indoor": "interior",
        "subloc_outside": "exterior",
        "subloc_unknown": "",
        "subloc_interior": "interior",
    }
