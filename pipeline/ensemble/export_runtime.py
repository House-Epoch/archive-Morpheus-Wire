"""Deterministic graph-v5 MP4 assembly and verification."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ExportRuntimeError(RuntimeError):
    """Raised when the final media contract cannot be satisfied."""


@dataclass(frozen=True, slots=True)
class ExportResult:
    artifact_id: str
    content_hash: str
    size_bytes: int
    duration_seconds: float
    video_codec: str
    audio_codec: str
    resolution: str
    reused: bool = False
    export_policy: dict[str, Any] | None = None



def file_hash(path: Path | str) -> str:
    """sha256 of a file, streamed."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "")).strip("._") or "project"


def _run(command: list[str], *, label: str) -> None:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[-1200:]
        raise ExportRuntimeError(f"{label} failed with exit {result.returncode}: {detail}")


def _probe(path: Path, ffprobe: str) -> dict[str, Any]:
    result = subprocess.run(
        [
            ffprobe,
            "-v", "error",
            "-show_entries", "format=duration,size:stream=index,codec_type,codec_name,width,height,avg_frame_rate,nb_frames,duration_ts,time_base,sample_aspect_ratio:stream_disposition=attached_pic",
            "-of", "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ExportRuntimeError(f"ffprobe rejected {path.name}: {(result.stderr or '')[-800:]}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ExportRuntimeError(f"ffprobe returned invalid JSON for {path.name}") from exc
    if not isinstance(payload, dict):
        raise ExportRuntimeError(f"ffprobe returned no object for {path.name}")
    return payload


def _stream(payload: dict[str, Any], kind: str) -> dict[str, Any] | None:
    return next(
        (item for item in payload.get("streams") or [] if item.get("codec_type") == kind),
        None,
    )


def _duration(payload: dict[str, Any]) -> float:
    try:
        return float((payload.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _has_measurable_loudness(path: Path, ffmpeg: str) -> bool:
    """Silent/below-gate audio has no finite loudness to normalize.

    FFmpeg can emit NaN samples when loudnorm is applied to such audio and
    AAC correctly refuses them. Preserve the already normalized source track
    when its measured integrated loudness is not finite.
    """
    measured = subprocess.run([ffmpeg, '-hide_banner', '-nostats', '-i', str(path),
        '-vn', '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'],
        capture_output=True, text=True, check=False)
    if measured.returncode:
        raise ExportRuntimeError('Could not measure final audio before normalization')
    blocks = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', measured.stderr or '')
    try:
        result = json.loads(blocks[-1])
        return all(math.isfinite(float(result[key])) for key in ('input_i', 'input_tp'))
    except (IndexError, KeyError, ValueError, TypeError) as exc:
        raise ExportRuntimeError('Final audio loudness measurement is malformed') from exc


def _frame_exact_duration(source_duration: float, *, fps: float = 24.0) -> float:
    """Snap a probed clip to a whole number of export frames.

    Provider files rarely land on 24fps boundaries. ``-r 24`` plus a raw
    ``-t`` then emits one or two extra frames per shot; nine clips on
    strangers_wraps_0824_0715 stacked that into 94.130s against 93.196s of
    source and failed the duration contract after every clip was present.
    """
    frames = max(1, int(round(float(source_duration) * fps)))
    return frames / fps


def _signature(clips: Iterable[Path]) -> tuple[str, list[dict[str, str]]]:
    records = [{"path": path.as_posix(), "sha256": file_hash(path)} for path in clips]
    encoded = json.dumps(records, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), records


def _cached_result(project_dir: Path, final_path: Path, manifest_path: Path, signature: str) -> ExportResult | None:
    if not final_path.is_file() or not manifest_path.is_file():
        return None
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    actual_hash = file_hash(final_path)
    if payload.get("inputSignature") != signature or payload.get("contentHash") != actual_hash:
        return None
    try:
        artifact_id = final_path.relative_to(project_dir).as_posix()
    except ValueError:
        artifact_id = final_path.name
    return ExportResult(
        artifact_id=artifact_id,
        content_hash=actual_hash,
        size_bytes=final_path.stat().st_size,
        duration_seconds=float(payload.get("durationSeconds") or 0.0),
        video_codec=str(payload.get("videoCodec") or "h264"),
        audio_codec=str(payload.get("audioCodec") or "aac"),
        resolution=str(payload.get("resolution") or "1280x720"),
        reused=True,
        export_policy=payload.get('exportPolicy'),
    )


def export_ordered_clips(
    project_dir: Path | str,
    *,
    project_id: str,
    ordered_clip_paths: list[Path],
    variant: str = "final",
    output_dir: Path | str | None = None,
    export_policy: str | None = None,
    source_contracts: list[dict[str, Any]] | None = None,
) -> ExportResult:
    """Normalize, concatenate, loudness-process, and verify ordered clips.

    ``variant`` names the deliverable in the output filename so multi-scope
    projects (film final + trailer) never overwrite each other's MP4.
    ``output_dir`` writes the assembled file off the project tree so a
    download can stream it without persisting a project asset.
    """
    project_dir = Path(project_dir)
    if not ordered_clip_paths:
        raise ExportRuntimeError("final export requires at least one ordered clip")
    for path in ordered_clip_paths:
        if not path.is_file() or path.stat().st_size <= 0:
            raise ExportRuntimeError(f"final export input is missing or empty: {path}")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise ExportRuntimeError("final export requires ffmpeg and ffprobe on PATH")

    native_plan = None
    source_probes = None
    if export_policy is not None:
        from pipeline.ensemble.export_policy import (
            MS_NATIVE_SOURCE_POLICY,
            native_source_plan,
        )
        if export_policy != MS_NATIVE_SOURCE_POLICY:
            raise ExportRuntimeError('Unknown final export policy')
        source_probes = [_probe(path, ffprobe) for path in ordered_clip_paths]
        native_plan = native_source_plan(source_probes, source_contracts or [])

    export_dir = Path(output_dir) if output_dir is not None else project_dir / "video" / "export"
    work_dir = export_dir / ".work"
    export_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    final_path = export_dir / f"project_{_safe(project_id)}_{_safe(variant)}.mp4"
    manifest_path = export_dir / f"project_{_safe(project_id)}_{_safe(variant)}.json"
    signature, source_records = _signature(ordered_clip_paths)
    if native_plan is not None:
        for source, record in zip(native_plan['sources'], source_records, strict=True):
            accepted_artifact = source['accepted_source'].get('artifact')
            if accepted_artifact and accepted_artifact.get('sha256') != record['sha256']:
                raise ExportRuntimeError('Native export bytes differ from the exact accepted artifact hash')
            source['source_sha256'] = record['sha256']
        signature = hashlib.sha256(json.dumps({'inputSignature': signature, 'exportPolicy': native_plan},
            sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    cached = _cached_result(project_dir, final_path, manifest_path, signature)
    if cached is not None:
        return cached

    normalized: list[Path] = []
    expected_duration = 0.0
    any_real_audio = False
    for index, source in enumerate(ordered_clip_paths, 1):
        source_probe = source_probes[index-1] if source_probes is not None else _probe(source, ffprobe)
        if _stream(source_probe, "video") is None:
            raise ExportRuntimeError(f"clip {source.name} has no video stream")
        source_duration = _duration(source_probe)
        if source_duration <= 0:
            raise ExportRuntimeError(f"clip {source.name} has no positive duration")
        clip_duration = _frame_exact_duration(source_duration)
        frame_count = max(1, int(round(clip_duration * 24.0)))
        native_source = native_plan['sources'][index-1] if native_plan else None
        if native_source:
            frame_count = native_source['output_frame_count']
            clip_duration = frame_count / 24.0
        has_audio = _stream(source_probe, "audio") is not None
        any_real_audio = any_real_audio or has_audio
        target = work_dir / f"normalized_{index:04d}.mp4"
        command = [ffmpeg, "-y", "-i", str(source)]
        if not has_audio:
            # Bound the silence generator to the clip. `anullsrc` is infinite,
            # and `-shortest` only approximates the cut against an unbounded
            # input -- the AAC encoder overruns, so a silent clip normalized to
            # roughly double its video length and the export carried that
            # padding into every downstream offset. `-t` before `-i` makes it an
            # input option, which ends the generator exactly.
            command.extend(
                ["-f", "lavfi", "-t", f"{clip_duration:.6f}", "-i", "anullsrc=r=48000:cl=stereo"]
            )
        video_map = '0:v:0'
        audio_map = '0:a:0' if has_audio else '1:a:0'
        video_filter = 'scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1'
        if native_source:
            transform = native_source['transform']
            video_map = '0:' + str(native_source['motion_stream_index'])
            audio_map = '0:' + str(native_source['audio_stream_index'])
            video_filter = (f"scale={transform['scaled_width']}:{transform['scaled_height']}:flags=lanczos,"
                f"pad={native_plan['width']}:{native_plan['height']}:{transform['pad_left']}:{transform['pad_top']},setsar=1")
            if native_source['hold_transform']['added_frames']:
                video_filter += f",tpad=stop_mode=clone:stop={native_source['hold_transform']['added_frames']}"
        command.extend(
            [
                "-map", video_map,
                "-map", audio_map,
                "-vf", video_filter,
                "-r", "24",
                "-frames:v", str(frame_count),
                "-c:v", "libx264",
                # This is a delivery assembly of already-generated media, not
                # a mezzanine master. CRF preserves the visual target while a
                # veryfast preset avoids serially spending minutes per film on
                # compression efficiency that users do not see.
                "-preset", "veryfast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-ar", "48000",
                "-ac", "2",
                # Pad audio to the shot, never trim the shot to the audio.
                # `-shortest` used to end each clip when its shortest stream
                # ended, and provider clips routinely carry audio shorter than
                # video because the dialogue finishes before the shot does.
                # Observed 2026-08-21 on the_last_signal_24f: three of seven
                # clips ran ~1.0-1.2s of audio short, the film came out 64.833s
                # against 68.174s of ordered clips, and the duration contract
                # below rejected the export. It was also silently discarding
                # authored picture. `apad` is unbounded, so the explicit `-t`
                # is what ends the clip -- at exactly the source duration the
                # contract sums.
                "-af", "apad",
                "-t", f"{clip_duration:.6f}",
                "-movflags", "+faststart",
                str(target),
            ]
        )
        _run(command, label=f"normalize clip {index}")
        normalized_probe = _probe(target, ffprobe)
        normalized_duration = _duration(normalized_probe)
        if normalized_duration <= 0 or _stream(normalized_probe, "audio") is None:
            raise ExportRuntimeError(f"normalized clip {index} failed stream validation")
        expected_duration += clip_duration
        normalized.append(target)

    concat_path = work_dir / "concat.txt"
    # Escape single quotes for the ffmpeg concat demuxer (file 'path' lines).
    # Build lines outside f-string expressions so backslashes stay valid Python.
    concat_lines: list[str] = []
    for path in normalized:
        escaped = str(path.resolve()).replace("'", r"'\''")
        concat_lines.append(f"file '{escaped}'\n")
    concat_path.write_text("".join(concat_lines), encoding="utf-8")
    draft = work_dir / "draft.mp4"
    _run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c", "copy", str(draft)],
        label="concatenate clips",
    )
    if any_real_audio and _has_measurable_loudness(draft, ffmpeg):
        _run(
            [
                ffmpeg, "-y", "-i", str(draft),
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2",
                "-t", f"{expected_duration:.6f}",
                "-movflags", "+faststart", str(final_path),
            ],
            label="normalize final audio",
        )
    else:
        os.replace(draft, final_path)

    final_probe = _probe(final_path, ffprobe)
    video = _stream(final_probe, "video")
    audio = _stream(final_probe, "audio")
    duration = _duration(final_probe)
    if video is None or audio is None:
        raise ExportRuntimeError("final MP4 must contain video and audio streams")
    resolution = f"{video.get('width', 0)}x{video.get('height', 0)}"
    expected_resolution = f"{native_plan['width']}x{native_plan['height']}" if native_plan else '1280x720'
    if resolution != expected_resolution or video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
        raise ExportRuntimeError(
            f"final MP4 contract mismatch: {video.get('codec_name')}/{audio.get('codec_name')} {resolution}"
        )
    tolerance = max(0.25, len(normalized) / 24.0)
    if abs(duration - expected_duration) > tolerance:
        raise ExportRuntimeError(
            f"final duration {duration:.3f}s differs from ordered clips {expected_duration:.3f}s"
        )
    if native_plan:
        from fractions import Fraction
        if (Fraction(video.get('avg_frame_rate', '0/1')) != 24
                or int(video.get('nb_frames', 0)) != sum(item['output_frame_count'] for item in native_plan['sources'])):
            raise ExportRuntimeError('Native export changed the accepted motion frame count or rate')
        _run([ffmpeg, '-v', 'error', '-xerror', '-nostdin', '-i', str(final_path),
            '-map', '0:v:0', '-map', '0:a:0', '-f', 'null', '-'], label='decode native final media')
    size_bytes = final_path.stat().st_size
    if size_bytes <= 0:
        raise ExportRuntimeError("final MP4 is empty")
    content_hash = file_hash(final_path)
    try:
        artifact_id = final_path.relative_to(project_dir).as_posix()
    except ValueError:
        artifact_id = final_path.name
    payload = {
        "schemaVersion": 1,
        "projectId": project_id,
        "inputSignature": signature,
        "orderedClips": source_records,
        "artifactId": artifact_id,
        "contentHash": content_hash,
        "sizeBytes": size_bytes,
        "durationSeconds": duration,
        "videoCodec": str(video.get("codec_name") or ""),
        "audioCodec": str(audio.get("codec_name") or ""),
        "resolution": resolution,
        **({'exportPolicy': native_plan} if native_plan else {}),
    }
    manifest_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return ExportResult(
        artifact_id=payload["artifactId"],
        content_hash=content_hash,
        size_bytes=size_bytes,
        duration_seconds=duration,
        video_codec=payload["videoCodec"],
        audio_codec=payload["audioCodec"],
        resolution=resolution,
        export_policy=native_plan,
    )


__all__ = ["ExportResult", "ExportRuntimeError", "export_ordered_clips"]
