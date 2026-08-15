"""Clip ownership validation without a deterministic Video planner."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.package.clip import (
    Clip,
    ClipExtension,
    TimelineEntry,
    validate_partition,
    validate_plan,
)
from storyatom.package.video_prompt import (
    agent_clip_plan,
    attach_container_clip_prompts,
    clip_for_frame,
    validate_agent_clip_plan,
)
from storyatom.store.db import Store


FRAMES = ["frame_scene_0001_0001", "frame_scene_0001_0002"]


def kinds(findings) -> set[str]:
    return {f.kind for f in findings}


class StructuralClipValidationTests(unittest.TestCase):
    def test_one_clip_may_own_multiple_consecutive_frames(self) -> None:
        clip = Clip("clip_0001", tuple(FRAMES), 6)
        self.assertEqual(validate_partition([clip], FRAMES), [])

    def test_runtime_reports_but_does_not_repair_partition_errors(self) -> None:
        clips = [
            Clip("clip_a", (FRAMES[0],), 4),
            Clip("clip_b", tuple(FRAMES), 4),
        ]
        before = [c.frame_ids for c in clips]
        found = validate_partition(clips, FRAMES)
        self.assertIn("frame_owned_twice", kinds(found))
        self.assertEqual([c.frame_ids for c in clips], before)

    def test_primary_and_extension_windows_are_only_validated(self) -> None:
        good = Clip(
            "clip_0001",
            tuple(FRAMES),
            8,
            extension=ClipExtension(required=True, duration_s=12),
        )
        self.assertNotIn("duration_out_of_range", kinds(validate_plan([good], FRAMES)))

        bad = Clip("clip_bad", tuple(FRAMES), 11)
        self.assertIn("duration_out_of_range", kinds(validate_plan([bad], FRAMES)))

    def test_tail_visibility_is_a_subset_check_only(self) -> None:
        clip = Clip(
            "clip_0001",
            tuple(FRAMES),
            8,
            tail_visible_cast=("cast_lyra",),
            extension=ClipExtension(
                required=True,
                duration_s=6,
                required_visible_cast=("cast_lyra", "cast_lyron"),
            ),
        )
        found = validate_plan([clip], FRAMES)
        self.assertIn("extension_cast_not_in_tail", kinds(found))
        self.assertEqual(clip.tail_visible_cast, ("cast_lyra",))


class AgentAuthoredPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "harbour")
        self.addCleanup(self.store.close)
        self._seed_graph()

    def _seed_graph(self) -> None:
        s = self.store
        s.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
            run="r", fields={"events": ["chr_0001", "chr_0002"]},
        )
        s.write_node(
            cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent",
            run="r", fields={"speaker": "cast_lyra", "line": "First line."},
        )
        s.write_node(
            cid="dlg_0002", type="dlg", wave="2.5", authored_by="dialogue_agent",
            run="r", fields={"speaker": "cast_lyron", "line": "Second line."},
        )
        for index, (frame_id, dlg_id) in enumerate(zip(FRAMES, ("dlg_0001", "dlg_0002")), start=1):
            s.write_node(
                cid=frame_id,
                type="frame",
                wave="6",
                authored_by="frame_agent",
                run="r",
                fields={
                    "container_id": "scene_0001",
                    "delivery_order": index,
                    "evt_id": f"chr_{index:04d}",
                    "dialogue": [dlg_id],
                },
            )
            s.write_node(
                cid=f"video_{frame_id}",
                type="video",
                wave="8",
                authored_by="package_agent",
                run="r",
                fields={},
            )

    def _authored_plan(self) -> dict:
        return {
            "format": "storyatom.clip_plan.v1",
            "clip_count": 1,
            "clips": [
                {
                    "sequence": 1,
                    "clip_id": "clip_scene_0001_0001",
                    "container_id": "scene_0001",
                    "frame_ids": list(FRAMES),
                    "represented_chr": ["chr_0001", "chr_0002"],
                    "duration_s": 6,
                    "timeline": [
                        {
                            "kind": "dialogue",
                            "start": 0.5,
                            "end": 2.0,
                            "frame_ids": [FRAMES[0]],
                            "dialogue_id": "dlg_0001",
                            "speaker": "cast_lyra",
                            "text": "First line.",
                        },
                        {
                            "kind": "frame_transition",
                            "start": 2.0,
                            "end": 3.0,
                            "frame_ids": [FRAMES[0], FRAMES[1]],
                        },
                        {
                            "kind": "dialogue",
                            "start": 3.0,
                            "end": 5.0,
                            "frame_ids": [FRAMES[1]],
                            "dialogue_id": "dlg_0002",
                            "speaker": "cast_lyron",
                            "text": "Second line.",
                        },
                    ],
                    "extension": None,
                    "tail_visible_cast": ["cast_lyron"],
                    "voices": [],
                    "active_arc": [],
                    "manifested_presence": [],
                }
            ],
        }

    def _write_agent_plan(self, *, second_prompt: bool = False) -> None:
        opener = self.store.node(f"video_{FRAMES[0]}")
        assert opener is not None
        fields = dict(opener.fields or {})
        fields.update({
            "video_prompt": "agent-authored primary prompt",
            "video_extension_prompts": [],
            "video_prompt_plan": self._authored_plan(),
        })
        self.store.write_node(
            cid=opener.cid, type=opener.type, wave="9",
            authored_by="video_prompt_agent", run="r", fields=fields,
        )
        if second_prompt:
            covered = self.store.node(f"video_{FRAMES[1]}")
            assert covered is not None
            fields2 = dict(covered.fields or {})
            fields2["video_prompt"] = "wrong second generation"
            self.store.write_node(
                cid=covered.cid, type=covered.type, wave="9",
                authored_by="video_prompt_agent", run="r", fields=fields2,
            )

    def test_missing_agent_plan_is_reported_instead_of_synthesized(self) -> None:
        found = validate_agent_clip_plan(self.store, "scene_0001")
        self.assertIn("clip_plan_missing", kinds(found))
        self.assertIsNone(clip_for_frame(self.store, "scene_0001", FRAMES[0]))

    def test_agent_authored_multiframe_plan_validates(self) -> None:
        self._write_agent_plan()
        found = validate_agent_clip_plan(self.store, "scene_0001")
        self.assertEqual(found, [])
        clip = clip_for_frame(self.store, "scene_0001", FRAMES[1])
        self.assertIsNotNone(clip)
        assert clip is not None
        self.assertEqual(clip.frame_ids, tuple(FRAMES))

    def test_dialogue_from_every_owned_frame_is_part_of_validation(self) -> None:
        plan = self._authored_plan()
        plan["clips"][0]["timeline"] = plan["clips"][0]["timeline"][:2]
        opener = self.store.node(f"video_{FRAMES[0]}")
        assert opener is not None
        self.store.write_node(
            cid=opener.cid, type=opener.type, wave="9",
            authored_by="video_prompt_agent", run="r",
            fields={
                "video_prompt": "agent-authored primary prompt",
                "video_extension_prompts": [],
                "video_prompt_plan": plan,
            },
        )
        found = validate_agent_clip_plan(self.store, "scene_0001")
        self.assertIn("dialogue_dropped", kinds(found))

    def test_covered_frame_with_second_prompt_is_reported(self) -> None:
        self._write_agent_plan(second_prompt=True)
        found = validate_agent_clip_plan(self.store, "scene_0001")
        self.assertIn("covered_frame_has_prompt", kinds(found))

    def test_audit_hook_never_writes_a_plan(self) -> None:
        before = [(n.cid, dict(n.fields or {})) for n in self.store.nodes()]
        audit = attach_container_clip_prompts(self.store, containers=["scene_0001"])
        after = [(n.cid, dict(n.fields or {})) for n in self.store.nodes()]
        self.assertEqual(before, after)
        self.assertTrue(audit["findings"])

    def test_the_module_exposes_no_deterministic_planner(self) -> None:
        import storyatom.package.video_prompt as module

        self.assertFalse(hasattr(module, "build_container_clips"))
        self.assertFalse(hasattr(module, "render_clip_prompts"))
        self.assertFalse(hasattr(module, "group_continuous_segments"))

    def test_identical_plan_copies_are_allowed_but_conflicts_are_not(self) -> None:
        self._write_agent_plan()
        second = self.store.node(f"video_{FRAMES[1]}")
        assert second is not None
        self.store.write_node(
            cid=second.cid, type=second.type, wave="9",
            authored_by="video_prompt_agent", run="r",
            fields={"video_prompt_plan": self._authored_plan()},
        )
        plan, found = agent_clip_plan(self.store, "scene_0001")
        self.assertIsNotNone(plan)
        self.assertEqual(found, [])

        conflict = self._authored_plan()
        conflict["clips"][0]["duration_s"] = 7
        self.store.write_node(
            cid=second.cid, type=second.type, wave="9",
            authored_by="video_prompt_agent", run="r",
            fields={"video_prompt_plan": conflict},
        )
        plan2, found2 = agent_clip_plan(self.store, "scene_0001")
        self.assertIsNone(plan2)
        self.assertIn("clip_plan_conflict", kinds(found2))


if __name__ == "__main__":
    unittest.main()
