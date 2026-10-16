"""Video review tools for the director: find what to fix, and check dialogue.

``inspect_video_for_edit`` samples timestamped stills from a clip so a
multimodal director can see where a requested change (wardrobe, a bystander, a
swapped face) appears, then hand exact seconds to the surgical edit tool.

``review_dialogue`` transcribes a clip with a local Whisper model and checks
every scripted line word for word. It never reports success without a real
transcription: with no Whisper package installed it says so.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

EDIT_HANDLE_SEC = 0.5


class VideoReviewError(RuntimeError):
    pass


def _ffmpeg(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise VideoReviewError(f"{name} is not installed or not on PATH.")
    return found


def _resolve_clip(project_root: Path, video_path: str) -> Path:
    root = Path(project_root).resolve()
    clip = Path(video_path)
    clip = (clip if clip.is_absolute() else root / clip).resolve()
    if root not in clip.parents:
        raise VideoReviewError("The clip must be inside the project folder.")
    if not clip.is_file():
        raise VideoReviewError(f"Clip not found: {video_path}")
    return clip


def probe_duration(clip: Path) -> float:
    out = subprocess.run(
        [_ffmpeg("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(clip)],
        capture_output=True, text=True, timeout=60,
    )
    try:
        return float(json.loads(out.stdout)["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        raise VideoReviewError(f"Could not read the clip duration: {out.stderr.strip()[:200]}")


def inspect_video_for_edit(project_root: Path, video_path: str, request: str = "",
                           interval_sec: float = 1.0, max_frames: int = 30) -> dict[str, Any]:
    """Extract timestamped stills under ``review/`` for the director to look at."""
    root = Path(project_root).resolve()
    clip = _resolve_clip(root, video_path)
    duration = probe_duration(clip)
    interval = max(0.25, float(interval_sec))
    if duration / interval > max_frames:
        interval = duration / max_frames
    out_dir = root / "review" / f"{clip.stem}_inspect"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    frames = []
    t = 0.0
    index = 1
    while t < duration and index <= max_frames:
        target = out_dir / f"frame_{index:03d}_{t:06.2f}s.jpg"
        subprocess.run(
            [_ffmpeg("ffmpeg"), "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(clip), "-frames:v", "1",
             "-vf", "scale='min(960,iw)':-2", "-q:v", "3", str(target)],
            capture_output=True, timeout=60,
        )
        if target.is_file():
            frames.append({"t": round(t, 2), "path": target.relative_to(root).as_posix()})
        t += interval
        index += 1
    if not frames:
        raise VideoReviewError("No frames could be extracted from the clip.")
    return {
        "clip": clip.relative_to(root).as_posix(),
        "duration": round(duration, 3),
        "interval": round(interval, 3),
        "frames": frames,
        "request": request,
        "next": ("Look at the frames, choose the first and last second where the change applies and the surface "
                 f"to touch, then call morpheus_surgical_video_edit with those seconds; it adds {EDIT_HANDLE_SEC}s handles."),
    }


# ---------------------------------------------------------------------------
# Dialogue
# ---------------------------------------------------------------------------

def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def match_lines(expected: list[str], transcript: str, threshold: float = 0.8) -> dict[str, Any]:
    """Find each scripted line in the transcript by best word-window similarity."""
    heard = _words(transcript)
    results = []
    for line in expected:
        want = _words(line)
        if not want:
            continue
        best, best_at = 0.0, 0
        span = len(want)
        for start in range(0, max(1, len(heard) - span + 1)):
            window = heard[start:start + span + 2]
            score = difflib.SequenceMatcher(a=want, b=window[:span]).ratio()
            if score > best:
                best, best_at = score, start
        results.append({
            "line": line,
            "score": round(best, 3),
            "found": best >= threshold,
            "heard": " ".join(heard[best_at:best_at + span]) if heard else "",
        })
    missing = [r["line"] for r in results if not r["found"]]
    return {"lines": results, "missing": missing, "ok": not missing}


def _default_transcriber() -> Callable[[Path], str]:
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel("base", device="auto", compute_type="int8")
        return lambda wav: " ".join(seg.text for seg in model.transcribe(str(wav))[0])
    except ImportError:
        pass
    try:
        import whisper  # type: ignore

        model = whisper.load_model("base")
        return lambda wav: str(model.transcribe(str(wav)).get("text", ""))
    except ImportError:
        raise VideoReviewError("Dialogue review needs a local Whisper model: pip install faster-whisper")


def review_dialogue(project_root: Path, video_path: str, expected_lines: list[str],
                    transcriber: Callable[[Path], str] | None = None) -> dict[str, Any]:
    root = Path(project_root).resolve()
    clip = _resolve_clip(root, video_path)
    lines = [str(l).strip() for l in expected_lines if str(l).strip()]
    if not lines:
        raise VideoReviewError("Give the scripted lines to check.")
    transcribe = transcriber or _default_transcriber()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wav = Path(tmp) / "audio.wav"
        done = subprocess.run([_ffmpeg("ffmpeg"), "-y", "-v", "error", "-i", str(clip), "-vn", "-ac", "1", "-ar", "16000", str(wav)],
                              capture_output=True, text=True, timeout=300)
        if not wav.is_file():
            raise VideoReviewError(f"The clip has no readable audio: {done.stderr.strip()[:200]}")
        transcript = transcribe(wav)
    report = match_lines(lines, transcript)
    return {"clip": clip.relative_to(root).as_posix(), "transcript": transcript.strip(), **report}
