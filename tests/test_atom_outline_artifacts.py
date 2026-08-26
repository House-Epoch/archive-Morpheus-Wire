"""atom_outline materializes Story Atom stages 1–4 into Studio outline surfaces."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.storyatom.adapter import ATOM_OUTLINE_PHASES, STAGE1_PHASES
from pipeline.storyatom.outline_artifacts import (
    ATOM_OUTLINE_MD,
    ATOM_OUTLINE_PHASE_NAMES,
    materialize_atom_outline_artifacts,
)
from web.workspace_graph_v5 import direct_outline_scenes, is_atom_outline_graph
from web.workspace_outline import _build_skeleton_plan


def test_atom_outline_phases_are_story_atom_stage1_waves() -> None:
    # v1.5: the outline is waves of reading, not v1 phase names.
    assert ATOM_OUTLINE_PHASES == STAGE1_PHASES
    assert ATOM_OUTLINE_PHASES[0] == "1"
    # Wave 4 is the first wave that cuts, and it belongs to stage 3 now.
    assert "4" not in ATOM_OUTLINE_PHASES
    assert ATOM_OUTLINE_PHASES[-1] == "3.5"
    # Outline markdown labels stay human-readable product names.
    # `scenes` is deliberately absent: the cut runs in stage 3, after the
    # reference images, so crediting the outline with it would misreport what
    # produced the bible files this tuple is stamped into.
    assert ATOM_OUTLINE_PHASE_NAMES == ("world", "story", "enrich")


def test_materialize_and_outline_plan_from_graph_v5(tmp_path: Path) -> None:
    graph = {
        "schema_version": 5,
        "project": {
            "project_id": "p1",
            "title": "Harbor Lantern",
            "pipeline_engine": "ensemble_v0_2_1",
            "pipeline_spec_version": "0.2.1",
        },
        "story": {"premise": "A lantern that only lights for the truth."},
        "world": {"description": "Foggy industrial harbor."},
        "cast": [{"cast_id": "cast_mara", "name": "Mara"}],
        "locations": [{"location_id": "loc_pier_9", "name": "Pier 9"}],
        "props": [{"prop_id": "prop_brass_lantern", "name": "Brass lantern"}],
        "scenes": [
            {
                "scene_id": "scene_001",
                "ordinal": 1,
                "number": 1,
                "title": "Foggy Harbor Dusk",
                "summary": "Mara clocks out at Pier 9.",
                "cast_ids": ["cast_mara"],
                "location_ids": ["loc_pier_9"],
                "prop_ids": ["prop_brass_lantern"],
                "event_ids": ["evt_chr_0001", "evt_chr_0002"],
                "dialogue_ids": ["dlg_001", "dlg_002"],
            }
        ],
        "events": [
            {
                "event_id": "evt_chr_0001",
                "summary": "Mara clocks out at Pier 9.",
                "dialogue_ids": ["dlg_001"],
            },
            {
                "event_id": "evt_chr_0002",
                "summary": "She asks the lantern what it heard.",
                "dialogue_ids": ["dlg_002"],
            },
        ],
        "beats": [
            {
                "beat_id": "beat_scene_001_01",
                "scene_id": "scene_001",
                "ordinal": 1,
                "dialogue_ids": ["dlg_002"],
            }
        ],
        "frames": [],
        "dialogue": [
            {
                "dialogue_id": "dlg_001",
                "speaker_id": "cast_mara",
                "text": "The lantern is listening.",
                "delivery": "quietly",
            },
            {
                "dialogue_id": "dlg_002",
                "speaker_id": "cast_mara",
                "text": "Tell me what it knows.",
            },
        ],
    }
    (tmp_path / "graph").mkdir(parents=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(graph), encoding="utf-8"
    )

    report = materialize_atom_outline_artifacts(tmp_path, graph)
    assert report["sceneCount"] == 1
    atom_md = tmp_path / ATOM_OUTLINE_MD
    legacy_md = tmp_path / "creative_output" / "outline_skeleton.md"
    assert atom_md.is_file()
    assert legacy_md.is_file()
    assert "Foggy Harbor Dusk" in atom_md.read_text(encoding="utf-8")
    assert "atom_outline" in atom_md.read_text(encoding="utf-8")

    assert is_atom_outline_graph(graph)
    assert len(direct_outline_scenes(graph)) == 1

    plan = _build_skeleton_plan(tmp_path)
    assert plan["totalScenes"] == 1
    assert plan["source"] == "atom_outline"
    assert plan["storyAtomPhases"] == list(ATOM_OUTLINE_PHASE_NAMES)
    assert plan["scenes"][0]["title"] == "Foggy Harbor Dusk" or plan["scenes"][0].get(
        "heading"
    )
    assert plan["scenes"][0]["estimatedFrames"] == 0
    assert [line["text"] for line in plan["scenes"][0]["dialogueLines"]] == [
        "The lantern is listening.",
        "Tell me what it knows.",
    ]
    assert [item["chrId"] for item in plan["scenes"][0]["eventItems"]] == [
        "chr_0001",
        "chr_0002",
    ]
    assert plan["scenes"][0]["eventItems"][0]["dialogue"][0]["text"] == (
        "The lantern is listening."
    )
    assert plan["scriptProjection"]["scenes"][0]["frames"] == []


def test_materialize_accepts_story_synopsis_and_narratives(tmp_path: Path) -> None:
    graph = {
        "schema_version": 5,
        "project": {"pipeline_engine": "ensemble_v0_2_1", "project_id": "p2"},
        "story": {
            "synopsis": "A skeptic enters a dangerous retreat.",
            "narratives": [
                {"narrative_id": "nar_main", "description": "The retreat turns against her."}
            ],
        },
        "locations": [{"location_id": "loc_retreat", "name": "Retreat"}],
        "scenes": [{"scene_id": "scene_1", "ordinal": 1, "title": "Arrival"}],
        "cast": [],
        "props": [],
        "beats": [],
        "frames": [],
        "dialogue": [],
    }
    (tmp_path / "graph").mkdir(parents=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(json.dumps(graph), encoding="utf-8")

    materialize_atom_outline_artifacts(tmp_path, graph)
    plan = _build_skeleton_plan(tmp_path)

    assert plan["summary"]["storyPremise"] == "A skeptic enters a dangerous retreat."
    assert plan["bible"]["narratives"][0]["id"] == "nar_main"


def test_outline_cards_read_the_chronicle_before_beats_exist() -> None:
    """Outline runs before the script, so it must not depend on beats.

    Regression for the Story Atom v1.5 pin: atom_outline authors scenes and the
    chr_ chronicle, and beats only arrive at stage 3. Folding the scene flow out
    of beat.initial_action alone rendered every outline card empty on a freshly
    outlined project -- observed live with 6 scenes, 0 beats and 18 chronicle
    rows sitting unread in graph.events.
    """
    graph = {
        "schema_version": 5,
        "project": {"pipeline_engine": "ensemble_v0_2_1"},
        "scenes": [
            {
                "scene_id": "scene_0001",
                "ordinal": 1,
                "title": "the upper window",
                "event_ids": ["evt_chr_0001", "evt_chr_0002"],
            }
        ],
        "events": [
            {"event_id": "evt_chr_0001", "ordinal": 1, "summary": "the pavilion is introduced"},
            {"event_id": "evt_chr_0002", "ordinal": 2, "summary": "the two bidders are named"},
        ],
        "beats": [],
        "frames": [],
        "cast": [],
        "locations": [],
    }

    cards = direct_outline_scenes(graph)
    assert len(cards) == 1
    assert cards[0]["events"] == [
        "the pavilion is introduced",
        "the two bidders are named",
    ]

    # Beats must never replace the chronicle once they exist.
    graph["beats"] = [
        {"beat_id": "beat_1", "scene_id": "scene_0001", "ordinal": 1,
         "initial_action": "Madame Chou raises her fan."}
    ]
    assert direct_outline_scenes(graph)[0]["events"] == [
        "the pavilion is introduced",
        "the two bidders are named",
    ]
    assert [item["chrId"] for item in direct_outline_scenes(graph)[0]["eventItems"]] == [
        "chr_0001",
        "chr_0002",
    ]
