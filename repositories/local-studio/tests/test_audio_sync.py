"""Test audio probing, bar slicing, waveform fingerprinting and sync."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from media.ffmpeg_runner import run_ffmpeg
from pipeline.media.audio_sync import (
    auto_slice_timeline_audio,
    best_lag,
    compute_audio_fingerprint,
    nearest_peak,
    probe_audio_file,
    register_master_audio,
)


def _generate_test_audio(path: Path, duration_sec: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Generate rhythmic audio with pulses every 0.25s
    run_ffmpeg([
        "-y",
        "-f", "lavfi",
        "-i", f"sine=f=440:d={duration_sec},volume=enable='gt(mod(t,0.25),0.12)':volume=0",
        "-c:a", "pcm_s16le",
        str(path),
    ])
    return path


def test_probe_audio_file(tmp_path: Path) -> None:
    audio = _generate_test_audio(tmp_path / "song.wav", duration_sec=5)
    info = probe_audio_file(audio)
    assert info["duration_sec"] >= 4.9
    assert info["channels"] >= 1
    assert info["sample_rate"] > 0


def test_auto_slice_timeline_audio(tmp_path: Path) -> None:
    audio = _generate_test_audio(tmp_path / "beat.wav", duration_sec=65)
    # 120 bpm = 2.0s per bar (4 beats)
    # 30s target block = 15 bars = 30.0s per block
    blocks = auto_slice_timeline_audio(audio, bpm=120.0, beats_per_bar=4, target_composite_sec=30.0)
    assert len(blocks) >= 2
    
    first = blocks[0]
    assert first["block_id"] == "comp_001"
    assert first["bar_count"] == 15
    assert first["duration_sec"] == 30.0
    assert len(first["cuts"]) > 0
    
    # Check that cuts are continuous within the block
    cuts = first["cuts"]
    for i in range(len(cuts) - 1):
        assert abs(cuts[i]["end_sec"] - cuts[i + 1]["start_sec"]) < 0.001


def test_fingerprint_and_lag(tmp_path: Path) -> None:
    audio = _generate_test_audio(tmp_path / "synth.wav", duration_sec=6)
    data, frames = compute_audio_fingerprint(audio, start_sec=0.0, dur_sec=3.0)
    assert frames > 10
    assert len(data) == frames * 16

    # Test best lag on self with at least 20 frames (480 entries = 30 frames)
    res = best_lag(data[:480], data, bands=16)
    assert res["score"] > 0.95
    assert res["offset"] == 0


def test_register_master_audio(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj_audio"
    audio = _generate_test_audio(tmp_path / "track.wav", duration_sec=32)

    rec = register_master_audio(
        project_dir,
        audio,
        bpm=120.0,
        scope="music_video",
    )
    assert rec["track"] == "A1"
    assert rec["bpm"] == 120.0
    assert (project_dir / rec["path"]).is_file()
    
    # Check onboarding_config.json
    onboarding = json.loads((project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8"))
    assert onboarding["scope"] == "music_video"
    assert onboarding["masterAudio"]["bpm"] == 120.0
