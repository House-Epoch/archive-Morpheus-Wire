"""Rendered references, mapped to the Story Atom node each one depicts.

Story Atom names a shot's cast as `cast_keeper at age_keeper_adult ·
state_keeper_lighthouse_working` and mints no media. Morpheus drew a plate for
that exact state. These pin the index between them, and the one rule that looks
like a bug until you know why it is there: **a frame takes the state plate and
nothing else.**

Live on 2026-08-11: all 34 frames of a film packed a location reference, a prop
reference and no cast reference at all, so every character was drawn from prose
with no likeness to hold them together between shots. Two things had to be true
for that -- the overlay parser returned None for every
`cast/variants/<cast>_<age>_<state>.png`, and the graph-v5 route it fell back to
carried `state_id: "state"`, the literal type name rather than the state.
"""

from __future__ import annotations

from pathlib import Path

import json

import pytest

from pipeline.media.references import (
    MissingCastReferenceError,
    cast_reference_index,
    frame_reference_paths,
)
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import empty_state, save_production_state


def _sa_project(tmp_path: Path, nodes: list[dict]) -> Path:
    project = tmp_path / "sa"
    graph_dir = project / "story_atom" / "sw" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}), encoding="utf-8"
    )
    return project


def test_a_cast_with_two_ages_bases_on_the_adult(tmp_path: Path) -> None:
    """The render chain is base → age plate → states, so the base decides everything.

    An age plate is conditioned on the cast base and a state on its own age's
    plate. Basing the person on a teen plate and generating the adult from it
    is the same mistake as drawing the character twice — so the band decides,
    not whatever order the graph happened to list.
    """
    project = _sa_project(
        tmp_path,
        [
            {"cid": "cast_mara", "fields": {"name": "Mara"}},
            # Deliberately teen-first.
            {
                "cid": "age_mara_teen",
                "fields": {
                    "band": "teen",
                    "edges": [{"to": "cast_mara", "type": "belongs_to"}],
                },
            },
            {
                "cid": "age_mara_adult",
                "fields": {
                    "band": "adult",
                    "edges": [{"to": "cast_mara", "type": "belongs_to"}],
                },
            },
        ],
    )
    sa = open_story_atom_graph(project)

    assert [row["cid"] for row in sa.ages_for_cast("cast_mara")] == [
        "age_mara_adult",
        "age_mara_teen",
    ]
    assert (sa.base_age_for_cast("cast_mara") or {})["cid"] == "age_mara_adult"


def _project(tmp_path: Path, *, variants: list[str], composites: list[str]) -> Path:
    project = tmp_path / "proj"
    (project / "cast" / "variants").mkdir(parents=True, exist_ok=True)
    (project / "cast" / "composites").mkdir(parents=True, exist_ok=True)
    for name in variants:
        (project / "cast" / "variants" / name).write_bytes(b"img")
    for name in composites:
        (project / "cast" / "composites" / name).write_bytes(b"img")
    return project


KEEPER_STATE = "cast_keeper_age_keeper_adult_state_keeper_lighthouse_working.png"
KEEPER_AGE = "cast_keeper_age_keeper_adult_ref.png"
KEEPER_BASE = "cast_keeper_ref.png"


def test_each_plate_maps_to_the_node_it_depicts(tmp_path: Path) -> None:
    """The owning node is the last one the filename names — it is what the picture is of."""
    project = _project(
        tmp_path, variants=[KEEPER_STATE], composites=[KEEPER_AGE, KEEPER_BASE]
    )
    index = cast_reference_index(project)

    assert index["state_keeper_lighthouse_working"]["kind"] == "cast_state"
    assert index["age_keeper_adult"]["kind"] == "cast_age"
    assert index["cast_keeper"]["kind"] == "cast"
    assert index["state_keeper_lighthouse_working"]["path"].endswith(KEEPER_STATE)


def test_a_frame_takes_the_state_plate(tmp_path: Path) -> None:
    project = _project(
        tmp_path, variants=[KEEPER_STATE], composites=[KEEPER_AGE, KEEPER_BASE]
    )
    paths = frame_reference_paths(
        project,
        {
            "cast": [
                {
                    "cast_id": "cast_keeper",
                    "age_id": "age_keeper_adult",
                    "state_id": "state_keeper_lighthouse_working",
                }
            ]
        },
    )
    assert [p.name for p in paths] == [KEEPER_STATE]


def test_an_unrendered_state_sends_nothing_rather_than_the_wrong_clothes(
    tmp_path: Path,
) -> None:
    """The rule that looks like a bug: no fallback to the age or base plate.

    Those are the same person in *different clothes*, and the shot's prompt
    names the state. A reference that contradicts the words produces a picture
    confidently wrong about the wardrobe, and nothing downstream can tell.
    """
    project = _project(
        tmp_path, variants=[KEEPER_STATE], composites=[KEEPER_AGE, KEEPER_BASE]
    )

    paths = frame_reference_paths(
        project,
        {
            "cast": [
                {
                    "cast_id": "cast_keeper",
                    "age_id": "age_keeper_adult",
                    # A real state of this cast member whose plate never rendered.
                    "state_id": "state_keeper_coat_lent",
                }
            ]
        },
    )
    assert paths == [], "an unrendered state must send no cast reference at all"


def test_strict_cast_resolution_fails_before_a_paid_page_can_render(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path, variants=[KEEPER_STATE], composites=[KEEPER_AGE, KEEPER_BASE]
    )

    with pytest.raises(MissingCastReferenceError, match="state_keeper_coat_lent"):
        frame_reference_paths(
            project,
            {
                "cast": [
                    {
                        "cast_id": "cast_keeper",
                        "age_id": "age_keeper_adult",
                        "state_id": "state_keeper_coat_lent",
                    }
                ]
            },
            strict_cast=True,
        )


def test_the_base_and_age_plates_are_still_indexed(tmp_path: Path) -> None:
    """Frames refuse them; the entity cards, upload window and p-image chain need them."""
    project = _project(tmp_path, variants=[], composites=[KEEPER_AGE, KEEPER_BASE])
    index = cast_reference_index(project)
    assert set(index) == {"age_keeper_adult", "cast_keeper"}


def test_a_state_plate_outranks_the_age_plate_it_came_from(tmp_path: Path) -> None:
    """Both name `age_keeper_adult` in the filename; only one IS that age."""
    project = _project(
        tmp_path, variants=[KEEPER_STATE], composites=[KEEPER_AGE]
    )
    index = cast_reference_index(project)
    assert index["age_keeper_adult"]["path"].endswith(KEEPER_AGE)
    assert index["state_keeper_lighthouse_working"]["path"].endswith(KEEPER_STATE)


def test_two_cast_in_one_shot_each_get_their_own_state(tmp_path: Path) -> None:
    survivor_state = (
        "cast_survivor_age_survivor_adult_state_survivor_arrival_soaked.png"
    )
    project = _project(
        tmp_path, variants=[KEEPER_STATE, survivor_state], composites=[KEEPER_BASE]
    )
    paths = frame_reference_paths(
        project,
        {
            "cast": [
                {
                    "cast_id": "cast_keeper",
                    "age_id": "age_keeper_adult",
                    "state_id": "state_keeper_lighthouse_working",
                },
                {
                    "cast_id": "cast_survivor",
                    "age_id": "age_survivor_adult",
                    "state_id": "state_survivor_arrival_soaked",
                },
            ]
        },
    )
    assert [p.name for p in paths] == [KEEPER_STATE, survivor_state]


def test_props_modes_and_locations_come_from_production_state(tmp_path: Path) -> None:
    project = _project(tmp_path, variants=[], composites=[])
    for rel in (
        "props/variants/key_carried.png",
        "props/generated/ledger.png",
        "locations/primary/city.png",
    ):
        target = project / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"img")
    state = empty_state()
    state["artifacts"] = {
        "mode_key_carried": {"image_artifact_id": "props/variants/key_carried.png"},
        "prop_ledger": {"image_artifact_id": "props/generated/ledger.png"},
        "loc_city": {"image_artifact_id": "locations/primary/city.png"},
    }
    save_production_state(project, state)

    paths = frame_reference_paths(
        project,
        {
            "cast": [],
            "prop_modes": ["mode_key_carried"],
            "props": ["prop_key", "prop_ledger"],
            "location": "loc_city",
        },
    )

    assert [path.name for path in paths] == ["key_carried.png", "ledger.png", "city.png"]
