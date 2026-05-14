from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from web.sidecar_review_alignment import (
    apply_review_alignment_patch,
    review_alignment_instruction,
    review_alignment_schema,
    review_change_impacted_frames,
)


class DumpableNode(SimpleNamespace):
    def model_dump(self, *, mode: str = "json") -> dict[str, Any]:
        return dict(self.__dict__)


def test_review_alignment_schema_selects_entity_fields() -> None:
    cast_schema = review_alignment_schema("cast")
    location_schema = review_alignment_schema("location")
    prop_schema = review_alignment_schema("prop")

    assert "head" in cast_schema["properties"]
    assert "views" in location_schema["properties"]
    assert prop_schema["required"] == ["description", "appearance", "use"]


def test_review_alignment_instruction_includes_node_summary() -> None:
    node = DumpableNode(description="A bright radio")

    instruction = review_alignment_instruction("prop", node)

    assert "uploaded reference image" in instruction
    assert '"description": "A bright radio"' in instruction


def test_apply_review_alignment_patch_updates_cast_identity() -> None:
    node = SimpleNamespace(
        identity=SimpleNamespace(head="old", eyes="old", hair="old"),
        personality="quiet",
    )

    apply_review_alignment_patch(
        "cast",
        node,
        {"head": "new head", "eyes": "", "hair": "new hair", "personality": "bold"},
    )

    assert node.identity.head == "new head"
    assert node.identity.eyes == "old"
    assert node.identity.hair == "new hair"
    assert node.personality == "bold"


def test_apply_review_alignment_patch_updates_location_and_prop() -> None:
    location = SimpleNamespace(description="old", size="small", structures="wood", appearance="", views="")
    prop = SimpleNamespace(description="old", appearance="plain", use="unused")

    apply_review_alignment_patch("location", location, {"description": "new", "size": "vast", "views": "skyline"})
    apply_review_alignment_patch("prop", prop, {"description": "radio", "appearance": "chrome", "use": "signal"})

    assert location.description == "new"
    assert location.size == "vast"
    assert location.views == "skyline"
    assert prop.description == "radio"
    assert prop.appearance == "chrome"
    assert prop.use == "signal"


def test_review_change_impacted_frames_collects_entity_references() -> None:
    graph = SimpleNamespace(
        frames={
            "f_001": SimpleNamespace(
                frame_id="f_001",
                cast_ids=["cast_ava"],
                cast_visible=[],
                location_id="loc_roof",
                prop_ids=[],
                prop_visible=[],
            ),
            "f_002": SimpleNamespace(
                frame_id="f_002",
                cast_ids=[],
                cast_visible=[SimpleNamespace(cast_id="cast_ava")],
                location_id="loc_lab",
                prop_ids=[],
                prop_visible=[SimpleNamespace(prop_id="prop_radio")],
            ),
            "f_003": SimpleNamespace(
                frame_id="f_003",
                cast_ids=[],
                cast_visible=[],
                location_id="loc_street",
                prop_ids=["prop_radio"],
                prop_visible=[],
            ),
        }
    )

    impacted = review_change_impacted_frames(
        graph,
        [
            {"nodeType": "cast", "nodeId": "cast_ava"},
            {"nodeType": "location", "nodeId": "loc_roof"},
            {"nodeType": "prop", "nodeId": "prop_radio"},
        ],
    )

    assert impacted == ["f_001", "f_002", "f_003"]
