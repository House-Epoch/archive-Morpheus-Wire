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
    resolve_speaker,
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
        "the six directions": DIRECTION_ENUM,
        "`depth_ring`": DEPTH_RINGS,
        "`tension.pace`": PACE_SCALE,
        "`role` (scene": UNIT_ROLES,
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


class EveryPromptedExampleIsLegalTests(unittest.TestCase):
    """A demonstration that breaks a rule shipped beside it is the defect.

    Models imitate concrete JSON in the window far more strongly than they obey
    abstract prose about it, so an illegal example does not merely fail to help
    — it outranks the rule. Three of these shipped at once: `cast_1` inside
    `dialogue_contract.md`, which is in the system prompt of **every** call,
    three blocks below the rule saying numbered ids reach nothing; `cast_1` /
    `age_1` / `state_2` in the scene prompt's `units` example; and every
    `appearance_note` in the frames examples written as wardrobe, beside a new
    rule saying `appearance_note` may not name a garment.

    The rule is that a prompted example must be a legal emission. Annotating it
    "shape only" is weaker than making it legal.
    """

    #: ids the canonical naming rule forbids: a number identifies no source cue
    NUMBERED = re.compile(r'"(cast|loc|prop|fac|cul|nar|ke|subloc|age|state)_\d+"')

    #: garments and body parts, which belong to the cast phase's wardrobe and
    #: physiological fields and never to a frame's framing note
    WARDROBE_WORDS = re.compile(
        r"\b(coat|jacket|shell|jeans|trousers|shirt|dress|robe|boots|shoes|hat|cap|"
        r"uniform|kit|scarf|gloves|skirt|hair|skin|eyes)\b",
        re.I,
    )

    def _prompt_files(self) -> list[Path]:
        return sorted(PROMPTS.rglob("*.md"))

    def _example_files(self) -> list[Path]:
        return sorted((ROOT / "schemas").glob("*_example.json"))

    def test_no_prompt_demonstrates_a_numbered_id(self) -> None:
        for path in self._prompt_files():
            text = path.read_text(encoding="utf-8")
            # The naming rule may quote a bad id to name it as bad; only lines
            # that are not doing that count.
            offenders = [
                m.group(0)
                for line in text.splitlines()
                if "answers to no spelling" not in line and "never a number" not in line
                for m in self.NUMBERED.finditer(line)
            ]
            with self.subTest(prompt=path.name):
                self.assertEqual(offenders, [], f"{path.name} demonstrates {sorted(set(offenders))}")

    def test_no_schema_example_demonstrates_a_numbered_id(self) -> None:
        for path in self._example_files():
            with self.subTest(example=path.name):
                found = sorted({m.group(0) for m in self.NUMBERED.finditer(path.read_text(encoding="utf-8"))})
                self.assertEqual(found, [], f"{path.name} demonstrates {found}")

    def test_one_prefix_per_concept_across_every_surface(self) -> None:
        """Story key events are `ke_*` in the prompt, the example and the cut.

        Three prefixes shipped for one concept — `evt_*` in the story prompt,
        `key_1` in its example, `ke_*` in the cut — and the cut matches
        `source_event_id` to a story key event by exact string, so no matter
        which document the story agent followed, every shot traced to nothing.
        """
        story_prompt = (PROMPTS / "story_agent.md").read_text(encoding="utf-8")
        # The claim, not the layout: the story prompt's key_events block mints
        # `ke_*` and says nothing about `evt_*` except that it is something else.
        block = story_prompt.split('"key_events"', 1)
        self.assertEqual(len(block), 2, "story prompt declares no key_events shape")
        self.assertIn('"ke_*"', block[1][:400])
        self.assertNotIn('"id": "evt_*"', story_prompt)
        story_example = json.loads((ROOT / "schemas" / "story_graph_example.json").read_text(encoding="utf-8"))
        for event in story_example.get("key_events") or []:
            with self.subTest(key_event=event.get("id")):
                self.assertTrue(str(event.get("id", "")).startswith("ke_"), event)
        cut_example = (ROOT / "schemas" / "cut_graph_example.json").read_text(encoding="utf-8")
        for sid in re.findall(r'"source_event_id":\s*"([^"]+)"', cut_example):
            with self.subTest(source_event_id=sid):
                self.assertTrue(sid.startswith("ke_"), sid)

    def test_no_state_id_is_shared_by_two_owners(self) -> None:
        """A bare `state_id` says nothing about who owns it.

        The mandate asks for ids specific enough to read alone, and the examples
        were teaching the opposite: `state_on_duty` sat under both Lila and
        Marco in three of them. The earlier legality check only looked for
        *numbered* ids, so it walked straight past a state id shared by two
        characters — which is the ambiguity the rule exists to remove.
        """
        for path in self._example_files():
            doc = json.loads(path.read_text(encoding="utf-8"))
            owners: dict[str, set] = {}

            def walk(node, owner=None):
                if isinstance(node, dict):
                    own = (
                        node.get("cast_id") or node.get("speaker_id")
                        or node.get("prop_id") or owner
                    )
                    if node.get("state_id"):
                        owners.setdefault(node["state_id"], set()).add(own or "?")
                    for value in node.values():
                        walk(value, own)
                elif isinstance(node, list):
                    for value in node:
                        walk(value, owner)

            walk(doc)
            shared = {s: sorted(w) for s, w in owners.items() if len(w) > 1}
            with self.subTest(example=path.name):
                self.assertEqual(shared, {}, f"{path.name} shares a state id: {shared}")

    def test_an_id_identifies_the_name_it_is_attached_to(self) -> None:
        """`cast_lila` must not be the id of a character called Aud.

        A global rename dragged the pier example's handles into the lighthouse
        one, so an example taught that an id need not match the name it
        identifies — which is CANONICAL NAMING Rule 1 inverted, demonstrated.
        """
        for path in self._example_files():
            text = path.read_text(encoding="utf-8")
            pairs = re.findall(
                r'"(?:speaker_id|cast_id)":\s*"(cast_[a-z_]+)"[^}]*?"speaker_name":\s*"([^"]+)"',
                text,
                re.S,
            )
            for cast_id, name in pairs:
                handle = cast_id[len("cast_"):].split("_")[0]
                with self.subTest(example=path.name, cast_id=cast_id, name=name):
                    self.assertIn(
                        handle,
                        name.lower(),
                        f"{path.name}: {cast_id} is the id of {name!r}",
                    )

    def test_no_frames_example_dresses_the_character_in_appearance_note(self) -> None:
        """`appearance_note` reports the pointed state; it does not re-choose it."""
        for name in ("frames_graph_example.json", "frames_response_example.json"):
            text = (ROOT / "schemas" / name).read_text(encoding="utf-8")
            for note in re.findall(r'"appearance_note":\s*"([^"]*)"', text):
                with self.subTest(example=name, note=note):
                    self.assertIsNone(
                        self.WARDROBE_WORDS.search(note),
                        f"{name} teaches wardrobe in a framing note: {note!r}",
                    )

    def test_no_prompt_names_a_layout_the_template_table_lacks(self) -> None:
        """The comic scope overlay taught `nine-panel`; no such template exists."""
        for path in self._prompt_files():
            text = path.read_text(encoding="utf-8").lower()
            with self.subTest(prompt=path.name):
                self.assertNotIn("nine-panel grid is nine", text)
                self.assertNotIn("nine_grid", text)

    def test_the_cut_prompt_points_at_a_field_that_exists(self) -> None:
        """The trailer's central decision went to a `promise` field with no home."""
        schema = json.loads((ROOT / "schemas" / "cut.schema.json").read_text(encoding="utf-8"))
        text = (PROMPTS / "cut_agent.md").read_text(encoding="utf-8")
        self.assertIn("knowledge.discloses", text)
        self.assertIn("There is no top-level `promise` field", text)
        # and the field it now names is really the one the checker reads
        self.assertIn("knowledge", json.dumps(schema))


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
        self.assertIn("reaches nobody", block)

    def test_the_report_agrees_with_the_resolver_on_an_undeclared_surname(self) -> None:
        """The report used to miss the collision its own module opens with.

        `canonical_report` recorded only the first name token while
        `resolve_entity`'s last pass matches any token — so two Alsires who
        never declared the surname as an alias were refused at runtime and
        absent from the report that exists to warn about it.
        """
        cast = [
            {"id": "cast_lyra", "name": "Lyra Alsire"},
            {"id": "cast_lyron", "name": "Commander Lyron Alsire"},
        ]
        self.assertFalse(resolve_speaker("Alsire", cast).ok)
        clashes = naming_clashes(world_naming_report({"cast": cast}))
        self.assertEqual([c["handle"] for c in clashes], ["alsire"])

    def test_a_spelling_another_entity_wins_outright_is_not_claimed(self) -> None:
        """Exact name beats a declared alias, so the alias reaches somebody else."""
        cast = [
            {"id": "cast_captain", "name": "Captain"},
            {"id": "cast_reyes", "name": "Ana Reyes", "aliases": ["Captain"]},
        ]
        rows = {r["id"]: r for r in canonical_report(cast, prefix="cast_")}
        self.assertNotIn("captain", rows["cast_reyes"]["handles"])
        self.assertEqual(
            rows["cast_reyes"]["shadowed"],
            [{"handle": "captain", "won_by": "cast_captain"}],
        )
        self.assertIn("reaches cast_captain instead", format_declared_names({"cast": list(rows.values())}))

    def test_no_family_is_dropped_when_the_listing_is_long(self) -> None:
        """Truncating the joined body could delete whole later families.

        A silently absent family reads as a world that declared none — the
        exact failure this block exists to prevent.
        """
        world = {
            "cast": [{"id": f"cast_{i:03d}", "name": f"Person Number {i}"} for i in range(120)],
            "props": [{"id": "prop_compass", "name": "The Alsire Compass"}],
        }
        block = format_declared_names(world_naming_report(world), max_chars=2_000)
        self.assertIn("### cast", block)
        self.assertIn("### props", block)
        self.assertIn("prop_compass", block)
        self.assertIn("omitted from this listing", block)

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


class StoryOwnsTheTellingTests(unittest.TestCase):
    """Genre is a property of the telling; the rest of atmosphere is the place's.

    One world can host a romance, a noir and a comedy, and none of them changes
    its weather baseline or its light signature. World stays the fallback, so a
    story that declares no genre resolves exactly as it did before.
    """

    WORLD = {"genre": "salt-worn coastal mystery", "tone": "patient", "light_signature": "sodium"}

    def test_a_story_genre_wins_and_says_so(self) -> None:
        from storyatom.graph.atmosphere import effective_atmosphere

        got = effective_atmosphere(world=self.WORLD, story={"genre": "kitchen-sink comedy"})
        self.assertEqual(got["genre"], "kitchen-sink comedy")
        self.assertEqual(got["inherited_from"]["genre"], "story")

    def test_without_a_story_genre_the_world_still_owns_it(self) -> None:
        from storyatom.graph.atmosphere import effective_atmosphere

        for story in (None, {}, {"genre": "  "}, {"atmosphere": {}}):
            with self.subTest(story=story):
                got = effective_atmosphere(world=self.WORLD, story=story)
                self.assertEqual(got["genre"], "salt-worn coastal mystery")
                self.assertEqual(got["inherited_from"]["genre"], "world")

    def test_the_cascade_is_one_function_with_two_callers(self) -> None:
        """`resolve_frame_atmosphere` must only stamp what the pure call decides.

        Two implementations of one cascade is how a projection and a frame end
        up disagreeing about the register a shot was composed in.
        """
        from storyatom.graph.atmosphere import effective_atmosphere, resolve_frame_atmosphere

        scene = {"atmosphere": {"light": "dusk through the lattice"}}
        beat = {"time_of_day": "night", "atmosphere": {"sound": "rain on the gutter"}}
        pure = effective_atmosphere(world=self.WORLD, scene=scene, beat=beat)
        frame = resolve_frame_atmosphere({}, beat=beat, scene=scene, world=self.WORLD)
        self.assertEqual(frame["atmosphere"], pure)
        # and the legacy scalar stays in step
        self.assertEqual(frame["time_of_day"], "night")

    def test_the_story_prompt_and_schema_agree_on_the_new_fields(self) -> None:
        schema = json.loads((ROOT / "schemas" / "story.schema.json").read_text(encoding="utf-8"))
        props = schema["properties"]
        for field in ("genre", "arcs", "key_events"):
            with self.subTest(field=field):
                self.assertIn(field, props)
        weight = props["key_events"]["items"]["properties"]["weight"]["enum"]
        self.assertEqual(weight, ["setup", "turn", "reveal", "button"])
        text = (PROMPTS / "story_agent.md").read_text(encoding="utf-8")
        for term in weight:
            self.assertIn(term, text)
        vocab = (PROMPTS / "vocabulary_contract.md").read_text(encoding="utf-8")
        self.assertIn("key_events[].weight", vocab)

    def test_an_arc_is_declared_as_states_not_prose(self) -> None:
        """An arc naming no state reaches no drawing."""
        schema = json.loads((ROOT / "schemas" / "story.schema.json").read_text(encoding="utf-8"))
        arc = schema["properties"]["arcs"]["items"]["properties"]
        for field in ("cast_id", "from_state_id", "to_state_id", "via_key_events", "change"):
            with self.subTest(field=field):
                self.assertIn(field, arc)
        example = json.loads((ROOT / "schemas" / "story_graph_example.json").read_text(encoding="utf-8"))
        arcs = example.get("arcs") or []
        self.assertTrue(arcs, "the story example does not demonstrate the arc channel")
        self.assertTrue(str(arcs[0]["cast_id"]).startswith("cast_"))
        self.assertTrue(all(k.startswith("ke_") for k in arcs[0]["via_key_events"]))

    def test_the_cut_list_stayed_cut(self) -> None:
        """Fields with no leaf spend must not have crept into the story schema."""
        schema = json.loads((ROOT / "schemas" / "story.schema.json").read_text(encoding="utf-8"))
        for field in (
            "theme", "themes", "stakes", "motifs", "tone", "audience", "rating",
            "narrative_order", "pacing", "central_dramatic_question", "act_map",
        ):
            with self.subTest(field=field):
                self.assertNotIn(field, schema["properties"])


class BeatsStopsPayingForCopiesTests(unittest.TestCase):
    """Beats was 48.6% of a live film run's bill, and paid twice for two things.

    `edges.dialogue`: `beat_agent.md` instructed the agent to mirror every
    spoken line there, and `normalize.py` reads `dialogue_block` *first* and
    writes the same normalised list to both fields — so the mirror was read only
    when `dialogue_block` was absent, which the prompt forbids. 122,135
    characters of output paid for, discarded and regenerated.

    `enrichments.locations`: shipped inside `PARTICIPATING ENTITIES` *and* as
    `SUB_LOCATION GEOGRAPHY`. One live beat call carried PE 28,724 chars of
    which 15,343 were location enrichment, beside a GEO block of 15,259 holding
    the same view prose.
    """

    def test_normalize_rebuilds_the_dialogue_mirror_from_the_block(self) -> None:
        """Which is why the agent no longer needs to write it."""
        from storyatom.graph.normalize import normalize_beats_for_scene

        doc = {"parent_scene_id": "scene_001", "beats": [{
            "id": "beat_scene_001_001", "order": 1,
            "events": [{"id": "evt_beat_scene_001_001_001", "description": "x",
                        "dialogue_block": [{"order": 1, "speaker_id": "cast_a",
                                            "speaker_name": "A", "line": "Hello."}]}]}]}
        out = normalize_beats_for_scene("scene_001", doc, remarks=[])
        event = out["beats"][0]["events"][0]
        self.assertEqual(
            event["edges"]["dialogue"], event["dialogue_block"],
            "the pipeline must rebuild edges.dialogue, or dropping the mirror loses it",
        )
        self.assertTrue(event["dialogue_block"])

    def test_the_prompt_no_longer_asks_for_the_mirror(self) -> None:
        text = (PROMPTS / "beat_agent.md").read_text(encoding="utf-8")
        self.assertNotIn("mirrored into\n   `events[].edges.dialogue`", text)
        self.assertIn("Do **not** also write `events[].edges.dialogue`", text)

    def test_beats_context_ships_the_location_views_once(self) -> None:
        from storyatom.pipeline import PipelineOrchestrator as P

        world = {"cast": [{"id": "cast_a", "name": "A"}],
                 "locations": [{"id": "loc_1", "name": "L"}], "props": []}
        enr = {"cast": {"cast_a": {"ages": [{"age_id": "age_1", "states": [{"id": "state_x"}]}]}},
               "locations": {"loc_1": {"interior": {"sub_locations": [
                   {"id": "subloc_k", "north_view": "x" * 4000}]}}}}
        slim = P._world_participants(world, cast_ids=["cast_a"], location_ids=["loc_1"],
                                     enrichments=enr, skip_location_enrichment=True)
        full = P._world_participants(world, cast_ids=["cast_a"], location_ids=["loc_1"],
                                     enrichments=enr)
        self.assertLess(len(json.dumps(slim)), len(json.dumps(full)) // 2)
        # what must survive: the cast enrichment, and the location's identity
        self.assertIn("cast", slim["enrichments"])
        self.assertNotIn("locations", slim["enrichments"])
        self.assertTrue(slim["locations"], "the location node itself must still be listed")

    def test_other_callers_keep_the_location_enrichment(self) -> None:
        """Only beats has a separate geography block; nobody else should lose it."""
        from storyatom.pipeline import PipelineOrchestrator as P

        enr = {"locations": {"loc_1": {"interior": {"sub_locations": [{"id": "subloc_k"}]}}}}
        default = P._world_participants({"locations": [{"id": "loc_1"}]},
                                        location_ids=["loc_1"], enrichments=enr)
        self.assertIn("locations", default["enrichments"])


class TheSchemasAreActuallyRunTests(unittest.TestCase):
    """84,843 characters of schema, read by nothing but tests.

    Eight `schemas/*.schema.json` described every phase and the only non-test
    reference in the codebase was a comment in `cut.py`. So
    `genotype.gender: "woman"` passed, a key event with no `id` passed, and the
    first sign of trouble was a downstream phase pointing at a field that never
    arrived. Two independent audits reached the same verdict: not dead weight to
    delete — a check that was never connected.
    """

    def test_every_phase_names_a_schema_that_exists(self) -> None:
        from storyatom.graph.validate import PHASE_SCHEMA

        for phase, name in PHASE_SCHEMA.items():
            with self.subTest(phase=phase):
                self.assertTrue((ROOT / "schemas" / name).is_file(), name)

    def test_the_response_examples_satisfy_their_own_schemas(self) -> None:
        """The example is the shape contract, so it must pass the schema.

        This is what pins the two to each other: a schema that drifts from the
        example it describes would otherwise fail every real run silently.
        """
        from storyatom.graph.validate import validate_phase

        for phase, example in (
            ("world", "world_graph_example.json"),
            ("story", "story_graph_example.json"),
            ("scenes", "scene_graph_example.json"),
            ("beats", "beat_graph_example.json"),
            ("cut", "cut_graph_example.json"),
        ):
            doc = json.loads((ROOT / "schemas" / example).read_text(encoding="utf-8"))
            with self.subTest(phase=phase, example=example):
                self.assertEqual(validate_phase(doc, phase, workspace=ROOT), [])

    def test_a_bad_enum_is_caught_rather_than_passed(self) -> None:
        from storyatom.graph.validate import validate_phase

        doc = json.loads((ROOT / "schemas" / "story_graph_example.json").read_text(encoding="utf-8"))
        doc["key_events"][0]["weight"] = "portentous"
        found = validate_phase(doc, "story", workspace=ROOT)
        self.assertTrue(found)
        self.assertEqual(found[0]["code"], "schema_violation")
        self.assertEqual(found[0]["severity"], "error")

    def test_a_missing_schema_is_silent_not_clean(self) -> None:
        """An absent validator must not read as a clean document."""
        from storyatom.graph.validate import validate_phase

        self.assertEqual(validate_phase({}, "no_such_phase", workspace=ROOT), [])

    def test_it_never_mutates_the_document(self) -> None:
        from storyatom.graph.validate import validate_phase

        doc = {"logline": "x"}
        validate_phase(doc, "story", workspace=ROOT)
        self.assertEqual(doc, {"logline": "x"})

    def test_the_story_layer_survives_packaging(self) -> None:
        """`genre` and `arcs` were authored, stored, and dropped at coalesce.

        The story block was assembled from an explicit key list written before
        those fields existed, so both reached the atmosphere cascade — which
        reads `story.json` — and vanished from the packaged graph and the wiki.
        """
        import inspect

        from storyatom.graph import coalesce

        src = inspect.getsource(coalesce)
        block = src.split('"story": {', 1)[1].split("},", 1)[0]
        for field in ('"genre"', '"arcs"'):
            with self.subTest(field=field):
                self.assertIn(field, block)


class TheDialogueContractNamesItsOwnBlocksTests(unittest.TestCase):
    """The contract said "point at the source" and never said where the list was.

    Two blocks carry the work — `## DIALOGUE INDEX` for the scene phase and
    `## DIALOGUE TO PLACE` for beats, pages and cut — and the shared contract in
    every system prompt named neither. An agent was told to place every line
    without being told which block held them or that the heading count was a
    denominator it owed back.
    """

    CONTRACT = (PROMPTS / "dialogue_contract.md").read_text(encoding="utf-8")

    def test_it_names_the_blocks_the_phases_actually_receive(self) -> None:
        for block in ("## DIALOGUE INDEX", "## DIALOGUE TO PLACE"):
            with self.subTest(block=block):
                self.assertIn(block, self.CONTRACT)

    def test_the_block_names_match_what_the_code_emits(self) -> None:
        from storyatom.ingest.excerpts import format_dialogue_index
        from storyatom.pipeline import PipelineOrchestrator as P

        index = format_dialogue_index(
            [{"line": 12, "speaker": "LYRA", "said": "It's warm.",
              "excerpt": {"in": [12, 0], "out": [12, 0]}}]
        )
        self.assertIn("## DIALOGUE INDEX", index)
        worklist = P._dialogue_to_place(
            {"dialogue": [{"line": "It's warm.", "speaker_id": "cast_lyra",
                           "excerpt": {"in": [12, 0], "out": [12, 0]}}]},
            unit="panel",
        )
        self.assertIn("## DIALOGUE TO PLACE", worklist)

    def test_it_states_the_count_as_a_denominator(self) -> None:
        self.assertIn("denominator", self.CONTRACT)

    def test_it_says_to_size_the_containers_from_the_line_count(self) -> None:
        """Choosing the shape first is how a piece loses its script."""
        self.assertIn("Size the containers from the line count", self.CONTRACT)

    def test_an_overflow_must_be_declared_rather_than_dropped(self) -> None:
        self.assertIn("do not quietly drop them", self.CONTRACT)
        self.assertIn("assumptions", self.CONTRACT)

    def test_every_role_receives_all_of_it(self) -> None:
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        from audit_prompt_cache import ROLES, offline_agent, role_system

        agent = offline_agent()
        for name, role_file, example, _provider in ROLES:
            system = role_system(agent, role_file, example, "balanced", "full-feature")
            with self.subTest(role=name):
                self.assertIn("## DIALOGUE TO PLACE", system)
                self.assertIn("do not quietly drop them", system)


class ReferenceImagesAreAskedForTests(unittest.TestCase):
    """Images reach world and story; nothing told either phase to look at them.

    They did carry setting and species — a live run wrote `catfolk`, living-tree
    terraces and rainbow-throwing falls straight off the pictures. What they did
    not carry was a per-character constant: the reference shows Bok with white
    hair and both runs encoded `earth brown`, which every state then inherited.
    """

    def test_both_phases_that_receive_images_are_told_to_read_them(self) -> None:
        for name in ("world_prompt.md", "story_agent.md"):
            with self.subTest(prompt=name):
                text = (PROMPTS / name).read_text(encoding="utf-8")
                self.assertIn("Reference images", text)

    def test_the_world_prompt_says_an_observation_outranks_an_inference(self) -> None:
        text = (PROMPTS / "world_prompt.md").read_text(encoding="utf-8")
        self.assertIn("outranks an inferred one", text)
        # and says why it cannot be repaired later
        self.assertIn("the picture does not travel", text)

    def test_the_story_prompt_does_not_let_images_reopen_the_world(self) -> None:
        text = (PROMPTS / "story_agent.md").read_text(encoding="utf-8")
        self.assertIn("must not do is re-decide what the world phase already declared", text)

    def test_the_call_directive_is_conditional_on_images_being_attached(self) -> None:
        from storyatom.pipeline import PipelineOrchestrator as P

        self.assertEqual(P._image_directive(None, phase="world"), "")
        self.assertEqual(P._image_directive([], phase="story"), "")
        world = P._image_directive(["a", "b", "c"], phase="world")
        self.assertIn("3 REFERENCE IMAGE(S)", world)
        self.assertIn("permanent colouring", world)
        story = P._image_directive(["a"], phase="story")
        self.assertIn("1 REFERENCE IMAGE(S)", story)
        self.assertIn("Do not re-decide entities", story)


class AVehicleTheStoryEntersIsTwoNodesTests(unittest.TestCase):
    """The world prompt contradicted itself and both live runs lost a setting.

    It said "a story also happens inside vehicles… these are locations" in one
    place and listed vehicles among props in another. Forced to choose, the
    agent picked prop — `prop_shuttle`, no shuttle interior — on both the comic
    and the film run independently. Seven film frames written inside a cabin
    climbing past the atmosphere were then staged against `loc_lyr_high_forest`,
    because that was the nearest location that existed.
    """

    def _flag(self, world):
        from storyatom.graph.naming import enterable_prop_flags

        return [f["code"] for f in enterable_prop_flags(world)]

    def test_an_unlinked_vehicle_is_flagged(self) -> None:
        world = {"props": [{"id": "prop_shuttle", "name": "colony shuttle"}]}
        self.assertEqual(self._flag(world), ["enterable_prop_without_interior"])

    def test_a_linked_pair_is_silent(self) -> None:
        world = {
            "props": [{"id": "prop_shuttle", "name": "colony shuttle",
                       "location_id": "loc_shuttle_interior"}],
            "locations": [{"id": "loc_shuttle_interior", "name": "shuttle cabin",
                           "prop_id": "prop_shuttle"}],
        }
        self.assertEqual(self._flag(world), [])

    def test_the_link_is_accepted_from_either_side(self) -> None:
        world = {
            "props": [{"id": "prop_shuttle", "name": "colony shuttle"}],
            "locations": [{"id": "loc_cabin", "name": "cabin", "prop_id": "prop_shuttle"}],
        }
        self.assertEqual(self._flag(world), [])

    def test_it_matches_whole_words_only(self) -> None:
        """A substring scan makes `car` match `cargo` — the guessing this repo removed."""
        for name in ("cargo crate", "podium", "scarf", "cartography kit"):
            with self.subTest(prop=name):
                self.assertEqual(self._flag({"props": [{"id": "prop_x", "name": name}]}), [])

    def test_both_families_carry_the_link_in_the_schema(self) -> None:
        schema = json.loads((ROOT / "schemas" / "world.schema.json").read_text(encoding="utf-8"))
        self.assertIn("location_id", schema["properties"]["props"]["items"]["properties"])
        self.assertIn("prop_id", schema["properties"]["locations"]["items"]["properties"])

    def test_the_prompt_no_longer_lists_vehicles_as_plain_props(self) -> None:
        text = (PROMPTS / "world_prompt.md").read_text(encoding="utf-8")
        self.assertNotIn("(items, vehicles, furniture", text)
        self.assertIn("two nodes", text)


class ACoverageBacklogReachesTheAgentTests(unittest.TestCase):
    """A dropped line cannot be re-placed from a count.

    Measured on a live comic run: `dialogue_dropped` fired 445 times, the cap
    showed the agent two of them, and four full revision passes moved
    445 -> 445 -> 445 -> 402. It was told the number and never the lines, so it
    could not place 443 items it had never seen. The cap is right for "you drew
    a spread on a recto" and wrong for "these specific lines are missing", where
    the outstanding list *is* the fix.
    """

    def _drops(self, n):
        return [
            {"code": "dialogue_dropped", "severity": "error", "path": "scene_to_panel",
             "message": f"lost crossing scene to panel: line {i}"}
            for i in range(n)
        ]

    def test_the_outstanding_lines_are_listed_not_counted(self) -> None:
        from storyatom.pipeline import PipelineOrchestrator as P

        out = P.remark_feedback(self._drops(445))
        shown = out.count("lost crossing scene to panel")
        self.assertGreaterEqual(shown, 300, "the agent is still being told a number, not the lines")
        self.assertIn("place these first", out)

    def test_a_non_coverage_code_is_still_capped(self) -> None:
        """The cap exists so one systemic fault cannot swamp the work."""
        from storyatom.pipeline import PipelineOrchestrator as P

        noisy = [
            {"code": "panel_view_unknown", "severity": "warning", "path": f"p{i}",
             "message": "view 'east' is not one of the six"}
            for i in range(50)
        ]
        out = P.remark_feedback(noisy)
        self.assertEqual(out.count("view 'east'"), 2)
        self.assertIn("more of the same", out)

    def test_the_backlog_stays_small_beside_the_work(self) -> None:
        """13k of backlog against a 200k page prompt is affordable; 200k is not."""
        from storyatom.pipeline import PipelineOrchestrator as P

        self.assertLess(len(P.remark_feedback(self._drops(5000))), 40_000)


class ALostCameraFacingIsReportedTests(unittest.TestCase):
    """The frame's one spatial decision could fail in total silence.

    A facing that does not resolve builds no `camera_facing_direction` edge, so
    the shot points at none of the sub_location's six views and is composed
    against no set — the entire location enrichment reaches that frame not at
    all. Nothing said so: there was no flag code for it in normalize, continuity
    or staging, and the unreadable string stayed on `camera.facing_direction`,
    leaving an off-enum value in a field the vocabulary contract calls closed.
    """

    def _frame(self, facing):
        from storyatom.graph.normalize import normalize_frame

        remarks: list = []
        out = normalize_frame(
            {"shot_description": "x", "camera": {"facing_direction": facing}},
            parent_scene_id="scene_001", parent_beat_id="beat_scene_001_001",
            event_id_str="evt_beat_scene_001_001_001", remarks=remarks,
        )
        view = (out.get("camera_facing_direction") or {}).get("view")
        return view, [(r["code"], r["severity"]) for r in remarks]

    def test_an_unreadable_facing_is_an_error_not_a_silence(self) -> None:
        for facing in ("left", "toward the door", "behind her"):
            with self.subTest(facing=facing):
                view, remarks = self._frame(facing)
                self.assertIsNone(view, "an unreadable facing selected a view anyway")
                self.assertEqual(remarks, [("camera_facing_unresolved", "error")])

    def test_a_synonym_resolves_without_complaint(self) -> None:
        """`ne` *is* northeast. Warning on it would train agents to ignore the flag."""
        for facing in ("north", "northeast", "NE", "north-east"):
            with self.subTest(facing=facing):
                view, remarks = self._frame(facing)
                self.assertTrue(view)
                self.assertEqual(remarks, [])

    def test_east_and_west_are_unresolved_rather_than_folded(self) -> None:
        """This plan has six directions and no pure east or west.

        They used to fold onto the nearest diagonal, which put the shot against
        a real wall of a real room that the word did not name — a guess dressed
        as a translation. An unmappable facing is now reported and left empty,
        which is the outcome an agent can actually act on.
        """
        for facing in ("east", "west"):
            with self.subTest(facing=facing):
                view, remarks = self._frame(facing)
                self.assertIsNone(view)
                self.assertEqual(remarks, [("camera_facing_unresolved", "error")])

    def test_a_direction_buried_in_prose_is_not_read_out_of_it(self) -> None:
        """A substring scan resolved any sentence containing a compass word."""
        for facing in ("facing north please", "camera somewhere near the south wall"):
            with self.subTest(facing=facing):
                view, remarks = self._frame(facing)
                self.assertIsNone(view)
                self.assertEqual(remarks, [("camera_facing_unresolved", "error")])

    def test_an_absent_facing_stays_quiet(self) -> None:
        """Not every frame decides a direction; only a stated-and-unreadable one is a fault."""
        for facing in ("", None):
            with self.subTest(facing=facing):
                self.assertEqual(self._frame(facing)[1], [])


class TheAgeJoinDoesNotEatTheWardrobeTests(unittest.TestCase):
    """The one deterministic pass that destroyed payload instead of flagging it.

    `apply_cast_enrichment` joined enrich ages to world ages by exact string and
    deleted every state under any age that missed — a whole character's
    wardrobe, as a *warning*. Every `cast_age_state` pointing at those states
    then resolved to nothing and every shot of that character drew from no
    reference, which no rendered artifact shows.

    The contract pushes agents toward the miss: CANONICAL NAMING asks for the
    shortest identifying handle, so an enrich call told to match
    `age_lyra_adult` reasonably writes `age_adult`.
    """

    STATES = [{"id": "state_lyra_on_duty", "name": "on duty"},
              {"id": "state_lyra_soaked", "name": "soaked"}]

    def _merge(self, world_ages, *enrich_ages):
        from storyatom.graph.normalize import apply_cast_enrichment

        remarks: list = []
        person = {"id": "cast_lyra", "name": "Lyra Alsire", "ages": [dict(a) for a in world_ages]}
        out = apply_cast_enrichment(
            person,
            {"cast_id": "cast_lyra",
             "ages": [{"age_id": a, "states": self.STATES} for a in enrich_ages]},
            remarks=remarks,
        )
        return ({a["id"]: len(a.get("states") or []) for a in out.get("ages") or []},
                [r["code"] for r in remarks], remarks)

    ONE = [{"id": "age_lyra_adult", "label": "adult"}]
    TWO = [{"id": "age_lyra_child", "label": "child"},
           {"id": "age_lyra_adult", "label": "adult"}]

    def test_a_short_handle_resolves_to_the_declared_age(self) -> None:
        per, codes, _ = self._merge(self.TWO, "age_adult")
        self.assertEqual(per["age_lyra_adult"], 2)
        self.assertIn("cast_enrich_age_id_resolved", codes)

    def test_it_resolves_to_the_right_age_not_merely_to_one(self) -> None:
        """`age_child` must not land on the adult sheet."""
        per, _, _ = self._merge(self.TWO, "age_child")
        self.assertEqual(per["age_lyra_child"], 2)
        self.assertEqual(per["age_lyra_adult"], 0)

    def test_two_loose_handles_both_land_correctly(self) -> None:
        per, _, _ = self._merge(self.TWO, "age_child", "age_adult")
        self.assertEqual(per, {"age_lyra_child": 2, "age_lyra_adult": 2})

    def test_a_sole_empty_age_takes_the_states_rather_than_losing_them(self) -> None:
        per, codes, _ = self._merge(self.ONE, "age_totally_unrelated")
        self.assertEqual(per["age_lyra_adult"], 2)
        self.assertIn("cast_enrich_ages_folded", codes)

    def test_an_unresolvable_id_among_several_ages_is_an_error(self) -> None:
        """Refusing to guess is right; calling the loss a warning was not."""
        per, codes, remarks = self._merge(self.TWO, "age_nonsense")
        self.assertEqual(sum(per.values()), 0)
        self.assertIn("cast_enrich_unmatched_ages_dropped", codes)
        lost = next(r for r in remarks if r["code"] == "cast_enrich_unmatched_ages_dropped")
        self.assertEqual(lost["severity"], "error")
        self.assertIn("2 wardrobe state(s) are lost", lost["message"])

    def test_an_exact_match_still_needs_no_resolution(self) -> None:
        per, codes, _ = self._merge(self.TWO, "age_lyra_adult")
        self.assertEqual(per["age_lyra_adult"], 2)
        self.assertEqual(codes, [])


class ScopedIdsClashInsideTheirOwnerTests(unittest.TestCase):
    """`age_*`, `state_*` and `subloc_*` are scoped, so the global report is blind to them.

    Two locations may each hold a kitchen and two characters may each have a
    night state — those resolve through a pointer that carries the owner, so
    reporting them would push authors to rename ids that never collide. One
    location holding two "stair"s is the real collision, and it was invisible.
    """

    def test_two_locations_may_each_hold_a_kitchen(self) -> None:
        from storyatom.graph.naming import scoped_clashes

        world = {"locations": [
            {"id": "loc_a", "interior": {"sub_locations": [{"id": "subloc_kitchen", "name": "kitchen"}]}},
            {"id": "loc_b", "interior": {"sub_locations": [{"id": "subloc_kitchen", "name": "kitchen"}]}},
        ]}
        self.assertEqual(scoped_clashes(world), [])

    def test_one_location_holding_two_stairs_is_a_clash(self) -> None:
        from storyatom.graph.naming import scoped_clashes

        world = {"locations": [{"id": "loc_tower", "interior": {"sub_locations": [
            {"id": "subloc_stair_lower", "name": "stair"},
            {"id": "subloc_stair_upper", "name": "stair"},
        ]}}]}
        found = scoped_clashes(world)
        self.assertEqual([c["family"] for c in found], ["sub_locations"])
        self.assertEqual(found[0]["owner"], "loc_tower")
        self.assertEqual(found[0]["handle"], "stair")
        self.assertEqual(found[0]["ids"], ["subloc_stair_lower", "subloc_stair_upper"])

    def test_two_characters_may_each_have_a_night_state(self) -> None:
        from storyatom.graph.naming import scoped_clashes

        entities = {"cast": {
            "cast_lyra": {"ages": [{"age_id": "age_1", "states": [{"id": "state_night", "name": "night"}]}]},
            "cast_kirya": {"ages": [{"age_id": "age_1", "states": [{"id": "state_night", "name": "night"}]}]},
        }}
        self.assertEqual(scoped_clashes({}, entities), [])

    def test_one_age_carrying_two_night_states_is_a_clash(self) -> None:
        from storyatom.graph.naming import scoped_clashes

        entities = {"cast": {"cast_lyra": {"ages": [{"age_id": "age_adult", "states": [
            {"id": "state_night_walk", "name": "night"},
            {"id": "state_night_vigil", "name": "night"},
        ]}]}}}
        found = scoped_clashes({}, entities)
        self.assertEqual([c["family"] for c in found], ["states"])
        self.assertEqual(found[0]["owner"], "cast_lyra/age_adult")

    def test_story_families_join_the_global_report_by_id_only(self) -> None:
        """A key event's summary is prose, not a name.

        Feeding it to `name_tokens` would make every noun a handle, so two
        events that both mention a compass would report as a clash over a word
        neither is reachable by.
        """
        from storyatom.graph.naming import naming_clashes, world_naming_report

        story = {
            "narratives": [{"id": "nar_the_debt", "title": "The debt"}],
            "key_events": [
                {"id": "ke_compass_warms", "summary": "The compass warms on the pier."},
                {"id": "ke_compass_cracks", "summary": "The compass cracks on the stones."},
            ],
        }
        report = world_naming_report({}, story)
        self.assertIn("narratives", report)
        self.assertIn("key_events", report)
        self.assertEqual(naming_clashes(report), [])
        handles = {r["id"]: r["handles"] for r in report["key_events"]}
        self.assertNotIn("compass", handles["ke_compass_warms"])


class DressRegistersAreCheckedTests(unittest.TestCase):
    """`DRESS_REGISTERS` was defined at culture.py:52 and read by nothing."""

    CULTURES = [{
        "id": "cul_kel", "name": "Kel Ashani",
        "dress": {"everyday": {"top": "linen wrap"}, "labor": {"top": "oiled canvas"}},
    }]

    def _state(self, **wardrobe):
        return {"cast_id": "cast_lyra", "ages": [{"age_id": "age_adult", "states": [
            {"id": "state_x", "wardrobe": {"culture_id": "cul_kel", **wardrobe}}]}]}

    def test_an_off_list_register_is_flagged(self) -> None:
        from storyatom.graph.culture import wardrobe_culture_flags

        flags = wardrobe_culture_flags(self._state(culture_register="court"), cultures=self.CULTURES)
        self.assertIn("wardrobe_register_unknown", [f["code"] for f in flags])

    def test_a_register_this_culture_never_declared_is_flagged(self) -> None:
        """The worse failure: on the list, well-formed, and resolves to nothing."""
        from storyatom.graph.culture import wardrobe_culture_flags

        flags = wardrobe_culture_flags(
            self._state(culture_register="ceremonial"), cultures=self.CULTURES
        )
        codes = [f["code"] for f in flags]
        self.assertIn("wardrobe_register_undeclared", codes)
        self.assertIn("declares only everyday, labor", flags[0]["message"])

    def test_a_declared_register_passes(self) -> None:
        from storyatom.graph.culture import wardrobe_culture_flags

        flags = wardrobe_culture_flags(self._state(culture_register="labor"), cultures=self.CULTURES)
        self.assertEqual([f["code"] for f in flags], [])

    def test_every_family_carries_the_alias_channel(self) -> None:
        schema = json.loads((ROOT / "schemas" / "world.schema.json").read_text(encoding="utf-8"))
        for family in ("cast", "locations", "props", "factions", "cultures"):
            with self.subTest(family=family):
                self.assertIn("aliases", schema["properties"][family]["items"]["properties"])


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

    def test_the_cut_names_people_rather_than_describing_them(self) -> None:
        """A shot's `image` says what happens; the pointer says what is seen.

        The rule used to be stated as a limit — describe *what the shot shows
        of* the appearance — which reads as permission to describe some of it,
        and a cut that describes some of it has still written a second answer
        to a question the cast phase already answered.
        """
        text = (PROMPTS / "cut_agent.md").read_text(encoding="utf-8")
        self.assertIn("Name the person; do not describe them", text)
        self.assertNotIn("Describe what the shot *shows of* the", text)

    def test_the_cut_is_told_it_selects_rather_than_invents(self) -> None:
        text = (PROMPTS / "cut_agent.md").read_text(encoding="utf-8")
        self.assertIn("Everything in the cut already exists", text)
        # And it is told where each answer is, by the heading the pipeline
        # actually ships — a rule pointing at a block that is not in the prompt
        # is the failure this was written to end.
        for block in (
            "## PARTICIPATING ENTITIES",
            "## CAST AGE / STATE POINTERS",
            "## PROP STATE POINTERS",
            "## SUB_LOCATION GEOGRAPHY",
            "## DIALOGUE INDEX",
        ):
            with self.subTest(block=block):
                self.assertIn(block, text)


if __name__ == "__main__":
    unittest.main()
