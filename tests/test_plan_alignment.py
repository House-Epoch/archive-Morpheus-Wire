"""Tests for plan-fit: schemas, story_atom alias, DAG slices, hybrid frames, wiki parts."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from storyatom.graph.coalesce import coalesce
from storyatom.graph.normalize import (
    apply_cast_enrichment,
    normalize_cast_enrichment,
    normalize_frame,
    normalize_location_enrichment,
    normalize_scene_entities,
    normalize_story_doc,
    normalize_world_doc,
)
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

    def test_story_main_factions_and_excerpt_edges(self) -> None:
        story = normalize_story_doc(
            {
                "logline": "x",
                "time_span": "day",
                "narratives": [
                    {
                        "id": "nar_1",
                        "title": "Arc",
                        "synopsis": "s",
                        "edges": {
                            "locations": ["loc_1"],
                            "factions": ["fac_1"],
                            "cast": ["cast_1"],
                            "dialogue": {"in": [1, 0], "out": [1, 10]},
                        },
                    }
                ],
            }
        )
        edges = story["narratives"][0]["edges"]
        self.assertEqual(edges["main_locations"], ["loc_1"])
        self.assertEqual(edges["main_factions"], ["fac_1"])
        self.assertEqual(edges["factions"], ["fac_1"])
        self.assertEqual(edges["cast_age_state"][0]["cast_id"], "cast_1")
        self.assertEqual(edges["dialogue"][0]["in"], [1, 0])

    def test_location_boolean_no_becomes_null(self) -> None:
        enr = normalize_location_enrichment(
            {
                "location_id": "loc_9",
                "interior": "n/a",
                "exterior": {
                    "description": "Open timber pier over grey water.",
                    "sub_locations": [
                        {
                            "id": "subloc_pier",
                            "name": "pier face",
                            "north_view": "open water",
                            "west_view": "shoreline",
                            "east_view": "bay",
                            "south_view": "approach planks",
                        }
                    ]
                },
                "scale": {"enum": "city", "custom": None},
            }
        )
        self.assertIsNone(enr["interior"])
        self.assertEqual(enr["space_kind"], "exterior_only")
        self.assertEqual(enr["exterior"]["sub_locations"][0]["name"], "pier face")
        self.assertEqual(enr["exterior"]["description"], "Open timber pier over grey water.")

        enr_false = normalize_location_enrichment(
            {"location_id": "loc_8", "interior": False, "exterior": False}
        )
        self.assertIsNone(enr_false["interior"])
        self.assertIsNone(enr_false["exterior"])

    def test_phase3_location_prompt_is_per_sublocation(self) -> None:
        root = Path(__file__).resolve().parents[1]
        prompt = (root / "agent_prompts" / "location_prompt.md").read_text(encoding="utf-8")
        self.assertIn("per sub_location", prompt.lower())
        self.assertIn("north_view", prompt)
        self.assertIn("south_view", prompt)
        self.assertIn("northwest_view", prompt)
        self.assertIn("northeast_view", prompt)
        self.assertIn("visual objective", prompt.lower())
        agent = (root / "agent_prompts" / "location_agent.md").read_text(encoding="utf-8")
        self.assertEqual(prompt, agent)
        plan = (root / "Story Atom.md").read_text(encoding="utf-8")
        self.assertIn("per sub_location", plan)
        self.assertIn("north_view", plan)
        self.assertIn("northwest_view", plan)

    def test_frame_interaction_with_and_focal_length(self) -> None:
        frame = normalize_frame(
            {
                "shot_description": "Wide on the pier.",
                "camera": {
                    "angle": "low",
                    "focus": "compass",
                    "focal_length": "35mm",
                    "facing_direction": "northeast",
                },
                "visible": {
                    "cast_age_state": [
                        {
                            "cast_id": "cast_1",
                            "age_id": "age_1",
                            "state_id": "state_1",
                            "action": "holds compass",
                            "depth": "foreground",
                            "facing": "north",
                            "pose": "leaning",
                            "interaction_with": {
                                "cast": "cast_2",
                                "environment": "fog",
                                "prop": "prop_1",
                            },
                        }
                    ],
                    "prop_state": [{"prop_id": "prop_1", "state_id": "state_active"}],
                },
            },
            parent_scene_id="scene_001",
            parent_beat_id="beat_scene_001_001",
            event_id_str="evt_beat_scene_001_001_001",
        )
        self.assertEqual(frame["camera"]["focal_length"], "35mm")
        self.assertEqual(frame["camera"]["facing_direction"], "northeast")
        self.assertEqual(frame["camera"]["sublocation_view"]["field"], "northeast_view")
        cfd = frame["camera_facing_direction"]
        self.assertEqual(cfd["direction"], "northeast")
        self.assertEqual(cfd["view"], "northeast_view")
        cast = frame["visible"]["cast_age_state"][0]
        self.assertEqual(cast["position"]["ground_depth"], "foreground")
        self.assertEqual(cast["position"]["depth"], "foreground")
        self.assertEqual(cast["position"]["facing"], "north")
        self.assertEqual(cast["interaction_with"]["cast"], ["cast_2"])
        self.assertEqual(cast["interaction_with"]["prop"], ["prop_1"])
        self.assertEqual(frame["props_visible"][0]["prop_id"], "prop_1")

    def test_frame_camera_edges_sublocation_directional_view(self) -> None:
        from storyatom.graph.slice import map_frame_from_parents

        visual = {
            "shot_description": "Low angle toward the hall doorway.",
            "camera": {"angle": "low", "focus": "door", "facing_direction": "north"},
            "visible": {"cast_age_state": [], "prop_state": []},
        }
        event = {
            "id": "evt_beat_scene_001_001_001",
            "description": "Lila enters the kitchen.",
            "interior": {"sub_location": {"id": "subloc_kitchen", "name": "kitchen"}},
            "exterior": None,
            "edges": {},
        }
        beat = {
            "id": "beat_scene_001_001",
            "main_location_id": "loc_1",
            "time_of_day": "night",
        }
        loc_enr = {
            "location_id": "loc_1",
            "interior": {
                "sub_locations": [
                    {
                        "id": "subloc_kitchen",
                        "name": "kitchen",
                        "northwest_view": "coat rail corner",
                        "north_view": "Door to hall with scuffed paint",
                        "northeast_view": "upper cabinets",
                        "southeast_view": "sink counter",
                        "south_view": "table and chairs",
                        "southwest_view": "alley window",
                    }
                ]
            },
            "exterior": None,
        }
        frame = normalize_frame(
            visual,
            parent_scene_id="scene_001",
            parent_beat_id="beat_scene_001_001",
            event_id_str="evt_beat_scene_001_001_001",
        )
        mapped = map_frame_from_parents(
            frame,
            event=event,
            beat=beat,
            parent_scene_id="scene_001",
            parent_beat_id="beat_scene_001_001",
            event_id="evt_beat_scene_001_001_001",
            location_enrichment=loc_enr,
        )
        self.assertEqual(mapped["camera"]["facing_direction"], "north")
        edge = mapped["camera"]["sublocation_view"]
        self.assertEqual(edge["field"], "north_view")
        self.assertEqual(edge["description"], "Door to hall with scuffed paint")
        self.assertEqual(edge["sub_location_id"], "subloc_kitchen")
        self.assertEqual(edge["zone"], "interior")
        # First-class graph edge
        cfd = mapped["camera_facing_direction"]
        self.assertEqual(cfd["direction"], "north")
        self.assertEqual(cfd["view"], "north_view")
        self.assertEqual(cfd["description"], "Door to hall with scuffed paint")
        self.assertEqual(cfd["sub_location"]["id"], "subloc_kitchen")
        self.assertEqual(cfd["zone"], "interior")
        self.assertEqual(cfd["main_location_id"], "loc_1")
        self.assertEqual(mapped["edges"]["camera_facing_direction"]["view"], "north_view")
        self.assertEqual(mapped["time_of_day"], "night")
        self.assertEqual(
            mapped["assigned_by_beat"]["interior"]["sub_location"]["id"],
            "subloc_kitchen",
        )

    def test_frame_camera_facing_direction_accepts_view_selection(self) -> None:
        """Agent may emit camera_facing_direction.view as a sublocation view selection."""
        from storyatom.graph.slice import map_frame_from_parents

        visual = {
            "shot_description": "Rack toward the alley window.",
            "camera": {"angle": "eye level", "focus": "window", "focal_length": "50mm"},
            "camera_facing_direction": {
                "view": "southwest_view",
                "direction": "southwest",
            },
            "visible": {"cast_age_state": [], "prop_state": []},
        }
        event = {
            "id": "evt_beat_scene_001_001_002",
            "description": "Lila looks to the window.",
            "interior": {"sub_location": {"id": "subloc_kitchen", "name": "kitchen"}},
            "exterior": None,
            "edges": {},
        }
        beat = {
            "id": "beat_scene_001_001",
            "main_location_id": "loc_1",
            "time_of_day": "dawn",
        }
        loc_enr = {
            "location_id": "loc_1",
            "interior": {
                "sub_locations": [
                    {
                        "id": "subloc_kitchen",
                        "name": "kitchen",
                        "northwest_view": "coat rail",
                        "north_view": "door",
                        "northeast_view": "cabinets",
                        "southeast_view": "sink",
                        "south_view": "table",
                        "southwest_view": "alley window glass and brick sill",
                    }
                ]
            },
            "exterior": None,
        }
        frame = normalize_frame(
            visual,
            parent_scene_id="scene_001",
            parent_beat_id="beat_scene_001_001",
            event_id_str="evt_beat_scene_001_001_002",
        )
        mapped = map_frame_from_parents(
            frame,
            event=event,
            beat=beat,
            parent_scene_id="scene_001",
            parent_beat_id="beat_scene_001_001",
            event_id="evt_beat_scene_001_001_002",
            location_enrichment=loc_enr,
        )
        cfd = mapped["camera_facing_direction"]
        self.assertEqual(cfd["direction"], "southwest")
        self.assertEqual(cfd["view"], "southwest_view")
        self.assertEqual(cfd["description"], "alley window glass and brick sill")
        self.assertEqual(mapped["camera"]["facing_direction"], "southwest")
        self.assertEqual(mapped["camera"]["sublocation_view"]["field"], "southwest_view")

    def test_location_legacy_west_east_fold_into_diagonals(self) -> None:
        enr = normalize_location_enrichment(
            {
                "location_id": "loc_legacy",
                "interior": {
                    "sub_locations": [
                        {
                            "id": "subloc_room",
                            "name": "room",
                            "north_view": "door",
                            "south_view": "window wall",
                            "west_view": "bookshelf wall",
                            "east_view": "fireplace",
                        }
                    ]
                },
                "exterior": None,
            }
        )
        sub = enr["interior"]["sub_locations"][0]
        for key in (
            "northwest_view",
            "north_view",
            "northeast_view",
            "southeast_view",
            "south_view",
            "southwest_view",
        ):
            self.assertIn(key, sub)
            self.assertTrue(sub[key])
        self.assertEqual(sub["northwest_view"], "bookshelf wall")
        self.assertEqual(sub["southwest_view"], "bookshelf wall")
        self.assertEqual(sub["northeast_view"], "fireplace")
        self.assertEqual(sub["southeast_view"], "fireplace")

    def test_scene_main_location_singular_alias(self) -> None:
        ent = normalize_scene_entities(
            {
                "cast_age_state": [{"cast_id": "cast_1"}],
                "main_location": "loc_3",
                "prop_state": [{"prop_id": "prop_1"}],
            }
        )
        self.assertEqual(ent["main_locations"], ["loc_3"])

        ent_obj = normalize_scene_entities(
            {
                "cast_age_state": [{"cast_id": "cast_1"}],
                "main_location": {"id": "loc_3", "name": "Room"},
                "prop_state": [{"prop_id": "prop_1"}],
            }
        )
        self.assertEqual(ent_obj["main_locations"], ["loc_3"])

    def test_world_genotype_color_nesting(self) -> None:
        doc = normalize_world_doc(
            {
                "world": {"era": "now", "advancements": "tech", "species": {"enum": ["human"], "custom": []}},
                "cast": [
                    {
                        "id": "cast_1",
                        "name": "A",
                        "genotype": {"gender": "female", "eyes": "brown", "hair": "black", "skin": "olive"},
                        "ages": [{"id": "age_1", "label": "adult"}],
                    }
                ],
                "locations": [
                    {
                        "id": "loc_1",
                        "name": "Pier",
                        "description": "wooden pier",
                        "interior": "n/a",
                        "exterior": {
                            "sub_locations": [
                                {
                                    "id": "subloc_pier_face",
                                    "name": "face",
                                    "north_view": "water",
                                    "west_view": "town",
                                    "east_view": "bay",
                                    "south_view": "street",
                                }
                            ]
                        },
                        "scale": {"enum": "city", "custom": None},
                    }
                ],
                "props": [],
                "factions": [],
            }
        )
        color = doc["cast"][0]["genotype"]["color"]
        self.assertEqual(color["eyes"], "brown")
        self.assertIsNone(doc["locations"][0]["interior"])
        # Phase 1 strips views — scaffold is name+id only
        sub = doc["locations"][0]["exterior"]["sub_locations"][0]
        self.assertEqual(sub["id"], "subloc_pier_face")
        self.assertEqual(sub["name"], "face")
        self.assertNotIn("north_view", sub)

    def test_story_hoists_wrapped_story_key(self) -> None:
        """Phase 2 wire is flat; models sometimes wrap under {story:{…}}."""
        story = normalize_story_doc(
            {
                "story": {
                    "logline": "Wrapped logline.",
                    "time_span": "one day",
                    "narratives": [{"id": "nar_1", "title": "Arc", "synopsis": "s", "edges": {}}],
                    "dialogue": [],
                }
            }
        )
        self.assertEqual(story.get("logline"), "Wrapped logline.")
        self.assertEqual(story.get("time_span"), "one day")
        self.assertEqual(len(story.get("narratives") or []), 1)
        self.assertNotIn("story", story)

        # Top-level wins when both present
        mixed = normalize_story_doc(
            {
                "logline": "Top logline.",
                "story": {"logline": "Nested should not win.", "time_span": "week"},
            }
        )
        self.assertEqual(mixed.get("logline"), "Top logline.")
        self.assertEqual(mixed.get("time_span"), "week")

    def test_age_id_contract_world_id_enrich_age_id_merge(self) -> None:
        """World ages[].id ↔ enrich ages[].age_id; states hang under matched age."""
        world = normalize_world_doc(
            {
                "world": {"era": "now", "advancements": "tech", "species": {"enum": ["human"], "custom": []}},
                "cast": [
                    {
                        "id": "cast_1",
                        "name": "A",
                        "genotype": {"gender": "female", "eyes": "brown", "hair": "black", "skin": "olive"},
                        # accept age_id alias on world input → normalize to id
                        "ages": [{"age_id": "age_1", "label": "adult", "years": 30}],
                    }
                ],
                "locations": [],
                "props": [],
                "factions": [],
            }
        )
        age = world["cast"][0]["ages"][0]
        self.assertEqual(age.get("id"), "age_1")
        self.assertNotIn("age_id", age)
        self.assertNotIn("states", age)

        enr = normalize_cast_enrichment(
            {
                "cast_id": "cast_1",
                # accept id alias on enrich → normalize to age_id
                "ages": [
                    {
                        "id": "age_1",
                        "states": [
                            {
                                "state_id": "state_home",
                                "label": "at home",  # legacy alias → name
                                "wardrobe": {"custom": {"headware": "bare head", "top": "t", "bottoms": "b", "footware": "f"}},
                                "physiological": {
                                    "hair": {"style": "s", "length": "l"},
                                    "stature": {"height": "h", "build": "b"},
                                    "facial": {"head_shape": "o", "jaw": "j", "ears": "e", "eyes": "y", "brow": "w"},
                                    "voice": {"timbre": "t", "pitch": "p", "delivery": "d"},
                                },
                            }
                        ],
                    }
                ],
            }
        )
        self.assertEqual(enr["ages"][0]["age_id"], "age_1")
        st0 = enr["ages"][0]["states"][0]
        self.assertEqual(st0["id"], "state_home")
        self.assertEqual(st0["name"], "at home")
        self.assertEqual(st0["label"], "at home")  # mirrored alias

        merged = apply_cast_enrichment(world["cast"][0], enr)
        self.assertEqual(merged["ages"][0]["id"], "age_1")
        self.assertEqual(len(merged["ages"][0]["states"]), 1)
        self.assertEqual(merged["ages"][0]["states"][0]["id"], "state_home")
        self.assertEqual(merged["ages"][0]["states"][0]["name"], "at home")

        # Unmatched enrich ages must not become world ages when world already declared ages
        remarks: list = []
        typo = apply_cast_enrichment(
            world["cast"][0],
            {
                "cast_id": "cast_1",
                "ages": [
                    {
                        "age_id": "age_typo",
                        "states": [{"id": "state_x", "name": "x"}],
                    }
                ],
            },
            remarks=remarks,
        )
        # The typo still must not become a canonical age node...
        self.assertEqual([a["id"] for a in typo["ages"]], ["age_1"])
        # ...but its states must survive. This used to delete them — a whole
        # character's wardrobe, over a spelling, reported as a warning. With one
        # declared age and nothing already under it there is exactly one place
        # they can belong, so attaching them is a fact rather than a guess.
        self.assertEqual([s["id"] for s in typo["ages"][0]["states"]], ["state_x"])
        self.assertTrue(any(r.get("code") == "cast_enrich_ages_folded" for r in remarks))
        self.assertFalse(
            any(r.get("code") == "cast_enrich_unmatched_ages_dropped" for r in remarks),
            "states were discarded rather than folded onto the sole declared age",
        )

        # Empty world ages: allow one default from enrich
        remarks2: list = []
        empty_world_cast = {
            "id": "cast_2",
            "name": "B",
            "genotype": {},
            "ages": [],
        }
        with_default = apply_cast_enrichment(
            empty_world_cast,
            {
                "cast_id": "cast_2",
                "ages": [
                    {"age_id": "age_default", "states": [{"id": "state_a", "name": "a"}]},
                    {"age_id": "age_extra", "states": [{"id": "state_b", "name": "b"}]},
                ],
            },
            remarks=remarks2,
        )
        self.assertEqual([a["id"] for a in with_default["ages"]], ["age_default"])
        self.assertTrue(any(r.get("code") == "cast_enrich_extra_ages_dropped" for r in remarks2))

    def test_pointer_id_rejects_dict_stringification(self) -> None:
        from storyatom.graph.normalize import normalize_cast_age_state

        ptr = normalize_cast_age_state(
            {"cast_id": "cast_1", "age_id": {"id": "age_1"}, "state_id": {"id": "state_home"}}
        )
        self.assertEqual(ptr["age_id"], "age_1")
        self.assertEqual(ptr["state_id"], "state_home")
        bad = normalize_cast_age_state({"cast_id": "cast_1", "age_id": ["age_1"]})
        self.assertIsNone(bad["age_id"])

    def test_world_hoists_nested_entities_out_of_world_object(self) -> None:
        """LLM often nests cast/locations/props inside world — must not zero the wiki."""
        doc = normalize_world_doc(
            {
                "world": {
                    "era": "now",
                    "advancements": "tech",
                    "principles": [{"tag": "p", "description": "d"}],
                    "species": {"enum": ["human"], "custom": []},
                    "cast": [
                        {
                            "id": "cast_lyra",
                            "name": "Lyra",
                            "genotype": {"gender": "female", "eyes": "gold", "hair": "fur", "skin": "gold"},
                            "ages": [{"id": "age_1", "label": "adolescent"}],
                        }
                    ],
                    "locations": [
                        {
                            "id": "loc_shop",
                            "name": "Petey's shop",
                            "description": "tailor shop",
                            "interior": {"sub_locations": [{"id": "subloc_floor", "name": "shop floor"}]},
                            "exterior": None,
                        }
                    ],
                    "props": [{"id": "prop_tape", "name": "tape", "function": "measure", "operation": "pull"}],
                    "factions": [{"id": "fac_1", "name": "Coalition", "description": "alliance"}],
                },
                "cast": [],
                "locations": [],
            }
        )
        self.assertEqual(len(doc["cast"]), 1)
        self.assertEqual(doc["cast"][0]["id"], "cast_lyra")
        self.assertEqual(doc["cast"][0]["genotype"]["color"]["eyes"], "gold")
        self.assertEqual(len(doc["locations"]), 1)
        self.assertEqual(doc["locations"][0]["id"], "loc_shop")
        self.assertEqual(len(doc["props"]), 1)
        self.assertEqual(len(doc["factions"]), 1)
        # Nested copies removed from world bible object
        inner = doc["world"]
        self.assertNotIn("cast", inner)
        self.assertNotIn("locations", inner)
        self.assertNotIn("props", inner)
        self.assertNotIn("factions", inner)
        self.assertEqual(inner.get("era"), "now")

    def test_world_prompt_matches_northstar_scaffold(self) -> None:
        root = Path(__file__).resolve().parents[1]
        prompt = (root / "agent_prompts" / "world_prompt.md").read_text(encoding="utf-8")
        self.assertIn("only `name` and `id`", prompt)
        self.assertIn("Do NOT write", prompt)
        self.assertIn("north_view", prompt)
        example = (root / "schemas" / "world_graph_example.json").read_text(encoding="utf-8")
        self.assertIn("subloc_kitchen", example)
        self.assertNotIn("north_view", example)


if __name__ == "__main__":
    unittest.main()
