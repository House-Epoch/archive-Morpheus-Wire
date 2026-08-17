"""extend_clip skill â€” mechanical wrapper around POST /internal/extend-video.

Schema-first: caller fills ExtendClipInput, the skill validates, builds the
ExtendVideoRequest, POSTs to the sidecar, returns a typed ExtendClipResult.
Writes to a versioned sibling path so the source clip is preserved
(additive â€” commit step is the caller's job).
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

from core.service_ports import sidecar_url as _default_sidecar_url

import httpx
from pydantic import BaseModel, ConfigDict, Field

from core.usage_tracking import usage_job_forward_headers
from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local
from pipeline.agent.skills.media_tools._schema import MediaRef


logger = logging.getLogger("agent.skills.media_tools.extend_clip")


DEFAULT_TIMEOUT_SECONDS = 600.0  # video extends are slow (xAI/Replicate v2v)


class ExtendClipInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef = Field(description="The source clip (kind=video) to extend")
    extend_seconds: float = Field(gt=0, le=15, description="Added duration in seconds (1..15)")
    prompt: str = Field(default="", description="Optional motion / mood instruction for the extension")
    output_rel_path: str | None = None
    extra_params: dict[str, Any] = Field(default_factory=dict)


class ExtendClipResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef
    output_rel_path: str
    artifact_id: str
    prediction_id: str | None = None
    model: str | None = None
    added_seconds: float


def _derive_versioned_output(rel_path: str) -> str:
    base, _, ext = rel_path.rpartition(".")
    stem = base or rel_path
    suffix = ext or "mp4"
    ts = time.strftime("%Y%m%d%H%M%S")
    return f"{stem}_ext_{ts}.{suffix}"


async def run_extend_clip(
    *,
    inp: ExtendClipInput,
    project_dir: Path,
    sidecar_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> ExtendClipResult:
    if inp.media_ref.kind != "video":
        raise ValueError(f"extend_clip requires a video MediaRef, got kind={inp.media_ref.kind!r}")

    sidecar_url = (sidecar_url or _default_sidecar_url()).rstrip("/")
    project_dir_str = str(project_dir)
    input_path = await ensure_media_head_local(project_dir, inp.media_ref.rel_path)
    input_abs = str(input_path)
    output_rel = inp.output_rel_path or _derive_versioned_output(inp.media_ref.rel_path)
    output_abs = os.path.join(project_dir_str, output_rel)
    os.makedirs(os.path.dirname(output_abs), exist_ok=True)

    body: dict[str, Any] = {
        "prompt": inp.prompt,
        "video_path": input_abs,
        "duration": inp.extend_seconds,
        "output_path": output_abs,
        "extra_params": dict(inp.extra_params),
        "frame_id": inp.media_ref.media_id.removeprefix("frame:"),
    }

    own = http_client is None
    client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT_SECONDS)
    try:
        response = await client.post(f"{sidecar_url}/internal/extend-video", json=body, headers=usage_job_forward_headers())
        response.raise_for_status()
        result = response.json()
    finally:
        if own:
            await client.aclose()

    output_path_from_result = result.get("path") or output_abs
    output_rel_resolved = os.path.relpath(output_path_from_result, project_dir_str)
    new_ref = MediaRef(
        project_id=inp.media_ref.project_id,
        media_id=f"{inp.media_ref.media_id}@ext_{int(time.time())}",
        kind="video",
        rel_path=output_rel_resolved,
    )
    return ExtendClipResult(
        media_ref=new_ref,
        output_rel_path=output_rel_resolved,
        artifact_id=str(result.get("prediction_id") or new_ref.media_id),
        prediction_id=result.get("prediction_id"),
        model=result.get("model"),
        added_seconds=float(inp.extend_seconds),
    )
