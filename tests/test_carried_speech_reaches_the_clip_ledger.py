"""Carried speech has to reach the clip ledger, or Acting cannot own it.

Live 2026-09-02, wave 10: the carry (test_budget_orphaned_speech_is_carried)
put seventeen lines into effective_dialogue, Clip Planner's speech[] listed
only the lines the pictures name, Acting honoured that ledger, and intake
refused the plan for the seventeen lines the carry existed to save.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.package.video_contract import complete_clip_speech
from storyatom.store.db import Store


class CarriedSpeechPlacementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "carried-speech")
        self.addCleanup(self.store.close)

    def _node(self, cid: str, type: str, wave: str, **fields: object) -> None:
        self.store.write_node(
            cid=cid, type=type, wave=wave, authored_by="test", run="r", fields=dict(fields)
        )

    def _pier(self) -> list[object]:
        # chronology 1..8 in one lane; lines on 3,4,5,6; scene wraps 1,3,6
        for ordinal in range(1, 9):
            self._node(f"chr_{ordinal:04d}", "chrono", "3", lane="lane_1", lane_seq=ordinal, dialogue=[])
        for ordinal, line in ((3, "spk_dlg_0001_0001"), (4, "spk_dlg_0002_0001"),
                              (5, "spk_dlg_0003_0001"), (6, "spk_dlg_0004_0001")):
            self._node(f"chr_{ordinal:04d}", "chrono", "3", lane="lane_1", lane_seq=ordinal, dialogue=[line])
        for index, (speaker, text) in enumerate(
            (("cast_teo", "They say the ferry turned back."), ("cast_mara", "It always comes around."),
             ("cast_teo", "Not in this fog."), ("cast_mara", "The fog is why I brought the lantern.")),
            start=1,
        ):
            self._node(f"dlg_{index:04d}", "dialogue", "2.5", speaker=speaker, mode="quoted", line=text)
            self._node(
                f"spk_dlg_{index:04d}_0001", "speech_tag", "2.5",
                parent=f"dlg_{index:04d}", speaker=speaker, mode="quoted", text=text,
                chunk_index=1, chunk_count=1,
            )
        self._node("scene_0001", "scene", "4", number=1, events=["chr_0001", "chr_0003", "chr_0006"])
        frames = []
        for index, chr_id in enumerate(("chr_0001", "chr_0003", "chr_0006"), start=1):
            self._node(f"beat_scene_0001_{index:04d}", "beat", "5", scene_id="scene_0001", source_events=[chr_id])
            self._node(
                f"evt_beat_scene_0001_{index:04d}_0001", "evt", "5",
                delivery_order=1, dialogue=[],
                edges=[{"to": f"beat_scene_0001_{index:04d}", "type": "belongs_to"}],
            )
            cid = f"frame_scene_0001_{index:04d}"
            self._node(
                cid, "frame", "6", container_id="scene_0001", delivery_order=index,
                evt_id=f"evt_beat_scene_0001_{index:04d}_0001",
                dialogue=["spk_dlg_0001_0001"] if chr_id == "chr_0003" else (["spk_dlg_0004_0001"] if chr_id == "chr_0006" else []),
            )
            frames.append(self.store.node(cid))
        return frames

    def _plan(self) -> list[dict]:
        return [
            {"clip_id": "clip_scene_0001_0001", "sequence": 1, "frames": [{"frame_id": "frame_scene_0001_0001"}], "speech": []},
            {"clip_id": "clip_scene_0001_0002", "sequence": 2, "frames": [{"frame_id": "frame_scene_0001_0002"}],
             "speech": [{"dialogue_id": "spk_dlg_0001_0001", "segment": "primary"}]},
            {"clip_id": "clip_scene_0001_0003", "sequence": 3, "frames": [{"frame_id": "frame_scene_0001_0003"}],
             "speech": [{"dialogue_id": "spk_dlg_0004_0001", "segment": "primary"}]},
        ]

    def test_missing_lines_land_on_the_latest_clip_at_or_before_their_moment(self) -> None:
        frames = self._pier()
        completed = complete_clip_speech(self.store, "scene_0001", frames, self._plan())
        by_clip = {row["clip_id"]: [entry["dialogue_id"] for entry in row["speech"]] for row in completed}
        # chr_0004 and chr_0005 sit after chr_0003 (clip 2) and before chr_0006 (clip 3)
        self.assertEqual(by_clip["clip_scene_0001_0001"], [])
        self.assertEqual(by_clip["clip_scene_0001_0002"], ["spk_dlg_0001_0001", "spk_dlg_0002_0001", "spk_dlg_0003_0001"])
        self.assertEqual(by_clip["clip_scene_0001_0003"], ["spk_dlg_0004_0001"])
        carried = [entry for row in completed for entry in row["speech"] if entry.get("carried_from")]
        self.assertEqual([entry["carried_from"] for entry in carried], ["chr_0004", "chr_0005"])
        # carried lines ride the extension and the clip clock grows to fit them
        self.assertTrue(all(entry["segment"] == "extension" for entry in carried))
        self.assertGreaterEqual(completed[1]["extension_budget_s"], 2)
        self.assertLessEqual(completed[1]["extension_budget_s"], 15)
        self.assertEqual(completed[1]["carried_speech_s"], completed[1]["extension_budget_s"])
        self.assertNotIn("extension_budget_s", completed[0])

    def test_compile_time_placement_never_grows_a_clock_motion_did_not_see(self) -> None:
        frames = self._pier()
        completed = complete_clip_speech(self.store, "scene_0001", frames, self._plan(), grow_extension=False)
        ids = [entry["dialogue_id"] for entry in completed[1]["speech"]]
        self.assertEqual(ids, ["spk_dlg_0001_0001", "spk_dlg_0002_0001", "spk_dlg_0003_0001"])
        self.assertTrue(all(entry["segment"] == "primary" for entry in completed[1]["speech"]))
        self.assertNotIn("extension_budget_s", completed[1])
        self.assertNotIn("carried_speech_s", completed[1])

    def test_the_stored_clip_plan_is_completed_when_clip_planner_writes_it(self) -> None:
        from storyatom.agents.runner import _complete_stored_clip_plan

        frames = self._pier()
        for frame in frames:
            self._node(f"video_{frame.cid}", "video", "9", container_id="scene_0001")
        plan = {"format": "storyatom.video_clip_plan.v2", "container_id": "scene_0001", "clips": self._plan()}
        stored = _complete_stored_clip_plan(self.store, None, "scene_0001", plan)
        self.assertEqual(stored["format"], plan["format"])
        second = stored["clips"][1]
        self.assertEqual(
            [entry["dialogue_id"] for entry in second["speech"]],
            ["spk_dlg_0001_0001", "spk_dlg_0002_0001", "spk_dlg_0003_0001"],
        )
        self.assertGreaterEqual(second["extension_budget_s"], 2)
        # the original planner output is untouched
        self.assertEqual(len(plan["clips"][1]["speech"]), 1)
        # a second pass finds nothing to do
        self.assertIs(_complete_stored_clip_plan(self.store, None, "scene_0001", stored), stored)

    def test_existing_rows_are_never_moved_or_duplicated(self) -> None:
        frames = self._pier()
        plan = self._plan()
        completed = complete_clip_speech(self.store, "scene_0001", frames, plan)
        self.assertEqual(plan[1]["speech"], [{"dialogue_id": "spk_dlg_0001_0001", "segment": "primary"}])
        ids = [entry["dialogue_id"] for row in completed for entry in row["speech"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sorted(ids), sorted(["spk_dlg_0001_0001", "spk_dlg_0002_0001", "spk_dlg_0003_0001", "spk_dlg_0004_0001"]))

    def test_a_complete_plan_is_returned_unchanged(self) -> None:
        frames = self._pier()
        plan = self._plan()
        plan[1]["speech"].extend(
            [{"dialogue_id": "spk_dlg_0002_0001", "segment": "primary"}, {"dialogue_id": "spk_dlg_0003_0001", "segment": "extension"}]
        )
        self.assertIs(complete_clip_speech(self.store, "scene_0001", frames, plan), plan)

    def test_a_line_before_every_pictured_moment_goes_to_the_first_clip(self) -> None:
        frames = self._pier()
        self._node("chr_0001", "chrono", "3", lane="lane_1", lane_seq=1, dialogue=[])
        self._node("chr_0000", "chrono", "3", lane="lane_1", lane_seq=0, dialogue=["spk_dlg_0009_0001"])
        self._node("dlg_0009", "dialogue", "2.5", speaker="cast_teo", mode="quoted", line="Mara!")
        self._node("spk_dlg_0009_0001", "speech_tag", "2.5", parent="dlg_0009", speaker="cast_teo", mode="quoted", text="Mara!", chunk_index=1, chunk_count=1)
        completed = complete_clip_speech(self.store, "scene_0001", frames, self._plan())
        first = [entry["dialogue_id"] for entry in completed[0]["speech"]]
        self.assertIn("spk_dlg_0009_0001", first)


if __name__ == "__main__":
    unittest.main()
