"""Phase 6 clip-to-clip transition generation helpers."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pipeline import phase6_video_media


TRANSITION_MODEL = "bytedance/seedance-2.0-fast"
TRANSITION_DURATION = -1
TRANSITION_RESOLUTION = "480p"
TRANSITION_REFERENCE_SECONDS = 3.0
TRANSITION_MAX_ATTEMPTS = 3
TRANSITION_COMPLETE_STATUSES = frozenset({"complete", "skipped_cache"})
TRANSITION_TRACKED_STATUSES = frozenset({"complete", "skipped_cache"})


@dataclass(frozen=True)
class TransitionPair:
    pair_id: str
    previous_frame_id: str
    next_frame_id: str
    previous_clip_path: Path | None
    next_clip_path: Path | None
    tail_path: Path
    head_path: Path
    output_path: Path


@dataclass(frozen=True)
class Phase6TransitionContext:
    project_dir: Path
    dry_run: bool
    pipeline_run_id: str
    phase_env: str
    extract_video_tail: Callable[..., subprocess.CompletedProcess]
    extract_video_head: Callable[..., subprocess.CompletedProcess]
    generate_transition_clip: Callable[..., subprocess.CompletedProcess | None]
    project_relative_path: Callable[[Path, Path], str | None]
    progress_eta_suffix: Callable[..., str]
    emit_substage: Callable[..., None]
    log: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    log_err: Callable[[str], None]
    live_log: Callable[..., None]
    # Checkpoint-validity probe for existing transition outputs (W6).
    # Defaults to the ffprobe-backed validator; injectable for tests.
    video_file_is_valid: Callable[[Path], bool] | None = None


def _transition_output_valid(context: Phase6TransitionContext, path: Path) -> bool:
    validator = context.video_file_is_valid or phase6_video_media.video_file_is_valid
    return bool(validator(path))


def transition_manifest_path(project_dir: Path) -> Path:
    return project_dir / "video" / "transitions" / "manifest.json"


def load_transition_manifest(project_dir: Path) -> dict[str, Any]:
    path = transition_manifest_path(project_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def transition_records(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("transitions", "pairs"):
        value = manifest.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def transition_record_by_pair(project_dir: Path) -> dict[str, dict[str, Any]]:
    return {
        str(record.get("pairId") or "").strip(): record
        for record in transition_records(load_transition_manifest(project_dir))
        if str(record.get("pairId") or "").strip()
    }


def transition_record_is_tracked(record: dict[str, Any] | None) -> bool:
    if not isinstance(record, dict):
        return False
    status = str(record.get("status") or "").strip()
    if status == "skipped_failed":
        try:
            attempts = int(record.get("attemptCount") or 0)
        except (TypeError, ValueError):
            attempts = 0
        return attempts >= TRANSITION_MAX_ATTEMPTS
    return status in TRANSITION_TRACKED_STATUSES


def transition_record_is_exportable(record: dict[str, Any] | None) -> bool:
    if not isinstance(record, dict):
        return False
    return str(record.get("status") or "").strip() in TRANSITION_COMPLETE_STATUSES


def exportable_transition_path_for_pair(project_dir: Path, pair_id: str) -> Path | None:
    record = transition_record_by_pair(project_dir).get(pair_id)
    if not transition_record_is_exportable(record):
        return None
    rel_path = str(record.get("outputPath") or "").strip()
    if not rel_path or rel_path.startswith("file://"):
        return None
    path = Path(rel_path)
    if not path.is_absolute():
        path = project_dir / path
    return path if path.exists() and path.is_file() else None


def required_transition_pair_ids(frame_ids: list[str]) -> list[str]:
    return [
        f"{previous_frame_id}__{next_frame_id}"
        for previous_frame_id, next_frame_id in zip(frame_ids, frame_ids[1:])
    ]


def missing_untracked_transition_pair_ids(project_dir: Path, frame_ids: list[str]) -> list[str]:
    records = transition_record_by_pair(project_dir)
    missing: list[str] = []
    for pair_id in required_transition_pair_ids(frame_ids):
        if not transition_record_is_tracked(records.get(pair_id)):
            missing.append(pair_id)
    return missing


def _write_transition_manifest(project_dir: Path, records: list[dict[str, Any]]) -> None:
    path = transition_manifest_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "model": TRANSITION_MODEL,
        "duration": TRANSITION_DURATION,
        "resolution": TRANSITION_RESOLUTION,
        "referenceSeconds": TRANSITION_REFERENCE_SECONDS,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "transitions": records,
    }
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    tmp_path.replace(path)


def _safe_manifest_path(project_dir: Path, path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        rel = path.relative_to(project_dir).as_posix()
    except ValueError:
        rel = path.name
    if rel.startswith("file://") or rel.startswith("/"):
        return path.name
    return rel


def _sanitize_error_summary(project_dir: Path, value: Any, *, limit: int = 800) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = text.replace(str(project_dir), "PROJECT_DIR")
    text = re.sub(r"file://\S+", "<file-url>", text)
    text = re.sub(r"/home/[^\s'\";]+", "<local-path>", text)
    text = re.sub(r"\s+", " ", text)
    if len(text) > limit:
        return f"{text[:limit]}...<truncated {len(text) - limit} chars>"
    return text


def _transition_prompt(previous_frame_id: str, next_frame_id: str) -> str:
    return (
        "Create a cinematic transition between [Video1] and [Video2]. "
        f"Use [Video1] as the final motion context for frame {previous_frame_id} and "
        f"[Video2] as the incoming motion context for frame {next_frame_id}. "
        "Preserve character identities, wardrobe, location continuity, lighting continuity, "
        "camera physics, and native ambient audio. Do not add new dialogue, captions, "
        "subtitles, text overlays, logos, or watermarks."
    )


def _resolve_clip_path(project_dir: Path, frame_id: str, rel_or_abs: str | None) -> Path | None:
    candidates: list[Path] = []
    if rel_or_abs:
        path = Path(rel_or_abs)
        candidates.append(path if path.is_absolute() else project_dir / path)
    clips_dir = project_dir / "video" / "clips"
    candidates.extend(
        [
            clips_dir / f"{frame_id}.mp4",
            clips_dir / f"{frame_id}.mov",
            clips_dir / f"{frame_id}.webm",
        ]
    )
    for path in candidates:
        if path.exists() and path.is_file():
            return path
    return None


def _frame_video_refs_from_manifest(project_dir: Path) -> dict[str, str]:
    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    refs: dict[str, str] = {}
    for frame in manifest.get("frames", []) if isinstance(manifest, dict) else []:
        if not isinstance(frame, dict):
            continue
        frame_id = str(frame.get("frameId") or "").strip()
        video_ref = str(frame.get("videoPath") or frame.get("video_path") or "").strip()
        if frame_id and video_ref:
            refs[frame_id] = video_ref
    return refs


def build_transition_pairs(
    project_dir: Path,
    frame_ids: list[str],
    video_updates: dict[str, str],
) -> list[TransitionPair]:
    manifest_refs = _frame_video_refs_from_manifest(project_dir)
    transitions_dir = project_dir / "video" / "transitions"
    pairs: list[TransitionPair] = []
    for previous_frame_id, next_frame_id in zip(frame_ids, frame_ids[1:]):
        pair_id = f"{previous_frame_id}__{next_frame_id}"
        previous_ref = video_updates.get(previous_frame_id) or manifest_refs.get(previous_frame_id)
        next_ref = video_updates.get(next_frame_id) or manifest_refs.get(next_frame_id)
        pairs.append(
            TransitionPair(
                pair_id=pair_id,
                previous_frame_id=previous_frame_id,
                next_frame_id=next_frame_id,
                previous_clip_path=_resolve_clip_path(project_dir, previous_frame_id, previous_ref),
                next_clip_path=_resolve_clip_path(project_dir, next_frame_id, next_ref),
                tail_path=transitions_dir / "sources" / f"{pair_id}_tail.mp4",
                head_path=transitions_dir / "sources" / f"{pair_id}_head.mp4",
                output_path=transitions_dir / f"{pair_id}.mp4",
            )
        )
    return pairs


def _record_for_pair(
    project_dir: Path,
    pair: TransitionPair,
    *,
    status: str,
    attempt_count: int,
    error_summary: str = "",
) -> dict[str, Any]:
    return {
        "pairId": pair.pair_id,
        "prevFrameId": pair.previous_frame_id,
        "nextFrameId": pair.next_frame_id,
        "status": status,
        "attemptCount": int(attempt_count),
        "maxAttempts": TRANSITION_MAX_ATTEMPTS,
        "model": TRANSITION_MODEL,
        "duration": TRANSITION_DURATION,
        "resolution": TRANSITION_RESOLUTION,
        "generateAudio": True,
        "sourceClipRefs": {
            "previous": _safe_manifest_path(project_dir, pair.previous_clip_path),
            "next": _safe_manifest_path(project_dir, pair.next_clip_path),
        },
        "extractedRefs": {
            "tail": _safe_manifest_path(project_dir, pair.tail_path),
            "head": _safe_manifest_path(project_dir, pair.head_path),
        },
        "outputPath": _safe_manifest_path(project_dir, pair.output_path),
        "error": error_summary or None,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }


def run_phase6_clip_transitions(
    *,
    frame_ids: list[str],
    video_updates: dict[str, str],
    force_regenerate: bool,
    context: Phase6TransitionContext,
) -> dict[str, int]:
    pairs = build_transition_pairs(context.project_dir, frame_ids, video_updates)
    context.emit_substage(phase=6, stage="6b", label="Rendering clip transitions")
    if not pairs:
        _write_transition_manifest(context.project_dir, [])
        context.log_ok("Clip transitions: 0 required")
        return {"complete": 0, "skipped_failed": 0, "skipped_cache": 0, "skipped_missing_source": 0}

    existing_records = transition_record_by_pair(context.project_dir)
    # Seed from the existing manifest (O10): an interrupt mid-run must not
    # lose prior complete records for pairs that have not been re-processed
    # yet -- every incremental manifest write below includes these seeds.
    # Only pairs in the current timeline are kept so removed frames do not
    # leave stale records behind.
    current_pair_ids = {pair.pair_id for pair in pairs}
    records_by_pair: dict[str, dict[str, Any]] = {
        pair_id: record
        for pair_id, record in existing_records.items()
        if pair_id in current_pair_ids
    }
    stats = {"complete": 0, "skipped_failed": 0, "skipped_cache": 0, "skipped_missing_source": 0}
    started_at = datetime.now(timezone.utc).timestamp()

    context.log(f"Rendering {len(pairs)} clip transition(s) from adjacent timeline pairs")
    for index, pair in enumerate(pairs, 1):
        cached_record = existing_records.get(pair.pair_id)
        if pair.previous_clip_path is None or pair.next_clip_path is None:
            if (
                not force_regenerate
                and transition_record_is_exportable(cached_record)
                and _transition_output_valid(context, pair.output_path)
            ):
                # O10: the source clip vanished, but this pair was already
                # completed and its output mp4 is intact -- keep the complete
                # record instead of demoting it to skipped_missing_source.
                records_by_pair[pair.pair_id] = cached_record
                stats["skipped_cache"] += 1
                _write_transition_manifest(context.project_dir, list(records_by_pair.values()))
                context.live_log(
                    f"  [Transition {index}/{len(pairs)}] {pair.pair_id} source clip missing - "
                    "keeping previously completed transition",
                    color="yellow",
                )
                continue
            record = _record_for_pair(
                context.project_dir,
                pair,
                status="skipped_missing_source",
                attempt_count=0,
                error_summary="previous or next source clip is missing",
            )
            records_by_pair[pair.pair_id] = record
            stats["skipped_missing_source"] += 1
            _write_transition_manifest(context.project_dir, list(records_by_pair.values()))
            context.log_warn(f"  [{index}/{len(pairs)}] {pair.pair_id}: missing source clip - transition skipped")
            continue

        if (
            not force_regenerate
            and transition_record_is_exportable(cached_record)
            and _transition_output_valid(context, pair.output_path)
        ):
            record = _record_for_pair(
                context.project_dir,
                pair,
                status="skipped_cache",
                attempt_count=0,
            )
            records_by_pair[pair.pair_id] = record
            stats["skipped_cache"] += 1
            _write_transition_manifest(context.project_dir, list(records_by_pair.values()))
            context.live_log(
                f"  [Transition {index}/{len(pairs)}] {pair.pair_id} reused from cache",
                color="yellow",
            )
            continue

        if force_regenerate and pair.output_path.exists() and not context.dry_run:
            try:
                pair.output_path.unlink()
            except OSError as exc:
                context.log_warn(f"  {pair.pair_id}: could not remove stale transition before regeneration: {exc}")

        context.log(f"  [{index}/{len(pairs)}] {pair.pair_id}: extracting transition references")
        tail_result = context.extract_video_tail(
            pair.previous_clip_path,
            pair.tail_path,
            tail_seconds=TRANSITION_REFERENCE_SECONDS,
            dry_run=context.dry_run,
        )
        head_result = context.extract_video_head(
            pair.next_clip_path,
            pair.head_path,
            head_seconds=TRANSITION_REFERENCE_SECONDS,
            dry_run=context.dry_run,
        )
        if tail_result.returncode != 0 or head_result.returncode != 0:
            error_summary = _sanitize_error_summary(
                context.project_dir,
                "\n".join(
                    part
                    for part in (
                        tail_result.stderr,
                        tail_result.stdout,
                        head_result.stderr,
                        head_result.stdout,
                    )
                    if part
                ),
            )
            record = _record_for_pair(
                context.project_dir,
                pair,
                status="skipped_failed",
                attempt_count=TRANSITION_MAX_ATTEMPTS,
                error_summary=error_summary or "transition reference extraction failed",
            )
            records_by_pair[pair.pair_id] = record
            stats["skipped_failed"] += 1
            _write_transition_manifest(context.project_dir, list(records_by_pair.values()))
            context.log_err(f"  {pair.pair_id}: reference extraction failed - transition skipped")
            continue

        result: subprocess.CompletedProcess | None = None
        last_error = ""
        for attempt in range(1, TRANSITION_MAX_ATTEMPTS + 1):
            context.log(f"  [{index}/{len(pairs)}] {pair.pair_id}: generating transition attempt {attempt}/3")
            result = context.generate_transition_clip(
                pair.pair_id,
                pair.tail_path,
                pair.head_path,
                _transition_prompt(pair.previous_frame_id, pair.next_frame_id),
                pair.output_path,
                duration=TRANSITION_DURATION,
                resolution=TRANSITION_RESOLUTION,
                model=TRANSITION_MODEL,
                generate_audio=True,
                dry_run=context.dry_run,
            )
            if result is None or result.returncode == 0:
                if context.dry_run or pair.output_path.exists():
                    record = _record_for_pair(
                        context.project_dir,
                        pair,
                        status="complete",
                        attempt_count=attempt,
                    )
                    records_by_pair[pair.pair_id] = record
                    stats["complete"] += 1
                    _write_transition_manifest(context.project_dir, list(records_by_pair.values()))
                    break
            if result is not None:
                last_error = _sanitize_error_summary(
                    context.project_dir,
                    "\n".join(part for part in (result.stderr, result.stdout) if part),
                )
        else:
            record = _record_for_pair(
                context.project_dir,
                pair,
                status="skipped_failed",
                attempt_count=TRANSITION_MAX_ATTEMPTS,
                error_summary=last_error or "transition generation failed after retries",
            )
            records_by_pair[pair.pair_id] = record
            stats["skipped_failed"] += 1
            _write_transition_manifest(context.project_dir, list(records_by_pair.values()))
            context.log_warn(f"  {pair.pair_id}: transition failed after 3 attempts - continuing")

        completed = sum(stats.values())
        eta_suffix = context.progress_eta_suffix(
            started_at=started_at,
            completed=completed,
            total=len(pairs),
        )
        context.live_log(
            f"  [Transition {completed}/{len(pairs)}] "
            f"({stats['complete']} generated, {stats['skipped_cache']} cached, "
            f"{stats['skipped_failed']} failed, {stats['skipped_missing_source']} missing source{eta_suffix})"
        )

    context.log_ok(
        "Transitions: "
        f"{stats['complete']} generated, {stats['skipped_cache']} cached, "
        f"{stats['skipped_failed']} failed, {stats['skipped_missing_source']} missing source"
    )
    return stats
