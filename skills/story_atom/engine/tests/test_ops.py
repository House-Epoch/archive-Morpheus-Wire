"""Interactive ops wizard — collect plan and wave raw logs. No network."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from storyatom.ops import (
    WAVE_LOGS_DIR,
    WAVE_LOGS_INDEX,
    collect_plan,
    write_wave_raw_logs,
)
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject


class CollectPlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.source = self.tmp / "blue_door.txt"
        self.source.write_text("Ren kept the harbour ledger.\n", encoding="utf-8")

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_non_interactive_production_plan(self) -> None:
        plan = collect_plan(
            mode="production",
            source=self.source,
            name="BlueDoor",
            scope="short-film",
            freedom="balanced",
            frame_budget=40,
            non_interactive=True,
        )
        self.assertEqual(plan.mode, "production")
        self.assertEqual(plan.source, self.source.resolve())
        self.assertEqual(plan.name, "BlueDoor")
        self.assertEqual(plan.scope, "short-film")
        self.assertEqual(plan.freedom, "balanced")
        self.assertEqual(plan.frame_budget, 40)

    def test_non_interactive_test_mode(self) -> None:
        plan = collect_plan(
            mode="test",
            source=self.source,
            scope="comic",
            freedom="strict",
            frame_budget=0,
            non_interactive=True,
        )
        self.assertEqual(plan.mode, "test")
        self.assertEqual(plan.scope, "comic")
        self.assertEqual(plan.frame_budget, 0)
        # name defaults from file stem when omitted
        self.assertEqual(plan.name, "blue_door")

    def test_missing_source_raises_non_interactive(self) -> None:
        with self.assertRaises(ValueError):
            collect_plan(
                mode="production",
                source=self.tmp / "nope.txt",
                scope="short-film",
                freedom="balanced",
                frame_budget=10,
                non_interactive=True,
            )

    def test_interactive_scripted_stdin(self) -> None:
        script = io.StringIO(
            "\n".join(
                [
                    str(self.source),
                    "MyPiece",
                    "3",  # short-film
                    "2",  # balanced
                    "24",
                    "y",
                    "",
                ]
            )
        )
        out = io.StringIO()
        plan = collect_plan(
            mode="production",
            stdin=script,
            stdout=out,
            non_interactive=False,
        )
        self.assertEqual(plan.name, "MyPiece")
        self.assertEqual(plan.scope, "short-film")
        self.assertEqual(plan.freedom, "balanced")
        self.assertEqual(plan.frame_budget, 24)


class WaveRawLogsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.project = SandboxProject.create(self.tmp, "log-demo")

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_copies_every_output_json(self) -> None:
        wave1 = self.project.resolve(f"{P.AGENTS_DIR}/wave_1/synopsis_agent")
        wave1.mkdir(parents=True)
        payload = {"nodes": [{"cid": "syn_0001"}], "has_more": False}
        (wave1 / "main.output.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )
        wave35 = self.project.resolve(
            f"{P.AGENTS_DIR}/wave_3.5/arc_agent"
        )
        wave35.mkdir(parents=True)
        (wave35 / "cast_ren.output.json").write_text(
            json.dumps({"nodes": [], "patches": [{"cid": "arc_ren"}]}),
            encoding="utf-8",
        )

        root = write_wave_raw_logs(self.project)
        self.assertEqual(root, self.project.resolve(WAVE_LOGS_DIR))
        self.assertTrue(
            (root / "wave_1" / "synopsis_agent" / "main.output.json").is_file()
        )
        self.assertTrue(
            (root / "wave_3.5" / "arc_agent" / "cast_ren.output.json").is_file()
        )
        index = self.project.resolve(WAVE_LOGS_INDEX).read_text(encoding="utf-8")
        self.assertIn("wave_1/synopsis_agent/main.output.json", index)
        self.assertIn("1 nodes", index)
        self.assertIn("Total raw outputs: 2", index)


if __name__ == "__main__":
    unittest.main()
