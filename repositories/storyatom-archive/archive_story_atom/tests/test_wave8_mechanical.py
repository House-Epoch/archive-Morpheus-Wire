"""Wave 8 is deterministic packaging, never an LLM call."""
from __future__ import annotations

import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.waves.runner import WaveRunner


class NeverCalledPool:
    config = SimpleNamespace(max_concurrency=1, gate_waves=())

    def for_agent(self, spec):
        return self.for_model(spec.model)

    def for_model(self, _model: str):
        raise AssertionError("Wave 8 must never request an LLM client")


class WaveEightMechanicalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-wave8-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = Store(self.tmp / "store.db", "wave8")
        self.addCleanup(self.store.close)
        self.policy = resolve_policy(
            "balanced", "short-film", project="wave8", run="run1"
        )

    def test_wave_eight_assembles_media_leaves_without_model_call(self) -> None:
        frame_id = "frame_scene_0001_0001"
        self.store.write_node(
            cid=frame_id,
            type="frame",
            wave="6",
            authored_by="frame_agent",
            run="run1",
            scope="short-film",
            fields={
                "container_id": "scene_0001",
                "delivery_order": 1,
                "evt_id": "evt_0001",
                "composition": "One approved still.",
                "subjects": [],
                "dialogue": [],
            },
        )
        runner = WaveRunner(
            store=self.store,
            grid=SimpleNamespace(rows=[], assets=[]),
            policy=self.policy,
            client_pool=NeverCalledPool(),
            prompts=None,
            sandbox=self.tmp,
            gate_waves=(),
        )

        report = asyncio.run(runner.run_wave("8"))

        self.assertEqual(report.agents, [])
        self.assertEqual(report.problems, [])
        for prefix in ("media_", "image_", "sound_", "video_"):
            self.assertIsNotNone(
                self.store.node(f"{prefix}{frame_id}", scope="short-film"),
                f"missing {prefix}{frame_id}",
            )


if __name__ == "__main__":
    unittest.main()
