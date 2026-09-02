"""Intake/emit regressions for the layered Video v2 agent chain."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from storyatom.agents.runner import (
    _rendered_video_context,
    _video_graph_context,
    _write_patches,
    call_agent,
)
from storyatom.context.assembly import Payload
from storyatom.llm.client import LlmResult
from storyatom.package.speech_tags import assemble_speech_tags
from storyatom.package.video_contract import VIDEO_LAYER_REQUIRES, video_agent_intake_problems
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


class _CapturingClient:
    def __init__(self, response: dict) -> None:
        self.response = response
        self.images = "unset"
        self.user = ""
        self.calls = 0

    async def chat_json(self, _system, _user, **kwargs):
        self.calls += 1
        self.images = kwargs.get("images")
        self.user = _user
        return LlmResult(
            content=json.dumps(self.response),
            model="grok-test",
            finish_reason="stop",
            input_tokens=1,
            output_tokens=1,
            provider="xai",
            usage_raw={},
        )


class VideoV2IntakeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = Store(self.root / "store.sqlite", "video-v2-intake")
        self.addCleanup(self.store.close)
        self.frames = ("frame_scene_0001_0001", "frame_scene_0001_0002")
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent", run="r",
            fields={"delivery_order": 1},
        )
        for index, frame_id in enumerate(self.frames, start=1):
            self.store.write_node(
                cid=frame_id, type="frame", wave="6", authored_by="frame_agent", run="r",
                fields={
                    "container_id": "scene_0001",
                    "delivery_order": index,
                    "evt_id": f"evt_{index:04d}",
                },
            )
            self.store.write_node(
                cid=f"video_{frame_id}", type="video", wave="8", authored_by="assemble", run="r",
                fields={},
            )

    def _payload(self) -> Payload:
        return Payload(system="system", user="user", segments=[], prefix_hash="hash", images=[])

    def _clip_plan(self) -> dict:
        return {
            "format": "storyatom.video_clip_plan.v2",
            "container_id": "scene_0001",
            "clip_count": 2,
            "clips": [{
                "clip_id": "clip_scene_0001_0001",
                "sequence": 1,
                "frames": [
                    {"frame_id": self.frames[0], "role": "opening_anchor", "order": 1},
                ],
                "references": {
                    "required": [
                        {"reference_id": self.frames[0], "role": "opening_anchor", "required": True},
                    ],
                    "optional": [],
                },
                "event_ids": ["evt_0001"],
                "movement_ids": [],
                "primary_duration_s": 6,
                "extension_budget_s": 0,
            }, {
                "clip_id": "clip_scene_0001_0002",
                "sequence": 2,
                "frames": [
                    {"frame_id": self.frames[1], "role": "opening_anchor", "order": 1},
                ],
                "references": {
                    "required": [
                        {"reference_id": self.frames[1], "role": "opening_anchor", "required": True},
                    ],
                    "optional": [],
                },
                "event_ids": ["evt_0002"],
                "movement_ids": [],
                "primary_duration_s": 2,
                "extension_budget_s": 0,
            }],
        }

    def _acting_plan(self) -> dict:
        return {
            "format": "storyatom.video_acting_plan.v2",
            "container_id": "scene_0001",
            "dialogue_ownership": [],
            "findings": [],
        }

    def _seed_reworded_dialogue(self) -> None:
        self.store.write_node(
            cid="cast_mei",
            type="cast",
            wave="2",
            authored_by="cast_agent",
            run="r",
            fields={
                "name": "Mei",
                "pitch": "mid-high",
                "timbre": "bright",
                "tone": "warm",
                "delivery": "direct",
            },
        )
        self.store.write_node(
            cid="dlg_source",
            type="dialogue",
            wave="3",
            authored_by="dialogue_agent",
            run="r",
            fields={
                "speaker": "cast_mei",
                "text": "Source line.",
                "mode": "spoken",
                "tone": "tense",
                "delivery": "low, controlled",
            },
        )
        self.store.write_node(
            cid="dlgx_scene_0001_0001",
            type="dialogue",
            wave="3.2",
            authored_by="dlgx_agent",
            run="r",
            fields={
                "speaker": "cast_mei",
                "text": "Production line.",
                "mode": "spoken",
                "rewords": "dlg_source",
                "delivery": "quiet, deliberate",
            },
        )
        frame = self.store.node(self.frames[0])
        assert frame is not None
        fields = dict(frame.fields or {})
        fields["dialogue"] = ["dlg_source", "dlgx_scene_0001_0001"]
        self.store.write_node(
            cid=frame.cid,
            type=frame.type,
            wave="6",
            authored_by="frame_agent",
            run="r",
            fields=fields,
        )

    def _motion_plan(self) -> dict:
        return {
            "format": "storyatom.video_motion_plan.v2",
            "container_id": "scene_0001",
            "clips": [{
                "clip_id": "clip_scene_0001_0001",
                "primary": {"direction": "0.00–6.00s Hold on the opening mark, then settle into the tail state.", "timeline": []},
                "extension": None,
            }, {
                "clip_id": "clip_scene_0001_0002",
                "primary": {"direction": "0.00–2.00s Land the second frame as its own quick beat.", "timeline": []},
                "extension": None,
            }],
        }

    def _write_manifest(self) -> tuple[Path, Path]:
        first = self.root / "first.png"
        first.write_bytes(b"first")
        second = self.root / "second.png"
        second.write_bytes(b"second")
        manifest = self.root / "video_context" / "rendered_frames.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({
            "format": "morpheus.storyatom_video_context.v1",
            "scope": "",
            "frames": [
                {"container_id": "scene_0001", "frame_id": self.frames[0], "order": 1, "artifact_path": str(first), "mime": "image/png"},
                {"container_id": "scene_0001", "frame_id": self.frames[1], "order": 2, "artifact_path": str(second), "mime": "image/png"},
            ],
        }), encoding="utf-8")
        return first, second

    def test_clip_planner_intake_uses_scene_frames_without_wave8_video_leaf(self) -> None:
        self.store.write_node(
            cid="scene_0002", type="scene", wave="4", authored_by="scene_agent", run="r",
            fields={"delivery_order": 2},
        )
        frame_id = "frame_scene_0002_0001"
        self.store.write_node(
            cid=frame_id, type="frame", wave="6", authored_by="frame_agent", run="r",
            fields={
                "container_id": "scene_0002",
                "delivery_order": 1,
                "evt_id": "evt_0009",
            },
        )
        self.assertIsNone(self.store.node(f"video_{frame_id}"))
        packed = _video_graph_context(
            self.store, "scene_0002", None, "user", "clip_planner_agent"
        )
        mailbox = self.store.node(f"video_{frame_id}")
        self.assertIsNotNone(mailbox)
        self.assertEqual((mailbox.fields or {}).get("picture"), frame_id)
        self.assertIn(frame_id, packed)

    def test_performance_is_called_without_clip_planner_emit(self) -> None:
        opener = f"video_{self.frames[0]}"
        client = _CapturingClient({
            "patches": [
                {"cid": opener, "field": "video_acting_plan_v2", "value": self._acting_plan()},
                {"cid": opener, "field": "video_motion_plan_v2", "value": self._motion_plan()},
            ],
            "has_more": False,
        })
        result = asyncio.run(call_agent(
            spec=AGENTS["video_performance_agent"], payload=self._payload(), client=client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertEqual(client.calls, 1)
        self.assertIn("VIDEO V2 CONTAINER CONTEXT", client.user)
        self.assertIn(self.frames[0], client.user)
        self.assertNotEqual(result.usage.get("finish_reason"), "preflight_blocked")

    def test_performance_receives_closed_effective_dialogue_and_budget_ledger(self) -> None:
        self._seed_reworded_dialogue()
        assemble_speech_tags(self.store)
        opener = f"video_{self.frames[0]}"
        self.store.patch_field(
            opener,
            "video_clip_plan_v2",
            self._clip_plan(),
            author="clip_planner_agent",
            run="r",
        )
        acting = self._acting_plan()
        acting["dialogue_ownership"] = [{
            "dialogue_id": "dlgx_scene_0001_0001",
            "clip_id": "clip_scene_0001_0001",
            "segment": "primary",
            "speaker_id": "cast_mei",
            "start_s": 0.5,
            "end_s": 2.0,
            "delivery": "quietly",
        }]
        client = _CapturingClient({
            "patches": [
                {"cid": opener, "field": "video_acting_plan_v2", "value": acting},
                {"cid": opener, "field": "video_motion_plan_v2", "value": self._motion_plan()},
            ],
            "has_more": False,
        })

        result = asyncio.run(call_agent(
            spec=AGENTS["video_performance_agent"],
            payload=self._payload(),
            client=client,
            store=self.store,
            run="r",
            subject="scene_0001",
        ))

        self.assertTrue(result.parsed)
        ledger = client.user.split(
            "# FINAL VIDEO V2 EXECUTION LEDGER", 1
        )[-1]
        self.assertIn('"dialogue_id": "dlgx_scene_0001_0001"', ledger)
        self.assertIn('"speaker_name": "Mei"', ledger)
        self.assertIn('"delivery": "quiet, deliberate"', ledger)
        self.assertIn('"pitch": "mid-high"', ledger)
        self.assertNotIn('"dialogue_id": "dlg_source"', ledger)
        self.assertIn('"primary_duration_s": 6', ledger)
        self.assertIn("ids must equal effective_dialogue ids exactly once", ledger)
        ledger_lines = ledger.splitlines()
        clip_budgets = json.loads(
            ledger_lines[ledger_lines.index("clip_budgets:") + 1]
        )
        self.assertEqual(
            [
                frame["frame_id"]
                for clip in clip_budgets
                for frame in clip["frames"]
            ],
            list(self.frames),
        )

    def test_invalid_acting_field_refuses_the_whole_performance_emit(self) -> None:
        """A fault in either owned field refuses the whole merged emit.

        The performance agent patches `video_acting_plan_v2` and
        `video_motion_plan_v2` together on the same opener. Even though the
        motion half here is well-formed, an invalid acting half must fail the
        batch atomically: zero writes, not a half-stored layer.
        """
        self._seed_reworded_dialogue()
        assemble_speech_tags(self.store)
        opener = f"video_{self.frames[0]}"
        self.store.patch_field(
            opener,
            "video_clip_plan_v2",
            self._clip_plan(),
            author="clip_planner_agent",
            run="r",
        )
        acting = self._acting_plan()
        acting["dialogue_ownership"] = [
            {
                "dialogue_id": "dlg_source",
                "clip_id": "clip_scene_0001_0001",
                "segment": "primary",
                "speaker_id": "cast_mei",
                "start_s": 0.5,
                "end_s": 2.0,
                "delivery": "duplicated source",
            },
            {
                "dialogue_id": "dlgx_scene_0001_0001",
                "clip_id": "clip_scene_0001_0001",
                "segment": "primary",
                "speaker_id": "cast_mei",
                "start_s": 5.0,
                "end_s": 8.0,
                "delivery": "outside the six-second budget",
            },
        ]
        client = _CapturingClient({
            "patches": [
                {"cid": opener, "field": "video_acting_plan_v2", "value": acting},
                {"cid": opener, "field": "video_motion_plan_v2", "value": self._motion_plan()},
            ],
            "has_more": False,
        })

        result = asyncio.run(call_agent(
            spec=AGENTS["video_performance_agent"],
            payload=self._payload(),
            client=client,
            store=self.store,
            run="r",
            subject="scene_0001",
        ))

        self.assertFalse(result.parsed)
        self.assertEqual(result.patch_writes, [])
        self.assertTrue(any("not an effective speech tag" in item for item in result.problems))
        self.assertFalse(any("timing does not fit" in item for item in result.problems))
        stored = self.store.node(opener)
        assert stored is not None
        self.assertNotIn("video_acting_plan_v2", stored.fields or {})
        self.assertNotIn("video_motion_plan_v2", stored.fields or {})

    def test_overlong_dialogue_timing_does_not_refuse_the_acting_emit(self) -> None:
        self._seed_reworded_dialogue()
        assemble_speech_tags(self.store)
        opener = f"video_{self.frames[0]}"
        self.store.patch_field(
            opener,
            "video_clip_plan_v2",
            self._clip_plan(),
            author="clip_planner_agent",
            run="r",
        )
        acting = self._acting_plan()
        acting["dialogue_ownership"] = [
            {
                "dialogue_id": "dlgx_scene_0001_0001",
                "clip_id": "clip_scene_0001_0001",
                "segment": "primary",
                "speaker_id": "cast_mei",
                "start_s": 0.5,
                "end_s": 8.0,
                "delivery": "outside the six-second guide",
            },
        ]
        motion = self._motion_plan()
        client = _CapturingClient({
            "patches": [
                {"cid": opener, "field": "video_acting_plan_v2", "value": acting},
                {"cid": opener, "field": "video_motion_plan_v2", "value": motion},
            ],
            "has_more": False,
        })

        result = asyncio.run(call_agent(
            spec=AGENTS["video_performance_agent"],
            payload=self._payload(),
            client=client,
            store=self.store,
            run="r",
            subject="scene_0001",
        ))

        self.assertTrue(result.parsed)
        self.assertEqual(result.problems, [])
        stored = self.store.node(opener)
        assert stored is not None
        self.assertEqual(
            (stored.fields or {}).get("video_acting_plan_v2"),
            acting,
        )
        self.assertEqual(
            (stored.fields or {}).get("video_motion_plan_v2"),
            motion,
        )

    def test_performance_agent_requires_only_the_clip_plan(self) -> None:
        """Merged wave 10 has no predecessor performance emit to depend on.

        Previously this test showed Motion could be called without a
        preceding Acting emit (they were two separate calls at waves 10/11).
        Now one call authors both fields, so that ordering no longer exists;
        what remains true is that the only hard intake requirement is the
        wave-9 clip plan.
        """
        self.assertEqual(
            VIDEO_LAYER_REQUIRES["video_performance_agent"], ("video_clip_plan_v2",)
        )
        opener = f"video_{self.frames[0]}"
        self.store.patch_field(opener, "video_clip_plan_v2", self._clip_plan(), author="clip_planner_agent", run="r")
        client = _CapturingClient({
            "patches": [
                {"cid": opener, "field": "video_acting_plan_v2", "value": self._acting_plan()},
                {"cid": opener, "field": "video_motion_plan_v2", "value": self._motion_plan()},
            ],
            "has_more": False,
        })
        result = asyncio.run(call_agent(
            spec=AGENTS["video_performance_agent"], payload=self._payload(), client=client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertEqual(client.calls, 1)
        self.assertIn("VIDEO V2 CONTAINER CONTEXT", client.user)
        self.assertIn("video_clip_plan_v2", client.user)
        self.assertNotEqual(result.usage.get("finish_reason"), "preflight_blocked")

    def test_redundant_planner_event_hints_do_not_block_acting(self) -> None:
        opener = f"video_{self.frames[0]}"
        plan = self._clip_plan()
        plan["clips"][0]["event_ids"] = ["evt_0001"]
        self.store.patch_field(
            opener, "video_clip_plan_v2", plan,
            author="clip_planner_agent", run="r",
        )
        problems = video_agent_intake_problems(
            self.store, "video_performance_agent", "scene_0001"
        )
        self.assertFalse(any("event_ids" in item for item in problems))

    def test_emit_with_wrong_format_is_refused_before_storage(self) -> None:
        problems: list[str] = []
        opener = f"video_{self.frames[0]}"
        written = _write_patches(
            AGENTS["clip_planner_agent"],
            {"patches": [{
                "cid": opener,
                "field": "video_clip_plan_v2",
                "value": {"format": "wrong", "container_id": "scene_0001", "clips": []},
            }]},
            store=self.store,
            run="r",
            scope=None,
            problems=problems,
            subject="scene_0001",
        )
        self.assertEqual(written, [])
        self.assertTrue(any("format 'wrong'" in item for item in problems))
        node = self.store.node(opener)
        assert node is not None
        self.assertNotIn("video_clip_plan_v2", node.fields or {})

    def test_duplicate_layer_emit_writes_nothing(self) -> None:
        problems: list[str] = []
        opener = f"video_{self.frames[0]}"
        plan = self._clip_plan()
        written = _write_patches(
            AGENTS["clip_planner_agent"],
            {"patches": [
                {"cid": opener, "field": "video_clip_plan_v2", "value": plan},
                {"cid": opener, "field": "video_clip_plan_v2", "value": plan},
            ]},
            store=self.store,
            run="r",
            scope=None,
            problems=problems,
            subject="scene_0001",
        )
        self.assertEqual(written, [])
        self.assertTrue(any("expected exactly one video_clip_plan_v2 patch" in item for item in problems))
        node = self.store.node(opener)
        assert node is not None
        self.assertNotIn("video_clip_plan_v2", node.fields or {})

    def test_rendered_anchors_follow_planner_frame_order_and_roles(self) -> None:
        opener = f"video_{self.frames[0]}"
        plan = self._clip_plan()
        plan["clips"][0]["frames"] = [
            {"frame_id": self.frames[0], "role": "terminal_anchor", "order": 2},
            {"frame_id": self.frames[1], "role": "opening_anchor", "order": 1},
        ]
        self.store.patch_field(
            opener, "video_clip_plan_v2", plan,
            author="clip_planner_agent", run="r",
        )
        first = self.root / "first.png"
        first.write_bytes(b"first")
        second = self.root / "second.png"
        second.write_bytes(b"second")
        extra = self.root / "extra.png"
        extra.write_bytes(b"extra")
        manifest = self.root / "video_context" / "rendered_frames.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({
            "format": "morpheus.storyatom_video_context.v1",
            "scope": "",
            "frames": [
                {"container_id": "scene_0001", "frame_id": self.frames[1], "order": 99, "artifact_path": str(second), "mime": "image/png"},
                {"container_id": "scene_9999", "frame_id": "frame_scene_9999_0001", "order": 1, "artifact_path": str(extra), "mime": "image/png"},
                {"container_id": "scene_0001", "frame_id": self.frames[0], "order": 42, "artifact_path": str(first), "mime": "image/png"},
            ],
        }), encoding="utf-8")

        text, parts = _rendered_video_context(self.store, "scene_0001", None, "base")
        self.assertEqual([path for path, _mime in parts], [second, first])
        self.assertIn(f"frame `{self.frames[1]}`, role `opening_anchor`", text)
        self.assertIn(f"frame `{self.frames[0]}`, role `terminal_anchor`", text)
        self.assertLess(
            text.index(f"frame `{self.frames[1]}`"),
            text.index(f"frame `{self.frames[0]}`"),
        )
        graph_text = _video_graph_context(
            self.store, "scene_0001", None, "base", "video_performance_agent"
        )
        self.assertIn("complete, clip-planner ordered", graph_text)
        self.assertLess(
            graph_text.index(f"## PICTURE 1: {self.frames[1]}"),
            graph_text.index(f"## PICTURE 2: {self.frames[0]}"),
        )
        self.assertIn("frame_scene_9999_0001", text)
        self.assertIn("ignored", text)

    def test_all_video_agents_receive_rendered_storyboard_pixels(self) -> None:
        first, second = self._write_manifest()
        opener = f"video_{self.frames[0]}"

        planner_client = _CapturingClient({
            "patches": [{"cid": opener, "field": "video_clip_plan_v2", "value": self._clip_plan()}],
            "has_more": False,
        })
        planner = asyncio.run(call_agent(
            spec=AGENTS["clip_planner_agent"], payload=self._payload(), client=planner_client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertFalse(planner.problems)
        self.assertEqual([path for path, _mime in planner_client.images], [first, second])

        performance_client = _CapturingClient({
            "patches": [
                {"cid": opener, "field": "video_acting_plan_v2", "value": self._acting_plan()},
                {"cid": opener, "field": "video_motion_plan_v2", "value": self._motion_plan()},
            ],
            "has_more": False,
        })
        performance = asyncio.run(call_agent(
            spec=AGENTS["video_performance_agent"], payload=self._payload(), client=performance_client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertFalse(performance.problems)
        self.assertEqual([path for path, _mime in performance_client.images], [first, second])

    def test_performance_receives_numbered_scene_grid_when_published(self) -> None:
        first, second = self._write_manifest()
        grid = self.root / "video_context" / "scene_0001_grid.jpg"
        grid.write_bytes(b"grid")
        manifest = self.root / "video_context" / "rendered_frames.json"
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        payload["grids"] = [{
            "container_id": "scene_0001",
            "artifact_path": str(grid),
            "mime": "image/jpeg",
            "cells": [
                {"n": 1, "frame_id": self.frames[0]},
                {"n": 2, "frame_id": self.frames[1]},
            ],
        }]
        manifest.write_text(json.dumps(payload), encoding="utf-8")
        opener = f"video_{self.frames[0]}"
        self.store.patch_field(
            opener, "video_clip_plan_v2", self._clip_plan(),
            author="clip_planner_agent", run="r",
        )
        performance_client = _CapturingClient({
            "patches": [
                {"cid": opener, "field": "video_acting_plan_v2", "value": self._acting_plan()},
                {"cid": opener, "field": "video_motion_plan_v2", "value": self._motion_plan()},
            ],
            "has_more": False,
        })
        performance = asyncio.run(call_agent(
            spec=AGENTS["video_performance_agent"], payload=self._payload(), client=performance_client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertFalse(performance.problems)
        self.assertEqual([path for path, _mime in performance_client.images], [grid])
        self.assertIn("STORYBOARD PDF PAGE", performance_client.user)
        self.assertIn(f"cell 1: frame `{self.frames[0]}`", performance_client.user)
        self.assertEqual(first.is_file() and second.is_file(), True)

    def test_predecessor_container_mismatch_still_calls_performance(self) -> None:
        opener = f"video_{self.frames[0]}"
        wrong = self._clip_plan()
        wrong["container_id"] = "scene_0002"
        self.store.patch_field(opener, "video_clip_plan_v2", wrong, author="clip_planner_agent", run="r")
        client = _CapturingClient({
            "patches": [
                {"cid": opener, "field": "video_acting_plan_v2", "value": self._acting_plan()},
                {"cid": opener, "field": "video_motion_plan_v2", "value": self._motion_plan()},
            ],
            "has_more": False,
        })
        result = asyncio.run(call_agent(
            spec=AGENTS["video_performance_agent"], payload=self._payload(), client=client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertEqual(client.calls, 1)
        self.assertIn("VIDEO V2 CONTAINER CONTEXT", client.user)
        self.assertIn("scene_0002", client.user)
        self.assertNotEqual(result.usage.get("finish_reason"), "preflight_blocked")


if __name__ == "__main__":
    unittest.main()
