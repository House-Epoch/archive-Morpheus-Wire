from __future__ import annotations

import subprocess

from pipeline import legacy_runner as run_pipeline
from pipeline import whisper_check
from pipeline.whisper_check import (
    build_transcript_dialogue_extension_plan,
    clean_dialogue_for_tracking,
    dialogue_completion_after_transcript,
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


def test_dialogue_completion_accepts_ending_phrase_green() -> None:
    result = dialogue_completion_after_transcript(
        "Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
        "I will pick up the dry cleaning",
        ending_phrase="pick up the dry cleaning",
    )

    assert result["is_green"] is True
    assert result["status"] == "green:ending_phrase"
    assert result["remaining_dialogue"] == ""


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


def test_dialogue_extension_continues_past_planned_count_until_green(tmp_path, monkeypatch) -> None:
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

    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr(run_pipeline, "_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS", 2)
    monkeypatch.setattr(run_pipeline, "_transcribe_video_audio", fake_transcribe)
    monkeypatch.setattr(run_pipeline, "_extend_video_clip_from_tail", fake_extend)

    result = run_pipeline._extend_dialogue_clip_from_remaining_text(
        "f_001",
        source,
        {
            "dialogue_text": "Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
            "extension_count": 1,
            "extension_segment_duration_sec": 4,
            "ending_phrase": "the dry cleaning",
        },
        fallback_prompt="Continue the shot.",
        original_dialogue_text="Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
        duration=4,
        out_path=out_path,
        dry_run=False,
    )

    assert result is not None
    assert result.returncode == 0
    assert len(prompts) == 2
    assert "without repeating earlier words: I will pick up the dry cleaning." in prompts[0]
    assert "without repeating earlier words: the dry cleaning." in prompts[1]
    assert out_path.exists()
