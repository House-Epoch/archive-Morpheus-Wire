"""regenerate_media skill — clean re-run of a frame's image from its prompt.

Schema-first wrapper around POST /internal/generate-image. Pulls the
frame's current prompt from the workspace snapshot, asks Replicate for a
fresh render (optionally with the same seed for near-determinism), writes
to a versioned sibling path so the original head is preserved. The
commit step (archive + promote) happens outside this skill — the caller
(operation runner or single-frame bridge route) decides.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from pipeline.agent.skills.media_tools._schema import EditMediaResult, MediaRef


logger = logging.getLogger("agent.skills.media_tools.regenerate_media")


DEFAULT_TIMEOUT_SECONDS = 180.0


class RegenerateMediaInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef
    prompt: str = Field(min_length=1, description="The prompt to re-render from")
    output_rel_path: str | None = None
    size: str = "landscape_16_9"
    output_format: str = "png"
    reuse_seed: bool = False
    seed: int | None = None


def _derive_versioned_output(rel_path: str, output_format: str) -> str:
    base, _, _ = rel_path.rpartition(".")
    stem = base or rel_path
    ts = time.strftime("%Y%m%d%H%M%S")
    suffix = output_format.lower().lstrip(".") or "png"
    return f"{stem}_regen_{ts}.{suffix}"


async def run_regenerate_media(
    *,
    inp: RegenerateMediaInput,
    project_dir: Path,
    sidecar_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> EditMediaResult:
    sidecar_url = (sidecar_url or os.environ.get("SW_SERVER_URL", "http://127.0.0.1:8000")).rstrip("/")
    project_dir_str = str(project_dir)
    output_rel = inp.output_rel_path or _derive_versioned_output(inp.media_ref.rel_path, inp.output_format)
    output_abs = os.path.join(project_dir_str, output_rel)
    os.makedirs(os.path.dirname(output_abs), exist_ok=True)

    body: dict[str, Any] = {
        "prompt": inp.prompt,
        "size": inp.size,
        "output_path": output_abs,
        "output_format": inp.output_format,
    }
    seed = inp.seed if inp.seed is not None else None
    if seed is not None and inp.reuse_seed:
        body["seed"] = seed

    own = http_client is None
    client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT_SECONDS)
    try:
        response = await client.post(f"{sidecar_url}/internal/generate-image", json=body)
        response.raise_for_status()
        result = response.json()
    finally:
        if own:
            await client.aclose()

    output_path_from_result = result.get("path") or output_abs
    output_rel_resolved = os.path.relpath(output_path_from_result, project_dir_str)
    new_media_ref = MediaRef(
        project_id=inp.media_ref.project_id,
        media_id=f"{inp.media_ref.media_id}@regen_{int(time.time())}",
        kind=inp.media_ref.kind,
        rel_path=output_rel_resolved,
    )
    return EditMediaResult(
        media_ref=new_media_ref,
        artifact_id=str(result.get("prediction_id") or new_media_ref.media_id),
        output_rel_path=output_rel_resolved,
        seed=result.get("seed") if isinstance(result.get("seed"), int) else None,
        prediction_id=result.get("prediction_id"),
        model=result.get("model"),
        source=result.get("source"),
    )
