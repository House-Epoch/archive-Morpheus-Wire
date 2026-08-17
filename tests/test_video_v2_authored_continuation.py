"""Video v2 continuation is semantic clip content, not only dialogue repair."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

from pipeline.ensemble.clip_dialogue import complete_clip_dialogue


V2_PROMPT = """[VIDEO CONDITIONING INSTRUCTION]
[CONTINUATION WINDOW] Continue this authored logical clip.
[CONTINUATION MOTION / VISIBLE PERFORMANCE]
Hold the reaction and continue the same movement.
"""


def _context(calls: list[tuple]):
    def extend(frame_id, source, prompt, duration, out_path, dry_run):
        calls.append(("extend", frame_id, source.name, duration, prompt))
        if not dry_run:
            ordinal = sum(1 for row in calls if row[0] == "extend")
            out_path.write_bytes(source.read_bytes() + f"|ext{ordinal}:{duration}".encode())
        return subprocess.CompletedProcess([], 0, "", "")

    def transcribe(frame_id, source, *, dry_run=False):
        calls.append(("transcribe", frame_id, source.read_bytes() if source.exists() else b""))
        return "Lyra: We are still here."

    return SimpleNamespace(
        extend_video_clip_from_tail=extend,
        dialogue_transcription_can_track=lambda *, dry_run=False: True,
        transcribe_video_audio=transcribe,
        dialogue_completion_after_transcript=lambda expected, transcript, **kwargs: {
            "is_green": True,
            "status": "green",
            "remaining_dialogue": "",
        },
    )


def test_silent_v2_continuation_runs_even_without_dialogue(tmp_path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"base")
    calls: list[tuple] = []

    outcome = complete_clip_dialogue(
        "frame_001",
        clip,
        "",
        project_dir=tmp_path,
        extension_prompts=(V2_PROMPT, V2_PROMPT),
        extension_durations=(10.0, 4.0),
        context=_context(calls),
    )

    assert outcome.status == "extended"
    assert outcome.segments == 2
    assert [row[0] for row in calls] == ["extend", "extend"]
    assert [row[3] for row in calls] == [10, 4]
    assert clip.read_bytes() == b"base|ext1:10|ext2:4"


def test_v2_continuation_runs_before_whisper_even_when_primary_dialogue_is_complete(tmp_path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"base")
    calls: list[tuple] = []

    outcome = complete_clip_dialogue(
        "frame_001",
        clip,
        "cast_lyra: We are still here.",
        project_dir=tmp_path,
        extension_prompts=(V2_PROMPT,),
        extension_durations=(5.0,),
        context=_context(calls),
    )

    assert outcome.status == "extended"
    assert outcome.segments == 1
    assert [row[0] for row in calls] == ["extend", "transcribe"]
    assert calls[-1][2] == b"base|ext1:5"
    assert clip.read_bytes() == b"base|ext1:5"


def test_legacy_extension_prompt_keeps_fallback_semantics_without_dialogue(tmp_path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"base")
    calls: list[tuple] = []

    outcome = complete_clip_dialogue(
        "frame_001",
        clip,
        "",
        project_dir=tmp_path,
        extension_prompts=("legacy fallback motion",),
        extension_durations=(5.0,),
        context=_context(calls),
    )

    assert outcome.status == "skipped:no_dialogue"
    assert calls == []
    assert clip.read_bytes() == b"base"
