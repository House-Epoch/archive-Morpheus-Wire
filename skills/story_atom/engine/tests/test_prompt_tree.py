"""The live prompt home is the locked tree, and the runner reads it.

Success is a load, not folders sitting unused. Segment 7 order is unchanged when
packs are seated: role blob, then scope (chrono / dlgx / scene only), then
creative freedom (waves 1-4), then standing.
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
        freedom = (PROMPTS / "shared_context" / "creative_freedom" / "balanced.md").read_text(
            encoding="utf-8"
        )

        segment7 = self.prompts.role_prompt("cast_agent", self.policy)
        opening = next(line for line in role.splitlines() if line.strip() and not line.startswith("#"))
        self.assertIn(opening, segment7)
        self.assertIn("What you are reading", segment7)
        self.assertNotIn("What you emit", segment7)
        self.assertLess(segment7.index(opening), segment7.index("What you are reading"))
        # cast is wave 2: freedom seats, scope does not. Emit is segment 8.
        self.assertIn(freedom.strip().splitlines()[0], segment7)
        self.assertNotIn("SCOPE = FULL-FEATURE", segment7)
        self.assertLess(
            segment7.index("What you are reading"),
            segment7.index(freedom.strip().splitlines()[0]),
        )
        self.assertTrue(segment7.rstrip().endswith("What you write is what the graph holds."))
        self.assertNotIn("```json", segment7)
        self.assertIn(thinking.strip().splitlines()[0], segment7)
        self.assertIn(role.strip().splitlines()[0], segment7)

        example = self.prompts.example_document("cast_agent")
        self.assertIsNotNone(example)
        document = json.loads(example or "")
        self.assertIn("nodes", document)
        mandate = self.prompts.output_mandate("cast_agent")
        self.assertIn("What you emit", mandate)
        self.assertIn(example or "", mandate)
        self.assertIn("## A worked answer — `cast_agent`", emit)
        self.assertIn(emit.strip(), mandate)

    def test_scope_seats_only_on_chrono_dlgx_and_scene(self) -> None:
        overlay = (PROMPTS / "shared_context" / "scope" / "feature_length.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("SCOPE = FEATURE-LENGTH", overlay)
        for agent in ("chrono_agent", "dlgx_agent", "scene_agent"):
            with self.subTest(agent=agent):
                text = self.prompts.role_prompt(agent, self.policy)
                self.assertIn("SCOPE = FULL-FEATURE", text)
        for agent in ("cast_agent", "frame_agent", "cuts_agent", "page_agent"):
            with self.subTest(agent=agent):
                text = self.prompts.role_prompt(agent, self.policy)
                self.assertNotIn("SCOPE = FULL-FEATURE", text)

    def test_freedom_seats_on_waves_one_through_four_only(self) -> None:
        freedom_line = (
            (PROMPTS / "shared_context" / "creative_freedom" / "balanced.md")
            .read_text(encoding="utf-8")
            .strip()
            .splitlines()[0]
        )
        for agent in (
            "cast_agent",
            "chrono_agent",
            "dlgx_agent",
            "movement_action_agent",
            "scene_agent",
        ):
            with self.subTest(agent=agent):
                self.assertIn(freedom_line, self.prompts.role_prompt(agent, self.policy))
        for agent in ("frame_agent", "blocking_agent", "video_motion_agent"):
            with self.subTest(agent=agent):
                self.assertNotIn(freedom_line, self.prompts.role_prompt(agent, self.policy))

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

    def test_video_agents_refuse_on_screen_text(self) -> None:
        """Motion, acting, and clip-plan prose must not become burned-in type.

        A video model reads agent direction literally. Timestamps, dlg_ IDs,
        and bearing keys that belong in the package as scheduling leaked into
        rendered clips when nothing told the agents those marks stay off
        camera. The clause lives in thinking, which is the reasoning seat;
        role files carry a one-line reminder.
        """
        for agent in (
            "clip_planner_agent",
            "video_acting_agent",
            "video_motion_agent",
        ):
            with self.subTest(agent=agent):
                thinking = (
                    (PROMPTS / "agents" / agent / "3_thinking.md")
                    .read_text(encoding="utf-8")
                )
                role = (
                    (PROMPTS / "agents" / agent / "1_role.md")
                    .read_text(encoding="utf-8")
                )
                self.assertIn("Nothing you author is on-screen text", thinking)
                self.assertIn("timestamp", thinking.lower())
                self.assertIn("on-screen text", role)
                if agent == "video_motion_agent":
                    self.assertIn("numbered scene grid", thinking)
                    self.assertIn("primary_duration_s", role)

    def test_clip_planner_authors_cast_and_location_plates(self) -> None:
        """Clips that only ship the composed still lose identity. The planner
        must put bound cast_state and location_reference plates on the clip.
        """
        thinking = (
            (PROMPTS / "agents" / "clip_planner_agent" / "3_thinking.md")
            .read_text(encoding="utf-8")
        )
        role = (
            (PROMPTS / "agents" / "clip_planner_agent" / "1_role.md")
            .read_text(encoding="utf-8")
        )
        emit = (
            (PROMPTS / "agents" / "clip_planner_agent" / "2_emit.md")
            .read_text(encoding="utf-8")
        )
        self.assertIn("cast_state", thinking)
        self.assertIn("location_reference", thinking)
        self.assertIn("references.required", role)
        self.assertIn('"role": "cast_state"', emit)
        self.assertIn('"role": "location_reference"', emit)


if __name__ == "__main__":
    unittest.main()
