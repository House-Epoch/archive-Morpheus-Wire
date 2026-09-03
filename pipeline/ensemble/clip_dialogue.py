"""Whisper verification and authored continuation transport for rendered clips.

Story Atom Video v2 makes continuation a semantic part of the logical clip. An
authored v2 extension is therefore an obligation even when it contains no speech
or when the primary request already spoke every line. Morpheus first executes
those required continuation segments exactly once, stitches them into the
canonical clip, and only then uses Whisper to verify spoken coverage.

Legacy clip extension prompts retain their historical meaning: they are motion
preprompts available to the transcript-driven repair loop and run only when
Whisper says canonical dialogue is still missing. Story Atom v2 authored
transport segments carry an explicit ``[CONTINUATION WINDOW]`` marker; callers
may also force the same semantics with ``authored_extensions_required=True``.
Morpheus provider-window overflow uses ``[PROVIDER DURATION WINDOW]`` instead and
must not take the typed-v2 path, or Whisper repair is skipped after the stitch.
"""

from __future__ import annotations

import dataclasses
import logging
import math
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from media.ffmpeg_runner import run_ffmpeg, run_ffprobe
from pipeline.storyatom.packages.clip_transport import provider_request_seconds
from pipeline import (
    phase6_video_clips,
    phase6_video_extension,
    phase6_video_media,
    phase6_video_transcription,
    whisper_check,
)
from pipeline.runtime.streaming import _stream_subprocess


DialogueExtensionContext = phase6_video_extension.DialogueExtensionContext
LOGGER = logging.getLogger(__name__)

_SKILLS_DIR = Path(__file__).resolve().parents[1] / "agent" / "skills"
_V2_CONTINUATION_MARKER = "[CONTINUATION WINDOW]"



def project_relative_path(project_dir: str | Path, path_value: str | Path | None) -> str | None:
    """Convert a path to a project-relative POSIX string when possible."""
    if path_value is None:
        return None
    path = Path(path_value)
    if not path.is_absolute():
        return path.as_posix()
    try:
        return path.relative_to(Path(project_dir)).as_posix()
    except ValueError:
        return str(path)


def _default_log(message: str, *_args: Any) -> None:
    print(f"[dialogue] {str(message).strip()}", flush=True)


@dataclass(frozen=True)
class ClipDialogueOutcome:
    """What continuation/verification did to one rendered logical clip."""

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
    """Assemble phase-6 continuation/transcription dependencies for one project."""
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


def trim_clip_to_logical_seconds(
    clip_path: Path,
    logical_s: float,
    *,
    dry_run: bool = False,
    run_ffmpeg_fn: Callable[..., Any] | None = None,
    run_ffprobe_fn: Callable[..., Any] | None = None,
) -> None:
    """Cut provider-integer overshoot so physical duration matches Story Atom."""
    if dry_run or logical_s <= 0:
        return
    if not clip_path.is_file() or clip_path.stat().st_size <= 0:
        return
    probe = run_ffprobe_fn or run_ffprobe
    encode = run_ffmpeg_fn or run_ffmpeg
    try:
        result = probe(
            [
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(clip_path),
            ],
            step_label="logical duration trim probe",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        # Transport completion must survive a replica missing optional media
        # tools. Keep the valid merged clip and surface a bounded warning.
        LOGGER.warning(
            "logical_duration_trim_probe_unavailable clip=%s error_type=%s",
            clip_path,
            type(exc).__name__,
        )
        return
    try:
        physical = float((result.stdout or "").strip() or 0.0)
    except (TypeError, ValueError):
        return
    if physical <= logical_s + 0.05:
        return
    staged = clip_path.with_name(f"{clip_path.stem}.logical-trim{clip_path.suffix}")
    try:
        encode(
            [
                "-y",
                "-i",
                str(clip_path),
                "-t",
                f"{logical_s:.3f}",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(staged),
            ],
            step_label="logical duration trim",
        )
    except (OSError, subprocess.SubprocessError) as exc:
        LOGGER.warning(
            "logical_duration_trim_unavailable clip=%s error_type=%s",
            clip_path,
            type(exc).__name__,
        )
        return
    if staged.is_file() and staged.stat().st_size > 0:
        shutil.move(str(staged), str(clip_path))


def _authored_extension_duration(value: Any) -> int:
    """Integer seconds xAI will accept for one logical continuation window."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = float(whisper_check.VIDEO_EXTENSION_SEGMENT_SECONDS)
    return provider_request_seconds(seconds)


def _run_authored_extensions(
    frame_id: str,
    clip_path: Path,
    prompts: Sequence[str],
    durations: Sequence[float],
    *,
    context: DialogueExtensionContext,
    log: Callable[..., None],
    dry_run: bool,
    logical_base_s: float = 0.0,
) -> tuple[int, str]:
    """Execute every required v2 continuation segment regardless of speech state."""
    authored = [str(prompt or "").strip() for prompt in prompts if str(prompt or "").strip()]
    if not authored:
        return 0, ""
    current = clip_path
    segments = 0
    cursor = float(logical_base_s)
    for index, prompt in enumerate(authored):
        duration_value: Any = (
            durations[index]
            if index < len(durations)
            else whisper_check.VIDEO_EXTENSION_SEGMENT_SECONDS
        )
        try:
            logical = float(duration_value)
        except (TypeError, ValueError):
            logical = float(whisper_check.VIDEO_EXTENSION_SEGMENT_SECONDS)
        duration = _authored_extension_duration(logical)
        out_path = clip_path.with_name(
            f"{clip_path.stem}_authored_ext{index + 1:02d}{clip_path.suffix}"
        )
        try:
            result = context.extend_video_clip_from_tail(
                frame_id,
                current,
                prompt,
                duration,
                out_path,
                dry_run,
            )
        except Exception as exc:  # noqa: BLE001
            return (
                segments,
                f"authored continuation {index + 1} errored: {type(exc).__name__}: {exc}",
            )
        if result is not None and result.returncode != 0:
            detail = str(getattr(result, "stderr", "") or "").strip()[:300]
            return (
                segments,
                f"authored continuation {index + 1} failed: "
                f"{detail or f'exit {result.returncode}'}",
            )
        if not dry_run and (not out_path.is_file() or out_path.stat().st_size <= 0):
            return segments, f"authored continuation {index + 1} produced no merged clip"
        current = out_path
        segments += 1
        cursor += max(logical, 0.0)
        trim_clip_to_logical_seconds(current, cursor, dry_run=dry_run)

    if segments and not dry_run:
        shutil.copy2(current, clip_path)
    log(f"  {frame_id}: applied {segments} authored continuation segment(s)")
    return segments, ""


def _verify_completed_dialogue(
    frame_id: str,
    clip_path: Path,
    dialogue_text: str,
    *,
    context: DialogueExtensionContext,
    segments: int,
    log: Callable[..., None],
    dry_run: bool,
) -> ClipDialogueOutcome:
    """Verify a completed v2 logical clip without authoring further motion."""
    expected = whisper_check.clean_dialogue_for_tracking(dialogue_text)
    if not expected:
        return ClipDialogueOutcome(
            "extended" if segments else "skipped:no_dialogue",
            clip_path,
            segments=segments,
        )
    if not context.dialogue_transcription_can_track(dry_run=dry_run):
        log(f"  {frame_id}: dialogue check skipped — transcription unavailable")
        return ClipDialogueOutcome(
            "unverified",
            clip_path,
            segments=segments,
            detail="transcription unavailable after authored continuation",
        )
    try:
        transcript = context.transcribe_video_audio(frame_id, clip_path, dry_run=dry_run)
    except Exception as exc:  # noqa: BLE001
        return ClipDialogueOutcome(
            "unverified",
            clip_path,
            segments=segments,
            detail=(
                "transcription errored after authored continuation: "
                f"{type(exc).__name__}: {exc}"
            ),
        )
    if transcript is None:
        return ClipDialogueOutcome(
            "unverified",
            clip_path,
            segments=segments,
            detail="transcription failed after authored continuation",
        )
    try:
        completion = context.dialogue_completion_after_transcript(
            dialogue_text,
            transcript,
            ending_phrase=whisper_check.default_dialogue_ending_phrase(dialogue_text),
        )
    except Exception as exc:  # noqa: BLE001
        return ClipDialogueOutcome(
            "unverified",
            clip_path,
            segments=segments,
            detail=f"dialogue comparison errored: {type(exc).__name__}: {exc}",
        )
    if bool(completion.get("is_green")):
        log(
            f"  {frame_id}: authored continuation complete; dialogue verification green"
        )
        return ClipDialogueOutcome(
            "extended" if segments else "complete",
            clip_path,
            segments=segments,
        )
    status = str(completion.get("status") or "needs_extension")
    remaining = str(completion.get("remaining_dialogue") or "").strip()
    detail = status + (f": remaining={remaining}" if remaining else "")
    log(
        f"  {frame_id}: authored continuation rendered but dialogue remains "
        f"incomplete ({status})"
    )
    return ClipDialogueOutcome(
        "incomplete", clip_path, segments=segments, detail=detail
    )


def apply_provider_continuations(
    frame_id: str,
    clip_path: Path,
    prompts: Sequence[str],
    durations: Sequence[float] = (),
    *,
    context: DialogueExtensionContext | None = None,
    project_dir: Path | None = None,
    log: Callable[..., None] = _default_log,
    dry_run: bool = False,
    logical_base_s: float = 0.0,
) -> ClipDialogueOutcome:
    """Apply Morpheus transport continuations, then leave dialogue QA to its own path.

    Primary overflow above one Grok request is a provider-window stitch, not a
    Story Atom authored extension. Marking it with ``[CONTINUATION WINDOW]``
    made ``complete_clip_dialogue`` treat it as typed v2 and refuse Whisper
    repair after the stitch — live 12s/14s clips rendered but failed closed on
    remaining dialogue.
    """
    if not clip_path.exists() and not dry_run:
        return ClipDialogueOutcome("skipped:missing_clip", clip_path)
    try:
        base = context or build_dialogue_extension_context(
            Path(project_dir or clip_path.parent), log=log
        )
    except Exception as exc:  # noqa: BLE001
        return ClipDialogueOutcome("failed", clip_path, detail=str(exc))
    segments, error = _run_authored_extensions(
        frame_id,
        clip_path,
        prompts,
        durations,
        context=base,
        log=log,
        dry_run=dry_run,
        logical_base_s=logical_base_s,
    )
    if error:
        return ClipDialogueOutcome("failed", clip_path, segments=segments, detail=error)
    return ClipDialogueOutcome(
        "extended" if segments else "skipped:no_dialogue",
        clip_path,
        segments=segments,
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
    logical_base_s: float = 0.0,
    logical_total_s: float | None = None,
    authored_extensions_required: bool = False,
    context: DialogueExtensionContext | None = None,
    log: Callable[..., None] = _default_log,
    dry_run: bool = False,
) -> ClipDialogueOutcome:
    """Complete one clip while keeping legacy and v2 extension semantics distinct."""
    if not clip_path.exists() and not dry_run:
        return ClipDialogueOutcome("skipped:missing_clip", clip_path)

    try:
        base = context or build_dialogue_extension_context(project_dir, log=log)
    except Exception as exc:  # noqa: BLE001
        return ClipDialogueOutcome("failed", clip_path, detail=str(exc))

    authored_extensions = [
        str(prompt or "").strip()
        for prompt in extension_prompts
        if str(prompt or "").strip()
    ]
    typed_v2_extensions = any(
        _V2_CONTINUATION_MARKER in prompt for prompt in authored_extensions
    )
    if authored_extensions and (authored_extensions_required or typed_v2_extensions):
        segments, error = _run_authored_extensions(
            frame_id,
            clip_path,
            authored_extensions,
            extension_durations,
            context=base,
            log=log,
            dry_run=dry_run,
            logical_base_s=logical_base_s,
        )
        if error:
            log(f"  {frame_id}: {error} — keeping the last canonical merged clip")
            return ClipDialogueOutcome(
                "failed", clip_path, segments=segments, detail=error
            )
        if logical_total_s is not None:
            trim_clip_to_logical_seconds(
                clip_path, float(logical_total_s), dry_run=dry_run
            )
        return _verify_completed_dialogue(
            frame_id,
            clip_path,
            dialogue_text,
            context=base,
            segments=segments,
            log=log,
            dry_run=dry_run,
        )

    if not whisper_check.clean_dialogue_for_tracking(dialogue_text):
        return ClipDialogueOutcome("skipped:no_dialogue", clip_path)
    if not base.dialogue_transcription_can_track(dry_run=dry_run):
        log(f"  {frame_id}: dialogue check skipped — transcription unavailable")
        return ClipDialogueOutcome(
            "unverified", clip_path, detail="transcription unavailable"
        )

    try:
        plan = phase6_video_extension.build_transcript_dialogue_extension_plan(
            dialogue_text=dialogue_text,
            fallback_prompt=motion_prompt,
            segment_seconds=whisper_check.VIDEO_EXTENSION_SEGMENT_SECONDS,
            primary_clip_seconds=clip_seconds,
        )
        if not plan:
            return ClipDialogueOutcome("skipped:no_dialogue", clip_path)
        if authored_extensions:
            plan["extension_prompts"] = authored_extensions

        authored_durations: list[float] = []
        for duration in extension_durations:
            try:
                seconds = float(duration)
            except (TypeError, ValueError):
                continue
            if seconds > 0:
                authored_durations.append(min(15.0, seconds))
        if authored_durations:
            plan["extension_durations"] = authored_durations

        out_path = clip_path.with_name(f"{clip_path.stem}_extended{clip_path.suffix}")
        segments = 0

        def counted_extend(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess | None:
            nonlocal segments
            segments += 1
            return base.extend_video_clip_from_tail(*args, **kwargs)

        def copy_merged(source: Path, destination: Path) -> Any:
            if not segments:
                return None
            return shutil.copy2(source, destination)

        max_segments = max(
            1,
            int(plan.get("extension_count") or 1),
            len(authored_extensions),
            len(authored_durations),
        )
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
            max_segments_cap=max_segments,
            dry_run=dry_run,
        )
    except Exception as exc:  # noqa: BLE001
        log(
            f"  {frame_id}: dialogue check errored ({type(exc).__name__}) — "
            "keeping the rendered clip"
        )
        return ClipDialogueOutcome("failed", clip_path, detail=str(exc))

    if result is not None and result.returncode != 0:
        log(
            f"  {frame_id}: dialogue extension failed (exit={result.returncode}) — "
            "keeping the rendered clip"
        )
        # A provider or ffmpeg continuation that exits non-zero often says
        # nothing on stderr; live 2026-09-02 every failed anime clip carried
        # the empty detail "see transcript audit". Name what the transcript
        # had established before the continuation died.
        stderr_text = str(getattr(result, "stderr", "") or "").strip()[:300]
        completion = getattr(result, "dialogue_completion", None)
        heard = ""
        if isinstance(completion, dict):
            matched = completion.get("matched_word_count")
            total = completion.get("total_word_count")
            if isinstance(matched, int) and isinstance(total, int) and total:
                heard = f"heard {matched}/{total} words before the continuation failed"
        attempted = getattr(result, "dialogue_extensions_attempted", None)
        parts = [
            f"extension_failed exit={result.returncode}",
            heard,
            f"segment {attempted}" if isinstance(attempted, int) else "",
            stderr_text,
        ]
        return ClipDialogueOutcome(
            "failed",
            clip_path,
            segments=segments,
            detail="; ".join(part for part in parts if part),
        )
    if result is not None and getattr(result, "dialogue_complete", None) is False:
        stop_reason = str(
            getattr(result, "dialogue_stop_reason", "") or ""
        ).strip()
        completion = getattr(result, "dialogue_completion", None)
        status = (
            str(completion.get("status") or "")
            if isinstance(completion, dict)
            else ""
        )
        detail = ": ".join(part for part in (stop_reason, status) if part)
        if stop_reason == "transcription_failed":
            log(
                f"  {frame_id}: dialogue transcription was unavailable — preserving "
                "the rendered clip for a verification-only retry"
            )
            return ClipDialogueOutcome(
                "unverified",
                clip_path,
                segments=segments,
                detail=detail or "transcription_failed",
            )
        log(
            f"  {frame_id}: dialogue remains incomplete after {segments} extension "
            "segment(s) — keeping the rendered clip"
        )
        return ClipDialogueOutcome(
            "incomplete",
            clip_path,
            segments=segments,
            detail=detail or "final transcript did not cover authored dialogue",
        )
    if not segments:
        return ClipDialogueOutcome("complete", clip_path)
    if not out_path.exists() and not dry_run:
        log(
            f"  {frame_id}: dialogue extension produced no merged clip — keeping "
            "the rendered clip"
        )
        return ClipDialogueOutcome(
            "failed", clip_path, segments=segments, detail="merged clip missing"
        )
    log(f"  {frame_id}: dialogue completed across {segments} extension segment(s)")
    if logical_total_s is not None:
        trim_clip_to_logical_seconds(out_path, float(logical_total_s), dry_run=dry_run)
    return ClipDialogueOutcome("extended", out_path, segments=segments)


__all__ = [
    "ClipDialogueOutcome",
    "DialogueExtensionContext",
    "apply_provider_continuations",
    "build_dialogue_extension_context",
    "complete_clip_dialogue",
    "trim_clip_to_logical_seconds",
]
