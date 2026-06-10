"""Phase 6 video generation queue item helpers."""

from __future__ import annotations

import subprocess
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pipeline import phase6_video_extension
from pipeline import whisper_check
from pipeline.phase6_video_refine import GenerationQueueItem
from pipeline.video_api_audit import file_metadata, write_video_generation_step_audit


@dataclass(frozen=True)
class VideoGenerationWorkerContext:
    project_dir: Path
    dry_run: bool
    max_segments: int
    extension_segment_seconds: float
    cyan: str
    yellow: str
    red: str
    generate_video_clip: Callable[..., subprocess.CompletedProcess | None]
    generate_frame_extension_image: Callable[..., subprocess.CompletedProcess | None]
    dialogue_transcription_can_track: Callable[..., bool]
    build_transcript_dialogue_extension_plan: Callable[..., dict[str, Any] | None]
    extend_dialogue_clip_from_remaining_text: Callable[..., subprocess.CompletedProcess | None]
    concat_video_parts: Callable[..., subprocess.CompletedProcess]
    project_relative_path: Callable[[Path, Path], str]
    log: Callable[[str], None]
    log_warn: Callable[[str], None]
    log_err: Callable[[str], None]


@dataclass(frozen=True)
class VideoGenerationWorkerResult:
    fid: str
    status: str
    color: str
    stats_delta: dict[str, int]
    video_updates: dict[str, str]


def _relative_or_absolute(context: VideoGenerationWorkerContext, path: Path) -> str:
    try:
        return context.project_relative_path(context.project_dir, path) or str(path)
    except Exception:
        return str(path)


def _completion_status(result: subprocess.CompletedProcess | None) -> str:
    if result is None:
        return "skipped_existing"
    return "ok" if result.returncode == 0 else "failed"


def _plan_summary(plan: dict[str, Any]) -> dict[str, Any]:
    dialogue_text = str(plan.get("dialogue_text") or "")
    return {
        "frame_extension_index": int(plan.get("frame_extension_index") or 0),
        "frame_extension_start_chunk_index": int(plan.get("frame_extension_start_chunk_index") or 0),
        "frame_extension_total_count": int(plan.get("frame_extension_total_count") or 1),
        "speaker": str(plan.get("speaker") or ""),
        "extension_count": int(plan.get("extension_count") or 0),
        "extension_segment_duration_sec": int(plan.get("extension_segment_duration_sec") or 0),
        "extension_dialogue_chunk_word_count": int(
            plan.get("extension_dialogue_chunk_word_count")
            or whisper_check.VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS
        ),
        "extension_dialogue_chunk_count": int(plan.get("extension_dialogue_chunk_count") or 0),
        "extension_dialogue_total_chunk_count": int(plan.get("extension_dialogue_total_chunk_count") or 0),
        "single_turn_max_duration_sec": float(
            plan.get("single_turn_max_duration_sec")
            or whisper_check.VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS
        ),
        "single_turn_duration_cap_applied": bool(plan.get("single_turn_duration_cap_applied")),
        "dialogue_word_count": len(whisper_check.dialogue_word_keys(dialogue_text)),
        "dialogue_preview": dialogue_text[:240],
        "ending_phrase": str(plan.get("ending_phrase") or ""),
        "frame_extension_image_prompt_preview": str(plan.get("frame_extension_image_prompt") or "")[:240],
    }


def _operation_result_payload(result: subprocess.CompletedProcess | None, output_path: Path) -> dict[str, Any]:
    return {
        "status": _completion_status(result),
        "returncode": None if result is None else result.returncode,
        "output": file_metadata(output_path),
    }


_FRAME_EXTENSION_CAMERA_VARIANTS = (
    "Shift to a tighter close-up on the speaker from a slightly lower three-quarter angle; preserve identities, wardrobe, location, and prop geography.",
    "Shift to an intimate side-profile close-up on the speaker; keep the same room, lighting, and emotional continuity.",
    "Shift to a restrained over-the-shoulder angle favoring the speaker's face and breath; preserve blocking and continuity.",
    "Shift to a compressed telephoto close-up on the speaker's eyes and mouth; keep the scene physically continuous.",
)


def _frame_extension_camera_variant(frame_extension_index: int) -> str:
    return _FRAME_EXTENSION_CAMERA_VARIANTS[
        (max(1, int(frame_extension_index)) - 1) % len(_FRAME_EXTENSION_CAMERA_VARIANTS)
    ]


def _speaker_cast_id_from_prompt(base_prompt: str, *, speaker: str = "") -> str:
    """Return the cast_id nearest the speaker line when the prompt exposes one."""
    prompt = str(base_prompt or "")
    speaker = re.sub(r"\s+", " ", str(speaker or "")).strip().strip(":")
    if speaker:
        speaker_pattern = re.compile(
            rf"(?im)^\s*[-*]?\s*{re.escape(speaker)}\s*\|\s*cast_id\s+([A-Za-z0-9_.-]+)\b"
        )
        match = speaker_pattern.search(prompt)
        if match:
            return match.group(1).strip()
    match = re.search(r"\bcast_id\s+([A-Za-z0-9_.-]+)\b", prompt)
    return match.group(1).strip() if match else ""


def _frame_extension_prompt(base_prompt: str, *, frame_extension_index: int, speaker: str = "") -> str:
    motion_prompt = whisper_check.strip_dialogue_section_from_prompt(base_prompt)
    variant = _frame_extension_camera_variant(frame_extension_index)
    speaker_text = f" for {speaker}" if speaker else ""
    frame_extension_lines = (
        "FRAME EXTENSION CAMERA:\n"
        f"- New capped-dialogue frame angle{speaker_text}: {variant}\n"
        "- Use the generated frame-extension still image as the R2V source; do not duplicate prior motion."
    )
    return "\n\n".join(part for part in (motion_prompt, frame_extension_lines) if part).strip()


def _frame_extension_image_prompt(base_prompt: str, *, frame_extension_index: int, speaker: str = "") -> str:
    visual_prompt = whisper_check.strip_dialogue_section_from_prompt(base_prompt)
    visual_prompt = visual_prompt.replace(
        "Generate a cinematic motion clip with native audio.",
        "Generate a cinematic 16:9 still frame for the next dialogue angle.",
    ).strip()
    variant = _frame_extension_camera_variant(frame_extension_index)
    cast_id = _speaker_cast_id_from_prompt(base_prompt, speaker=speaker)
    subject = speaker or "the main speaker"
    if cast_id:
        subject = f"{subject} | cast_id {cast_id}"
    return "\n\n".join(
        part
        for part in (
            "Generate a new 16:9 cinematic still frame for a capped dialogue frame extension.",
            f"MAIN SPEAKER SUBJECT: {subject}",
            f"NEW CAMERA ANGLE: {variant}",
            "Use the original frame image and references for identity, wardrobe, lighting, location, prop geography, and blocking continuity.",
            "Do not copy the original camera angle. Reframe the main speaker for dramatic expression while preserving the same moment and scene continuity.",
            "No subtitles, captions, speech bubbles, labels, watermarks, UI overlays, contact sheets, split panels, or text in the image.",
            f"BASE VISUAL CONTINUITY:\n{visual_prompt}" if visual_prompt else "",
        )
        if part
    ).strip()


def _dialogue_family_plans(
    plan: dict[str, Any],
    *,
    dialogue_text: str,
    fallback_prompt: str,
    primary_clip_seconds: float,
    segment_seconds: float,
) -> list[dict[str, Any]]:
    full_dialogue = str(plan.get("dialogue_text") or dialogue_text or "")
    clean_dialogue = whisper_check.clean_dialogue_for_tracking(full_dialogue)
    if not clean_dialogue:
        return [dict(plan)]
    speaker = str(plan.get("speaker") or whisper_check.dialogue_speaker_from_text(dialogue_text) or "").strip()
    try:
        chunk_word_count = int(
            plan.get("extension_dialogue_chunk_word_count")
            or whisper_check.VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS
        )
    except (TypeError, ValueError):
        chunk_word_count = whisper_check.VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS
    chunk_word_count = max(1, chunk_word_count)
    total_chunk_count = whisper_check.dialogue_chunk_count(
        clean_dialogue,
        chunk_word_count=chunk_word_count,
    )
    if total_chunk_count <= 0:
        return [dict(plan)]
    # Shared with the worklist's expected-filename prediction (O18): both
    # sides must agree on capacity or predicted final filenames desync from
    # actual outputs.
    family_chunk_capacity = phase6_video_extension.dialogue_family_chunk_capacity(
        primary_clip_seconds=primary_clip_seconds,
        segment_seconds=segment_seconds,
        max_total_seconds=plan.get("single_turn_max_duration_sec"),
    )
    family_plans: list[dict[str, Any]] = []
    for family_index, start_chunk in enumerate(range(0, total_chunk_count, family_chunk_capacity)):
        family_chunk_count = min(family_chunk_capacity, total_chunk_count - start_chunk)
        start_word = start_chunk * chunk_word_count
        family_text = whisper_check.dialogue_word_span(
            clean_dialogue,
            start_word=start_word,
            word_count=family_chunk_count * chunk_word_count,
        )
        family_plan = dict(plan)
        family_extension_prompt = (
            str(plan.get("extension_prompt") or fallback_prompt or "").strip()
            if family_index == 0
            else _frame_extension_prompt(
                str(plan.get("extension_prompt") or fallback_prompt or "").strip(),
                frame_extension_index=family_index,
                speaker=speaker,
            )
        )
        family_frame_extension_image_prompt = (
            ""
            if family_index == 0
            else _frame_extension_image_prompt(
                str(plan.get("extension_prompt") or fallback_prompt or "").strip(),
                frame_extension_index=family_index,
                speaker=speaker,
            )
        )
        family_plan.update(
            {
                "dialogue_text": family_text,
                "speaker": speaker,
                "extension_count": max(0, family_chunk_count - 1),
                "extension_total_duration_sec": float(max(0, family_chunk_count - 1) * segment_seconds),
                "extension_segment_duration_sec": int(segment_seconds),
                "extension_dialogue_chunk_word_count": chunk_word_count,
                "extension_dialogue_chunk_count": family_chunk_count,
                "extension_dialogue_total_chunk_count": total_chunk_count,
                "extension_prompt": family_extension_prompt,
                "frame_extension_image_prompt": family_frame_extension_image_prompt,
                "ending_phrase": whisper_check.default_dialogue_ending_phrase(family_text),
                "single_turn_max_duration_sec": float(whisper_check.VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS),
                "single_turn_duration_cap_applied": total_chunk_count > family_chunk_capacity,
                "frame_extension_index": family_index,
                "frame_extension_start_chunk_index": start_chunk,
                "frame_extension_total_count": (
                    (total_chunk_count + family_chunk_capacity - 1) // family_chunk_capacity
                ),
            }
        )
        family_plans.append(family_plan)
    return family_plans or [dict(plan)]


def process_generation_item(
    item: GenerationQueueItem,
    *,
    context: VideoGenerationWorkerContext,
    total: int,
) -> VideoGenerationWorkerResult:
    (
        idx,
        fid,
        image_path,
        video_prompt,
        dialogue_text,
        dur,
        out_path,
        extension_plan,
        update_frame_ids,
        ref_images,
        prompt_sheet_video_text,
    ) = item
    audit_step_index = 0

    def audit_step(event: str, payload: dict[str, Any], *, summary: str = "") -> Path | None:
        nonlocal audit_step_index
        audit_step_index += 1
        audit_path = write_video_generation_step_audit(
            context.project_dir,
            event=event,
            payload=payload,
            frame_id=fid,
            step_index=audit_step_index,
        )
        if audit_path:
            rel_audit_path = _relative_or_absolute(context, audit_path)
            suffix = f": {summary}" if summary else ""
            context.log(f"  {fid}: video-step {audit_step_index:02d} {event}{suffix} -> {rel_audit_path}")
        return audit_path

    dialogue_tracking_available = context.dialogue_transcription_can_track(dry_run=context.dry_run)
    audit_step(
        "video_worker_item_start",
        {
            "queue_index": idx,
            "queue_total": total,
            "frame_id": fid,
            "duration_sec": dur,
            "image": file_metadata(image_path),
            "output": file_metadata(out_path),
            "update_frame_ids": update_frame_ids,
            "reference_images": ref_images,
            "dialogue_tracking_available": dialogue_tracking_available,
            "dialogue_word_count": len(whisper_check.dialogue_word_keys(dialogue_text)),
            "dialogue_text": dialogue_text,
            "video_prompt": video_prompt,
            "prompt_sheet_video_text": prompt_sheet_video_text,
            "extension_plan_present": bool(extension_plan),
        },
        summary=(
            f"duration={dur}s dialogue_words={len(whisper_check.dialogue_word_keys(dialogue_text))} "
            f"tracking={dialogue_tracking_available}"
        ),
    )
    dialogue_completion_plan = extension_plan if dialogue_tracking_available else None
    if extension_plan and not dialogue_tracking_available:
        context.log_warn(
            f"  {fid}: dialogue extension skipped because transcription tracking is unavailable"
        )
    if (
        dialogue_completion_plan is None
        and dialogue_text.strip()
        and dialogue_tracking_available
    ):
        dialogue_completion_plan = context.build_transcript_dialogue_extension_plan(
            dialogue_text=dialogue_text,
            fallback_prompt=video_prompt,
            segment_seconds=context.extension_segment_seconds,
            primary_clip_seconds=dur,
        )
    dialogue_family_plans: list[dict[str, Any]] = []
    if dialogue_completion_plan:
        dialogue_completion_plan = dict(dialogue_completion_plan)
        try:
            extension_segment_seconds = float(
                dialogue_completion_plan.get("extension_segment_duration_sec")
                or context.extension_segment_seconds
            )
        except (TypeError, ValueError):
            extension_segment_seconds = context.extension_segment_seconds
        try:
            primary_clip_seconds = float(
                dialogue_completion_plan.get("primary_clip_duration_sec")
                or dur
            )
        except (TypeError, ValueError):
            primary_clip_seconds = float(dur)
        dialogue_family_plans = _dialogue_family_plans(
            dialogue_completion_plan,
            dialogue_text=dialogue_text,
            fallback_prompt=video_prompt,
            primary_clip_seconds=primary_clip_seconds,
            segment_seconds=extension_segment_seconds,
        )
        dialogue_completion_plan = dialogue_family_plans[0] if dialogue_family_plans else dialogue_completion_plan
    audit_step(
        "dialogue_family_plan",
        {
            "family_count": len(dialogue_family_plans),
            "families": [_plan_summary(plan) for plan in dialogue_family_plans],
            "cap_seconds": whisper_check.VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS,
            "extension_segment_seconds": context.extension_segment_seconds,
            "dialogue_tracking_available": dialogue_tracking_available,
        },
        summary=(
            f"families={len(dialogue_family_plans)} "
            f"extensions={[int(plan.get('extension_count') or 0) for plan in dialogue_family_plans]}"
        ),
    )
    generation_dialogue_text = whisper_check.dialogue_initial_generation_text(
        dialogue_completion_plan,
        str(dialogue_completion_plan.get("dialogue_text") or dialogue_text) if dialogue_completion_plan else dialogue_text,
    )
    context.log(f"  [{idx}/{total}] {fid} ({dur}s) -> generating clip")
    audit_step(
        "primary_generate_request",
        {
            "frame_id": fid,
            "image": file_metadata(image_path),
            "output": file_metadata(out_path),
            "duration_sec": dur,
            "dialogue_text": generation_dialogue_text,
            "video_prompt": video_prompt,
            "reference_images": ref_images,
            "prompt_sheet_video_text": prompt_sheet_video_text,
            "family_plan": _plan_summary(dialogue_completion_plan) if dialogue_completion_plan else None,
        },
        summary=f"out={_relative_or_absolute(context, out_path)}",
    )
    result = context.generate_video_clip(
        fid,
        image_path,
        video_prompt,
        dur,
        out_path,
        generation_dialogue_text,
        reference_images=ref_images,
        prompt_sheet_video_text=prompt_sheet_video_text,
        dry_run=context.dry_run,
    )
    audit_step(
        "primary_generate_result",
        _operation_result_payload(result, out_path),
        summary=f"status={_completion_status(result)}",
    )
    final_video_path = out_path
    extension_failed = False
    extension_failure_stage = ""
    stats_delta = {"generated": 0, "gen_skipped": 0, "gen_failed": 0, "extended": 0, "extension_failed": 0}
    video_updates: dict[str, str] = {}
    if (
        (result is None or result.returncode == 0)
        and dialogue_completion_plan
        and out_path.exists()
    ):
        extension_duration = int(
            dialogue_completion_plan.get("extension_segment_duration_sec")
            or context.extension_segment_seconds
        )
        extension_prompt = str(dialogue_completion_plan.get("extension_prompt") or video_prompt).strip()
        extended_out_path = out_path.with_name(f"{out_path.stem}_extended{out_path.suffix}")
        context.log(
            f"  [{idx}/{total}] {fid} (+{max(2, min(10, extension_duration))}s) "
            "-> verifying/extending dialogue clip"
        )
        audit_step(
            "primary_dialogue_extension_request",
            {
                "frame_id": fid,
                "source_video": file_metadata(out_path),
                "output": file_metadata(extended_out_path),
                "duration_sec": extension_duration,
                "fallback_prompt": extension_prompt,
                "original_dialogue_text": dialogue_text,
                "family_plan": _plan_summary(dialogue_completion_plan),
            },
            summary=(
                f"extensions={int(dialogue_completion_plan.get('extension_count') or 0)} "
                f"out={_relative_or_absolute(context, extended_out_path)}"
            ),
        )
        ext_result = context.extend_dialogue_clip_from_remaining_text(
            fid,
            out_path,
            dialogue_completion_plan,
            fallback_prompt=extension_prompt,
            original_dialogue_text=dialogue_text,
            duration=extension_duration,
            out_path=extended_out_path,
            dry_run=context.dry_run,
        )
        audit_step(
            "primary_dialogue_extension_result",
            _operation_result_payload(ext_result, extended_out_path),
            summary=f"status={_completion_status(ext_result)}",
        )
        if ext_result is None or ext_result.returncode == 0:
            final_video_path = extended_out_path if extended_out_path.exists() else out_path
            if extended_out_path.exists() or context.dry_run:
                stats_delta["extended"] += 1
        else:
            extension_failed = True
            extension_failure_stage = "primary dialogue extension"
            stats_delta["extension_failed"] += 1
            context.log_err(f"  {fid} dialogue extension failed (exit={ext_result.returncode})")

    family_video_paths: list[Path] = []
    if (result is None or result.returncode == 0) and final_video_path.exists():
        family_video_paths.append(final_video_path)

    if (
        not extension_failed
        and dialogue_family_plans
        and len(dialogue_family_plans) > 1
        and (result is None or result.returncode == 0)
    ):
        for family_index, family_plan in enumerate(dialogue_family_plans[1:], start=1):
            family_out_path = out_path.with_name(
                f"{out_path.stem}_frame_ext{family_index:02d}{out_path.suffix}"
            )
            family_prompt = str(family_plan.get("extension_prompt") or video_prompt).strip()
            family_dialogue_text = str(family_plan.get("dialogue_text") or "")
            family_generation_dialogue = whisper_check.dialogue_initial_generation_text(
                family_plan,
                family_dialogue_text,
            )
            family_image_path = out_path.with_name(
                f"{out_path.stem}_frame_ext{family_index:02d}_image.png"
            )
            family_image_prompt = str(family_plan.get("frame_extension_image_prompt") or "").strip()
            if not family_image_prompt:
                family_image_prompt = _frame_extension_image_prompt(
                    family_prompt,
                    frame_extension_index=family_index,
                    speaker=str(family_plan.get("speaker") or ""),
                )
            context.log(
                f"  [{idx}/{total}] {fid} frame extension {family_index}/"
                f"{len(dialogue_family_plans) - 1} -> generating new still angle"
            )
            audit_step(
                "frame_extension_image_request",
                {
                    "frame_extension_index": family_index,
                    "frame_id": f"{fid}_frame_ext{family_index:02d}",
                    "source_image": file_metadata(image_path),
                    "output": file_metadata(family_image_path),
                    "prompt": family_image_prompt,
                    "reference_images": ref_images,
                    "family_plan": _plan_summary(family_plan),
                },
                summary=(
                    f"family={family_index}/{len(dialogue_family_plans) - 1} "
                    f"out={_relative_or_absolute(context, family_image_path)}"
                ),
            )
            family_image_result = context.generate_frame_extension_image(
                f"{fid}_frame_ext{family_index:02d}",
                image_path,
                family_image_prompt,
                family_image_path,
                reference_images=ref_images,
                dry_run=context.dry_run,
            )
            audit_step(
                "frame_extension_image_result",
                {
                    **_operation_result_payload(family_image_result, family_image_path),
                    "frame_extension_index": family_index,
                },
                summary=f"family={family_index} status={_completion_status(family_image_result)}",
            )
            if family_image_result is not None and family_image_result.returncode != 0:
                extension_failed = True
                extension_failure_stage = f"family {family_index} image generation"
                stats_delta["extension_failed"] += 1
                context.log_err(
                    f"  {fid} frame extension {family_index} image generation failed "
                    f"(exit={family_image_result.returncode})"
                )
                break
            if not context.dry_run and not family_image_path.exists():
                extension_failed = True
                extension_failure_stage = f"family {family_index} image generation"
                stats_delta["extension_failed"] += 1
                context.log_err(
                    f"  {fid} frame extension {family_index} image generation failed "
                    f"(missing output: {family_image_path})"
                )
                break

            context.log(
                f"  [{idx}/{total}] {fid} frame extension {family_index}/"
                f"{len(dialogue_family_plans) - 1} -> generating video from new angle"
            )
            audit_step(
                "frame_extension_generate_request",
                {
                    "frame_extension_index": family_index,
                    "frame_id": f"{fid}_frame_ext{family_index:02d}",
                    "image": file_metadata(family_image_path),
                    "source_image": file_metadata(image_path),
                    "output": file_metadata(family_out_path),
                    "duration_sec": dur,
                    "dialogue_text": family_generation_dialogue,
                    "video_prompt": family_prompt,
                    "reference_images": ref_images,
                    "prompt_sheet_video_text": prompt_sheet_video_text,
                    "family_plan": _plan_summary(family_plan),
                },
                summary=(
                    f"family={family_index}/{len(dialogue_family_plans) - 1} "
                    f"out={_relative_or_absolute(context, family_out_path)}"
                ),
            )
            family_result = context.generate_video_clip(
                f"{fid}_frame_ext{family_index:02d}",
                family_image_path,
                family_prompt,
                dur,
                family_out_path,
                family_generation_dialogue,
                reference_images=ref_images,
                prompt_sheet_video_text=prompt_sheet_video_text,
                dry_run=context.dry_run,
            )
            audit_step(
                "frame_extension_generate_result",
                {
                    **_operation_result_payload(family_result, family_out_path),
                    "frame_extension_index": family_index,
                },
                summary=f"family={family_index} status={_completion_status(family_result)}",
            )
            if family_result is not None and family_result.returncode != 0:
                extension_failed = True
                extension_failure_stage = f"family {family_index} video generation"
                stats_delta["extension_failed"] += 1
                context.log_err(
                    f"  {fid} frame extension {family_index} failed "
                    f"(exit={family_result.returncode})"
                )
                break

            family_final_path = family_out_path
            try:
                family_extension_count = int(family_plan.get("extension_count") or 0)
            except (TypeError, ValueError):
                family_extension_count = 0
            if family_extension_count > 0 and family_out_path.exists():
                family_extended_path = family_out_path.with_name(
                    f"{family_out_path.stem}_extended{family_out_path.suffix}"
                )
                audit_step(
                    "frame_extension_dialogue_extension_request",
                    {
                        "frame_extension_index": family_index,
                        "frame_id": f"{fid}_frame_ext{family_index:02d}",
                        "source_video": file_metadata(family_out_path),
                        "output": file_metadata(family_extended_path),
                        "duration_sec": int(
                            family_plan.get("extension_segment_duration_sec")
                            or context.extension_segment_seconds
                        ),
                        "fallback_prompt": family_prompt,
                        "original_dialogue_text": family_dialogue_text,
                        "family_plan": _plan_summary(family_plan),
                    },
                    summary=(
                        f"family={family_index} extensions={family_extension_count} "
                        f"out={_relative_or_absolute(context, family_extended_path)}"
                    ),
                )
                family_ext_result = context.extend_dialogue_clip_from_remaining_text(
                    f"{fid}_frame_ext{family_index:02d}",
                    family_out_path,
                    family_plan,
                    fallback_prompt=family_prompt,
                    original_dialogue_text=family_dialogue_text,
                    duration=int(
                        family_plan.get("extension_segment_duration_sec")
                        or context.extension_segment_seconds
                    ),
                    out_path=family_extended_path,
                    dry_run=context.dry_run,
                )
                audit_step(
                    "frame_extension_dialogue_extension_result",
                    {
                        **_operation_result_payload(family_ext_result, family_extended_path),
                        "frame_extension_index": family_index,
                    },
                    summary=f"family={family_index} status={_completion_status(family_ext_result)}",
                )
                if family_ext_result is not None and family_ext_result.returncode != 0:
                    extension_failed = True
                    extension_failure_stage = f"family {family_index} dialogue extension"
                    stats_delta["extension_failed"] += 1
                    context.log_err(
                        f"  {fid} frame extension {family_index} dialogue extension failed "
                        f"(exit={family_ext_result.returncode})"
                    )
                    break
                family_final_path = (
                    family_extended_path if family_extended_path.exists() else family_out_path
                )

            if family_final_path.exists():
                family_video_paths.append(family_final_path)
                stats_delta["extended"] += 1

    if not extension_failed and len(family_video_paths) > 1:
        stitched_out_path = out_path.with_name(f"{out_path.stem}_frame_extended{out_path.suffix}")
        audit_step(
            "frame_extension_concat_request",
            {
                "part_paths": [file_metadata(path) for path in family_video_paths],
                "output": file_metadata(stitched_out_path),
            },
            summary=f"parts={len(family_video_paths)} out={_relative_or_absolute(context, stitched_out_path)}",
        )
        concat_result = context.concat_video_parts(
            family_video_paths,
            stitched_out_path,
            dry_run=context.dry_run,
        )
        audit_step(
            "frame_extension_concat_result",
            _operation_result_payload(concat_result, stitched_out_path),
            summary=f"status={_completion_status(concat_result)}",
        )
        if concat_result.returncode == 0 and (stitched_out_path.exists() or context.dry_run):
            final_video_path = stitched_out_path
        else:
            extension_failed = True
            extension_failure_stage = "family concat"
            stats_delta["extension_failed"] += 1
            context.log_err(
                f"  {fid} frame extension concat failed (exit={concat_result.returncode})"
            )

    status = "complete"
    color = context.cyan
    if extension_failed:
        # O9: a partial clip (e.g. family-0 of a multi-family dialogue turn)
        # must never be persisted as the frame's final video -- the rest of
        # the authored dialogue would be silently dropped from the final cut.
        # Do not record video_updates; count the frame as failed so the clip
        # gate blocks until the operator heals it.
        stats_delta["gen_failed"] += 1
        status = f"failed (dialogue extension: {extension_failure_stage or 'unknown stage'})"
        color = context.red
        context.log_err(
            f"  {fid}: dialogue extension failed at {extension_failure_stage or 'unknown stage'} -- "
            "partial clip NOT recorded as final video; frame counted as failed"
        )
    elif result is None:
        stats_delta["gen_skipped"] += 1
        if final_video_path.exists():
            rel_path = context.project_relative_path(context.project_dir, final_video_path) or str(final_video_path)
            for update_fid in update_frame_ids:
                video_updates[update_fid] = rel_path
        status = "skipped" if not dialogue_completion_plan else "dialogue verified/extended"
        color = context.yellow if not dialogue_completion_plan else context.cyan
    elif result.returncode == 0:
        if final_video_path.exists() or context.dry_run:
            stats_delta["generated"] += 1
            if final_video_path.exists():
                rel_path = context.project_relative_path(context.project_dir, final_video_path) or str(final_video_path)
                for update_fid in update_frame_ids:
                    video_updates[update_fid] = rel_path
        else:
            # W7: a zero-exit generation that produced no file is a failure,
            # not a success.
            stats_delta["gen_failed"] += 1
            status = "failed (no output file)"
            color = context.red
            context.log_err(
                f"  {fid} clip generation reported success but produced no video file "
                f"({final_video_path})"
            )
    else:
        stats_delta["gen_failed"] += 1
        status = f"failed (exit={result.returncode})"
        color = context.red
        context.log_err(f"  {fid} clip generation failed (exit={result.returncode})")

    audit_step(
        "video_worker_item_result",
        {
            "status": status,
            "color": color,
            "stats_delta": stats_delta,
            "video_updates": video_updates,
            "final_video": file_metadata(final_video_path),
            "extension_failed": extension_failed,
            "extension_failure_stage": extension_failure_stage,
            "family_video_paths": [file_metadata(path) for path in family_video_paths],
        },
        summary=f"status={status} final={_relative_or_absolute(context, final_video_path)}",
    )

    return VideoGenerationWorkerResult(
        fid=fid,
        status=status,
        color=color,
        stats_delta=stats_delta,
        video_updates=video_updates,
    )
