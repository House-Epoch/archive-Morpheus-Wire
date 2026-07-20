"""Excerpt coordinate grid + ASCII token registry."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.ingest.excerpts import (
    ExcerptRegistry,
    expand_tokens_in_string,
    harvest_and_expand,
    parse_excerpt_token,
)
from storyatom.ingest.grid import SourceGrid
from storyatom.graph.normalize import normalize_scene_entities


class ExcerptSystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.grid = SourceGrid()
        self.grid.add_text(
            "story.txt",
            "alpha line\nbravo line\nTARGET dialogue here\ndelta line\nsecret-tail",
        )

    def test_parse_line_range_tokens(self) -> None:
        ref = parse_excerpt_token("dg:L3-L4")
        self.assertIsNotNone(ref)
        assert ref is not None
        self.assertEqual(ref.cat, "dg")
        self.assertEqual(ref.in_coord[0], 3)
        self.assertEqual(ref.out_coord[0], 4)

        ref2 = parse_excerpt_token("ds:L2")
        assert ref2 is not None
        self.assertEqual(ref2.in_coord[0], 2)
        self.assertEqual(ref2.out_coord[0], 2)

        ref3 = parse_excerpt_token("lr:[1,0]-[2,5]")
        assert ref3 is not None
        self.assertEqual(ref3.in_coord, [1, 0])
        self.assertEqual(ref3.out_coord, [2, 5])

    def test_register_and_expand_string(self) -> None:
        reg = ExcerptRegistry()
        ref = reg.register("dg", [3, 0], [3, 20], text=self.grid.resolve_range(3, 3))
        self.assertTrue(ref.token.startswith("dg:"))
        text = expand_tokens_in_string(f"Speaker said {ref.token} loudly", self.grid, reg)
        self.assertIn("TARGET dialogue here", text)
        self.assertNotIn(ref.token, text)

    def test_register_does_not_overwrite_different_excerpt(self) -> None:
        reg = ExcerptRegistry()
        a = reg.register("dg", [1, 0], [1, 5], token="dg:01")
        b = reg.register("dg", [3, 0], [3, 5], token="dg:01")
        self.assertEqual(a.token, "dg:01")
        self.assertNotEqual(b.token, "dg:01")
        self.assertEqual(reg.get("dg:01").in_coord[0], 1)

    def test_harvest_stamps_coords_without_expanding_prose(self) -> None:
        from storyatom.ingest.excerpts import harvest_and_stamp

        blob = {
            "dialogue": [
                {"in": [3, 0], "out": [3, 10], "cat": "dg"},
            ],
            "source_excerpt": "ds:L3",
            "note": "see ds:L1 for more",
        }
        stamped, reg = harvest_and_stamp(blob)
        self.assertTrue(reg.entries)
        dg = stamped["dialogue"][0]
        self.assertTrue(str(dg.get("token", "")).startswith("dg:"))
        self.assertEqual(dg.get("in"), [3, 0])
        # Bare token field becomes machine-readable object (not expanded prose)
        se = stamped["source_excerpt"]
        self.assertIsInstance(se, dict)
        self.assertEqual(se.get("in"), [3, 0])
        self.assertNotIn("TARGET", str(se))
        # Embedded tokens in longer prose stay as-is mid-pipeline
        self.assertIn("ds:L1", stamped["note"])

    def test_package_expand_resolves_text(self) -> None:
        blob = {
            "dialogue": [
                {"in": [3, 0], "out": [3, 10], "cat": "dg"},
            ],
            "source_excerpt": "ds:L3",
        }
        expanded, reg = harvest_and_expand(blob, self.grid)
        self.assertTrue(reg.entries)
        self.assertIn("TARGET", expanded["dialogue"][0].get("text") or "")

    def test_grid_excerpt_line_bounds_string(self) -> None:
        self.assertEqual(SourceGrid.excerpt_line_bounds("sn:L2-L4"), (2, 4))
        self.assertEqual(SourceGrid.excerpt_line_bounds({"in": [3, 0], "out": [3, 1]}), (3, 3))

    def test_scene_sub_locations_normalize(self) -> None:
        ent = normalize_scene_entities(
            {
                "cast_age_state": [{"cast_id": "cast_1", "age_id": "age_1"}],
                "main_locations": ["loc_3"],
                "sub_locations": [
                    {
                        "main_location_id": "loc_3",
                        "zone": "exterior",
                        "sub_location": {"id": "subloc_pier", "name": "pier face"},
                    }
                ],
                "prop_state": [{"prop_id": "prop_1"}],
            }
        )
        self.assertEqual(ent["main_locations"], ["loc_3"])
        self.assertEqual(ent["sub_locations"][0]["sub_location"]["name"], "pier face")
        self.assertEqual(ent["sub_locations"][0]["zone"], "exterior")


class SpeciesEnumTests(unittest.TestCase):
    def test_species_enum_files_exist(self) -> None:
        root = Path(__file__).resolve().parents[1]
        data = (root / "schemas" / "species_enum.json").read_text(encoding="utf-8")
        self.assertIn("vampire", data)
        self.assertIn("elf", data)
        self.assertIn("fairy", data)
        prompt = (root / "agent_prompts" / "species_enum.md").read_text(encoding="utf-8")
        self.assertIn("human", prompt)
        self.assertIn("dwarf", prompt)


if __name__ == "__main__":
    unittest.main()
