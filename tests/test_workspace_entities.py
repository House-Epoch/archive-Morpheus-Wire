from __future__ import annotations

import json

from web import workspace_api, workspace_entities


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"media")


def _write_graph(project_dir, graph):
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps(graph), encoding="utf-8")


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


def test_entity_builders_surface_age_prop_state_and_sublocation_media(tmp_path):
    graph = {
        "cast": {
            "cast_nova": {
                "display_name": "Nova Vale",
                "composite_path": "cast/composites/cast_nova_ref.png",
                "age_variants": {
                    "child_8": {
                        "tag": "child_8",
                        "media_path": "cast/composites/cast_nova_child_8_ref.png",
                        "states": {
                            "school_uniform": {
                                "description": "Blue school uniform with muddy knees.",
                                "media_path": "cast/variants/cast_nova_child_8_school_uniform.png",
                            }
                        },
                    }
                },
            }
        },
        "locations": {
            "loc_mall": {
                "name": "Mall",
                "primary_image_path": "locations/primary/loc_mall.png",
            }
        },
        "sublocations": {
            "loc_mall_arcade": {
                "name": "Arcade",
                "parent_location_id": "loc_mall",
                "description": "Neon arcade bay.",
                "media_path": "locations/primary/loc_mall_arcade.png",
            }
        },
        "props": {
            "prop_pager": {
                "name": "Pager",
                "image_path": "props/generated/prop_pager.png",
                "state_variants": {
                    "lit": {
                        "description": "Green screen lit.",
                        "media_path": "props/variants/prop_pager_lit.png",
                    }
                },
            }
        },
    }
    _write_graph(tmp_path, graph)

    manifest = {
        "cast": [{"castId": "cast_nova", "name": "Nova"}],
        "locations": [{"locationId": "loc_mall", "name": "Mall"}],
        "props": [{"propId": "prop_pager", "name": "Pager"}],
    }

    entities = workspace_entities._build_entities(tmp_path, manifest)
    by_id = {item["id"]: item for item in entities}

    age_state = by_id["cast_nova:child_8:school_uniform"]
    assert age_state["type"] == "cast_variant"
    assert age_state["parentId"] == "cast_nova"
    assert age_state["tag"] == "child_8:school_uniform"
    assert age_state["metadata"]["age_tag"] == "child_8"
    assert by_id["cast_nova"]["stateVariants"][0]["tag"] == "child_8:school_uniform"
    assert by_id["cast_nova"]["stateVariants"][0]["imageUrl"].endswith(
        "/cast/variants/cast_nova_child_8_school_uniform.png"
    )

    prop_variants = by_id["prop_pager"]["stateVariants"]
    assert prop_variants[0]["tag"] == "lit"
    assert prop_variants[0]["imageUrl"].endswith("/props/variants/prop_pager_lit.png")

    sublocation = by_id["loc_mall_arcade"]
    assert sublocation["type"] == "location"
    assert sublocation["parentId"] == "loc_mall"
    assert sublocation["metadata"]["is_sublocation"] is True
    assert sublocation["imageUrl"].endswith("/locations/primary/loc_mall_arcade.png")


def test_build_entities_merges_manifest_and_graph_records(tmp_path):
    _touch(tmp_path / "cast/composites/cast_nova_ref.png")
    graph = {
        "cast": {
            "cast_nova": {
                "display_name": "Nova Vale",
                "description": "Graph description",
                "story_summary": "Graph story summary.",
                "composite_path": "cast/composites/cast_nova_ref.png",
                "state_variants": {
                    "wet": {"description": "Rain-soaked coat.", "media_path": "cast/variants/cast_nova_wet.png"}
                },
            }
        },
        "locations": {
            "loc_rooftop": {
                "name": "Rooftop",
                "storage_object_path": "storage/locations/loc_rooftop.png",
            }
        },
        "props": {
            "prop_signal": {
                "name": "Signal Pager",
                "image_path": "props/generated/prop_signal.png",
                "storage_object_path": "storage/props/prop_signal.png",
            }
        },
    }
    _write_graph(tmp_path, graph)
    manifest = {
        "cast": [{"castId": "cast_nova", "name": "Manifest Nova", "compositePath": "cast/composites/cast_nova_ref.png"}],
        "locations": [
            {"locationId": "loc_rooftop", "name": "Manifest Rooftop", "primaryImagePath": "locations/primary/loc_rooftop.png"}
        ],
        "props": [],
    }

    entities = workspace_entities._build_entities(tmp_path, manifest)
    by_id = {item["id"]: item for item in entities}

    assert by_id["cast_nova"]["name"] == "Nova Vale"
    assert by_id["cast_nova"]["status"] == "complete"
    assert by_id["cast_nova"]["storySummary"] == "Graph story summary."
    assert by_id["cast_nova:wet"]["type"] == "cast_variant"
    assert by_id["cast_nova:wet"]["status"] == "ready"
    assert by_id["loc_rooftop"]["name"] == "Rooftop"
    assert by_id["loc_rooftop"]["status"] == "complete"
    assert by_id["prop_signal"]["type"] == "prop"
    assert by_id["prop_signal"]["status"] == "complete"


def test_location_entity_surfaces_versioned_spectrum_bundle(tmp_path):
    location_id = "loc_spectrum_lab"
    primary_rel = f"locations/primary/{location_id}.png"
    rough_rel = f"locations/rough_location_{location_id}_grid.png"
    keys = [
        f"{scale}_{height}"
        for height in ("high", "eye", "low")
        for scale in ("wide", "mid", "close")
    ]
    _touch(tmp_path / primary_rel)
    _touch(tmp_path / rough_rel)
    variants = {}
    for key in keys:
        rel = f"locations/variants/{location_id}_{key}.png"
        _touch(tmp_path / rel)
        variants[key] = {"media_path": rel, "state_tag": key}
    provenance = tmp_path / f"locations/variants/{location_id}.grid.json"
    provenance.write_text(
        json.dumps(
            {
                "location_id": location_id,
                "grid_mode": "shot_spectrum_3x3",
                "cut_at": "2026-07-10T00:00:00+00:00",
                "cells": keys,
            }
        ),
        encoding="utf-8",
    )
    _write_graph(
        tmp_path,
        {
            "locations": {
                location_id: {
                    "name": "Spectrum Lab",
                    "primary_image_path": primary_rel,
                    "direction_variants": variants,
                }
            }
        },
    )

    entities = workspace_entities._build_entities(
        tmp_path,
        {
            "locations": [
                {
                    "locationId": location_id,
                    "name": "Spectrum Lab",
                    "primaryImagePath": primary_rel,
                }
            ]
        },
    )
    location = next(item for item in entities if item["id"] == location_id)
    artifact = location["locationGrid"]

    assert artifact["contractVersion"] == "1.1"
    assert artifact["mode"] == "shot_spectrum_3x3"
    assert artifact["status"] == "ready"
    assert (artifact["columns"], artifact["rows"]) == (3, 3)
    assert [cell["key"] for cell in artifact["cells"]] == keys
    assert artifact["buildUp"]["available"] is True
    assert artifact["provenance"]["available"] is True
    assert "spatialPrevisEnabled" in artifact
    assert "exterior" in artifact["grids"]
    assert "interior" in artifact["grids"]
    assert artifact["grids"]["exterior"]["kind"] == "exterior"
    assert artifact["grids"]["interior"]["kind"] == "interior"
    assert location["directionalCells"] == []


def test_location_grid_available_after_cloud_sync_unlinks_local_files(tmp_path):
    """Ensemble (v5) projects: the worker unlinks local media after syncing to
    Storage, so grid availability must follow the graph-declared render
    pointers (which v5 only backfills post-render), not local disk presence."""
    location_id = "loc_lighthouse_interior"
    grid_rel = f"locations/{location_id}_grid.png"
    keys = [
        f"{scale}_{height}"
        for height in ("high", "eye", "low")
        for scale in ("wide", "mid", "close")
    ]
    # Shape mirrors project_graph_v5_for_workspace's location_item output.
    variants = {key: {"media_path": f"variants/{location_id}_{key}.png"} for key in keys}
    _write_graph(
        tmp_path,
        {
            "locations": {
                location_id: {
                    "name": "Lighthouse Interior",
                    "primary_image_path": grid_rel,
                    "image_status": "complete",
                    "storage_object_path": grid_rel,
                    "direction_variants": variants,
                }
            }
        },
    )
    # No local media files exist at all — everything lives in Storage.

    entities = workspace_entities._build_entities(tmp_path, {"locations": []})
    location = next(item for item in entities if item["id"] == location_id)
    artifact = location["locationGrid"]

    assert location["status"] == "complete"
    assert artifact["mode"] == "shot_spectrum_3x3"
    assert artifact["status"] == "ready"
    assert artifact["primary"]["available"] is True
    # No rough/build-up was declared or present — spatial card stays pending.
    assert artifact["buildUp"]["available"] is False
    # Legacy single ``*_grid.png`` maps into the interior tour slot.
    assert artifact["grids"]["interior"]["available"] is True
    assert artifact["grids"]["interior"]["relPath"] == grid_rel
    assert artifact["grids"]["exterior"]["available"] is False
    assert all(cell["available"] for cell in artifact["cells"])
    assert [cell["key"] for cell in artifact["cells"]] == keys


def test_location_entity_surfaces_dual_exterior_interior_grids(tmp_path):
    location_id = "loc_dual_house"
    base_rel = f"locations/primary/{location_id}.png"
    exterior_rel = f"locations/{location_id}_exterior_grid.png"
    interior_rel = f"locations/{location_id}_interior_grid.png"
    _touch(tmp_path / base_rel)
    _touch(tmp_path / exterior_rel)
    _touch(tmp_path / interior_rel)
    _write_graph(
        tmp_path,
        {
            "locations": {
                location_id: {
                    "name": "Dual House",
                    "primary_image_path": base_rel,
                }
            }
        },
    )

    entities = workspace_entities._build_entities(
        tmp_path,
        {
            "locations": [
                {
                    "locationId": location_id,
                    "name": "Dual House",
                    "primaryImagePath": base_rel,
                }
            ]
        },
    )
    location = next(item for item in entities if item["id"] == location_id)
    artifact = location["locationGrid"]

    assert artifact["grids"]["exterior"]["available"] is True
    assert artifact["grids"]["exterior"]["relPath"] == exterior_rel
    assert artifact["grids"]["interior"]["available"] is True
    assert artifact["grids"]["interior"]["relPath"] == interior_rel
    # Prefer an available photo-grid composite on the legacy primary slot.
    assert artifact["primary"]["available"] is True
    assert artifact["primary"]["relPath"] in {exterior_rel, interior_rel}


def test_graph_empty_location_grid_hides_stale_root_grid_files(tmp_path):
    location_id = "loc_stale_root"
    base_rel = f"locations/primary/{location_id}.png"
    stale_rel = f"locations/{location_id}_interior_grid.png"
    _touch(tmp_path / base_rel)
    _touch(tmp_path / stale_rel)
    _write_graph(
        tmp_path,
        {
            "locations": {
                location_id: {
                    "name": "Stale Root",
                    "primary_image_path": base_rel,
                    "spatial": {"grid_artifact_ids": []},
                }
            }
        },
    )

    entities = workspace_entities._build_entities(tmp_path, {"locations": []})
    artifact = next(item for item in entities if item["id"] == location_id)["locationGrid"]

    assert artifact["primary"]["relPath"] == base_rel
    assert artifact["grids"]["interior"]["available"] is False
    assert artifact["grids"]["exterior"]["available"] is False
    assert not any(cell["available"] for cell in artifact["cells"])


def test_empty_grid_artifact_ids_still_recover_single_tour_and_cells(tmp_path):
    """Stamp-loss leaves grid_artifact_ids=[] while tour PNGs exist on disk."""
    location_id = "subloc_dome_control"
    tour_rel = f"locations/{location_id}_grid.png"
    cell_rel = f"locations/variants/{location_id}_northwest.png"
    _touch(tmp_path / tour_rel)
    _touch(tmp_path / cell_rel)
    (tmp_path / "locations" / "variants").mkdir(parents=True, exist_ok=True)
    (tmp_path / "locations" / "variants" / f"{location_id}.grid.json").write_text(
        json.dumps(
            {
                "location_id": location_id,
                "grid_primary": f"{location_id}_grid.png",
                "grid_mode": "spatial_tour_2x3",
                "cells": [f"{location_id}_northwest.png"],
            }
        ),
        encoding="utf-8",
    )
    _write_graph(
        tmp_path,
        {
            "locations": {
                "loc_parent": {"name": "Parent", "spatial": {"grid_artifact_ids": []}},
            },
            "sublocations": {
                location_id: {
                    "name": "Dome Control",
                    "parent_location_id": "loc_parent",
                    "spatial": {"grid_artifact_ids": []},
                }
            },
        },
    )

    entities = workspace_entities._build_entities(tmp_path, {"locations": []})
    artifact = next(item for item in entities if item["id"] == location_id)["locationGrid"]

    assert artifact["grids"]["interior"]["available"] is True
    assert artifact["grids"]["interior"]["relPath"] == tour_rel
    assert artifact["grids"]["exterior"]["available"] is False
    nw = next(cell for cell in artifact["cells"] if cell["key"] == "northwest")
    assert nw["available"] is True
    assert cell_rel in nw["relPath"] or nw["relPath"].endswith("northwest.png")


def test_location_grid_reads_production_state_degree_crops(tmp_path):
    location_id = "loc_loft_studio"
    still = f"locations/primary/{location_id}.png"
    tour = f"locations/{location_id}_interior_grid.png"
    crop = f"locations/variants/{location_id}_rad_000.png"
    _write_graph(tmp_path, {"locations": {location_id: {"name": "Loft"}}})
    state_path = tmp_path / "graph" / "production_state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": "morpheus.production_state/v1",
                "artifacts": {
                    location_id: {
                        "image_artifact_id": still,
                        "kind": "location",
                        "status": "complete",
                        "grid_artifact_ids": [tour],
                        "direction_variants": {"rad_000": {"media_path": crop}},
                        "storage_objects": {
                            still: {"storage_bucket": "project-assets", "storage_object_path": still},
                            tour: {"storage_bucket": "project-assets", "storage_object_path": tour},
                            crop: {"storage_bucket": "project-assets", "storage_object_path": crop},
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    location = next(
        item
        for item in workspace_entities._build_entities(tmp_path, {"locations": []})
        if item["id"] == location_id
    )
    artifact = location["locationGrid"]
    assert artifact["grids"]["interior"]["available"] is True
    assert artifact["grids"]["interior"]["relPath"] == tour
    rad = next(cell for cell in artifact["cells"] if cell["key"] == "rad_000")
    assert rad["available"] is True
    assert crop in rad["relPath"]


def test_location_grid_reads_cells_stamped_on_their_own_package_rows(tmp_path):
    """The package lane never stamps cells onto the location's own row.

    Every view is its own artifact (``pkg_loc_x_orb_000``), and the location
    row carries only the base plate and the contact sheet. Reading just that
    row found no cells, so the grid fell back to compass keys and probed
    ``locations/variants/{id}_north.png`` -- a name nothing writes. The live
    Sinatra film rendered all six views per location and the Studio still
    showed six "pending" tiles.
    """
    location_id = "loc_united_western_recorders"
    still = f"locations/primary/{location_id}.png"
    tour = f"locations/{location_id}_exterior_grid.png"
    bearings = ["000", "060", "120", "180", "240", "300"]
    crops = {b: f"locations/variants/{location_id}_orb_{b}.png" for b in bearings}
    _write_graph(tmp_path, {"locations": {location_id: {"name": "United Western"}}})

    def _object(rel):
        return {rel: {"storage_bucket": "project-assets", "storage_object_path": rel}}

    artifacts = {
        location_id: {
            "package_kind": "location_base",
            "status": "complete",
            "image_artifact_id": still,
            "storage_objects": {**_object(still), **_object(tour)},
        }
    }
    for bearing, crop in crops.items():
        artifacts[f"pkg_{location_id}_orb_{bearing}"] = {
            "package_kind": "location_variant",
            "status": "complete",
            "storage_objects": _object(crop),
        }
    # A different location also stamps an ``orb_000``; scoping by the bare
    # alias key would let one location's cell answer for another's.
    artifacts["pkg_loc_martonis_orb_000"] = {
        "package_kind": "location_variant",
        "status": "complete",
        "storage_objects": _object("locations/variants/loc_martonis_orb_000.png"),
    }
    state_path = tmp_path / "graph" / "production_state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps({"schema": "morpheus.production_state/v1", "artifacts": artifacts}),
        encoding="utf-8",
    )

    location = next(
        item
        for item in workspace_entities._build_entities(tmp_path, {"locations": []})
        if item["id"] == location_id
    )
    artifact = location["locationGrid"]
    keys = [cell["key"] for cell in artifact["cells"]]
    assert keys == [f"orb_{b}" for b in bearings], keys
    assert all(cell["available"] for cell in artifact["cells"])
    for cell in artifact["cells"]:
        assert crops[cell["key"].removeprefix("orb_")] in cell["relPath"]
    # Nothing from the neighbouring location may leak into this grid.
    assert not any("martonis" in cell["relPath"] for cell in artifact["cells"])


def test_location_grid_reads_storage_objects_when_views_were_not_declared(tmp_path):
    """Live runs often have crops only in storage_objects, not direction_variants."""
    location_id = "loc_loft_studio"
    still = f"locations/primary/{location_id}.png"
    tour = f"locations/{location_id}_interior_grid.png"
    crop = f"locations/variants/{location_id}_rad_000.png"
    _write_graph(tmp_path, {"locations": {location_id: {"name": "Loft"}}})
    state_path = tmp_path / "graph" / "production_state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": "morpheus.production_state/v1",
                "artifacts": {
                    location_id: {
                        "image_artifact_id": still,
                        "kind": "location",
                        "status": "complete",
                        "storage_objects": {
                            still: {"storage_bucket": "project-assets", "storage_object_path": still},
                            tour: {"storage_bucket": "project-assets", "storage_object_path": tour},
                            crop: {"storage_bucket": "project-assets", "storage_object_path": crop},
                            f"locations/variants/{location_id}_rad_060.png": {
                                "storage_object_path": f"locations/variants/{location_id}_rad_060.png"
                            },
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    artifact = next(
        item
        for item in workspace_entities._build_entities(tmp_path, {"locations": []})
        if item["id"] == location_id
    )["locationGrid"]
    assert artifact["grids"]["interior"]["available"] is True
    assert artifact["grids"]["interior"]["relPath"] == tour
    keys = [cell["key"] for cell in artifact["cells"]]
    assert "rad_000" in keys
    assert "northwest" not in keys
    rad = next(cell for cell in artifact["cells"] if cell["key"] == "rad_000")
    assert rad["available"] is True
    assert crop in rad["relPath"]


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
