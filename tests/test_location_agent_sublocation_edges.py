from __future__ import annotations

import json

from storyatom.agents.roles import default_prompts, example_document
from storyatom.agents.runner import _required_node_edge_problem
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

    assert _required_node_edge_problem(LOCATION_SPEC, missing)
    assert _required_node_edge_problem(LOCATION_SPEC, ambiguous)
    assert _required_node_edge_problem(LOCATION_SPEC, valid) == ""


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
    prompt = default_prompts().role_text("location_agent") or ""

    assert "MANDATORY on every `subloc_` node" in prompt
    assert "runner refuses the node" in prompt
