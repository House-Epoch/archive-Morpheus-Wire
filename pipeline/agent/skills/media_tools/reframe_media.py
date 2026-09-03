"""reframe_media skill — timeline reframe by crop or outpaint.

``zoom_factor > 1`` center-crops mechanically (aspect crops via
``media.format_transforms``); widening (``zoom_factor < 1`` or a wider target
aspect) outpaints via ``run_edit_media`` with the ``reframe_outpaint`` preset.
Output is always a versioned sibling — the source is never overwritten, and
the caller decides whether the result becomes the frame's new head.

There is no camera re-solve path. It re-rendered a previs from a stamped
graph-v5 ``CameraPose`` through the SpatialLang/native3d previz lane, which
shipped default-off and retired with the legacy graphs (2026-09-03).
``mode="resolve"`` is refused rather than silently degraded, so a caller
asking for a camera solve learns it is gone instead of paying for an outpaint.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from pipeline.agent.skills.media_tools._schema import MediaRef


logger = logging.getLogger("agent.skills.media_tools.reframe_media")


ReframeMode = Literal["auto", "resolve", "crop", "outpaint"]
ReframePath = Literal["crop", "outpaint"]

_ASPECT_SIZE_TOKENS = {
    "1:1": "square",
    "4:3": "landscape_4_3",
    "3:2": "landscape_3_2",
    "16:9": "landscape_16_9",
    "3:4": "portrait_3_4",
    "2:3": "portrait_2_3",
    "9:16": "portrait_9_16",
}


class ReframeMediaInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef
    pan_degrees: float = Field(default=0.0, ge=-180.0, le=180.0)
    tilt_degrees: float = Field(default=0.0, ge=-89.0, le=89.0)
    zoom_factor: float = Field(default=1.0, gt=0.0, le=8.0)
    target_aspect: str | None = Field(default=None, description="e.g. '16:9', '9:16', '1:1'")
    mode: ReframeMode = "auto"
    output_rel_path: str | None = None

    @model_validator(mode="after")
    def _requires_a_delta(self) -> "ReframeMediaInput":
        if (
            self.pan_degrees == 0.0
            and self.tilt_degrees == 0.0
            and self.zoom_factor == 1.0
            and not self.target_aspect
        ):
            raise ValueError(
                "reframe requires a camera delta (pan/tilt/zoom) or a target_aspect"
            )
        if self.target_aspect is not None and ":" not in self.target_aspect:
            raise ValueError("target_aspect must look like 'W:H', e.g. '16:9'")
        return self


class ReframeMediaResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_media_ref: MediaRef
    output_media_ref: MediaRef | None
    output_rel_path: str
    path_used: ReframePath
    frame_id: str = ""
    marked_dirty: bool = False
    prediction_id: str | None = None
    model: str | None = None


def _frame_id_from_ref(media_ref: MediaRef) -> str:
    media_id = str(media_ref.media_id or "")
    if media_id.startswith("frame:"):
        return media_id.split(":", 1)[1]
    return ""


def _derive_output_rel(rel_path: str, suffix_tag: str) -> str:
    base, dot, ext = rel_path.rpartition(".")
    stem = base if dot else rel_path
    ts = time.strftime("%Y%m%d%H%M%S")
    final_ext = f".{ext}" if dot else ".png"
    return f"{stem}_{suffix_tag}_{ts}{final_ext}"


def _image_dimensions(path: str) -> tuple[int, int]:
    from PIL import Image

    with Image.open(path) as image:
        return int(image.width), int(image.height)


def _fallback_kind(inp: ReframeMediaInput, input_abs: str) -> ReframePath:
    if inp.mode == "crop":
        return "crop"
    if inp.mode == "outpaint":
        return "outpaint"
    if inp.zoom_factor > 1.0:
        return "crop"
    if inp.zoom_factor < 1.0:
        return "outpaint"
    # Aspect-only reframe: widening beyond the source frame needs new
    # content (outpaint); narrowing is a mechanical crop.
    try:
        width, height = _image_dimensions(input_abs)
    except Exception:  # noqa: BLE001 - videos / unreadable: prefer the mechanical path
        return "crop"
    aw, ah = (float(part) for part in str(inp.target_aspect).split(":", 1))
    return "outpaint" if (aw / ah) > (width / height) else "crop"


def _mechanical_crop(
    inp: ReframeMediaInput, input_abs: str, output_abs: str
) -> None:
    if inp.target_aspect:
        from media.format_transforms import convert_aspect_ratio

        convert_aspect_ratio(input_abs, output_abs, inp.target_aspect, mode="crop")
        return
    if inp.media_ref.kind != "image":
        raise ValueError("zoom-only reframe of video media requires target_aspect")
    from PIL import Image

    with Image.open(input_abs) as image:
        width, height = image.width, image.height
        crop_w = max(1, int(round(width / inp.zoom_factor)))
        crop_h = max(1, int(round(height / inp.zoom_factor)))
        # Pan/tilt shift the crop window across the freed margin
        # (+/-90 degrees maps to the full margin in that direction).
        shift_x = max(-1.0, min(1.0, inp.pan_degrees / 90.0))
        shift_y = max(-1.0, min(1.0, inp.tilt_degrees / 90.0))
        left = int(round((width - crop_w) * (0.5 + shift_x / 2.0)))
        top = int(round((height - crop_h) * (0.5 - shift_y / 2.0)))
        os.makedirs(os.path.dirname(output_abs), exist_ok=True)
        image.crop((left, top, left + crop_w, top + crop_h)).save(output_abs)


async def run_reframe_media(
    *,
    inp: ReframeMediaInput,
    project_dir: Path,
    sidecar_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> ReframeMediaResult:
    project_dir = Path(project_dir)
    frame_id = _frame_id_from_ref(inp.media_ref)
    if inp.mode == "resolve":
        raise ValueError(
            "mode='resolve' is retired: the camera re-solve lane rendered a "
            "previs from the legacy narrative graph. Use 'crop' or 'outpaint'."
        )

    input_abs = os.path.join(str(project_dir), inp.media_ref.rel_path)
    if not os.path.exists(input_abs):
        raise FileNotFoundError(f"source media missing: {input_abs}")
    output_rel = inp.output_rel_path or _derive_output_rel(inp.media_ref.rel_path, "reframe")
    kind = _fallback_kind(inp, input_abs)
    if kind == "crop":
        _mechanical_crop(inp, input_abs, os.path.join(str(project_dir), output_rel))
        output_ref = MediaRef(
            project_id=inp.media_ref.project_id,
            media_id=f"{inp.media_ref.media_id}@reframe_crop_{int(time.time())}",
            kind=inp.media_ref.kind,
            rel_path=output_rel,
        )
        return ReframeMediaResult(
            source_media_ref=inp.media_ref,
            output_media_ref=output_ref,
            output_rel_path=output_rel,
            path_used="crop",
            frame_id=frame_id,
        )

    if inp.media_ref.kind != "image":
        raise ValueError("outpaint reframe supports image media only")
    from pipeline.agent.skills.media_tools.edit_media import EditMediaInput, run_edit_media
    from pipeline.ensemble.edit_presets import render_preset

    size = _ASPECT_SIZE_TOKENS.get(str(inp.target_aspect or ""), "landscape_16_9")
    edit_result = await run_edit_media(
        inp=EditMediaInput(
            media_ref=inp.media_ref,
            user_prompt=render_preset("reframe_outpaint"),
            output_rel_path=output_rel,
            size=size,
        ),
        project_dir=project_dir,
        sidecar_url=sidecar_url,
        http_client=http_client,
    )
    return ReframeMediaResult(
        source_media_ref=inp.media_ref,
        output_media_ref=edit_result.media_ref,
        output_rel_path=edit_result.output_rel_path,
        path_used="outpaint",
        frame_id=frame_id,
        prediction_id=edit_result.prediction_id,
        model=edit_result.model,
    )
