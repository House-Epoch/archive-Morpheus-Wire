"""Prompt order is a price, and this is the test that keeps it paid correctly.

Providers bill on a matching prefix, so any per-call byte that lands ahead of a
stable block makes that block uncacheable for the rest of the run. The failure is
invisible — every prompt still contains everything it should, every agent still
reads what it read before, and the invoice quietly doubles. So the ordering is
asserted rather than commented: two calls of one role are captured and their
common prefix is required to still contain the blocks that never change.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.agents.base import AgentBase  # noqa: E402
from storyatom.config import Config  # noqa: E402
from storyatom.llm.xai_client import LlmResult  # noqa: E402
from storyatom.sandbox.project import SandboxProject  # noqa: E402


def _config(root: Path) -> Config:
    return Config(
        xai_api_key="xai-key",
        xai_base_url="https://api.x.ai/v1",
        xai_model="grok-4.3",
        xai_service_tier="standard",
        deepseek_api="ds-key",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_model="deepseek-v4-flash",
        host="127.0.0.1",
        port=8787,
        sandbox_root=root,
        creative_freedom="balanced",
        scope="full-feature",
        max_concurrency=1,
        max_upload_mb=25,
        prompts_dir=ROOT / "agent_prompts",
        workspace_root=ROOT,
    )


def _ok(text: str = '{"ok": true}') -> LlmResult:
    return LlmResult(
        content=text,
        model="grok-4.3",
        finish_reason="stop",
        input_tokens=1,
        output_tokens=1,
        provider="xai",
    )


def common_prefix(a: str, b: str) -> str:
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return a[:n]


class PromptOrderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.project = SandboxProject.create(root, "order", scope="full-feature")
        self.agent = AgentBase(_config(root), self.project)
        self.sent: list[tuple[str, str]] = []

        async def capture(system, user, **_kw):
            self.sent.append((system, user))
            return _ok()

        self.agent.xai.chat_json = capture
        self.agent.deepseek.chat_json = capture

    def tearDown(self) -> None:
        self._tmp.cleanup()

    async def _call(self, *, directive: str, call_context: str = "", grid: str = "SHARED GRID"):
        return await self.agent.run_json(
            role="FRAME:x",
            provider="deepseek",
            role_prompt_file="frame_agent.md",
            source_grid=grid,
            context_block="SHARED CONTEXT",
            call_context=call_context,
            max_tokens=64,
            schema_example="frames_response_example.json",
            extra_role_prompt=directive,
        )

    async def test_the_system_message_is_identical_across_calls_of_a_role(self):
        # The whole finding in one assertion. `extra_role_prompt` used to be
        # spliced into the system message, so two events of one beat produced two
        # different system messages and the cache broke before the user message
        # had started.
        await self._call(directive="You must set event_id=evt_001.")
        await self._call(directive="You must set event_id=evt_002.")
        self.assertEqual(self.sent[0][0], self.sent[1][0])

    async def test_the_schema_example_stays_inside_the_cached_prefix(self):
        await self._call(directive="event_id=evt_001")
        await self._call(directive="event_id=evt_002")
        shared = common_prefix(
            self.sent[0][0] + "\n" + self.sent[0][1],
            self.sent[1][0] + "\n" + self.sent[1][1],
        )
        self.assertIn("SCHEMA EXAMPLE", shared)
        self.assertIn("shot_description", shared)

    async def test_the_source_grid_and_shared_context_stay_inside_it_too(self):
        await self._call(directive="event_id=evt_001")
        await self._call(directive="event_id=evt_002")
        shared = common_prefix(
            self.sent[0][0] + "\n" + self.sent[0][1],
            self.sent[1][0] + "\n" + self.sent[1][1],
        )
        self.assertIn("SHARED GRID", shared)
        self.assertIn("SHARED CONTEXT", shared)

    async def test_the_per_call_directive_falls_outside_it(self):
        await self._call(directive="event_id=evt_001")
        await self._call(directive="event_id=evt_002")
        shared = common_prefix(
            self.sent[0][0] + "\n" + self.sent[0][1],
            self.sent[1][0] + "\n" + self.sent[1][1],
        )
        self.assertNotIn("evt_001", shared)
        self.assertNotIn("evt_002", shared)

    async def test_call_context_sits_behind_shared_context_and_ahead_of_the_directive(self):
        # Stability order: shared graph context, then this call's slice, then the
        # instruction. Getting these two crossed would put the event's own target
        # in front of the beat's ancestors and undo the split.
        await self._call(directive="DIRECTIVE-TOKEN", call_context="CALL-TOKEN")
        user = self.sent[0][1]
        self.assertLess(user.index("SHARED CONTEXT"), user.index("CALL-TOKEN"))
        self.assertLess(user.index("CALL-TOKEN"), user.index("DIRECTIVE-TOKEN"))

    async def test_the_directive_still_reaches_the_agent_and_is_marked_binding(self):
        # Moving text out of the system message is only safe if it keeps its
        # authority. The contract names CALL DIRECTIVE as binding and the output
        # instruction repeats it.
        await self._call(directive="You must set event_id=evt_001.")
        system, user = self.sent[0]
        self.assertIn("You must set event_id=evt_001.", user)
        self.assertIn("## CALL DIRECTIVE (binding)", user)
        self.assertIn("CALL DIRECTIVE is part of your instructions", user)
        self.assertIn("CALL DIRECTIVE", system)  # declared in context_contract.md

    async def test_a_whole_grid_leads_the_user_message(self):
        # World, story, scenes, cut and pages read the same grid every call, so
        # it belongs in front where the prefix can reach it.
        await self._call(directive="d", grid="WHOLE GRID")
        self.assertTrue(self.sent[0][1].startswith("## SOURCE GRID\nWHOLE GRID"))

    async def test_a_per_call_slice_moves_behind_the_shared_context(self):
        # Enrich, beats and frames resolve a coordinate slice per call. Leading
        # with it diverges on the first line of the user message and strands
        # every stable block behind it, however carefully the rest is ordered —
        # which is exactly what a benchmark of the frames wave showed.
        await self.agent.run_json(
            role="FRAME:x",
            provider="deepseek",
            role_prompt_file="frame_agent.md",
            source_grid="EXCERPT FOR evt_001",
            source_is_call_scoped=True,
            context_block="SHARED CONTEXT",
            max_tokens=64,
            extra_role_prompt="d",
        )
        user = self.sent[0][1]
        self.assertTrue(user.startswith("## GRAPH / AGENT CONTEXT"))
        self.assertLess(user.index("SHARED CONTEXT"), user.index("EXCERPT FOR evt_001"))

    async def test_a_per_call_slice_leaves_the_shared_context_cacheable(self):
        for eid in ("evt_001", "evt_002"):
            await self.agent.run_json(
                role=f"FRAME:{eid}",
                provider="deepseek",
                role_prompt_file="frame_agent.md",
                source_grid=f"EXCERPT FOR {eid}",
                source_is_call_scoped=True,
                context_block="SHARED CONTEXT",
                max_tokens=64,
                schema_example="frames_response_example.json",
                extra_role_prompt=f"event_id={eid}",
            )
        shared = common_prefix(
            self.sent[0][0] + "\n" + self.sent[0][1],
            self.sent[1][0] + "\n" + self.sent[1][1],
        )
        self.assertIn("SCHEMA EXAMPLE", shared)
        self.assertIn("SHARED CONTEXT", shared)
        self.assertNotIn("evt_001", shared)

    async def test_empty_optional_blocks_emit_no_header(self):
        # An empty call_context or directive must not leave a bare header behind:
        # a header with nothing under it is a byte that differs for no reason.
        await self._call(directive="", call_context="")
        user = self.sent[0][1]
        self.assertNotIn("## THIS CALL", user)
        self.assertNotIn("## CALL DIRECTIVE", user)


class RepairPrefixTests(unittest.IsolatedAsyncioTestCase):
    """A repair is a re-ask, not a different job."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.project = SandboxProject.create(root, "repair", scope="full-feature")
        self.agent = AgentBase(_config(root), self.project)
        self.sent: list[tuple[str, str]] = []
        self._n = 0

        async def capture(system, user, **_kw):
            self.sent.append((system, user))
            self._n += 1
            return _ok("not json at all" if self._n == 1 else '{"ok": true}')

        self.agent.xai.chat_json = capture
        self.agent.deepseek.chat_json = capture

    def tearDown(self) -> None:
        self._tmp.cleanup()

    async def test_the_repair_reuses_the_failed_call_s_system_message(self):
        # A fresh `repair_system` string was a guaranteed cache miss on top of a
        # call that had already failed, and it briefed the repair without the
        # output mandate, the id discipline or the pointer contract.
        out = await self.agent.run_json(
            role="FRAME:x",
            provider="xai",
            role_prompt_file="frame_agent.md",
            source_grid="G",
            max_tokens=64,
            extra_role_prompt="event_id=evt_001",
        )
        self.assertEqual(out, {"ok": True})
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.sent[0][0], self.sent[1][0])
        self.assertIn("## REPAIR", self.sent[1][1])
        self.assertIn("not json at all", self.sent[1][1])

    async def test_the_repair_points_at_the_schema_block_it_already_holds(self):
        # The hint is a *file name*. Rendered as a bare "Shape contract:
        # frames_response_example.json." it named an attachment the model had no
        # way to open, on the one call where it is already confused. The system
        # message it is re-sent with carries the whole example, so the hint
        # points there instead of implying something missing.
        await self.agent.run_json(
            role="FRAME:x",
            provider="xai",
            role_prompt_file="frame_agent.md",
            source_grid="G",
            max_tokens=64,
            schema_example="frames_response_example.json",
            extra_role_prompt="event_id=evt_001",
        )
        self.assertEqual(len(self.sent), 2, "no repair was sent — there is nothing to assert on")
        system, repair_user = self.sent[1]
        self.assertIn("SCHEMA EXAMPLE (frames_response_example.json)", system)
        self.assertIn("already given in your system message", repair_user)
        self.assertNotIn("Shape contract: frames_response_example.json.", repair_user)


class FramesResponseShapeTests(unittest.TestCase):
    """The frames agent authors four keys; the pipeline owns the rest."""

    def _load(self, name: str) -> dict:
        return json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))

    def test_the_response_example_omits_every_pipeline_authored_field(self):
        response = self._load("frames_response_example.json")
        for field in (
            "event_id",
            "parent_beat_id",
            "parent_scene_id",
            "id",
            "atmosphere",
            "camera_facing_direction",
            "edges",
            "assigned_by_beat",
            "dialogue_block",
            "description_edges",
            "entities_visible",
            "props_visible",
            "time_of_day",
        ):
            self.assertNotIn(field, response, f"{field} is authored by the pipeline")

    def test_it_keeps_exactly_what_the_model_must_author(self):
        response = self._load("frames_response_example.json")
        self.assertEqual(
            sorted(k for k in response if not k.startswith("_")),
            ["camera", "shot_description", "visible"],
        )
        self.assertIn("facing_direction", response["camera"])
        self.assertIn("cast_age_state", response["visible"])
        self.assertIn("prop_state", response["visible"])

    def test_no_position_is_demonstrated_at_all(self):
        # Blocking belongs to the beat, and the frames directive forbids
        # authoring position whenever staging exists — which beat_agent.md makes
        # mandatory. Demonstrating it taught the ordinary case to write what
        # apply_staging_to_visible then overwrites. The fallback branch of the
        # directive spells the shape out in prose for the one call that needs it.
        response = self._load("frames_response_example.json")
        for entry in response["visible"]["cast_age_state"]:
            self.assertNotIn("position", entry)
        self.assertNotIn("ground_depth", json.dumps(response["visible"]))

    def test_normalize_frame_still_backfills_the_depth_alias(self):
        # The fallback case: no staging, so the agent authors position.depth and
        # nothing supplies ground_depth. Consumers must still see both.
        from storyatom.graph.normalize import normalize_frame

        out = normalize_frame(
            {
                "shot_description": "x",
                "camera": {"facing_direction": "north"},
                "visible": {
                    "cast_age_state": [
                        {
                            "cast_id": "cast_1",
                            "age_id": "age_1",
                            "state_id": "state_1",
                            "position": {"depth": "foreground", "facing": "north"},
                        }
                    ]
                },
            },
            parent_scene_id="scene_001",
            parent_beat_id="beat_scene_001_001",
            event_id_str="evt_beat_scene_001_001_001",
            remarks=[],
        )
        position = out["visible"]["cast_age_state"][0]["position"]
        self.assertEqual(position["ground_depth"], "foreground")
        self.assertEqual(position["depth"], "foreground")

    def test_camera_sublocation_view_is_not_demonstrated(self):
        # The pipeline mirrors it from the resolved facing direction.
        self.assertNotIn("sublocation_view", self._load("frames_response_example.json")["camera"])

    def test_it_is_materially_smaller_than_the_graph_shape(self):
        graph = (ROOT / "schemas" / "frames_graph_example.json").read_text(encoding="utf-8")
        response = (ROOT / "schemas" / "frames_response_example.json").read_text(encoding="utf-8")
        self.assertLess(len(response), len(graph) * 0.6)

    def test_normalize_frame_rebuilds_the_mirrors_the_response_drops(self):
        # The response carries `visible` only. Everything the graph consumers
        # read must still be there afterwards, or this trade is not free.
        from storyatom.graph.normalize import normalize_frame

        response = self._load("frames_response_example.json")
        response.pop("_comment", None)
        remarks: list = []
        out = normalize_frame(
            response,
            parent_scene_id="scene_001",
            parent_beat_id="beat_scene_001_001",
            event_id_str="evt_beat_scene_001_001_001",
            remarks=remarks,
        )
        self.assertEqual(out["event_id"], "evt_beat_scene_001_001_001")
        self.assertEqual(out["parent_beat_id"], "beat_scene_001_001")
        self.assertEqual(out["parent_scene_id"], "scene_001")
        self.assertTrue(out["id"])
        self.assertEqual(len(out["entities_visible"]), 2)
        self.assertEqual(len(out["props_visible"]), 2)
        # Canonical handle, not a number: the examples teach the id form the
        # naming contract requires, because a model shown a shape returns it.
        self.assertEqual(out["visible"]["cast_age_state"][0]["cast_id"], "cast_lila")


if __name__ == "__main__":
    unittest.main()
