"""Tests for plan-fit: schemas, story_atom alias, DAG slices, hybrid frames, wiki parts."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from storyatom.graph.coalesce import coalesce
from storyatom.graph.slice import map_frame_from_parents, slice_for_beat, world_participants
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.wiki.model import build_wiki_model


ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"


class PlanAlignmentTests(unittest.TestCase):
    def test_schemas_exist_and_parse(self) -> None:
        expected = [
            "world.schema.json",
            "story.schema.json",
            "entity_enrich.schema.json",
            "scenes.schema.json",
            "beats.schema.json",
            "frames.schema.json",
            "story_atom.schema.json",
        ]
        for name in expected:
            path = SCHEMAS / name
            self.assertTrue(path.is_file(), f"missing {name}")
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("$schema", data)
            self.assertIn("title", data)

    def test_world_example_matches_required_keys(self) -> None:
        example = json.loads((SCHEMAS / "examples" / "world_slice.example.json").read_text(encoding="utf-8"))
        self.assertIn("world", example)
        self.assertIn("cast", example)
        self.assertTrue(example["cast"][0]["id"].startswith("cast_"))

    def test_world_participants_filters_ids(self) -> None:
        world = {
            "cast": [{"id": "cast_1", "name": "A"}, {"id": "cast_2", "name": "B"}],
            "locations": [{"id": "loc_1", "name": "Pier"}],
            "props": [{"id": "prop_1", "name": "Compass"}],
            "factions": [],
        }
        sliced = world_participants(world, cast_ids=["cast_2"], location_ids=["loc_1"])
        self.assertEqual([c["id"] for c in sliced["cast"]], ["cast_2"])
        self.assertEqual([c["id"] for c in sliced["locations"]], ["loc_1"])
        self.assertEqual(sliced["props"], [])

    def test_map_frame_from_parents_copies_dialogue(self) -> None:
        event = {
            "id": "evt_1",
            "description": "They speak",
            "dialogue_block": [
                {
                    "order": 1,
                    "speaker_id": "cast_1",
                    "speaker_name": "Lila",
                    "line": "The compass spun.",
                }
            ],
            "edges": {"description": {"in": [1, 0], "out": [1, 0]}},
        }
        beat = {"id": "beat_1", "time_of_day": "dusk", "dialogue_block": []}
        visual = {"shot_description": "Wide on the pier fog.", "entities_visible": []}
        out = map_frame_from_parents(
            visual,
            event=event,
            beat=beat,
            parent_scene_id="scene_001",
            parent_beat_id="beat_1",
            event_id="evt_1",
        )
        self.assertEqual(out["parent_scene_id"], "scene_001")
        self.assertEqual(out["time_of_day"], "dusk")
        self.assertEqual(out["dialogue_block"][0]["line"], "The compass spun.")
        self.assertEqual(out["description_edges"][0]["in"], [1, 0])
        self.assertIn("pier fog", out["shot_description"])

    def test_wiki_has_dashboard_world_dossier_story_cells(self) -> None:
        graph = {
            "meta": {"project_id": "t1", "name": "Test"},
            "world": {
                "era": "now",
                "advancements": "low",
                "principles": [{"tag": "p", "description": "d"}],
                "species": {"enum": ["human"], "custom": []},
                "cast": [{"id": "cast_1", "name": "A", "genotype": {}, "ages": []}],
                "locations": [{"id": "loc_1", "name": "Here", "description": "place"}],
                "props": [],
                "factions": [],
            },
            "story": {
                "logline": "A test.",
                "time_span": "day",
                "narratives": [{"id": "n1", "title": "Arc", "synopsis": "s"}],
                "dialogue": [],
            },
            "scenes": [
                {
                    "id": "scene_001",
                    "number": 1,
                    "title": "Open",
                    "summary": "Begins",
                    "beats": [],
                }
            ],
            "stats": {"scenes": 1, "beats": 0, "frames": 0},
        }
        model = build_wiki_model(graph)
        ids = {s["id"] for s in model["sections"]}
        self.assertIn("dashboard", ids)
        self.assertIn("world_dossier", ids)
        self.assertIn("story_cells", ids)
        self.assertEqual(model["format"], "storyatom.wiki_model/v3")
        self.assertIn("parts", model)

    def test_package_writes_story_atom_alias(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = SandboxProject.create(root / "sandboxes", "alias-test", project_id="alias-test")
            project.write_json(
                P.GRAPH_WORLD,
                {
                    "world": {
                        "era": "now",
                        "advancements": "low",
                        "principles": [],
                        "species": {"enum": ["human"], "custom": []},
                    },
                    "cast": [],
                    "locations": [],
                    "props": [],
                    "factions": [],
                },
            )
            project.write_json(
                P.GRAPH_STORY,
                {"logline": "x", "time_span": "day", "narratives": [], "dialogue": []},
            )
            project.write_json(P.GRAPH_SCENES, {"scenes": []})
            project.write_json(P.GRAPH_BEATS, {"by_scene": {}})
            project.write_json(P.GRAPH_FRAMES, {"frames": []})
            project.write_json(P.INTAKE_MANIFEST, {"file_count": 0, "total_bytes": 0, "files": []})

            graph = coalesce(project)
            self.assertTrue(project.exists(P.PROJECT_GRAPH))
            self.assertTrue(project.exists(P.STORY_ATOM))
            a = project.read_json(P.PROJECT_GRAPH)
            b = project.read_json(P.STORY_ATOM)
            self.assertEqual(a["meta"]["content_sha256"], b["meta"]["content_sha256"])
            self.assertTrue(str(graph.get("format", "")).startswith("storyatom."))

    def test_slice_for_beat_shape(self) -> None:
        scene = {
            "id": "scene_001",
            "title": "Open",
            "entities": {"cast": ["cast_1"], "locations": ["loc_1"], "props": []},
            "narrative_edges": ["nar_1"],
        }
        world = {
            "cast": [{"id": "cast_1", "name": "A"}],
            "locations": [{"id": "loc_1", "name": "Pier"}],
            "props": [],
            "factions": [],
        }
        story = {
            "logline": "L",
            "time_span": "night",
            "narratives": [{"id": "nar_1", "title": "Main", "synopsis": "s"}],
        }
        scenes = [scene, {"id": "scene_002", "title": "Next", "summary": "later"}]
        sliced = slice_for_beat(scene, world, story, scenes, 0)
        self.assertEqual(sliced["direct_target"]["id"], "scene_001")
        self.assertEqual(sliced["ancestors"]["narratives"][0]["id"], "nar_1")
        self.assertIsNone(sliced["adjacent_continuity"]["previous"])
        self.assertEqual(sliced["adjacent_continuity"]["next"]["id"], "scene_002")


if __name__ == "__main__":
    unittest.main()
