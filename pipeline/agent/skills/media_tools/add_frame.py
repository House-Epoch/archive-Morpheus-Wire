"""add_frame skill — generate a candidate image at a chosen timeline gap.

v1 scope: produces a standalone candidate image at
``additions/{ts}_{anchor}.png`` from a user prompt. Does NOT mutate the
project manifest — actual insertion (new frame node + sequence
re-numbering + scene-pack updates) requires pipeline-team plumbing we
haven't built yet and is tracked as a follow-up.

The candidate file is real (Replicate generates it), reviewable, and
the caller (UI/agent) can later choose to commit it into the timeline
via the future manifest-insert primitive.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from pipeline.agent.skills.media_tools._schema import MediaRef


logger = logging.getLogger("agent.skills.media_tools.add_frame")


DEFAULT_TIMEOUT_SECONDS = 180.0


class AddFrameInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    project_id: str
    prompt: str = Field(min_length=1)
    after_frame_id: str | None = Field(
        default=None,
        description="Anchor — the frame this candidate would sit after in the timeline",
    )
    before_frame_id: str | None = Field(
        default=None,
        description="Anchor — the frame this candidate would sit before in the timeline",
    )
    size: str = "landscape_16_9"
    output_format: str = "png"
    output_rel_path: str | None = None


class AddFrameResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate_media_ref: MediaRef
    output_rel_path: str
    artifact_id: str
    prediction_id: str | None = None
    model: str | None = None
    after_frame_id: str | None
    before_frame_id: str | None
    note: str = (
        "Candidate generated. Manifest insertion (assigning a frame_id + "
        "splicing into the timeline) is a follow-up."
    )


async def run_add_frame(
    *,
    inp: AddFrameInput,
    project_dir: Path,
    sidecar_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> AddFrameResult:
    sidecar_url = (sidecar_url or os.environ.get("SW_SERVER_URL", "http://127.0.0.1:8000")).rstrip("/")
    project_dir_str = str(project_dir)
    ts = time.strftime("%Y%m%d%H%M%S")
    anchor = inp.after_frame_id or inp.before_frame_id or "anywhere"
    suffix = inp.output_format.lower().lstrip(".") or "png"
    output_rel = inp.output_rel_path or f"additions/{ts}_{anchor}.{suffix}"
    output_abs = os.path.join(project_dir_str, output_rel)
    os.makedirs(os.path.dirname(output_abs), exist_ok=True)

    body: dict[str, Any] = {
        "prompt": inp.prompt,
        "size": inp.size,
        "output_path": output_abs,
        "output_format": inp.output_format,
    }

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
    media_id = f"candidate:{ts}_{anchor}"
    media_ref = MediaRef(
        project_id=inp.project_id,
        media_id=media_id,
        kind="image",
        rel_path=output_rel_resolved,
    )
    return AddFrameResult(
        candidate_media_ref=media_ref,
        output_rel_path=output_rel_resolved,
        artifact_id=str(result.get("prediction_id") or media_id),
        prediction_id=result.get("prediction_id"),
        model=result.get("model"),
        after_frame_id=inp.after_frame_id,
        before_frame_id=inp.before_frame_id,
    )
