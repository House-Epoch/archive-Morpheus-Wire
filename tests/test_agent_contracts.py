"""The prompts against the code they are a contract for.

A prompt is only a contract if it says the same thing the pipeline does. Three
kinds of drift are checked here, and each has already happened at least once in
this repo:

* **A closed list stated in prose and enforced in a tuple.** `normalize_role`,
  `pace_weight`, `normalize_facing_direction` and the lettering styles all
  return `None` for a term off their list — so an off-list value is not a
  slightly-wrong value, it is an absent one, and the artifact looks the same
  either way. Three role prompts emitted a term field whose list they never
  stated.
* **Two binding documents disagreeing.** The output mandate required `aliases`
  while the Phase 1 output directive — the more proximate instruction, and the
  one that says "return exactly one object with this shape" — had no such field.
* **A promise the code does not keep.** `canonical_report`'s docstring said its
  table was "written into the run". Nothing called it.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from storyatom.agents.base import AgentBase
from storyatom.config import Config
from storyatom.graph.naming import (
    canonical_report,
    format_declared_names,
    naming_clashes,
    world_naming_report,
)
from storyatom.graph.normalize import DEPTH_RINGS, DIRECTION_ENUM
from storyatom.graph.pacing import PACE_SCALE
from storyatom.graph.pages import LETTERING_STYLES, PAGE_TEMPLATES
from storyatom.graph.units import UNIT_ROLES
from storyatom.pipeline import PipelineOrchestrator
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "agent_prompts"


def _config(root: Path) -> Config:
    return Config(
        xai_api_key="test",
        xai_base_url="https://example.invalid/v1",
        xai_model="grok-latest",
        xai_service_tier="standard",
        deepseek_api="",
        deepseek_base_url="https://example.invalid/v1",
        deepseek_model="deepseek-v4-flash",
        host="127.0.0.1",
        port=8787,
        sandbox_root=root / "sandboxes",
        creative_freedom="balanced",
        scope="full-feature",
        max_concurrency=2,
        max_upload_mb=25,
        prompts_dir=PROMPTS,
        workspace_root=ROOT,
    )


WORLD = {
    "world": {"era": "late bronze"},
    "cast": [
        {"id": "cast_lyra", "name": "Lyra Alsire", "aliases": ["LYRA"]},
        {"id": "cast_lyron", "name": "Commander Lyron Alsire", "aliases": ["LYRON"]},
    ],
    "locations": [{"id": "loc_twin_moon_falls", "name": "Twin Moon Falls", "aliases": ["the falls"]}],
    "props": [{"id": "prop_compass", "name": "The Alsire Compass", "aliases": ["the compass"]}],
    "factions": [{"id": "fac_watch", "name": "Harbour Watch"}],
    "cultures": [{"id": "cul_kel_ashani", "name": "Kel Ashani"}],
}


class VocabularyContractMatchesTheCodeTests(unittest.TestCase):
    """The doc and the tuple, or the doc is decoration."""

    TEXT = (PROMPTS / "vocabulary_contract.md").read_text(encoding="utf-8")

    #: anchor in the row's first column -> the tuple the pipeline enforces
    ROWS = {
        "camera.facing_direction": DIRECTION_ENUM,
        "`depth_ring`": DEPTH_RINGS,
        "`tension.pace`": PACE_SCALE,
        "(units, shots, panels, coverage)": UNIT_ROLES,
        "(lettering)": LETTERING_STYLES,
        "| `layout` |": PAGE_TEMPLATES,
    }

    def _terms_in_row(self, anchor: str) -> tuple[str, ...]:
        for line in self.TEXT.splitlines():
            if not line.startswith("|") or anchor not in line:
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            self.assertGreaterEqual(len(cells), 3, msg=f"malformed row for {anchor!r}")
            return tuple(re.findall(r"`([^`]+)`", cells[2]))
        self.fail(f"no row in the vocabulary contract anchored on {anchor!r}")

    def test_every_closed_list_matches_the_tuple_that_enforces_it(self) -> None:
        for anchor, expected in self.ROWS.items():
            with self.subTest(anchor=anchor):
                self.assertEqual(
                    self._terms_in_row(anchor),
                    tuple(expected),
                    "the contract and the code disagree about a closed list, so an "
                    "agent obeying the prompt would be dropped by the pipeline",
                )

    def test_it_reaches_every_system_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = SandboxProject.create(root / "sandboxes", "vocab", project_id="vocab")
            agents = AgentBase(_config(root), project)
            system = agents.build_system("ROLE", "strict", "short-film")
        self.assertIn("VOCABULARY CONTRACT", system)
        # The three fields whose lists no role prompt stated.
        for term in ("transition", "breakneck", "off_panel"):
            self.assertIn(term, system, msg=f"{term!r} is enforced and never stated")


class RolePromptsStateTheListsTheyEmitTests(unittest.TestCase):
    """The shared contract is the floor; the phase that emits a term says it too."""

    def test_the_scene_prompt_names_every_unit_role(self) -> None:
        text = (PROMPTS / "scene_agent.md").read_text(encoding="utf-8")
        for role in UNIT_ROLES:
            with self.subTest(role=role):
                self.assertIn(role, text)

    def test_the_scene_prompt_names_the_directions_its_units_select_among(self) -> None:
        text = (PROMPTS / "scene_agent.md").read_text(encoding="utf-8")
        for direction in DIRECTION_ENUM:
            with self.subTest(direction=direction):
                self.assertIn(direction, text)

    def test_the_page_prompt_names_the_pace_scale_it_is_measured_on(self) -> None:
        # `page.pace` becomes `beat.tension.pace`, which `pace_weight` reads
        # against PACE_SCALE — a term off it drops the page out of the rhythm
        # measurement entirely.
        text = (PROMPTS / "page_agent.md").read_text(encoding="utf-8")
        for term in PACE_SCALE:
            with self.subTest(term=term):
                self.assertIn(term, text)


class CanonicalNamingIsStatedCorrectlyTests(unittest.TestCase):
    MANDATE = (PROMPTS / "output_mandate.md").read_text(encoding="utf-8")

    def test_the_minted_prefixes_are_not_described_as_pipeline_built(self) -> None:
        """`subloc_*` and `state_*` are minted by agents, not stamped by position.

        They were listed among the ids "built by the pipeline from position", so
        the section that exists to make agents careful about join ids excused
        them from the two most often mis-pointed — the `state_id` read off
        another character's list has its own 31-frame incident in three prompts.
        """
        stamped = self.MANDATE.split("Minted ids", 1)[0]
        for prefix in ("subloc_*", "state_*"):
            with self.subTest(prefix=prefix):
                self.assertNotIn(
                    prefix,
                    stamped.split("Positional ids the pipeline stamps", 1)[-1],
                    f"{prefix} is minted by an agent; nothing rebuilds it from position",
                )

    def test_every_minted_family_has_a_worked_example(self) -> None:
        for example in ("cast_lyra", "loc_twin_moon_falls", "prop_", "fac_", "cul_", "nar_"):
            with self.subTest(example=example):
                self.assertIn(example, self.MANDATE)

    def test_the_two_state_families_are_told_apart(self) -> None:
        self.assertIn("cast_age_state", self.MANDATE)
        prop = (PROMPTS / "prop_agent.md").read_text(encoding="utf-8")
        self.assertIn("shared prefix", prop.lower())

    def test_selection_outranks_minting_once_a_family_is_declared(self) -> None:
        self.assertIn("DECLARED NAMES", self.MANDATE)
        contract = (PROMPTS / "context_contract.md").read_text(encoding="utf-8")
        self.assertIn("DECLARED NAMES", contract)

    def test_the_phase_that_mints_carries_the_procedure(self) -> None:
        world = (PROMPTS / "world_prompt.md").read_text(encoding="utf-8")
        self.assertIn("aliases", world)
        self.assertIn("only phase that mints", world)


class PhaseOneShapeCarriesTheAliasChannelTests(unittest.TestCase):
    """The mandate asked for `aliases`; the binding output shape had no slot.

    `world_schema_directive.md` says "return exactly one world graph object with
    this shape" and rides in the same system message, so it is the more
    proximate instruction — an agent following it wrote no aliases at all.
    """

    DIRECTIVE = (PROMPTS / "world_schema_directive.md").read_text(encoding="utf-8")

    def test_the_directive_and_the_schema_declare_the_same_families(self) -> None:
        schema = json.loads((ROOT / "schemas" / "world.schema.json").read_text(encoding="utf-8"))
        for family in ("cast", "locations", "props"):
            with self.subTest(family=family):
                self.assertIn("aliases", schema["properties"][family]["items"]["properties"])
                # `"cast": [{` is the shape block; `"cast": [...]` above it is
                # the nesting example, which carries no fields at all.
                block = self.DIRECTIVE.split(f'"{family}": [{{', 1)
                self.assertEqual(len(block), 2, f"{family} missing from the directive shape")
                self.assertIn('"aliases"', block[1][:400])


class NamingReportReachesTheRunTests(unittest.TestCase):
    def test_it_reports_every_family_the_world_phase_mints(self) -> None:
        report = world_naming_report(WORLD)
        self.assertEqual(
            sorted(report), ["cast", "cultures", "factions", "locations", "props"]
        )
        handles = {r["id"]: r["handles"] for r in report["cast"]}
        self.assertIn("lyra", handles["cast_lyra"])
        self.assertIn("lyron", handles["cast_lyron"])
        self.assertIn("the_falls", {h for r in report["locations"] for h in r["handles"]})

    def test_a_clash_is_confined_to_its_own_family(self) -> None:
        """`cast_watch` and `fac_watch` both answering to "watch" is not a clash.

        Nothing resolves a speaker cue against factions, so reporting it would
        push authors to rename entities that never collide.
        """
        world = {
            "cast": [{"id": "cast_watch", "name": "Watch"}],
            "factions": [{"id": "fac_watch", "name": "Watch"}],
        }
        self.assertEqual(naming_clashes(world_naming_report(world)), [])

    def test_a_leading_article_is_not_a_handle(self) -> None:
        """"The Alsire Compass" must not answer to `the`.

        No source cue means it, and two entities named "The …" would each claim
        it — turning a non-collision into a pair of entities that both refuse.
        """
        report = world_naming_report(
            {"props": [
                {"id": "prop_compass", "name": "The Alsire Compass"},
                {"id": "prop_ledger", "name": "The Harbour Ledger"},
            ]}
        )
        for row in report["props"]:
            with self.subTest(prop=row["id"]):
                self.assertNotIn("the", row["handles"])
        self.assertEqual(naming_clashes(report), [])

    def test_a_real_clash_is_named_before_a_run_hits_it(self) -> None:
        world = {
            "cast": [
                {"id": "cast_lyra", "name": "Lyra Alsire", "aliases": ["Alsire"]},
                {"id": "cast_lyron", "name": "Lyron Alsire", "aliases": ["Alsire"]},
            ]
        }
        clashes = naming_clashes(world_naming_report(world))
        self.assertEqual([c["handle"] for c in clashes], ["alsire"])
        self.assertEqual(clashes[0]["ids"], ["cast_lyra", "cast_lyron"])

    def test_the_block_says_a_shared_handle_resolves_to_nobody(self) -> None:
        rows = canonical_report(
            [
                {"id": "cast_lyra", "name": "Lyra Alsire", "aliases": ["Alsire"]},
                {"id": "cast_lyron", "name": "Lyron Alsire", "aliases": ["Alsire"]},
            ],
            prefix="cast_",
        )
        block = format_declared_names({"cast": rows})
        self.assertIn("DECLARED NAMES", block)
        self.assertIn("alsire", block)
        self.assertIn("resolves to nobody", block)

    def test_an_empty_world_contributes_no_block(self) -> None:
        self.assertEqual(format_declared_names({}), "")
        self.assertEqual(format_declared_names({"cast": []}), "")

    def test_the_block_is_recomputed_when_the_artifact_predates_it(self) -> None:
        """A project graphed before the report existed still gets the table."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = SandboxProject.create(root / "sandboxes", "names", project_id="names")
            project.write_json(P.GRAPH_WORLD, WORLD)
            orch = PipelineOrchestrator(_config(root), project)
            block = orch._declared_names_block()
        self.assertIn("cast_lyra", block)
        self.assertIn("loc_twin_moon_falls", block)

    def test_a_project_with_no_world_yet_contributes_no_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = SandboxProject.create(root / "sandboxes", "bare", project_id="bare")
            orch = PipelineOrchestrator(_config(root), project)
            self.assertEqual(orch._declared_names_block(), "")

    def test_the_report_is_written_where_the_run_can_be_read_back(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = SandboxProject.create(root / "sandboxes", "disk", project_id="disk")
            project.write_json(P.GRAPH_NAMES, world_naming_report(WORLD))
            self.assertTrue(project.exists(P.GRAPH_NAMES))
            self.assertIn("cast", project.read_json(P.GRAPH_NAMES))


class FieldOwnershipIsStatedWhereItIsBrokenTests(unittest.TestCase):
    """Each phase says which neighbouring field it may not answer.

    The wardrobe/hair boundary was written once, for the cast phase, and the
    same failure one layer down had no rule: a frame's `appearance_note`, a
    panel's `image` and a shot's `image` all describe a character whose clothes
    another phase already chose, and a prop's `appearance` can bake in the hand
    holding it exactly as a location view must not contain cast.
    """

    def test_the_mandate_states_the_general_boundary(self) -> None:
        mandate = (PROMPTS / "output_mandate.md").read_text(encoding="utf-8")
        self.assertIn("FIELD OWNERSHIP", mandate)

    def test_the_frame_may_not_redress_the_character_it_shoots(self) -> None:
        text = (PROMPTS / "frame_agent.md").read_text(encoding="utf-8")
        self.assertIn("appearance_note", text)
        self.assertIn("does not re-decide it", text)

    def test_the_page_and_the_cut_draw_the_state_they_point_at(self) -> None:
        for name in ("page_agent.md", "cut_agent.md"):
            with self.subTest(prompt=name):
                text = (PROMPTS / name).read_text(encoding="utf-8")
                self.assertIn("pointer resolves to", text)

    def test_a_prop_is_described_without_the_scene_around_it(self) -> None:
        text = (PROMPTS / "prop_agent.md").read_text(encoding="utf-8")
        self.assertIn("alone on a table", text)
        # And a prop state is caused, the rule cast states already carried.
        self.assertIn("that state does not exist", text)


if __name__ == "__main__":
    unittest.main()
