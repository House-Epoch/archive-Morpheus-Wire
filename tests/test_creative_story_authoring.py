from __future__ import annotations

import unittest

from storyatom.agents.roles import default_prompts, output_mandate
from storyatom.policy import resolve_policy
from storyatom.waves.spec import agents_for


_STORY_WAVES = ("1", "2", "2.7", "3", "3.4", "4", "5")


def _policy(freedom: str):
    return resolve_policy(
        freedom,
        "short-film",
        project="creative_story_authoring",
        run="test",
    )


def _prompt(agent: str, freedom: str) -> str:
    return default_prompts().role_prompt(agent, _policy(freedom))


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
        self.assertIn("BALANCED may enlarge the story without changing which story it fundamentally is", text)
        self.assertIn("Secondary-thread permission", text)
        self.assertIn("new canonical story events", text)
        self.assertIn("Source identity is the anchor; scope is the capacity", text)
        self.assertIn("generous with depth and conservative with identity", text)

    def test_balanced_names_both_failure_modes(self) -> None:
        text = _prompt("thematic_agent", "balanced")
        self.assertIn("Failure 1: timid fidelity", text)
        self.assertIn("What does this source imply, summarize, skip, or emotionally promise", text)
        self.assertIn("Failure 2: faithful-looking drift", text)
        self.assertIn("is the source's original dramatic center more visible, or less", text)

    def test_creative_explicitly_makes_existing_owners_coauthors(self) -> None:
        checks = {
            "synopsis_agent": "complete dramatic identity",
            "cast_agent": "Build the featured ensemble",
            "location_agent": "Invent story-bearing geography",
            "prop_agent": "Invent objects that participate in causality",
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

    def test_creative_chrono_preserves_coordinate_honesty(self) -> None:
        text = _prompt("chrono_agent", "creative")
        self.assertIn("Source coverage remains mandatory", text)
        self.assertIn("Never forge evidence", text)
        self.assertIn("Do not invent `dlg_` ids or source coordinates", text)
        self.assertIn("sole authority for `chr_` and `lane_`", text)

    def test_balanced_dialogue_does_not_override_per_stretch_policy(self) -> None:
        text = _prompt("dlgx_agent", "balanced")
        self.assertIn("per-stretch DialoguePolicy", text)
        self.assertIn("This file never widens that permission", text)
        self.assertIn("Where the source already supplies lines", text)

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

    def test_output_mandates_do_not_contain_freedom_semantics(self) -> None:
        # The emit envelope is policy-independent. Freedom lives in segment 7's
        # semantic role text and must never leak into the binding output mandate.
        for agent in (
            "synopsis_agent",
            "cast_agent",
            "thematic_agent",
            "chrono_agent",
            "relation_agent",
            "arc_agent",
        ):
            with self.subTest(agent=agent):
                mandate = output_mandate(agent)
                self.assertNotIn("CREATIVE FREEDOM", mandate)
                self.assertNotIn("How to make a story", mandate)
                self.assertNotIn("story-architecture coauthor", mandate)

    def test_freedom_prompt_arrives_after_the_canonical_role(self) -> None:
        text = _prompt("chrono_agent", "creative")
        self.assertLess(text.index("# chrono_agent"), text.index("CREATIVE FREEDOM = CREATIVE"))
        self.assertLess(
            text.index("CREATIVE FREEDOM = CREATIVE"),
            text.index("# THE STANDING INSTRUCTION"),
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
