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

    def test_creative_film_dispatches_without_the_flag(self) -> None:
        for scope in ("full-feature", "feature-length", "short-film"):
            with self.subTest(scope=scope):
                policy = resolve_policy("creative", scope)
                self.assertFalse(policy.expand_prompt)
                self.assertTrue(policy.runs_expand_prompt())
                names = [spec.name for spec in agents_for("0.5", policy)]
                self.assertEqual(names, ["expand_prompt_agent"])

    def test_creative_non_film_stays_opt_in(self) -> None:
        for scope in ("comic", "trailer"):
            with self.subTest(scope=scope):
                policy = resolve_policy("creative", scope)
                self.assertFalse(policy.runs_expand_prompt())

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

    def test_expanded_story_lands_after_source_in_payloads(self) -> None:
        from pathlib import Path

        from storyatom.context.assembly import SEG_EXPAND, SEG_SOURCE, build
        from storyatom.intake.grid import Grid
        from storyatom.intake.normalize import reflow
        from storyatom.store.db import Store
        from storyatom.waves.spec import AGENTS

        store = Store(Path(":memory:"), "expand-test")
        self.addCleanup(store.close)
        store.write_node(
            cid="exp_main", type="exp", wave="0.5",
            authored_by="expand_prompt_agent", run="r1",
            fields={},
            body="Bowen walked from Martoni's to United Western.",
        )
        grid = Grid(rows=reflow("Sinatra wanted the song.\n", "sinatra.txt"), files=["sinatra.txt"])
        policy = resolve_policy("creative", "feature-length", expand_prompt=True)
        payload = build(
            store=store, grid=grid, agent=AGENTS["chrono_agent"], policy=policy,
            role_prompt="# chrono\nIndex.", output_mandate="# OUTPUT\nJSON.",
        )
        expanded = payload.segment(SEG_EXPAND)
        self.assertIsNotNone(expanded)
        self.assertIn("EXPANDED STORY", expanded.text)
        self.assertIn("Bowen walked from Martoni's", expanded.text)
        source = payload.segment(SEG_SOURCE)
        self.assertLess(payload.user.index(source.text[:20]), payload.user.index("EXPANDED STORY"))

    def test_leftover_expand_does_not_leak_into_a_strict_run(self) -> None:
        from pathlib import Path

        from storyatom.context.assembly import SEG_EXPAND, build
        from storyatom.intake.grid import Grid
        from storyatom.intake.normalize import reflow
        from storyatom.store.db import Store
        from storyatom.waves.spec import AGENTS

        store = Store(Path(":memory:"), "expand-leak")
        self.addCleanup(store.close)
        store.write_node(
            cid="exp_main", type="exp", wave="0.5",
            authored_by="expand_prompt_agent", run="creative-run",
            fields={},
            body="Leftover expanded story from a prior Creative run.",
        )
        grid = Grid(rows=reflow("Sinatra wanted the song.\n", "sinatra.txt"), files=["sinatra.txt"])
        policy = resolve_policy("strict", "feature-length", run="strict-run")
        payload = build(
            store=store, grid=grid, agent=AGENTS["chrono_agent"], policy=policy,
            role_prompt="# chrono\nIndex.", output_mandate="# OUTPUT\nJSON.",
        )
        self.assertIsNone(payload.segment(SEG_EXPAND))
        self.assertNotIn("Leftover expanded story", payload.user)

    def test_expand_lookup_is_run_aware(self) -> None:
        from pathlib import Path

        from storyatom.context.assembly import SEG_EXPAND, build
        from storyatom.intake.grid import Grid
        from storyatom.intake.normalize import reflow
        from storyatom.store.db import Store
        from storyatom.waves.spec import AGENTS

        store = Store(Path(":memory:"), "expand-run")
        self.addCleanup(store.close)
        store.write_node(
            cid="exp_main", type="exp", wave="0.5",
            authored_by="expand_prompt_agent", run="r1",
            fields={},
            body="Bowen walked from Martoni's to United Western.",
        )
        grid = Grid(rows=reflow("Sinatra wanted the song.\n", "sinatra.txt"), files=["sinatra.txt"])
        other = resolve_policy("creative", "feature-length", run="r2")
        payload = build(
            store=store, grid=grid, agent=AGENTS["chrono_agent"], policy=other,
            role_prompt="# chrono\nIndex.", output_mandate="# OUTPUT\nJSON.",
        )
        self.assertIsNone(payload.segment(SEG_EXPAND))

    def test_expand_storage_errors_fail_closed(self) -> None:
        from pathlib import Path
        from unittest import mock

        from storyatom.context import assembly
        from storyatom.intake.grid import Grid
        from storyatom.intake.normalize import reflow
        from storyatom.store.db import Store
        from storyatom.waves.spec import AGENTS

        store = Store(Path(":memory:"), "expand-err")
        self.addCleanup(store.close)
        grid = Grid(rows=reflow("Sinatra wanted the song.\n", "sinatra.txt"), files=["sinatra.txt"])
        policy = resolve_policy("creative", "feature-length", run="r1")
        with mock.patch.object(store, "node", side_effect=RuntimeError("store unreadable")):
            with self.assertRaises(RuntimeError):
                assembly.build(
                    store=store, grid=grid, agent=AGENTS["chrono_agent"], policy=policy,
                    role_prompt="# chrono\nIndex.", output_mandate="# OUTPUT\nJSON.",
                )

    def test_chrono_and_dlgx_receive_creative_feature_packs(self) -> None:
        from storyatom.agents.roles import default_prompts

        policy = resolve_policy("creative", "feature-length")
        prompts = default_prompts()
        for agent in ("chrono_agent", "dlgx_agent"):
            with self.subTest(agent=agent):
                text = prompts.role_prompt(agent, policy)
                self.assertIn("CREATIVE FREEDOM = CREATIVE", text)
                self.assertIn("SCOPE = FEATURE-LENGTH", text)

    def test_emit_is_one_named_prose_node(self) -> None:
        from storyatom.agents.roles import default_prompts

        pack = default_prompts().authored_pack("expand_prompt_agent")
        self.assertIn("always `exp_main`", pack)
        self.assertIn("No second node, no numbered options", pack)
        self.assertIn("Never mint `exp_0001`", pack)


if __name__ == "__main__":
    unittest.main()
