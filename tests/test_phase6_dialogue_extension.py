from __future__ import annotations

import json
import subprocess

from pipeline.phase6_dialogue_extension import (
    DialogueExtensionContext,
    extend_dialogue_clip_from_remaining_text,
    first_dialogue_extension_plan,
    write_dialogue_extension_audit,
)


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
    assert first_dialogue_extension_plan({"dialogue_extension_plans": [first]}) is None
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
        if transcript == "complete transcript":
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
    assert out_path.read_bytes() == b"segment"
    assert extend_calls[0]["segment_out"] == segment_path
    assert "final words" in extend_calls[0]["prompt"]
    assert "Already spoken/transcribed so far: partial transcript" in extend_calls[0]["prompt"]
    assert [row["segment_index"] for row in json.loads(audit_path.read_text(encoding="utf-8"))] == [0, 1]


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
