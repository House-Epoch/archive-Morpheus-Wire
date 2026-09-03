from __future__ import annotations

import json

from web import workspace_api, workspace_entities


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"media")


def test_workspace_api_reexports_entity_helpers_for_compatibility():
    helper_names = [
        "_build_cast_state_variants",
        "_build_cast_variant_entities",
        "_build_entities",
        "_build_prop_state_variants",
        "_completed_reference_entity_count",
        "_entity_story_summary",
        "_expected_reference_entity_count",
        "_graph_entity_records",
    ]

    for helper_name in helper_names:
        assert getattr(workspace_api, helper_name) is getattr(workspace_entities, helper_name)


def test_graph_entity_records_and_story_summary():
    graph = {
        "cast": {
            "cast_nova": {
                "role": "Lead investigator.",
                "personality": "Careful, precise.",
            }
        }
    }

    assert workspace_entities._graph_entity_records(graph, "cast", "castId") == [
        {
            "castId": "cast_nova",
            "role": "Lead investigator.",
            "personality": "Careful, precise.",
        }
    ]
    assert workspace_entities._entity_story_summary("cast", graph["cast"]["cast_nova"]) == (
        "Lead investigator. Careful, precise."
    )
    assert workspace_entities._entity_story_summary("prop", {"story_summary": "Already summarized."}) == (
        "Already summarized."
    )


def test_reference_entity_counts_accept_local_and_storage_media(tmp_path):
    _touch(tmp_path / "cast/composites/cast_nova_ref.png")
    manifest = {
        "cast": [{"castId": "cast_nova", "compositePath": "cast/composites/cast_nova_ref.png"}],
        "locations": [{"locationId": "loc_rooftop", "primaryImagePath": "locations/primary/loc_rooftop.png"}],
        "props": [{"propId": "prop_signal", "imagePath": "props/generated/prop_signal.png"}],
    }
    graph = {
        "cast": {"cast_nova": {}},
        "locations": {"loc_rooftop": {"storage_object_path": "storage/locations/loc_rooftop.png"}},
        "props": {"prop_signal": {}},
    }

    assert workspace_entities._expected_reference_entity_count(tmp_path, manifest, graph) == 3
    assert workspace_entities._completed_reference_entity_count(tmp_path, manifest, graph) == 2


def test_cast_variant_builders_surface_ready_pending_and_skipped_states(tmp_path):
    graph_item = {
        "composite_path": "cast/composites/cast_nova_ref.png",
        "state_variants": {
            "base": {},
            "wet": {"description": "Rain-soaked coat.", "media_path": "cast/variants/cast_nova_wet.png"},
            "formal": {"description": "Black suit."},
        },
    }

    variants = workspace_entities._build_cast_state_variants(tmp_path, "cast_nova", graph_item)
    assert [item["tag"] for item in variants] == ["formal", "wet"]
    assert {item["tag"]: item["status"] for item in variants} == {"formal": "pending", "wet": "ready"}
    assert variants[1]["imageUrl"] == f"/api/projects/{tmp_path.name}/file/cast/variants/cast_nova_wet.png"

    rows = workspace_entities._build_cast_variant_entities(tmp_path, "cast_nova", "Nova", graph_item)
    assert [item["id"] for item in rows] == ["cast_nova:formal", "cast_nova:wet"]
    assert rows[0]["name"] == "Nova (formal)"
    assert rows[0]["status"] == "pending"
    assert rows[1]["status"] == "ready"

    skipped = workspace_entities._build_cast_state_variants(
        tmp_path,
        "cast_nova",
        {"state_variants": {"formal": {"description": "Black suit."}}},
    )
    assert skipped[0]["status"] == "skipped"


def test_socket_entities_assign_storage_object_crops_to_views(tmp_path):
    from web.workspace_entity_sockets import entities_from_sockets

    location_id = "loc_loft_studio"
    still = f"locations/primary/{location_id}.png"
    tour = f"locations/{location_id}_interior_grid.png"
    crop = f"locations/variants/{location_id}_rad_000.png"
    production = {
        "schema": "morpheus.production_state/v1",
        "artifacts": {
            location_id: {
                "image_artifact_id": still,
                "kind": "location",
                "status": "complete",
                "storage_objects": {
                    still: {"storage_object_path": still},
                    tour: {"storage_object_path": tour},
                    crop: {"storage_object_path": crop},
                },
            }
        },
    }
    surface = {
        "ready": True,
        "values": {
            "entities.cast.items": [],
            "entities.cast.appearance": [],
            "entities.ages.items": [],
            "entities.ages.belongsTo": [],
            "entities.states.items": [],
            "entities.states.labels": [],
            "entities.states.wardrobe": [],
            "entities.extras.items": [],
            "entities.crowds.items": [],
            "entities.locations.items": [{"id": location_id, "name": "Loft", "scale": "room"}],
            "entities.locations.structure": [],
            "entities.sublocations.items": [],
            "entities.props.items": [],
            "entities.props.modes": [],
            "entities.modes.items": [],
        },
    }
    location = next(
        item
        for item in entities_from_sockets(surface, project_dir=tmp_path, production=production)
        if item["id"] == location_id
    )
    artifact = location["locationGrid"]
    assert artifact["grids"]["interior"]["relPath"] == tour
    assert artifact["grids"]["interior"]["available"] is True
    keys = [cell["key"] for cell in artifact["cells"]]
    assert "rad_000" in keys
    assert "northwest" not in keys
    rad = next(cell for cell in artifact["cells"] if cell["key"] == "rad_000")
    assert rad["available"] is True
