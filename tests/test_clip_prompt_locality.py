"""Regression coverage for clip-local provider-facing video prompts.

The structured ``video_prompt_plan`` is container-wide; opener prompt prose is
not. A scene-wide string copied onto every opener must fail before generation
packages can become provider-ready.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.package.video_prompt import validate_agent_clip_plan
from storyatom.store.db import Store


class ClipPromptLocalityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "locality")
        self.addCleanup(self.store.close)
        self.frames = [f"frame_scene_0001_{index:04d}" for index in range(1, 6)]
        self._seed()

    def _seed(self) -> None:
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
            run="r", fields={"events": ["chr_0001", "chr_0002", "chr_0003"]},
        )
        dialogue = [
            ("dlg_0001", "cast_alice", "Alice owns clip one."),
            ("dlg_0002", "cast_bob", "Bob owns clip two."),
        ]
        for cid, speaker, line in dialogue:
            self.store.write_node(
                cid=cid, type="dlg", wave="2.5", authored_by="dialogue_agent",
                run="r", fields={"speaker": speaker, "line": line},
            )
        for index, frame_id in enumerate(self.frames, start=1):
            fields = {
                "container_id": "scene_0001",
                "delivery_order": index,
                "evt_id": f"chr_{min(index, 3):04d}",
            }
            if index == 1:
                fields["dialogue"] = ["dlg_0001"]
            elif index == 3:
                fields["dialogue"] = ["dlg_0002"]
            self.store.write_node(
                cid=frame_id, type="frame", wave="6", authored_by="frame_agent",
                run="r", fields=fields,
            )
            self.store.write_node(
                cid=f"video_{frame_id}", type="video", wave="8",
                authored_by="package_agent", run="r", fields={},
            )

    def _plan(self) -> dict:
        return {
            "format": "storyatom.clip_plan.v1",
            "clip_count": 3,
            "clips": [
                {
                    "sequence": 1,
                    "clip_id": "clip_scene_0001_0001",
                    "container_id": "scene_0001",
                    "frame_ids": self.frames[:2],
                    "represented_chr": ["chr_0001"],
                    "duration_s": 5,
                    "timeline": [
                        {"kind": "dialogue", "start": 0.5, "end": 2.5,
                         "frame_ids": [self.frames[0]], "dialogue_id": "dlg_0001",
                         "speaker": "cast_alice", "text": "Alice owns clip one."},
                        {"kind": "frame_transition", "start": 2.5, "end": 5.0,
                         "frame_ids": self.frames[:2]},
                    ],
                    "extension": None,
                    "tail_visible_cast": [], "voices": [], "active_arc": [],
                    "manifested_presence": [],
                },
                {
                    "sequence": 2,
                    "clip_id": "clip_scene_0001_0002",
                    "container_id": "scene_0001",
                    "frame_ids": self.frames[2:4],
                    "represented_chr": ["chr_0002"],
                    "duration_s": 5,
                    "timeline": [
                        {"kind": "dialogue", "start": 0.5, "end": 2.5,
                         "frame_ids": [self.frames[2]], "dialogue_id": "dlg_0002",
                         "speaker": "cast_bob", "text": "Bob owns clip two."},
                        {"kind": "frame_transition", "start": 2.5, "end": 5.0,
                         "frame_ids": self.frames[2:4]},
                    ],
                    "extension": None,
                    "tail_visible_cast": [], "voices": [], "active_arc": [],
                    "manifested_presence": [],
                },
                {
                    "sequence": 3,
                    "clip_id": "clip_scene_0001_0003",
                    "container_id": "scene_0001",
                    "frame_ids": [self.frames[4]],
                    "represented_chr": ["chr_0003"],
                    "duration_s": 3,
                    "timeline": [
                        {"kind": "frame_hold", "start": 0.0, "end": 3.0,
                         "frame_ids": [self.frames[4]]},
                    ],
                    "extension": None,
                    "tail_visible_cast": [], "voices": [], "active_arc": [],
                    "manifested_presence": [],
                },
            ],
        }

    def _write_openers(self, prompts: list[str]) -> None:
        plan = self._plan()
        openers = [self.frames[0], self.frames[2], self.frames[4]]
        for frame_id, prompt in zip(openers, prompts):
            node = self.store.node(f"video_{frame_id}")
            assert node is not None
            self.store.write_node(
                cid=node.cid, type=node.type, wave="9",
                authored_by="video_prompt_agent", run="r",
                fields={
                    "video_prompt": prompt,
                    "video_extension_prompts": [],
                    "video_prompt_plan": plan,
                },
            )

    def test_three_clip_container_accepts_clip_local_prompts(self) -> None:
        self._write_openers([
            "clip one. Alice owns clip one. Hold then move to frame two.",
            "clip two. Bob owns clip two. Hold then move to frame four.",
            "clip three. Silent hold on the final authored frame.",
        ])
        findings = validate_agent_clip_plan(self.store, "scene_0001")
        locality = {item.kind for item in findings if item.kind.startswith("clip_prompt_")}
        self.assertEqual(locality, set())

    def test_scene_wide_prompt_copied_to_every_opener_is_rejected(self) -> None:
        scene_wide = (
            "Scene performance. Alice owns clip one. Then Bob owns clip two. "
            "Finally hold the silent ending."
        )
        self._write_openers([scene_wide, scene_wide, scene_wide])
        findings = validate_agent_clip_plan(self.store, "scene_0001")
        leaks = [item for item in findings if item.kind == "clip_prompt_dialogue_leak"]
        self.assertGreaterEqual(len(leaks), 3)
        self.assertTrue(any(item.where == "clip_scene_0001_0003" for item in leaks))

    def test_opener_must_include_its_own_timeline_dialogue(self) -> None:
        self._write_openers([
            "clip one motion with no spoken line",
            "clip two. Bob owns clip two.",
            "clip three silent hold",
        ])
        findings = validate_agent_clip_plan(self.store, "scene_0001")
        missing = [item for item in findings if item.kind == "clip_prompt_dialogue_missing"]
        self.assertTrue(any(item.where == "clip_scene_0001_0001" for item in missing))


if __name__ == "__main__":
    unittest.main()
