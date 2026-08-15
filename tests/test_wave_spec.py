"""The agent table — the properties that make a fully parallel wave safe."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from storyatom.canon import NAMESPACES, TAG_VOCABULARY
from storyatom.policy import SCOPE_KEYS, resolve_policy
from storyatom.waves.spec import (
    AGENTS,
    CHAINED_HANDOFFS,
    CHUNK_HANDOFFS,
    DEEPSEEK_WAVES,
    HANDOFF_BOUNDARY_FRAME,
    HANDOFF_EXIT_STATE,
    HANDOFF_NONE,
    PATCH_FIELDS,
    FANOUT_NONE,
    FANOUT_PER_CHUNK,
    FANOUT_PER_ENTITY,
    FANOUT_ROSTER_THEN_EACH,
    FANOUT_SHAPES,
    GATED_WAVE,
    IMAGE_WAVES,
    NODES,
    PATCHES,
    ROSTER_PLAN,
    ROSTER_SHAPES,
    SCOPE,
    SCOPE_SHARED_WAVES,
    SOURCE,
    WAVE_ORDER,
    agents_at,
    agents_for,
    fanout_over_for,
    owner_of_namespace,
)

NOTES_DIR = Path(__file__).resolve().parents[1] / "agent_prompts" / "notes"

# `dlgx_` — dialogue authored under BALANCED or CREATIVE that the source never
# contained — used to be the one prefix in Canon and Naming §6 with no minting
# owner, and this file carried an exemption for it. `dlgx_agent` at wave 3.2 owns
# it now, so the exemption is gone and the ownership tests below cover every
# prefix with no special case. What replaces it is the gate: 3.2 is the only wave
# the freedom tier can stop from being called at all.
GATED_AGENT = "dlgx_agent"

WAVE_7 = ("blocking_agent", "atmosphere_agent", "sfx_agent")


def _frontmatter(agent: str) -> dict[str, str]:
    """The YAML frontmatter of an agent note, as flat scalars.

    Hand-parsed rather than pulled from a YAML library because the repo has no
    YAML dependency and the frontmatter here is four scalar lines.
    """
    text = (NOTES_DIR / f"{agent}.md").read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise AssertionError(f"{agent}.md has no frontmatter")
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, sep, value = line.partition(":")
        if sep and not key.startswith(" "):
            out[key.strip()] = value.strip()
    return out


def _declared_namespaces(raw: str) -> tuple[str, ...]:
    """The prefixes a frontmatter `namespace:` line names, in order.

    Wave 7's notes spell theirs `none — patches \\`position\\` fields on \\`frame_\\``,
    so a prefix is only taken from a token that is one. Match against known
    canon prefixes **longest first** so `state_trigger_` is not torn into
    `trigger_` (or dropped) by a naive `[a-z]+_` scan.
    """
    if raw.lower().startswith("none"):
        return ()
    # NAMESPACES is keyed by prefix string in this repo.
    if isinstance(NAMESPACES, dict):
        known = sorted(NAMESPACES.keys(), key=len, reverse=True)
    else:
        known = sorted(
            {getattr(ns, "prefix", ns) for ns in NAMESPACES},
            key=len,
            reverse=True,
        )

    found: list[str] = []
    i = 0
    text = raw
    while i < len(text):
        hit = None
        for prefix in known:
            if text.startswith(prefix, i):
                # require token boundary after the prefix
                end = i + len(prefix)
                if end == len(text) or not text[end].isalnum():
                    hit = prefix
                    break
        if hit is not None:
            found.append(hit)
            i += len(hit)
        else:
            i += 1
    return tuple(found)


class TableShapeTests(unittest.TestCase):
    def test_the_roster_is_thirty_two_pipeline_agents(self) -> None:
        # presence_agent (3.5) + package_agent (8, mechanical) + video_prompt_agent (9)
        # + choreography_agent (2.7, story-space before the index), and
        # narrative_agent merged into thematic_agent, which nets back to 32.
        self.assertEqual(len(AGENTS), 32)
        self.assertIn("choreography_agent", AGENTS)
        self.assertNotIn("narrative_agent", AGENTS)
        self.assertNotIn("state_tracker_agent", AGENTS)
        self.assertIn("presence_agent", AGENTS)
        self.assertIn("package_agent", AGENTS)
        self.assertIn("video_prompt_agent", AGENTS)
        self.assertEqual(len(AGENTS), len({spec.name for spec in AGENTS.values()}))

    def test_assistant_agent_is_not_in_the_table(self) -> None:
        # It sits outside the wave model, mints nothing and is invoked by a
        # person. A row here would make it something a runner could schedule.
        self.assertNotIn("assistant_agent", AGENTS)

    def test_every_agent_sits_at_a_wave_the_pipeline_runs(self) -> None:
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertIn(spec.wave, WAVE_ORDER)
                self.assertIn(spec.wave, TAG_VOCABULARY["wave"])
                self.assertIn(spec.kind, TAG_VOCABULARY["kind"])
                self.assertIn(spec.fanout, FANOUT_SHAPES)
                self.assertIn(spec.emits, (NODES, PATCHES))

    def test_waves_eight_and_zero_dispatch_nobody(self) -> None:
        # Intake and package are mechanical. package_agent owns namespaces at
        # wave 8 but is never LLM-dispatched (agents_for returns []).
        self.assertEqual([s.name for s in agents_at("8")], ["package_agent"])
        self.assertEqual(agents_for("8", resolve_policy(None, "comic")), [])

    def test_every_wave_that_should_have_agents_has_them(self) -> None:
        for wave in WAVE_ORDER:
            with self.subTest(wave=wave):
                self.assertTrue(agents_at(wave))


class NamespaceOwnershipTests(unittest.TestCase):
    """One lens owns one namespace. This is what replaced normalize.py."""

    def test_no_two_agents_claim_the_same_namespace_prefix(self) -> None:
        # The load-bearing assertion in this file. A fully parallel wave is only
        # safe because nothing has to reconcile two agents' ids afterwards, and
        # v1's 2,845 lines of id normalisation were deleted on the strength of
        # it. If two agents ever mint the same prefix, the deletion was wrong.
        claimed: dict[str, str] = {}
        for name, spec in AGENTS.items():
            for prefix in spec.namespaces:
                self.assertNotIn(
                    prefix,
                    claimed,
                    f"{prefix} is minted by both {claimed.get(prefix)} and {name}",
                )
                claimed[prefix] = name

    def test_an_agent_never_lists_the_same_prefix_twice(self) -> None:
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertEqual(len(spec.namespaces), len(set(spec.namespaces)))

    def test_every_agent_namespace_exists_in_canon(self) -> None:
        for name, spec in AGENTS.items():
            for prefix in spec.namespaces:
                with self.subTest(agent=name, prefix=prefix):
                    self.assertIn(prefix, NAMESPACES)

    def test_every_canon_namespace_has_exactly_one_owning_agent(self) -> None:
        for prefix, namespace in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                owners = [
                    name for name, spec in AGENTS.items() if prefix in spec.namespaces
                ]
                self.assertEqual(owners, [namespace.agent])
                self.assertEqual(owner_of_namespace(prefix), namespace.agent)

    def test_dlgx_is_owned_by_dlgx_agent_and_by_nobody_else(self) -> None:
        # The closed thread, asserted as closed. Six role prompts forbade
        # themselves this prefix and every one of them pointed at somebody else;
        # under BALANCED or CREATIVE a line the source never contained had
        # nowhere legal to be minted.
        self.assertEqual(NAMESPACES["dlgx_"].agent, GATED_AGENT)
        self.assertEqual(owner_of_namespace("dlgx_"), GATED_AGENT)
        self.assertEqual(AGENTS[GATED_AGENT].namespaces, ("dlgx_",))

    def test_every_prefix_in_canon_has_exactly_one_owner_in_the_table(self) -> None:
        # No exemptions. This is the assertion the `dlgx_` exemption used to
        # punch a hole in.
        for prefix in NAMESPACES:
            with self.subTest(prefix=prefix):
                owner_of_namespace(prefix)

    def test_the_wave_a_namespace_carries_is_the_wave_its_agent_runs_at(self) -> None:
        for prefix, namespace in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                self.assertEqual(AGENTS[namespace.agent].wave, namespace.wave)

    def test_every_load_bearing_entry_is_a_prefix_or_a_named_input(self) -> None:
        for name, spec in AGENTS.items():
            for entry in spec.load_bearing:
                with self.subTest(agent=name, input=entry):
                    self.assertTrue(
                        entry in (SOURCE, SCOPE) or entry in NAMESPACES,
                        f"{entry!r} is neither a namespace nor a named input",
                    )

    def test_no_agent_is_load_bearing_on_its_own_output(self) -> None:
        # A lens reading the registry it is about to write is reading last run's
        # answer, which is how a re-run starts agreeing with itself.
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertFalse(set(spec.namespaces) & set(spec.load_bearing))


class ModelTierTests(unittest.TestCase):
    def test_only_waves_five_and_six_run_deepseek(self) -> None:
        self.assertEqual(DEEPSEEK_WAVES, ("5", "6"))
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                expected = "deepseek-v4" if spec.wave in DEEPSEEK_WAVES else "grok-4.3"
                self.assertEqual(spec.model, expected)

    def test_the_deepseek_agents_are_exactly_beat_panel_and_frame(self) -> None:
        # The whole cheap tier, and it is three agents across two waves. Nothing
        # in the front half is on it.
        cheap = {n for n, s in AGENTS.items() if s.model == "deepseek-v4"}
        self.assertEqual(cheap, {"beat_agent", "panel_agent", "frame_agent"})

    def test_authored_dialogue_is_grok(self) -> None:
        # It looks like a cheap call — the voice is specified by cast_'s four
        # qualities and the dlg_ extract is a corpus of worked examples — and it
        # is not one. A frame composes inside a fully specified moment and
        # decides nothing; a dlgx_ line is words that will be spoken on screen,
        # invented where the source wrote none. Tier tracks decision authority,
        # and by that rule this is the strong model.
        self.assertEqual(AGENTS[GATED_AGENT].model, "grok-4.3")
        self.assertNotIn(GATED_WAVE, DEEPSEEK_WAVES)

    def test_all_of_wave_seven_is_grok(self) -> None:
        # It looks like a cheap call and is not: a patch is small, but
        # continuity across a chunk is judgment and it is the last chance to
        # catch a break.
        for name in WAVE_7:
            with self.subTest(agent=name):
                self.assertEqual(AGENTS[name].model, "grok-4.3")


class VisionTests(unittest.TestCase):
    def test_images_are_read_at_waves_one_and_two_only(self) -> None:
        # Nothing downstream of wave 2 sees pixels — by 2.5 an image has become
        # nodes, and DeepSeek rejects image parts outright anyway.
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertEqual(spec.reads_images, spec.wave in IMAGE_WAVES)

    def test_dialogue_agent_does_not_see_pixels(self) -> None:
        self.assertFalse(AGENTS["dialogue_agent"].reads_images)

    def test_nothing_reading_images_runs_on_deepseek(self) -> None:
        for name, spec in AGENTS.items():
            if spec.reads_images:
                with self.subTest(agent=name):
                    self.assertEqual(spec.model, "grok-4.3")


class ScopeSensitivityTests(unittest.TestCase):
    def test_chrono_is_the_only_scope_sensitive_agent_at_wave_three(self) -> None:
        sensitive = {s.name for s in agents_at("3") if s.scope_sensitive}
        self.assertEqual(sensitive, {"chrono_agent"})

    def test_nothing_before_wave_three_branches(self) -> None:
        for wave in ("1", "2", "2.5"):
            for spec in agents_at(wave):
                with self.subTest(agent=spec.name):
                    self.assertFalse(spec.scope_sensitive)

    def test_everything_downstream_of_chrono_branches_with_it(self) -> None:
        for wave in ("3.5", "4", "5", "6", "7"):
            for spec in agents_at(wave):
                with self.subTest(agent=spec.name):
                    self.assertTrue(spec.scope_sensitive)


class SynopsisTests(unittest.TestCase):
    """The fifth wave-1 lens: one reading of the story, one time, for every cut.

    Its whole reason for existing is that nothing upstream of wave 3 had any
    account of what the story was — `chrono_agent` indexes the source into events
    having never been told what the piece is about, and `scene_agent` groups those
    events without knowing the shape it is grouping toward. What makes it safe to
    put a story reading that far up is that at wave 1 there is no registry for it
    to name, so it cannot become a second index competing with `chr_`.
    """

    def test_wave_one_is_five_lenses_and_the_synopsis_leads(self) -> None:
        self.assertEqual(
            [spec.name for spec in agents_at("1")],
            [
                "synopsis_agent",
                "aesthetic_agent",
                "visuals_agent",
                "cultures_agent",
                "species_agent",
            ],
        )

    def test_it_mints_one_namespace_and_reads_only_the_source(self) -> None:
        spec = AGENTS["synopsis_agent"]
        self.assertEqual(spec.wave, "1")
        self.assertEqual(spec.kind, "interpret")
        self.assertEqual(spec.namespaces, ("syn_",))
        self.assertEqual(spec.load_bearing, (SOURCE,))
        self.assertEqual(spec.emits, NODES)
        self.assertIsNone(spec.patches_field)
        self.assertEqual(NAMESPACES["syn_"].agent, "synopsis_agent")
        self.assertEqual(owner_of_namespace("syn_"), "synopsis_agent")

    def test_it_is_one_call_over_the_whole_piece(self) -> None:
        # One synopsis, so there is nothing to divide the work across and nothing
        # to be handed by a predecessor. A fan-out here would be several readings
        # of one story, written blind to each other.
        spec = AGENTS["synopsis_agent"]
        self.assertEqual(spec.fanout, FANOUT_NONE)
        self.assertIsNone(spec.fanout_over)
        self.assertIsNone(spec.roster_emits)
        self.assertEqual(spec.chunk_handoff, HANDOFF_NONE)
        self.assertFalse(spec.runs_chained)

    def test_it_is_scope_independent_and_runs_once_for_every_medium(self) -> None:
        # The whole point of writing it here. Wave 1 is scope-shared, so the
        # four-medium harness calls it once and every scoped tail reads the same
        # node. A scope-sensitive synopsis would be four readings of one story.
        self.assertFalse(AGENTS["synopsis_agent"].scope_sensitive)
        self.assertIn("1", SCOPE_SHARED_WAVES)
        dispatched = {
            scope: tuple(
                s.name for s in agents_for("1", resolve_policy(None, scope))
            )
            for scope in SCOPE_KEYS
        }
        self.assertEqual(len(set(dispatched.values())), 1, dispatched)
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                policy = resolve_policy(None, scope)
                (spec,) = [
                    s for s in agents_for("1", policy) if s.name == "synopsis_agent"
                ]
                # Identity: nothing about the medium resolves anything on this row.
                self.assertIs(spec, AGENTS["synopsis_agent"])
                self.assertIsNone(fanout_over_for(spec, policy))

    def test_it_reads_no_registry_including_the_four_beside_it(self) -> None:
        # Wave 1 is grouped and blind. Naming `aes_`, `vis_`, `cul_` or `spc_`
        # here would be a lens promised material that is being written right now
        # in a call it cannot see.
        spec = AGENTS["synopsis_agent"]
        for prefix in ("aes_", "vis_", "cul_", "spc_"):
            self.assertNotIn(prefix, spec.load_bearing)


class WaveSevenTests(unittest.TestCase):
    """One lens owns one field, and that is why four can patch in parallel."""

    def test_the_four_lenses_patch_disjoint_fields(self) -> None:
        # Disjointness is the entire licence for four agents to write to the
        # same frame_ nodes with no merge step. Overlap here is a silent
        # last-writer-wins race across every frame in a chunk.
        seen: dict[str, str] = {}
        for name in WAVE_7:
            fields = AGENTS[name].patch_fields
            self.assertTrue(fields, f"{name} patches nothing")
            for field in fields:
                self.assertNotIn(
                    field,
                    seen,
                    f"{field} is patched by both {seen.get(field)} and {name}",
                )
                seen[field] = name
        self.assertEqual(
            seen,
            {
                # blocking owns two: `position` is the per-frame staging, and
                # `bearing` is one patch for the whole chunk saying which block of
                # each place's declared wrap that staging is measured from. They
                # are one lens's answer to one question and they land together.
                "position": "blocking_agent",
                "bearing": "blocking_agent",
                "light": "atmosphere_agent",
                "weather": "atmosphere_agent",
                "sound": "sfx_agent",
            },
        )

    def test_wave_seven_is_exactly_those_three(self) -> None:
        # P10 removed state_tracker_agent.
        self.assertEqual([s.name for s in agents_at("7")], list(WAVE_7))

    def test_wave_seven_mints_nothing_and_emits_patches(self) -> None:
        for name in WAVE_7:
            with self.subTest(agent=name):
                spec = AGENTS[name]
                self.assertEqual(spec.namespaces, ())
                self.assertEqual(spec.emits, PATCHES)
                self.assertEqual(spec.fanout, FANOUT_PER_CHUNK)

    def test_only_wave_seven_and_nine_patch(self) -> None:
        # Wave 7: frame/panel field lenses. Wave 9: video_prompt on video_ leaves.
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                if spec.wave in ("7", "9"):
                    self.assertIsNotNone(spec.patches_field)
                    self.assertEqual(spec.emits, PATCHES)
                    self.assertEqual(spec.namespaces, ())
                else:
                    self.assertIsNone(spec.patches_field)
                    self.assertEqual(spec.emits, NODES)
                    self.assertTrue(spec.namespaces)

    def test_no_wave_seven_lens_is_chained_after_p10(self) -> None:
        """P10 removed state_tracker — no exit_state handoff left at wave 7."""
        chained = {name for name, s in AGENTS.items() if s.runs_chained}
        self.assertEqual(chained, set())
        self.assertFalse(AGENTS["blocking_agent"].runs_chained)
        self.assertEqual(AGENTS["blocking_agent"].chunk_handoff, HANDOFF_BOUNDARY_FRAME)

    def test_wave_seven_handoffs_after_p10(self) -> None:
        """Boundary-frame handoff stays (no chain); exit_state lens is gone."""
        self.assertEqual(
            {name: AGENTS[name].chunk_handoff for name in WAVE_7},
            {
                "blocking_agent": HANDOFF_BOUNDARY_FRAME,
                "atmosphere_agent": HANDOFF_NONE,
                "sfx_agent": HANDOFF_NONE,
            },
        )
        self.assertNotIn("state_tracker_agent", AGENTS)

    def test_a_boundary_frame_handoff_serialises_nothing(self) -> None:
        # Wave 6 wrote every frame before wave 7 opened, so being handed one
        # costs no ordering. Only a predecessor's own answer does.
        self.assertNotIn(HANDOFF_BOUNDARY_FRAME, CHAINED_HANDOFFS)
        self.assertIn(HANDOFF_EXIT_STATE, CHAINED_HANDOFFS)
        self.assertFalse(AGENTS["blocking_agent"].runs_chained)

    def test_every_declared_handoff_is_one_of_the_three(self) -> None:
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertIn(spec.chunk_handoff, CHUNK_HANDOFFS)

    def test_nothing_outside_a_per_chunk_fanout_declares_a_handoff(self) -> None:
        # "The unit before it" is only defined where the units are the ordered
        # chunks of one delivered piece.
        for name, spec in AGENTS.items():
            if spec.chunk_handoff == HANDOFF_NONE:
                continue
            with self.subTest(agent=name):
                self.assertEqual(spec.fanout, FANOUT_PER_CHUNK)

    def test_the_lenses_patch_fields_are_the_withheld_set(self) -> None:
        # `PATCH_FIELDS` is what a wave-7 slice withholds from a frame so that
        # one lens is never shown a partial view of its siblings' writes. It is
        # derived, so a fifth lens reaches the slice builder without anyone
        # remembering the list exists.
        self.assertEqual(
            set(PATCH_FIELDS),
            {field for name in WAVE_7 for field in AGENTS[name].patch_fields},
        )
        self.assertEqual(len(PATCH_FIELDS), len(set(PATCH_FIELDS)))

    def test_the_chunk_is_the_scopes_wave_four_container(self) -> None:
        expected = {
            "full-feature": "scene_",
            "feature-length": "scene_",
            "short-film": "scene_",
            "comic": "page_",
            "trailer": "cut_",
        }
        for scope, prefix in expected.items():
            policy = resolve_policy(None, scope)
            for spec in agents_for("7", policy):
                with self.subTest(scope=scope, agent=spec.name):
                    self.assertEqual(spec.fanout_over, prefix)
                    self.assertEqual(fanout_over_for(spec, policy), prefix)


class FanoutTests(unittest.TestCase):
    def test_the_declared_fanout_containers(self) -> None:
        expected = {
            "location_agent": "loc_",
            "arc_agent": "cast_",
            "movement_action_agent": "chr_",
            "beat_agent": "scene_",
            "panel_agent": "page_",
        }
        for name, prefix in expected.items():
            with self.subTest(agent=name):
                self.assertEqual(AGENTS[name].fanout_over, prefix)

    def test_no_agent_asks_to_be_called_again(self) -> None:
        """The ask-me-again shape is deleted, not merely unused.

        `continuations` named no unit: it meant *ask this agent again with the
        same payload until it says it is finished*. Two agents carried it and
        neither was ever truncated — every pass of both came back
        `finish_reason: stop` — so it was licensing an early stop rather than
        compensating for size. A dead fan-out shape that still exists is one
        somebody re-adopts, so the constant is gone and this is the assertion
        that it stays gone.
        """
        self.assertNotIn("continuations", FANOUT_SHAPES)
        self.assertEqual(
            FANOUT_SHAPES,
            (
                FANOUT_NONE,
                FANOUT_ROSTER_THEN_EACH,
                FANOUT_PER_ENTITY,
                FANOUT_PER_CHUNK,
            ),
        )
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                self.assertNotEqual(spec.fanout, "continuations")

    def test_dialogue_and_chrono_are_one_call_over_the_whole_source(self) -> None:
        # The two that looped. They fan out over nothing, which is what a single
        # shot over the whole source is in this table.
        for name in ("dialogue_agent", "chrono_agent"):
            with self.subTest(agent=name):
                self.assertEqual(AGENTS[name].fanout, FANOUT_NONE)
                self.assertIsNone(AGENTS[name].fanout_over)
                for scope in SCOPE_KEYS:
                    self.assertIsNone(
                        fanout_over_for(AGENTS[name], resolve_policy(None, scope))
                    )

    def test_every_fanout_shape_divides_the_work_into_declared_units(self) -> None:
        # Everything that is not `none` names the units it fans out over — either
        # a namespace in the graph or, for a planning roster, a unit key in the
        # agent's own vocabulary. A shape that named neither is the shape that
        # was just deleted. Resolved against a scope, because waves 6 and 7 get
        # their container from the medium rather than from the table.
        policy = resolve_policy(None, "full-feature")
        for name, spec in AGENTS.items():
            if spec.fanout == FANOUT_NONE:
                continue
            with self.subTest(agent=name):
                self.assertTrue(
                    fanout_over_for(spec, policy) is not None
                    or spec.roster_unit is not None,
                    f"{name} fans out {spec.fanout} over nothing anybody declared",
                )

    def test_a_fanout_over_is_always_a_real_namespace(self) -> None:
        for name, spec in AGENTS.items():
            if spec.fanout_over is not None:
                with self.subTest(agent=name):
                    self.assertIn(spec.fanout_over, NAMESPACES)

    def test_frame_fans_out_over_the_scopes_wave_four_container(self) -> None:
        # Film/trailer only — comic skips wave 6 (panel is the picture).
        expected = {
            "full-feature": "scene_",
            "feature-length": "scene_",
            "short-film": "scene_",
            "trailer": "cut_",
        }
        for scope, prefix in expected.items():
            with self.subTest(scope=scope):
                policy = resolve_policy(None, scope)
                (frame,) = agents_for("6", policy)
                self.assertEqual(frame.name, "frame_agent")
                self.assertEqual(frame.fanout, FANOUT_PER_CHUNK)
                self.assertEqual(frame.fanout_over, prefix)

    def test_comic_skips_wave_six_and_patches_panels(self) -> None:
        from storyatom.waves.spec import patch_targets_for, picture_wave_for

        policy = resolve_policy(None, "comic")
        self.assertEqual(agents_for("6", policy), [])
        self.assertEqual(picture_wave_for(policy), "5")
        self.assertEqual(patch_targets_for(policy), ("panel_",))
        self.assertEqual(
            [s.name for s in agents_for("5", policy)], ["panel_agent"]
        )

    def test_waves_five_six_and_seven_share_one_chunk(self) -> None:
        # The unit pictures are authored over is the unit wave 5 and wave 7 use.
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                policy = resolve_policy(None, scope)
                chunk = policy.scope.wave4_container + "_"
                for wave in ("5", "6", "7"):
                    for spec in agents_for(wave, policy):
                        self.assertEqual(
                            spec.fanout_over, chunk, f"{spec.name} at wave {wave}"
                        )

    def test_a_scope_independent_spec_is_returned_unchanged(self) -> None:
        # Identity, not equality: most of the specs are the same object in every
        # medium, and only the ones the scope genuinely answers for get a
        # resolved copy.
        policy = resolve_policy(None, "comic")
        for spec in agents_for("3", policy):
            with self.subTest(agent=spec.name):
                self.assertIs(spec, AGENTS[spec.name])


class RosterShapeTests(unittest.TestCase):
    """Two agents run a roster call and their rosters are different artifacts.

    `location_agent`'s roster IS the `loc_` registry — every row a node with a
    real id. `dlgx_agent`'s roster declares exchanges, and an exchange is a
    fan-out unit: nothing in the graph points at one, so it mints nothing. The
    table has to say which, because a runner that read the answer off an agent's
    name would be holding a fact the roster does not state — and while nothing
    stated it, a live run posted twelve exchanges into the graph as nodes.
    """

    def test_exactly_the_roster_agents_declare_a_roster_shape(self) -> None:
        declared = {n for n, s in AGENTS.items() if s.roster_emits is not None}
        fanning = {n for n, s in AGENTS.items() if s.fanout == FANOUT_ROSTER_THEN_EACH}
        self.assertEqual(declared, fanning)
        self.assertEqual(declared, {"location_agent", "dlgx_agent"})

    def test_every_declared_shape_is_one_of_the_two(self) -> None:
        for name, spec in AGENTS.items():
            if spec.roster_emits is None:
                continue
            with self.subTest(agent=name):
                self.assertIn(spec.roster_emits, ROSTER_SHAPES)

    def test_the_place_roster_mints_and_the_dialogue_roster_does_not(self) -> None:
        self.assertEqual(AGENTS["location_agent"].roster_emits, NODES)
        self.assertEqual(AGENTS["location_agent"].fanout_over, "loc_")
        self.assertEqual(AGENTS[GATED_AGENT].roster_emits, ROSTER_PLAN)
        # And it fans out over nothing in the graph, which is the same fact said
        # the other way round: an exchange has no namespace to be read back from.
        self.assertIsNone(AGENTS[GATED_AGENT].fanout_over)

    def test_only_a_plan_roster_names_a_unit(self) -> None:
        self.assertEqual(AGENTS[GATED_AGENT].roster_unit, "exchange")
        for name, spec in AGENTS.items():
            if name == GATED_AGENT:
                continue
            with self.subTest(agent=name):
                self.assertIsNone(spec.roster_unit)

    def test_a_plan_unit_is_not_a_namespace_prefix(self) -> None:
        # The whole point of the unit being a number. If `exchange` were ever a
        # prefix in canon, `exchange_03` would resolve and the trap would be a
        # real id instead of a shape that only looks like one.
        unit = AGENTS[GATED_AGENT].roster_unit
        self.assertNotIn(f"{unit}_", NAMESPACES)


class DispatchTests(unittest.TestCase):
    def test_wave_four_returns_exactly_one_agent_per_scope(self) -> None:
        expected = {
            "full-feature": "scene_agent",
            "feature-length": "scene_agent",
            "short-film": "scene_agent",
            "comic": "page_agent",
            "trailer": "cuts_agent",
        }
        self.assertEqual(set(expected), set(SCOPE_KEYS))
        for scope, agent in expected.items():
            with self.subTest(scope=scope):
                dispatched = agents_for("4", resolve_policy(None, scope))
                self.assertEqual([s.name for s in dispatched], [agent])

    def test_the_wave_four_branches_are_never_siblings(self) -> None:
        siblings = {"scene_agent", "cuts_agent", "page_agent"}
        self.assertEqual({s.name for s in agents_at("4")}, siblings)
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                self.assertEqual(len(agents_for("4", resolve_policy(None, scope))), 1)

    def test_the_trailer_skips_wave_five_entirely(self) -> None:
        # An empty list, not a stand-in agent. Running a cut through beats would
        # rebuild the chronology the cut exists to break.
        self.assertEqual(agents_for("5", resolve_policy(None, "trailer")), [])

    def test_wave_five_returns_one_agent_for_every_other_scope(self) -> None:
        expected = {
            "full-feature": "beat_agent",
            "feature-length": "beat_agent",
            "short-film": "beat_agent",
            "comic": "panel_agent",
        }
        for scope, agent in expected.items():
            with self.subTest(scope=scope):
                dispatched = agents_for("5", resolve_policy(None, scope))
                self.assertEqual([s.name for s in dispatched], [agent])

    def test_the_shared_waves_are_the_same_roster_in_every_medium(self) -> None:
        # Wave 6 is not shared: comic skips frame_agent (comic no-frame).
        for wave in ("1", "2", "2.5", "3", "3.2", "3.5", "7"):
            rosters = {
                scope: tuple(s.name for s in agents_for(wave, resolve_policy(None, scope)))
                for scope in SCOPE_KEYS
            }
            with self.subTest(wave=wave):
                self.assertEqual(len(set(rosters.values())), 1, rosters)

    def test_the_gated_wave_is_not_called_under_strict(self) -> None:
        # Not "called and returning nothing" — not called. The emptiness of
        # `dlgx_` is the only check a STRICT run has, and an agent that ran and
        # chose to emit nothing is indistinguishable from one that ran and
        # drifted. Same shape as wave 5 under trailer: an empty list.
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                strict = resolve_policy("strict", scope)
                self.assertFalse(strict.runs_freedom_gated())
                self.assertEqual(agents_for(GATED_WAVE, strict), [])

    def test_the_gated_wave_runs_on_every_other_tier(self) -> None:
        for tier in ("balanced", "creative"):
            for scope in SCOPE_KEYS:
                with self.subTest(tier=tier, scope=scope):
                    policy = resolve_policy(tier, scope)
                    self.assertTrue(policy.runs_freedom_gated())
                    dispatched = [s.name for s in agents_for(GATED_WAVE, policy)]
                    self.assertEqual(dispatched, [GATED_AGENT])

    def test_only_one_wave_is_freedom_gated(self) -> None:
        gated = {spec.wave for spec in AGENTS.values() if spec.freedom_gated}
        self.assertEqual(gated, {GATED_WAVE})
        self.assertEqual(
            [name for name, s in AGENTS.items() if s.freedom_gated], [GATED_AGENT]
        )

    def test_no_other_wave_changes_roster_with_the_tier(self) -> None:
        # The tier is a directive in segment 7 everywhere else. If a second wave
        # ever starts responding to it, that is a design change, not a detail.
        for wave in WAVE_ORDER:
            if wave == GATED_WAVE:
                continue
            with self.subTest(wave=wave):
                rosters = {
                    tier: tuple(
                        s.name for s in agents_for(wave, resolve_policy(tier, "comic"))
                    )
                    for tier in ("strict", "balanced", "creative")
                }
                self.assertEqual(len(set(rosters.values())), 1, rosters)

    def test_a_wave_the_pipeline_does_not_run_is_reported(self) -> None:
        # Silence would hide the caller's bug behind a wave that ran no agents
        # and reported success.
        with self.assertRaises(ValueError):
            agents_for("3.6", resolve_policy(None, "comic"))

    def test_dispatch_order_is_stable(self) -> None:
        policy = resolve_policy(None, "full-feature")
        for wave in WAVE_ORDER:
            with self.subTest(wave=wave):
                first = [s.name for s in agents_for(wave, policy)]
                self.assertEqual(first, [s.name for s in agents_for(wave, policy)])

    def test_every_agent_is_reachable_from_some_scope(self) -> None:
        reached: set[str] = set()
        for scope in SCOPE_KEYS:
            policy = resolve_policy(None, scope)
            for wave in WAVE_ORDER:
                reached.update(s.name for s in agents_for(wave, policy))
        # package_agent owns wave-8 namespaces but is never LLM-dispatched.
        self.assertEqual(reached, set(AGENTS) - {"package_agent"})
        self.assertIn("video_prompt_agent", reached)


class NoteFrontmatterTests(unittest.TestCase):
    """The table is a transcription. This is the check that it still matches."""

    def test_every_agent_has_a_note_and_a_role_prompt(self) -> None:
        roles = NOTES_DIR.parent / "roles"
        for name in AGENTS:
            with self.subTest(agent=name):
                self.assertTrue((NOTES_DIR / f"{name}.md").is_file())
                self.assertTrue((roles / f"{name}.md").is_file())

    def test_the_notes_declare_no_agent_the_table_is_missing(self) -> None:
        noted = {p.stem for p in NOTES_DIR.glob("*_agent.md")}
        # assistant is off-roster; state_tracker retired (P10) — note kept as historical.
        self.assertEqual(
            noted - {"assistant_agent", "state_tracker_agent"},
            set(AGENTS),
        )

    def test_wave_kind_and_model_match_the_frontmatter(self) -> None:
        for name, spec in AGENTS.items():
            front = _frontmatter(name)
            with self.subTest(agent=name):
                self.assertEqual(front["wave"], spec.wave)
                self.assertEqual(front["kind"], spec.kind)
                self.assertEqual(front["model"], spec.model)

    def test_namespaces_match_the_frontmatter(self) -> None:
        for name, spec in AGENTS.items():
            with self.subTest(agent=name):
                declared = _declared_namespaces(_frontmatter(name)["namespace"])
                self.assertEqual(declared, spec.namespaces)

    def test_the_wave_seven_notes_name_the_field_each_lens_patches(self) -> None:
        for name in WAVE_7:
            with self.subTest(agent=name):
                raw = _frontmatter(name)["namespace"]
                self.assertTrue(raw.lower().startswith("none"))
                for field in AGENTS[name].patch_fields:
                    self.assertIn(f"`{field}`", raw)


if __name__ == "__main__":
    unittest.main()
