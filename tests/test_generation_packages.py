"""Regression tests for the deterministic generation-package boundary.

These tests assert the architecture, not merely helper behavior: authored graph
truth enters, provider handoff packages leave, and a missing dependency is a Gap
rather than a creative fallback.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from storyatom.package.contracts import (
    TILINGS,
    cast_base_package,
    cast_variant_package,
    clip_package,
    frame_package,
    frame_prompt,
)
from storyatom.package.compiler import compile_packages
from storyatom.store.db import Store


def gap_kinds(result) -> set[str]:
    return {gap.kind for gap in result.gaps}


FRAME = {
    "cid": "frame_scene_0001_0001",
    "container_id": "scene_0001",
    "delivery_order": 1,
    "evt_id": "chr_0001",
    "chr_ids": ["chr_0001"],
    "shot": "medium",
    "angle": "level",
    "composition": "Ren over the ledger, the clerk held at the far edge of frame.",
    "focus": "Ren's hand on the closed book",
    "position": "Ren square to the counter, the clerk visible behind his shoulder.",
    "hour": "late afternoon",
    "light": "flat window light",
    "weather": "rain against the shutter",
    "location": "subloc_counting_house",
    "subjects": ["cast_ren", "xtr_clerk"],
    "cast_ages": {"cast_ren": "age_ren_adult"},
    "cast_states": {"cast_ren": "state_ren_oilskin"},
    "presence": ["xtr_clerk"],
    "props": ["prop_ledger"],
    "prop_modes": {"prop_ledger": "mode_ledger_closed"},
    "movements": ["mov_chr_0001_0001"],
    "motion_phase": "aftermath",
    "dialogue": ["dlg_0001"],
}


class PrimitiveContractTests(unittest.TestCase):
    def test_frame_prompt_contains_only_renderer_facing_authored_prose(self) -> None:
        text = frame_prompt(FRAME)
        self.assertIn("Shot: medium", text)
        self.assertIn("Ren over the ledger", text)
        self.assertIn("Blocking:", text)
        self.assertIn("Hour: late afternoon", text)
        for forbidden in (
            "age_ren_adult", "state_ren_oilskin", "prop_ledger",
            "mode_ledger_closed", "mov_chr_0001_0001", "dlg_0001",
        ):
            self.assertNotIn(forbidden, text)

    def test_frame_package_preserves_reference_binding_metadata(self) -> None:
        package = frame_package([FRAME]).packages[0]
        self.assertEqual(package["sequence"], 1)
        self.assertEqual(package["frame_id"], FRAME["cid"])
        self.assertEqual(
            package["reference_bindings"]["cast"],
            [{
                "cast_id": "cast_ren",
                "age_id": "age_ren_adult",
                "state_id": "state_ren_oilskin",
            }],
        )
        self.assertEqual(
            package["reference_bindings"]["props"],
            [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_closed"}],
        )
        self.assertEqual(package["reference_bindings"]["presence"], ["xtr_clerk"])

    def test_supplied_cast_base_never_reconstructs_the_reference(self) -> None:
        cast = {
            "cid": "cast_ren", "name": "Ren", "ages": ["age_ren_adult"],
            "genotype": "spc_human", "face": "weathered",
            "reference_assets": ["asset://ren"],
        }
        package = cast_base_package(cast, supplied=True).packages[0]
        self.assertEqual(package["source_mode"], "supplied")
        self.assertIsNone(package["construction"])

    def test_state_variant_names_age_variant_as_parent(self) -> None:
        package = cast_variant_package(
            "cast_ren",
            variant_kind="state",
            parent_package_id="pkg_cast_ren_age_ren_adult",
            target_age_id="age_ren_adult",
            target_state_id="state_ren_oilskin",
            delta={"wardrobe": {"top": "oilskin"}},
        ).packages[0]
        self.assertEqual(package["parent_package_id"], "pkg_cast_ren_age_ren_adult")
        self.assertEqual(package["delta"], {"wardrobe": {"top": "oilskin"}})

    def test_clip_fails_closed_when_exact_dialogue_is_missing(self) -> None:
        found = clip_package(
            {
                "clip_id": "clip_scene_0001_0001",
                "frame_ids": [FRAME["cid"]],
                "speakers": ["cast_ren"],
            },
            sequence=1,
            authored_prompt="Ren turns. dlg_9999",
            dialogue={},
            voices={
                "cast_ren": {
                    "pitch": "low", "timbre": "dry",
                    "tone": "level", "delivery": "clipped",
                }
            },
        )
        package = found.packages[0]
        self.assertIn("dialogue_text_missing", gap_kinds(found))
        self.assertFalse(package["provider_ready"])
        self.assertIsNone(package["prompt"])
        self.assertEqual(package["authored_prompt"], "Ren turns. dlg_9999")

    def test_clip_fails_closed_when_voice_identity_is_incomplete(self) -> None:
        found = clip_package(
            {
                "clip_id": "clip_scene_0001_0001",
                "frame_ids": [FRAME["cid"]],
                "speakers": ["cast_ren"],
            },
            sequence=1,
            authored_prompt="Ren waits.",
            voices={"cast_ren": {"pitch": "low"}},
        )
        self.assertIn("voice_baseline_incomplete", gap_kinds(found))
        self.assertFalse(found.packages[0]["provider_ready"])
        self.assertIsNone(found.packages[0]["prompt"])

    def test_tiling_table_is_the_page_authored_template_set(self) -> None:
        self.assertEqual(len(TILINGS), 10)
        self.assertEqual(TILINGS["three_tier"], 3)
        self.assertEqual(TILINGS["seven_beat"], 7)


class StoreCompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "package-contract")
        self.addCleanup(self.store.close)
        self._write_complete_graph()

    def write(self, cid: str, type: str, wave: str, author: str, fields: dict) -> None:
        self.store.write_node(
            cid=cid,
            type=type,
            wave=wave,
            authored_by=author,
            run="test",
            fields=fields,
        )

    def _write_complete_graph(self) -> None:
        self.write(
            "cast_ren", "cast", "2", "cast_agent",
            {
                "name": "Ren",
                "genotype": "spc_human",
                "color": {"eyes": "grey", "hair": "iron grey"},
                "ages": ["age_ren_adult"],
                "pitch": "low",
                "timbre": "gravelled",
                "tone": "level",
                "delivery": "unhurried",
            },
        )
        self.write(
            "age_ren_adult", "age", "2", "cast_agent",
            {
                "band": "adult",
                "build": "heavy through the shoulders",
                "face": "long and weathered",
                "hair": "short iron grey",
                "marks": "rope scar across the right hand",
            },
        )
        self.write(
            "state_ren_oilskin", "state", "3.5", "states_agent",
            {
                "cast_id": "cast_ren",
                "age_id": "age_ren_adult",
                "wardrobe": {"top": "tarred oilskin"},
                "condition": "wet at the shoulders",
                "carried": ["prop_ledger"],
                "applies": ["chr_0001"],
            },
        )
        self.write(
            "dlg_0001", "dlg", "2.5", "dialogue_agent",
            {"speaker": "cast_ren", "line": "Stay."},
        )
        self.write(
            "scene_0001", "scene", "4", "scene_agent",
            {"number": 1, "events": ["chr_0001"]},
        )
        self.write(
            "frame_scene_0001_0001", "frame", "6", "frame_agent",
            dict(FRAME),
        )
        second = dict(FRAME)
        second.update({
            "cid": "frame_scene_0001_0002",
            "delivery_order": 2,
            "composition": "Ren releases the ledger and the clerk remains in view.",
            "dialogue": [],
        })
        self.write(second["cid"], "frame", "6", "frame_agent", second)

        plan = {
            "format": "storyatom.clip_plan.v1",
            "max_primary_s": 10,
            "max_extension_s": 15,
            "clip_count": 1,
            "clips": [{
                "sequence": 1,
                "clip_id": "clip_scene_0001_0001",
                "container_id": "scene_0001",
                "frame_ids": ["frame_scene_0001_0001", "frame_scene_0001_0002"],
                "represented_chr": ["chr_0001"],
                "duration_s": 4,
                "timeline": [
                    {
                        "kind": "frame_hold", "start": 0.0, "end": 2.0,
                        "frame_ids": ["frame_scene_0001_0001"],
                    },
                    {
                        "kind": "dialogue", "start": 0.5, "end": 1.5,
                        "frame_ids": ["frame_scene_0001_0001"],
                        "dialogue_id": "dlg_0001", "speaker": "cast_ren",
                        "text": "Stay.",
                    },
                    {
                        "kind": "frame_reached", "start": 2.0, "end": 4.0,
                        "frame_ids": ["frame_scene_0001_0002"],
                    },
                ],
                "extension": None,
                "tail_visible_cast": ["cast_ren"],
                "voices": [{
                    "cast_id": "cast_ren",
                    "age_id": "age_ren_adult",
                    "pitch": "low",
                    "timbre": "gravelled",
                    "tone": "level",
                    "delivery": "unhurried",
                }],
                "active_arc": ["arc_ren"],
                "manifested_presence": ["xtr_clerk"],
                "movements": ["mov_chr_0001_0001"],
                "audio_fx": ["knock", "knock"],
            }],
        }
        self.write(
            "video_frame_scene_0001_0001", "video", "9", "video_prompt_agent",
            {
                "video_prompt_plan": plan,
                "video_prompt": "t=0.00-4.00s Ren releases the ledger. dlg_0001",
                "video_extension_prompts": [],
            },
        )

        self.write(
            "page_0001", "page", "4", "page_agent",
            {
                "number": 1,
                "recto_verso": "recto",
                "tiling": "two_stack",
                "panel_budget": 2,
                "balloon_budget": 200,
                "lettering_chars": 5,
                "events": ["chr_0001"],
                "dialogue": ["dlg_0001"],
                "movements": ["mov_chr_0001_0001"],
                "disclosure": "vw_0001",
                "turn_hook": "Will Ren let go?",
                "turn_payoff": "He does.",
                "spread": False,
            },
        )
        self.write(
            "panel_page_0001_0001", "panel", "5", "panel_agent",
            {
                "page_id": "page_0001",
                "delivery_order": 1,
                "size": "half",
                "shape": "wide",
                "source_events": ["chr_0001"],
                "location": "subloc_counting_house",
                "description": "Ren over the ledger, withholding the release.",
                "position": "Ren square to the counter.",
                "hour": "late afternoon",
                "cast_age_state": [
                    "cast_ren at age_ren_adult in state_ren_oilskin"
                ],
                "presence": ["xtr_clerk"],
                "prop_state": ["prop_ledger in mode_ledger_closed"],
                "movements": ["mov_chr_0001_0001"],
                "motion_phase": "anticipation",
                "active_arc": ["arc_ren"],
                "dialogue": [{"id": "dlg_0001", "lettering": "balloon"}],
                "sfx_lettering": ["KNOCK"],
                "gutter_jump": "the hand finally moves",
            },
        )
        self.write(
            "panel_page_0001_0002", "panel", "5", "panel_agent",
            {
                "page_id": "page_0001",
                "delivery_order": 2,
                "size": "half",
                "shape": "wide",
                "source_events": ["chr_0001"],
                "location": "subloc_counting_house",
                "description": "The ledger released under Ren's open hand.",
                "cast_age_state": [
                    "cast_ren at age_ren_adult in state_ren_oilskin"
                ],
                "presence": [],
                "prop_state": ["prop_ledger in mode_ledger_closed"],
                "movements": ["mov_chr_0001_0001"],
                "motion_phase": "aftermath",
                "active_arc": ["arc_ren"],
                "dialogue": [],
                "gutter_jump": "",
            },
        )
        # Applicable but deliberately not manifested. Package code must never
        # resurrect this from raw Presence applicability.
        self.write(
            "xtr_unseen", "xtr", "3.5", "presence_agent",
            {"applies": ["chr_0001"], "name": "unseen worker"},
        )

    def compiled(self) -> dict:
        return compile_packages(self.store)

    def by_kind(self, kind: str) -> list[dict]:
        return [p for p in self.compiled()["packages"] if p["package_kind"] == kind]

    def test_all_confirmed_package_families_compile_from_the_store(self) -> None:
        result = self.compiled()
        kinds = {package["package_kind"] for package in result["packages"]}
        self.assertEqual(kinds, {"frame", "cast_base", "cast_variant", "clip", "comic_page"})
        self.assertEqual(result["gaps"], [])

    def test_cast_hierarchy_is_base_then_age_then_state(self) -> None:
        variants = self.by_kind("cast_variant")
        age = next(p for p in variants if p["variant_kind"] == "age")
        state = next(p for p in variants if p["variant_kind"] == "state")
        self.assertEqual(age["parent_package_id"], "pkg_cast_ren")
        self.assertEqual(state["parent_package_id"], age["package_id"])
        self.assertNotIn("pitch", age["delta"])
        self.assertEqual(state["delta"]["wardrobe"], {"top": "tarred oilskin"})

    def test_clip_consumes_the_agent_plan_without_replanning_it(self) -> None:
        clip = self.by_kind("clip")[0]
        self.assertTrue(clip["provider_ready"])
        self.assertEqual(
            clip["frames_consumed"],
            ["frame_scene_0001_0001", "frame_scene_0001_0002"],
        )
        self.assertEqual(clip["duration_s"], 4)
        self.assertEqual(clip["active_arc"], ["arc_ren"])
        self.assertEqual(clip["movement_ids"], ["mov_chr_0001_0001"])
        self.assertIn("Stay.", clip["prompt"])
        self.assertNotIn("dlg_0001", clip["prompt"])
        self.assertIn("Speaker Voice Details", clip["prompt"])
        # Identical authored FX can occur twice; packaging must not deduplicate.
        self.assertEqual(clip["prompt"].count("knock"), 2)

    def test_clip_bindings_come_from_manifested_consumed_frames(self) -> None:
        clip = self.by_kind("clip")[0]
        bindings = clip["reference_bindings"]
        self.assertEqual(
            bindings["cast"],
            [{
                "cast_id": "cast_ren",
                "age_id": "age_ren_adult",
                "state_id": "state_ren_oilskin",
            }],
        )
        self.assertIn("xtr_clerk", bindings["presence"])
        self.assertNotIn("xtr_unseen", bindings["presence"])
        self.assertEqual(
            bindings["props"],
            [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_closed"}],
        )

    def test_comic_package_is_page_to_panels_with_exact_lettering(self) -> None:
        page = self.by_kind("comic_page")[0]
        self.assertTrue(page["provider_ready"])
        self.assertEqual(page["tiling"], "two_stack")
        self.assertEqual(
            [panel["panel_id"] for panel in page["panels"]],
            ["panel_page_0001_0001", "panel_page_0001_0002"],
        )
        line = page["panels"][0]["dialogue"][0]
        self.assertEqual(line["id"], "dlg_0001")
        self.assertEqual(line["text"], "Stay.")
        self.assertEqual(line["speaker"], "cast_ren")
        self.assertEqual(line["lettering"], "balloon")
        self.assertIn("KNOCK", page["panels"][0]["sfx_lettering"])

    def test_comic_reference_union_preserves_variant_combinations(self) -> None:
        page = self.by_kind("comic_page")[0]
        bindings = page["reference_bindings"]
        self.assertEqual(
            bindings["cast"],
            [{
                "cast_id": "cast_ren",
                "age_id": "age_ren_adult",
                "state_id": "state_ren_oilskin",
            }],
        )
        self.assertEqual(
            bindings["props"],
            [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_closed"}],
        )
        self.assertIn("xtr_clerk", bindings["presence"])
        self.assertNotIn("xtr_unseen", bindings["presence"])

    def test_raw_arc_and_movement_prose_are_not_expanded_into_panel_prompt(self) -> None:
        page = self.by_kind("comic_page")[0]
        prompt = page["panels"][0]["visual_prompt"]
        self.assertIn("Ren over the ledger", prompt)
        self.assertNotIn("arc_ren", prompt)
        self.assertNotIn("mov_chr_0001_0001", prompt)
        self.assertNotIn("dlg_0001", prompt)

    def test_missing_age_node_is_a_gap_not_an_invented_variant(self) -> None:
        other = Store(Path(self.tmp.name) / "missing.sqlite", "missing-age")
        self.addCleanup(other.close)
        other.write_node(
            cid="cast_lyra", type="cast", wave="2", authored_by="cast_agent",
            run="test", fields={
                "name": "Lyra", "genotype": "spc_human",
                "ages": ["age_lyra_adult"],
            },
        )
        result = compile_packages(other)
        self.assertIn("cast_age_missing", {gap["kind"] for gap in result["gaps"]})
        variants = [p for p in result["packages"] if p["package_kind"] == "cast_variant"]
        self.assertEqual(variants, [])

    def test_render_path_writes_packages_and_gaps_together(self) -> None:
        from storyatom.package.render import write_graph

        out = Path(self.tmp.name) / "rendered"
        write_graph(self.store, out)
        destination = out / "graph" / "generation_packages.json"
        self.assertTrue(destination.is_file())
        written = json.loads(destination.read_text(encoding="utf-8"))
        self.assertIn("packages", written)
        self.assertIn("gaps", written)


class PageSchemaTests(unittest.TestCase):
    def test_page_schema_requires_explicit_tiling(self) -> None:
        root = Path(__file__).resolve().parents[1]
        schema = json.loads((root / "schemas" / "pages.schema.json").read_text())
        page = schema["properties"]["pages"]["items"]
        self.assertIn("tiling", page["required"])
        self.assertEqual(set(page["properties"]["tiling"]["enum"]), set(TILINGS))

    def test_page_prompt_requires_tiling_name_not_reconstruction(self) -> None:
        root = Path(__file__).resolve().parents[1]
        text = (root / "agent_prompts" / "roles" / "page_agent.md").read_text()
        self.assertIn("| `tiling` | **required**", text)
        self.assertIn("how many does not say", text)


if __name__ == "__main__":
    unittest.main()
