"""Project audio tracks: the master song (A1) and the voiceover (VO).

Tracks live in ``production_state.json`` under ``meta.audio_tracks`` so the
workspace timeline can show them and the final stitch can mix them under the
picture. A1 drives pacing (``audio_sync.register_master_audio``); VO is laid
over the story and the music ducks underneath it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

TRACK_KINDS = {"A1": "music", "VO": "voiceover"}


class AudioTrackError(RuntimeError):
    pass


def _ffmpeg(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise AudioTrackError(f"{name} is not installed or not on PATH.")
    return found


def probe_seconds(path: Path) -> float:
    out = subprocess.run(
        [_ffmpeg("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    try:
        return float(json.loads(out.stdout)["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        raise AudioTrackError(f"Could not read the duration of {path.name}.")


def _has_audio_stream(path: Path) -> bool:
    out = subprocess.run(
        [_ffmpeg("ffprobe"), "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    try:
        return bool(json.loads(out.stdout).get("streams"))
    except ValueError:
        return False


def list_audio_tracks(project_root: Path) -> list[dict[str, Any]]:
    from pipeline.storyatom.production_state import load_production_state

    root = Path(project_root)
    meta = (load_production_state(root) or {}).get("meta") or {}
    tracks = dict(meta.get("audio_tracks") or {})
    master = meta.get("master_audio")
    if "A1" not in tracks and isinstance(master, dict) and master.get("path"):
        tracks["A1"] = {"track": "A1", "kind": "music", "path": master["path"], "name": master.get("name"),
                        "duration_sec": master.get("duration_sec"), "offset_sec": 0.0, "bpm": master.get("bpm")}
    out = []
    for track_id in ("A1", "VO"):
        item = tracks.get(track_id)
        if isinstance(item, dict) and item.get("path") and (root / item["path"]).is_file():
            out.append({**item, "track": track_id})
    return out


def register_audio_track(project_root: Path, source: Path, *, track: str, name: str | None = None,
                         offset_sec: float = 0.0, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Copy an audio file into ``media/audio`` and record it as a project track."""
    from pipeline.storyatom.production_state import load_production_state, save_production_state

    if track not in TRACK_KINDS:
        raise AudioTrackError(f"Unknown track {track}; use A1 or VO.")
    root = Path(project_root).resolve()
    src = Path(source)
    src = (src if src.is_absolute() else root / src).resolve()
    if not src.is_file():
        raise AudioTrackError(f"Audio file not found: {source}")
    audio_dir = root / "media" / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    dest = audio_dir / src.name
    if src != dest.resolve():
        shutil.copy2(src, dest)
    record = {
        "track": track, "kind": TRACK_KINDS[track], "path": dest.relative_to(root).as_posix(),
        "name": name or src.name, "duration_sec": round(probe_seconds(dest), 3), "offset_sec": float(offset_sec),
        **(extra or {}),
    }
    state = load_production_state(root) or {}
    meta = state.setdefault("meta", {})
    meta.setdefault("audio_tracks", {})[track] = record
    save_production_state(root, state)
    return record


def set_master_audio(project_root: Path, source: Path, *, bpm: float = 120.0) -> dict[str, Any]:
    """Make a song the pacing spine (A1): slice it into blocks and register the track."""
    from pipeline.media.audio_sync import register_master_audio

    root = Path(project_root).resolve()
    src = Path(source)
    src = (src if src.is_absolute() else root / src).resolve()
    if root not in src.parents or not src.is_file():
        raise AudioTrackError("Choose an audio file inside this project.")
    master = register_master_audio(root, src, bpm=bpm, scope="music_video")
    track = register_audio_track(root, root / master["path"], track="A1", name=master.get("name"),
                                 extra={"bpm": bpm, "blocks": len(master.get("blocks") or [])})
    return {**track, "blocks": master.get("blocks") or []}


def compose_timed_voiceover(project_root: Path, lines: list[dict[str, Any]], *, duration_sec: float,
                            output: Path) -> Path:
    """Place already generated line assets at their authored seconds on a silent master track."""
    root = Path(project_root).resolve()
    if not lines or duration_sec <= 0:
        raise AudioTrackError("A timed voiceover needs at least one line and a positive duration.")
    ordered = sorted(lines, key=lambda line: float(line["start_sec"]))
    if any(float(line["start_sec"]) < 0 or float(line["start_sec"]) >= duration_sec for line in ordered):
        raise AudioTrackError("A voiceover cue falls outside the agreed video duration.")
    if any(float(right["start_sec"]) <= float(left["start_sec"])
           for left, right in zip(ordered, ordered[1:])):
        raise AudioTrackError("Timed voiceover cues must have unique increasing start times.")
    output = Path(output).resolve()
    if root not in output.parents:
        raise AudioTrackError("Timed voiceover output must stay inside the project audio directory.")
    for line in ordered:
        path = Path(line["path"])
        if not path.is_absolute():
            path = root / path
        path = path.resolve()
        if root not in path.parents or not path.is_file():
            raise AudioTrackError(f"Voiceover line audio is missing or outside the project: {path.name}")
    for index, line in enumerate(ordered):
        if index + 1 < len(ordered):
            cue_end = float(ordered[index + 1]["start_sec"])
        else:
            cue_end = duration_sec
        line_duration = float(line.get("duration_sec") or 0.0)
        if line_duration <= 0 or float(line["start_sec"]) + line_duration > cue_end + 0.05:
            raise AudioTrackError("A narration line overlaps the next cue or exceeds the agreed cut duration.")

    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [_ffmpeg("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
           f"anullsrc=channel_layout=stereo:sample_rate=44100:duration={duration_sec:.3f}"]
    for line in ordered:
        path = Path(line["path"])
        if not path.is_absolute():
            path = root / path
        cmd += ["-i", str(path)]
    filters = ["[0:a]anull[base]"]
    labels = ["[base]"]
    for index, line in enumerate(ordered, 1):
        delay = round(float(line["start_sec"]) * 1000)
        label = f"vo{index}"
        filters.append(f"[{index}:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                       f"atrim=duration={float(line['duration_sec']):.3f},adelay=delays={delay}|{delay}[{label}]")
        labels.append(f"[{label}]")
    filters.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:normalize=0,"
                   "alimiter=limit=0.95[mix]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "[mix]", "-c:a", "libmp3lame",
            "-q:a", "2", "-t", f"{duration_sec:.3f}", str(output)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0 or not output.is_file():
        raise AudioTrackError(f"Timed voiceover assembly failed: {proc.stderr.strip()[:600]}")
    return output


def mix_tracks_under_video(video: Path, tracks: list[dict[str, Any]], project_root: Path, output: Path) -> Path:
    """Lay A1 (music) and VO (voiceover) under a cut. Music ducks under the voice.

    The clips' own sound stays in the bed with the music under it (a clip the edit muted is already silent);
    the voice ducks both. The result is trimmed to the picture.
    """
    root = Path(project_root)
    by_id = {t["track"]: t for t in tracks}
    if not by_id:
        raise AudioTrackError("No audio tracks to mix.")
    duration = probe_seconds(video)
    cmd = [_ffmpeg("ffmpeg"), "-y", "-v", "error", "-i", str(video)]
    inputs: dict[str, int] = {}
    for track_id in ("A1", "VO"):
        if track_id in by_id:
            cmd += ["-i", str(root / by_id[track_id]["path"])]
            inputs[track_id] = len(inputs) + 1
    filters = []
    bed = None
    clip_sound = _has_audio_stream(video)
    if "A1" in inputs and clip_sound:
        filters.append(f"[{inputs['A1']}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,volume=0.6[music]")
        filters.append("[0:a]volume=0.9[clips]")
        filters.append("[clips][music]amix=inputs=2:duration=first:normalize=0[bed]")
        bed = "[bed]"
    elif "A1" in inputs:
        filters.append(f"[{inputs['A1']}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,volume=0.85[bed]")
        bed = "[bed]"
    elif clip_sound:
        filters.append("[0:a]volume=0.9[bed]")
        bed = "[bed]"
    if "VO" in inputs:
        delay_ms = int(max(0.0, float(by_id["VO"].get("offset_sec") or 0.0)) * 1000)
        filters.append(f"[{inputs['VO']}:a]adelay={delay_ms}|{delay_ms},volume=1.15,asplit=2[vo][vokey]")
        if bed:
            filters.append(f"{bed}[vokey]sidechaincompress=threshold=0.04:ratio=8:attack=15:release=450[ducked]")
            filters.append("[ducked][vo]amix=inputs=2:duration=first:normalize=0[mix]")
        else:
            filters.append("[vokey]anullsink")
            filters.append("[vo]apad[mix]")
    else:
        filters.append(f"{bed}anull[mix]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "0:v", "-map", "[mix]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{duration:.3f}", "-movflags", "+faststart", str(output)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0 or not output.is_file():
        raise AudioTrackError(f"Audio mix failed: {proc.stderr.strip()[:600]}")
    return output
