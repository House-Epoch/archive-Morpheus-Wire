"""Slice 0 diagnostic: prove the legacy package path preserves source-coordinate lineage."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.graph.coalesce import coalesce
from storyatom.ingest.excerpts import ExcerptRegistry
from storyatom.ingest.multi import ingest_files
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject


class BaselineLineageTraceTests(unittest.TestCase):
    def test_source_coordinate_reaches_story_scene_event_frame_and_package(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "lantern.txt"
            exact = "Keep it lit until dawn."
            source.write_text(f"Mara raises the lantern.\n{exact}\nIvo takes it.\n", encoding="utf-8")
            project = SandboxProject.create(root / "sandboxes", "lineage", creative_freedom="strict")
            ingest_files(project, [source], max_bytes=1_000_000)

            grid = project.read_json(P.SOURCE_GRID_JSON)
            self.assertEqual(grid["lines"][1]["text"], exact)
            registry = ExcerptRegistry()
            ref = registry.register("dg", [2, 0], [2, len(exact)], text=exact)
            project.write_json(P.SOURCE_EXCERPTS, registry.to_dict())
            excerpt = {"cat": "dg", "token": ref.token, "in": [2, 0], "out": [2, len(exact)]}

            project.write_json(
                P.GRAPH_WORLD,
                {
                    "world": {"era": "night watch", "advancements": "low", "principles": [], "species": {}},
                    "locations": [{"id": "loc_watchhouse", "name": "Watchhouse", "description": "entry"}],
                    "factions": [],
                    "cast": [
                        {"id": "cast_mara", "name": "Mara", "genotype": {}, "ages": [{"id": "age_adult", "label": "adult"}], "relations": []},
                        {"id": "cast_ivo", "name": "Ivo", "genotype": {}, "ages": [{"id": "age_adult_ivo", "label": "adult"}], "relations": []},
                    ],
                    "props": [{"id": "prop_lantern", "name": "Lantern"}],
                    "assumptions": [],
                },
            )
            dialogue_line = {
                "order": 1,
                "speaker_id": "cast_mara",
                "speaker_name": "Mara",
                "cast_age_state": {"cast_id": "cast_mara", "age_id": "age_adult", "state_id": None},
                "line": exact,
                "excerpt": excerpt,
            }
            project.write_json(
                P.GRAPH_STORY,
                {
                    "logline": "Mara transfers a duty to Ivo.",
                    "time_span": "one minute",
                    "narratives": [{"id": "nar_duty", "title": "Duty", "synopsis": "A handoff", "edges": {}}],
                    "dialogue": [dialogue_line],
                    "key_events": [],
                    "assumptions": [],
                },
            )
            project.write_json(P.GRAPH_ENTITIES, {"cast": {}, "locations": {}, "props": {}})
            project.write_json(
                P.GRAPH_SCENES,
                {
                    "scenes": [
                        {
                            "id": "scene_001",
                            "number": 1,
                            "title": "The Handoff",
                            "summary": "Mara warns Ivo.",
                            "narrative_edges": ["nar_duty"],
                            "entities": {"cast": ["cast_mara", "cast_ivo"], "locations": ["loc_watchhouse"], "props": ["prop_lantern"]},
                            "dialogue_block": [dialogue_line],
                        }
                    ]
                },
            )
            project.write_json(
                P.GRAPH_BEATS,
                {
                    "by_scene": {
                        "scene_001": {
                            "parent_scene_id": "scene_001",
                            "beats": [
                                {
                                    "id": "beat_scene_001_001",
                                    "order": 1,
                                    "dialogue_present": True,
                                    "dialogue_block": [dialogue_line],
                                    "events": [
                                        {
                                            "id": "evt_beat_scene_001_001_001",
                                            "description": "Mara speaks before the handoff.",
                                            "dialogue_block": [dialogue_line],
                                            "edges": {"dialogue": [dialogue_line]},
                                            "entities": {"present": {"cast_age_state": [], "prop_state": []}},
                                        }
                                    ],
                                }
                            ],
                        }
                    }
                },
            )
            project.write_json(
                P.GRAPH_FRAMES,
                {
                    "frames": [
                        {
                            "id": "frame_evt_beat_scene_001_001_001_001",
                            "event_id": "evt_beat_scene_001_001_001",
                            "parent_beat_id": "beat_scene_001_001",
                            "parent_scene_id": "scene_001",
                            "shot_description": "Mara speaks across the lantern.",
                            "camera": {"angle": "eye level", "focus": "Mara", "facing_direction": "north"},
                            "dialogue_edges": [dialogue_line],
                        }
                    ]
                },
            )

            graph = coalesce(project)
            projection = graph["compatibility_projection"]
            self.assertEqual(projection["story"]["dialogue"][0]["excerpt"]["text"], exact)
            scene = projection["scenes"][0]
            self.assertEqual(scene["dialogue_block"][0]["excerpt"]["text"], exact)
            beat = scene["beats"][0]
            self.assertEqual(beat["dialogue_block"][0]["excerpt"]["text"], exact)
            self.assertEqual(beat["events"][0]["dialogue_block"][0]["excerpt"]["text"], exact)
            self.assertEqual(beat["frames"][0]["dialogue_edges"][0]["excerpt"]["text"], exact)
            self.assertEqual(project.read_json(P.SOURCE_EXCERPTS)["entries"][ref.token]["text"], exact)


if __name__ == "__main__":
    unittest.main()
