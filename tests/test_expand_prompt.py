"""Optional expand_prompt_agent (wave 0.5) is explicit and STRICT-bypassed."""
from __future__ import annotations

import unittest

from storyatom.canon import NAMESPACES
from storyatom.policy import resolve_policy
from storyatom.waves.spec import AGENTS, EXPAND_PROMPT_WAVE, WAVE_ORDER, agents_for


class ExpandPromptDispatchTests(unittest.TestCase):
    def test_wave_sits_before_world_lenses(self) -> None:
        self.assertEqual(EXPAND_PROMPT_WAVE, "0.5")
        self.assertLess(WAVE_ORDER.index("0.5"), WAVE_ORDER.index("1"))
        self.assertEqual(AGENTS["expand_prompt_agent"].namespaces, ("exp_",))
        self.assertEqual(NAMESPACES["exp_"].agent, "expand_prompt_agent")

    def test_disabled_by_default(self) -> None:
        policy = resolve_policy("balanced", "short-film")
        self.assertFalse(policy.expand_prompt)
        self.assertFalse(policy.runs_expand_prompt())
        self.assertEqual(agents_for("0.5", policy), [])

    def test_enabled_balanced_dispatches_one_agent(self) -> None:
        policy = resolve_policy("balanced", "short-film", expand_prompt=True)
        self.assertTrue(policy.runs_expand_prompt())
        names = [spec.name for spec in agents_for("0.5", policy)]
        self.assertEqual(names, ["expand_prompt_agent"])

    def test_strict_bypasses_even_when_enabled(self) -> None:
        policy = resolve_policy("strict", "short-film", expand_prompt=True)
        self.assertTrue(policy.expand_prompt)
        self.assertFalse(policy.runs_expand_prompt())
        self.assertEqual(agents_for("0.5", policy), [])

    def test_emit_is_one_named_prose_node(self) -> None:
        from storyatom.agents.roles import default_prompts

        pack = default_prompts().authored_pack("expand_prompt_agent")
        self.assertIn("always `exp_main`", pack)
        self.assertIn("There is no second node, no numbered option", pack)
        self.assertIn("Using `exp_0001`", pack)


if __name__ == "__main__":
    unittest.main()
