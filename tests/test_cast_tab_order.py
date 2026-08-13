"""Cast tab: protagonist first, then outline-appearance rank."""

from __future__ import annotations

from web.workspace_entity_sockets import entities_from_sockets


def _surface(*rows: dict) -> dict:
    return {
        "ready": True,
        "values": {
            "entities.cast.items": list(rows),
            "entities.cast.appearance": [],
            "entities.ages.items": [],
            "entities.ages.belongsTo": [],
            "entities.states.items": [],
            "entities.states.labels": [],
            "entities.states.wardrobe": [],
            "entities.extras.items": [],
            "entities.crowds.items": [],
            "entities.locations.items": [],
            "entities.locations.structure": [],
            "entities.sublocations.items": [],
            "entities.props.items": [],
            "entities.props.modes": [],
            "entities.modes.items": [],
        },
    }


def test_cast_tab_puts_protagonist_first_then_outline_frequency() -> None:
    surface = _surface(
        {"id": "cast_bystander", "name": "Bystander", "role": "witness"},
        {"id": "cast_sidekick", "name": "Sidekick", "role": "foil"},
        {"id": "cast_hero", "name": "Hero", "role": "protagonist"},
    )
    cards = entities_from_sockets(
        surface,
        appearance_counts={
            "cast_sidekick": 12,
            "cast_bystander": 9,
            "cast_hero": 2,
        },
    )
    names = [row["name"] for row in cards if row["type"] == "cast"]
    assert names == ["Hero", "Sidekick", "Bystander"]


def test_outline_counts_each_moment_once(tmp_path) -> None:
    import json
    from pathlib import Path

    from web.workspace_entity_sockets import outline_appearance_counts

    project = tmp_path / "show"
    graph_dir = project / "story_atom" / "sw" / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {
                        "cid": "chr_0001",
                        "fields": {"participants": ["cast_hero", "cast_sidekick"]},
                        "tags": {"cast": "cast_hero"},
                    },
                    {
                        "cid": "chr_0002",
                        "fields": {"participants": ["cast_sidekick"]},
                    },
                    {
                        "cid": "chr_0003",
                        "fields": {"participants": ["cast_sidekick", "cast_bystander"]},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    counts = outline_appearance_counts(Path(project))
    assert counts["cast_hero"] == 1
    assert counts["cast_sidekick"] == 3
    assert counts["cast_bystander"] == 1


def test_cast_tab_keeps_extras_and_crowds_after_featured() -> None:
    surface = _surface(
        {"id": "cast_hero", "name": "Hero", "role": "protagonist"},
        {"id": "cast_witness", "name": "Witness", "role": "witness"},
    )
    surface["values"]["entities.extras.items"] = [
        {"id": "xtr_cook", "name": "Cook", "role": "extra"},
    ]
    surface["values"]["entities.crowds.items"] = [
        {"id": "crd_crowd", "name": "Crowd", "label": "Crowd"},
    ]
    cards = entities_from_sockets(
        surface,
        appearance_counts={"xtr_cook": 40, "crd_crowd": 30, "cast_witness": 3},
    )
    names = [row["name"] for row in cards if row["type"] == "cast"]
    assert names == ["Hero", "Witness", "Cook", "Crowd"]
