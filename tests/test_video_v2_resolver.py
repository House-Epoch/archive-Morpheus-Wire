"""Reference-role regressions for Story Atom video_generation.v2."""
from __future__ import annotations

from pipeline.storyatom.packages.resolver import binding_requirements


def test_v2_reference_roles_do_not_collapse_chronology_into_identity_refs() -> None:
    package = {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "references": {
            "required": [
                {
                    "reference_id": "frame_001",
                    "role": "opening_anchor",
                    "frame_id": "frame_001",
                    "required": True,
                },
                {
                    "reference_id": "frame_002",
                    "role": "intermediate_anchor",
                    "frame_id": "frame_002",
                    "required": False,
                },
                {
                    "reference_id": "frame_003",
                    "role": "terminal_anchor",
                    "frame_id": "frame_003",
                    "required": True,
                },
                {
                    "reference_id": "state_lyra_uniform",
                    "role": "cast_state",
                    "entity_id": "cast_lyra",
                    "state_id": "state_lyra_uniform",
                    "required": True,
                },
            ],
            "optional": [
                {
                    "reference_id": "prop_case",
                    "role": "prop_reference",
                    "entity_id": "prop_case",
                    "required": False,
                },
                {
                    "reference_id": "loc_bridge",
                    "role": "location_reference",
                    "entity_id": "loc_bridge",
                    "required": False,
                },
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
    assert reqs[1].required is True  # rows under the required collection fail closed
    assert reqs[2].required is True

    cast = reqs[3]
    assert cast.role == "cast"
    assert cast.keys["reference_role"] == "cast_state"
    assert cast.keys["cast_id"] == "cast_lyra"
    assert cast.keys["state_id"] == "state_lyra_uniform"
    assert cast.required is True

    assert reqs[4].role == "prop"
    assert reqs[4].keys["reference_role"] == "prop_reference"
    assert reqs[4].required is False
    assert reqs[5].role == "place"
    assert reqs[5].keys["reference_role"] == "location_reference"
    assert reqs[5].required is False
