"""Whisper dialogue-completion pass for ensemble-rendered clips.

Northstar ``clip_handler`` → "whisper check dialogue": a clip whose authored
dialogue was cut short is transcribed, re-prompted for only the words that
were never spoken, extended from its own last three seconds, and spliced back
into one continuous take.

That loop is not reimplemented here. It is the phase-6 machinery the legacy
orchestrator already drives (``whisper_check`` for the transcript tracking,
``phase6_dialogue_extension`` for the check→extend→recheck loop,
``phase6_video_stitching`` for the 3s tail trim and concat), reached through
the ``phase6_video_extension`` facade. What the native runtime lacks is the
dependency contexts those helpers take: ``phase_6_video`` builds them from its
module-global run config, which the ensemble never initializes. So this module
builds the same contexts from a project directory, and adds the one policy the
runtime needs on top — a clip that cannot be verified is left exactly as it
rendered and is explicitly reported as unverified, never as dialogue-complete.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from media.ffmpeg_runner import run_ffmpeg, run_ffprobe
from pipeline import (
    phase6_video_clips,
    phase6_video_extension,
    phase6_video_media,
    phase6_video_transcription,
    whisper_check,
)
from pipeline.graph.runtime_state import project_relative_path
from pipeline.runtime.streaming import _stream_subprocess


DialogueExtensionContext = phase6_video_extension.DialogueExtensionContext

_SKILLS_DIR = Path(__file__).resolve().parents[1] / "agent" / "skills"


def _default_log(message: str, *_args: Any) -> None:
    print(f"[dialogue] {str(message).strip()}", flush=True)


@dataclass(frozen=True)
class ClipDialogueOutcome:
    """What the dialogue-completion pass did to one rendered clip.

    ``video_path`` always names a clip that exists on disk: the merged take
    when the pass extended, the untouched render otherwise.
    """

    status: str
    video_path: Path
    segments: int = 0
    detail: str = ""

    @property
    def extended(self) -> bool:
        return self.status == "extended"


def build_dialogue_extension_context(
    project_dir: Path,
    *,
    log: Callable[..., None] = _default_log,
    skills_dir: Path | None = None,
) -> DialogueExtensionContext:
    """Assemble the phase-6 dialogue-extension dependency contract.

    Mirrors ``phase_6_video._phase6_dialogue_extension_context`` — same helper
    modules, same call shapes — with the module-global run config replaced by
    an explicit project dir. Extension still travels through the
    ``sw_extend_video`` skill so ensemble and legacy runs share one Grok
    video-extend transport instead of growing a second one.
    """
    skills = Path(skills_dir or _SKILLS_DIR)
    media_context = phase6_video_media.VideoMediaContext(
        run_ffmpeg=run_ffmpeg,
        run_ffprobe=run_ffprobe,
    )
    clip_context = phase6_video_clips.VideoClipContext(
        project_dir=project_dir,
        skills_dir=skills,
        env={**os.environ, "PROJECT_DIR": str(project_dir), "SKILLS_DIR": str(skills)},
        stream_subprocess=_stream_subprocess,
        log=log,
        log_warn=log,
    )

    def extract_video_audio(
        source_path: Path, audio_path: Path, *, dry_run: bool = False
    ) -> subprocess.CompletedProcess:
        return phase6_video_media.extract_video_audio(
            source_path,
            audio_path,
            context=media_context,
            dry_run=dry_run,
        )

    def extract_video_tail(
        source_path: Path, tail_path: Path, *, dry_run: bool = False
    ) -> subprocess.CompletedProcess:
        return phase6_video_media.extract_video_tail(
            source_path,
            tail_path,
            context=media_context,
            tail_seconds=whisper_check.VIDEO_EXTENSION_TAIL_SECONDS,
            dry_run=dry_run,
        )

    def extend_video_clip(
        frame_id: str,
        video_path: Path,
        prompt: str,
        duration: int,
        out_path: Path,
        dry_run: bool,
    ) -> subprocess.CompletedProcess | None:
        return phase6_video_clips.extend_video_clip(
            frame_id,
            video_path,
            prompt,
            duration,
            out_path,
            context=clip_context,
            dry_run=dry_run,
        )

    transcription_context = phase6_video_transcription.VideoTranscriptionContext(
        log_warn=log,
        extract_video_audio=extract_video_audio,
        file_to_data_uri=phase6_video_media.file_to_data_uri,
    )
    stitching_context = phase6_video_extension.VideoStitchingContext(
        run_ffmpeg=run_ffmpeg,
        extract_video_tail=extract_video_tail,
        extend_video_clip=extend_video_clip,
    )

    def transcribe_video_audio(
        frame_id: str, source_video_path: Path, *, dry_run: bool = False
    ) -> str | None:
        return phase6_video_transcription.transcribe_video_audio(
            frame_id,
            source_video_path,
            context=transcription_context,
            enabled=whisper_check.VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED,
            provider=whisper_check.VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER,
            model=whisper_check.VIDEO_DIALOGUE_TRANSCRIPTION_MODEL,
            dry_run=dry_run,
        )

    def extend_video_clip_from_tail(
        frame_id: str,
        source_video_path: Path,
        prompt: str,
        duration: int,
        out_path: Path,
        dry_run: bool,
    ) -> subprocess.CompletedProcess | None:
        return phase6_video_extension.extend_clip_from_tail(
            frame_id,
            source_video_path,
            prompt,
            duration,
            out_path,
            context=stitching_context,
            tail_seconds=whisper_check.VIDEO_EXTENSION_TAIL_SECONDS,
            dry_run=dry_run,
        )

    return DialogueExtensionContext(
        project_dir=project_dir,
        log_ok=log,
        log_warn=log,
        transcribe_video_audio=transcribe_video_audio,
        dialogue_transcription_can_track=whisper_check.dialogue_transcription_can_track,
        dialogue_completion_after_transcript=whisper_check.dialogue_completion_after_transcript,
        extend_video_clip_from_tail=extend_video_clip_from_tail,
        project_relative_path=project_relative_path,
    )


def complete_clip_dialogue(
    frame_id: str,
    clip_path: Path,
    dialogue_text: str,
    *,
    project_dir: Path,
    motion_prompt: str = "",
    extension_prompts: Sequence[str] = (),
    extension_durations: Sequence[float] = (),
    clip_seconds: float | None = None,
    context: DialogueExtensionContext | None = None,
    log: Callable[..., None] = _default_log,
    dry_run: bool = False,
) -> ClipDialogueOutcome:
    """Check a rendered clip's spoken dialogue and extend it when it fell short.

    This never raises. Transcription is the only evidence of what was actually
    spoken, so without it the pass stands down rather than re-prompting
    dialogue that may already be in the clip (duplicated audio is worse than a
    short take). The outcome remains ``unverified``/``incomplete`` so callers
    cannot mistake a usable video file for a completed spoken performance.
    """
    if not whisper_check.clean_dialogue_for_tracking(dialogue_text):
        return ClipDialogueOutcome("skipped:no_dialogue", clip_path)
    if not whisper_check.dialogue_transcription_can_track(dry_run=dry_run):
        log(f"  {frame_id}: dialogue check skipped — transcription unavailable")
        return ClipDialogueOutcome("unverified", clip_path, detail="transcription unavailable")
    if not clip_path.exists():
        return ClipDialogueOutcome("skipped:missing_clip", clip_path)

    try:
        plan = phase6_video_extension.build_transcript_dialogue_extension_plan(
            dialogue_text=dialogue_text,
            fallback_prompt=motion_prompt,
            segment_seconds=whisper_check.VIDEO_EXTENSION_SEGMENT_SECONDS,
            primary_clip_seconds=clip_seconds,
        )
        if not plan:
            return ClipDialogueOutcome("skipped:no_dialogue", clip_path)
        authored_extensions = [
            str(prompt).strip()
            for prompt in extension_prompts
            if str(prompt).strip()
        ]
        if authored_extensions:
            plan["extension_prompts"] = authored_extensions
        authored_durations: list[float] = []
        for duration in extension_durations:
            try:
                seconds = float(duration)
            except (TypeError, ValueError):
                continue
            if seconds > 0:
                authored_durations.append(min(10.0, seconds))
        if authored_durations:
            plan["extension_durations"] = authored_durations

        base = context or build_dialogue_extension_context(project_dir, log=log)
        out_path = clip_path.with_name(f"{clip_path.stem}_extended{clip_path.suffix}")
        segments = 0

        def counted_extend(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess | None:
            nonlocal segments
            segments += 1
            return base.extend_video_clip_from_tail(*args, **kwargs)

        def copy_merged(source: Path, destination: Path) -> Any:
            # The loop mirrors its working clip to out_path even when the very
            # first transcript came back green. Gating that copy on real
            # extension work is what keeps a complete clip literally
            # untouched — no duplicate artifact for the runtime to restamp.
            if not segments:
                return None
            return shutil.copy2(source, destination)

        result = phase6_video_extension.verify_and_extend_dialogue_clip(
            frame_id,
            clip_path,
            plan,
            context=dataclasses.replace(
                base,
                extend_video_clip_from_tail=counted_extend,
                copy_file=copy_merged,
            ),
            fallback_prompt=motion_prompt,
            original_dialogue_text=dialogue_text,
            duration=int(
                plan.get("extension_segment_duration_sec")
                or whisper_check.VIDEO_EXTENSION_SEGMENT_SECONDS
            ),
            out_path=out_path,
            max_segments_cap=whisper_check.VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS,
            dry_run=dry_run,
        )
    except Exception as exc:  # noqa: BLE001 - a dialogue check must not fail a beat
        log(f"  {frame_id}: dialogue check errored ({type(exc).__name__}) — keeping the rendered clip")
        return ClipDialogueOutcome("failed", clip_path, detail=str(exc))

    if result is not None and result.returncode != 0:
        log(
            f"  {frame_id}: dialogue extension failed (exit={result.returncode}) "
            "— keeping the rendered clip"
        )
        return ClipDialogueOutcome(
            "failed",
            clip_path,
            segments=segments,
            detail=str(getattr(result, "stderr", "") or "").strip()[:300],
        )
    if result is not None and getattr(result, "dialogue_complete", None) is False:
        stop_reason = str(getattr(result, "dialogue_stop_reason", "") or "").strip()
        completion = getattr(result, "dialogue_completion", None)
        status = str(completion.get("status") or "") if isinstance(completion, dict) else ""
        detail = ": ".join(part for part in (stop_reason, status) if part)
        log(
            f"  {frame_id}: dialogue remains incomplete after {segments} extension "
            f"segment(s) — keeping the rendered clip"
        )
        return ClipDialogueOutcome(
            "incomplete",
            clip_path,
            segments=segments,
            detail=detail or "final transcript did not cover authored dialogue",
        )
    if not segments:
        return ClipDialogueOutcome("complete", clip_path)
    if not out_path.exists():
        log(f"  {frame_id}: dialogue extension produced no merged clip — keeping the rendered clip")
        return ClipDialogueOutcome("failed", clip_path, segments=segments, detail="merged clip missing")
    log(f"  {frame_id}: dialogue completed across {segments} extension segment(s)")
    return ClipDialogueOutcome("extended", out_path, segments=segments)


__all__ = [
    "ClipDialogueOutcome",
    "DialogueExtensionContext",
    "build_dialogue_extension_context",
    "complete_clip_dialogue",
]
