"""The live prompt home is the locked tree, and the runner reads it.

Success is a load, not folders sitting unused. Segment 7 is still the role
blob, then any routed packs, then standing. Packs are named-agent only.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from storyatom.agents.roles import (
    MissingRolePrompt,
    default_prompts,
)
from storyatom.config import load_config
from storyatom.policy import resolve_policy
from storyatom.waves.spec import AGENTS

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "agent_prompts"
LOCKED = (
    "1_role.md",
    "2_emit.md",
    "3_thinking.md",
)
SCOPE_PACKS = ("comic.md", "short_film.md", "feature_length.md", "trailer.md")
FREEDOM_PACKS = ("strict.md", "balanced.md", "creative.md")
RETIRED_LIVE = ("roles", "examples", "creative", "scope")


class LiveTreeLayoutTests(unittest.TestCase):
    def test_every_current_role_has_the_three_files(self) -> None:
        agents = sorted(path.name for path in (PROMPTS / "agents").iterdir() if path.is_dir())
        self.assertGreaterEqual(len(agents), len(AGENTS))
        for name in agents:
            with self.subTest(agent=name):
                folder = PROMPTS / "agents" / name
                for filename in LOCKED:
                    path = folder / filename
                    self.assertTrue(path.is_file(), msg=f"missing {path}")
                    self.assertTrue(
                        path.read_text(encoding="utf-8").strip(),
                        msg=f"blank stub {path}",
                    )

    def test_opening_cast_agent_shows_the_three_files(self) -> None:
        names = {path.name for path in (PROMPTS / "agents" / "cast_agent").iterdir()}
        self.assertEqual(names, set(LOCKED))

    def test_shared_context_packs_exist(self) -> None:
        for filename in FREEDOM_PACKS:
            path = PROMPTS / "shared_context" / "creative_freedom" / filename
            self.assertTrue(path.is_file(), msg=f"missing {path}")
            self.assertTrue(path.read_text(encoding="utf-8").strip())
        for filename in SCOPE_PACKS:
            path = PROMPTS / "shared_context" / "scope" / filename
            self.assertTrue(path.is_file(), msg=f"missing {path}")
            self.assertTrue(path.read_text(encoding="utf-8").strip())
        feature = (PROMPTS / "shared_context" / "scope" / "feature_length.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("SCOPE = FULL-FEATURE", feature)
        self.assertIn("SCOPE = FEATURE-LENGTH", feature)

    def test_old_flat_homes_are_not_live(self) -> None:
        for name in RETIRED_LIVE:
            self.assertFalse(
                (PROMPTS / name).exists(),
                msg=f"{name}/ must not remain the live home",
            )
        # notes/ may remain as a leftover design wiki. The runner must not
        # read it: there is no notes_dir on config or PromptSet.
        self.assertFalse(hasattr(default_prompts(), "notes_dir"))
        self.assertFalse(hasattr(load_config(), "notes_dir"))


class LoaderReadsTheNewTreeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.prompts = default_prompts()
        self.policy = resolve_policy("balanced", "full-feature")

    def test_paths_point_at_the_locked_tree(self) -> None:
        self.assertEqual(
            self.prompts.role_path("cast_agent"),
            PROMPTS / "agents" / "cast_agent" / "1_role.md",
        )
        self.assertEqual(
            self.prompts.emit_path("cast_agent"),
            PROMPTS / "agents" / "cast_agent" / "2_emit.md",
        )
        self.assertEqual(
            self.prompts.thinking_path("cast_agent"),
            PROMPTS / "agents" / "cast_agent" / "3_thinking.md",
        )
        self.assertEqual(
            self.prompts.freedom_path(self.policy),
            PROMPTS / "shared_context" / "creative_freedom" / "balanced.md",
        )
        self.assertEqual(
            self.prompts.overlay_path("cast_agent", self.policy),
            PROMPTS / "shared_context" / "scope" / "feature_length.md",
        )

    def test_config_helpers_point_at_the_new_paths(self) -> None:
        cfg = load_config()
        self.assertEqual(cfg.agents_dir, PROMPTS / "agents")
        self.assertEqual(cfg.shared_context_dir, PROMPTS / "shared_context")
        self.assertTrue((cfg.agents_dir / "cast_agent" / "1_role.md").is_file())

    def test_a_run_loads_cast_agent_from_the_new_paths(self) -> None:
        role = (PROMPTS / "agents" / "cast_agent" / "1_role.md").read_text(encoding="utf-8")
        thinking = (PROMPTS / "agents" / "cast_agent" / "3_thinking.md").read_text(
            encoding="utf-8"
        )
        emit = (PROMPTS / "agents" / "cast_agent" / "2_emit.md").read_text(encoding="utf-8")
        overlay = (PROMPTS / "shared_context" / "scope" / "feature_length.md").read_text(
            encoding="utf-8"
        )
        freedom = (PROMPTS / "shared_context" / "creative_freedom" / "balanced.md").read_text(
            encoding="utf-8"
        )

        segment7 = self.prompts.role_prompt("cast_agent", self.policy)
        opening = next(line for line in role.splitlines() if line.strip() and not line.startswith("#"))
        self.assertIn(opening, segment7)
        self.assertIn("What you are reading", segment7)
        self.assertIn("What you emit", segment7)
        self.assertLess(segment7.index(opening), segment7.index("What you are reading"))
        self.assertLess(segment7.index("What you are reading"), segment7.index("What you emit"))
        self.assertLess(
            segment7.index("What you emit"),
            segment7.index(freedom.strip().splitlines()[0]),
        )
        self.assertTrue(segment7.rstrip().endswith("What you write is what the graph holds."))
        self.assertNotIn("```json", segment7)
        self.assertIn(thinking.strip().splitlines()[0], segment7)
        self.assertIn("SCOPE = FEATURE-LENGTH", overlay)
        self.assertNotIn("SCOPE = FEATURE-LENGTH", segment7)
        self.assertNotIn("SCOPE = FULL-FEATURE", segment7)

        example = self.prompts.example_document("cast_agent")
        self.assertIsNotNone(example)
        document = json.loads(example or "")
        self.assertIn("nodes", document)
        mandate = self.prompts.output_mandate("cast_agent")
        self.assertIn(example or "", mandate)
        self.assertIn("## A worked answer — `cast_agent`", emit)

    def test_a_run_loads_chrono_agent_with_both_packs(self) -> None:
        overlay = (PROMPTS / "shared_context" / "scope" / "feature_length.md").read_text(
            encoding="utf-8"
        )
        freedom = (PROMPTS / "shared_context" / "creative_freedom" / "balanced.md").read_text(
            encoding="utf-8"
        )
        segment7 = self.prompts.role_prompt("chrono_agent", self.policy)
        opening = next(
            line
            for line in (PROMPTS / "agents" / "chrono_agent" / "1_role.md")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip() and not line.startswith("#")
        )
        self.assertIn(opening, segment7)
        self.assertLess(segment7.index(opening), segment7.index("SCOPE = FULL-FEATURE"))
        self.assertLess(
            segment7.index("SCOPE = FULL-FEATURE"),
            segment7.index(freedom.strip().splitlines()[0]),
        )
        self.assertIn("SCOPE = FEATURE-LENGTH", overlay)
        self.assertIn("SCOPE = FEATURE-LENGTH", segment7)
        self.assertTrue(segment7.rstrip().endswith("What you write is what the graph holds."))

    def test_feature_length_and_full_feature_share_one_pack(self) -> None:
        feature = resolve_policy("balanced", "feature-length")
        self.assertEqual(
            self.prompts.overlay_path("cast_agent", self.policy),
            self.prompts.overlay_path("cast_agent", feature),
        )
        self.assertEqual(
            self.prompts.overlay_path("cast_agent", feature).name,
            "feature_length.md",
        )

    def test_a_missing_1_role_names_the_new_path(self) -> None:
        with self.assertRaises(MissingRolePrompt) as caught:
            self.prompts.role_prompt("no_such_agent", self.policy)
        message = str(caught.exception)
        self.assertIn("agents/no_such_agent/1_role.md", message.replace("\\", "/"))


if __name__ == "__main__":
    unittest.main()
