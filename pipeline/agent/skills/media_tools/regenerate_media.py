"""regenerate_media skill â€” prompt-guided re-run of a frame image.

Schema-first wrapper around POST /internal/fresh-generation. Pulls the
frame's current image head into the reference image list, adds the user's
selected references, asks the Nano Banana 2 -> Nano Banana Pro fallback
track for a fresh render, and writes to a versioned sibling path so the
original head is preserved. The commit step (archive + promote) happens
outside this skill â€” the caller decides.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from core.service_ports import sidecar_url as _default_sidecar_url

import httpx
from pydantic import BaseModel, ConfigDict, Field

from core.usage_tracking import usage_job_forward_headers
from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local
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
    reference_media_refs: list[MediaRef] = Field(default_factory=list)


def _derive_versioned_output(rel_path: str, output_format: str) -> str:
    base, _, _ = rel_path.rpartition(".")
    stem = base or rel_path
    ts = time.strftime("%Y%m%d%H%M%S")
    uid = uuid4().hex[:8]
    suffix = output_format.lower().lstrip(".") or "png"
    return f"{stem}_regen_{ts}_{uid}.{suffix}"


async def run_regenerate_media(
    *,
    inp: RegenerateMediaInput,
    project_dir: Path,
    sidecar_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> EditMediaResult:
    sidecar_url = (sidecar_url or _default_sidecar_url()).rstrip("/")
    project_dir_str = str(project_dir)
    input_path = await ensure_media_head_local(Path(project_dir), inp.media_ref.rel_path)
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
    reference_abs: list[str] = [str(input_path)]
    seen_references = {input_path.resolve()}
    for ref in inp.reference_media_refs:
        try:
            abs_ref = await ensure_media_head_local(Path(project_dir), ref.rel_path)
        except FileNotFoundError:
            logger.warning("regenerate_media skipping missing reference: %s", ref.rel_path)
            continue
        resolved_ref = abs_ref.resolve()
        if resolved_ref in seen_references:
            continue
        seen_references.add(resolved_ref)
        reference_abs.append(str(abs_ref))
    body["reference_images"] = reference_abs

    own = http_client is None
    client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT_SECONDS)
    try:
        response = await client.post(f"{sidecar_url}/internal/fresh-generation", json=body, headers=usage_job_forward_headers())
        response.raise_for_status()
        result = response.json()
    finally:
        if own:
            await client.aclose()

    # Always use the pre-computed output_rel rather than the sidecar's
    # returned path â€” symlink resolution or non-canonical paths from the
    # sidecar can cause commit_chunk_edits to fail with FileNotFoundError.
    output_rel_resolved = output_rel
    output_path_from_result = result.get("path") or output_abs
    if output_path_from_result != output_abs and os.path.isfile(output_path_from_result):
        os.makedirs(os.path.dirname(output_abs), exist_ok=True)
        if not os.path.isfile(output_abs):
            os.replace(output_path_from_result, output_abs)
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
