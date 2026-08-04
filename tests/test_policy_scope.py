"""Creative freedom and scope must change pipeline behaviour, not just prose."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.agents.base import AgentBase
from storyatom.config import Config
from storyatom.graph.adherence import scope_adherence
from storyatom.policy import SCOPE_KEYS, resolve_policy
from storyatom.sandbox.project import SandboxProject

ROOT = Path(__file__).resolve().parents[1]


def _config(root: Path, freedom: str = "balanced", scope: str = "full-feature") -> Config:
    return Config(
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
        creative_freedom=freedom,
        scope=scope,
        max_concurrency=2,
        max_upload_mb=25,
        prompts_dir=ROOT / "agent_prompts",
        workspace_root=ROOT,
    )


class FreedomAffectsBehaviourTests(unittest.TestCase):
    def test_freedom_never_touches_sampling(self) -> None:
        # Freedom is an instruction, not randomness. Every call samples at the
        # same fixed temperature; the difference is carried by the prompt.
        self.assertFalse(
            hasattr(resolve_policy("creative", "full-feature"), "temperature_for"),
            "run policy must not carry a sampling temperature",
        )
        self.assertFalse(hasattr(resolve_policy("creative", "full-feature").freedom, "temperature"))

    def test_no_caller_can_override_the_sampling_temperature(self):
        """The claim is only worth making if the code cannot do otherwise.

        `run_json` used to accept a `temperature` argument documented as "tests
        only", which nothing enforced and no caller ever used — so "freedom does
        not change sampling" held by convention rather than by construction.
        """
        import inspect

        from storyatom.agents.base import AgentBase

        self.assertNotIn("temperature", inspect.signature(AgentBase.run_json).parameters)
        self.assertEqual(AgentBase.TEMPERATURE, 0.65)

    def test_freedom_directive_is_distinct_in_the_prompt(self) -> None:
        blocks = {
            freedom: resolve_policy(freedom, "full-feature").directive_block()
            for freedom in ("strict", "balanced", "creative")
        }
        self.assertEqual(len(set(blocks.values())), 3, "each freedom must brief differently")
        self.assertIn("source is law", blocks["strict"])
        self.assertIn("source is a seed", blocks["creative"])

    def test_invention_permissions_are_stated_explicitly(self) -> None:
        strict = resolve_policy("strict", "full-feature").directive_block()
        creative = resolve_policy("creative", "full-feature").directive_block()
        self.assertIn("forbidden", strict)
        self.assertIn("allowed", creative)

    def test_freedom_scales_density_band(self) -> None:
        strict = resolve_policy("strict", "short-film", line_count=400)
        creative = resolve_policy("creative", "short-film", line_count=400)
        self.assertLess(strict.scene_target(), creative.scene_target())
        self.assertLess(strict.beat_ceiling(), creative.beat_ceiling())

    def test_strict_widens_the_source_window_creative_narrows_it(self) -> None:
        self.assertGreater(
            resolve_policy("strict", "full-feature").excerpt_pad(),
            resolve_policy("creative", "full-feature").excerpt_pad(),
        )

    def test_invention_permissions_differ(self) -> None:
        self.assertFalse(resolve_policy("strict", "full-feature").freedom.may_invent_entities)
        self.assertTrue(resolve_policy("creative", "full-feature").freedom.may_invent_entities)

    def test_unknown_freedom_falls_back_to_balanced(self) -> None:
        self.assertEqual(resolve_policy("wild", "full-feature").freedom.key, "balanced")


class ScopeBindsStructureTests(unittest.TestCase):
    def test_every_scope_has_a_real_ceiling(self) -> None:
        for scope in SCOPE_KEYS:
            policy = resolve_policy("balanced", scope, line_count=5000)
            self.assertGreaterEqual(policy.scene_ceiling(), policy.scene_target(), msg=scope)
            self.assertLess(policy.scene_ceiling(), 10_000, msg=scope)

    def test_ceiling_holds_even_on_a_huge_source(self) -> None:
        # A trailer stays a trailer no matter how long the manuscript is.
        policy = resolve_policy("creative", "trailer", line_count=100_000, key_event_count=500)
        self.assertLessEqual(policy.scene_target(), policy.scene_ceiling())
        self.assertLessEqual(policy.scene_ceiling(), 20)

    def test_scopes_are_actually_distinct(self) -> None:
        bands = {
            scope: (
                resolve_policy("balanced", scope, line_count=1000).scene_ceiling(),
                resolve_policy("balanced", scope).beat_ceiling(),
            )
            for scope in SCOPE_KEYS
        }
        self.assertEqual(len(set(bands.values())), len(bands), f"scopes collapse together: {bands}")

    def test_trailer_is_the_tightest_scope(self) -> None:
        trailer = resolve_policy("balanced", "trailer", line_count=2000)
        feature = resolve_policy("balanced", "full-feature", line_count=2000)
        self.assertLess(trailer.scene_ceiling(), feature.scene_ceiling())

    def test_scope_prompts_no_longer_quote_token_budgets(self) -> None:
        # Token counts are not a decision an agent can make mid-scene, and
        # nothing ever measured them.
        for scope in SCOPE_KEYS:
            body = (ROOT / "agent_prompts" / "scope" / f"{scope}.md").read_text(encoding="utf-8")
            for banned in ("50k", "100k", "300k", "500k", "token mindset", "token mass"):
                self.assertNotIn(banned, body, msg=f"{scope} still quotes a token budget: {banned}")


class ScopeOverlayTests(unittest.TestCase):
    def _agents(self, root: Path) -> AgentBase:
        project = SandboxProject.create(root / "sandboxes", "overlay", project_id="overlay")
        return AgentBase(_config(root), project)

    def test_scope_overlay_extends_the_base_role_prompt(self) -> None:
        """An overlay appends to the base prompt; it never replaces it."""
        with tempfile.TemporaryDirectory() as td:
            agents = self._agents(Path(td))
            base = agents.read_prompt("scene_agent.md")
            comic = agents.read_role_prompt("scene_agent.md", "comic")
            short = agents.read_role_prompt("scene_agent.md", "short-film")
            self.assertTrue(comic.startswith(base))
            self.assertTrue(short.startswith(base))
            self.assertIn("a scene is a SEQUENCE of pages", comic)
            self.assertNotEqual(comic, short)

    def test_no_overlay_survives_for_a_phase_its_scope_no_longer_runs(self) -> None:
        """A stale overlay is read by nobody, so it drifts out of step in silence.

        Comic ran beats and frames before the pages phase replaced them, and
        trailer ran scenes and beats before the cut did.
        """
        from storyatom.policy import SCOPE_KEYS, resolve_policy

        role_phase = {
            "scene_agent.md": "scenes",
            "beat_agent.md": "beats",
            "frame_agent.md": "frames",
            "cut_agent.md": "cut",
            "page_agent.md": "pages",
        }
        root = Path(__file__).resolve().parents[1] / "agent_prompts" / "scope"
        for scope in SCOPE_KEYS:
            plan = resolve_policy("balanced", scope).scope.phase_plan
            for overlay in sorted((root / scope).glob("*.md")) if (root / scope).is_dir() else []:
                phase = role_phase.get(overlay.name)
                self.assertIn(phase, plan, f"{scope}/{overlay.name} overlays a phase {scope} never runs")

    def test_the_dialogue_directive_does_not_contradict_itself(self) -> None:
        """Two permissions, two questions, printed as one flat contradiction.

        "add new lines: **no**" sat under Dialogue policy and "authoring dialogue
        not present in source: **allowed**" two sections below it under Invention.
        On a prose source with nothing to reword, a model resolving that takes the
        bolded prohibition — which is how a 43-panel comic came back with two
        lines in it, both captions. Each permission now carries the case it
        governs.
        """
        for freedom in ("strict", "balanced", "creative"):
            block = resolve_policy(freedom, "comic").directive_block()
            self.assertIn("Where the source supplies the lines", block, freedom)
            self.assertIn("Where the source supplies no lines at all", block, freedom)
            # The authoring permission must no longer sit under invention, where
            # it read as a blanket override of the matrix above it.
            # `find` returns -1 on a renamed heading, which slices to the last
            # character and makes the assertion below pass for the wrong reason —
            # the test would stop guarding the regression it was written for.
            self.assertIn("## Invention permissions", block, freedom)
            invention = block[block.index("## Invention permissions"):]
            self.assertNotIn("Authoring dialogue", invention, freedom)

    def test_a_prose_source_can_still_be_given_dialogue_at_balanced(self) -> None:
        policy = resolve_policy("balanced", "comic")
        self.assertTrue(policy.freedom.may_author_dialogue)
        self.assertFalse(policy.freedom.dialogue_may_add)
        block = policy.directive_block()
        narrated = block[block.find("Where the source supplies no lines at all"):]
        self.assertIn("**allowed**", narrated.split("##")[0])

    def test_strict_still_leaves_a_narrated_moment_unspoken(self) -> None:
        block = resolve_policy("strict", "comic").directive_block()
        narrated = block[block.find("Where the source supplies no lines at all"):]
        self.assertIn("forbidden", narrated.split("##")[0])

    def test_a_resumed_run_stays_inside_its_scope_pipeline(self) -> None:
        from storyatom.pipeline import PipelineOrchestrator as P

        comic = resolve_policy("balanced", "comic").scope
        # Not beats, not frames — pages writes the same graph paths and would be
        # overwritten by the cascade phases that sit after it in PHASE_ORDER.
        self.assertEqual(
            P.resume_plan("scenes", comic), ["scenes", "pages", "package"]
        )
        trailer = resolve_policy("balanced", "trailer").scope
        self.assertEqual(
            P.resume_plan("enrich", trailer), ["enrich", "cut", "frames", "package"]
        )
        feature = resolve_policy("balanced", "full-feature").scope
        self.assertEqual(P.resume_plan("beats", feature), ["beats", "frames", "package"])

    def test_resuming_at_a_phase_the_scope_never_runs_is_refused(self) -> None:
        from storyatom.pipeline import PipelineOrchestrator as P

        with self.assertRaises(ValueError):
            P.resume_plan("cut", resolve_policy("balanced", "comic").scope)
        with self.assertRaises(ValueError):
            P.resume_plan("nonsense", resolve_policy("balanced", "comic").scope)

    def test_scope_without_an_overlay_gets_the_base_prompt_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            agents = self._agents(Path(td))
            self.assertEqual(
                agents.read_role_prompt("beat_agent.md", "full-feature"),
                agents.read_prompt("beat_agent.md"),
            )

    def test_resolved_band_reaches_the_system_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            agents = self._agents(Path(td))
            policy = resolve_policy("creative", "trailer", line_count=800)
            system = agents.build_system("ROLE", "creative", "trailer", policy)
            self.assertIn("RESOLVED RUN POLICY", system)
            self.assertIn("ATMOSPHERE CONTRACT", system)
            self.assertIn(
                f"**{policy.scene_target()}–{policy.scene_ceiling()}**",
                system,
                "the agent must see the numbers it is held to",
            )

    def test_system_prompt_still_carries_the_input_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            agents = self._agents(Path(td))
            system = agents.build_system("ROLE", "strict", "short-film")
            for label in ("DIRECT TARGET", "ANCESTORS", "PARTICIPATING ENTITIES", "ADJACENT CONTINUITY"):
                self.assertIn(label, system)


class AdherenceTests(unittest.TestCase):
    def test_under_band_run_reports_drift(self) -> None:
        policy = resolve_policy("balanced", "short-film", line_count=400)
        graph = {"stats": {"scenes": 1, "beats": 1, "events": 1, "frames": 1}}
        report = scope_adherence(graph, policy)
        self.assertFalse(report["in_scope"])
        self.assertTrue(any("scenes" in d for d in report["drift"]))

    def test_fractional_ratio_is_not_rounded_into_the_band(self) -> None:
        # 3 events across 2 beats is 1.5. round(1.5) is 2, which would read as
        # in-band against a floor of 2 while the run is genuinely under it.
        policy = resolve_policy("balanced", "short-film", line_count=400)
        self.assertEqual(policy.event_band()[0], 2)
        graph = {"stats": {"scenes": 6, "beats": 2, "events": 3, "frames": 3}}
        measures = {m["measure"]: m for m in scope_adherence(graph, policy)["measures"]}
        self.assertEqual(measures["events_per_beat"]["value"], 1.5)
        self.assertEqual(measures["events_per_beat"]["state"], "under")

    def test_missing_or_extra_frames_break_the_event_to_frame_contract(self) -> None:
        policy = resolve_policy("balanced", "short-film", line_count=400)
        scenes = policy.scene_target()
        beats = scenes * policy.beat_target()
        events = beats * policy.event_band()[0]
        for frames, expected in ((events - 1, "under"), (events + 1, "over")):
            graph = {"stats": {"scenes": scenes, "beats": beats, "events": events, "frames": frames}}
            report = scope_adherence(graph, policy)
            measure = next(m for m in report["measures"] if m["measure"] == "frames_per_event")
            self.assertEqual(measure["state"], expected, msg=f"frames={frames}")
            self.assertFalse(report["in_scope"])

    def test_run_stopped_before_frames_is_not_treated_as_drift(self) -> None:
        # A partial phase plan (no frames phase) must not report a coverage gap.
        policy = resolve_policy("balanced", "short-film", line_count=400)
        scenes = policy.scene_target()
        beats = scenes * policy.beat_target()
        events = beats * policy.event_band()[0]
        graph = {"stats": {"scenes": scenes, "beats": beats, "events": events, "frames": 0}}
        report = scope_adherence(graph, policy)
        self.assertNotIn("frames_per_event", [m["measure"] for m in report["measures"]])
        self.assertTrue(report["in_scope"])

    def test_in_band_run_reports_clean(self) -> None:
        policy = resolve_policy("balanced", "short-film", line_count=400)
        scenes = policy.scene_target()
        beats = scenes * policy.beat_target()
        events = beats * policy.event_band()[0]
        graph = {"stats": {"scenes": scenes, "beats": beats, "events": events, "frames": events}}
        report = scope_adherence(graph, policy)
        self.assertTrue(report["in_scope"], report["drift"])


class ScopeAwareDirectiveTests(unittest.TestCase):
    """The pipeline must not append directives that contradict a scope overlay."""

    def test_segmentation_directive_differs_per_scope(self) -> None:
        directives = {s: resolve_policy("balanced", s).scope.segmentation_directive for s in SCOPE_KEYS}
        self.assertEqual(len(set(directives.values())), len(directives))
        # A trailer selects; a full feature covers. These must not be the same instruction.
        self.assertIn("SELECT, do not cover", directives["trailer"])
        self.assertIn("over-segmentation", directives["full-feature"])
        self.assertNotIn("over-segmentation", directives["short-film"])

    def test_trailer_redefines_has_more_as_movements_not_coverage(self) -> None:
        directive = resolve_policy("balanced", "trailer").scope.segmentation_directive
        self.assertIn("another trailer movement", directive)
        self.assertIn("NOT that source material remains", directive)

    def test_dialogue_directive_is_scope_aware(self) -> None:
        trailer = resolve_policy("balanced", "trailer").scope.dialogue_directive
        feature = resolve_policy("balanced", "full-feature").scope.dialogue_directive
        comic = resolve_policy("balanced", "comic").scope.dialogue_directive
        self.assertIn("stinger", trailer)
        self.assertNotIn("every spoken line", trailer)
        self.assertIn("every spoken line", feature)
        self.assertIn("balloon", comic)




class RemarkFeedbackTests(unittest.TestCase):
    """The checks used to be computed after the loop that could have used them.

    `synthesise_containers` ran once the revision passes were over, so the agent
    that drew a spread onto a recto or left 43 panels without a direction never
    learned it had — the findings went to `synthesis_remarks` and were read by a
    human or by nobody.
    """

    def remarks(self, *codes, severity="error"):
        return [
            {"code": c, "path": f"page_{i:03d}", "message": f"{c} happened", "severity": severity}
            for i, c in enumerate(codes, start=1)
        ]

    def test_nothing_found_produces_nothing(self):
        from storyatom.pipeline import PipelineOrchestrator as P

        self.assertEqual(P.remark_feedback([]), "")

    def test_the_block_names_the_code_the_place_and_the_reason(self):
        from storyatom.pipeline import PipelineOrchestrator as P

        block = P.remark_feedback(self.remarks("page_spread_off_fold"))
        self.assertIn("page_spread_off_fold", block)
        self.assertIn("page_001", block)
        self.assertIn("happened", block)
        self.assertIn("WHAT THE CHECKS FOUND", block)

    def test_a_systemic_fault_is_summarised_not_repeated(self):
        from storyatom.pipeline import PipelineOrchestrator as P

        # One fault per panel across a whole issue must not push the issue itself
        # out of the window it is supposed to be revising.
        block = P.remark_feedback(self.remarks(*(["panel_view_unset"] * 43)))
        self.assertIn("x43", block)
        self.assertIn("and 41 more of the same", block)
        self.assertLess(len(block.splitlines()), 12)

    def test_the_most_common_fault_survives_the_cap(self):
        from storyatom.pipeline import PipelineOrchestrator as P

        rows = self.remarks(*(["rare"] + ["everywhere"] * 40))
        block = P.remark_feedback(rows, limit=2)
        self.assertIn("everywhere", block)

    def test_only_errors_are_worth_another_generation(self):
        from storyatom.pipeline import PipelineOrchestrator as P

        self.assertEqual(P.REASK_SEVERITIES, ("error",))
        blocking = [
            r
            for r in self.remarks("a", severity="warning") + self.remarks("b")
            if r["severity"] in P.REASK_SEVERITIES
        ]
        self.assertEqual([r["code"] for r in blocking], ["b"])


if __name__ == "__main__":
    unittest.main()
