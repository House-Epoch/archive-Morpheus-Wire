from __future__ import annotations

import json

from storyatom.agents.roles import default_prompts, example_document
from storyatom.agents.runner import _required_node_edge_problem, _required_wrap_problems
from storyatom.waves.spec import AGENTS


LOCATION_SPEC = AGENTS["location_agent"]


def test_location_agent_refuses_sublocation_without_parent_edge() -> None:
    missing = {"cid": "subloc_studio_vocal_booth", "name": "vocal booth"}
    ambiguous = {
        "cid": "subloc_studio_vocal_booth",
        "edges": [
            {"to": "loc_studio", "type": "belongs_to"},
            {"to": "loc_annex", "type": "belongs_to"},
        ],
    }
    valid = {
        "cid": "subloc_studio_vocal_booth",
        "edges": [{"to": "loc_studio", "type": "belongs_to"}],
    }
    nested_subloc = {
        "cid": "subloc_lu_xian_mei_room",
        "edges": [{"to": "subloc_qinhuai_lu_xian_pavilion", "type": "belongs_to"}],
    }

    assert _required_node_edge_problem(LOCATION_SPEC, missing)
    assert _required_node_edge_problem(LOCATION_SPEC, ambiguous)
    assert _required_node_edge_problem(LOCATION_SPEC, valid) == ""
    assert _required_node_edge_problem(LOCATION_SPEC, nested_subloc) == ""


def test_location_agent_example_gives_every_sublocation_one_parent_edge() -> None:
    example = json.loads(example_document("location_agent") or "{}")
    sublocations = [
        node
        for node in example["nodes"]
        if str(node.get("cid") or "").startswith("subloc_")
    ]

    assert sublocations
    for node in sublocations:
        parents = [
            edge
            for edge in node.get("edges", [])
            if edge.get("type") == "belongs_to"
            and str(edge.get("to") or "").startswith("loc_")
        ]
        assert len(parents) == 1, node["cid"]


def test_location_agent_prompt_marks_parent_edge_mandatory() -> None:
    prompt = default_prompts().authored_pack("location_agent")

    assert "mandatory on every `subloc_`" in prompt
    assert "belongs_to" in prompt


def _six(prefix: str) -> dict[str, str]:
    return {
        "000": f"{prefix} 000",
        "060": f"{prefix} 060",
        "120": f"{prefix} 120",
        "180": f"{prefix} 180",
        "240": f"{prefix} 240",
        "300": f"{prefix} 300",
    }


def test_location_agent_refuses_entered_building_without_radial() -> None:
    """0824 film: flags claimed an interior, only orbital was written."""
    problems = _required_wrap_problems(
        LOCATION_SPEC,
        [
            {
                "cid": "loc_martonis",
                "scale": "building",
                "has_exterior": True,
                "has_interior": True,
                "entered": True,
                "facing": "street door at 000",
                "orbital": _six("orb"),
                "sub_locations": [],
            }
        ],
    )
    assert "loc_martonis" in problems
    assert "radial" in problems["loc_martonis"]


def test_location_agent_accepts_entered_building_with_both_wraps() -> None:
    problems = _required_wrap_problems(
        LOCATION_SPEC,
        [
            {
                "cid": "loc_tavern",
                "scale": "building",
                "has_exterior": True,
                "has_interior": True,
                "entered": True,
                "facing": "street door at 000",
                "entrance": "street door at 000",
                "orbital": _six("orb"),
                "radial": _six("rad"),
                "sub_locations": [],
            }
        ],
    )
    assert problems == {}


def test_location_agent_lets_rooms_carry_building_radial() -> None:
    problems = _required_wrap_problems(
        LOCATION_SPEC,
        [
            {
                "cid": "loc_harbour",
                "scale": "settlement",
                "has_exterior": True,
                "has_interior": True,
                "entered": True,
                "facing": "sea wall at 000",
                "orbital": _six("orb"),
                "sub_locations": ["subloc_harbour_countinghouse"],
            },
            {
                "cid": "subloc_harbour_countinghouse",
                "has_exterior": False,
                "has_interior": True,
                "entered": True,
                "entrance": "street door at 000",
                "radial": _six("rad"),
                "edges": [{"to": "loc_harbour", "type": "belongs_to"}],
            },
        ],
    )
    assert problems == {}


def test_location_agent_roster_without_flags_is_not_refused() -> None:
    problems = _required_wrap_problems(
        LOCATION_SPEC,
        [{"cid": "loc_harbour"}, {"cid": "loc_office"}],
    )
    assert problems == {}


def test_location_agent_example_pays_every_true_flag() -> None:
    example = json.loads(example_document("location_agent") or "{}")
    problems = _required_wrap_problems(LOCATION_SPEC, example["nodes"])
    assert problems == {}
    tavern = next(node for node in example["nodes"] if node["cid"] == "loc_tavern")
    assert tavern["has_interior"] is True
    assert tavern["has_exterior"] is True
    assert tavern["sub_locations"] == []
    assert set(tavern["orbital"]) == {"000", "060", "120", "180", "240", "300"}
    assert set(tavern["radial"]) == {"000", "060", "120", "180", "240", "300"}


def test_location_agent_coverage_mints_traversed_ground() -> None:
    prompt = default_prompts().authored_pack("location_agent")
    example = json.loads(example_document("location_agent") or "{}")
    assert "follow-on loc_" not in example["coverage"]
    assert "loc_harbour_coast_road" in {node["cid"] for node in example["nodes"]}
    assert "be a minted" in prompt
    assert "WRAP OWNERSHIP" in prompt
    assert "entered room" in prompt


def test_location_agent_prompt_binds_flags_to_bags() -> None:
    prompt = default_prompts().authored_pack("location_agent")
    assert "Flags bind bags" in prompt
    assert "empty `sub_locations[]`" in prompt
    assert "Decide the wraps before you write a slice" in prompt
    assert "`has_interior: true` and `entered: true`" in prompt
    assert "Identify every place the story uses, and describe that place" in prompt
    assert "Mandatory interiors and exteriors" in prompt
    assert "Do not omit `orbital{}` or `radial{}` when this node owes that bag" in prompt
