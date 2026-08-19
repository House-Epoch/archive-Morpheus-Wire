"""Intake/emit regressions for the layered Video v2 agent chain."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from storyatom.agents.runner import _rendered_video_context, _write_patches, call_agent
from storyatom.context.assembly import Payload
from storyatom.llm.client import LlmResult
from storyatom.package.video_contract import video_agent_intake_problems
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


class _NeverCalledClient:
    def __init__(self) -> None:
        self.calls = 0

    async def chat_json(self, *_args, **_kwargs):  # pragma: no cover - guard only
        self.calls += 1
        raise AssertionError("video preflight failure must not reach the provider")


class _CapturingClient:
    def __init__(self, response: dict) -> None:
        self.response = response
        self.images = "unset"
        self.calls = 0

    async def chat_json(self, _system, _user, **kwargs):
        self.calls += 1
        self.images = kwargs.get("images")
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
                cid=f"video_{frame_id}", type="video", wave="8", authored_by="package_agent", run="r",
                fields={},
            )

    def _payload(self) -> Payload:
        return Payload(system="system", user="user", segments=[], prefix_hash="hash", images=[])

    def _clip_plan(self) -> dict:
        return {
            "format": "storyatom.video_clip_plan.v2",
            "container_id": "scene_0001",
            "clip_count": 1,
            "clips": [{
                "clip_id": "clip_scene_0001_0001",
                "sequence": 1,
                "frames": [
                    {"frame_id": self.frames[0], "role": "opening_anchor", "order": 1},
                    {"frame_id": self.frames[1], "role": "terminal_anchor", "order": 2},
                ],
                "references": {
                    "required": [
                        {"reference_id": self.frames[0], "role": "opening_anchor", "required": True},
                        {"reference_id": self.frames[1], "role": "terminal_anchor", "required": True},
                    ],
                    "optional": [],
                },
                "event_ids": ["evt_0001", "evt_0002"],
                "movement_ids": [],
                "primary_duration_s": 6,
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

    def _motion_plan(self) -> dict:
        return {
            "format": "storyatom.video_motion_plan.v2",
            "container_id": "scene_0001",
            "clips": [{
                "clip_id": "clip_scene_0001_0001",
                "primary": {"direction": "Hold, then travel to the terminal anchor.", "timeline": []},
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

    def test_acting_never_calls_provider_without_clip_planner_emit(self) -> None:
        client = _NeverCalledClient()
        result = asyncio.run(call_agent(
            spec=AGENTS["video_acting_agent"], payload=self._payload(), client=client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertFalse(result.parsed)
        self.assertEqual(result.usage["input_tokens"], 0)
        self.assertEqual(result.usage["finish_reason"], "preflight_blocked")
        self.assertTrue(any("video_clip_plan_v2 is missing" in item for item in result.problems))
        self.assertEqual(client.calls, 0)

    def test_motion_never_calls_provider_until_acting_emit_exists(self) -> None:
        opener = f"video_{self.frames[0]}"
        self.store.patch_field(opener, "video_clip_plan_v2", self._clip_plan(), author="clip_planner_agent", run="r")
        client = _NeverCalledClient()
        result = asyncio.run(call_agent(
            spec=AGENTS["video_motion_agent"], payload=self._payload(), client=client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertTrue(any("video_acting_plan_v2 is missing" in item for item in result.problems))
        self.assertEqual(client.calls, 0)

    def test_redundant_planner_event_hints_do_not_block_acting(self) -> None:
        opener = f"video_{self.frames[0]}"
        plan = self._clip_plan()
        plan["clips"][0]["event_ids"] = ["evt_0001"]
        self.store.patch_field(
            opener, "video_clip_plan_v2", plan,
            author="clip_planner_agent", run="r",
        )
        problems = video_agent_intake_problems(
            self.store, "video_acting_agent", "scene_0001"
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

    def test_rendered_anchors_match_canonical_ids_order_and_planner_roles(self) -> None:
        opener = f"video_{self.frames[0]}"
        self.store.patch_field(opener, "video_clip_plan_v2", self._clip_plan(), author="clip_planner_agent", run="r")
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
        self.assertEqual([path for path, _mime in parts], [first, second])
        self.assertIn(f"frame `{self.frames[0]}`, role `opening_anchor`", text)
        self.assertIn(f"frame `{self.frames[1]}`, role `terminal_anchor`", text)
        self.assertIn("frame_scene_9999_0001", text)
        self.assertIn("ignored", text)

    def test_only_planner_and_motion_receive_rendered_pixels(self) -> None:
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

        acting_client = _CapturingClient({
            "patches": [{"cid": opener, "field": "video_acting_plan_v2", "value": self._acting_plan()}],
            "has_more": False,
        })
        acting = asyncio.run(call_agent(
            spec=AGENTS["video_acting_agent"], payload=self._payload(), client=acting_client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertFalse(acting.problems)
        self.assertIsNone(acting_client.images)

        motion_client = _CapturingClient({
            "patches": [{"cid": opener, "field": "video_motion_plan_v2", "value": self._motion_plan()}],
            "has_more": False,
        })
        motion = asyncio.run(call_agent(
            spec=AGENTS["video_motion_agent"], payload=self._payload(), client=motion_client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertFalse(motion.problems)
        self.assertEqual([path for path, _mime in motion_client.images], [first, second])

    def test_predecessor_container_mismatch_blocks_paid_call(self) -> None:
        opener = f"video_{self.frames[0]}"
        wrong = self._clip_plan()
        wrong["container_id"] = "scene_0002"
        self.store.patch_field(opener, "video_clip_plan_v2", wrong, author="clip_planner_agent", run="r")
        client = _NeverCalledClient()
        result = asyncio.run(call_agent(
            spec=AGENTS["video_acting_agent"], payload=self._payload(), client=client,
            store=self.store, run="r", subject="scene_0001",
        ))
        self.assertTrue(any("belongs to scene_0002" in item for item in result.problems))
        self.assertEqual(client.calls, 0)


if __name__ == "__main__":
    unittest.main()
