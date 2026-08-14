"""states_agent plates must land on ages the renderer already has.

If translate created empty age shells first, hydrate used to skip them and
reference_build only drew the age-change plate — never wardrobe.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from pipeline.graph.v5.models import CastAgeNode, CastNode, EntityState
from pipeline.storyatom.entity_hydrate import hydrate_entities_from_storyatom


def _sa_project(tmp_path: Path, nodes: list[dict]) -> Path:
    project = tmp_path / "orchids"
    graph_dir = project / "story_atom" / "sw" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"format": "storyatom.graph/v1.5", "nodes": nodes}),
        encoding="utf-8",
    )
    return project


def test_hydrate_merges_states_agent_onto_existing_age_shells(tmp_path: Path) -> None:
    project = _sa_project(
        tmp_path,
        [
            {"cid": "cast_zhao", "fields": {"name": "Zhao"}},
            {
                "cid": "age_commander_zhao_adult",
                "fields": {
                    "band": "adult",
                    "edges": [{"to": "cast_zhao", "type": "belongs_to"}],
                },
            },
            {
                "cid": "state_zhao_iron_grey_booth",
                "fields": {
                    "cast_id": "cast_zhao",
                    "age_id": "age_commander_zhao_adult",
                    "name": "watching from the iron-grey booth",
                    "wardrobe": {
                        "top": "iron-grey coat",
                        "bottoms": "dark trousers",
                        "footware": "black boots",
                    },
                    "condition": "upright, unsmiling",
                    "cause": "the bid in the pavilion",
                },
            },
        ],
    )
    graph = SimpleNamespace(
        cast=[CastNode(cast_id="cast_zhao", name="Zhao")],
        ages=[
            CastAgeNode(
                age_id="age_commander_zhao_adult",
                cast_id="cast_zhao",
                source_age_id="age_commander_zhao_adult",
                label="adult",
                states=[],
            )
        ],
        locations=[],
        props=[],
    )

    hydrate_entities_from_storyatom(graph, project)

    age = graph.ages[0]
    assert [state.state_id for state in age.states] == ["state_zhao_iron_grey_booth"]
    state = age.states[0]
    assert state.label == "watching from the iron-grey booth"
    assert state.wardrobe["top"] == "iron-grey coat"
    assert state.appearance_delta == "upright, unsmiling"
    assert state.wardrobe.get("footware") == "black boots"


def test_hydrate_keeps_existing_state_media_ids(tmp_path: Path) -> None:
    project = _sa_project(
        tmp_path,
        [
            {"cid": "cast_zhao", "fields": {"name": "Zhao"}},
            {
                "cid": "age_commander_zhao_adult",
                "fields": {
                    "band": "adult",
                    "edges": [{"to": "cast_zhao", "type": "belongs_to"}],
                },
            },
            {
                "cid": "state_zhao_iron_grey_booth",
                "fields": {
                    "cast_id": "cast_zhao",
                    "age_id": "age_commander_zhao_adult",
                    "name": "watching from the iron-grey booth",
                    "wardrobe": {"top": "iron-grey coat"},
                    "condition": "upright",
                },
            },
        ],
    )
    graph = SimpleNamespace(
        cast=[CastNode(cast_id="cast_zhao", name="Zhao")],
        ages=[
            CastAgeNode(
                age_id="age_commander_zhao_adult",
                cast_id="cast_zhao",
                states=[
                    EntityState(
                        state_id="state_zhao_iron_grey_booth",
                        label="old",
                        reference_artifact_ids=["cast/variants/zhao.png"],
                    )
                ],
            )
        ],
        locations=[],
        props=[],
    )

    hydrate_entities_from_storyatom(graph, project)

    state = graph.ages[0].states[0]
    assert state.reference_artifact_ids == ["cast/variants/zhao.png"]
    assert state.wardrobe["top"] == "iron-grey coat"
    assert state.label == "watching from the iron-grey booth"
