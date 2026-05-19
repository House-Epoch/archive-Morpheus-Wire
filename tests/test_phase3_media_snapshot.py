from types import SimpleNamespace

from pipeline.phase3_media_snapshot import apply_graph_media_snapshot, graph_media_snapshot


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
    assert snapshot["locations"]["loc_shop"]["primary_image_path"] == "media/locations/shop.png"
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
            }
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

    assert applied == 15
    assert graph.cast["cast_mei"].composite_path == "media/cast/mei.png"
    assert graph.cast["cast_mei"].storage_object_path == ""
    assert graph.cast["cast_mei"].state_variants["default"].image_path == "media/cast/mei_default.png"
    assert graph.cast["cast_mei"].state_variants["default"].media_path == ""
    assert graph.locations["loc_shop"].primary_image_path == "media/locations/shop.png"
    assert graph.props["prop_flower"].image_path == "media/props/flower.png"
