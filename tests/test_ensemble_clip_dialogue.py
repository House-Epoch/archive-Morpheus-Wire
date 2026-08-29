"""Northstar clip_handler "whisper check dialogue" wired into the ensemble renderer.

The check/extend/splice loop itself is covered by tests/test_phase6_dialogue_extension.py;
these tests cover the ensemble wiring: which beats pay for the pass, what the
runtime does with a merged take, and that an unverifiable clip never masquerades
as dialogue-complete.
"""
from __future__ import annotations

import asyncio
import dataclasses
import subprocess
from pathlib import Path

from pipeline import whisper_check
from pipeline.ensemble.clip_dialogue import (
    ClipDialogueOutcome,
    DialogueExtensionContext,
    apply_provider_continuations,
    complete_clip_dialogue,
)
from pipeline.graph.v5.models import DialogueLine, NarrativeGraphV5

from tests.test_ensemble_media_runtime import _built_pipeline, _runtime


DIALOGUE = (
    "One two three four five six seven eight nine ten "
    "eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty."
)


def _clip(tmp_path: Path) -> Path:
    path = tmp_path / "video" / "clips" / "f_001.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"mp4:base")
    return path


def _fake_context(
    tmp_path: Path,
    *,
    transcripts: list[str],
    extend_returncode: int = 0,
) -> tuple[DialogueExtensionContext, dict[str, list]]:
    """Dialogue-extension contract with the provider edges stubbed out."""
    calls: dict[str, list] = {"transcribe": [], "extend": []}

    def transcribe(frame_id: str, source: Path, *, dry_run: bool = False) -> str:
        index = min(len(calls["transcribe"]), len(transcripts) - 1)
        calls["transcribe"].append(Path(source))
        return transcripts[index]

    def extend(
        frame_id: str,
        source: Path,
        prompt: str,
        duration: int,
        out_path: Path,
        dry_run: bool,
    ) -> subprocess.CompletedProcess:
        calls["extend"].append(
            {"source": Path(source), "prompt": prompt, "duration": duration, "out": Path(out_path)}
        )
        if extend_returncode == 0:
            # Stand-in for the tail extend + 3s trim + concat: the segment
            # output is always the merged clip so far.
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            Path(out_path).write_bytes(Path(source).read_bytes() + b"+ext")
        return subprocess.CompletedProcess([], extend_returncode, stdout="", stderr="extend failed")

    context = DialogueExtensionContext(
        project_dir=tmp_path,
        log_ok=lambda *_args: None,
        log_warn=lambda *_args: None,
        transcribe_video_audio=transcribe,
        dialogue_transcription_can_track=whisper_check.dialogue_transcription_can_track,
        dialogue_completion_after_transcript=whisper_check.dialogue_completion_after_transcript,
        extend_video_clip_from_tail=extend,
        project_relative_path=lambda project_dir, path: str(path),
    )
    return context, calls


def _allow_tracking(monkeypatch) -> None:
    monkeypatch.setattr(
        whisper_check, "dialogue_transcription_can_track", lambda **_kwargs: True
    )


def test_beat_without_dialogue_pays_nothing(tmp_path: Path) -> None:
    clip = _clip(tmp_path)
    context, calls = _fake_context(tmp_path, transcripts=[""])

    outcome = complete_clip_dialogue(
        "f_001", clip, "   ", project_dir=tmp_path, context=context
    )

    assert outcome.status == "skipped:no_dialogue"
    assert outcome.video_path == clip
    assert not calls["transcribe"]
    assert not calls["extend"]


def test_complete_dialogue_leaves_the_clip_untouched(monkeypatch, tmp_path: Path) -> None:
    _allow_tracking(monkeypatch)
    clip = _clip(tmp_path)
    context, calls = _fake_context(tmp_path, transcripts=[DIALOGUE])

    outcome = complete_clip_dialogue(
        "f_001", clip, DIALOGUE, project_dir=tmp_path, context=context
    )

    assert outcome.status == "complete"
    assert outcome.video_path == clip
    assert clip.read_bytes() == b"mp4:base"
    assert not calls["extend"]
    # No duplicate artifact: the loop's mirror-copy is gated on real work.
    assert not (tmp_path / "video" / "clips" / "f_001_extended.mp4").exists()


def test_incomplete_dialogue_extends_and_merges(monkeypatch, tmp_path: Path) -> None:
    _allow_tracking(monkeypatch)
    clip = _clip(tmp_path)
    context, calls = _fake_context(
        tmp_path,
        transcripts=[
            "One two three four five six seven eight nine ten eleven twelve",
            "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty",
        ],
    )

    outcome = complete_clip_dialogue(
        "f_001",
        clip,
        DIALOGUE,
        project_dir=tmp_path,
        motion_prompt="MOTION:\nMara turns to the window.",
        extension_prompts=(
            "video_prompt format=storyatom.video_prompt.v2 clip=2/2 source=previous_clip_tail\n"
            "action_timeline\n  action_t=0.00-4.00s detail=AUTHORED TAIL ACTION\n",
        ),
        extension_durations=(4.0,),
        clip_seconds=5.0,
        context=context,
    )

    merged = tmp_path / "video" / "clips" / "f_001_extended.mp4"
    assert outcome.status == "extended"
    assert outcome.video_path == merged
    assert outcome.segments == 1
    assert merged.read_bytes() == b"mp4:base+ext"
    # Only the unsaid words are re-prompted, and the extension conditions on
    # the clip that just rendered.
    assert calls["extend"][0]["source"] == clip
    assert calls["extend"][0]["duration"] == 4
    assert "AUTHORED TAIL ACTION" in calls["extend"][0]["prompt"]
    assert "thirteen" in calls["extend"][0]["prompt"]
    # The recheck loop transcribes again after the extension lands.
    assert len(calls["transcribe"]) == 2


def test_provider_duration_window_does_not_block_whisper_repair(
    monkeypatch, tmp_path: Path
) -> None:
    """Overflow stitches must not be treated as typed Story Atom continuations."""
    _allow_tracking(monkeypatch)
    clip = _clip(tmp_path)
    context, calls = _fake_context(
        tmp_path,
        transcripts=[
            "One two three four five six seven eight nine ten eleven twelve",
            DIALOGUE,
        ],
    )
    provider_prompt = (
        "[PROVIDER DURATION WINDOW] Continue the same logical clip from authored "
        "primary t=10.00s through t=12.00s."
    )

    transport = apply_provider_continuations(
        "f_001",
        clip,
        (provider_prompt,),
        (2.0,),
        context=context,
    )
    outcome = complete_clip_dialogue(
        "f_001",
        clip,
        DIALOGUE,
        project_dir=tmp_path,
        motion_prompt="MOTION:\nKeep the phone call going.",
        extension_prompts=(),
        clip_seconds=12.0,
        context=context,
    )

    assert transport.status == "extended"
    assert transport.segments == 1
    assert outcome.status == "extended"
    assert outcome.segments == 1
    assert any("[PROVIDER DURATION WINDOW]" in row["prompt"] for row in calls["extend"])
    assert len(calls["transcribe"]) >= 1
    assert clip.read_bytes().startswith(b"mp4:base+ext")


def test_wave9_extension_prompt_supplies_motion_but_whisper_supplies_words() -> None:
    extension_plan = whisper_check.build_transcript_dialogue_extension_plan(
        dialogue_text=DIALOGUE,
        fallback_prompt="fallback motion",
        primary_clip_seconds=5.0,
    )
    assert extension_plan is not None
    extension_plan["extension_prompts"] = [
        "video_prompt format=storyatom.video_prompt.v2 clip=2/3 source=previous_clip_tail\n"
        "action_timeline\n  action_t=0.00-10.00s detail=FIRST AUTHORED MOTION\n"
        "dialogue_timeline\n  dialogue_t=0.00-5.00s text=OLD SCHEDULED WORDS\n",
        "video_prompt format=storyatom.video_prompt.v2 clip=3/3 source=previous_clip_tail\n"
        "action_timeline\n  action_t=0.00-4.00s detail=SECOND AUTHORED MOTION\n"
        "dialogue_timeline\n  dialogue_t=0.00-3.00s text=MORE OLD WORDS\n",
    ]

    first = whisper_check.dialogue_extension_prompt(
        extension_plan,
        "thirteen fourteen fifteen",
        fallback_prompt="fallback motion",
        extension_index=0,
    )
    second = whisper_check.dialogue_extension_prompt(
        extension_plan,
        "sixteen seventeen eighteen",
        fallback_prompt="fallback motion",
        extension_index=1,
    )

    assert "FIRST AUTHORED MOTION" in first
    assert "SECOND AUTHORED MOTION" not in first
    assert "SECOND AUTHORED MOTION" in second
    assert "FIRST AUTHORED MOTION" not in second
    assert "OLD SCHEDULED WORDS" not in first
    assert "MORE OLD WORDS" not in second
    assert "thirteen fourteen fifteen" in first
    assert "sixteen seventeen eighteen" in second


def test_extension_loop_is_bounded_when_the_transcript_stalls(
    monkeypatch, tmp_path: Path
) -> None:
    _allow_tracking(monkeypatch)
    clip = _clip(tmp_path)
    # A transcript that never advances past the first words: the loop must be
    # bounded by the plan's own segment budget rather than spending forever.
    context, calls = _fake_context(tmp_path, transcripts=["One two three"])

    outcome = complete_clip_dialogue(
        "f_001", clip, DIALOGUE, project_dir=tmp_path, clip_seconds=5.0, context=context
    )

    assert outcome.status == "incomplete"
    assert outcome.video_path == clip
    assert 0 < len(calls["extend"]) <= whisper_check.VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS


def test_unavailable_transcription_keeps_the_clip_unverified(
    monkeypatch, tmp_path: Path
) -> None:
    # Pin the probe to False rather than leaning on it being the default. A
    # developer machine or CI image with a transcription provider configured
    # would otherwise flip this outcome to complete/extended and the degrade
    # path would stop being tested without anyone noticing.
    monkeypatch.setattr(
        whisper_check, "dialogue_transcription_can_track", lambda **_kwargs: False
    )
    clip = _clip(tmp_path)
    context, calls = _fake_context(tmp_path, transcripts=[""])

    outcome = complete_clip_dialogue(
        "f_001", clip, DIALOGUE, project_dir=tmp_path, context=context
    )

    assert outcome.status == "unverified"
    assert outcome.video_path == clip
    assert not calls["transcribe"]
    assert clip.read_bytes() == b"mp4:base"


def test_transient_transcription_failure_preserves_clip_for_verification_retry(
    monkeypatch, tmp_path: Path
) -> None:
    _allow_tracking(monkeypatch)
    clip = _clip(tmp_path)
    context, calls = _fake_context(tmp_path, transcripts=[None])  # type: ignore[list-item]

    outcome = complete_clip_dialogue(
        "f_001", clip, DIALOGUE, project_dir=tmp_path, context=context
    )

    assert outcome.status == "unverified"
    assert outcome.detail.startswith("transcription_failed")
    assert outcome.video_path == clip
    assert not calls["extend"]
    assert clip.read_bytes() == b"mp4:base"


def test_failed_extension_keeps_the_rendered_clip(monkeypatch, tmp_path: Path) -> None:
    _allow_tracking(monkeypatch)
    clip = _clip(tmp_path)
    context, _calls = _fake_context(
        tmp_path,
        transcripts=["One two three four five"],
        extend_returncode=9,
    )

    outcome = complete_clip_dialogue(
        "f_001", clip, DIALOGUE, project_dir=tmp_path, clip_seconds=5.0, context=context
    )

    assert outcome.status == "failed"
    assert outcome.video_path == clip
    assert clip.read_bytes() == b"mp4:base"


def test_transcription_error_never_escapes(monkeypatch, tmp_path: Path) -> None:
    _allow_tracking(monkeypatch)
    clip = _clip(tmp_path)
    context, _calls = _fake_context(tmp_path, transcripts=[""])

    def _raise(*_args, **_kwargs):
        raise RuntimeError("ffmpeg is not installed")

    outcome = complete_clip_dialogue(
        "f_001",
        clip,
        DIALOGUE,
        project_dir=tmp_path,
        clip_seconds=5.0,
        context=dataclasses.replace(context, transcribe_video_audio=_raise),
    )

    assert outcome.status == "failed"
    assert outcome.video_path == clip


# ── runtime wiring ──────────────────────────────────────────────────────


def _pipeline_with_dialogue(tmp_path: Path):
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    graph.dialogue.append(
        DialogueLine(dialogue_id="dlg_beat", speaker_id="cast_mara", text=DIALOGUE)
    )
    for beat in graph.beats:
        beat.dialogue_ids = ["dlg_beat"]
    pipeline._save_graph()
    return pipeline


def _render_clips(pipeline):
    runtime = _runtime(pipeline)
    asyncio.run(runtime.render_references())
    asyncio.run(runtime.render_frames())
    return asyncio.run(runtime.render_clips())


def test_render_clips_swaps_in_the_merged_take(monkeypatch, tmp_path: Path) -> None:
    import pipeline.ensemble.clip_dialogue as clip_dialogue

    def _extended(frame_id, clip_path, dialogue_text, **_kwargs):
        merged = Path(clip_path).with_name(f"{Path(clip_path).stem}_extended.mp4")
        merged.write_bytes(b"mp4:merged")
        return ClipDialogueOutcome("extended", merged, segments=2)

    monkeypatch.setattr(clip_dialogue, "complete_clip_dialogue", _extended)
    pipeline = _pipeline_with_dialogue(tmp_path)

    report = _render_clips(pipeline)

    assert not report.failures
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    for clip in graph.video_clips:
        artifact = pipeline.project_dir / clip.video_artifact_id
        # The merged take lands at the canonical clip path, so nothing
        # downstream needs a second path rule.
        assert artifact.read_bytes() == b"mp4:merged"
        assert list(artifact.parent.glob(f"{artifact.stem}_replaced_*.mp4"))
    for beat in graph.beats:
        assert beat.clip.status == "complete"
    assert any("dialogue completed" in note for note in report.notes)


def test_render_clips_keeps_dialogue_in_review_when_the_check_explodes(
    monkeypatch, tmp_path: Path
) -> None:
    import pipeline.ensemble.clip_dialogue as clip_dialogue

    def _explode(*_args, **_kwargs):
        raise RuntimeError("whisper host unreachable")

    monkeypatch.setattr(clip_dialogue, "complete_clip_dialogue", _explode)
    pipeline = _pipeline_with_dialogue(tmp_path)

    report = _render_clips(pipeline)

    assert report.failures
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    assert graph.video_clips
    for beat in graph.beats:
        assert beat.clip.status == "failed"
    assert all(clip.status == "failed" for clip in graph.video_clips)
    assert any("dialogue check failed" in note for note in report.notes)


def test_render_clips_keeps_no_progress_extension_in_review(
    monkeypatch, tmp_path: Path
) -> None:
    import pipeline.ensemble.clip_dialogue as clip_dialogue

    def _incomplete(frame_id, clip_path, dialogue_text, **_kwargs):
        return ClipDialogueOutcome(
            "incomplete",
            Path(clip_path),
            segments=1,
            detail="no_transcript_progress: needs_extension",
        )

    monkeypatch.setattr(clip_dialogue, "complete_clip_dialogue", _incomplete)
    pipeline = _pipeline_with_dialogue(tmp_path)

    report = _render_clips(pipeline)

    assert report.failures
    graph = NarrativeGraphV5.model_validate_json(
        pipeline.graph_path.read_text(encoding="utf-8")
    )
    assert all(beat.clip.status == "failed" for beat in graph.beats)
    assert all(clip.status == "failed" for clip in graph.video_clips)
    assert not report.completed


def test_render_clips_skips_the_pass_for_beats_without_dialogue(
    monkeypatch, tmp_path: Path
) -> None:
    import pipeline.ensemble.clip_dialogue as clip_dialogue

    calls: list[str] = []

    def _record(frame_id, *_args, **_kwargs):
        calls.append(frame_id)
        raise AssertionError("dialogue pass must not run for a silent beat")

    monkeypatch.setattr(clip_dialogue, "complete_clip_dialogue", _record)
    pipeline = _built_pipeline(tmp_path)

    report = _render_clips(pipeline)

    assert not report.failures
    assert not calls
    assert not any("dialogue" in note for note in report.notes)
