"""Regression coverage for the layered Video v2 authoring/package contract."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.package.speech_tags import assemble_speech_tags
from storyatom.package.video_contract import effective_dialogue_rows
from storyatom.package.video_v2 import VIDEO_SCHEMA, compile_container_v2
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS, WAVE_ORDER


FRAMES = ("frame_scene_0001_0001", "frame_scene_0001_0002")


def gap_kinds(result) -> set[str]:
    return {gap.kind for gap in result.gaps}


class VideoV2ContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "video-v2")
        self.addCleanup(self.store.close)
        self._seed()

    def _seed(self) -> None:
        s = self.store
        s.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent", run="r",
            fields={"number": 1, "events": ["evt_0001", "evt_0002"]},
        )
        for cast_id, voice in (
            ("cast_lyra", {"name": "Lyra", "pitch": "mid", "timbre": "clear", "tone": "warm", "delivery": "measured"}),
            ("cast_lyron", {"name": "Lyron", "pitch": "low", "timbre": "dry", "tone": "steady", "delivery": "restrained"}),
        ):
            s.write_node(
                cid=cast_id, type="cast", wave="2", authored_by="cast_agent", run="r",
                fields=voice,
            )
        s.write_node(
            cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent", run="r",
            fields={
                "speaker": "cast_lyra",
                "line": "First line.",
                "tone": "guarded",
                "delivery": "quiet, close",
            },
        )
        s.write_node(
            cid="dlg_0002", type="dlg", wave="2.5", authored_by="dialogue_agent", run="r",
            fields={
                "speaker": "cast_lyron",
                "line": "Second line.",
                "tone": "steady",
                "delivery": "measured",
            },
        )
        for index, (frame_id, dialogue_id) in enumerate(zip(FRAMES, ("dlg_0001", "dlg_0002")), start=1):
            s.write_node(
                cid=frame_id, type="frame", wave="6", authored_by="frame_agent", run="r",
                fields={
                    "container_id": "scene_0001",
                    "delivery_order": index,
                    "evt_id": f"evt_{index:04d}",
                    "dialogue": [dialogue_id],
                    "subjects": [],
                },
            )
            s.write_node(
                cid=f"video_{frame_id}", type="video", wave="8",
                authored_by="assemble", run="r", fields={},
            )
        assemble_speech_tags(s)

    def _write_layers(
        self,
        *,
        duplicate_dialogue: bool = False,
        quote_dialogue_in_motion: bool = False,
        acting_clip_id: str = "clip_scene_0001_0001",
        motion_clip_id: str = "clip_scene_0001_0001",
    ) -> None:
        dialogue = [
            {
                "dialogue_id": "spk_dlg_0001_0001", "clip_id": acting_clip_id,
                "segment": "primary", "speaker_id": "cast_lyra",
                "start_s": 1.0, "end_s": 2.0, "delivery": "quietly",
            },
            {
                "dialogue_id": "spk_dlg_0002_0001", "clip_id": (
                    "clip_scene_0001_0002" if acting_clip_id == "clip_scene_0001_0001" else acting_clip_id
                ),
                "segment": "primary", "speaker_id": "cast_lyron",
                "start_s": 4.0, "end_s": 5.2, "delivery": "gently",
            },
        ]
        if duplicate_dialogue:
            dialogue.append(dict(dialogue[0]))
        motion = (
            'Begin from the opening anchor. Lyra says "First line." Then travel toward the terminal anchor.'
            if quote_dialogue_in_motion
            else "Begin from the opening anchor. During dlg_0001 hold Lyra still; after dlg_0002 settle into the terminal anchor."
        )
        opener = self.store.node(f"video_{FRAMES[0]}")
        assert opener is not None
        self.store.write_node(
            cid=opener.cid, type=opener.type, wave="11", authored_by="video_motion_agent", run="r",
            fields={
                "video_clip_plan_v2": {
                    "format": "storyatom.video_clip_plan.v2",
                    "container_id": "scene_0001",
                    "clip_count": 2,
                    "clips": [{
                        "clip_id": "clip_scene_0001_0001",
                        "sequence": 1,
                        "frames": [
                            {"frame_id": FRAMES[0], "role": "opening_anchor", "order": 1},
                        ],
                        "references": {
                            "required": [],
                            "optional": [],
                        },
                        "event_ids": ["evt_0001"],
                        "movement_ids": [],
                        "primary_duration_s": 7,
                        "extension_budget_s": 0,
                    }, {
                        "clip_id": "clip_scene_0001_0002",
                        "sequence": 2,
                        "frames": [
                            {"frame_id": FRAMES[1], "role": "opening_anchor", "order": 1},
                        ],
                        "references": {"required": [], "optional": []},
                        "event_ids": ["evt_0002"],
                        "movement_ids": [],
                        "primary_duration_s": 2,
                        "extension_budget_s": 0,
                    }],
                },
                "video_acting_plan_v2": {
                    "format": "storyatom.video_acting_plan.v2",
                    "container_id": "scene_0001",
                    "dialogue_ownership": dialogue,
                    "findings": [],
                },
                "video_motion_plan_v2": {
                    "format": "storyatom.video_motion_plan.v2",
                    "container_id": "scene_0001",
                    "clips": [{
                        "clip_id": motion_clip_id,
                        "primary": {"direction": motion, "timeline": []},
                        "extension": None,
                    }, {
                        "clip_id": "clip_scene_0001_0002",
                        "primary": {"direction": "Hold the second frame as its own quick beat.", "timeline": []},
                        "extension": None,
                    }],
                },
            },
        )

    def _mutate_clip_plan(self, mutate) -> None:
        opener = self.store.node(f"video_{FRAMES[0]}")
        assert opener is not None
        fields = dict(opener.fields or {})
        plan = dict(fields["video_clip_plan_v2"])
        clips = [dict(row) for row in plan["clips"]]
        mutate(clips[0])
        plan["clips"] = clips
        fields["video_clip_plan_v2"] = plan
        self.store.write_node(
            cid=opener.cid, type=opener.type, wave="11", authored_by="video_motion_agent", run="r",
            fields=fields,
        )

    def test_video_layers_are_real_ordered_waves(self) -> None:
        self.assertEqual(WAVE_ORDER[-3:], ("9", "10", "11"))
        self.assertEqual(AGENTS["clip_planner_agent"].patch_fields, ("video_clip_plan_v2",))
        self.assertEqual(AGENTS["video_acting_agent"].patch_fields, ("video_acting_plan_v2",))
        self.assertEqual(AGENTS["video_motion_agent"].patch_fields, ("video_motion_plan_v2",))

    def test_clip_planner_prompt_owns_primary_and_ordered_reference_wire(self) -> None:
        from storyatom.agents.roles import default_prompts

        prompt = default_prompts().authored_pack("clip_planner_agent")
        self.assertIn("references.required[]` / `optional[]`", prompt)
        self.assertIn("The closed role vocabulary is", prompt)
        self.assertIn("Package code mechanically gathers those exact edges", prompt)
        self.assertIn("FINAL VIDEO V2 EXECUTION LEDGER", prompt)
        self.assertIn("mechanical `spk_`", prompt)
        self.assertIn("Fifteen words occupy ten seconds", prompt)
        self.assertIn("speech[]", prompt)

    def test_acting_and_motion_prompts_enforce_closed_execution_ledger(self) -> None:
        from storyatom.agents.roles import default_prompts

        prompts = default_prompts()
        acting = prompts.authored_pack("video_acting_agent")
        motion = prompts.authored_pack("video_motion_agent")
        self.assertIn("Copy every `effective_dialogue[].dialogue_id` (`spk_` or `dlgx_`)", acting)
        self.assertIn("Never schedule both a source `spk_` and a `dlgx_`", acting)
        self.assertIn("Copy every `effective_dialogue[].dialogue_id`", acting)
        self.assertIn("Never schedule both a source `spk_` and a `dlgx_`", acting)
        self.assertIn("restart at `0` for each new clip or extension", acting)
        self.assertIn("Use only Planner-authored `clip_id` values", acting)
        self.assertIn("exactly one `clips[]` row", motion)
        self.assertIn("Acting ownership ledger is the only spoken-performance schedule", motion)
        self.assertIn("Do not emit `timeline[]`", motion)

        planner = prompts.authored_pack("clip_planner_agent")
        self.assertIn("Effective dialogue is the only duration set", planner)
        self.assertIn("A source `spk_` superseded by an authored `dlgx_.rewords`", planner)
        self.assertIn("mechanical `spk_`", planner)
        self.assertIn("Fifteen words occupy ten seconds", planner)
        self.assertIn("open a new clip", planner)
        self.assertIn("copy each tag's `clip_id` and `segment`", acting)
        self.assertIn("fifteen words = ten seconds", acting)
        self.assertIn("exactly one approved frame", acting)
        self.assertIn("exactly one frame", planner)
        self.assertIn("2..10", planner)

    def test_planner_speech_on_extension_requires_budget(self) -> None:
        from storyatom.package.video_contract import video_agent_intake_problems

        self._write_layers()

        def overflow_without_budget(clip) -> None:
            clip["speech"] = [
                {"dialogue_id": "spk_dlg_0001_0001", "segment": "primary"},
                {"dialogue_id": "spk_dlg_0002_0001", "segment": "extension"},
            ]

        self._mutate_clip_plan(overflow_without_budget)
        problems = video_agent_intake_problems(
            self.store, "video_acting_agent", "scene_0001"
        )
        self.assertTrue(
            any("uses extension without extension_budget_s" in item for item in problems)
        )

        def overflow_with_budget(clip) -> None:
            clip["extension_budget_s"] = 10
            clip["speech"] = [
                {"dialogue_id": "spk_dlg_0001_0001", "segment": "primary"},
                {"dialogue_id": "spk_dlg_0002_0001", "segment": "extension"},
            ]

        self._write_layers()
        self._mutate_clip_plan(overflow_with_budget)
        problems = video_agent_intake_problems(
            self.store, "video_acting_agent", "scene_0001"
        )
        self.assertFalse(
            any("uses extension without extension_budget_s" in item for item in problems)
        )

    def test_second_clip_uses_clip_local_frame_order(self) -> None:
        self._write_layers()
        opener = self.store.node(f"video_{FRAMES[0]}")
        assert opener is not None
        fields = dict(opener.fields or {})
        plan = dict(fields["video_clip_plan_v2"])
        plan["clip_count"] = 2
        plan["clips"] = [
            {
                **dict(plan["clips"][0]),
                "clip_id": "clip_scene_0001_0001",
                "sequence": 1,
                "frames": [{"frame_id": FRAMES[0], "role": "opening_anchor", "order": 1}],
                "event_ids": ["evt_0001"],
            },
            {
                **dict(plan["clips"][0]),
                "clip_id": "clip_scene_0001_0002",
                "sequence": 2,
                "frames": [{"frame_id": FRAMES[1], "role": "opening_anchor", "order": 1}],
                "event_ids": ["evt_0002"],
            },
        ]
        fields["video_clip_plan_v2"] = plan
        self.store.write_node(
            cid=opener.cid, type=opener.type, wave="11",
            authored_by="video_motion_agent", run="r", fields=fields,
        )
        from storyatom.package.video_contract import video_agent_intake_problems

        problems = video_agent_intake_problems(
            self.store, "video_acting_agent", "scene_0001"
        )
        self.assertFalse(any("clip-local order" in problem for problem in problems))

    def test_effective_dialogue_rows_carry_line_and_cast_voice(self) -> None:
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        rows = effective_dialogue_rows(self.store, "scene_0001", frames)
        self.assertEqual(len(rows), 2)
        first = rows[0]
        self.assertEqual(first["dialogue_id"], "spk_dlg_0001_0001")
        self.assertEqual(first["speaker_id"], "cast_lyra")
        self.assertEqual(first["speaker_name"], "Lyra")
        self.assertEqual(first["tone"], "guarded")
        self.assertEqual(first["delivery"], "quiet, close")
        self.assertEqual(first["word_count"], 2)
        self.assertEqual(first["voice"]["pitch"], "mid")
        self.assertEqual(first["voice"]["timbre"], "clear")

    def test_v2_package_is_self_contained_and_exact_dialogue_is_compiled_once(self) -> None:
        self._write_layers()
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertEqual(result.gaps, [])
        self.assertEqual(len(result.packages), 2)
        self.assertTrue(all(package["schema"] == VIDEO_SCHEMA for package in result.packages))
        self.assertTrue(all(package["provider_ready"] for package in result.packages))
        self.assertEqual([package["frames_consumed"] for package in result.packages], [[FRAMES[0]], [FRAMES[1]]])
        package = result.packages[0]
        self.assertEqual(package["opening_anchor_context"]["frame_id"], FRAMES[0])
        self.assertEqual(
            package["opening_anchor_context"]["authored_frame"]["evt_id"],
            "evt_0001",
        )
        self.assertEqual(
            [row["frame_id"] for row in package["anchor_contexts"]],
            [FRAMES[0]],
        )
        dialogue = [row for item in result.packages for row in item["acting"]["dialogue"]]
        self.assertEqual([row["text"] for row in dialogue], ["First line.", "Second line."])
        self.assertEqual([row["speaker_id"] for row in dialogue], ["cast_lyra", "cast_lyron"])
        self.assertTrue(all(row.get("voice") for row in dialogue))
        self.assertIn("dlg_0001", package["motion"]["direction"])
        self.assertNotIn("First line.", package["motion"]["direction"])

    def test_duplicate_dialogue_ownership_fails_closed(self) -> None:
        self._write_layers(duplicate_dialogue=True)
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_dialogue_duplicated", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_acting_cannot_target_clip_planner_never_emitted(self) -> None:
        self._write_layers(acting_clip_id="clip_scene_9999_0001")
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_dialogue_clip_unknown", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_motion_cannot_target_clip_planner_never_emitted(self) -> None:
        self._write_layers(motion_clip_id="clip_scene_9999_0001")
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_motion_clip_unknown", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_exact_dialogue_repeated_in_motion_fails_closed(self) -> None:
        self._write_layers(quote_dialogue_in_motion=True)
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_motion_quotes_dialogue", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])
        self.assertIn('Lyra says "First line."', result.packages[0]["motion"]["direction"])

    def test_reference_buckets_and_order_are_preserved_without_priority(self) -> None:
        self._write_layers()
        authored = {
            "required": [
                {"reference_id": FRAMES[0], "role": "opening_anchor", "required": True},
                {"reference_id": FRAMES[1], "role": "terminal_anchor", "required": True},
            ],
            "optional": [],
        }
        self._mutate_clip_plan(lambda clip: clip.__setitem__("references", authored))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertEqual(result.packages[0]["references"], authored)
        self.assertFalse(any("priority" in row for row in result.packages[0]["references"]["required"]))

    def test_empty_image_reference_lists_are_valid_with_textual_opening_context(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip.__setitem__(
            "references", {"required": [], "optional": []},
        ))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertEqual(result.gaps, [])
        self.assertTrue(result.packages[0]["provider_ready"])
        self.assertEqual(result.packages[0]["opening_anchor_context"]["frame_id"], FRAMES[0])

    def test_swapped_frame_reference_roles_block_without_repair(self) -> None:
        self._write_layers()
        authored = {
            "required": [
                {"reference_id": FRAMES[0], "role": "terminal_anchor", "required": True},
                {"reference_id": FRAMES[1], "role": "opening_anchor", "required": True},
            ],
            "optional": [],
        }
        self._mutate_clip_plan(lambda clip: clip.__setitem__("references", authored))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_frame_reference_role", gap_kinds(result))
        self.assertEqual(result.packages[0]["references"], authored)
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_unknown_reference_role_blocks_without_coercion(self) -> None:
        self._write_layers()
        authored = {
            "required": [
                {"reference_id": FRAMES[0], "role": "primary", "required": True},
                {"reference_id": FRAMES[1], "role": "terminal_anchor", "required": True},
            ],
            "optional": [],
        }
        self._mutate_clip_plan(lambda clip: clip.__setitem__("references", authored))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_reference_role_unknown", gap_kinds(result))
        self.assertEqual(result.packages[0]["references"], authored)
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_missing_agent_reference_plan_blocks_instead_of_defaulting(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip.pop("references"))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_references_shape", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])
        self.assertNotIn("priority", str(result.packages[0].get("references")))

    def test_event_edges_are_gathered_from_owned_frames(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip.__setitem__("event_ids", ["evt_0001"]))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertNotIn("video_v2_event_ids_mismatch", gap_kinds(result))
        self.assertEqual(result.packages[0]["event_ids"], ["evt_0001"])
        self.assertEqual(
            result.packages[0]["authored_edge_hints"]["event_ids"],
            ["evt_0001"],
        )

    def test_movement_edges_are_gathered_from_owned_frames(self) -> None:
        frame = self.store.node(FRAMES[0])
        assert frame is not None
        fields = dict(frame.fields or {})
        fields["motion_phase"] = "mov_chr_0001_0001 execution"
        self.store.write_node(
            cid=frame.cid, type=frame.type, wave="6", authored_by="frame_agent",
            run="r", fields=fields,
        )
        self._write_layers()
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertNotIn("video_v2_movement_ids_mismatch", gap_kinds(result))
        self.assertEqual(result.packages[0]["movement_ids"], ["mov_chr_0001_0001"])
        self.assertEqual(
            result.packages[0]["authored_edge_hints"]["movement_ids"],
            [],
        )

    def test_clip_structural_gap_blocks_the_emitted_package(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(
            lambda clip: clip["frames"][0].__setitem__("role", "terminal_anchor")
        )
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_opening_anchor", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_no_owned_frame_may_be_left_unused(self) -> None:
        self._write_layers()

        def drop_first(clip) -> None:
            clip["frames"] = [{"frame_id": FRAMES[1], "role": "opening_anchor", "order": 1}]
            clip["event_ids"] = ["evt_0002"]

        self._mutate_clip_plan(drop_first)
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_frame_unowned", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_no_owned_frame_may_be_consumed_twice(self) -> None:
        self._write_layers()

        def duplicate_terminal(clip) -> None:
            clip["frames"].append(dict(clip["frames"][-1]))

        self._mutate_clip_plan(duplicate_terminal)
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_frame_duplicated", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_clip_must_own_exactly_one_frame(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip["frames"].append(
            {"frame_id": FRAMES[1], "role": "terminal_anchor", "order": 2}
        ))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_frame_clip_cardinality", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_primary_duration_above_ten_seconds_fails_closed(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip.__setitem__("primary_duration_s", 11))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_primary_duration", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_string_duration_is_not_coerced_into_an_integer(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip.__setitem__("primary_duration_s", "7"))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_primary_duration", gap_kinds(result))
        self.assertEqual(result.packages[0]["duration_s"], "7")
        self.assertFalse(result.packages[0]["provider_ready"])

    def test_missing_clip_id_is_not_synthesized(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip.pop("clip_id"))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_clip_id_missing", gap_kinds(result))
        self.assertEqual([row["clip_id"] for row in result.packages], ["clip_scene_0001_0002"])

    def test_missing_sequence_is_not_replaced_by_enumeration_order(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip.pop("sequence"))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_sequence_missing", gap_kinds(result))
        self.assertEqual([row["clip_id"] for row in result.packages], ["clip_scene_0001_0002"])

    def test_extension_budget_without_motion_fails_closed(self) -> None:
        self._write_layers()
        self._mutate_clip_plan(lambda clip: clip.__setitem__("extension_budget_s", 4))
        frames = [self.store.node(frame_id) for frame_id in FRAMES]
        result, _sequence = compile_container_v2(self.store, "scene_0001", frames)
        self.assertIn("video_v2_extension_motion", gap_kinds(result))
        self.assertFalse(result.packages[0]["provider_ready"])


if __name__ == "__main__":
    unittest.main()
