"""edit_media skill â€” mechanical wrapper around POST /internal/edit-image.

Schema-first: the LLM (or operation) form-fills EditMediaInput; the body
validates the schema, builds an EditImageRequest, POSTs it to the per-
project sidecar, and returns a typed EditMediaResult.

`reference_media_refs` are resolved to local files and forwarded to the
edit backend so the sidecar can append them to the image input list.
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
from pipeline.agent.skills.media_tools._schema import EditMediaResult, MediaRef
from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local


logger = logging.getLogger("agent.skills.media_tools.edit_media")


DEFAULT_TIMEOUT_SECONDS = 180.0


class EditMediaInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef
    user_prompt: str = Field(min_length=1)
    enrichment_context: dict[str, Any] = Field(default_factory=dict)
    reference_media_refs: list[MediaRef] = Field(default_factory=list)
    output_rel_path: str | None = Field(
        default=None,
        description=(
            "Project-relative output path. When None, the skill derives a "
            "versioned sibling of media_ref.rel_path so the original is "
            "preserved (additive)."
        ),
    )
    size: str = "landscape_16_9"
    output_format: str = "png"
    seed: int | None = None


def _derive_versioned_output(rel_path: str, output_format: str) -> str:
    base, dot, _ = rel_path.rpartition(".")
    stem = base or rel_path
    ts = time.strftime("%Y%m%d%H%M%S")
    uid = uuid4().hex[:8]
    suffix = output_format.lower().lstrip(".") or "png"
    return f"{stem}_edit_{ts}_{uid}.{suffix}"


def _build_enriched_prompt(user_prompt: str, enrichment_context: dict[str, Any]) -> str:
    if not enrichment_context:
        return user_prompt
    issues = enrichment_context.get("issues")
    if not issues:
        return user_prompt
    bullets: list[str] = []
    for issue in issues:
        if isinstance(issue, dict):
            kind = issue.get("kind") or ""
            description = issue.get("description") or ""
            if kind and description:
                bullets.append(f"- [{kind}] {description}")
            elif description:
                bullets.append(f"- {description}")
    if not bullets:
        return user_prompt
    return f"{user_prompt}\n\nFix the following issues:\n" + "\n".join(bullets)


async def run_edit_media(
    *,
    inp: EditMediaInput,
    project_dir,  # os.PathLike[str] | str â€” kept loose to avoid stringly typed Path conversion
    sidecar_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> EditMediaResult:
    sidecar_url = (sidecar_url or _default_sidecar_url()).rstrip("/")

    project_dir_str = str(project_dir)
    input_path = await ensure_media_head_local(Path(project_dir), inp.media_ref.rel_path)
    input_abs = str(input_path)
    output_rel = inp.output_rel_path or _derive_versioned_output(inp.media_ref.rel_path, inp.output_format)
    output_abs = os.path.join(project_dir_str, output_rel)
    os.makedirs(os.path.dirname(output_abs), exist_ok=True)

    # Slice E-8: reference_media_refs are now forwarded as absolute paths.
    # The sidecar uploads each to Replicate and appends to image_input.
    reference_abs: list[str] = []
    input_resolved = input_path.resolve()
    for ref in inp.reference_media_refs:
        try:
            abs_ref = await ensure_media_head_local(Path(project_dir), ref.rel_path)
        except FileNotFoundError:
            logger.warning("edit_media skipping missing reference: %s", ref.rel_path)
            continue
        if abs_ref.resolve() == input_resolved:
            continue
        reference_abs.append(str(abs_ref))

    body: dict[str, Any] = {
        "input_path": input_abs,
        "prompt": _build_enriched_prompt(inp.user_prompt, inp.enrichment_context),
        "size": inp.size,
        "output_path": output_abs,
        "output_format": inp.output_format,
        "reference_images": reference_abs,
    }
    if inp.seed is not None:
        body["seed"] = inp.seed

    own_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT_SECONDS)
    try:
        response = await client.post(f"{sidecar_url}/internal/edit-image", json=body, headers=usage_job_forward_headers())
        response.raise_for_status()
        result = response.json()
    finally:
        if own_client:
            await client.aclose()

    # Always use the pre-computed output_rel rather than the sidecar's
    # returned path â€” symlink resolution or non-canonical paths from the
    # sidecar can cause commit_chunk_edits to fail with FileNotFoundError.
    output_rel_resolved = output_rel
    output_path_from_result = result.get("path") or output_abs
    if output_path_from_result != output_abs and os.path.isfile(output_path_from_result):
        # Sidecar wrote to a different location; copy to expected path.
        os.makedirs(os.path.dirname(output_abs), exist_ok=True)
        if not os.path.isfile(output_abs):
            os.replace(output_path_from_result, output_abs)

    edited_media_ref = MediaRef(
        project_id=inp.media_ref.project_id,
        media_id=f"{inp.media_ref.media_id}@{int(time.time())}",
        kind=inp.media_ref.kind,
        rel_path=output_rel_resolved,
    )

    return EditMediaResult(
        media_ref=edited_media_ref,
        artifact_id=str(result.get("prediction_id") or edited_media_ref.media_id),
        output_rel_path=output_rel_resolved,
        seed=result.get("seed") if isinstance(result.get("seed"), int) else None,
        prediction_id=result.get("prediction_id"),
        model=result.get("model"),
        source=result.get("source"),
    )
