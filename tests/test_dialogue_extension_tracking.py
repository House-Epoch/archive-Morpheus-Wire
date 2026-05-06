from __future__ import annotations

from run_pipeline import _clean_dialogue_for_tracking, _remaining_dialogue_after_transcript


def test_clean_dialogue_for_tracking_removes_speaker_label() -> None:
    assert (
        _clean_dialogue_for_tracking('Danny: "Yeah ma, I just got off work."')
        == 'Yeah ma, I just got off work.'
    )


def test_remaining_dialogue_after_transcript_preserves_unsaid_suffix() -> None:
    original = 'Sarah: "Yeah ma, I just got off work, I will pick up the dry cleaning."'
    transcript = "Yeah ma I just got off work"

    assert (
        _remaining_dialogue_after_transcript(original, transcript)
        == "I will pick up the dry cleaning."
    )


def test_remaining_dialogue_after_empty_transcript_keeps_original_line() -> None:
    original = "Marshall: We still have time before the train."

    assert (
        _remaining_dialogue_after_transcript(original, "")
        == "We still have time before the train."
    )
