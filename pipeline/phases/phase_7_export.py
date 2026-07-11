"""Phase 7 deterministic video export driver."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from media.ffmpeg_runner import run_ffmpeg, run_ffprobe
from media.paths import video_clips_dir
from pipeline import reporting as _pipeline_reporting
from pipeline.manifest_runtime import mark_project_complete, read_manifest
from pipeline.phase6_transitions import exportable_transition_path_for_pair
from pipeline.runtime.log import (
    DIM,
    YELLOW,
    emit_substage,
    log,
    log_err,
    log_header,
    log_ok,
    log_warn,
)
from pipeline.runtime.timer import Timer


@dataclass(frozen=True)
class Phase7ExportContext:
    project_dir: Path
    phase_timers: dict[str, Any]
    timer_factory: Callable[[], Any]
    read_manifest: Callable[[], dict[str, Any]]
    video_clips_dir: Callable[[], str | Path]
    run_ffmpeg: Callable[..., Any]
    run_ffprobe: Callable[..., Any]
    graph_store_factory: Callable[..., Any]
    adjust_dialogue_segments_from_real_durations: Callable[[Path, Any], int]
    mark_project_complete: Callable[..., Any]
    collect_files_in: Callable[[Path], list[Path]]
    save_phase_report: Callable[[int, Any, str, Any, list[Path]], None]
    emit_substage: Callable[..., None]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    log_err: Callable[[str], None]
    yellow: str = ""
    dim: str = ""


def run_phase_7_export(context: Phase7ExportContext, *, dry_run: bool = False) -> str:
    """
    Run Phase 7 deterministic export via ffmpeg.

    Steps:
      1. Build ordered clip list from manifest frames.
      2. Normalize every clip.
      3. Write concat_list.txt.
      4. Stitch with ffmpeg concat.
      5. Normalize audio.
      6. Verify the final export.
      7. Close the manifest.
    """
    context.log_header("PHASE 7 -- Export (ffmpeg)")
    context.emit_substage(phase=7, stage="7", label="Exporting final video")
    timer = context.timer_factory()
    context.phase_timers["phase_7"] = timer

    base = context.project_dir
    manifest = context.read_manifest()
    slug = manifest.get("slug", "project")

    clips_dir = base / context.video_clips_dir()
    normalized_dir = base / context.video_clips_dir() / "normalized"
    assembled_dir = base / "video" / "assembled"
    export_dir = base / "video" / "export"

    for directory in (normalized_dir, assembled_dir, export_dir):
        directory.mkdir(parents=True, exist_ok=True)

    draft_path = assembled_dir / f"project_{slug}_draft.mp4"
    final_path = export_dir / f"project_{slug}_final.mp4"
    concat_list = assembled_dir / "concat_list.txt"

    context.log("Step 1 -- Building ordered clip list from manifest ...")
    manifest = context.read_manifest()
    frames = manifest.get("frames", [])
    if not frames and not dry_run:
        context.log_warn("manifest.frames[] is empty -- nothing to export, attempting fallback.")

    def frame_sort_key(frame: dict[str, Any]) -> float:
        return float(frame.get("sequenceIndex", 0))

    sorted_frames = sorted(frames, key=frame_sort_key)
    ordered_frame_clips: list[tuple[str, list[Path]]] = []

    def append_unique_clip(target: list[Path], path: Path) -> None:
        try:
            resolved = path.resolve()
            if target and target[-1].resolve() == resolved:
                return
        except Exception:  # noqa: BLE001
            if target and target[-1] == path:
                return
        target.append(path)

    for frame in sorted_frames:
        seq = frame.get("sequenceIndex", "")
        frame_id = frame.get("frameId", "")
        frame_clips: list[Path] = []
        video_ref = str(frame.get("videoPath") or frame.get("video_path") or "").strip()
        if video_ref:
            ref_path = Path(video_ref)
            if not ref_path.is_absolute():
                ref_path = base / ref_path
            if ref_path.exists():
                append_unique_clip(frame_clips, ref_path)
                ordered_frame_clips.append((str(frame_id), frame_clips))
                continue
            context.log_warn(f"  Manifest videoPath missing for frame {frame_id}: {video_ref}")

        chunk_pattern = list(clips_dir.glob(f"{seq}_{frame_id}_c*.mp4"))
        if chunk_pattern:
            for clip in sorted(chunk_pattern):
                append_unique_clip(frame_clips, clip)
        elif seq and (clips_dir / f"{seq}_{frame_id}.mp4").exists():
            append_unique_clip(frame_clips, clips_dir / f"{seq}_{frame_id}.mp4")
        elif (clips_dir / f"{frame_id}.mp4").exists():
            append_unique_clip(frame_clips, clips_dir / f"{frame_id}.mp4")
        else:
            fallback = sorted(clips_dir.glob(f"*{frame_id}*.mp4"))
            if fallback:
                for clip in fallback:
                    append_unique_clip(frame_clips, clip)
            else:
                context.log_warn(f"  No clip found for frame {frame_id} -- skipping")
        if frame_clips:
            ordered_frame_clips.append((str(frame_id), frame_clips))

    ordered_clips: list[Path] = []
    for index, (frame_id, frame_clips) in enumerate(ordered_frame_clips):
        for clip in frame_clips:
            append_unique_clip(ordered_clips, clip)
        if index < len(ordered_frame_clips) - 1:
            next_frame_id = ordered_frame_clips[index + 1][0]
            transition_path = exportable_transition_path_for_pair(
                base,
                f"{frame_id}__{next_frame_id}",
            )
            if transition_path is not None:
                append_unique_clip(ordered_clips, transition_path)

    if not ordered_clips and not dry_run:
        ordered_clips = sorted(clips_dir.rglob("*.mp4"))
        if not ordered_clips:
            # Fail loud — the rest of the pipeline assumes at least one clip
            # exists. Without this guard we proceed into normalize / concat
            # with an empty list and only fail several steps later with a
            # cryptic ffmpeg error.
            context.log_err(f"No clips found in {context.video_clips_dir()}/ -- cannot export")
            raise RuntimeError(
                "Phase 7 export blocked: no video clips found. "
                "Phase 6 must produce clips before export can run."
            )
        context.log_warn(
            f"manifest.frames[] had no clip refs -- using {len(ordered_clips)} "
            f"clips found in {context.video_clips_dir()}/ (alphabetical order)."
        )

    context.log_ok(f"Step 1 done -- {len(ordered_clips)} clip(s) in timeline order")

    context.log(f"Step 2 -- Normalizing {len(ordered_clips)} clip(s) ...")
    normalized_clips: list[Path] = []
    failed_normalized: set[Path] = set()

    for clip in ordered_clips:
        out_path = normalized_dir / clip.name
        normalized_clips.append(out_path)

        if out_path.exists():
            context.log(f"  (skip -- already normalized: {clip.name})", context.dim)
            continue

        has_audio = False
        if not dry_run:
            probe = context.run_ffprobe(
                [
                    "-v",
                    "error",
                    "-select_streams",
                    "a",
                    "-show_entries",
                    "stream=codec_type",
                    "-of",
                    "csv=p=0",
                    str(clip),
                ],
                step_label=f"ffprobe audio-check {clip.name}",
            )
            has_audio = "audio" in probe.stdout

        if has_audio or dry_run:
            normalize_result = context.run_ffmpeg(
                [
                    "-y",
                    "-i",
                    str(clip),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "18",
                    "-r",
                    "24",
                    "-video_track_timescale",
                    "24000",
                    "-vf",
                    "scale=1280:720:force_original_aspect_ratio=decrease,"
                    "pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-movflags",
                    "+faststart",
                    str(out_path),
                ],
                step_label=f"normalize {clip.name}",
                dry_run=dry_run,
            )
        else:
            context.log(f"  (no audio in {clip.name} -- adding silent track)", context.yellow)
            normalize_result = context.run_ffmpeg(
                [
                    "-y",
                    "-i",
                    str(clip),
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=48000:cl=stereo",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "18",
                    "-r",
                    "24",
                    "-video_track_timescale",
                    "24000",
                    "-vf",
                    "scale=1280:720:force_original_aspect_ratio=decrease,"
                    "pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    str(out_path),
                ],
                step_label=f"normalize+silence {clip.name}",
                dry_run=dry_run,
            )
        if not dry_run and normalize_result.returncode != 0:
            context.log_err(f"  Normalize failed for {clip.name} (exit={normalize_result.returncode})")
            failed_normalized.add(out_path)
            stderr_tail = (normalize_result.stderr or "").strip().splitlines()[-3:]
            if stderr_tail:
                context.log_warn("  " + " | ".join(stderr_tail))

    if not dry_run:
        existing_normalized = [
            path
            for path in normalized_clips
            if path not in failed_normalized and path.exists() and path.stat().st_size > 5000
        ]
        if not existing_normalized:
            context.log_err(f"Step 2 FAILED -- 0 of {len(normalized_clips)} clips were normalized")
            context.log_warn("Cannot proceed with concat -- no normalized clips exist")
            context.save_phase_report(7, timer, "ffmpeg_export", None, [])
            raise RuntimeError(
                f"Phase 7 export failed: 0 of {len(normalized_clips)} clips normalized. "
                "Verify Phase 6 produced valid MP4 clips."
            )
        if len(existing_normalized) < len(normalized_clips):
            context.log_warn(
                f"Step 2 partial -- {len(existing_normalized)} of {len(normalized_clips)} clips normalized"
            )
        normalized_clips = existing_normalized

    context.log_ok(f"Step 2 done -- {len(normalized_clips)} clip(s) normalized")

    context.log("Step 3 -- Writing concat_list.txt ...")
    if not dry_run:
        lines = [f"file '{str(path.resolve())}'\n" for path in normalized_clips]
        concat_list.write_text("".join(lines))
        context.log_ok(f"Step 3 done -- {concat_list} ({len(lines)} entries)")
    else:
        context.log(
            f"[DRY-RUN] Would write {concat_list} with {len(ordered_clips)} entries",
            context.yellow,
        )

    context.log("Step 4 -- Stitching clips via ffmpeg concat ...")
    concat_result = context.run_ffmpeg(
        [
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(draft_path),
        ],
        step_label="concat stitch",
        dry_run=dry_run,
    )
    if not dry_run and (concat_result.returncode != 0 or not draft_path.exists()):
        raise RuntimeError(f"Phase 7 export failed during concat stitch (exit={concat_result.returncode})")
    context.log_ok(f"Step 4 done -> {draft_path.name}")

    context.log("Step 5 -- Normalizing audio to -16 LUFS ...")
    loudnorm_result = context.run_ffmpeg(
        [
            "-y",
            "-i",
            str(draft_path),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:v",
            "copy",
            "-movflags",
            "+faststart",
            str(final_path),
        ],
        step_label="loudnorm",
        dry_run=dry_run,
    )
    if not dry_run and (loudnorm_result.returncode != 0 or not final_path.exists()):
        raise RuntimeError(f"Phase 7 export failed during loudnorm (exit={loudnorm_result.returncode})")
    context.log_ok(f"Step 5 done -> {final_path.name}")

    context.log("Step 6 -- Verifying export with ffprobe ...")
    if not dry_run:
        probe_result = context.run_ffprobe(
            [
                "-v",
                "error",
                "-show_entries",
                "format=duration,size,bit_rate",
                "-show_entries",
                "stream=codec_name,width,height,r_frame_rate,sample_rate",
                "-of",
                "json",
                str(final_path),
            ],
            step_label="ffprobe verify",
        )
        if probe_result.returncode != 0:
            raise RuntimeError(f"Phase 7 export verification failed (exit={probe_result.returncode})")

        probe_data = json.loads(probe_result.stdout)
        fmt = probe_data.get("format", {})
        streams = probe_data.get("streams", [])

        # Hard gates: the export is the deliverable. A missing or empty
        # file, or a stream with no video, must surface as an error — not
        # a log line buried in the build feed. The frontend export route
        # downstream reads the final file directly and would return 404
        # to the user; better to block here.
        if not final_path.exists():
            raise RuntimeError(
                "Phase 7 export failed: final file is missing after ffmpeg loudnorm + ffprobe. "
                "Check ffmpeg loudnorm step logs."
            )
        file_size = final_path.stat().st_size
        if file_size == 0:
            raise RuntimeError(
                f"Phase 7 export failed: final file {final_path.name} is 0 bytes. "
                "ffmpeg loudnorm did not write a valid stream."
            )

        duration = float(fmt.get("duration", 0))
        video_streams = [
            stream
            for stream in streams
            if stream.get("codec_name") in ("h264", "hevc", "vp9", "av1")
        ]
        audio_streams = [
            stream
            for stream in streams
            if stream.get("codec_name") in ("aac", "mp3", "opus", "flac")
        ]

        if not video_streams:
            raise RuntimeError(
                "Phase 7 export failed: no recognized video stream in the final file. "
                "Phase 6 clips were likely audio-only or corrupted."
            )
        if not audio_streams:
            # Audio-only is a softer condition — many silent shorts are
            # legitimately mute. Surface as a warning so the user can
            # decide whether to revisit dialogue generation.
            context.log_warn("Final export has no audio track.")

        video_stream = video_streams[0] if video_streams else {}
        audio_stream = audio_streams[0] if audio_streams else {}
        resolution = f"{video_stream.get('width', '?')}x{video_stream.get('height', '?')}"
        codec_str = f"{video_stream.get('codec_name','?')}/{audio_stream.get('codec_name','?')}"

        context.log_ok(
            f"Export verified -- duration={duration:.1f}s  "
            f"size={file_size // (1024 * 1024)}MB  "
            f"codec={codec_str}  res={resolution}"
        )

        try:
            graph_store = context.graph_store_factory(str(base))
            graph = graph_store.load()
            adjusted_dialogue_lines = context.adjust_dialogue_segments_from_real_durations(base, graph)
            if adjusted_dialogue_lines:
                context.log_ok(
                    "Dialogue timing refreshed from real clip durations -- "
                    f"{adjusted_dialogue_lines} line(s) updated"
                )
            else:
                context.log(
                    "Dialogue timing refresh skipped -- no multi-frame caption changes detected",
                    context.dim,
                )
        except Exception as exc:  # noqa: BLE001
            context.log_warn(f"Dialogue timing refresh failed -- continuing: {exc}")

        context.log("Step 7 -- Closing manifest ...")
        rel_export = (Path("video") / "export" / final_path.name).as_posix()
        context.mark_project_complete(
            export_path=rel_export,
            export_duration=duration,
            export_size_bytes=file_size,
            export_codec=codec_str,
            export_resolution=resolution,
        )
        context.log_ok("Manifest closed -- project complete")

        created_files = context.collect_files_in(export_dir) + context.collect_files_in(assembled_dir)
        context.save_phase_report(7, timer, "ffmpeg_export", None, created_files)

        context.log_ok(f"Phase 7 complete in {timer.elapsed_str()}")
        return final_path.as_posix()

    context.log("[DRY-RUN] Would run ffprobe and close manifest", context.yellow)
    return final_path.as_posix()


@dataclass
class _Phase7ActiveConfig:
    project_dir: Path
    save_phase_report_fn: Callable[..., None]


_active: _Phase7ActiveConfig | None = None


def setup_phase_7(
    *,
    project_dir: Path,
    save_phase_report_fn: Callable[..., None],
) -> None:
    """Bind the active state for the no-arg phase_7 driver."""
    global _active
    _active = _Phase7ActiveConfig(
        project_dir=project_dir,
        save_phase_report_fn=save_phase_report_fn,
    )


def _require_active() -> _Phase7ActiveConfig:
    if _active is None:
        raise RuntimeError(
            "phase_7_export is not initialized — call setup_phase_7(...) "
            "before phase_7_video_export."
        )
    return _active


def phase_7_video_export(dry_run: bool, phase_timers: dict[str, Any]) -> str:
    """Phase 7 -- deterministic export via ffmpeg."""
    cfg = _require_active()

    def graph_store_factory(*args, **kwargs):
        from pipeline.graph.store import GraphStore

        return GraphStore(*args, **kwargs)

    def adjust_dialogue_segments(project_dir: Path, graph: Any) -> int:
        from pipeline.graph.parser import adjust_dialogue_segments_from_real_durations

        return adjust_dialogue_segments_from_real_durations(project_dir, graph)

    return run_phase_7_export(
        Phase7ExportContext(
            project_dir=cfg.project_dir,
            phase_timers=phase_timers,
            timer_factory=Timer,
            read_manifest=read_manifest,
            video_clips_dir=video_clips_dir,
            run_ffmpeg=run_ffmpeg,
            run_ffprobe=run_ffprobe,
            graph_store_factory=graph_store_factory,
            adjust_dialogue_segments_from_real_durations=adjust_dialogue_segments,
            mark_project_complete=mark_project_complete,
            collect_files_in=_pipeline_reporting.collect_files_in,
            save_phase_report=cfg.save_phase_report_fn,
            emit_substage=emit_substage,
            log=log,
            log_header=log_header,
            log_ok=log_ok,
            log_warn=log_warn,
            log_err=log_err,
            yellow=YELLOW,
            dim=DIM,
        ),
        dry_run=dry_run,
    )


__all__ = [
    "Phase7ExportContext",
    "phase_7_video_export",
    "run_phase_7_export",
    "setup_phase_7",
]
