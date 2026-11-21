"""Motion still receives a packed payload when Acting's ledger is incomplete."""
from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from storyatom.agents.runner import call_agent
from storyatom.context.assembly import Payload
from storyatom.llm.client import LlmResult
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS
from storyatom.package.speech_tags import assemble_speech_tags
from storyatom.package.video_contract import video_agent_intake_problems


class _CapturingClient:
    def __init__(self) -> None:
        self.calls = 0
        self.user = ""

    async def chat_json(self, _system, _user, **_kwargs):
        self.calls += 1
        self.user = _user
        return LlmResult(
            content=json.dumps({"patches": [], "has_more": False}),
            model="grok-test",
            finish_reason="stop",
            input_tokens=1,
            output_tokens=1,
            provider="xai",
            usage_raw={},
        )


def test_motion_is_called_when_acting_omits_canonical_dialogue() -> None:
    with tempfile.TemporaryDirectory() as temp:
        store = Store(Path(temp) / "store.sqlite", "video-v2-preflight")
        try:
            scene = "scene_0001"
            frame = "frame_scene_0001_0001"
            opener = f"video_{frame}"
            store.write_node(
                cid=scene, type="scene", wave="4", authored_by="scene_agent", run="r",
                fields={"number": 1, "dialogue": ["dlg_0001"]},
            )
            store.write_node(
                cid="cast_lyra", type="cast", wave="2", authored_by="cast_agent", run="r",
                fields={},
            )
            store.write_node(
                cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent", run="r",
                fields={"speaker": "cast_lyra", "line": "Come with me.", "mode": "spoken"},
            )
            assemble_speech_tags(store)
            store.write_node(
                cid=frame, type="frame", wave="6", authored_by="frame_agent", run="r",
                fields={
                    "container_id": scene,
                    "delivery_order": 1,
                    "dialogue": ["dlg_0001"],
                },
            )
            store.write_node(
                cid=opener, type="video", wave="8", authored_by="assemble", run="r",
                fields={
                    "video_clip_plan_v2": {
                        "format": "storyatom.video_clip_plan.v2",
                        "container_id": scene,
                        "clip_count": 1,
                        "clips": [{
                            "clip_id": "clip_scene_0001_0001",
                            "sequence": 1,
                            "frames": [{"frame_id": frame, "role": "opening_anchor", "order": 1}],
                            "references": {
                                "required": [{
                                    "reference_id": frame,
                                    "role": "opening_anchor",
                                    "required": True,
                                }],
                                "optional": [],
                            },
                            "primary_duration_s": 5,
                            "extension_budget_s": 0,
                        }],
                    },
                    "video_acting_plan_v2": {
                        "format": "storyatom.video_acting_plan.v2",
                        "container_id": scene,
                        "dialogue_ownership": [],
                        "findings": [],
                    },
                },
            )
            client = _CapturingClient()
            payload = Payload(system="system", user="user", segments=[], prefix_hash="hash", images=[])
            result = asyncio.run(call_agent(
                spec=AGENTS["video_performance_agent"], payload=payload, client=client,
                store=store, run="r", subject=scene,
            ))
            assert client.calls == 1
            assert "VIDEO V2 CONTAINER CONTEXT" in client.user
            assert "spk_dlg_0001_0001" in client.user
            assert result.usage.get("finish_reason") != "preflight_blocked"
        finally:
            store.close()


def test_motion_preflight_uses_authored_spoken_projection() -> None:
    """Narration stays stored and dlgx.rewords replaces, rather than doubles, dlg."""
    with tempfile.TemporaryDirectory() as temp:
        store = Store(Path(temp) / "store.sqlite", "video-v2-dialogue-projection")
        try:
            scene = "scene_0001"
            frame = "frame_scene_0001_0001"
            opener = f"video_{frame}"
            store.write_node(
                cid=scene, type="scene", wave="4", authored_by="scene_agent", run="r",
                fields={"number": 1},
            )
            store.write_node(
                cid="dlg_narration", type="dlg", wave="2.5", authored_by="dialogue_agent", run="r",
                fields={"speaker": None, "line": "Outside the room, night fell.", "mode": "narration"},
            )
            store.write_node(
                cid="dlg_source", type="dlg", wave="2.5", authored_by="dialogue_agent", run="r",
                fields={"speaker": "cast_a", "line": "The source words.", "mode": "quoted"},
            )
            store.write_node(
                cid="dlgx_reword", type="dlgx", wave="3.2", authored_by="dlgx_agent", run="r",
                fields={
                    "speaker": "cast_a",
                    "text": "The authored delivery.",
                    "mode": "spoken",
                    "rewords": "dlg_source",
                },
            )
            store.write_node(
                cid=frame, type="frame", wave="6", authored_by="frame_agent", run="r",
                fields={
                    "container_id": scene,
                    "delivery_order": 1,
                    "dialogue": ["dlg_narration", "dlg_source", "dlgx_reword"],
                },
            )
            assemble_speech_tags(store)
            store.write_node(
                cid=opener, type="video", wave="8", authored_by="assemble", run="r",
                fields={
                    "video_clip_plan_v2": {
                        "format": "storyatom.video_clip_plan.v2",
                        "container_id": scene,
                        "clip_count": 1,
                        "clips": [{
                            "clip_id": "clip_scene_0001_0001",
                            "sequence": 1,
                            "frames": [{"frame_id": frame, "role": "opening_anchor", "order": 1}],
                            "references": {"required": [], "optional": []},
                            "primary_duration_s": 5,
                            "extension_budget_s": 0,
                        }],
                    },
                    "video_acting_plan_v2": {
                        "format": "storyatom.video_acting_plan.v2",
                        "container_id": scene,
                        "dialogue_ownership": [{
                            "dialogue_id": "dlgx_reword",
                            "clip_id": "clip_scene_0001_0001",
                            "segment": "primary",
                            "speaker_id": "cast_a",
                            "start_s": 1.0,
                            "end_s": 3.0,
                            "delivery": "deliberately",
                        }],
                        "findings": [],
                    },
                },
            )

            problems = video_agent_intake_problems(
                store, "video_motion_agent", scene
            )
            assert not any("dlg_narration" in problem for problem in problems)
            assert not any("dlg_source" in problem for problem in problems)
            assert not any("dlgx_reword" in problem for problem in problems)
        finally:
            store.close()
