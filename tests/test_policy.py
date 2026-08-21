"""Run policy: the rules that stop a band becoming a licence to drop."""

from __future__ import annotations

import unittest

from storyatom.policy import (
    AUTHOR_NARRATED,
    FREEDOM_KEYS,
    FREEDOMS,
    LENS_NAMESPACES,
    SCOPE_KEYS,
    SCOPES,
    Band,
    DialoguePolicy,
    resolve_freedom,
    resolve_policy,
    resolve_scope,
)

WAVE4_AGENTS = {"scene_agent", "cuts_agent", "page_agent"}
WAVE5_AGENTS = {"beat_agent", "panel_agent"}
FRAME_UNITS = {"evt", "panel", "cut"}


class ScopeResolutionTests(unittest.TestCase):
    def test_every_scope_resolves_and_is_complete(self) -> None:
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                scope = resolve_scope(key)
                self.assertEqual(scope.name, key)
                self.assertTrue(scope.act_shape)
                self.assertTrue(scope.event_grain_directive.strip())
                self.assertTrue(scope.segmentation_directive.strip())
                self.assertTrue(scope.dialogue_directive.strip())
                self.assertTrue(scope.pacing_rule.strip())
                self.assertTrue(scope.coverage_rule.strip())
                self.assertIn(scope.wave4_agent, WAVE4_AGENTS)
                self.assertIn(scope.frame_unit, FRAME_UNITS)
                self.assertTrue(scope.bands)

    def test_scope_table_and_key_list_agree(self) -> None:
        self.assertEqual(tuple(SCOPES), SCOPE_KEYS)
        self.assertEqual(tuple(FREEDOMS), FREEDOM_KEYS)

    def test_underscores_are_tolerated_and_blank_takes_the_default(self) -> None:
        self.assertEqual(resolve_scope("short_film").name, "short-film")
        self.assertEqual(resolve_scope(None).name, "full-feature")
        self.assertEqual(resolve_scope("  ").name, "full-feature")

    def test_an_unknown_key_is_reported_not_replaced(self) -> None:
        # A run labelled `comik` that silently executes as full-feature is a run
        # whose output nobody can account for.
        with self.assertRaises(ValueError):
            resolve_scope("comik")
        with self.assertRaises(ValueError):
            resolve_freedom("creativ")


class EventGrainTests(unittest.TestCase):
    def test_no_grain_directive_contains_a_digit(self) -> None:
        # Scope supplies a logic, never a limit. A number in this text is a count
        # ceiling on an index, and an index that stops at a count leaves the rest
        # of the source unindexed while looking exactly like a finished one.
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                text = resolve_scope(key).event_grain_directive
                self.assertFalse(
                    any(ch.isdigit() for ch in text),
                    f"{key} grain directive names a number: {text!r}",
                )

    def test_every_grain_directive_defines_a_unit_and_denies_a_ceiling(self) -> None:
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                text = resolve_scope(key).event_grain_directive.lower()
                self.assertIn("one event is", text)
                self.assertIn("no ceiling", text)

    def test_the_grain_reaches_the_directive_block(self) -> None:
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                policy = resolve_policy("balanced", key)
                self.assertIn(
                    policy.scope.event_grain_directive, policy.directive_block()
                )

    def test_each_scope_asks_for_a_different_unit(self) -> None:
        grains = {resolve_scope(key).event_grain_directive for key in SCOPE_KEYS}
        self.assertEqual(len(grains), len(SCOPE_KEYS))


class BandsGovernContainersOnlyTests(unittest.TestCase):
    def test_band_refuses_every_lens_namespace(self) -> None:
        policy = resolve_policy("balanced", "full-feature")
        for prefix in sorted(LENS_NAMESPACES):
            for spelling in (prefix, f"{prefix}_", prefix.upper()):
                with self.subTest(prefix=spelling):
                    with self.assertRaises(ValueError):
                        policy.band(spelling, source_rows=400)

    def test_the_refusal_says_why(self) -> None:
        policy = resolve_policy("balanced", "full-feature")
        with self.assertRaises(ValueError) as caught:
            policy.band("chr_", source_rows=400)
        self.assertIn("licence to drop", str(caught.exception))

    def test_no_scope_declares_a_band_on_a_lens(self) -> None:
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                declared = set(resolve_scope(key).bands)
                self.assertFalse(declared & LENS_NAMESPACES)

    def test_a_container_this_scope_does_not_band_raises(self) -> None:
        # Filling in a default band would be code deciding how big a thing is.
        trailer = resolve_policy("balanced", "trailer")
        with self.assertRaises(ValueError):
            trailer.band("beat", source_rows=400)

    def test_a_comic_page_carries_no_band(self) -> None:
        # An issue is as long as what it has to say. A page budget padded a short
        # pitch and dropped lines out of a long script, and both were the
        # *compliant* answer.
        comic = resolve_policy("balanced", "comic")
        with self.assertRaises(ValueError):
            comic.band("page", source_rows=800)
        self.assertEqual(comic.band("panel", source_rows=800), Band(3, 7))


class BandArithmeticTests(unittest.TestCase):
    def test_source_size_raises_the_floor_and_never_the_ceiling(self) -> None:
        policy = resolve_policy("balanced", "full-feature")
        small = policy.band("scene", source_rows=100)
        large = policy.band("scene", source_rows=2000)
        # Sequence-scale floors: short source keeps the scope floor; long source
        # raises via floor_per_100_rows (1.0 / 100), never the ceiling.
        self.assertEqual(small.floor, 12)
        self.assertEqual(large.floor, 20)  # 2000 rows x 1.0 per 100
        self.assertEqual(small.ceiling, large.ceiling)
        self.assertEqual(small.ceiling, 60)

    def test_the_floor_is_clamped_to_the_ceiling_never_the_reverse(self) -> None:
        # A trailer cut from a nine-hundred-page novel is still a trailer.
        trailer = resolve_policy("creative", "trailer")
        band = trailer.band("cut", source_rows=90_000)
        self.assertLessEqual(band.floor, band.ceiling)
        self.assertEqual(band.ceiling, 52)  # 40 x 1.3

    def test_freedom_scales_a_container_band(self) -> None:
        strict = resolve_policy("strict", "full-feature").band("evt", source_rows=0)
        balanced = resolve_policy("balanced", "full-feature").band("evt", source_rows=0)
        creative = resolve_policy("creative", "full-feature").band("evt", source_rows=0)
        self.assertEqual((balanced.floor, balanced.ceiling), (2, 6))
        self.assertLess(strict.ceiling, balanced.ceiling)
        self.assertGreater(creative.ceiling, balanced.ceiling)

    def test_freedom_does_not_scale_the_movement_band(self) -> None:
        # The act shape is the form, not the density.
        shape = len(resolve_scope("trailer").act_shape)
        for tier in FREEDOM_KEYS:
            with self.subTest(freedom=tier):
                band = resolve_policy(tier, "trailer").band("movement", source_rows=1200)
                self.assertEqual(band, Band(shape, shape * 2))

    def test_container_names_are_folded_not_guessed(self) -> None:
        policy = resolve_policy("balanced", "trailer")
        self.assertEqual(
            policy.band("shots", source_rows=0), policy.band("cut", source_rows=0)
        )
        with self.assertRaises(ValueError):
            policy.band("sequence", source_rows=0)

    def test_bands_resolves_every_declared_container(self) -> None:
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                policy = resolve_policy("balanced", key)
                resolved = policy.bands(source_rows=600)
                self.assertEqual(tuple(resolved), tuple(policy.scope.bands))
                for name, band in resolved.items():
                    self.assertGreaterEqual(band.floor, 1, name)
                    self.assertLessEqual(band.floor, band.ceiling, name)


class WaveBranchTests(unittest.TestCase):
    def test_the_film_scopes_run_scenes_then_beats(self) -> None:
        for key in ("full-feature", "feature-length", "short-film"):
            with self.subTest(scope=key):
                scope = resolve_scope(key)
                self.assertEqual(scope.wave4_agent, "scene_agent")
                self.assertEqual(scope.wave5_agent, "beat_agent")
                self.assertEqual(scope.frame_unit, "evt")

    def test_the_comic_runs_pages_then_panels(self) -> None:
        scope = resolve_scope("comic")
        self.assertEqual(scope.wave4_agent, "page_agent")
        self.assertEqual(scope.wave5_agent, "panel_agent")
        self.assertEqual(scope.frame_unit, "panel")

    def test_the_trailer_has_no_wave_five_agent(self) -> None:
        # Running a cut through beats would rebuild the chronology the cut exists
        # to break, so the branch ends at wave 4.
        scope = resolve_scope("trailer")
        self.assertEqual(scope.wave4_agent, "cuts_agent")
        self.assertIsNone(scope.wave5_agent)
        self.assertIsNone(scope.wave5_container)
        self.assertEqual(scope.frame_unit, "cut")

    def test_wave5_agents_are_only_the_two_that_exist(self) -> None:
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                agent = resolve_scope(key).wave5_agent
                self.assertTrue(agent is None or agent in WAVE5_AGENTS)

    def test_container_names_track_the_branch_agents(self) -> None:
        self.assertEqual(resolve_scope("comic").wave4_container, "page")
        self.assertEqual(resolve_scope("comic").wave5_container, "panel")
        self.assertEqual(resolve_scope("trailer").wave4_container, "cut")
        self.assertEqual(resolve_scope("full-feature").wave5_container, "beat")


class FreedomTierTests(unittest.TestCase):
    def test_every_tier_names_a_failure_mode_and_its_prevention(self) -> None:
        for tier in FREEDOM_KEYS:
            with self.subTest(freedom=tier):
                freedom = resolve_freedom(tier)
                self.assertTrue(freedom.failure_mode.strip())
                self.assertTrue(freedom.prevention.strip())
                self.assertTrue(freedom.directive.strip())
                self.assertTrue(freedom.source_authority.strip())

    def test_each_tier_names_a_different_failure(self) -> None:
        failures = {resolve_freedom(tier).failure_mode for tier in FREEDOM_KEYS}
        self.assertEqual(len(failures), len(FREEDOM_KEYS))

    def test_the_failure_and_the_prevention_survive_into_the_directive_block(self) -> None:
        # Describing how this goes wrong is a stronger guardrail than listing what
        # is permitted, and it only works if it reaches the prompt.
        for tier in FREEDOM_KEYS:
            with self.subTest(freedom=tier):
                policy = resolve_policy(tier, "full-feature")
                block = policy.directive_block()
                self.assertIn(policy.freedom.failure_mode, block)
                self.assertIn(policy.freedom.prevention, block)
                self.assertIn("How this freedom tier goes wrong", block)

    def test_the_multipliers_are_the_declared_ones(self) -> None:
        self.assertEqual(resolve_freedom("strict").density_multiplier, 0.8)
        self.assertEqual(resolve_freedom("balanced").density_multiplier, 1.0)
        self.assertEqual(resolve_freedom("creative").density_multiplier, 1.3)


class DialoguePolicyTests(unittest.TestCase):
    def test_the_matrix_answers_four_questions(self) -> None:
        for tier in FREEDOM_KEYS:
            with self.subTest(freedom=tier):
                line = resolve_freedom(tier).dialogue.matrix()
                for question in ("add new lines", "reword", "add reaction lines", "fidelity"):
                    self.assertIn(question, line)

    def test_balanced_scripts_without_adding_to_a_quoted_exchange(self) -> None:
        # `add` still guards an exchange the source genuinely quoted: BALANCED
        # does not invent a line into dialogue somebody already wrote down.
        # Reactions are permitted because an exchange nobody answers does not
        # play, and scripting the spoken layer is this tier's job.
        dialogue = resolve_freedom("balanced").dialogue
        self.assertFalse(dialogue.add)
        self.assertTrue(dialogue.reword)
        self.assertTrue(dialogue.add_reactions)

    def test_both_permissions_carry_the_case_they_govern(self) -> None:
        # Two bare absolutes two sections apart read as a contradiction, and a model
        # resolving one takes the bolded prohibition — which is how a comic came
        # back with two lines in it, both of them captions.
        for tier in FREEDOM_KEYS:
            with self.subTest(freedom=tier):
                block = resolve_policy(tier, "comic").directive_block()
                self.assertIn("Where the source supplies the lines", block)
                self.assertIn("Where the source supplies no speakable line", block)

    def test_a_prose_source_under_balanced_is_not_a_silent_one(self) -> None:
        # The FLOOR. Lose this and a source that quotes nothing produces a
        # forty-three-panel comic with two lines in it, both captions.
        block = resolve_policy("balanced", "comic").directive_block()
        self.assertIn("has not been written down yet", block)
        self.assertIn("`dlgx_`", block)

    def test_balanced_scripting_still_carries_a_ceiling(self) -> None:
        # The CEILING, restated rather than dropped. It used to be held by "a
        # small fraction of what `dlg_` already holds", which is a bound on the
        # wrong quantity: on a source holding seven lines a small fraction reads
        # as a prohibition, and a five-scene film came back with one spoken line
        # in it. Volume is now bounded per reported line, and the hard limit is
        # identity — the thing that actually went wrong at 568 lines against 413.
        block = resolve_policy("balanced", "comic").directive_block()
        self.assertIn("about one authored line per reported line", block)
        self.assertIn("no new plot turn", block)
        self.assertIn("no undeclared story truth", block)
        self.assertIn("nobody speaks", block)
        # The suppressing half of the old wording must not come back.
        self.assertNotIn("silence is a legitimate finished state", block)
        self.assertNotIn("small fraction", block)

    def test_the_three_tiers_answer_the_narrated_case_three_different_ways(self) -> None:
        # A boolean could only say two of these, and BALANCED is the third.
        answers = {tier: resolve_freedom(tier).dialogue.author_narrated for tier in FREEDOM_KEYS}
        self.assertEqual(
            answers,
            {
                "strict": "never",
                "balanced": "wherever_someone_speaks",
                "creative": "freely",
            },
        )
        self.assertEqual(len(set(answers.values())), 3)
        for value in answers.values():
            self.assertIn(value, AUTHOR_NARRATED)

    def test_only_creative_authors_speech_where_nobody_is_said_to_speak(self) -> None:
        # The tiers no longer split on which *turns* earn a line — BALANCED
        # scripts every saying the source records. They split on whether a
        # stretch with no speaker in it may be given an exchange, and only
        # CREATIVE may.
        balanced = resolve_policy("balanced", "comic").directive_block()
        creative = resolve_policy("creative", "comic").directive_block()
        self.assertIn("wherever the source says a person spoke", balanced)
        self.assertIn("no speech invented for a moment where", balanced)
        self.assertNotIn("earns a scene", balanced)
        self.assertIn("not only where the story turns on it", creative)
        self.assertIn("earns a scene", creative)

    def test_strict_leaves_an_unwritten_moment_unspoken(self) -> None:
        dialogue = resolve_freedom("strict").dialogue
        self.assertEqual(dialogue.author_narrated, "never")
        self.assertIn("unspoken", resolve_policy("strict", "comic").directive_block())

    def test_an_unknown_narrated_answer_is_refused_rather_than_defaulted(self) -> None:
        # A value nothing renders would fall through to a directive nobody wrote.
        with self.assertRaises(ValueError):
            DialoguePolicy(
                add=False,
                reword=True,
                add_reactions=False,
                fidelity="light rewording",
                author_narrated="always",
            )


class DirectiveBlockTests(unittest.TestCase):
    def test_every_combination_renders(self) -> None:
        for tier in FREEDOM_KEYS:
            for key in SCOPE_KEYS:
                with self.subTest(freedom=tier, scope=key):
                    block = resolve_policy(tier, key).directive_block(source_rows=900)
                    self.assertIn("# RESOLVED RUN POLICY (binding)", block)
                    self.assertIn(resolve_scope(key).coverage_rule, block)
                    self.assertIn(resolve_scope(key).pacing_rule, block)
                    self.assertIn(resolve_scope(key).segmentation_directive, block)

    def test_the_block_states_that_a_lens_has_no_ceiling(self) -> None:
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                block = resolve_policy("balanced", key).directive_block()
                self.assertIn("you have no", block)
                self.assertIn("ceiling", block)

    def test_the_block_names_only_the_bands_this_scope_declares(self) -> None:
        comic = resolve_policy("balanced", "comic").directive_block()
        self.assertIn("Panels on one page", comic)
        self.assertNotIn("Beats in one scene", comic)
        trailer = resolve_policy("balanced", "trailer").directive_block()
        self.assertIn("Movements in the cut", trailer)
        self.assertIn("Shots in the whole cut", trailer)
        self.assertNotIn("Scenes for the whole piece", trailer)

    def test_the_block_carries_the_resolved_numbers(self) -> None:
        block = resolve_policy("balanced", "full-feature").directive_block(source_rows=2000)
        self.assertIn("**20–60**", block)

    def test_the_block_promises_nothing_will_trim_the_output(self) -> None:
        block = resolve_policy("balanced", "full-feature").directive_block()
        self.assertIn("Nothing downstream deletes your work", block)


class PositionBriefTests(unittest.TestCase):
    def test_a_rhythm_scope_briefs_its_position(self) -> None:
        policy = resolve_policy("balanced", "comic")
        first = policy.position_brief(0, 12)
        last = policy.position_brief(11, 12)
        self.assertIn("cold open", first)
        self.assertIn("cliffhanger", last)
        self.assertIn("page 1 of 12", first)
        self.assertNotEqual(first, last)

    def test_a_feature_has_no_positional_brief(self) -> None:
        # A feature's rhythm is a property of its acts, not of one scene's
        # position in them.
        self.assertEqual(resolve_policy("balanced", "full-feature").position_brief(0, 40), "")

    def test_an_empty_run_briefs_nothing(self) -> None:
        self.assertEqual(resolve_policy("balanced", "comic").position_brief(0, 0), "")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
