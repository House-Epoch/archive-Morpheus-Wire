"""transition_clips skill — AI-generated organic transition via Replicate.

Sends a job to ``bytedance/seedance-2.0-fast`` with the last frame of the
left clip as ``image`` (start anchor) and the first frame of the right
clip as ``last_frame_image`` (end anchor). The model interpolates a
continuous motion between the two anchor frames, producing a clip that
splices the two source clips together organically.

Prompt construction:
- A baked-in **hidden instruction** primes the model on what the job is
  ("organic flow / natural motion / transition in the recommended time").
- If the caller supplies extra direction, it is appended as
  "Additional direction: ...".

Duration:
- The user can pass ``duration_seconds`` (4..15 by the model's
  acceptable range). Passing ``-1`` lets the model choose ("-1 time" in
  the original spec) — we forward ``-1`` verbatim; if the upstream
  rejects, the user gets a clear 502 from Replicate and we adjust.
- Frame extraction always pulls the **last frame of the left clip** and
  the **first frame of the right clip**. The "last 3s / first 3s"
  semantics in the spec are surfaced via the prompt's "recommended time"
  language so the model knows the regional context.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from media.ffmpeg_runner import run_ffmpeg, run_ffprobe
from core.usage_tracking import usage_job_forward_headers
from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local_sync
from pipeline.agent.skills.media_tools._schema import MediaRef


logger = logging.getLogger("agent.skills.media_tools.transition_clips")


SEEDANCE_MODEL = "bytedance/seedance-2.0-fast"
DEFAULT_HTTP_TIMEOUT_SECONDS = 600.0
POLL_INTERVAL_SECONDS = 3.0
POLL_MAX_ATTEMPTS = 200  # ~10 minutes

HIDDEN_PROMPT = (
    "You are to make the in-between of these two clips organically flow "
    "with natural motion, or transition in the recommended time. Match "
    "lighting, color and camera momentum across the seam; preserve the "
    "subject continuity from the first anchor to the last."
)


class TransitionClipsInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    left_clip: MediaRef
    right_clip: MediaRef
    duration_seconds: float = Field(
        default=-1.0,
        description="-1 lets the model choose; otherwise 4..15 seconds by the API",
    )
    user_prompt: str = Field(default="", description="Optional additional direction")
    output_rel_path: str | None = None

    @model_validator(mode="after")
    def validate_duration_seconds(self) -> "TransitionClipsInput":
        if self.duration_seconds != -1.0 and not 4 <= self.duration_seconds <= 15:
            raise ValueError("duration_seconds must be -1 or between 4 and 15 seconds")
        return self


class TransitionClipsResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # The raw seedance-generated transition clip, preserved for audit.
    transition_rel_path: str
    # The two versioned source clips that now embed the transition
    # halves (left clip gains first half as a tail; right clip gains
    # second half as a head). Each is a new versioned artifact ready
    # for commit_chunk_edits to swap in as the new head of its slot.
    new_left_rel_path: str
    new_right_rel_path: str
    prediction_id: str | None
    model: str
    duration_seconds_requested: float
    left_duration_seconds: float
    right_duration_seconds: float
    transition_duration_seconds: float


def _probe_duration(abs_path: str) -> float:
    result = run_ffprobe(
        [
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            abs_path,
        ],
        step_label="transition_clips_probe",
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {(result.stderr or '').strip()}")
    text = (result.stdout or "").strip()
    if not text:
        raise RuntimeError(f"ffprobe returned empty duration for {abs_path}")
    return float(text)


def _extract_frame_at(abs_input: str, at_seconds: float, abs_output: str) -> None:
    args = [
        "-y",
        "-ss", f"{max(0.0, at_seconds):.3f}",
        "-i", abs_input,
        "-vframes", "1",
        "-q:v", "2",
        abs_output,
    ]
    result = run_ffmpeg(args, step_label="transition_clips_extract_frame")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg frame extract failed: {(result.stderr or '').strip()[:400]}")
    if not os.path.exists(abs_output):
        raise RuntimeError(f"ffmpeg did not produce {abs_output}")


async def _upload_via_sidecar(sidecar_url: str, abs_path: str, client: httpx.AsyncClient) -> str:
    resp = await client.post(
        f"{sidecar_url}/internal/upload-to-replicate",
        json={"file_path": abs_path},
        headers=usage_job_forward_headers(),
    )
    resp.raise_for_status()
    payload = resp.json()
    uri = payload.get("url") or payload.get("uri") or payload.get("file_url") or ""
    if not isinstance(uri, str) or not uri:
        raise RuntimeError(f"upload-to-replicate returned no URL: {payload}")
    return uri


async def _replicate_create_prediction(
    *, client: httpx.AsyncClient, model: str, pred_input: dict[str, Any], token: str,
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }
    resp = await client.post(
        f"https://api.replicate.com/v1/models/{model}/predictions",
        headers=headers,
        content=json.dumps({"input": pred_input}),
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Replicate create failed {resp.status_code}: {resp.text[:500]}")
    return resp.json()


async def _replicate_poll(
    *, client: httpx.AsyncClient, prediction_id: str, token: str,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    for _ in range(POLL_MAX_ATTEMPTS):
        resp = await client.get(
            f"https://api.replicate.com/v1/predictions/{prediction_id}",
            headers=headers,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Replicate poll failed {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        if data.get("status") in ("succeeded", "failed", "canceled"):
            return data
        await asyncio.sleep(POLL_INTERVAL_SECONDS)
    raise RuntimeError(f"Replicate prediction {prediction_id} did not terminate within poll budget")


async def _download(url: str, abs_output: str, client: httpx.AsyncClient) -> None:
    async with client.stream("GET", url) as resp:
        resp.raise_for_status()
        os.makedirs(os.path.dirname(abs_output), exist_ok=True)
        with open(abs_output, "wb") as f:
            async for chunk in resp.aiter_bytes():
                f.write(chunk)


def _build_prompt(user_prompt: str) -> str:
    if user_prompt and user_prompt.strip():
        return f"{HIDDEN_PROMPT}\n\nAdditional direction: {user_prompt.strip()}"
    return HIDDEN_PROMPT


def _ffmpeg_trim(input_abs: str, start_s: float, end_s: float, output_abs: str) -> None:
    """Trim [start_s, end_s) of input_abs, re-encoding so concat is safe."""
    args = [
        "-y",
        "-ss", f"{max(0.0, start_s):.3f}",
        "-to", f"{end_s:.3f}",
        "-i", input_abs,
        # Re-encode rather than -c copy: source codecs may differ from
        # the seedance output, and stream-copy at non-keyframe boundaries
        # leaves blank leading frames. libx264 + aac is the studio's
        # default video output codec set.
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-an",  # transition has no audio (HIDDEN_PROMPT path strips it)
        output_abs,
    ]
    result = run_ffmpeg(args, step_label="transition_clips_trim")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg trim failed: {(result.stderr or '').strip()[:400]}")


def _ffmpeg_concat(left_abs: str, right_abs: str, output_abs: str) -> None:
    """Concat left_abs + right_abs into output_abs via filter_complex.

    Filter-complex concat (vs. concat demuxer) re-encodes the boundary
    so mismatched codecs don't cause stream errors.
    """
    args = [
        "-y",
        "-i", left_abs,
        "-i", right_abs,
        "-filter_complex", "[0:v:0][1:v:0]concat=n=2:v=1:a=0[outv]",
        "-map", "[outv]",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-an",
        output_abs,
    ]
    result = run_ffmpeg(args, step_label="transition_clips_concat")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg concat failed: {(result.stderr or '').strip()[:400]}")


async def run_transition_clips(
    *,
    inp: TransitionClipsInput,
    project_dir: Path,
    sidecar_url: str,
    http_client: httpx.AsyncClient | None = None,
) -> TransitionClipsResult:
    if inp.left_clip.kind != "video" or inp.right_clip.kind != "video":
        raise ValueError("transition_clips requires both MediaRefs of kind=video")
    token = os.environ.get("REPLICATE_API_TOKEN") or os.environ.get("MORPHEUSWIRE_REPLICATE_API_TOKEN")
    if not token:
        raise RuntimeError("REPLICATE_API_TOKEN is not set; cannot dispatch seedance prediction")

    project_dir_str = str(project_dir)
    left_abs = str(ensure_media_head_local_sync(project_dir, inp.left_clip.rel_path))
    right_abs = str(ensure_media_head_local_sync(project_dir, inp.right_clip.rel_path))

    left_dur = _probe_duration(left_abs)
    right_dur = _probe_duration(right_abs)

    # Extract anchor frames: literal last frame of left (or near-last to
    # avoid trailing-blackness on poorly encoded files), literal first
    # frame of right. The "last 3s / first 3s" framing is surfaced via
    # the hidden prompt's "recommended time" wording — the model picks
    # up on that without us slicing the video.
    left_id = inp.left_clip.media_id.removeprefix("frame:")
    right_id = inp.right_clip.media_id.removeprefix("frame:")
    ts = time.strftime("%Y%m%d%H%M%S")
    tmp_dir = Path(project_dir_str) / "video" / "transitions" / f".tmp_{left_id}_{right_id}_{ts}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    first_frame = str(tmp_dir / "first.jpg")
    last_frame = str(tmp_dir / "last.jpg")
    _extract_frame_at(left_abs, max(0.0, left_dur - 0.05), first_frame)
    _extract_frame_at(right_abs, 0.0, last_frame)

    output_rel = (
        inp.output_rel_path
        or f"video/transitions/{left_id}_to_{right_id}_{ts}.mp4"
    )
    output_abs = os.path.join(project_dir_str, output_rel)
    os.makedirs(os.path.dirname(output_abs), exist_ok=True)

    own_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=DEFAULT_HTTP_TIMEOUT_SECONDS)
    try:
        first_uri = await _upload_via_sidecar(sidecar_url, first_frame, client)
        last_uri = await _upload_via_sidecar(sidecar_url, last_frame, client)

        pred_input: dict[str, Any] = {
            "prompt": _build_prompt(inp.user_prompt),
            "image": first_uri,
            "last_frame_image": last_uri,
            "duration": int(inp.duration_seconds) if inp.duration_seconds != -1.0 else -1,
            "resolution": "720p",
        }

        pred = await _replicate_create_prediction(
            client=client, model=SEEDANCE_MODEL, pred_input=pred_input, token=token,
        )
        prediction_id = pred.get("id")
        if pred.get("status") not in ("succeeded", "failed", "canceled"):
            pred = await _replicate_poll(client=client, prediction_id=prediction_id, token=token)
        if pred.get("status") != "succeeded":
            raise RuntimeError(f"seedance failed: {pred.get('error') or pred}")

        out = pred.get("output")
        output_url = out if isinstance(out, str) else (
            next((item for item in out if isinstance(item, str)), "") if isinstance(out, list) else ""
        )
        if not output_url:
            raise RuntimeError(f"seedance produced no output URL: {pred}")
        await _download(output_url, output_abs, client)
    finally:
        if own_client:
            await client.aclose()
        # Best-effort cleanup of anchor frames
        for p in (first_frame, last_frame):
            try:
                if os.path.exists(p):
                    os.unlink(p)
            except OSError:
                pass
        try:
            tmp_dir.rmdir()
        except OSError:
            pass

    # Split-and-weave: probe the seedance output's actual duration,
    # split at the midpoint, and concat each half into its neighbor.
    # The transition material now "sits in between" the two source
    # clips — left clip ends with the first half of the fade, right
    # clip starts with the second half. Playing them back-to-back
    # shows the seedance fade exactly once.
    trans_dur = _probe_duration(output_abs)
    midpoint = trans_dur / 2.0
    weave_tmp = Path(project_dir_str) / "video" / "transitions" / f".weave_{left_id}_{right_id}_{ts}"
    weave_tmp.mkdir(parents=True, exist_ok=True)
    first_half = str(weave_tmp / "first.mp4")
    second_half = str(weave_tmp / "second.mp4")
    _ffmpeg_trim(output_abs, 0.0, midpoint, first_half)
    _ffmpeg_trim(output_abs, midpoint, trans_dur, second_half)

    new_left_rel = (
        f"video/clips/{left_id}_with_xfade_{ts}.mp4"
    )
    new_right_rel = (
        f"video/clips/{right_id}_with_xfade_{ts}.mp4"
    )
    new_left_abs = os.path.join(project_dir_str, new_left_rel)
    new_right_abs = os.path.join(project_dir_str, new_right_rel)
    os.makedirs(os.path.dirname(new_left_abs), exist_ok=True)
    _ffmpeg_concat(left_abs, first_half, new_left_abs)
    _ffmpeg_concat(second_half, right_abs, new_right_abs)

    # Clean up weave temps; keep the raw transition clip at output_rel
    # for audit (the user may want to inspect what seedance produced).
    for p in (first_half, second_half):
        try:
            if os.path.exists(p):
                os.unlink(p)
        except OSError:
            pass
    try:
        weave_tmp.rmdir()
    except OSError:
        pass

    return TransitionClipsResult(
        transition_rel_path=output_rel,
        new_left_rel_path=new_left_rel,
        new_right_rel_path=new_right_rel,
        prediction_id=prediction_id,
        model=SEEDANCE_MODEL,
        duration_seconds_requested=inp.duration_seconds,
        left_duration_seconds=left_dur,
        right_duration_seconds=right_dur,
        transition_duration_seconds=trans_dur,
    )
