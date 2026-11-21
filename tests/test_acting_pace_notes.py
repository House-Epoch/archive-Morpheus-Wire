"""Acting delivery-pace is advisory, like Motion's ids-in-prose findings are.

``dialogue_ownership[]`` rows claim a `start_s`/`end_s` span for each spoken
line. Read against the line's own word count, that claim can be checked for
plausibility: too many words in too little time cannot be spoken, and a short
line stretched far past a natural pace usually means the span, not the
delivery, is wrong. Neither case is a structural fault — the patch already
passed validation — so `acting_pace_notes` never refuses; it only ever
returns notes for the runner to record beside the call.
"""
from __future__ import annotations

import unittest

from storyatom.package.video_contract import acting_pace_notes

TEXTS = {
    "spk_hello": "Hello there, how have you been keeping busy lately my friend",
    "spk_short": "Wait.",
    "spk_clean": "I think we should leave now before it gets dark.",
}


def _acting(rows):
    return {"format": "storyatom.video_acting_plan_v2", "dialogue_ownership": rows}


class ActingPaceNotesTests(unittest.TestCase):
    def test_a_natural_pace_is_clean(self) -> None:
        # "I think we should leave now before it gets dark." is 10 words.
        acting = _acting([
            {"dialogue_id": "spk_clean", "clip_id": "clip_1", "start_s": 0.0, "end_s": 4.0},
        ])
        self.assertEqual(acting_pace_notes(acting, TEXTS), [])

    def test_too_many_words_too_fast_is_advisory(self) -> None:
        # 11 words over 1.0s = 11.0 w/s, well past the 4.5 w/s ceiling.
        acting = _acting([
            {"dialogue_id": "spk_hello", "clip_id": "clip_1", "start_s": 0.0, "end_s": 1.0},
        ])
        notes = acting_pace_notes(acting, TEXTS)
        self.assertEqual(len(notes), 1)
        self.assertIn("spk_hello", notes[0])
        self.assertIn("11 words over 1.0s is 11.0 w/s", notes[0])
        self.assertIn("too fast to be spoken", notes[0])

    def test_a_short_line_stretched_thin_is_advisory(self) -> None:
        # "I think we should leave now before it gets dark." is 10 words over
        # 15s = 0.7 w/s, under the 0.9 w/s floor and >= 3 words.
        acting = _acting([
            {"dialogue_id": "spk_clean", "clip_id": "clip_1", "start_s": 0.0, "end_s": 15.0},
        ])
        notes = acting_pace_notes(acting, TEXTS)
        self.assertEqual(len(notes), 1)
        self.assertIn("spk_clean", notes[0])
        self.assertIn("slower than speech; check the span", notes[0])

    def test_short_lines_are_exempt_from_the_slow_floor(self) -> None:
        # "Wait." is 1 word, under the 3-word minimum for the slow check even
        # though 1 word over 10s is far below 0.9 w/s.
        acting = _acting([
            {"dialogue_id": "spk_short", "clip_id": "clip_1", "start_s": 0.0, "end_s": 10.0},
        ])
        self.assertEqual(acting_pace_notes(acting, TEXTS), [])

    def test_rows_missing_text_or_timing_are_skipped_not_crashed(self) -> None:
        acting = _acting([
            {"dialogue_id": "spk_unknown", "clip_id": "clip_1", "start_s": 0.0, "end_s": 1.0},
            {"dialogue_id": "spk_clean", "clip_id": "clip_1"},
            {"dialogue_id": "", "clip_id": "clip_1", "start_s": 0.0, "end_s": 1.0},
            "not a dict",
        ])
        self.assertEqual(acting_pace_notes(acting, TEXTS), [])

    def test_not_a_list_is_quietly_empty(self) -> None:
        self.assertEqual(acting_pace_notes({"dialogue_ownership": None}, TEXTS), [])


if __name__ == "__main__":
    unittest.main()


class ActingPaceRepairTests(unittest.TestCase):
    """An over-long span is clamped, recorded, and no longer refused.

    Live 2026-09-04 ("The Orchid and the Florist"): a five-word line at 2.7 s
    (1.9 w/s) was refused on every attempt and the video job ended terminal.
    """

    def _row(self, end_s: float, **extra):
        row = {"dialogue_id": "spk_clean", "clip_id": "clip_1", "start_s": 1.0, "end_s": end_s}
        row.update(extra)
        return row

    def test_a_slow_span_is_clamped_and_the_surplus_becomes_a_pause(self) -> None:
        from storyatom.package.video_contract import acting_pace_problems, acting_pace_repair

        # 10 words over 7.0 s = 1.4 w/s, below the 2.0 hard floor.
        acting = _acting([self._row(8.0)])
        notes = acting_pace_repair(acting, TEXTS)
        row = acting["dialogue_ownership"][0]
        self.assertEqual(row["end_s"], 5.0)  # 1.0 + 10 / 2.5
        self.assertEqual(row["reaction_after_s"], 3.0)
        self.assertEqual(row["pace_repaired_from_end_s"], 8.0)
        self.assertEqual(len(notes), 1)
        self.assertIn("clamped to 5.0s", notes[0])
        self.assertEqual(acting_pace_problems(acting, TEXTS), [])

    def test_an_existing_pause_is_extended_not_replaced(self) -> None:
        from storyatom.package.video_contract import acting_pace_repair

        acting = _acting([self._row(8.0, reaction_after_s=0.5)])
        acting_pace_repair(acting, TEXTS)
        self.assertEqual(acting["dialogue_ownership"][0]["reaction_after_s"], 3.5)

    def test_a_natural_span_is_untouched(self) -> None:
        from storyatom.package.video_contract import acting_pace_repair

        acting = _acting([self._row(5.0)])
        self.assertEqual(acting_pace_repair(acting, TEXTS), [])
        self.assertNotIn("pace_repaired_from_end_s", acting["dialogue_ownership"][0])

    def test_a_too_fast_span_is_left_to_the_refusal(self) -> None:
        from storyatom.package.video_contract import acting_pace_problems, acting_pace_repair

        # 10 words over 1.0 s = 10 w/s: extending could collide with the next line.
        acting = _acting([self._row(2.0)])
        self.assertEqual(acting_pace_repair(acting, TEXTS), [])
        self.assertEqual(len(acting_pace_problems(acting, TEXTS)), 1)

    def test_short_lines_are_never_repaired(self) -> None:
        from storyatom.package.video_contract import acting_pace_repair

        acting = _acting([{"dialogue_id": "spk_short", "clip_id": "clip_1", "start_s": 0.0, "end_s": 4.0}])
        self.assertEqual(acting_pace_repair(acting, TEXTS), [])

    def test_repair_notes_read_the_stamp_back(self) -> None:
        from storyatom.package.video_contract import acting_pace_repair, acting_pace_repair_notes

        acting = _acting([self._row(8.0)])
        acting_pace_repair(acting, TEXTS)
        notes = acting_pace_repair_notes(acting)
        self.assertEqual(len(notes), 1)
        self.assertIn("repaired from 8.0s to 5.0s", notes[0])
