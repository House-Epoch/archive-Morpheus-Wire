"""ID uniqueness, prop-in-cast cleanup, frame nesting integrity."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.graph.coalesce import coalesce
from storyatom.graph.normalize import (
    normalize_beats_for_scene,
    normalize_location_enrichment,
    remap_frame_parents,
)
from storyatom.sandbox.project import SandboxProject


class NormalizeBeatsTests(unittest.TestCase):
    def test_unique_beat_event_ids_and_prop_move(self):
        remarks = []
        id_map: dict[str, str] = {}
        doc = normalize_beats_for_scene(
            "scene_001",
            {
                "beats": [
                    {
                        "id": "beat_1",
                        "order": 1,
                        "events": [
                            {
                                "id": "evt_1",
                                "description": "x",
                                "entities": {
                                    "present": [
                                        {"cast_id": "cast_1", "age_id": "age_1", "state_id": "state_1"},
                                        {"cast_id": "prop_1", "age_id": "age_1", "state_id": "state_1"},
                                    ]
                                },
                            }
                        ],
                    }
                ]
            },
            remarks,
            id_map,
        )
        b = doc["beats"][0]
        self.assertEqual(b["id"], "beat_scene_001_001")
        self.assertEqual(b["events"][0]["id"], "evt_beat_scene_001_001_001")
        present = b["events"][0]["entities"]["present"]
        self.assertEqual(len(present), 1)
        self.assertEqual(present[0]["cast_id"], "cast_1")
        self.assertIn("prop_1", b["events"][0]["entities"]["props_present"])
        self.assertTrue(any(r["code"] == "prop_in_cast_slot" for r in remarks))
        self.assertEqual(id_map["scene_001::beat_1"], "beat_scene_001_001")


class LocationOptionalTests(unittest.TestCase):
    def test_exterior_only_null_interior(self):
        enr = normalize_location_enrichment(
            {
                "exterior": "Fog pier",
                "interior": "",
                "scale": {"enum": "city", "custom": {"name": "", "description": ""}},
            },
            {"name": "Marrow Bay pier"},
        )
        self.assertEqual(enr["space_kind"], "exterior_only")
        self.assertIsNone(enr["interior"])
        self.assertIsNone(enr["scale"]["custom"])


class CoalesceFrameNestingTests(unittest.TestCase):
    def test_no_frame_inflation_across_scenes(self):
        with tempfile.TemporaryDirectory() as td:
            proj = SandboxProject.create(Path(td), "nest-test")
            proj.write_json(
                "graph/world.json",
                {
                    "world": {"era": "now", "advancements": "low", "principles": [], "species": {}},
                    "cast": [],
                    "locations": [
                        {"id": "loc_1", "name": "Pier", "description": "wood"},
                    ],
                    "props": [],
                    "factions": [],
                },
            )
            proj.write_json(
                "graph/entities.json",
                {
                    "locations": {
                        "loc_1": {
                            "location_id": "loc_1",
                            "exterior": "wet wood",
                            "interior": "",
                            "scale": {"enum": "city", "custom": {}},
                        }
                    },
                    "cast": {},
                    "props": {},
                },
            )
            proj.write_json("graph/story.json", {"logline": "x", "narratives": [], "dialogue": [], "key_events": []})
            proj.write_json(
                "graph/scenes.json",
                {
                    "scenes": [
                        {"id": "scene_1", "number": 1, "title": "A", "summary": "a"},
                        {"id": "scene_2", "number": 2, "title": "B", "summary": "b"},
                    ]
                },
            )
            # Colliding beat/event ids across scenes (legacy agent output)
            proj.write_json(
                "graph/beats.json",
                {
                    "by_scene": {
                        "scene_1": {
                            "beats": [
                                {
                                    "id": "beat_1",
                                    "order": 1,
                                    "events": [
                                        {
                                            "id": "evt_1",
                                            "description": "flat knock",
                                            "entities": {
                                                "present": [
                                                    {"cast_id": "cast_1"},
                                                    {"cast_id": "prop_1"},
                                                ]
                                            },
                                        }
                                    ],
                                }
                            ]
                        },
                        "scene_2": {
                            "beats": [
                                {
                                    "id": "beat_1",
                                    "order": 1,
                                    "events": [{"id": "evt_1", "description": "door", "entities": {"present": []}}],
                                }
                            ]
                        },
                    }
                },
            )
            proj.write_json(
                "graph/frames.json",
                {
                    "frames": [
                        {
                            "event_id": "evt_1",
                            "parent_beat_id": "beat_1",
                            "parent_scene_id": "scene_1",
                            "shot_description": "Interior flat",
                        },
                        {
                            "event_id": "evt_1",
                            "parent_beat_id": "beat_1",
                            "parent_scene_id": "scene_2",
                            "shot_description": "Blue door exterior",
                        },
                    ]
                },
            )
            graph = coalesce(proj)
            self.assertEqual(graph["stats"]["frames"], 2)
            self.assertEqual(graph["stats"]["orphan_frames"], 0)
            # each scene gets exactly one frame
            s1 = graph["scenes"][0]
            s2 = graph["scenes"][1]
            f1 = s1["beats"][0]["frames"]
            f2 = s2["beats"][0]["frames"]
            self.assertEqual(len(f1), 1)
            self.assertEqual(len(f2), 1)
            self.assertIn("Interior", f1[0]["shot_description"])
            self.assertIn("Blue door", f2[0]["shot_description"])
            # unique beat ids after normalize
            self.assertNotEqual(s1["beats"][0]["id"], s2["beats"][0]["id"])
            # prop moved out of cast present
            present = s1["beats"][0]["events"][0]["entities"]["present"]
            self.assertTrue(all(p.get("cast_id") != "prop_1" for p in present))
            # remarks present
            self.assertTrue(any(r["code"] == "prop_in_cast_slot" for r in graph["remarks"]))
            self.assertTrue((proj.resolve("graph/remarks.json")).is_file())


if __name__ == "__main__":
    unittest.main()
