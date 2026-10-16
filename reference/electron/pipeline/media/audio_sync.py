"""Audio-driven editing and waveform synchronization for Morpheus Wire.

Song-locked editing:
- The project's song or soundtrack sits on audio track A1 under the video.
- For music videos, the timeline is auto-sliced into bars/beats to drive Story Atom scene/cut pacing.
- Rendered video shots are synchronized against the master track using 16-band onset loudness envelopes
  and Pearson cross-correlation (best lag calculation).
- Slipping shifts sourceInMs while preserving timeline cut slot; moving shifts startMs.
"""
from __future__ import annotations

import array
import json
import logging
import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from media.ffmpeg_runner import run_ffmpeg, run_ffprobe

LOGGER = logging.getLogger("morpheuswire-audio")

RATE = 8000
FRAME = 80  # 10 ms at 8 kHz
BANDS = 16
WIN = 256   # 32 ms analysis window, 10 ms hop

# Precompute Hann window
HANN = [0.5 - 0.5 * math.cos((2.0 * math.pi * i) / (WIN - 1)) for i in range(WIN)]

# Log-spaced band edges from ~100 Hz to ~3900 Hz
def _compute_band_edges() -> list[int]:
    lo, hi = 100.0, 3900.0
    edges: list[int] = []
    for b in range(BANDS + 1):
        freq = lo * math.pow(hi / lo, b / BANDS)
        bin_idx = max(1, round(freq / (RATE / WIN)))
        edges.append(bin_idx)
    return edges

BAND_EDGES = _compute_band_edges()


def _fft_mag(re: list[float], im: list[float]) -> None:
    """In-place radix-2 Cooley-Tukey FFT."""
    n = len(re)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            re[i], re[j] = re[j], re[i]
            im[i], im[j] = im[j], im[i]
    length = 2
    while length <= n:
        ang = -2.0 * math.pi / length
        w_step_r, w_step_i = math.cos(ang), math.sin(ang)
        half = length // 2
        for i in range(0, n, length):
            wr, wi = 1.0, 0.0
            for k in range(half):
                ur, ui = re[i + k], im[i + k]
                vr = re[i + k + half] * wr - im[i + k + half] * wi
                vi = re[i + k + half] * wi + im[i + k + half] * wr
                re[i + k] = ur + vr
                im[i + k] = ui + vi
                re[i + k + half] = ur - vr
                im[i + k + half] = ui - vi
                new_wr = wr * w_step_r - wi * w_step_i
                wi = wr * w_step_i + wi * w_step_r
                wr = new_wr
        length <<= 1


def probe_audio_file(file_path: Path | str) -> dict[str, Any]:
    """Inspect duration, sample rate, and channels using ffprobe."""
    target = Path(file_path)
    if not target.is_file():
        raise FileNotFoundError(f"Audio file not found: {target}")

    cmd = [
        "-v", "error",
        "-show_entries", "format=duration,format_name:stream=sample_rate,channels,codec_type",
        "-of", "json",
        str(target),
    ]
    res = run_ffprobe(cmd, step_label="probe_audio_file")
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {target}: {res.stderr}")

    try:
        data = json.loads(res.stdout or "{}")
    except Exception as e:
        raise RuntimeError(f"Failed to parse ffprobe json output: {e}") from e

    format_info = data.get("format") or {}
    duration_sec = float(format_info.get("duration") or 0.0)

    sample_rate = 44100
    channels = 2
    for stream in data.get("streams") or []:
        if stream.get("codec_type") == "audio":
            sample_rate = int(stream.get("sample_rate") or sample_rate)
            channels = int(stream.get("channels") or channels)
            break

    return {
        "path": str(target),
        "duration_sec": duration_sec,
        "duration_ms": int(duration_sec * 1000),
        "sample_rate": sample_rate,
        "channels": channels,
        "format": format_info.get("format_name", ""),
    }


def compute_audio_fingerprint(
    file_path: Path | str,
    start_sec: float = 0.0,
    dur_sec: float = 0.0,
) -> tuple[list[float], int]:
    """Decode audio chunk to mono 8 kHz s16le and calculate 16-band onset loudness fingerprint.

    Returns (flattened_bands_data, num_frames).
    """
    target = Path(file_path)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {target}")

    start = max(0.0, float(start_sec))
    duration = max(0.05, float(dur_sec))

    args = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel", "error",
        "-ss", f"{start:.3f}",
        "-t", f"{duration:.3f}",
        "-i", str(target),
        "-vn",
        "-ac", "1",
        "-ar", str(RATE),
        "-f", "s16le",
        "-",
    ]
    proc = subprocess.run(args, capture_output=True)
    if proc.returncode != 0:
        return [], 0

    raw_bytes = proc.stdout
    sample_count = len(raw_bytes) // 2
    if sample_count < WIN:
        return [], 0

    samples = array.array("h")
    samples.frombytes(raw_bytes[: sample_count * 2])

    frames = max(0, (len(samples) - WIN) // FRAME)
    if frames <= 1:
        return [], 0

    energy: list[float] = [0.0] * (frames * BANDS)
    re: list[float] = [0.0] * WIN
    im: list[float] = [0.0] * WIN

    for f in range(frames):
        at = f * FRAME
        for i in range(WIN):
            re[i] = (samples[at + i] / 32768.0) * HANN[i]
            im[i] = 0.0
        _fft_mag(re, im)
        for b in range(BANDS):
            e = 0.0
            k_start = BAND_EDGES[b]
            k_end = max(BAND_EDGES[b] + 1, BAND_EDGES[b + 1])
            for k in range(k_start, k_end):
                e += re[k] * re[k] + im[k] * im[k]
            energy[f * BANDS + b] = math.log1p(e * 1000.0)

    # Onset delta: positive rises in log energy
    data: list[float] = [0.0] * (frames * BANDS)
    for f in range(1, frames):
        for b in range(BANDS):
            diff = energy[f * BANDS + b] - energy[(f - 1) * BANDS + b]
            data[f * BANDS + b] = max(0.0, diff)

    return data, frames


def best_lag(
    needle: list[float],
    hay: list[float],
    bands: int = BANDS,
) -> dict[str, Any]:
    """Find best placement of needle in haystack using Pearson correlation."""
    n = len(needle)
    if n < 20 * bands or len(hay) < n:
        return {"offset": 0, "score": 0.0, "margin": 0.0, "scores": []}

    n_mean = sum(needle) / n
    n_var = sum((v - n_mean) ** 2 for v in needle)
    if n_var <= 1e-12:
        return {"offset": 0, "score": 0.0, "margin": 0.0, "scores": []}

    sqrt_n_var = math.sqrt(n_var)
    scores: list[float] = []

    for off in range(0, len(hay) - n + 1, bands):
        h_slice = hay[off : off + n]
        h_sum = sum(h_slice)
        h_sq = sum(v * v for v in h_slice)
        cov = sum((needle[i] - n_mean) * h_slice[i] for i in range(n))
        h_var = h_sq - (h_sum * h_sum) / n
        if h_var > 1e-12:
            scores.append(cov / (sqrt_n_var * math.sqrt(h_var)))
        else:
            scores.append(0.0)

    if not scores:
        return {"offset": 0, "score": 0.0, "margin": 0.0, "scores": []}

    best_idx = 0
    for i in range(1, len(scores)):
        if scores[i] > scores[best_idx]:
            best_idx = i

    best_score = scores[best_idx]
    second_best = 0.0
    for i in range(len(scores)):
        if abs(i - best_idx) > 15 and scores[i] > second_best:
            second_best = scores[i]

    return {
        "offset": best_idx,
        "score": best_score,
        "margin": best_score - second_best,
        "scores": scores,
    }


def nearest_peak(
    scores: list[float],
    at: int,
    radius: int = 35,
    min_score: float = 0.12,
) -> dict[str, Any] | None:
    """Find closest local correlation peak within snap radius."""
    best: dict[str, Any] | None = None
    lo = max(1, at - radius)
    hi = min(len(scores) - 2, at + radius)

    for i in range(lo, hi + 1):
        v = scores[i]
        if v < min_score or v < scores[i - 1] or v < scores[i + 1]:
            continue
        dist = abs(i - at)
        if (
            best is None
            or dist < abs(best["offset"] - at)
            or (dist == abs(best["offset"] - at) and v > best["score"])
        ):
            best = {"offset": i, "score": v}

    return best


def auto_slice_timeline_audio(
    audio_path: Path | str,
    *,
    bpm: float = 120.0,
    beats_per_bar: int = 4,
    target_composite_sec: float = 30.0,
) -> list[dict[str, Any]]:
    """Slice an audio track into bar-aligned 30-second composite blocks and scene cuts.

    Calculates:
    - seconds_per_beat = 60 / bpm
    - seconds_per_bar = seconds_per_beat * beats_per_bar
    - Bars per composite generation block (~30s snapped to full bars)
    - Sub-cuts per block (e.g. 2-bar or 4-bar shots)
    """
    info = probe_audio_file(audio_path)
    total_sec = info["duration_sec"]
    if total_sec <= 0:
        raise ValueError(f"Audio file has zero or invalid duration: {audio_path}")

    sec_per_beat = 60.0 / max(20.0, min(300.0, bpm))
    sec_per_bar = sec_per_beat * max(1, beats_per_bar)

    # Number of bars in target composite block
    bars_per_block = max(1, round(target_composite_sec / sec_per_bar))
    block_dur_sec = bars_per_block * sec_per_bar

    total_bars = math.ceil(total_sec / sec_per_bar)
    composite_blocks: list[dict[str, Any]] = []

    block_idx = 1
    current_bar = 0

    while current_bar < total_bars:
        block_bars = min(bars_per_block, total_bars - current_bar)
        block_start_sec = current_bar * sec_per_bar
        block_end_sec = min(total_sec, (current_bar + block_bars) * sec_per_bar)
        actual_dur_sec = block_end_sec - block_start_sec

        # Partition block into internal shot cuts (e.g. 2-bar or 4-bar beats)
        cuts: list[dict[str, Any]] = []
        shot_bars_step = 2 if block_bars >= 4 else 1
        cut_cursor_bar = 0
        cut_idx = 1

        while cut_cursor_bar < block_bars:
            step = min(shot_bars_step, block_bars - cut_cursor_bar)
            cut_start_bar = current_bar + cut_cursor_bar
            cut_start_sec = cut_start_bar * sec_per_bar
            cut_end_sec = min(total_sec, (cut_start_bar + step) * sec_per_bar)

            cuts.append(
                {
                    "cut_index": cut_idx,
                    "bar_start": cut_start_bar + 1,
                    "bar_end": cut_start_bar + step,
                    "start_sec": round(cut_start_sec - block_start_sec, 3),
                    "end_sec": round(cut_end_sec - block_start_sec, 3),
                    "duration_sec": round(cut_end_sec - cut_start_sec, 3),
                    "timeline_start_sec": round(cut_start_sec, 3),
                    "timeline_end_sec": round(cut_end_sec, 3),
                }
            )
            cut_cursor_bar += step
            cut_idx += 1

        composite_blocks.append(
            {
                "block_id": f"comp_{block_idx:03d}",
                "start_sec": round(block_start_sec, 3),
                "end_sec": round(block_end_sec, 3),
                "duration_sec": round(actual_dur_sec, 3),
                "start_bar": current_bar + 1,
                "end_bar": current_bar + block_bars,
                "bar_count": block_bars,
                "bpm": bpm,
                "beats_per_bar": beats_per_bar,
                "cuts": cuts,
            }
        )
        current_bar += block_bars
        block_idx += 1

    return composite_blocks


def register_master_audio(
    project_dir: Path | str,
    audio_path: Path | str,
    *,
    bpm: float = 120.0,
    scope: str = "music_video",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Ingest a song or audio track as the master track A1 for the project.

    Updates:
    - Copies file to source_files/<filename>
    - Runs auto_slice_timeline_audio
    - Registers A1 track in production_state.json
    - Updates project onboarding config
    """
    root = Path(project_dir)
    src = Path(audio_path)
    if not src.is_file():
        raise FileNotFoundError(f"Master audio source file does not exist: {src}")

    dest_dir = root / "source_files"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / src.name

    if src.resolve() != dest_file.resolve() and not dry_run:
        shutil.copy2(src, dest_file)

    rel_path = f"source_files/{src.name}"
    info = probe_audio_file(dest_file if not dry_run else src)
    blocks = auto_slice_timeline_audio(
        dest_file if not dry_run else src,
        bpm=bpm,
    )

    record: dict[str, Any] = {
        "track": "A1",
        "track_id": "A1",
        "path": rel_path,
        "abs_path": str(dest_file if not dry_run else src),
        "name": src.name,
        "bpm": bpm,
        "scope": scope,
        "duration_sec": info["duration_sec"],
        "duration_ms": info["duration_ms"],
        "sample_rate": info["sample_rate"],
        "channels": info["channels"],
        "blocks": blocks,
    }

    # Save to production_state.json
    try:
        from pipeline.storyatom.production_state import (
            load_production_state,
            save_production_state,
        )

        state = load_production_state(root)
        state.setdefault("artifacts", {})["audio_track_a1"] = {
            "kind": "audio_track",
            "status": "complete",
            "audio_artifact_id": rel_path,
            "source": "user_master_audio",
            "track": "A1",
            "duration_ms": info["duration_ms"],
            "bpm": bpm,
            "block_count": len(blocks),
        }
        state.setdefault("meta", {})["master_audio"] = record
        if not state.get("scope") or state.get("scope") == "agnostic":
            state["scope"] = scope
        save_production_state(root, state)
    except Exception as e:
        LOGGER.warning("Could not sync master audio to production state: %s", e)

    # Save to onboarding_config.json
    onboarding_path = root / "source_files" / "onboarding_config.json"
    onboarding: dict[str, Any] = {}
    if onboarding_path.is_file():
        try:
            onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
        except Exception:
            onboarding = {}

    onboarding["masterAudio"] = record
    if not onboarding.get("scope") or onboarding.get("scope") == "agnostic":
        onboarding["scope"] = scope

    source_files = list(onboarding.get("sourceFiles") or [])
    if rel_path not in source_files:
        source_files.append(rel_path)
    onboarding["sourceFiles"] = list(dict.fromkeys(source_files))

    onboarding_path.write_text(json.dumps(onboarding, indent=2), encoding="utf-8")

    return record


__all__ = [
    "auto_slice_timeline_audio",
    "best_lag",
    "compute_audio_fingerprint",
    "nearest_peak",
    "probe_audio_file",
    "register_master_audio",
]
