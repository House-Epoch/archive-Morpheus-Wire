"""Phase 6 dialogue extension loop helpers."""

from __future__ import annotations

import json
import math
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
    authored_dialogue: str = "",
    matched_word_count: int | None = None,
    extension_index: int | None = None,
) -> str:
    return whisper_check.dialogue_extension_prompt(
        extension_plan,
        remaining_dialogue,
        fallback_prompt=fallback_prompt,
        transcript=transcript,
        authored_dialogue=authored_dialogue,
        matched_word_count=matched_word_count,
        extension_index=extension_index,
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
    raw_transcript_accumulator = ""
    covered_dialogue = ""
    last_matched_word_count = 0
    last_continuation_path: Path | None = None
    scheduled_extension_count = 0
    dialogue_complete = False
    final_completion: dict[str, Any] = {}
    stop_reason = ""
    try:
        chunk_word_count = max(
            1,
            int(
                extension_plan.get("extension_dialogue_chunk_word_count")
                or whisper_check.VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS
            ),
        )
    except (TypeError, ValueError):
        chunk_word_count = whisper_check.VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS
    try:
        chunk_count = int(extension_plan.get("extension_dialogue_chunk_count") or 0)
    except (TypeError, ValueError):
        chunk_count = 0
    if chunk_count <= 0:
        chunk_count = whisper_check.dialogue_chunk_count(
            authored_dialogue,
            chunk_word_count=chunk_word_count,
        )
    if chunk_count > 1:
        scheduled_extension_count = chunk_count - 1
        planned_segments = max(planned_segments, scheduled_extension_count)
    try:
        single_turn_max_duration = float(extension_plan.get("single_turn_max_duration_sec") or 0)
    except (TypeError, ValueError):
        single_turn_max_duration = 0.0
    if transcription_can_track and single_turn_max_duration > 0:
        max_segments: int | None = planned_segments
        limit_description = f"single dialogue turn cap ({single_turn_max_duration:g}s)"
        scheduled_extension_count = min(scheduled_extension_count, max_segments)
    elif transcription_can_track:
        max_segments = None
        limit_description = ""
    elif max_segments_cap is not None:
        max_segments = min(planned_segments, max_segments_cap)
        scheduled_extension_count = min(scheduled_extension_count, max_segments)
        limit_description = f"max segment cap ({max_segments_cap})"
    else:
        max_segments = planned_segments
        limit_description = f"planned extension count ({planned_segments})"

    while max_segments is None or extensions_attempted <= max_segments:
        if last_continuation_path is not None and last_continuation_path.exists():
            segment_transcript = context.transcribe_video_audio(
                frame_id, last_continuation_path, dry_run=dry_run,
            )
        else:
            segment_transcript = context.transcribe_video_audio(
                frame_id, current_source, dry_run=dry_run,
            )
        if segment_transcript is None:
            # O17: transcription FAILED (not "transcript is empty"). The clip
            # may already contain spoken dialogue we cannot see; re-prompting
            # the full dialogue would duplicate audio. Skip the extension for
            # this clip instead.
            context.log_warn(
                f"  {frame_id}: transcription failed — skipping dialogue extension for this clip "
                "to avoid re-prompting dialogue that may already be spoken"
            )
            audit_rows.append(
                {
                    "segment_index": extensions_attempted,
                    "source_video": (
                        context.project_relative_path(context.project_dir, current_source)
                        if context.project_dir
                        else str(current_source)
                    ),
                    "transcription_failed": True,
                }
            )
            stop_reason = "transcription_failed"
            break
        if segment_transcript.strip():
            raw_transcript_accumulator = (
                raw_transcript_accumulator + " " + segment_transcript
            ).strip()
        completion = context.dialogue_completion_after_transcript(
            authored_dialogue,
            raw_transcript_accumulator,
            ending_phrase=ending_phrase,
        )
        scheduled_coverage = whisper_check.dialogue_scheduled_chunk_coverage(
            authored_dialogue,
            raw_transcript_accumulator,
            chunk_word_count=chunk_word_count,
        )
        completion = dict(completion)
        completion["scheduled_chunk_coverage"] = scheduled_coverage
        final_completion = completion
        scheduled_chunks_complete = bool(scheduled_coverage.get("is_complete"))
        ending_phrase_complete = bool(
            not ending_phrase
            or completion.get("ending_phrase_completed")
            or whisper_check.dialogue_phrase_in_transcript(ending_phrase, raw_transcript_accumulator)
        )
        if (
            transcription_can_track
            and scheduled_chunks_complete
            and ending_phrase_complete
            and not completion.get("is_green")
        ):
            completion["status"] = "green:scheduled_chunks"
            completion["is_green"] = True
            completion["remaining_dialogue"] = ""
            completion["covered_dialogue"] = whisper_check.clean_dialogue_for_tracking(authored_dialogue)
        remaining = str(completion.get("remaining_dialogue") or "")
        covered_dialogue = str(completion.get("covered_dialogue") or covered_dialogue).strip()
        try:
            matched_word_count = int(completion.get("matched_word_count") or 0)
        except (TypeError, ValueError):
            matched_word_count = 0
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
                "accumulated_transcript": raw_transcript_accumulator,
                "covered_dialogue": covered_dialogue,
                "remaining_dialogue": remaining,
                "completion": completion,
            }
        )

        if completion.get("is_green"):
            context.log_ok(f"  {frame_id}: dialogue completion green ({completion.get('status')})")
            dialogue_complete = True
            stop_reason = "green"
            break
        scheduled_chunks_remaining = extensions_attempted < scheduled_extension_count
        if extensions_attempted > 0 and matched_word_count <= last_matched_word_count and scheduled_chunks_remaining:
            audit_rows[-1]["prefix_no_progress"] = True
        elif extensions_attempted > 0 and matched_word_count <= last_matched_word_count:
            audit_rows[-1]["no_progress"] = True
            context.log_warn(
                f"  {frame_id}: dialogue extension stopped after no new transcript progress "
                f"(matched {matched_word_count}/{completion.get('total_word_count')}); "
                f"status={completion.get('status')}"
            )
            stop_reason = "no_transcript_progress"
            break
        if max_segments is not None and extensions_attempted >= max_segments:
            context.log_warn(
                f"  {frame_id}: dialogue extension stopped at {limit_description}; "
                f"status={completion.get('status')}"
            )
            stop_reason = "extension_limit"
            break
        last_matched_word_count = matched_word_count

        prompt = dialogue_extension_prompt(
            extension_plan,
            remaining or authored_dialogue,
            fallback_prompt=fallback_prompt,
            transcript=covered_dialogue,
            authored_dialogue=authored_dialogue,
            matched_word_count=matched_word_count,
            extension_index=extensions_attempted,
        )
        audit_rows[-1]["next_prompt"] = prompt
        next_segment_index = extensions_attempted + 1
        is_last_allowed_segment = max_segments is not None and next_segment_index >= max_segments
        segment_out = (
            out_path
            if is_last_allowed_segment
            else out_path.with_name(f"{out_path.stem}_seg{next_segment_index:02d}{out_path.suffix}")
        )
        extension_duration = duration
        authored_durations = extension_plan.get("extension_durations") or []
        if isinstance(authored_durations, (list, tuple)):
            try:
                extension_duration = max(
                    1,
                    min(10, int(math.ceil(float(authored_durations[extensions_attempted])))),
                )
            except (IndexError, TypeError, ValueError):
                extension_duration = duration
        last_result = context.extend_video_clip_from_tail(
            frame_id,
            current_source,
            prompt,
            extension_duration,
            segment_out,
            dry_run,
        )
        if last_result is not None and last_result.returncode != 0:
            setattr(last_result, "dialogue_complete", False)
            setattr(last_result, "dialogue_completion", final_completion)
            setattr(last_result, "dialogue_stop_reason", "extension_failed")
            setattr(last_result, "dialogue_extensions_attempted", extensions_attempted + 1)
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

    if not dialogue_complete and not stop_reason:
        stop_reason = "extension_limit"
    write_dialogue_extension_audit(frame_id, out_path, audit_rows, dry_run=dry_run)
    result = last_result or subprocess.CompletedProcess([], 0, stdout="", stderr="")
    # Preserve the CompletedProcess return contract while carrying the one
    # fact callers need to decide whether an artifact may be stamped complete.
    # A successful provider/ffmpeg command is not proof that the authored line
    # was spoken; only the final transcript comparison is.
    setattr(result, "dialogue_complete", dialogue_complete)
    setattr(result, "dialogue_completion", final_completion)
    setattr(result, "dialogue_stop_reason", stop_reason)
    setattr(result, "dialogue_extensions_attempted", extensions_attempted)
    return result


def first_dialogue_extension_plan(prompt_state: dict[str, Any]) -> dict[str, Any] | None:
    plans = prompt_state.get("dialogue_extension_plans") or []
    if not isinstance(plans, list):
        return None
    legacy_fallback: dict[str, Any] | None = None
    for plan in plans:
        if not isinstance(plan, dict):
            continue
        try:
            extension_count = int(plan.get("extension_count") or 0)
        except (TypeError, ValueError):
            extension_count = 0
        if extension_count > 0:
            return plan
        if (
            legacy_fallback is None
            and prompt_state.get("dialogue_extension_required")
            and str(plan.get("dialogue_text") or "").strip()
        ):
            normalized = dict(plan)
            normalized["extension_count"] = 1
            legacy_fallback = normalized
    return legacy_fallback
