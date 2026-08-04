"""Whether a world's dress reaches the body it is meant to be on.

Culture is the largest visual channel in the piece after the set — most of what a
viewer sees is somebody wearing something. It fails in three places, and all
three are silent:

* the world phase writes cultures **nested** inside `world`, and the hoist drops
  them, so every character is dressed from era prose;
* a culture is declared with values and history and **no dress**, which reads
  full in the wiki and reaches no shot;
* the culture is authored and simply never **handed** to the call that writes
  wardrobe, which is the only call that could use it.
"""

import tempfile
import unittest
from pathlib import Path

from storyatom.config import Config
from storyatom.graph.culture import (
    culture_flags,
    culture_prompt_block,
    culture_summary,
    cultures_for,
    members_of,
    normalize_cultures,
    wardrobe_culture_flags,
    world_cultures,
)
from storyatom.graph.normalize import normalize_world_doc
from storyatom.graph.slice import slice_for_cast
from storyatom.pipeline import PipelineOrchestrator
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.wiki.model import build_wiki_model

HARBOR = {
    "id": "cul_harbor",
    "name": "Harbor families",
    "description": "Dock families who dress for weather before anything else.",
    "aesthetic": {"materials": "waxed canvas and boiled wool", "palette": "oiled brown, rope grey"},
    "dress": {
        "labor": {
            "headware": "hood drawn tight",
            "top": "full oilskin buckled at the throat",
            "bottoms": "waxed bib over-trousers",
            "footware": "steel-toed deck boots",
        }
    },
    "codes": [{"marker": "collar lining turned out", "meaning": "in mourning"}],
    "taboos": ["never step off the pier barefoot"],
}

HILL = {
    "id": "cul_hill",
    "name": "Hill weavers",
    "description": "Inland weavers who dye everything they own.",
    "dress": {"everyday": {"top": "banded wool overshirt", "bottoms": "dyed felt leggings"}},
}


class NormalizationTests(unittest.TestCase):
    def test_an_outfit_written_without_a_register_is_everyday_wear(self):
        """Models hand back the four slots directly as often as they nest them.

        Read literally that is a register named "headware", and the only
        description of how these people dress is lost.
        """
        [culture] = normalize_cultures(
            [{"name": "Harbor", "description": "dock families", "dress": {"top": "oilskin"}}]
        )
        self.assertEqual(culture["dress"], {"everyday": {"top": "oilskin"}})

    def test_an_id_without_its_prefix_is_given_one(self):
        [culture] = normalize_cultures([{"id": "harbor", "name": "H", "description": "d"}])
        self.assertEqual(culture["id"], "cul_harbor")

    def test_a_culture_that_is_only_a_name_is_dropped(self):
        """A label reaches the cast agent as "dress them in nothing in particular"."""
        self.assertEqual(normalize_cultures([{"id": "cul_x", "name": "Somebodies"}]), [])

    def test_placeholder_dress_does_not_survive(self):
        [culture] = normalize_cultures(
            [{"id": "cul_x", "name": "X", "description": "d", "dress": {"everyday": {"top": "none"}}}]
        )
        self.assertEqual(culture.get("dress"), None)

    def test_attire_and_clothing_are_accepted_as_dress(self):
        [culture] = normalize_cultures(
            [{"id": "cul_x", "name": "X", "description": "d", "attire": {"formal": {"top": "robe"}}}]
        )
        self.assertEqual(culture["dress"]["formal"]["top"], "robe")

    def test_duplicate_ids_collapse(self):
        self.assertEqual(len(normalize_cultures([HARBOR, dict(HARBOR)])), 1)


class HoistTests(unittest.TestCase):
    def test_cultures_nested_inside_world_are_hoisted(self):
        """The same nesting that used to zero the dashboard also strips dress."""
        doc = normalize_world_doc({"world": {"era": "coastal", "cultures": [HARBOR]}, "cast": []})
        self.assertEqual([c["id"] for c in doc["cultures"]], ["cul_harbor"])
        self.assertNotIn("cultures", doc["world"])

    def test_world_cultures_reads_either_nesting(self):
        self.assertEqual(len(world_cultures({"cultures": [HARBOR]})), 1)
        self.assertEqual(len(world_cultures({"world": {"cultures": [HARBOR]}})), 1)
        self.assertEqual(world_cultures({}), [])


class MembershipTests(unittest.TestCase):
    def test_membership_edged_from_the_cast_side(self):
        person = {"id": "cast_1", "culture_ids": ["cul_hill"]}
        self.assertEqual([c["id"] for c in cultures_for([HARBOR, HILL], person)], ["cul_hill"])

    def test_membership_edged_from_the_culture_side(self):
        harbor = dict(HARBOR, members=["cast_1"])
        self.assertEqual([c["id"] for c in cultures_for([harbor, HILL], {"id": "cast_1"})], ["cul_harbor"])

    def test_a_relation_edge_counts_as_membership(self):
        person = {
            "id": "cast_1",
            "relations": [{"entity_id": "cul_hill", "entity_type": "culture", "description": "raised there"}],
        }
        self.assertEqual([c["id"] for c in cultures_for([HARBOR, HILL], person)], ["cul_hill"])

    def test_a_culture_named_rather_than_pointed_at_still_resolves(self):
        person = {"id": "cast_1", "culture": "Hill weavers"}
        self.assertEqual([c["id"] for c in cultures_for([HARBOR, HILL], person)], ["cul_hill"])

    def test_a_single_culture_world_needs_no_edges(self):
        """Most worlds have one culture and edge nobody to it.

        Requiring the edge would hand the cast agent nothing in exactly the case
        where the answer is not in doubt.
        """
        self.assertEqual([c["id"] for c in cultures_for([HARBOR], {"id": "cast_9"})], ["cul_harbor"])

    def test_the_sole_culture_default_can_be_switched_off_for_reporting(self):
        self.assertEqual(cultures_for([HARBOR], {"id": "cast_9"}, sole_default=False), [])

    def test_two_cultures_and_no_edge_dresses_nobody(self):
        self.assertEqual(cultures_for([HARBOR, HILL], {"id": "cast_9"}), [])

    def test_members_of_reads_both_directions(self):
        cast = [{"id": "cast_2", "culture_ids": ["cul_harbor"]}]
        self.assertEqual(members_of(dict(HARBOR, members=["cast_1"]), cast), ["cast_1", "cast_2"])


class PromptBlockTests(unittest.TestCase):
    def test_the_block_carries_registers_codes_and_taboos(self):
        block = culture_prompt_block([HARBOR])
        self.assertIn("Harbor families", block)
        self.assertIn("labor:", block)
        self.assertIn("steel-toed deck boots", block)
        self.assertIn("collar lining turned out", block)
        self.assertIn("never: never step off the pier barefoot", block)

    def test_an_entity_in_no_culture_gets_no_block(self):
        """A call about a harbour crane is never handed somebody's mourning dress."""
        self.assertEqual(culture_prompt_block([]), "")
        self.assertEqual(culture_prompt_block(None), "")

    def test_the_set_and_prop_variant_drops_the_wardrobe_instruction(self):
        """A set is not dressed: it takes the materials and none of the registers."""
        block = culture_prompt_block([HARBOR], dresses=False)
        self.assertIn("waxed canvas and boiled wool", block)
        self.assertIn("collar lining turned out", block)
        self.assertNotIn("Wardrobe still describes the garment alone", block)
        self.assertNotIn("steel-toed deck boots", block)
        self.assertIn("neutral base state", block)

    def test_the_cast_slice_resolves_the_idiom_it_will_be_dressed_in(self):
        world = normalize_world_doc(
            {
                "world": {"era": "coastal"},
                "cultures": [HARBOR, HILL],
                "cast": [{"id": "cast_1", "name": "Lila", "culture_ids": ["cul_harbor"]}],
            }
        )
        sliced = slice_for_cast(world, world["cast"][0])
        self.assertEqual(
            [c["id"] for c in sliced["participating_entities"]["cultures"]], ["cul_harbor"]
        )


class WorldFlagTests(unittest.TestCase):
    def test_a_culture_with_no_dress_is_reported(self):
        bare = {"id": "cul_x", "name": "X", "description": "they value silence"}
        codes = [f["code"] for f in culture_flags([bare], [])]
        self.assertIn("culture_without_dress", codes)

    def test_a_culture_nobody_belongs_to_is_reported(self):
        flags = culture_flags([HARBOR, HILL], [{"id": "cast_1", "culture_ids": ["cul_harbor"]}])
        unworn = [f for f in flags if f["code"] == "culture_unworn"]
        self.assertEqual([f["path"] for f in unworn], ["cultures/cul_hill"])

    def test_a_cast_member_in_no_culture_is_reported(self):
        flags = culture_flags([HARBOR, HILL], [{"id": "cast_9"}])
        self.assertIn("cast_without_culture", [f["code"] for f in flags])

    def test_a_single_culture_world_reports_neither(self):
        """Everyone inherits it, so an unedged cast is correct, not a finding."""
        flags = culture_flags([HARBOR], [{"id": "cast_9"}])
        self.assertEqual([f["code"] for f in flags], [])

    def test_a_world_with_no_cultures_at_all_is_not_flagged_here(self):
        self.assertEqual(culture_flags([], [{"id": "cast_1"}]), [])

    def test_the_summary_counts_dressed_and_worn_not_just_declared(self):
        summary = culture_summary(
            [HARBOR, {"id": "cul_x", "name": "X", "description": "d"}],
            [{"id": "cast_1", "culture_ids": ["cul_harbor"]}],
        )
        self.assertEqual(
            (summary["cultures"], summary["dressed"], summary["worn"], summary["cast_placed"]),
            (2, 1, 1, 1),
        )


class WardrobeFlagTests(unittest.TestCase):
    def _enrich(self, wardrobe):
        return {
            "cast_id": "cast_1",
            "ages": [{"age_id": "age_1", "states": [{"id": "state_1", "wardrobe": wardrobe}]}],
        }

    def test_a_culture_id_pointing_nowhere_is_reported(self):
        flags = wardrobe_culture_flags(
            self._enrich({"culture_id": "cul_nowhere", "custom": {"top": "oilskin"}}),
            cultures=[HARBOR],
            cast_node={"id": "cast_1"},
        )
        self.assertEqual([f["code"] for f in flags], ["wardrobe_culture_unknown"])

    def test_dressing_in_another_culture_is_a_story_move_not_an_error(self):
        """A disguise, an exile, a marriage. The field is how you say it."""
        flags = wardrobe_culture_flags(
            self._enrich({"culture_id": "cul_hill", "custom": {"top": "banded overshirt"}}),
            cultures=[HARBOR, HILL],
            cast_node={"id": "cast_1", "culture_ids": ["cul_harbor"]},
        )
        self.assertEqual(flags, [])

    def test_wardrobe_that_names_no_culture_at_all_is_reported(self):
        flags = wardrobe_culture_flags(
            self._enrich({"custom": {"top": "a coat"}}),
            cultures=[HARBOR],
            cast_node={"id": "cast_1", "culture_ids": ["cul_harbor"]},
        )
        self.assertEqual([f["code"] for f in flags], ["wardrobe_without_culture"])

    def test_a_world_with_no_cultures_makes_no_demands_of_wardrobe(self):
        self.assertEqual(
            wardrobe_culture_flags(self._enrich({"custom": {"top": "a coat"}}), cultures=[]),
            [],
        )


class PipelinePlumbingTests(unittest.TestCase):
    """The third failure: authored, and never handed to the call that writes clothes.

    A culture that reaches no prompt is worth exactly as much as no culture, and
    nothing about the graph looks wrong when that happens.
    """

    WORLD = {
        "world": {"era": "coastal"},
        "cultures": [HARBOR, HILL],
        "cast": [
            {"id": "cast_1", "name": "Lila", "culture_ids": ["cul_harbor"]},
            {"id": "cast_2", "name": "Ferryman"},
        ],
        "locations": [{"id": "loc_3", "name": "Pier", "culture_ids": ["cul_harbor"]}],
    }

    def _orchestrator(self, root: Path) -> PipelineOrchestrator:
        project = SandboxProject.create(root / "sandboxes", "culture", project_id="culture")
        cfg = Config(
            xai_api_key="test",
            xai_base_url="https://example.invalid/v1",
            xai_model="grok-latest",
            xai_service_tier="standard",
            deepseek_api="test",
            deepseek_base_url="https://example.invalid/v1",
            deepseek_model="deepseek-v4-flash",
            host="127.0.0.1",
            port=8787,
            sandbox_root=root / "sandboxes",
            creative_freedom="balanced",
            scope="full-feature",
            max_concurrency=2,
            max_upload_mb=25,
            prompts_dir=Path(__file__).resolve().parents[1] / "agent_prompts",
            workspace_root=Path(__file__).resolve().parents[1],
        )
        project.write_json(P.GRAPH_WORLD, normalize_world_doc(self.WORLD))
        return PipelineOrchestrator(cfg, project)

    def test_the_cast_call_is_handed_the_idiom_from_disk(self):
        """Resuming at enrich still dresses people, rather than starting blind."""
        with tempfile.TemporaryDirectory() as td:
            orch = self._orchestrator(Path(td))
            block = orch._culture_block(self.WORLD["cast"][0])
        self.assertIn("Harbor families", block)
        self.assertIn("steel-toed deck boots", block)
        self.assertNotIn("Hill weavers", block)

    def test_a_character_in_no_culture_is_handed_no_block(self):
        with tempfile.TemporaryDirectory() as td:
            orch = self._orchestrator(Path(td))
            self.assertEqual(orch._culture_block(self.WORLD["cast"][1]), "")

    def test_the_set_call_gets_materials_without_the_wardrobe_instruction(self):
        with tempfile.TemporaryDirectory() as td:
            orch = self._orchestrator(Path(td))
            block = orch._culture_block(self.WORLD["locations"][0], dresses=False)
        self.assertIn("waxed canvas", block)
        self.assertIn("neutral base state", block)
        self.assertNotIn("Wardrobe still describes the garment alone", block)

    def test_the_world_call_carries_the_culture_contract(self):
        with tempfile.TemporaryDirectory() as td:
            orch = self._orchestrator(Path(td))
            contract = orch.agents.read_prompt("culture_contract.md")
        self.assertIn("CULTURE CONTRACT", contract)
        self.assertIn("wardrobe.culture_id", contract)


class EnrichmentPromptTests(unittest.TestCase):
    """The block reaching the call is half of it; being *spent* is the other half.

    An agent handed a culture it reads as background writes the same generic
    period vocabulary it would have written without one, and nothing about the
    output looks wrong — so the enrichment prompts have to say it is input, and
    say what part of a description it decides.
    """

    PROMPTS = Path(__file__).resolve().parents[1] / "agent_prompts"

    def _read(self, name: str) -> str:
        return (self.PROMPTS / name).read_text(encoding="utf-8")

    def test_the_cast_prompt_names_culture_as_input_and_says_what_it_dictates(self):
        text = self._read("cast_agent.md")
        self.assertIn("INPUT", text)
        self.assertIn("culture supplies", text.lower())
        # The split that decides the prose: idiom from the culture, condition
        # from the moment.
        self.assertIn("Comes from the CULTURE block", text)
        self.assertIn("Comes from this state's `cause`", text)
        for register in ("everyday", "labor", "formal", "ceremonial"):
            self.assertIn(register, text)

    def test_the_set_and_prop_prompts_take_materials_and_leave_the_dress(self):
        for name in ("location_agent.md", "location_prompt.md", "prop_agent.md"):
            with self.subTest(prompt=name):
                text = self._read(name)
                self.assertIn("## CULTURE", text)
                self.assertIn("supplied input", text)
                self.assertIn("**Dress is not yours**", text)

    def test_the_two_location_prompts_stay_identical(self):
        """They are duplicates kept in sync; an edit to one is an edit to both."""
        self.assertEqual(self._read("location_agent.md"), self._read("location_prompt.md"))

    def test_the_contract_says_how_phase_3_spends_it(self):
        text = self._read("culture_contract.md")
        self.assertIn("How phase 3 spends it", text)
        self.assertIn("From the moment", text)


class WikiTests(unittest.TestCase):
    GRAPH = {
        "meta": {"name": "Harbor", "project_id": "harbor"},
        "world": {
            "era": "coastal",
            "advancements": "bronze craft",
            "principles": [],
            "cultures": [HARBOR],
            "cast": [{"id": "cast_1", "name": "Lila", "culture_ids": ["cul_harbor"]}],
            "locations": [],
            "props": [],
            "factions": [],
        },
        "story": {"logline": "", "narratives": []},
        "scenes": [],
        "stats": {},
    }

    def test_the_dossier_prints_the_registers_the_wardrobe_was_cut_from(self):
        wiki = build_wiki_model(self.GRAPH)
        [section] = [s for s in wiki["sections"] if s.get("id") == "cultures"]
        text = section["items"][0]["text"]
        self.assertIn("Labor —", text)
        self.assertIn("steel-toed deck boots", text)
        self.assertIn("Reads as: collar lining turned out", text)

    def test_a_world_without_cultures_gets_no_section_and_no_stat(self):
        graph = {**self.GRAPH, "world": {**self.GRAPH["world"], "cultures": []}}
        wiki = build_wiki_model(graph)
        self.assertNotIn("cultures", [s.get("id") for s in wiki["sections"]])
        dashboard = next(s for s in wiki["sections"] if s.get("id") == "dashboard")
        self.assertNotIn("Cultures", [stat["label"] for stat in dashboard["stats"]])

    def test_the_dashboard_counts_cultures_when_there_are_any(self):
        dashboard = next(
            s for s in build_wiki_model(self.GRAPH)["sections"] if s.get("id") == "dashboard"
        )
        self.assertIn({"label": "Cultures", "value": 1}, dashboard["stats"])


if __name__ == "__main__":
    unittest.main()
