from __future__ import annotations

import json
from pathlib import Path

from pipeline.storyatom.import_v5 import import_legacy_v5
from pipeline.storyatom.legacy_v5 import SOURCE_LEGACY_V5, SOURCE_STORY_ATOM, classify_story_source
from pipeline.storyatom.v15_graph import story_counts


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def test_schema3_dict_graph_imports_to_story_atom(tmp_path: Path) -> None:
    _write(
        tmp_path / "graph" / "narrative_graph.json",
        {
            "schema_version": 3,
            "project": {"title": "Miles", "extra_details": "A conspiracy teaser.", "project_id": "miles"},
            "world": {"visuals": "VHS grain", "world_description": "Tucson and Nashville."},
            "cast": {
                "cast_leo": {
                    "cast_id": "cast_leo",
                    "name": "Leo Mendez",
                    "summary": "A YouTuber",
                    "age_variants": {"default": {"name": "adult"}},
                }
            },
            "locations": {"loc_bar": {"location_id": "loc_bar", "name": "Dive bar", "description": "Neon"}},
            "props": {"prop_guitar": {"prop_id": "prop_guitar", "name": "Epiphone"}},
            "beats": {
                "scene_beat_act1": {
                    "beat_id": "scene_beat_act1",
                    "cast_present": ["cast_leo"],
                    "primary_location": "loc_bar",
                    "initial_action": "Leo walks in",
                }
            },
            "frames": {
                "f_001": {
                    "frame_id": "f_001",
                    "parent_beat_id": "scene_beat_act1",
                    "action_summary": "Leo in the doorway",
                    "cast_ids": ["cast_leo"],
                }
            },
        },
    )
    assert classify_story_source(tmp_path) == SOURCE_LEGACY_V5
    result = import_legacy_v5(tmp_path)
    assert result["ok"] is True
    assert result["action"] == "imported"
    assert classify_story_source(tmp_path) == SOURCE_STORY_ATOM
    counts = story_counts(tmp_path)
    assert counts["cast"] >= 1
    assert counts["locations"] >= 1
    assert counts["props"] >= 1
    assert counts["scenes"] >= 1
    assert counts["moments"] >= 1
    assert (tmp_path / "story_atom" / "imported_v5" / "graph" / "project_graph.json").is_file()
    assert (tmp_path / "graph" / "legacy_v5.snapshot.json").is_file()


def test_schema5_list_graph_imports(tmp_path: Path) -> None:
    _write(
        tmp_path / "graph" / "narrative_graph.v5.json",
        {
            "schema_version": 5,
            "project": {"title": "Keeper", "project_id": "film"},
            "story": {"synopsis": "A lighthouse and a sealed box."},
            "cast": [{"cast_id": "cast_keeper", "name": "The keeper"}],
            "locations": [{"location_id": "loc_rocks", "name": "The rocks"}],
            "scenes": [{"scene_id": "scene_0001", "title": "Wreck", "ordinal": 1}],
            "beats": [{"beat_id": "beat_0001", "scene_id": "scene_0001", "ordinal": 1, "initial_action": "The ship sinks"}],
        },
    )
    result = import_legacy_v5(tmp_path)
    assert result["ok"] is True
    assert classify_story_source(tmp_path) == SOURCE_STORY_ATOM
    counts = story_counts(tmp_path)
    assert counts["cast"] == 1
    assert counts["scenes"] == 1


def test_empty_project_is_quarantined(tmp_path: Path) -> None:
    result = import_legacy_v5(tmp_path)
    assert result["ok"] is False
    assert result["action"] == "quarantine"
    record = json.loads((tmp_path / "graph" / "story_source.json").read_text(encoding="utf-8"))
    assert record["source"] == "quarantine"


def test_already_story_atom_is_noop(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    _write(sandbox / "project_graph.json", {"nodes": [{"cid": "chr_1", "type": "chr"}]})
    result = import_legacy_v5(tmp_path)
    assert result["action"] == "already_story_atom"
