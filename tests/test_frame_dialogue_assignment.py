"""A line belongs to the shot that speaks it, not to every shot in the beat.

`map_frame_from_parents` fell back to the beat's dialogue whenever an event had
none of its own. But the beat block is a rollup of its events, so every silent
frame in a speaking beat inherited the whole beat. A live trailer turned 3
authored lines into 12 placements — one printed across all six shots of its
beat — and a short film turned 196 into 277.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.graph.slice import map_frame_from_parents  # noqa: E402

LINE = {"speaker_id": "cast_1", "speaker_name": "Lyron", "line": "Six years."}


def _beat(n_events: int) -> dict:
    return {
        "id": "beat_scene_001_001",
        "time_of_day": "dusk",
        "dialogue_block": [LINE],
        "events": [{"id": f"evt_{i:03d}"} for i in range(1, n_events + 1)],
    }


def _map(event: dict, beat: dict) -> dict:
    return map_frame_from_parents(
        {"shot_description": "a shot"},
        event=event,
        beat=beat,
        parent_scene_id="scene_001",
        parent_beat_id="beat_scene_001_001",
        event_id=event.get("id") or "evt_001",
    )


class FrameDialogueAssignmentTests(unittest.TestCase):
    def test_a_silent_event_in_a_speaking_beat_stays_silent(self):
        out = _map({"id": "evt_002", "description": "reaction"}, _beat(6))
        self.assertEqual(
            out["dialogue_block"], [],
            "the beat's rollup must not be stamped onto a shot that does not speak",
        )

    def test_the_event_that_speaks_keeps_its_line(self):
        out = _map({"id": "evt_001", "dialogue_block": [LINE]}, _beat(6))
        self.assertEqual(len(out["dialogue_block"]), 1)
        self.assertEqual(out["dialogue_block"][0]["line"], "Six years.")

    def test_a_single_event_beat_may_still_inherit(self):
        """One event means one place for the line — no ambiguity to resolve."""
        out = _map({"id": "evt_001", "description": "the only shot"}, _beat(1))
        self.assertEqual(len(out["dialogue_block"]), 1)

    def test_edges_dialogue_is_still_honoured(self):
        out = _map(
            {"id": "evt_002", "edges": {"dialogue": [LINE]}, "description": "x"}, _beat(6)
        )
        self.assertEqual(len(out["dialogue_block"]), 1)

    def test_one_line_lands_once_across_a_whole_beat(self):
        beat = _beat(6)
        events = [{"id": "evt_001", "dialogue_block": [LINE]}] + [
            {"id": f"evt_{i:03d}", "description": "silent"} for i in range(2, 7)
        ]
        placements = sum(len(_map(e, beat)["dialogue_block"]) for e in events)
        self.assertEqual(placements, 1, "6 frames, 1 authored line, 1 placement")


if __name__ == "__main__":
    unittest.main()
