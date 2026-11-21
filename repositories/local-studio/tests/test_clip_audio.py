"""Clips keep their native sound; muting is an edit-time choice; mixed clips join into one film."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from pipeline.media import clip_audio

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


def _clip(path: Path, *, sound: bool) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=160x90:d=1:r=24"]
    if sound:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-shortest", "-c:a", "aac"]
    subprocess.run([*cmd, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_clip_ids_and_the_saved_mute_list(tmp_path):
    assert [clip_audio.clip_id(v) for v in ("clip_01", "board_02", "3", "video/clips/clip_04.mp4")] == \
        ["clip_01", "clip_02", "clip_03", "clip_04"]
    assert clip_audio.muted_clips(tmp_path) == []
    assert clip_audio.set_muted_clips(tmp_path, ["board_02", "clip_02", "clip_01"]) == ["clip_01", "clip_02"]
    assert clip_audio.muted_clips(tmp_path) == ["clip_01", "clip_02"]
    assert clip_audio.set_muted_clips(tmp_path, []) == [] and clip_audio.muted_clips(tmp_path) == []


@needs_ffmpeg
def test_a_clip_keeps_its_sound_unless_the_edit_mutes_it(tmp_path):
    loud = _clip(tmp_path / "clips/clip_01.mp4", sound=True)
    quiet = _clip(tmp_path / "clips/clip_02.mp4", sound=False)
    assert clip_audio.edit_ready(loud, tmp_path / "work", mute=False) == loud
    muted = clip_audio.edit_ready(loud, tmp_path / "work", mute=True)
    filled = clip_audio.edit_ready(quiet, tmp_path / "work", mute=False)
    for path in (muted, filled):  # each joins with one (silent) audio stream
        assert path != loud and clip_audio.has_audio(path)
        level = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                               capture_output=True, text=True).stderr
        assert "max_volume: -91" in level or "max_volume: -inf" in level


def test_the_director_mutes_clips_while_layering_audio(tmp_path):
    from pipeline.llm.director_chat import validate_actions

    assert validate_actions([{"type": "set_clip_audio", "muted": ["clip_02", ""]}]) == [
        {"type": "set_clip_audio", "muted": ["clip_02"]}]
    clip_audio.set_muted_clips(tmp_path, ["clip_02"])
    assert json.loads((tmp_path / "media/audio/clip_audio.json").read_text()) == {"muted": ["clip_02"]}


def test_clips_are_rendered_with_native_audio_and_asked_for_their_sound():
    import inspect

    from pipeline.directing import director_boards
    from pipeline.media import higgsfield_cli_adapter

    adapter = inspect.getsource(higgsfield_cli_adapter)
    assert '"--generate_audio", "true"' in adapter and '"--generate_audio", "false"' not in adapter
    prompt = inspect.getsource(director_boards.clip_prompt)
    assert "NATIVE SOUND" in prompt and "Do not generate speech" not in prompt
