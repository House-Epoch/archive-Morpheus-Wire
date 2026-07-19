"""Unit tests — no live LLM calls."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.graph.coalesce import coalesce
from storyatom.ingest.grid import SourceGrid
from storyatom.ingest.multi import ingest_files
from storyatom.sandbox.paths import is_under_sandbox
from storyatom.sandbox.project import SandboxError, SandboxProject
from storyatom.wiki.model import build_wiki_model
from storyatom.wiki.pdf_render import render_wiki_pdf


class GridTests(unittest.TestCase):
    def test_grid_coordinates(self):
        g = SourceGrid()
        g.add_text("a.txt", "hello\n  indented")
        self.assertEqual(len(g.lines), 2)
        self.assertEqual(g.lines[0].line, 1)
        self.assertEqual(g.lines[1].indent, 2)
        text = g.format_for_prompt()
        self.assertIn("L1|i0| hello", text)
        self.assertIn("L2|i2| indented", text)

    def test_path_guard(self):
        self.assertTrue(is_under_sandbox("graph/project_graph.json"))
        self.assertFalse(is_under_sandbox("../etc/passwd"))
        self.assertFalse(is_under_sandbox("/abs"))


class SandboxTests(unittest.TestCase):
    def test_create_ingest_package(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sample = root / "story.txt"
            sample.write_text("Once upon a time.\n\"Hi,\" said Ada.\n", encoding="utf-8")
            proj = SandboxProject.create(root / "sb", "demo", creative_freedom="strict")
            ingest_files(proj, [sample], max_bytes=1_000_000)
            self.assertTrue(proj.exists("source/source_grid.json"))
            # minimal phase stubs for package
            proj.write_json(
                "graph/world.json",
                {
                    "world": {"era": "now", "advancements": "low", "principles": [], "species": {}},
                    "locations": [{"id": "loc_01", "name": "Town", "description": "small"}],
                    "factions": [],
                    "cast": [
                        {
                            "id": "cast_ada",
                            "name": "Ada",
                            "genotype": {"gender": "female", "eyes": "brown", "hair": "black", "skin": "tan", "species": "human"},
                            "ages": [{"id": "age_1", "label": "adult", "approx": "30"}],
                            "relations": [],
                        }
                    ],
                    "props": [],
                    "assumptions": [],
                },
            )
            proj.write_json(
                "graph/story.json",
                {
                    "logline": "Ada says hi",
                    "time_span": "one day",
                    "narratives": [{"id": "nar_1", "title": "Greeting", "synopsis": "Ada greets", "edges": {"cast": ["cast_ada"], "props": [], "locations": ["loc_01"], "factions": []}}],
                    "dialogue": [],
                    "key_events": [],
                    "assumptions": [],
                },
            )
            proj.write_json("graph/entities.json", {"cast": {}, "locations": {}, "props": {}})
            proj.write_json(
                "graph/scenes.json",
                {
                    "scenes": [
                        {
                            "id": "scene_001",
                            "number": 1,
                            "title": "Greeting",
                            "summary": "Ada greets",
                            "narrative_edges": ["nar_1"],
                            "entities": {"cast": ["cast_ada"], "locations": ["loc_01"], "props": []},
                            "excerpts": {},
                        }
                    ]
                },
            )
            proj.write_json(
                "graph/beats.json",
                {
                    "by_scene": {
                        "scene_001": {
                            "parent_scene_id": "scene_001",
                            "beats": [
                                {
                                    "id": "beat_scene_001_001",
                                    "order": 1,
                                    "tension": {"emotional": "calm", "pace": "slow"},
                                    "time_of_day": "day",
                                    "events": [
                                        {
                                            "id": "evt_1",
                                            "description": "Ada speaks",
                                            "entities": {"present": [], "interactions": ""},
                                            "edges": {},
                                        }
                                    ],
                                }
                            ],
                        }
                    }
                },
            )
            proj.write_json(
                "graph/frames.json",
                {
                    "frames": [
                        {
                            "event_id": "evt_1",
                            "parent_beat_id": "beat_scene_001_001",
                            "parent_scene_id": "scene_001",
                            "shot_description": "Medium shot of Ada greeting.",
                            "camera": {"angle": "eye level", "focus": "Ada"},
                        }
                    ]
                },
            )
            graph = coalesce(proj)
            self.assertEqual(graph["format"], "storyatom.story_atom/v1")
            self.assertTrue(proj.exists("graph/project_graph.json"))
            self.assertTrue(proj.exists("graph/story_atom.json"))
            wiki = build_wiki_model(graph)
            pdf = render_wiki_pdf(wiki, proj.resolve("wiki/project_wiki.pdf"))
            self.assertTrue(pdf.is_file())
            self.assertTrue(pdf.read_bytes()[:4] == b"%PDF")

    def test_reject_escape(self):
        with tempfile.TemporaryDirectory() as td:
            proj = SandboxProject.create(Path(td), "x")
            with self.assertRaises(SandboxError):
                proj.resolve("../outside.txt")


if __name__ == "__main__":
    unittest.main()
