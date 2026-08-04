"""Rhythm, coverage-vs-density, failure modes and the dialogue matrix."""

from __future__ import annotations

import unittest

from storyatom.graph.pacing import PACE_SCALE, pace_weight, pacing_flags, pacing_profile
from storyatom.policy import SCOPE_KEYS, resolve_policy


def _beats(spec):
    """spec: list of (event_count, pace)."""
    return {
        "by_scene": {
            "scene_001": {
                "beats": [
                    {
                        "id": f"beat_scene_001_{i:03d}",
                        "tension": {"pace": pace},
                        "events": [{"id": f"evt_{i}_{j}"} for j in range(count)],
                    }
                    for i, (count, pace) in enumerate(spec, start=1)
                ]
            }
        }
    }


SCENES = [{"id": "scene_001"}]


class PaceScaleTests(unittest.TestCase):
    def test_bare_terms_map_to_their_position(self) -> None:
        self.assertEqual(pace_weight("still"), 0)
        self.assertEqual(pace_weight("breakneck"), len(PACE_SCALE) - 1)
        self.assertLess(pace_weight("slow"), pace_weight("urgent"))

    def test_qualified_prose_still_maps(self) -> None:
        # Models write "building, cuts tightening" rather than a bare token.
        self.assertEqual(pace_weight("building, cuts tightening"), pace_weight("building"))
        self.assertEqual(pace_weight("  Measured advance "), pace_weight("measured"))

    def test_off_scale_prose_is_unreadable_not_guessed(self) -> None:
        self.assertIsNone(pace_weight("tense arrival"))
        self.assertIsNone(pace_weight(""))
        self.assertIsNone(pace_weight(None))

    def test_prompt_vocabulary_matches_the_measurement_scale(self) -> None:
        # Offering the agent a term the analyser cannot read makes the metric lie.
        for scope in SCOPE_KEYS:
            vocab = resolve_policy("balanced", scope).scope.pace_vocabulary
            self.assertEqual(sorted(vocab), sorted(PACE_SCALE), msg=scope)


class PacingProfileTests(unittest.TestCase):
    def test_flatline_is_detected(self) -> None:
        profile = pacing_profile(SCENES, _beats([(1, "measured")] * 6))
        self.assertTrue(profile["flatline"])
        codes = {f["code"] for f in pacing_flags(profile, "full-feature")}
        self.assertIn("pacing_flatline", codes)

    def test_varied_piece_is_not_flagged_flat(self) -> None:
        profile = pacing_profile(
            SCENES, _beats([(1, "still"), (2, "measured"), (3, "building"), (4, "urgent")])
        )
        self.assertFalse(profile["flatline"])
        codes = {f["code"] for f in pacing_flags(profile, "full-feature")}
        self.assertNotIn("pacing_flatline", codes)

    def test_trend_is_positive_when_the_piece_speeds_up(self) -> None:
        profile = pacing_profile(
            SCENES, _beats([(1, "still"), (1, "slow"), (2, "building"), (3, "urgent")])
        )
        self.assertGreater(profile["pace"]["trend"], 0)
        self.assertGreater(profile["events_per_beat"]["trend"], 0)


class TrailerFormTests(unittest.TestCase):
    def test_a_trailer_that_never_accelerates_fails(self) -> None:
        profile = pacing_profile(
            SCENES, _beats([(1, "urgent"), (1, "building"), (2, "slow"), (1, "still")])
        )
        codes = {f["code"] for f in pacing_flags(profile, "trailer")}
        self.assertIn("trailer_does_not_accelerate", codes)

    def test_one_event_per_beat_means_no_montage(self) -> None:
        # This is the real defect the first live trailer run had: inside the
        # density band, but every beat held exactly one image.
        profile = pacing_profile(
            SCENES, _beats([(1, "slow"), (1, "measured"), (1, "building"), (1, "urgent")])
        )
        codes = {f["code"] for f in pacing_flags(profile, "trailer")}
        self.assertIn("trailer_no_montage", codes)
        self.assertNotIn("trailer_does_not_accelerate", codes)

    def test_a_well_shaped_trailer_is_clean(self) -> None:
        profile = pacing_profile(
            SCENES,
            _beats([(1, "slow"), (2, "measured"), (3, "building"), (3, "urgent"), (1, "suspended")]),
        )
        codes = {f["code"] for f in pacing_flags(profile, "trailer")}
        self.assertNotIn("trailer_no_montage", codes)
        self.assertNotIn("pacing_flatline", codes)


class ShortFilmFormTests(unittest.TestCase):
    def test_no_contrast_is_flagged(self) -> None:
        profile = pacing_profile(
            SCENES, _beats([(2, "measured"), (2, "measured"), (3, "deliberate"), (2, "measured")])
        )
        codes = {f["code"] for f in pacing_flags(profile, "short-film")}
        self.assertIn("short_film_no_contrast", codes)

    def test_stillness_against_compression_passes(self) -> None:
        profile = pacing_profile(
            SCENES, _beats([(2, "still"), (2, "slow"), (4, "urgent"), (2, "suspended")])
        )
        codes = {f["code"] for f in pacing_flags(profile, "short-film")}
        self.assertNotIn("short_film_no_contrast", codes)


class FreedomContractTests(unittest.TestCase):
    def test_each_tier_names_its_own_failure_mode(self) -> None:
        modes = {}
        for freedom in ("strict", "balanced", "creative"):
            policy = resolve_policy(freedom, "full-feature").freedom
            self.assertTrue(policy.failure_mode.strip(), msg=freedom)
            self.assertTrue(policy.prevention.strip(), msg=freedom)
            modes[freedom] = policy.failure_mode
        self.assertEqual(len(set(modes.values())), 3, "tiers must fail differently")

    def test_dialogue_is_a_matrix_not_a_boolean(self) -> None:
        balanced = resolve_policy("balanced", "full-feature").freedom
        # The distinction a single flag cannot express.
        self.assertTrue(balanced.dialogue_may_alter)
        self.assertFalse(balanced.dialogue_may_add)
        self.assertFalse(balanced.dialogue_may_add_reactions)

        strict = resolve_policy("strict", "full-feature").freedom
        self.assertFalse(strict.dialogue_may_alter)
        creative = resolve_policy("creative", "full-feature").freedom
        self.assertTrue(creative.dialogue_may_add_reactions)

    def test_contracts_reach_the_prompt(self) -> None:
        block = resolve_policy("balanced", "trailer").directive_block()
        self.assertIn("How this freedom tier goes wrong", block)
        self.assertIn("Dialogue policy for this tier", block)
        self.assertIn("Pacing", block)
        self.assertIn("Coverage vs density", block)


class CoverageRuleTests(unittest.TestCase):
    def test_every_scope_separates_density_from_chronology(self) -> None:
        for scope in SCOPE_KEYS:
            rule = resolve_policy("balanced", scope).scope.coverage_rule
            self.assertTrue(rule.strip(), msg=scope)
            # The point of the rule: a ceiling must never read as "stop early".
            self.assertIn("never", rule.lower(), msg=scope)

    def test_trailer_selects_but_still_completes_its_shape(self) -> None:
        rule = resolve_policy("balanced", "trailer").scope.coverage_rule
        self.assertIn("selects rather than covers", rule)
        self.assertIn("hook to button", rule)




class PositionalPacingTests(unittest.TestCase):
    """Beats are generated per scene in parallel; each call must be told where
    in the piece it sits, or every scene runs the same arc and the piece flattens."""

    def test_movements_walk_the_act_shape_in_order(self) -> None:
        policy = resolve_policy("balanced", "trailer")
        names = [policy.movement_for(i, 8)[0] for i in range(8)]
        self.assertEqual(names[0], "hook")
        self.assertEqual(names[-1], "button")
        # Monotonic through the shape — never doubles back.
        order = [policy.scope.act_shape.index(n) for n in names]
        self.assertEqual(order, sorted(order))

    def test_trailer_escalation_demands_more_events_than_the_hook(self) -> None:
        policy = resolve_policy("balanced", "trailer")
        hook = policy.movement_for(0, 8)
        escalation = policy.movement_for(5, 8)
        button = policy.movement_for(7, 8)
        self.assertGreater(escalation[3], hook[3], "the escalation is where the montage lives")
        self.assertLessEqual(button[3], escalation[3], "the button stops dead")

    def test_event_targets_stay_inside_the_band(self) -> None:
        for scope in ("trailer", "short-film", "comic"):
            policy = resolve_policy("balanced", scope)
            floor, ceiling = policy.event_band()
            for i in range(6):
                events = policy.movement_for(i, 6)[3]
                self.assertGreaterEqual(events, floor, msg=scope)
                self.assertLessEqual(events, ceiling, msg=scope)

    def test_short_film_turn_is_the_fastest_movement(self) -> None:
        policy = resolve_policy("balanced", "short-film")
        targets = [policy.movement_for(i, 8)[3] for i in range(8)]
        self.assertEqual(max(targets), policy.movement_for(5, 8)[3])

    def test_brief_names_the_position_and_forbids_a_self_contained_arc(self) -> None:
        brief = resolve_policy("balanced", "trailer").position_brief(5, 8)
        self.assertIn("scene 6 of 8", brief)
        self.assertIn("escalation", brief)
        self.assertIn("Do not run a self-contained arc", brief)

    def test_scopes_without_a_movement_map_get_no_brief(self) -> None:
        self.assertEqual(resolve_policy("balanced", "full-feature").position_brief(0, 5), "")


if __name__ == "__main__":
    unittest.main()


class MalformedModelOutputTests(unittest.TestCase):
    """A malformed element must not destroy a run that has already paid for
    world, story and enrich."""

    def _orchestrator(self, root):
        from storyatom.config import Config
        from storyatom.pipeline import PipelineOrchestrator
        from storyatom.sandbox.project import SandboxProject
        from pathlib import Path

        project = SandboxProject.create(root / "sb", "malformed", project_id="malformed")
        cfg = Config(
            xai_api_key="t", xai_base_url="https://x/v1", xai_model="g",
            xai_service_tier="standard", deepseek_api="", deepseek_base_url="https://d",
            deepseek_model="d", host="h", port=1, sandbox_root=root / "sb",
            creative_freedom="balanced", scope="trailer", max_concurrency=1,
            max_upload_mb=25, prompts_dir=Path("agent_prompts").resolve(),
            workspace_root=Path(".").resolve(),
        )
        return PipelineOrchestrator(cfg, project), project

    def test_a_bare_string_scene_is_coerced_not_fatal(self) -> None:
        import asyncio
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from storyatom.sandbox import paths as P

        with tempfile.TemporaryDirectory() as td:
            orch, project = self._orchestrator(Path(td))
            project.write_json(P.GRAPH_WORLD, {"world": {}, "cast": [], "locations": [], "props": []})
            project.write_json(P.GRAPH_STORY, {"logline": "x", "narratives": [], "key_events": []})

            # The exact shape that killed a live run: a string inside scenes[].
            payload = {
                "scenes": ["A bare string the model emitted instead of an object",
                           {"title": "A real scene", "summary": "s"}],
                "has_more": False,
            }

            calls = {"n": 0}

            async def fake(*a, **k):
                calls["n"] += 1
                return dict(payload) if calls["n"] == 1 else {"scenes": [], "has_more": False}

            with patch.object(orch.agents, "run_json", fake):
                out = asyncio.run(orch.phase_scenes("", [], "balanced", "trailer"))

            scenes = out["scenes"]
            self.assertEqual(len(scenes), 2)
            self.assertTrue(all(isinstance(s, dict) for s in scenes))
            self.assertIn("bare string", scenes[0]["title"])
            self.assertEqual(scenes[0]["id"], "scene_001")


class ComicFormTests(unittest.TestCase):
    def test_uniform_panel_counts_are_flagged(self) -> None:
        profile = pacing_profile(SCENES, _beats([(4, "measured"), (4, "building"), (4, "quick")]))
        codes = {f["code"] for f in pacing_flags(profile, "comic")}
        self.assertIn("comic_uniform_panel_count", codes)

    def test_too_few_pages_to_judge_panel_variety(self) -> None:
        # One page is trivially "uniform" — there is nothing to compare it to.
        profile = pacing_profile(SCENES, _beats([(4, "measured")]))
        codes = {f["code"] for f in pacing_flags(profile, "comic")}
        self.assertNotIn("comic_uniform_panel_count", codes)

    def test_varied_panel_counts_pass(self) -> None:
        profile = pacing_profile(SCENES, _beats([(1, "measured"), (6, "building"), (3, "quick")]))
        codes = {f["code"] for f in pacing_flags(profile, "comic")}
        self.assertNotIn("comic_uniform_panel_count", codes)


class UnreadablePaceTests(unittest.TestCase):
    def test_all_unlabelled_pace_is_unmeasurable_not_flat(self) -> None:
        # An empty set of pace terms is trivially "uniform"; reporting that as a
        # flat line at error severity would fail content that simply used prose
        # the scale cannot read.
        profile = pacing_profile(SCENES, _beats([(2, "tense arrival")] * 4))
        self.assertFalse(profile["flatline"])
        codes = {f["code"] for f in pacing_flags(profile, "full-feature")}
        self.assertNotIn("pacing_flatline", codes)
        self.assertIn("pacing_pace_unreadable", codes)

    def test_genuinely_uniform_labelled_pace_still_flags(self) -> None:
        profile = pacing_profile(SCENES, _beats([(2, "measured")] * 4))
        self.assertTrue(profile["flatline"])
