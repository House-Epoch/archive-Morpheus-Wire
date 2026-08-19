from __future__ import annotations

import unittest

from storyatom.agents.roles import default_prompts, output_mandate
from storyatom.policy import resolve_policy
from storyatom.waves.spec import agents_for


_STORY_WAVES = ("1", "2", "2.7", "3", "3.4", "4", "5")
_DIALOGUE_SCOPES = (
    "full-feature",
    "feature-length",
    "short-film",
    "comic",
    "trailer",
)
_DIALOGUE_SCOPE_MARKERS = {
    "full-feature": "long-form dramatic architecture",
    "feature-length": "purposeful and schedulable",
    "short-film": "Economy is the default discipline",
    "comic": "physical fact should shape the writing",
    "trailer": "radically reduced context",
}


def _policy(freedom: str, scope: str = "short-film"):
    return resolve_policy(
        freedom,
        scope,
        project="creative_story_authoring",
        run="test",
    )


def _prompt(agent: str, freedom: str, scope: str = "short-film") -> str:
    return default_prompts().role_prompt(agent, _policy(freedom, scope))


def _shape(spec) -> tuple:
    return (
        spec.name,
        spec.wave,
        spec.kind,
        spec.namespaces,
        spec.emits,
        spec.patch_fields,
        spec.fanout,
        spec.fanout_over,
    )


class TestCreativeStoryAuthoringPrompts(unittest.TestCase):
    def test_strict_does_not_receive_story_coauthoring_mandate(self) -> None:
        text = _prompt("chrono_agent", "strict")
        self.assertIn("CREATIVE FREEDOM = STRICT", text)
        self.assertNotIn("## How to make a story", text)
        self.assertNotIn("## Ownership-specific CREATIVE duties", text)
        self.assertNotIn("## Ownership-specific BALANCED duties", text)

    def test_balanced_teaches_causal_expansion_and_role_ownership(self) -> None:
        text = _prompt("thematic_agent", "balanced")
        self.assertIn("CREATIVE FREEDOM = BALANCED", text)
        self.assertIn("faithful story-expansion tier", text)
        self.assertIn(
            "want / need -> pressure -> choice -> consequence -> changed condition",
            text,
        )
        self.assertIn("### `thematic_agent`", text)
        self.assertIn("story architecture", text)
        self.assertIn("upstream authored graph truth", text)
        self.assertIn("semantic latitude only", text)

    def test_balanced_may_expand_substantially_without_replacing_identity(self) -> None:
        text = _prompt("chrono_agent", "balanced")
        self.assertIn("author substantial original material", text)
        self.assertIn(
            "BALANCED may enlarge the story without changing which story it fundamentally is",
            text,
        )
        self.assertIn("Secondary-thread permission", text)
        self.assertIn("new canonical story events", text)
        self.assertIn("Source identity is the anchor; scope is the capacity", text)
        self.assertIn("generous with depth and conservative with identity", text)

    def test_balanced_names_both_failure_modes(self) -> None:
        text = _prompt("thematic_agent", "balanced")
        self.assertIn("Failure 1: timid fidelity", text)
        self.assertIn(
            "What does this source imply, summarize, skip, or emotionally promise",
            text,
        )
        self.assertIn("Failure 2: faithful-looking drift", text)
        self.assertIn("is the source's original dramatic center more visible, or less", text)

    def test_creative_explicitly_makes_existing_owners_coauthors(self) -> None:
        checks = {
            "synopsis_agent": "complete dramatic identity",
            "cast_agent": "keep the roster stable",
            "location_agent": "Do not add geography",
            "prop_agent": "Do not invent a new object",
            "thematic_agent": "story-architecture coauthor",
            "chrono_agent": "not a transcription-only indexer",
            "relation_agent": "Relationships are dramatic machinery",
            "arc_agent": "Design the strongest coherent personal progression",
        }
        for agent, phrase in checks.items():
            with self.subTest(agent=agent):
                text = _prompt(agent, "creative")
                self.assertIn("CREATIVE FREEDOM = CREATIVE", text)
                self.assertIn(phrase, text)
                self.assertIn("semantic latitude only", text)

    def test_creative_keeps_entity_rosters_fixed_while_authoring_story_content(self) -> None:
        for agent in ("cast_agent", "location_agent", "prop_agent", "relation_agent"):
            with self.subTest(agent=agent):
                text = _prompt(agent, "creative")
                self.assertIn("replace or enlarge the entity roster", text)
                self.assertIn("must use that id exactly", text)
                self.assertIn("newly invented entity ids are forbidden", text)

    def test_creative_uses_policy_specific_structured_examples(self) -> None:
        prompts = default_prompts()
        markers = {
            "thematic_agent": '"authored_from": ["nar_example_only_throughline"',
            "chrono_agent": '"cid": "chr_example_only_0002"',
            "dlgx_agent": "I just stopped calling the price a gift.",
        }
        for agent, marker in markers.items():
            with self.subTest(agent=agent):
                creative = prompts.output_mandate(agent, _policy("creative"))
                balanced = prompts.output_mandate(agent, _policy("balanced"))
                self.assertIn(marker, creative)
                self.assertNotIn(marker, balanced)

    def test_agents_without_a_creative_example_keep_the_canonical_example(self) -> None:
        prompts = default_prompts()
        self.assertEqual(
            prompts.example_document("cast_agent", _policy("creative")),
            prompts.example_document("cast_agent", _policy("balanced")),
        )

    def test_creative_chrono_preserves_coordinate_honesty(self) -> None:
        text = _prompt("chrono_agent", "creative")
        self.assertIn("Source coverage remains mandatory", text)
        self.assertIn("Never forge evidence", text)
        self.assertIn("Do not invent `dlg_` ids or source coordinates", text)
        self.assertIn("sole authority for `chr_` and `lane_`", text)

    def test_creative_chrono_has_an_explicit_source_less_event_shape(self) -> None:
        text = _prompt("chrono_agent", "creative", "feature-length")
        self.assertIn("Literal source coverage is a floor", text)
        self.assertIn("graph-authored event omits `extent`", text)
        self.assertIn('"authored_from": ["nar_0001", "ke_0004", "cfl_0002"]', text)
        self.assertIn('"warrant":', text)
        self.assertIn('"attested": "required"', text)
        self.assertIn('"freedom": "creative"', text)
        self.assertIn("must never be copied", text)

    def test_dialogue_agent_remains_source_extraction_only(self) -> None:
        for freedom in ("balanced", "creative"):
            with self.subTest(freedom=freedom):
                text = _prompt("dialogue_agent", freedom)
                self.assertIn("Extract every saying the source reports", text)
                self.assertIn("You are the only agent that reads speech off the source", text)
                self.assertIn("source's text verbatim", text)
                self.assertIn("Do not pre-empt that by writing a plausible quotation", text)

    def test_dlgx_owns_authored_dialogue_not_source_extraction(self) -> None:
        text = _prompt("dlgx_agent", "balanced", "feature-length")
        self.assertIn("There are two dialogue namespaces", text)
        self.assertIn("`dialogue_agent` owns `dlg_`", text)
        self.assertIn("It is an extractor", text)
        self.assertIn("You own `dlgx_`", text)
        self.assertIn("You are the only agent in the system that authors new words", text)
        self.assertIn("`dlg_` is source truth. `dlgx_` is authored dialogue", text)

    def test_balanced_dialogue_does_not_override_existing_source_exchange_policy(self) -> None:
        text = _prompt("dlgx_agent", "balanced", "feature-length")
        self.assertIn("per-stretch DialoguePolicy", text)
        self.assertIn("This file never widens that permission", text)
        self.assertIn("Where the source already supplies lines", text)
        self.assertIn("source-supplied quoted dialogue remains protected by DialoguePolicy", text)
        self.assertIn("preserve every extracted `dlg_`", text)

    def test_balanced_dlgx_fully_authors_dialogue_that_is_missing(self) -> None:
        for scope in _DIALOGUE_SCOPES:
            with self.subTest(scope=scope):
                text = _prompt("dlgx_agent", "balanced", scope)
                self.assertIn(_DIALOGUE_SCOPE_MARKERS[scope], text)
                self.assertIn("usable", text)
                self.assertIn("`dlg_`", text)
                self.assertIn("BALANCED", text)
                self.assertIn("fill", text)
                self.assertIn("canonical", text)
                self.assertIn("upstream", text)
                self.assertIn("complete", text)

    def test_balanced_dlgx_volume_is_driven_by_canon_not_source_ratio(self) -> None:
        text = _prompt("dlgx_agent", "balanced", "full-feature")
        self.assertIn("There is **no expected ratio between `dlgx_` and `dlg_`**", text)
        self.assertIn("canonical graph", text)
        self.assertIn("complete playable exchange", text)
        self.assertNotIn("expect to author a small fraction of what `dlg_` already holds", text)
        self.assertNotIn("How much work you have is decided by the source, not by you", text)
        self.assertNotIn("`none` is the most common verdict on most sources", text)
        self.assertNotIn("You are transcribing a scene that happened. You are not writing one", text)

    def test_creative_dlgx_is_fully_generative_but_scope_shaped(self) -> None:
        for scope in _DIALOGUE_SCOPES:
            with self.subTest(scope=scope):
                text = _prompt("dlgx_agent", "creative", scope)
                self.assertIn(_DIALOGUE_SCOPE_MARKERS[scope], text)
                self.assertIn("CREATIVE", text)
                self.assertTrue(
                    "fully generative" in text
                    or "entirely original" in text
                    or "complete original" in text,
                    f"{scope} must explicitly permit original dialogue authoring",
                )
                self.assertIn("existing `chr_`", text)
                self.assertTrue(
                    "Do not invent" in text
                    or "do not invent" in text
                    or "may not invent" in text,
                    f"{scope} must keep story-fact ownership upstream",
                )

    def test_creative_dlgx_treats_source_dialogue_as_evidence_not_a_ceiling(self) -> None:
        text = _prompt("dlgx_agent", "creative", "feature-length")
        self.assertIn("complete playable script dialogue", text)
        self.assertIn("including graph-authored events", text)
        self.assertIn("evidence, not a target, ratio, quota, or ceiling", text)
        self.assertIn("Chrono owns what happens; DLGX owns the new words", text)

    def test_dlgx_scope_overlays_do_not_use_historical_output_as_authority(self) -> None:
        forbidden = (
            "8.7 lines per indexed event",
            "1.85 dialogue entries per panel",
            "three or four lines total",
            "568 lines against a source holding 413",
        )
        for scope in _DIALOGUE_SCOPES:
            with self.subTest(scope=scope):
                text = _prompt("dlgx_agent", "balanced", scope)
                for phrase in forbidden:
                    self.assertNotIn(phrase, text)

    def test_dlgx_scope_overlays_preserve_provenance_honesty(self) -> None:
        for scope in _DIALOGUE_SCOPES:
            with self.subTest(scope=scope):
                text = _prompt("dlgx_agent", "creative", scope)
                self.assertTrue(
                    "never forge" in text.lower()
                    or "do not fabricate" in text.lower()
                    or "leave source evidence empty" in text.lower()
                    or "manufacturing provenance" in text.lower(),
                    f"{scope} must not fake source provenance for graph-authored dialogue",
                )
                self.assertIn("warrant", text.lower())

    def test_dlgx_emit_contract_is_identical_across_scope_and_non_strict_freedom(self) -> None:
        baseline = _shape(agents_for("3.2", _policy("balanced", "short-film"))[0])
        for freedom in ("balanced", "creative"):
            for scope in _DIALOGUE_SCOPES:
                with self.subTest(freedom=freedom, scope=scope):
                    specs = agents_for("3.2", _policy(freedom, scope))
                    self.assertEqual(len(specs), 1)
                    self.assertEqual(_shape(specs[0]), baseline)
                    self.assertEqual(specs[0].namespaces, ("dlgx_",))

    def test_freedom_changes_semantics_not_agent_emit_shapes(self) -> None:
        strict = _policy("strict")
        balanced = _policy("balanced")
        creative = _policy("creative")

        # Wave 3.2 is intentionally excluded: Story Atom already gates dlgx under
        # STRICT. This PR adds no new call-graph branching. Every other story wave
        # must retain the same agents and structural contracts across freedom tiers.
        for wave in _STORY_WAVES:
            strict_shapes = tuple(_shape(spec) for spec in agents_for(wave, strict))
            balanced_shapes = tuple(_shape(spec) for spec in agents_for(wave, balanced))
            creative_shapes = tuple(_shape(spec) for spec in agents_for(wave, creative))
            with self.subTest(wave=wave):
                self.assertEqual(strict_shapes, balanced_shapes)
                self.assertEqual(strict_shapes, creative_shapes)

    def test_output_mandates_do_not_contain_freedom_or_scope_authoring_semantics(self) -> None:
        # The emit envelope is policy-independent. Freedom/scope authoring lives in
        # segment 7 semantic text and must never leak into the binding mandate.
        for agent in (
            "synopsis_agent",
            "cast_agent",
            "thematic_agent",
            "chrono_agent",
            "relation_agent",
            "dlgx_agent",
            "arc_agent",
        ):
            with self.subTest(agent=agent):
                mandate = output_mandate(agent)
                self.assertNotIn("CREATIVE FREEDOM", mandate)
                self.assertNotIn("How to make a story", mandate)
                self.assertNotIn("story-architecture coauthor", mandate)
                self.assertNotIn("Freedom × scope", mandate)

    def test_freedom_prompt_arrives_after_the_canonical_role(self) -> None:
        text = _prompt("chrono_agent", "creative")
        self.assertLess(text.index("# chrono_agent"), text.index("CREATIVE FREEDOM = CREATIVE"))
        self.assertLess(
            text.index("CREATIVE FREEDOM = CREATIVE"),
            text.index("# THE STANDING INSTRUCTION"),
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
