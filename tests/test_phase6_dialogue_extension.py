from __future__ import annotations

import json
import subprocess

from pipeline.phase6_dialogue_extension import (
    DialogueExtensionContext,
    extend_dialogue_clip_from_remaining_text,
    first_dialogue_extension_plan,
    write_dialogue_extension_audit,
)
from pipeline.whisper_check import dialogue_completion_after_transcript


def _context(tmp_path, **overrides) -> DialogueExtensionContext:
    values = {
        "project_dir": tmp_path,
        "log_ok": lambda message: None,
        "log_warn": lambda message: None,
        "transcribe_video_audio": lambda frame_id, source, *, dry_run: "",
        "dialogue_transcription_can_track": lambda *, dry_run: False,
        "dialogue_completion_after_transcript": lambda dialogue, transcript, *, ending_phrase: {
            "is_green": True,
            "status": "green:test",
            "remaining_dialogue": "",
        },
        "extend_video_clip_from_tail": lambda *args: subprocess.CompletedProcess([], 0),
        "project_relative_path": lambda project_dir, path: str(path.relative_to(project_dir)),
    }
    values.update(overrides)
    return DialogueExtensionContext(**values)


def test_write_dialogue_extension_audit_writes_rows(tmp_path) -> None:
    out_path = tmp_path / "clips" / "f_001.mp4"
    rows = [{"segment_index": 0, "transcript": "hello"}]

    write_dialogue_extension_audit("f_001", out_path, rows)

    audit_path = tmp_path / "clips" / "transcripts" / "f_001_dialogue_extension.json"
    assert json.loads(audit_path.read_text(encoding="utf-8")) == rows


def test_first_dialogue_extension_plan_returns_first_positive_plan() -> None:
    first = {"extension_count": 0}
    second = {"extension_count": "2", "dialogue_text": "line"}

    assert first_dialogue_extension_plan({"dialogue_extension_plans": [first, second]}) is second
    assert first_dialogue_extension_plan({
        "dialogue_extension_required": True,
        "dialogue_extension_plans": [
            {"extension_count": 0, "dialogue_text": "legacy fallback"},
            second,
        ],
    }) is second
    assert first_dialogue_extension_plan({"dialogue_extension_plans": [first]}) is None
    legacy_required = first_dialogue_extension_plan({
        "dialogue_extension_required": True,
        "dialogue_extension_plans": [{"extension_count": 0, "dialogue_text": "line"}],
    })
    assert legacy_required is not None
    assert legacy_required["extension_count"] == 1
    assert first_dialogue_extension_plan({"dialogue_extension_plans": {"extension_count": 1}}) is None


def test_extend_dialogue_clip_stops_when_initial_transcript_is_green(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "out.mp4"
    ok_logs: list[str] = []
    extend_calls: list[tuple] = []

    result = extend_dialogue_clip_from_remaining_text(
        "f_002",
        source,
        {"dialogue_text": "hello there", "extension_count": 2},
        context=_context(
            tmp_path,
            log_ok=ok_logs.append,
            transcribe_video_audio=lambda frame_id, source_path, *, dry_run: "hello there",
            extend_video_clip_from_tail=lambda *args: extend_calls.append(args) or subprocess.CompletedProcess([], 0),
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=4,
        dry_run=False,
    )

    audit_path = tmp_path / "transcripts" / "f_002_dialogue_extension.json"
    assert result is not None
    assert result.returncode == 0
    assert result.dialogue_complete is True
    assert result.dialogue_stop_reason == "green"
    assert extend_calls == []
    assert ok_logs == ["  f_002: dialogue completion green (green:test)"]
    assert json.loads(audit_path.read_text(encoding="utf-8"))[0]["source_video"] == "source.mp4"


def test_extend_dialogue_clip_extends_until_green_and_copies_last_segment(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "final.mp4"
    transcripts = ["partial transcript", "complete transcript"]
    extend_calls: list[dict] = []

    def transcribe_video_audio(frame_id, source_path, *, dry_run):
        return transcripts.pop(0)

    def completion(dialogue, transcript, *, ending_phrase):
        if "complete transcript" in transcript:
            return {"is_green": True, "status": "green:full_dialogue", "remaining_dialogue": ""}
        return {"is_green": False, "status": "needs_extension", "remaining_dialogue": "final words"}

    def extend_video_clip_from_tail(frame_id, source_path, prompt, duration, segment_out, dry_run):
        extend_calls.append(
            {
                "frame_id": frame_id,
                "source_path": source_path,
                "prompt": prompt,
                "duration": duration,
                "segment_out": segment_out,
                "dry_run": dry_run,
            }
        )
        segment_out.write_bytes(b"segment")
        return subprocess.CompletedProcess([], 0)

    result = extend_dialogue_clip_from_remaining_text(
        "f_003",
        source,
        {"dialogue_text": "first words final words", "extension_count": 2},
        context=_context(
            tmp_path,
            transcribe_video_audio=transcribe_video_audio,
            dialogue_completion_after_transcript=completion,
            extend_video_clip_from_tail=extend_video_clip_from_tail,
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=4,
        dry_run=False,
    )

    segment_path = tmp_path / "final_seg01.mp4"
    audit_path = tmp_path / "transcripts" / "f_003_dialogue_extension.json"
    assert result is not None
    assert result.returncode == 0
    assert result.dialogue_complete is True
    assert out_path.read_bytes() == b"segment"
    assert extend_calls[0]["segment_out"] == segment_path
    assert extend_calls[0]["prompt"] == '"final words"\n\nfallback'
    assert [row["segment_index"] for row in json.loads(audit_path.read_text(encoding="utf-8"))] == [0, 1]


def test_extend_dialogue_clip_accumulates_covered_dialogue_without_repeating(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "final.mp4"
    prompts: list[str] = []
    transcripts = {
        "source.mp4": "I do",
        "final_seg01_continuation_only.mp4": "hold the balloon done",
        "final_seg02_continuation_only.mp4": "in the air",
    }

    def transcribe_video_audio(frame_id, source_path, *, dry_run):
        return transcripts.get(source_path.name, "")

    def extend_video_clip_from_tail(frame_id, source_path, prompt, duration, segment_out, dry_run):
        prompts.append(prompt)
        segment_out.write_bytes(b"segment")
        continuation_path = segment_out.with_name(
            f"{segment_out.stem}_continuation_only{segment_out.suffix}"
        )
        continuation_path.write_bytes(b"continuation")
        return subprocess.CompletedProcess([], 0)

    result = extend_dialogue_clip_from_remaining_text(
        "f_005",
        source,
        {
            "dialogue_text": "I do hold the balloon in the air",
            "extension_count": 1,
            "ending_phrase": "in the air",
        },
        context=_context(
            tmp_path,
            transcribe_video_audio=transcribe_video_audio,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            dialogue_completion_after_transcript=dialogue_completion_after_transcript,
            extend_video_clip_from_tail=extend_video_clip_from_tail,
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=2,
        dry_run=False,
    )

    audit_path = tmp_path / "transcripts" / "f_005_dialogue_extension.json"
    rows = json.loads(audit_path.read_text(encoding="utf-8"))
    assert result is not None
    assert result.returncode == 0
    assert len(prompts) == 2
    assert prompts[0] == '"I do hold the balloon in the air"\n\nfallback'
    assert prompts[1] == '"I do hold the balloon in the air"\n\nfallback'
    assert "done" not in prompts[1]
    assert rows[1]["covered_dialogue"] == "I do hold the balloon"
    assert rows[1]["remaining_dialogue"] == "in the air"
    assert rows[1]["next_prompt"] == '"I do hold the balloon in the air"\n\nfallback'
    assert rows[2]["completion"]["is_green"] is True
    assert rows[2]["remaining_dialogue"] == ""


def test_extend_dialogue_clip_does_not_use_unaligned_transcript_as_lead_in(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "final.mp4"
    prompts: list[str] = []
    original = (
        "Carmen: They're early. I steady my hands and tell them the truth. "
        "I found the letter, and this celebration was only about me."
    )
    transcripts = {
        "source.mp4": "I found the letter, and this celebration was only about me.",
        "final_seg01_continuation_only.mp4": "this celebration was only about me",
    }

    def transcribe_video_audio(frame_id, source_path, *, dry_run):
        return transcripts.get(source_path.name, "")

    def extend_video_clip_from_tail(frame_id, source_path, prompt, duration, segment_out, dry_run):
        prompts.append(prompt)
        segment_out.write_bytes(b"segment")
        continuation_path = segment_out.with_name(
            f"{segment_out.stem}_continuation_only{segment_out.suffix}"
        )
        continuation_path.write_bytes(b"continuation")
        return subprocess.CompletedProcess([], 0)

    result = extend_dialogue_clip_from_remaining_text(
        "f_007",
        source,
        {
            "dialogue_text": original,
            "speaker": "Carmen",
            "extension_count": 2,
            "ending_phrase": "celebration was only about me",
        },
        context=_context(
            tmp_path,
            transcribe_video_audio=transcribe_video_audio,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            dialogue_completion_after_transcript=dialogue_completion_after_transcript,
            extend_video_clip_from_tail=extend_video_clip_from_tail,
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=2,
        dry_run=False,
    )

    assert result is not None
    assert result.returncode == 0
    assert prompts[0].startswith(
        'Carmen: "truth. I found the letter, and this celebration was only about me."'
    )
    assert not prompts[0].startswith('Carmen: "They\'re early. I steady my hands')
    assert not prompts[0].startswith('Carmen: "celebration was only about me.')


def test_extend_dialogue_clip_stops_after_extension_without_transcript_progress(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "final.mp4"
    prompts: list[str] = []
    transcripts = {
        "source.mp4": "They're early.",
        "final_seg01_continuation_only.mp4": "They're early.",
    }

    def transcribe_video_audio(frame_id, source_path, *, dry_run):
        return transcripts.get(source_path.name, "")

    def extend_video_clip_from_tail(frame_id, source_path, prompt, duration, segment_out, dry_run):
        prompts.append(prompt)
        segment_out.write_bytes(b"segment")
        continuation_path = segment_out.with_name(
            f"{segment_out.stem}_continuation_only{segment_out.suffix}"
        )
        continuation_path.write_bytes(b"continuation")
        return subprocess.CompletedProcess([], 0)

    result = extend_dialogue_clip_from_remaining_text(
        "f_006",
        source,
        {
            "dialogue_text": "They're early. I do hold the balloon in the air.",
            "extension_count": 3,
            "ending_phrase": "in the air",
        },
        context=_context(
            tmp_path,
            transcribe_video_audio=transcribe_video_audio,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            dialogue_completion_after_transcript=dialogue_completion_after_transcript,
            extend_video_clip_from_tail=extend_video_clip_from_tail,
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=1,
        dry_run=False,
    )

    audit_path = tmp_path / "transcripts" / "f_006_dialogue_extension.json"
    rows = json.loads(audit_path.read_text(encoding="utf-8"))
    assert result is not None
    assert result.returncode == 0
    assert result.dialogue_complete is False
    assert result.dialogue_stop_reason == "no_transcript_progress"
    assert len(prompts) == 1
    assert rows[0]["remaining_dialogue"] == "I do hold the balloon in the air."
    assert rows[1]["no_progress"] is True
    assert rows[1]["remaining_dialogue"] == "I do hold the balloon in the air."
    assert "next_prompt" not in rows[1]


def test_extend_dialogue_clip_continues_scheduled_chunks_despite_prefix_gap(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "final.mp4"
    prompts: list[str] = []
    dialogue = (
        "one two three four five six seven eight nine ten eleven twelve "
        "thirteen fourteen fifteen sixteen seventeen eighteen"
    )
    transcripts = {
        "source.mp4": "",
        "final_seg01_continuation_only.mp4": "seven eight nine ten eleven twelve",
        "final_continuation_only.mp4": "thirteen fourteen fifteen sixteen seventeen eighteen",
    }

    def transcribe_video_audio(frame_id, source_path, *, dry_run):
        return transcripts.get(source_path.name, "")

    def extend_video_clip_from_tail(frame_id, source_path, prompt, duration, segment_out, dry_run):
        prompts.append(prompt)
        segment_out.write_bytes(b"segment")
        continuation_path = segment_out.with_name(
            f"{segment_out.stem}_continuation_only{segment_out.suffix}"
        )
        continuation_path.write_bytes(b"continuation")
        return subprocess.CompletedProcess([], 0)

    result = extend_dialogue_clip_from_remaining_text(
        "f_008",
        source,
        {
            "dialogue_text": dialogue,
            "extension_count": 3,
            "extension_dialogue_chunk_word_count": 6,
            "extension_dialogue_chunk_count": 3,
            "ending_phrase": "seventeen eighteen",
        },
        context=_context(
            tmp_path,
            transcribe_video_audio=transcribe_video_audio,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            dialogue_completion_after_transcript=dialogue_completion_after_transcript,
            extend_video_clip_from_tail=extend_video_clip_from_tail,
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=1,
        dry_run=False,
    )

    audit_path = tmp_path / "transcripts" / "f_008_dialogue_extension.json"
    rows = json.loads(audit_path.read_text(encoding="utf-8"))
    assert result is not None
    assert result.returncode == 0
    assert result.dialogue_complete is False
    assert result.dialogue_stop_reason == "no_transcript_progress"
    assert len(prompts) == 2
    assert prompts[0].startswith('"two three four five six seven eight nine ten eleven twelve"')
    assert prompts[1].startswith('"eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen"')
    assert rows[1]["prefix_no_progress"] is True
    assert "next_prompt" in rows[1]


def test_extend_dialogue_clip_turns_green_when_scheduled_chunks_are_covered(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "final.mp4"
    prompts: list[str] = []
    dialogue = (
        "one two three four five six seven eight nine ten eleven twelve "
        "thirteen fourteen fifteen sixteen seventeen eighteen"
    )
    transcripts = {
        "source.mp4": "one two three four five six",
        "final_seg01_continuation_only.mp4": "seven eight nine ten eleven",
        "final_seg02_continuation_only.mp4": "thirteen fourteen fifteen sixteen seventeen eighteen",
    }

    def transcribe_video_audio(frame_id, source_path, *, dry_run):
        return transcripts.get(source_path.name, "")

    def extend_video_clip_from_tail(frame_id, source_path, prompt, duration, segment_out, dry_run):
        prompts.append(prompt)
        segment_out.write_bytes(b"segment")
        continuation_path = segment_out.with_name(
            f"{segment_out.stem}_continuation_only{segment_out.suffix}"
        )
        continuation_path.write_bytes(b"continuation")
        return subprocess.CompletedProcess([], 0)

    result = extend_dialogue_clip_from_remaining_text(
        "f_009",
        source,
        {
            "dialogue_text": dialogue,
            "extension_count": 2,
            "extension_dialogue_chunk_word_count": 6,
            "extension_dialogue_chunk_count": 3,
            "ending_phrase": "seventeen eighteen",
        },
        context=_context(
            tmp_path,
            transcribe_video_audio=transcribe_video_audio,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            dialogue_completion_after_transcript=dialogue_completion_after_transcript,
            extend_video_clip_from_tail=extend_video_clip_from_tail,
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=1,
        dry_run=False,
    )

    rows = json.loads((tmp_path / "transcripts" / "f_009_dialogue_extension.json").read_text(encoding="utf-8"))
    assert result is not None
    assert result.returncode == 0
    assert result.dialogue_complete is True
    assert result.dialogue_stop_reason == "green"
    assert len(prompts) == 2
    assert rows[-1]["completion"]["status"] == "green:scheduled_chunks"
    assert rows[-1]["completion"]["is_green"] is True
    assert rows[-1]["completion"]["scheduled_chunk_coverage"]["covered_chunk_count"] == 3


def test_extend_dialogue_clip_stops_at_single_turn_cap_when_tracking(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "final.mp4"
    warnings: list[str] = []
    prompts: list[str] = []
    dialogue = (
        "one two three four five six seven eight nine ten eleven twelve "
        "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty "
        "twentyone twentytwo twentythree twentyfour"
    )
    transcripts = {
        "source.mp4": "one two three four five six",
        "final_seg01_continuation_only.mp4": "seven eight nine ten eleven twelve",
        "final_continuation_only.mp4": "thirteen fourteen fifteen sixteen seventeen eighteen",
    }

    def transcribe_video_audio(frame_id, source_path, *, dry_run):
        return transcripts.get(source_path.name, "")

    def extend_video_clip_from_tail(frame_id, source_path, prompt, duration, segment_out, dry_run):
        prompts.append(prompt)
        segment_out.write_bytes(b"segment")
        continuation_path = segment_out.with_name(
            f"{segment_out.stem}_continuation_only{segment_out.suffix}"
        )
        continuation_path.write_bytes(b"continuation")
        return subprocess.CompletedProcess([], 0)

    result = extend_dialogue_clip_from_remaining_text(
        "f_010",
        source,
        {
            "dialogue_text": dialogue,
            "extension_count": 2,
            "extension_dialogue_chunk_word_count": 6,
            "extension_dialogue_chunk_count": 3,
            "ending_phrase": "twentythree twentyfour",
            "single_turn_max_duration_sec": 31.0,
        },
        context=_context(
            tmp_path,
            log_warn=warnings.append,
            transcribe_video_audio=transcribe_video_audio,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            dialogue_completion_after_transcript=dialogue_completion_after_transcript,
            extend_video_clip_from_tail=extend_video_clip_from_tail,
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=6,
        dry_run=False,
    )

    rows = json.loads((tmp_path / "transcripts" / "f_010_dialogue_extension.json").read_text(encoding="utf-8"))
    assert result is not None
    assert result.returncode == 0
    assert result.dialogue_complete is False
    assert result.dialogue_stop_reason == "extension_limit"
    assert len(prompts) == 2
    assert rows[-1]["completion"]["is_green"] is False
    assert "next_prompt" not in rows[-1]
    assert "single dialogue turn cap (31s)" in warnings[-1]


def test_extend_dialogue_clip_skips_extension_when_transcription_fails(tmp_path) -> None:
    """O17: a failed transcription (None) must not re-prompt the full dialogue."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "final.mp4"
    warnings: list[str] = []
    extend_calls: list[tuple] = []

    result = extend_dialogue_clip_from_remaining_text(
        "f_011",
        source,
        {"dialogue_text": "already spoken line", "extension_count": 2},
        context=_context(
            tmp_path,
            log_warn=warnings.append,
            transcribe_video_audio=lambda frame_id, source_path, *, dry_run: None,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            dialogue_completion_after_transcript=lambda dialogue, transcript, *, ending_phrase: {
                "is_green": False,
                "status": "needs_extension",
                "remaining_dialogue": dialogue,
            },
            extend_video_clip_from_tail=lambda *args: extend_calls.append(args) or subprocess.CompletedProcess([], 0),
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=4,
        dry_run=False,
    )

    rows = json.loads(
        (tmp_path / "transcripts" / "f_011_dialogue_extension.json").read_text(encoding="utf-8")
    )
    assert result is not None
    assert result.returncode == 0
    assert result.dialogue_complete is False
    assert result.dialogue_stop_reason == "transcription_failed"
    assert extend_calls == []  # no re-prompt of dialogue that may already be spoken
    assert rows[0]["transcription_failed"] is True
    assert any("transcription failed" in message and "skipping dialogue extension" in message for message in warnings)
    assert out_path.read_bytes() == b"video"  # clip kept as-is


def test_extend_dialogue_clip_returns_extension_failure_and_writes_audit(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    out_path = tmp_path / "failed.mp4"
    failure = subprocess.CompletedProcess(["extend"], 2, stdout="", stderr="failed")

    result = extend_dialogue_clip_from_remaining_text(
        "f_004",
        source,
        {"dialogue_text": "not done", "extension_count": 1},
        context=_context(
            tmp_path,
            dialogue_completion_after_transcript=lambda dialogue, transcript, *, ending_phrase: {
                "is_green": False,
                "status": "needs_extension",
                "remaining_dialogue": "not done",
            },
            extend_video_clip_from_tail=lambda *args: failure,
        ),
        fallback_prompt="fallback",
        original_dialogue_text="",
        duration=7,
        out_path=out_path,
        max_segments_cap=4,
        dry_run=False,
    )

    audit_path = tmp_path / "transcripts" / "f_004_dialogue_extension.json"
    assert result is failure
    assert json.loads(audit_path.read_text(encoding="utf-8"))[0]["remaining_dialogue"] == "not done"
