from __future__ import annotations

import subprocess
from unittest.mock import patch

from pipeline import whisper_check
from pipeline.phase6_dialogue_extension import (
    DialogueExtensionContext,
    _EXTENSION_OVERLAP_SECONDS,
    _trim_extension_overlap,
    extend_dialogue_clip_from_remaining_text,
)
from pipeline.whisper_check import (
    build_transcript_dialogue_extension_plan,
    clean_dialogue_for_tracking,
    covered_dialogue_prefix,
    dialogue_completion_after_transcript,
    matched_dialogue_prefix_word_count,
    dialogue_transcription_can_track,
    remaining_dialogue_after_transcript,
    replicate_model_reference_parts,
    transcript_text_from_model_output,
)


def test_clean_dialogue_for_tracking_removes_speaker_label() -> None:
    assert (
        clean_dialogue_for_tracking('Danny: "Yeah ma, I just got off work."')
        == 'Yeah ma, I just got off work.'
    )


def test_clean_dialogue_for_tracking_removes_delivery_metadata() -> None:
    assert (
        clean_dialogue_for_tracking(
            "Madame Chou: \"A woman's words must be chosen, not many.\" | delivery: low and exact"
        )
        == "A woman's words must be chosen, not many."
    )


def test_remaining_dialogue_after_transcript_preserves_unsaid_suffix() -> None:
    original = 'Sarah: "Yeah ma, I just got off work, I will pick up the dry cleaning."'
    transcript = "Yeah ma I just got off work"

    assert (
        remaining_dialogue_after_transcript(original, transcript)
        == "I will pick up the dry cleaning."
    )


def test_remaining_dialogue_after_empty_transcript_keeps_original_line() -> None:
    original = "Marshall: We still have time before the train."

    assert (
        remaining_dialogue_after_transcript(original, "")
        == "We still have time before the train."
    )


def test_dialogue_progress_does_not_skip_unsaid_words_on_repeated_transcript() -> None:
    original = "I do hold the balloon in the air"
    transcript = "I do hold the balloon hold the balloon done"

    matched = matched_dialogue_prefix_word_count(original, transcript)
    result = dialogue_completion_after_transcript(
        original,
        transcript,
        ending_phrase="in the air",
    )

    assert matched == 5
    assert covered_dialogue_prefix(original, matched) == "I do hold the balloon"
    assert result["covered_dialogue"] == "I do hold the balloon"
    assert result["remaining_dialogue"] == "in the air"
    assert result["is_green"] is False


def test_dialogue_completion_accepts_ending_phrase_after_prefix_covered() -> None:
    result = dialogue_completion_after_transcript(
        "Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
        "Yeah ma I just got off work I will pick up the dry cleaning",
        ending_phrase="pick up the dry cleaning",
    )

    assert result["is_green"] is True
    assert result["status"] == "green:full_dialogue"
    assert result["remaining_dialogue"] == ""


def test_dialogue_completion_ignores_delivery_metadata_in_authored_line() -> None:
    result = dialogue_completion_after_transcript(
        "Madame Chou: \"A woman's words must be chosen, not many.\" | delivery: low and exact",
        "A woman's words must be chosen, not many.",
        ending_phrase="not many",
    )

    assert result["is_green"] is True
    assert result["status"] == "green:full_dialogue"
    assert result["total_word_count"] == 8
    assert result["remaining_dialogue"] == ""


def test_dialogue_completion_rejects_ending_phrase_without_prefix_coverage() -> None:
    original = (
        "They're early. I steady my hands, lift the red balloon higher, and keep "
        "smiling because everyone is watching, but I need one quiet breath before "
        "I tell them the truth about tonight and why I almost left home today alone."
    )
    transcript = (
        "They're early. I say my heneth bask is my nink before I tell them the "
        "truth about tonight and why I almost left home today alone."
    )

    result = dialogue_completion_after_transcript(
        original,
        transcript,
        ending_phrase="left home today alone",
    )

    assert result["ending_phrase_completed"] is True
    assert result["is_green"] is False
    assert result["status"] == "needs_extension:ending_phrase_without_prefix"
    assert result["matched_word_count"] == 3
    assert result["remaining_dialogue"].startswith("steady my hands")


def test_transcript_extension_plan_derives_ending_phrase() -> None:
    plan = build_transcript_dialogue_extension_plan(
        dialogue_text="Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
        fallback_prompt="Continue the shot.",
    )

    assert plan is not None
    assert plan["ending_phrase"] == "will pick up the dry cleaning"
    assert plan["extension_count"] == whisper_check.VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS
    assert plan["extension_segment_duration_sec"] == 7
    assert plan["extension_total_duration_sec"] == 7.0 * whisper_check.VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS


def test_replicate_transcript_output_parser_handles_chunk_dict() -> None:
    output = {
        "text": "",
        "chunks": [
            {"timestamp": [0, 1.5], "text": "Yeah ma,"},
            {"timestamp": [1.5, 3.0], "text": "I just got off work."},
        ],
    }

    assert transcript_text_from_model_output(output) == "Yeah ma, I just got off work."


def test_replicate_provider_can_track_with_replicate_token(monkeypatch) -> None:
    monkeypatch.setattr(whisper_check, "VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER", "replicate")
    monkeypatch.setenv("REPLICATE_API_TOKEN", "r8_test")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WHISPER_API_KEY", raising=False)

    assert dialogue_transcription_can_track(dry_run=False) is True


def test_replicate_model_reference_parts_supports_community_version_url() -> None:
    owner_name, version = replicate_model_reference_parts(
        "https://replicate.com/vaibhavs10/incredibly-fast-whisper/versions/3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c/api"
    )

    assert owner_name == "vaibhavs10/incredibly-fast-whisper"
    assert version == "3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c"


def test_replicate_model_reference_parts_supports_owner_name_version() -> None:
    owner_name, version = replicate_model_reference_parts(
        "vaibhavs10/incredibly-fast-whisper:3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c"
    )

    assert owner_name == "vaibhavs10/incredibly-fast-whisper"
    assert version == "3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c"


def test_trim_extension_overlap_removes_leading_seconds(tmp_path) -> None:
    """Verify that _trim_extension_overlap invokes ffmpeg to strip the overlap."""
    segment = tmp_path / "seg01.mp4"
    segment.write_bytes(b"fake video data")
    trimmed_path = segment.with_suffix(".trimmed.mp4")
    log_messages: list[str] = []

    def mock_run(cmd, **kwargs):
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, stdout="7.5\n", stderr="")
        if cmd[0] == "ffmpeg":
            assert "-ss" in cmd
            ss_idx = cmd.index("-ss")
            assert cmd[ss_idx + 1] == str(_EXTENSION_OVERLAP_SECONDS)
            # Simulate ffmpeg writing the trimmed file
            trimmed_path.write_bytes(b"trimmed video")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with patch("pipeline.phase6_dialogue_extension.subprocess.run", side_effect=mock_run):
        _trim_extension_overlap(segment, lambda msg: log_messages.append(msg))

    assert len(log_messages) == 1
    assert "trimmed" in log_messages[0]


def test_trim_extension_overlap_skips_short_segment(tmp_path) -> None:
    """Segments shorter than _EXTENSION_OVERLAP_SECONDS should not be trimmed."""
    segment = tmp_path / "seg_short.mp4"
    segment.write_bytes(b"tiny")
    log_messages: list[str] = []

    def mock_run(cmd, **kwargs):
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, stdout="2.5\n", stderr="")
        raise AssertionError("ffmpeg should not be called for short segments")

    with patch("pipeline.phase6_dialogue_extension.subprocess.run", side_effect=mock_run):
        _trim_extension_overlap(segment, lambda msg: log_messages.append(msg))

    assert len(log_messages) == 0


def test_dialogue_extension_continues_past_planned_count_until_green(tmp_path) -> None:
    source = tmp_path / "f_001.mp4"
    source.write_bytes(b"primary video")
    out_path = tmp_path / "f_001_extended.mp4"
    prompts: list[str] = []
    transcripts = {
        "f_001.mp4": "Yeah ma I just got off work",
        "f_001_extended_seg01.mp4": "Yeah ma I just got off work I will pick up",
        "f_001_extended.mp4": "Yeah ma I just got off work I will pick up the dry cleaning",
    }

    def fake_transcribe(_frame_id, source_video_path, *, dry_run=False):
        return transcripts.get(source_video_path.name, "")

    def fake_extend(_frame_id, _source_video_path, prompt, _duration, segment_out, _dry_run):
        prompts.append(prompt)
        segment_out.write_bytes(b"extended video")
        return subprocess.CompletedProcess([], 0, stdout="", stderr="")

    context = DialogueExtensionContext(
        project_dir=tmp_path,
        log_ok=lambda _message: None,
        log_warn=lambda _message: None,
        transcribe_video_audio=fake_transcribe,
        dialogue_transcription_can_track=lambda *, dry_run: True,
        dialogue_completion_after_transcript=dialogue_completion_after_transcript,
        extend_video_clip_from_tail=fake_extend,
        project_relative_path=lambda project_dir, path: str(path.relative_to(project_dir)),
    )

    # Patch _trim_extension_overlap so the test does not require real ffmpeg
    with patch("pipeline.phase6_dialogue_extension._trim_extension_overlap"):
        result = extend_dialogue_clip_from_remaining_text(
            "f_001",
            source,
            {
                "dialogue_text": "Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
                "extension_count": 1,
                "extension_segment_duration_sec": 4,
                "ending_phrase": "the dry cleaning",
            },
            context=context,
            fallback_prompt="Continue the shot.",
            original_dialogue_text="Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
            duration=4,
            out_path=out_path,
            max_segments_cap=2,
            dry_run=False,
        )

    assert result is not None
    assert result.returncode == 0
    assert len(prompts) == 2
    assert "without repeating earlier words: I will pick up the dry cleaning." in prompts[0]
    assert "without repeating earlier words: the dry cleaning." in prompts[1]
    assert out_path.exists()
