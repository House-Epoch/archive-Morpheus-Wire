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
    format_dialogue_block_text,
    normalize_beats_for_scene,
    normalize_dialogue_block,
    normalize_location_enrichment,
    remap_frame_parents,
)
from storyatom.wiki.model import build_wiki_model
from storyatom.wiki.pdf_render import render_wiki_pdf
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


class DialogueBlockTests(unittest.TestCase):
    def test_normalize_speaker_lines(self):
        block = normalize_dialogue_block(
            [
                {"speaker_id": "cast_1", "speaker_name": "Monday", "line": "This is a cult."},
                "TUESDAY: You are so cynical!",
            ],
            cast_name_by_id={"cast_1": "Monday"},
        )
        self.assertEqual(len(block), 2)
        self.assertEqual(block[0]["speaker_name"], "Monday")
        self.assertEqual(block[0]["line"], "This is a cult.")
        self.assertEqual(block[1]["speaker_name"], "TUESDAY")
        text = format_dialogue_block_text(block)
        self.assertIn("MONDAY:", text)
        self.assertIn("TUESDAY:", text)

    def test_beat_rollup_and_wiki_pdf_dialogue(self):
        remarks = []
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
                                "description": "They talk",
                                "entities": {"present": [{"cast_id": "cast_1"}]},
                                "edges": {
                                    "dialogue": [
                                        {
                                            "speaker_id": "cast_1",
                                            "speaker_name": "Monday",
                                            "line": "Fuck. This is a cult.",
                                        },
                                        {
                                            "speaker_id": "cast_2",
                                            "speaker_name": "Tuesday",
                                            "line": "Oh my god you are so cynical!",
                                        },
                                    ]
                                },
                            }
                        ],
                    }
                ]
            },
            remarks,
        )
        beat = doc["beats"][0]
        self.assertTrue(beat.get("dialogue_present"))
        self.assertEqual(len(beat.get("dialogue_block") or []), 2)
        self.assertEqual(len(beat["events"][0]["dialogue_block"]), 2)

        graph = {
            "meta": {"project_id": "t", "name": "Dialogue Test"},
            "world": {
                "era": "now",
                "advancements": "x",
                "principles": [],
                "cast": [
                    {"id": "cast_1", "name": "Monday", "genotype": {}},
                    {"id": "cast_2", "name": "Tuesday", "genotype": {}},
                ],
                "locations": [],
                "props": [],
                "factions": [],
            },
            "story": {"logline": "x", "narratives": [], "dialogue": []},
            "scenes": [
                {
                    "id": "scene_001",
                    "number": 1,
                    "title": "Couch",
                    "summary": "Talk",
                    "beats": [beat],
                }
            ],
            "stats": {},
        }
        wiki = build_wiki_model(graph)
        # Find dialogue item
        found = False
        for sec in wiki["sections"]:
            for item in sec.get("items") or []:
                if item.get("kind") == "dialogue" and "cult" in (item.get("text") or "").lower():
                    found = True
                    self.assertIn("MONDAY:", item["text"])
                    self.assertIn("TUESDAY:", item["text"])
        self.assertTrue(found, "wiki model missing speaker-blocked dialogue")

        with tempfile.TemporaryDirectory() as td:
            pdf_path = Path(td) / "wiki.pdf"
            render_wiki_pdf(wiki, pdf_path)
            self.assertTrue(pdf_path.is_file())
            self.assertTrue(pdf_path.read_bytes()[:4] == b"%PDF")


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
