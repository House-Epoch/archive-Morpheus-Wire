"""Motion must not spend a call on an incomplete Acting ledger."""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from storyatom.agents.runner import call_agent
from storyatom.context.assembly import Payload
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


class _NeverCalledClient:
    def __init__(self) -> None:
        self.calls = 0

    async def chat_json(self, *_args, **_kwargs):  # pragma: no cover - guard only
        self.calls += 1
        raise AssertionError("invalid Acting intake must block before provider spend")


def test_motion_preflight_rejects_acting_that_omits_canonical_dialogue() -> None:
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
                fields={"speaker": "cast_lyra", "line": "Come with me."},
            )
            store.write_node(
                cid=frame, type="frame", wave="6", authored_by="frame_agent", run="r",
                fields={
                    "container_id": scene,
                    "delivery_order": 1,
                    "dialogue": ["dlg_0001"],
                },
            )
            store.write_node(
                cid=opener, type="video", wave="8", authored_by="package_agent", run="r",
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
            client = _NeverCalledClient()
            payload = Payload(system="system", user="user", segments=[], prefix_hash="hash", images=[])
            result = asyncio.run(call_agent(
                spec=AGENTS["video_motion_agent"], payload=payload, client=client,
                store=store, run="r", subject=scene,
            ))
            assert result.parsed is False
            assert result.usage["finish_reason"] == "preflight_blocked"
            assert result.usage["input_tokens"] == 0
            assert any("dlg_0001 is missing from the Acting ownership ledger" in problem for problem in result.problems)
            assert client.calls == 0
        finally:
            store.close()
