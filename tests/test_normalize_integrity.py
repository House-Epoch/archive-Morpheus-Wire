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
    apply_location_geography,
    extract_cast_ids,
    extract_prop_ids,
    format_dialogue_block_text,
    normalize_beats_for_scene,
    normalize_cast_age_state,
    normalize_dialogue_block,
    normalize_event_space,
    normalize_frame,
    normalize_location_enrichment,
    normalize_prop_state,
    normalize_scene_entities,
    remap_frame_parents,
)
from storyatom.graph.slice import map_frame_from_parents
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
        self.assertEqual(present[0]["age_id"], "age_1")
        self.assertEqual(present[0]["state_id"], "state_1")
        self.assertIn("prop_1", b["events"][0]["entities"]["props_present"])
        prop_states = b["events"][0]["entities"]["prop_state"]
        self.assertTrue(any(p.get("prop_id") == "prop_1" for p in prop_states))
        self.assertTrue(any(r["code"] == "prop_in_cast_slot" for r in remarks))
        self.assertEqual(id_map["scene_001::beat_1"], "beat_scene_001_001")

    def test_cast_age_state_and_prop_state_pointers(self):
        cas = normalize_cast_age_state(
            {"cast_id": "cast_1", "age_id": "age_1", "state_id": "state_on_duty"}
        )
        self.assertEqual(cas["cast_id"], "cast_1")
        self.assertEqual(cas["state_id"], "state_on_duty")
        self.assertIsNone(normalize_cast_age_state({"cast_id": "prop_1"}))

        ps = normalize_prop_state({"prop_id": "prop_1", "state_id": "state_open"})
        self.assertEqual(ps["prop_id"], "prop_1")
        self.assertEqual(normalize_prop_state("prop_2")["state_id"], None)

        ent = normalize_scene_entities(
            {
                "cast_age_state": [{"cast_id": "cast_1", "age_id": "age_1", "state_id": "state_1"}],
                "prop_state": [{"prop_id": "prop_1", "state_id": "state_a"}],
                "main_locations": ["loc_1"],
            }
        )
        self.assertEqual(ent["cast_age_state"][0]["state_id"], "state_1")
        self.assertEqual(ent["prop_state"][0]["prop_id"], "prop_1")
        self.assertEqual(ent["main_locations"], ["loc_1"])
        self.assertEqual(ent["locations"], ["loc_1"])
        self.assertEqual(extract_cast_ids(ent["cast_age_state"]), ["cast_1"])
        self.assertEqual(extract_prop_ids(ent["prop_state"]), ["prop_1"])

        # Nested present shape from schema example
        remarks = []
        doc = normalize_beats_for_scene(
            "scene_002",
            {
                "beats": [
                    {
                        "id": "beat_1",
                        "order": 1,
                        "events": [
                            {
                                "id": "evt_1",
                                "description": "uses compass",
                                "entities": {
                                    "present": {
                                        "cast_age_state": [
                                            {
                                                "cast_id": "cast_1",
                                                "age_id": "age_1",
                                                "state_id": "state_on_duty",
                                            }
                                        ],
                                        "prop_state": [
                                            {
                                                "prop_id": "prop_1",
                                                "state_id": "state_compass_active",
                                            }
                                        ],
                                    }
                                },
                            }
                        ],
                    }
                ]
            },
            remarks,
        )
        ents = doc["beats"][0]["events"][0]["entities"]
        self.assertEqual(ents["cast_age_state"][0]["state_id"], "state_on_duty")
        self.assertEqual(ents["prop_state"][0]["state_id"], "state_compass_active")

        frame = normalize_frame(
            {
                "visible": {
                    "cast_age_state": [
                        {
                            "cast_id": "cast_1",
                            "age_id": "age_1",
                            "state_id": "state_on_duty",
                            "action": "holds compass",
                        }
                    ],
                    "prop_state": [{"prop_id": "prop_1", "state_id": "state_compass_active"}],
                },
                "dialogue_block": [
                    {
                        "order": 1,
                        "speaker_id": "cast_1",
                        "speaker_name": "Lila",
                        "line": "Here.",
                    }
                ],
            },
            parent_scene_id="scene_002",
            parent_beat_id="beat_scene_002_001",
            event_id_str="evt_beat_scene_002_001_001",
        )
        self.assertEqual(frame["visible"]["cast_age_state"][0]["cast_id"], "cast_1")
        self.assertEqual(frame["visible"]["prop_state"][0]["prop_id"], "prop_1")
        self.assertEqual(frame["dialogue_block"][0]["cast_age_state"]["cast_id"], "cast_1")

    def test_event_space_and_frame_assigned_by_beat(self):
        spaced = normalize_event_space(
            {
                "exterior": {
                    "sub_location": {"id": "subloc_pier_face", "name": "pier face"}
                },
                "interior": None,
            }
        )
        self.assertEqual(spaced["exterior"]["sub_location"]["id"], "subloc_pier_face")
        self.assertIsNone(spaced["interior"])

        remarks = []
        doc = normalize_beats_for_scene(
            "scene_003",
            {
                "beats": [
                    {
                        "order": 1,
                        "main_location_id": "loc_3",
                        "events": [
                            {
                                "description": "on pier",
                                "exterior": {
                                    "sub_location": {
                                        "id": "subloc_pier_face",
                                        "name": "pier face",
                                    }
                                },
                                "entities": {
                                    "present": {
                                        "cast_age_state": [
                                            {
                                                "cast_id": "cast_1",
                                                "age_id": "age_1",
                                                "state_id": "state_1",
                                            }
                                        ],
                                        "prop_state": [],
                                    }
                                },
                            }
                        ],
                    }
                ]
            },
            remarks,
        )
        ev = doc["beats"][0]["events"][0]
        self.assertEqual(ev["exterior"]["sub_location"]["name"], "pier face")
        self.assertEqual(doc["beats"][0]["main_location_id"], "loc_3")

        mapped = map_frame_from_parents(
            {"shot_description": "Wide on fog pier", "visible": {"cast_age_state": [], "prop_state": []}},
            event=ev,
            beat=doc["beats"][0],
            parent_scene_id="scene_003",
            parent_beat_id=doc["beats"][0]["id"],
            event_id=ev["id"],
        )
        self.assertEqual(mapped["assigned_by_beat"]["main_location_id"], "loc_3")
        self.assertEqual(
            mapped["assigned_by_beat"]["exterior"]["sub_location"]["id"],
            "subloc_pier_face",
        )


class LocationOptionalTests(unittest.TestCase):
    def test_exterior_only_null_interior_legacy_string(self):
        """Legacy flat string exterior still normalizes; hierarchical views preferred."""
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
        self.assertIsInstance(enr["exterior"], dict)
        subs = enr["exterior"]["sub_locations"]
        self.assertEqual(len(subs), 1)
        self.assertIn("north_view", subs[0])
        self.assertEqual(subs[0]["north_view"], "Fog pier")

    def test_hierarchical_sub_locations_and_views(self):
        enr = normalize_location_enrichment(
            {
                "interior": {
                    "sub_locations": [
                        {
                            "id": "subloc_kitchen",
                            "name": "kitchen",
                            "north_view": "Door to hall",
                            "west_view": "Window to alley",
                            "east_view": "Counter and sink",
                            "south_view": "Table and chairs",
                        }
                    ]
                },
                "exterior": {
                    "sub_locations": [
                        {
                            "name": "front yard",
                            "north_view": "Street",
                            "south_view": "Front door",
                            "east_view": "Neighbor fence",
                            "west_view": "Driveway",
                        }
                    ]
                },
                "scale": {"enum": "home", "custom": None},
            },
            {"id": "loc_2", "name": "Lila's flat"},
        )
        self.assertEqual(enr["space_kind"], "mixed")
        self.assertEqual(enr["interior"]["sub_locations"][0]["id"], "subloc_kitchen")
        self.assertEqual(enr["exterior"]["sub_locations"][0]["name"], "front yard")
        self.assertEqual(enr["exterior"]["sub_locations"][0]["north_view"], "Street")
        # Legacy west/east fold into diagonals; all six directional keys present
        kitchen = enr["interior"]["sub_locations"][0]
        for key in (
            "northwest_view",
            "north_view",
            "northeast_view",
            "southeast_view",
            "south_view",
            "southwest_view",
        ):
            self.assertIn(key, kitchen)
        self.assertEqual(kitchen["northwest_view"], "Window to alley")
        self.assertEqual(kitchen["northeast_view"], "Counter and sink")
        self.assertEqual(enr["location_id"], "loc_2")
        self.assertIsNone(enr["scale"]["custom"])

    def test_apply_geography_and_wiki_views(self):
        merged = apply_location_geography(
            {"id": "loc_1", "name": "Flat", "description": "second floor"},
            {
                "interior": {
                    "sub_locations": [
                        {
                            "id": "subloc_kitchen",
                            "name": "kitchen",
                            "north_view": "hall door",
                            "west_view": "window",
                            "east_view": "sink",
                            "south_view": "table",
                        }
                    ]
                },
                "exterior": None,
                "scale": {"enum": "home", "custom": None},
            },
        )
        self.assertEqual(merged["interior"]["sub_locations"][0]["north_view"], "hall door")
        self.assertIsNone(merged["exterior"])
        graph = {
            "meta": {"name": "Loc", "project_id": "loc"},
            "world": {
                "era": "now",
                "advancements": "tech",
                "principles": [],
                "species": {},
                "cast": [],
                "locations": [merged],
                "props": [],
                "factions": [],
            },
            "story": {"logline": "x", "time_span": "1d", "narratives": []},
            "scenes": [],
            "stats": {"scenes": 0, "beats": 0, "frames": 0},
        }
        wiki = build_wiki_model(graph)
        loc_sec = next(s for s in wiki["sections"] if s["id"] == "locations")
        text = loc_sec["items"][0]["text"]
        self.assertIn("kitchen", text)
        self.assertIn("N:", text)
        self.assertIn("hall door", text)


class DialogueBlockTests(unittest.TestCase):
    def test_lettering_style_and_appearance_survive_normalization(self):
        """A comic panel's register must reach the graph.

        `normalize_dialogue_block` emitted a fixed six-key line, so the
        `balloon | caption | thought | whisper | burst | off_panel` vocabulary
        `pages.py` assigns was discarded on the way in — a live issue whose
        agent authored 28 balloons, 3 whispers and 3 bursts arrived carrying no
        style at all. `cast_age_state` went the same way, which is the pointer
        that says what the speaker looks like while saying it.
        """
        block = normalize_dialogue_block(
            [
                {
                    "speaker_id": "cast_kirya",
                    "speaker_name": "Kirya",
                    "line": "I told you the High Forest throws the best parties!",
                    "style": "balloon",
                    "cast_age_state": {
                        "cast_id": "cast_kirya",
                        "age_id": "age_kirya_young_adult",
                        "state_id": "state_party_dancer",
                    },
                },
                {"speaker_id": "cast_lyra", "speaker_name": "Lyra", "line": "Wait.", "style": "WHISPER"},
            ]
        )
        self.assertEqual(block[0]["style"], "balloon")
        self.assertEqual(block[0]["cast_age_state"]["state_id"], "state_party_dancer")
        # cased however the agent wrote it, stored lowercase
        self.assertEqual(block[1]["style"], "whisper")

    def test_a_line_without_a_style_gains_no_empty_key(self):
        """Film dialogue has no lettering, so it must not sprout a blank one."""
        block = normalize_dialogue_block(
            [{"speaker_id": "cast_1", "speaker_name": "Monday", "line": "This is a cult."}]
        )
        self.assertNotIn("style", block[0])
        self.assertNotIn("cast_age_state", block[0])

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
                            "interior": None,
                            "exterior": {
                                "sub_locations": [
                                    {
                                        "id": "subloc_pier_face",
                                        "name": "pier face",
                                        "north_view": "wet wood piles into fog",
                                        "west_view": "town shoreline",
                                        "east_view": "open bay",
                                        "south_view": "approach planks",
                                    }
                                ]
                            },
                            "scale": {"enum": "city", "custom": None},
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
