from types import SimpleNamespace

from pipeline.phase3_media_snapshot import (
    _entity_visual_signature,
    apply_graph_media_snapshot,
    graph_media_snapshot,
)


def test_graph_media_snapshot_captures_entity_and_variant_media_fields():
    graph = SimpleNamespace(
        cast={
            "cast_mei": SimpleNamespace(
                composite_path="media/cast/mei.png",
                composite_status="ready",
                storage_object_path="cast/mei.png",
                storage_bucket="assets",
                state_variants={
                    "default": SimpleNamespace(
                        image_path="media/cast/mei_default.png",
                        media_path="media/cast/mei_default_media.png",
                        storage_object_path="cast/mei_default.png",
                        storage_bucket="assets",
                    )
                },
                age_variants={
                    "child_8": SimpleNamespace(
                        image_path="media/cast/mei_child.png",
                        media_path="media/cast/mei_child_media.png",
                        states={
                            "school_uniform": SimpleNamespace(
                                image_path="media/cast/mei_school.png",
                                media_path="media/cast/mei_school_media.png",
                                storage_object_path="cast/mei_school.png",
                                storage_bucket="assets",
                            )
                        },
                    )
                },
            )
        },
        locations={
            "loc_shop": SimpleNamespace(
                primary_image_path="media/locations/shop.png",
                image_status="ready",
                storage_object_path="locations/shop.png",
                storage_bucket="assets",
                media_path="media/locations/shop_media.png",
            )
        },
        sublocations={
            "loc_shop_counter": SimpleNamespace(
                primary_image_path="media/locations/shop_counter.png",
                image_status="ready",
                storage_object_path="locations/shop_counter.png",
                storage_bucket="assets",
                media_path="media/locations/shop_counter_media.png",
            )
        },
        props={
            "prop_flower": SimpleNamespace(
                image_path="media/props/flower.png",
                image_status="ready",
                storage_object_path="props/flower.png",
                storage_bucket="assets",
                state_variants={
                    "held": SimpleNamespace(
                        image_path="media/props/flower_held.png",
                        media_path="media/props/flower_held_media.png",
                        storage_object_path="props/flower_held.png",
                        storage_bucket="assets",
                    )
                },
            )
        },
    )

    snapshot = graph_media_snapshot(graph)

    assert snapshot["cast"]["cast_mei"]["composite_path"] == "media/cast/mei.png"
    assert snapshot["cast"]["cast_mei"]["state_variants"]["default"]["media_path"] == (
        "media/cast/mei_default_media.png"
    )
    assert snapshot["cast"]["cast_mei"]["age_variants"]["child_8"]["media_path"] == (
        "media/cast/mei_child_media.png"
    )
    assert snapshot["cast"]["cast_mei"]["age_variants"]["child_8"]["states"]["school_uniform"]["media_path"] == (
        "media/cast/mei_school_media.png"
    )
    assert snapshot["locations"]["loc_shop"]["primary_image_path"] == "media/locations/shop.png"
    # Sublocations live in their own namespace: a sublocation sharing an id
    # with a root location must never silently overwrite it.
    assert "loc_shop_counter" not in snapshot["locations"]
    assert snapshot["sublocations"]["loc_shop_counter"]["media_path"] == (
        "media/locations/shop_counter_media.png"
    )
    assert snapshot["props"]["prop_flower"]["state_variants"]["held"]["image_path"] == (
        "media/props/flower_held.png"
    )


def test_apply_graph_media_snapshot_restores_present_non_empty_fields_only():
    graph = SimpleNamespace(
        cast={
            "cast_mei": SimpleNamespace(
                composite_path="",
                composite_status="pending",
                storage_object_path="",
                storage_bucket="",
                state_variants={
                    "default": SimpleNamespace(
                        image_path="",
                        media_path="",
                        storage_object_path="",
                        storage_bucket="",
                    )
                },
                age_variants={
                    "child_8": SimpleNamespace(
                        image_path="",
                        media_path="",
                        states={
                            "school_uniform": SimpleNamespace(
                                image_path="",
                                media_path="",
                                storage_object_path="",
                                storage_bucket="",
                            )
                        },
                    )
                },
            )
        },
        locations={
            "loc_shop": SimpleNamespace(
                primary_image_path="",
                image_status="pending",
                storage_object_path="",
                storage_bucket="",
                media_path="",
            )
        },
        sublocations={
            "loc_shop_counter": SimpleNamespace(
                primary_image_path="",
                image_status="pending",
                storage_object_path="",
                storage_bucket="",
                media_path="",
            )
        },
        props={
            "prop_flower": SimpleNamespace(
                image_path="",
                image_status="pending",
                storage_object_path="",
                storage_bucket="",
                state_variants={},
            )
        },
    )
    snapshot = {
        "cast": {
            "cast_mei": {
                "composite_path": "media/cast/mei.png",
                "composite_status": "ready",
                "storage_object_path": "",
                "storage_bucket": "assets",
                "state_variants": {
                    "default": {
                        "image_path": "media/cast/mei_default.png",
                        "media_path": "",
                        "storage_object_path": "cast/mei_default.png",
                        "storage_bucket": "assets",
                    },
                    "missing": {"image_path": "ignored.png"},
                },
                "age_variants": {
                    "child_8": {
                        "image_path": "media/cast/mei_child.png",
                        "media_path": "media/cast/mei_child_media.png",
                        "states": {
                            "school_uniform": {
                                "image_path": "media/cast/mei_school.png",
                                "media_path": "media/cast/mei_school_media.png",
                                "storage_object_path": "cast/mei_school.png",
                                "storage_bucket": "assets",
                            },
                            "missing": {"image_path": "ignored.png"},
                        },
                    },
                    "missing_age": {"media_path": "ignored.png"},
                },
            },
            "missing_cast": {"composite_path": "ignored.png"},
        },
        "locations": {
            "loc_shop": {
                "primary_image_path": "media/locations/shop.png",
                "image_status": "ready",
                "storage_object_path": "locations/shop.png",
                "storage_bucket": "assets",
                "media_path": "media/locations/shop_media.png",
            },
            "loc_shop_counter": {
                "primary_image_path": "media/locations/shop_counter.png",
                "image_status": "ready",
                "storage_object_path": "locations/shop_counter.png",
                "storage_bucket": "assets",
                "media_path": "media/locations/shop_counter_media.png",
            },
        },
        "props": {
            "prop_flower": {
                "image_path": "media/props/flower.png",
                "image_status": "ready",
                "storage_object_path": "props/flower.png",
                "storage_bucket": "assets",
                "state_variants": {"missing": {"image_path": "ignored.png"}},
            }
        },
    }

    applied = apply_graph_media_snapshot(graph, snapshot)

    assert applied == 26
    assert graph.cast["cast_mei"].composite_path == "media/cast/mei.png"
    assert graph.cast["cast_mei"].storage_object_path == ""
    assert graph.cast["cast_mei"].state_variants["default"].image_path == "media/cast/mei_default.png"
    assert graph.cast["cast_mei"].state_variants["default"].media_path == ""
    assert graph.cast["cast_mei"].age_variants["child_8"].media_path == "media/cast/mei_child_media.png"
    assert graph.cast["cast_mei"].age_variants["child_8"].states["school_uniform"].media_path == (
        "media/cast/mei_school_media.png"
    )
    assert graph.locations["loc_shop"].primary_image_path == "media/locations/shop.png"
    assert graph.sublocations["loc_shop_counter"].primary_image_path == "media/locations/shop_counter.png"
    assert graph.props["prop_flower"].image_path == "media/props/flower.png"


def _location_node(**overrides):
    base = dict(
        primary_image_path="",
        image_status="pending",
        storage_object_path="",
        storage_bucket="",
        media_path="",
        summary="",
        description="",
        appearance="",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_snapshot_separates_shared_location_and_sublocation_ids():
    graph = SimpleNamespace(
        cast={},
        locations={"loc_shared": _location_node(primary_image_path="media/root.png", image_status="ready")},
        sublocations={"loc_shared": _location_node(primary_image_path="media/sub.png", image_status="ready")},
        props={},
    )

    snapshot = graph_media_snapshot(graph)

    assert snapshot["locations"]["loc_shared"]["primary_image_path"] == "media/root.png"
    assert snapshot["sublocations"]["loc_shared"]["primary_image_path"] == "media/sub.png"

    rebuilt = SimpleNamespace(
        cast={},
        locations={"loc_shared": _location_node()},
        sublocations={"loc_shared": _location_node()},
        props={},
    )
    apply_graph_media_snapshot(rebuilt, snapshot)
    assert rebuilt.locations["loc_shared"].primary_image_path == "media/root.png"
    assert rebuilt.sublocations["loc_shared"].primary_image_path == "media/sub.png"


def test_apply_skips_media_when_visual_description_changed():
    original = _location_node(
        primary_image_path="media/locations/shop.png",
        image_status="ready",
        description="a flower-lined shop interior",
    )
    graph = SimpleNamespace(cast={}, locations={"loc_shop": original}, sublocations={}, props={})
    snapshot = graph_media_snapshot(graph)
    assert snapshot["locations"]["loc_shop"]["visual_signature"] == _entity_visual_signature(original)

    changed = _location_node(description="a burned-out shop with shattered windows")
    rebuilt = SimpleNamespace(cast={}, locations={"loc_shop": changed}, sublocations={}, props={})

    applied = apply_graph_media_snapshot(rebuilt, snapshot)

    assert applied == 0
    assert rebuilt.locations["loc_shop"].primary_image_path == ""
    assert rebuilt.locations["loc_shop"].image_status == "pending"


def test_apply_reapplies_media_when_visual_description_unchanged():
    original = _location_node(
        primary_image_path="media/locations/shop.png",
        image_status="ready",
        description="a flower-lined shop interior",
    )
    graph = SimpleNamespace(cast={}, locations={"loc_shop": original}, sublocations={}, props={})
    snapshot = graph_media_snapshot(graph)

    rebuilt_node = _location_node(description="a flower-lined shop interior")
    rebuilt = SimpleNamespace(cast={}, locations={"loc_shop": rebuilt_node}, sublocations={}, props={})

    applied = apply_graph_media_snapshot(rebuilt, snapshot)

    assert applied == 2
    assert rebuilt.locations["loc_shop"].primary_image_path == "media/locations/shop.png"
    assert rebuilt.locations["loc_shop"].image_status == "ready"


def test_apply_old_format_snapshot_without_signature_is_tolerated():
    snapshot = {
        "locations": {
            "loc_shop": {"primary_image_path": "media/locations/shop.png", "image_status": "ready"},
            # Old snapshots merged sublocations into the locations map.
            "loc_shop_counter": {"primary_image_path": "media/locations/counter.png"},
        }
    }
    rebuilt = SimpleNamespace(
        cast={},
        locations={"loc_shop": _location_node(description="description changed since snapshot")},
        sublocations={"loc_shop_counter": _location_node()},
        props={},
    )

    applied = apply_graph_media_snapshot(rebuilt, snapshot)

    assert applied == 3
    assert rebuilt.locations["loc_shop"].primary_image_path == "media/locations/shop.png"
    assert rebuilt.sublocations["loc_shop_counter"].primary_image_path == "media/locations/counter.png"
