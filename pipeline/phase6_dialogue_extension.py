"""Phase 6 dialogue extension loop helpers."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pipeline import whisper_check


@dataclass(frozen=True)
class DialogueExtensionContext:
    project_dir: Path | None
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    transcribe_video_audio: Callable[..., str]
    dialogue_transcription_can_track: Callable[..., bool]
    dialogue_completion_after_transcript: Callable[..., dict[str, Any]]
    extend_video_clip_from_tail: Callable[..., subprocess.CompletedProcess | None]
    project_relative_path: Callable[[Path, Path], str]
    copy_file: Callable[[Path, Path], Any] = shutil.copy2


def write_dialogue_extension_audit(
    frame_id: str,
    out_path: Path,
    audit_rows: list[dict[str, Any]],
    *,
    dry_run: bool = False,
) -> None:
    if dry_run or not audit_rows:
        return
    audit_path = out_path.parent / "transcripts" / f"{frame_id}_dialogue_extension.json"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit_rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def dialogue_extension_prompt(
    extension_plan: dict[str, Any],
    remaining_dialogue: str,
    *,
    fallback_prompt: str,
    transcript: str = "",
) -> str:
    return whisper_check.dialogue_extension_prompt(
        extension_plan,
        remaining_dialogue,
        fallback_prompt=fallback_prompt,
        transcript=transcript,
    )


def extend_dialogue_clip_from_remaining_text(
    frame_id: str,
    source_video_path: Path,
    extension_plan: dict[str, Any],
    *,
    context: DialogueExtensionContext,
    fallback_prompt: str,
    original_dialogue_text: str,
    duration: int,
    out_path: Path,
    max_segments_cap: int,
    dry_run: bool,
) -> subprocess.CompletedProcess | None:
    """Extend dialogue by transcribing generated audio and prompting only unsaid text."""
    authored_dialogue = (
        str(extension_plan.get("dialogue_text") or "").strip()
        or str(original_dialogue_text or "").strip()
    )
    transcription_can_track = context.dialogue_transcription_can_track(dry_run=dry_run)
    try:
        planned_segments = max(1, int(extension_plan.get("extension_count") or 1))
    except (TypeError, ValueError):
        planned_segments = 1
    max_segments = max_segments_cap if transcription_can_track else min(planned_segments, max_segments_cap)
    ending_phrase = str(
        extension_plan.get("ending_phrase")
        or extension_plan.get("completion_ending_phrase")
        or whisper_check.default_dialogue_ending_phrase(authored_dialogue)
        or ""
    ).strip()
    current_source = source_video_path
    audit_rows: list[dict[str, Any]] = []
    last_result: subprocess.CompletedProcess | None = None
    extensions_attempted = 0
    accumulated_transcript = ""
    last_continuation_path: Path | None = None

    while extensions_attempted <= max_segments:
        if last_continuation_path is not None and last_continuation_path.exists():
            segment_transcript = context.transcribe_video_audio(
                frame_id, last_continuation_path, dry_run=dry_run,
            )
            if segment_transcript.strip():
                accumulated_transcript = (
                    accumulated_transcript + " " + segment_transcript
                ).strip()
        else:
            segment_transcript = context.transcribe_video_audio(
                frame_id, current_source, dry_run=dry_run,
            )
            if segment_transcript.strip():
                accumulated_transcript = segment_transcript.strip()
        completion = context.dialogue_completion_after_transcript(
            authored_dialogue,
            accumulated_transcript,
            ending_phrase=ending_phrase,
        )
        remaining = str(completion.get("remaining_dialogue") or "")
        source_video = (
            context.project_relative_path(context.project_dir, current_source)
            if context.project_dir
            else str(current_source)
        )
        audit_rows.append(
            {
                "segment_index": extensions_attempted,
                "source_video": source_video,
                "transcript": segment_transcript,
                "accumulated_transcript": accumulated_transcript,
                "remaining_dialogue": remaining,
                "completion": completion,
            }
        )

        if completion.get("is_green"):
            context.log_ok(f"  {frame_id}: dialogue completion green ({completion.get('status')})")
            break
        if extensions_attempted >= max_segments:
            context.log_warn(
                f"  {frame_id}: dialogue extension stopped at max segment cap "
                f"({max_segments_cap}); status={completion.get('status')}"
            )
            break

        prompt = dialogue_extension_prompt(
            extension_plan,
            remaining or authored_dialogue,
            fallback_prompt=fallback_prompt,
            transcript=accumulated_transcript,
        )
        next_segment_index = extensions_attempted + 1
        is_last_allowed_segment = next_segment_index >= max_segments
        segment_out = (
            out_path
            if is_last_allowed_segment
            else out_path.with_name(f"{out_path.stem}_seg{next_segment_index:02d}{out_path.suffix}")
        )
        last_result = context.extend_video_clip_from_tail(
            frame_id,
            current_source,
            prompt,
            duration,
            segment_out,
            dry_run,
        )
        if last_result is not None and last_result.returncode != 0:
            write_dialogue_extension_audit(frame_id, out_path, audit_rows, dry_run=dry_run)
            return last_result
        extensions_attempted += 1
        current_source = segment_out
        last_continuation_path = segment_out.with_name(
            f"{segment_out.stem}_continuation_only{segment_out.suffix}"
        )

    if current_source.exists() and current_source.resolve() != out_path.resolve() and not dry_run:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        context.copy_file(current_source, out_path)

    write_dialogue_extension_audit(frame_id, out_path, audit_rows, dry_run=dry_run)
    return last_result or subprocess.CompletedProcess([], 0, stdout="", stderr="")


def first_dialogue_extension_plan(prompt_state: dict[str, Any]) -> dict[str, Any] | None:
    plans = prompt_state.get("dialogue_extension_plans") or []
    if not isinstance(plans, list):
        return None
    for plan in plans:
        if isinstance(plan, dict) and int(plan.get("extension_count") or 0) > 0:
            return plan
    return None
