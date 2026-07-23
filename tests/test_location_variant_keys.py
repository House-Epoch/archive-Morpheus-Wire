"""Cardinal vs coverage dual-read/write helpers."""

from __future__ import annotations

from pipeline.graph.location_variant_keys import (
    classify_location_variant_key,
    dual_read_location_views,
    dual_write_location_variant,
    split_direction_variants,
)
from pipeline.graph.schema import LocationNode, LocationViewVariant
from pipeline.kernel.completed_items import completed_item_entity_key
from pipeline.kernel.workflow_flags import workflow_ledger_mode
from pipeline.graph.v4.models import (
    FrameSpecV4,
    NarrativeGraphV4,
    content_hash_payload,
    stamp_content_hash,
)


def test_classify_cardinal_and_coverage() -> None:
    assert classify_location_variant_key("north") == "cardinal"
    assert classify_location_variant_key("northfacing") == "cardinal"
    assert classify_location_variant_key("mid_eye") == "coverage"
    assert classify_location_variant_key("wide_high") == "coverage"
    assert classify_location_variant_key("weird_key") == "unknown"


def test_split_and_dual_read_legacy_spectrum_only() -> None:
    loc = LocationNode(location_id="loc_a", name="Office")
    loc.direction_variants["mid_eye"] = LocationViewVariant(
        parent_node_id="loc_a", state_tag="mid_eye", media_path="locations/variants/loc_a_mid_eye.png"
    )
    loc.direction_variants["north"] = LocationViewVariant(
        parent_node_id="loc_a", state_tag="north", media_path="locations/variants/loc_a_north.png"
    )
    views = dual_read_location_views(loc)
    assert "mid_eye" in views["coverage"]
    assert "north" in views["cardinal"]


def test_dual_write_populates_coverage_and_legacy_mirror() -> None:
    loc = LocationNode(location_id="loc_b", name="Hall")
    variant = LocationViewVariant(parent_node_id="loc_b", state_tag="close_low")
    dual_write_location_variant(loc, "close_low", variant, legacy_mirror=True)
    assert "close_low" in loc.coverage_views
    assert "close_low" in loc.direction_variants


def test_workflow_ledger_flag_rejects_one() -> None:
    import os

    os.environ["MORPHEUSWIRE_WORKFLOW_LEDGER"] = "1"
    try:
        assert workflow_ledger_mode() == "0"
    finally:
        os.environ.pop("MORPHEUSWIRE_WORKFLOW_LEDGER", None)


def test_completed_items_frame_f12() -> None:
    assert completed_item_entity_key({"kind": "frame", "id": "F12"}) == "F12"
    assert completed_item_entity_key({"kind": "unknown_kind", "id": "x"}) is None


def test_v4_content_hash_stable() -> None:
    g = NarrativeGraphV4(frames=[FrameSpecV4(frame_id="f1", ordinal=0)])
    stamped = stamp_content_hash(g)
    assert stamped.content_hash
    again = content_hash_payload(stamped.model_dump(mode="json"))
    assert again == stamped.content_hash
