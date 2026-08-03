"""Dialogue: structural checks only — agents own wording."""

from __future__ import annotations

import unittest

from storyatom.v12.dialogue import validate_dialogue, validate_source_exactness


class DialogueStructuralOnlyTests(unittest.TestCase):
    def test_unique_ids_and_speaker_text_required(self) -> None:
        turns = [
            {
                "id": "dlg_001",
                "schema_version": "1.2",
                "speaker_cast_id": "cast_lyra",
                "listener_cast_ids": ["cast_lyra"],  # self-listener allowed (agent choice)
                "text": "Yeah! You got me!",  # not required to match source verbatim
                "order": 1,
                "origin": "source",
            },
            {
                "id": "dlg_002",
                "schema_version": "1.2",
                "speaker_cast_id": "cast_kirya",
                "listener_cast_ids": [],
                "text": "You are a menace.",
                "order": 2,
                "origin": "source",
            },
        ]
        validate_dialogue(turns, cast_ids={"cast_other"})  # cast registry not hard-gated
        validate_source_exactness(turns, "unrelated source body with no quotes")

    def test_duplicate_id_still_fails(self) -> None:
        turns = [
            {"id": "dlg_001", "speaker_cast_id": "cast_a", "listener_cast_ids": [], "text": "A", "order": 1},
            {"id": "dlg_001", "speaker_cast_id": "cast_b", "listener_cast_ids": [], "text": "B", "order": 2},
        ]
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_dialogue(turns)

    def test_empty_text_fails(self) -> None:
        with self.assertRaisesRegex(ValueError, "non-empty text"):
            validate_dialogue([{"id": "dlg_001", "speaker_cast_id": "cast_a", "listener_cast_ids": [], "text": "", "order": 1}])


if __name__ == "__main__":
    unittest.main()
