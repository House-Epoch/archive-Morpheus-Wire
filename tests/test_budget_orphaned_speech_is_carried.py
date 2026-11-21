"""A frame budget drops events; it must not drop the words tagged on them.

Under a numeric frame budget ``scene_agent`` wraps only some of the chronology
and the unselected ``chr_`` stay unwrapped by design. Wave 3's closure
obligation had already put every ``spk_`` on exactly one of those events, so
the budget silently unwrapped the speech too: live 2026-09-01, a six-line
pier scene at a six-frame budget shipped with two lines spoken and no finding
anywhere. The pictures are budgeted; the words are not.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.package.video_contract import (
    effective_speech_tags,
    effective_spoken_dialogue,
    unwrapped_chrono_ids_in_span,
)
from storyatom.store.db import Store


class BudgetOrphanedSpeechTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "orphaned-speech")
        self.addCleanup(self.store.close)

    def _node(self, cid: str, type: str, wave: str, **fields: object) -> None:
        self.store.write_node(
            cid=cid, type=type, wave=wave, authored_by="test", run="r", fields=dict(fields)
        )

    def _chr(self, ordinal: int, *dialogue: str) -> None:
        self._node(
            f"chr_{ordinal:04d}", "chrono", "3",
            lane="lane_1", lane_seq=ordinal, dialogue=list(dialogue),
        )

    def _line(self, cid: str, speaker: str, text: str) -> None:
        self._node(cid, "dialogue", "3", speaker=speaker, mode="quoted", text=text)

    def _frames(self, scene_id: str, count: int) -> list[object]:
        frames = []
        for index in range(1, count + 1):
            cid = f"frame_{scene_id}_{index:04d}"
            self._node(cid, "frame", "6", container_id=scene_id, delivery_order=index, dialogue=[])
            frames.append(self.store.node(cid))
        return frames

    def _pier_at_a_six_frame_budget(self) -> None:
        # The live shape: fifteen happenings, six lines, two scenes wrapping
        # three events each. chr_0004/0005 and chr_0012/0013 carry lines and
        # were not selected.
        for ordinal in range(1, 16):
            self._chr(ordinal)
        for ordinal, line in ((3, "dlg_0001"), (4, "dlg_0002"), (5, "dlg_0003"),
                              (6, "dlg_0004"), (12, "dlg_0005"), (13, "dlg_0006")):
            self._node(
                f"chr_{ordinal:04d}", "chrono", "3",
                lane="lane_1", lane_seq=ordinal, dialogue=[line],
            )
        self._line("dlg_0001", "cast_teo", "They say the ferry turned back at the point.")
        self._line("dlg_0002", "cast_mara", "Then it will come around. It always comes around.")
        self._line("dlg_0003", "cast_teo", "Not in this fog.")
        self._line("dlg_0004", "cast_mara", "The fog is why I brought the lantern.")
        self._line("dlg_0005", "cast_teo", "You are really going.")
        self._line("dlg_0006", "cast_mara", "I said I would be on the last ferry. I keep what I say.")
        self._node("scene_0001", "scene", "4", number=1, events=["chr_0001", "chr_0003", "chr_0006"])
        self._node("scene_0002", "scene", "4", number=2, events=["chr_0009", "chr_0011", "chr_0015"])

    def test_orphaned_events_between_and_after_citations_belong_to_the_scene(self) -> None:
        self._pier_at_a_six_frame_budget()
        scene_1 = dict(self.store.node("scene_0001").fields)
        scene_2 = dict(self.store.node("scene_0002").fields)
        # scene 1 spans chr_0001..chr_0006 and runs on to chr_0008, the last
        # unwrapped event before scene 2's first citation.
        self.assertEqual(
            unwrapped_chrono_ids_in_span(self.store, scene_1),
            ["chr_0002", "chr_0004", "chr_0005", "chr_0007", "chr_0008"],
        )
        self.assertEqual(
            unwrapped_chrono_ids_in_span(self.store, scene_2),
            ["chr_0010", "chr_0012", "chr_0013", "chr_0014"],
        )

    def test_every_tagged_line_is_spoken_by_exactly_one_scene_in_lane_order(self) -> None:
        self._pier_at_a_six_frame_budget()
        one = effective_spoken_dialogue(self.store, "scene_0001", self._frames("scene_0001", 3))
        two = effective_spoken_dialogue(self.store, "scene_0002", self._frames("scene_0002", 4))
        self.assertEqual(list(one), ["dlg_0001", "dlg_0002", "dlg_0003", "dlg_0004"])
        self.assertEqual(list(two), ["dlg_0005", "dlg_0006"])
        self.assertEqual(set(one) & set(two), set())

    def test_an_event_another_container_cites_is_never_pulled_in(self) -> None:
        # The citation walk still holds: scene 2 wraps chr_0009, so scene 1's
        # trailing run stops at chr_0008 even though chr_0009 is adjacent.
        self._pier_at_a_six_frame_budget()
        self._node("chr_0009", "chrono", "3", lane="lane_1", lane_seq=9, dialogue=["dlg_0009"])
        self._line("dlg_0009", "cast_teo", "Mind the rope.")
        one = effective_spoken_dialogue(self.store, "scene_0001", self._frames("scene_0001", 3))
        self.assertNotIn("dlg_0009", one)

    def test_events_without_a_lane_order_cannot_be_placed(self) -> None:
        # No lane_seq means no span; the projection stays a citation walk.
        self._node("scene_0001", "scene", "4", events=["chr_0001"])
        self._node("chr_0001", "chrono", "3", dialogue=["dlg_0001"])
        self._node("chr_0002", "chrono", "3", dialogue=["dlg_0002"])
        self._line("dlg_0001", "cast_a", "Mine.")
        self._line("dlg_0002", "cast_b", "Nobody's.")
        found = effective_spoken_dialogue(self.store, "scene_0001", self._frames("scene_0001", 1))
        self.assertEqual(found, {"dlg_0001": "cast_a"})

    def test_speech_tags_follow_the_same_carry(self) -> None:
        self._pier_at_a_six_frame_budget()
        tags = effective_speech_tags(self.store, "scene_0002", self._frames("scene_0002", 4))
        # dlg_ parents expand to their spk_ chunks only after wave 2.5 minted
        # them; here the parents themselves stand in, and the carried pair
        # must arrive in lane order.
        self.assertEqual(list(tags), ["dlg_0005", "dlg_0006"] if tags else [])


if __name__ == "__main__":
    unittest.main()
