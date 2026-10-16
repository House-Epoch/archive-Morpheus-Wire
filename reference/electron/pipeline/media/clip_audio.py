"""Each clip's own sound in the edit.

Clips are rendered with native audio (the place, the weather, footsteps, breathing, spoken lines). Muting is an
edit-time choice made while layering audio: the clips listed in ``media/audio/clip_audio.json`` play silent in the
stitched film, and every other clip keeps its sound under any music and voiceover.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Iterable

SETTINGS = Path("media") / "audio" / "clip_audio.json"


def clip_id(value: str) -> str:
    """``clip_01`` from ``clip_01``, ``board_01``, ``1`` or ``video/clips/clip_01.mp4``."""
    token = Path(str(value).strip()).stem
    number = re.search(r"(\d+)$", token)
    if not number:
        raise ValueError(f"{value!r} does not name a clip.")
    return f"clip_{int(number.group(1)):02d}"


def muted_clips(root: Path) -> list[str]:
    try:
        data = json.loads((Path(root) / SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [clip_id(c) for c in data.get("muted") or [] if str(c).strip()]


def set_muted_clips(root: Path, clips: Iterable[str]) -> list[str]:
    """Save which clips play silent in the edit (an empty list unmutes all); returns the saved ids."""
    muted = sorted(dict.fromkeys(clip_id(c) for c in clips))
    path = Path(root) / SETTINGS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"muted": muted}, indent=2), encoding="utf-8")
    return muted


def has_audio(path: Path) -> bool:
    proc = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                           "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=60)
    return proc.returncode == 0 and bool(proc.stdout.strip())


def edit_ready(clip: Path, work: Path, *, mute: bool) -> Path:
    """The clip as the edit joins it: its own sound, or silence when it is muted or has none.

    Every clip leaves with one audio stream, so clips with and without sound join into one film.
    """
    if not mute and has_audio(clip):
        return clip
    work.mkdir(parents=True, exist_ok=True)
    out = work / clip.name
    proc = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(clip),
                           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                           "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-shortest", str(out)],
                          capture_output=True, text=True, timeout=300)
    if proc.returncode != 0 or not out.is_file():
        raise RuntimeError(f"Could not prepare {clip.name} for the edit: {proc.stderr.strip()[:300]}")
    return out
