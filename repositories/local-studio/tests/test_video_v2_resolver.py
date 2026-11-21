"""Reference-role regressions for Story Atom video_generation.v2."""
from __future__ import annotations

from pipeline.storyatom.packages.resolver import (
    ResolvedBindings,
    _apply_v2_capacity_guard,
    binding_requirements,
)


def test_v2_reference_roles_do_not_collapse_chronology_into_identity_refs() -> None:
    package = {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "frames": [
            {"frame_id": "frame_001", "role": "opening_anchor"},
            {"frame_id": "frame_002", "role": "intermediate_anchor"},
            {"frame_id": "frame_003", "role": "terminal_anchor"},
        ],
        "references": {
            "required": [
                {"reference_id": "frame_001", "role": "opening_anchor", "frame_id": "frame_001", "required": True},
                {"reference_id": "frame_002", "role": "intermediate_anchor", "frame_id": "poisoned_alias", "required": True},
                {"reference_id": "frame_003", "role": "terminal_anchor", "frame_id": "frame_003", "required": True},
                {"reference_id": "state_lyra_uniform", "role": "cast_state", "entity_id": "cast_lyra", "state_id": "state_lyra_uniform", "required": True},
            ],
            "optional": [
                {"reference_id": "prop_case", "role": "prop_reference", "entity_id": "prop_case", "required": False},
                {"reference_id": "loc_bridge", "role": "location_reference", "entity_id": "loc_bridge", "required": False},
            ],
        },
    }

    reqs = binding_requirements(package)
    assert [(row.role, row.keys.get("reference_role")) for row in reqs[:3]] == [
        ("frame", "opening_anchor"),
        ("frame", "intermediate_anchor"),
        ("frame", "terminal_anchor"),
    ]
    assert reqs[0].required is True
    assert reqs[1].required is True
    assert reqs[1].keys["frame_id"] == "frame_002"
    assert reqs[2].required is True

    cast = reqs[3]
    assert cast.role == "cast"
    assert cast.keys["reference_role"] == "cast_state"
    assert cast.keys["reference_id"] == "state_lyra_uniform"
    assert cast.keys["cid"] == "state_lyra_uniform"
    assert cast.required is True

    assert reqs[4].role == "prop"
    assert reqs[4].keys["reference_role"] == "prop_reference"
    assert reqs[4].required is False
    assert reqs[5].role == "place"
    assert reqs[5].keys["reference_role"] == "location_reference"
    assert reqs[5].required is False


def test_v2_reference_requiredness_must_exactly_match_authored_bucket() -> None:
    package = {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "frames": [{"frame_id": "frame_001", "role": "opening_anchor"}],
        "references": {
            "required": [
                {
                    "reference_id": "frame_001",
                    "role": "opening_anchor",
                    "required": False,
                }
            ],
            "optional": [],
        },
    }

    requirements = binding_requirements(package)

    assert requirements
    assert requirements[0].role == "frame"
    assert requirements[0].keys["provider_slot"] == "image1"
    assert all(row.required is True for row in requirements)
    invalid = [row for row in requirements if row.role == "invalid_v2_reference_plan"]
    assert any("must be true" in row.keys["detail"] for row in invalid)


def test_v2_reference_resolution_uses_only_exact_reference_id() -> None:
    package = {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "frames": [{"frame_id": "frame_001", "role": "opening_anchor"}],
        "references": {
            "required": [
                {
                    "reference_id": "frame_001",
                    "role": "opening_anchor",
                    "required": True,
                },
                {
                    "reference_id": "mode_agent_authored",
                    "role": "prop_reference",
                    "required": True,
                    "entity_id": "prop_poisoned_alias",
                    "mode_id": "mode_poisoned_alias",
                }
            ],
            "optional": [],
        },
    }

    requirement = binding_requirements(package)[1]

    assert requirement.role == "prop"
    assert requirement.keys["reference_id"] == "mode_agent_authored"
    assert requirement.keys["cid"] == "mode_agent_authored"
    assert "prop_id" not in requirement.keys
    assert "mode_id" not in requirement.keys


def test_v2_requires_all_owned_frames_in_provider_slot_order() -> None:
    package = {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "frames": [
            {"frame_id": "frame_001", "role": "opening_anchor"},
            {"frame_id": "frame_002", "role": "intermediate_anchor"},
            {"frame_id": "frame_003", "role": "terminal_anchor"},
        ],
        "references": {
            "required": [
                {
                    "reference_id": "frame_001",
                    "role": "opening_anchor",
                    "required": True,
                }
            ],
            "optional": [],
        },
    }

    requirements = binding_requirements(package)

    assert [row.required for row in requirements] == [True, True, True]
    assert [row.keys["provider_slot"] for row in requirements] == [
        "image1",
        "image2",
        "image3",
    ]
    assert [row.keys["reference_role"] for row in requirements] == [
        "opening_anchor",
        "intermediate_anchor",
        "terminal_anchor",
    ]
    assert all(row.role != "invalid_v2_reference_plan" for row in requirements)


def test_v2_image_plan_mechanically_adds_opening_before_identity_refs() -> None:
    package = {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "frames": [{"frame_id": "frame_001", "role": "opening_anchor"}],
        "references": {
            "required": [
                {
                    "reference_id": "state_hero",
                    "role": "cast_state",
                    "required": True,
                }
            ],
            "optional": [],
        },
    }

    requirements = binding_requirements(package)

    assert len(requirements) == 2
    assert requirements[0].role == "frame"
    assert requirements[0].keys["provider_slot"] == "image1"
    assert requirements[1].role == "cast"
    assert requirements[1].keys["reference_role"] == "cast_state"
    assert all(row.role != "invalid_v2_reference_plan" for row in requirements)


def _resolved_item(index: int, *, required: bool) -> dict:
    return {
        "role": "frame" if index < 3 else "cast",
        "reference_role": "opening_anchor" if index == 0 else "cast_state",
        "path": f"frames/ref_{index}.png",
        "exists": True,
        "binding_required": required,
    }


def test_v2_capacity_guard_blocks_when_story_atom_requires_more_images_than_handler_can_carry() -> None:
    package = {"schema": "storyatom.video_generation.v2", "package_kind": "clip"}
    # Eight frame anchors still cannot fit: frames are not stitched.
    resolved = ResolvedBindings(
        items=[
            {
                "role": "frame",
                "reference_role": "opening_anchor" if index == 0 else "intermediate_anchor",
                "path": f"frames/ref_{index}.png",
                "exists": True,
                "binding_required": True,
            }
            for index in range(8)
        ]
    )

    _apply_v2_capacity_guard(package, resolved)

    assert len(resolved.missing) == 1
    finding = resolved.missing[0]
    assert finding["role"] == "provider_capacity"
    assert finding["keys"]["required_reference_count"] == "8"
    assert finding["keys"]["authored_reference_count"] == "8"
    assert finding["keys"]["max_reference_images"] == "7"
    assert "refuses to drop required Story Atom data" in finding["detail"]


def test_v2_capacity_guard_counts_stitched_cast_plates_as_one_slot() -> None:
    package = {"schema": "storyatom.video_generation.v2", "package_kind": "clip"}
    items = [
        {
            "role": "frame",
            "path": f"frames/frame_{index}.png",
            "exists": True,
            "binding_required": True,
        }
        for index in range(4)
    ]
    items.extend(
        {
            "role": "cast",
            "path": f"cast/state_{index}.png",
            "exists": True,
            "binding_required": True,
        }
        for index in range(3)
    )
    items.append(
        {
            "role": "place",
            "path": "locations/control_room.png",
            "exists": True,
            "binding_required": True,
        }
    )
    resolved = ResolvedBindings(items=items)

    _apply_v2_capacity_guard(package, resolved)

    # 4 frames + 1 cast sheet + 1 place = 6 provider slots, even though
    # Story Atom authored 8 distinct required images.
    assert resolved.missing == []


def test_v2_capacity_guard_allows_optional_refs_to_exceed_provider_ceiling() -> None:
    package = {"schema": "storyatom.video_generation.v2", "package_kind": "clip"}
    resolved = ResolvedBindings(
        items=[
            *[_resolved_item(index, required=True) for index in range(6)],
            *[_resolved_item(index + 10, required=False) for index in range(6)],
        ]
    )

    _apply_v2_capacity_guard(package, resolved)

    assert resolved.missing == []
