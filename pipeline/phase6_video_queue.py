"""Phase 6 threaded REP refine to video generation queue helpers."""

from __future__ import annotations

import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from typing import Any, Callable

from pipeline.phase6_frame_worklist import FrameWorkItem
from pipeline.phase6_video_generation_worker import (
    VideoGenerationWorkerContext,
    process_generation_item,
)
from pipeline.phase6_video_refine import (
    VideoRefineContext,
    refine_phase6_video_item,
)


@dataclass(frozen=True)
class Phase6VideoQueueContext:
    project_dir: Path
    frame_ids: list[str]
    image_paths_by_fid: dict[str, Path]
    manifest_context: str
    refine_enabled: bool
    dry_run: bool
    video_gen_concurrency: int
    video_refine_concurrency: int
    max_segments: int
    extension_segment_seconds: float
    cyan: str
    yellow: str
    red: str
    run_async: Callable[[Any], Any]
    refine_rep_video_prompt: Callable[..., Any]
    build_video_request_projection: Callable[[dict[str, Any]], dict[str, Any]]
    refine_status_kind: Callable[[str], str]
    first_dialogue_extension_plan: Callable[[dict[str, Any]], dict[str, Any] | None]
    generate_video_clip: Callable[..., subprocess.CompletedProcess | None]
    generate_frame_extension_image: Callable[..., subprocess.CompletedProcess | None]
    dialogue_transcription_can_track: Callable[..., bool]
    build_transcript_dialogue_extension_plan: Callable[..., dict[str, Any] | None]
    extend_dialogue_clip_from_remaining_text: Callable[..., subprocess.CompletedProcess | None]
    concat_video_parts: Callable[..., subprocess.CompletedProcess]
    project_relative_path: Callable[[Path, Path], str]
    progress_eta_suffix: Callable[..., str]
    log: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    log_err: Callable[[str], None]
    live_log: Callable[..., None]


@dataclass(frozen=True)
class Phase6VideoQueueResult:
    stats: dict[str, int]
    rep_prompt_updates: dict[str, str]
    video_updates: dict[str, str]


def run_phase6_refine_generate_queue(
    frame_items: list[FrameWorkItem],
    *,
    existing_clip_skips: int,
    context: Phase6VideoQueueContext,
) -> Phase6VideoQueueResult:
    """Refine video prompts and generate clips as each refined item becomes ready."""
    total = len(context.frame_ids)
    gen_queue: Queue = Queue()
    stats = {
        "refined": 0,
        "refine_skipped": 0,
        "refine_failed": 0,
        "generated": 0,
        "gen_skipped": 0,
        "gen_failed": 0,
        "extended": 0,
        "extension_failed": 0,
    }
    stats_lock = threading.Lock()
    rep_prompt_updates: dict[str, str] = {}
    video_updates: dict[str, str] = {}
    refine_started_at = time.time()
    gen_started_at = time.time()

    def _refine_and_enqueue(item: FrameWorkItem) -> None:
        try:
            result = refine_phase6_video_item(
                item,
                context=VideoRefineContext(
                    project_dir=context.project_dir,
                    frame_ids=context.frame_ids,
                    image_paths_by_fid=context.image_paths_by_fid,
                    manifest_context=context.manifest_context,
                    refine_enabled=context.refine_enabled,
                    dry_run=context.dry_run,
                    run_async=context.run_async,
                    refine_rep_video_prompt=context.refine_rep_video_prompt,
                    build_video_request_projection=context.build_video_request_projection,
                    refine_status_kind=context.refine_status_kind,
                    first_dialogue_extension_plan=context.first_dialogue_extension_plan,
                    log=context.log,
                    log_warn=context.log_warn,
                ),
                total=total,
            )
        except Exception:
            # The frame is dropped from clip generation entirely: count it as
            # a refine failure AND a generation failure so the phase outcome
            # cannot complete silently incomplete (W3/O1), then re-raise so
            # the refine pool loop logs the error.
            frame_id = item[1] if isinstance(item, (tuple, list)) and len(item) > 1 else "<unknown>"
            with stats_lock:
                stats["refine_failed"] += 1
                stats["gen_failed"] += 1
            context.log_err(
                f"  {frame_id}: refine raised unexpectedly -- frame dropped from clip generation"
            )
            raise
        with stats_lock:
            stats[result.stats_key] += 1
            if result.rep_prompt_text:
                rep_prompt_updates[result.generation_item[1]] = result.rep_prompt_text
        gen_queue.put(result.generation_item)

    def _gen_from_queue() -> None:
        total_generation_items = existing_clip_skips + len(frame_items)
        while True:
            item = gen_queue.get()
            if item is None:
                gen_queue.task_done()
                break
            try:
                generation_result = process_generation_item(
                    item,
                    context=VideoGenerationWorkerContext(
                        project_dir=context.project_dir,
                        dry_run=context.dry_run,
                        max_segments=context.max_segments,
                        extension_segment_seconds=context.extension_segment_seconds,
                        cyan=context.cyan,
                        yellow=context.yellow,
                        red=context.red,
                        generate_video_clip=context.generate_video_clip,
                        generate_frame_extension_image=context.generate_frame_extension_image,
                        dialogue_transcription_can_track=context.dialogue_transcription_can_track,
                        build_transcript_dialogue_extension_plan=context.build_transcript_dialogue_extension_plan,
                        extend_dialogue_clip_from_remaining_text=context.extend_dialogue_clip_from_remaining_text,
                        concat_video_parts=context.concat_video_parts,
                        project_relative_path=context.project_relative_path,
                        log=context.log,
                        log_warn=context.log_warn,
                        log_err=context.log_err,
                    ),
                    total=total,
                )
                with stats_lock:
                    for stat_key, increment in generation_result.stats_delta.items():
                        stats[stat_key] += increment
                    video_updates.update(generation_result.video_updates)
                    done = stats["generated"] + stats["gen_skipped"] + stats["gen_failed"]
                    generated_ok = stats["generated"]
                    generated_skipped = stats["gen_skipped"]
                    generated_failed = stats["gen_failed"]
                eta_suffix = context.progress_eta_suffix(
                    started_at=gen_started_at,
                    completed=done,
                    total=max(total_generation_items, 1),
                )
                context.live_log(
                    f"  [Video {done}/{max(total_generation_items, 1)}] "
                    f"{generation_result.fid} {generation_result.status} "
                    f"({generated_ok} generated, {generated_skipped} skipped, "
                    f"{generated_failed} failed{eta_suffix})",
                    color=generation_result.color,
                )
            except Exception as exc:
                # A worker thread must never die on a per-item error: each
                # dead worker permanently removes generation concurrency, and
                # if all die gen_queue.join() deadlocks forever (W3/O1).
                frame_id = item[1] if isinstance(item, (tuple, list)) and len(item) > 1 else "<unknown>"
                with stats_lock:
                    stats["gen_failed"] += 1
                try:
                    context.log_err(
                        f"  {frame_id}: video generation worker error ({type(exc).__name__}: {exc}) "
                        "-- frame counted as failed; worker continues"
                    )
                except Exception:  # noqa: bare-except-ok — the worker thread must survive even a broken logger
                    pass
            finally:
                gen_queue.task_done()

    gen_workers = []
    for _ in range(max(1, context.video_gen_concurrency)):
        worker = threading.Thread(target=_gen_from_queue, daemon=True)
        worker.start()
        gen_workers.append(worker)

    with ThreadPoolExecutor(max_workers=max(1, context.video_refine_concurrency)) as refine_pool:
        refine_futures = [refine_pool.submit(_refine_and_enqueue, item) for item in frame_items]
        for future in as_completed(refine_futures):
            try:
                future.result()
            except Exception as exc:
                context.log_err(f"  Refine worker error: {exc}")
            with stats_lock:
                done = stats["refined"] + stats["refine_skipped"] + stats["refine_failed"]
                refined_ok = stats["refined"]
                refined_skipped = stats["refine_skipped"]
                refined_failed = stats["refine_failed"]
            eta_suffix = context.progress_eta_suffix(
                started_at=refine_started_at,
                completed=done,
                total=len(frame_items),
            )
            context.live_log(
                f"  [REP Prompt {done}/{len(frame_items)}] "
                f"({refined_ok} refined, {refined_skipped} skipped, "
                f"{refined_failed} failed{eta_suffix})"
            )

    # Bounded join: gen_queue.join() alone can hang forever if every worker
    # thread somehow died (sentinels are only enqueued after the join). Wait
    # while at least one worker is alive; if all workers are gone with work
    # still queued, drain the leftovers and count them as failed so the clip
    # gate blocks instead of the job hanging until the stuck-watchdog.
    with gen_queue.all_tasks_done:
        while gen_queue.unfinished_tasks:
            if not any(worker.is_alive() for worker in gen_workers):
                break
            gen_queue.all_tasks_done.wait(timeout=1.0)
    dropped_items = 0
    while True:
        try:
            leftover = gen_queue.get_nowait()
        except Empty:
            break
        if leftover is not None:
            dropped_items += 1
        gen_queue.task_done()
    if dropped_items:
        with stats_lock:
            stats["gen_failed"] += dropped_items
        context.log_err(
            f"  All video generation workers exited unexpectedly -- "
            f"{dropped_items} queued frame(s) counted as failed"
        )
    for _ in gen_workers:
        gen_queue.put(None)
    for worker in gen_workers:
        worker.join(timeout=30.0)

    context.log_ok(
        f"REP video prompt: {stats['refined']} refined, "
        f"{stats['refine_skipped']} skipped, {stats['refine_failed']} failed"
    )
    total_gen_skipped = existing_clip_skips + stats["gen_skipped"]
    context.log_ok(
        f"Generate: {stats['generated']} generated, "
        f"{total_gen_skipped} skipped, {stats['gen_failed']} failed"
    )
    if stats["extended"] or stats["extension_failed"]:
        context.log_ok(f"Extend: {stats['extended']} extended, {stats['extension_failed']} failed")

    return Phase6VideoQueueResult(
        stats=stats,
        rep_prompt_updates=rep_prompt_updates,
        video_updates=video_updates,
    )
