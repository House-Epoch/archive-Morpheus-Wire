"""Per-frame adaptive direction for Phase 5 frame generation.

Stage 2 frame contracts are a *plan*. At generation time the prior composed
frame is the ground truth of what actually exists on screen — so each next
frame should be DIRECTED from that image, not generated blind from the plan.

This module asks the vision LLM (same grok plumbing as frame QC) to look at
the prior composed frame (and the new location reference when the location
changed) next to the current frame packet, and emit concrete, visually
grounded edit directions: the new camera, what to change, and what to keep.
The Phase 5 driver folds these into the prompt's EDIT suffix.

Best-effort by design: any failure returns None and the driver falls back to
the mechanical EDIT lines. The director must never block frame generation.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class FrameDirection(BaseModel):
    """Visually grounded directions for composing the next frame."""

    # Defaulted so a response missing `camera` doesn't discard valid
    # `changes` at validation time — the driver treats empty camera as
    # "keep the packet's shot description".
    camera: str = Field(
        default="",
        description=(
            "One imperative camera instruction for THIS frame: shot size, angle, "
            "and height, clearly different from the previous image's setup unless "
            "the packet demands the same coverage."
        )
    )
    changes: list[str] = Field(
        default_factory=list,
        description=(
            "3-6 imperative 'change ...' lines grounded in what is actually "
            "visible in the previous image: subjects to move/re-pose, action to "
            "perform, background elements to swap, lighting shifts."
        ),
    )
    keep: list[str] = Field(
        default_factory=list,
        description=(
            "2-4 short items that must stay continuous with the previous image "
            "(identities, wardrobe, time of day, established architecture)."
        ),
    )


_SYSTEM_PROMPT = (
    "You are the film director planning the NEXT shot of a live-action sequence. "
    "Image 1 is the PREVIOUS composed shot — the ground truth of what currently "
    "exists on screen. If Image 2 is provided, it is the NEW location reference "
    "that must become the background of the next shot. The user message contains "
    "the next frame's packet (cast, action, location, blocking intent).\n"
    "Direct the next shot as concrete edits to what you SEE in Image 1: name the "
    "visible elements that must change and how, give exactly one decisive camera "
    "instruction (shot size + angle + height) that differs clearly from Image 1's "
    "setup, and list the few things that must stay continuous. Be specific and "
    "visual; never restate the packet abstractly. Respond only with the JSON."
)


@dataclass
class FrameDirectorContext:
    """Caller-supplied dependencies; xai_client injectable for tests."""

    xai_client: Any | None = None


def _build_user_prompt(
    expected_summary: str, *, location_changed: bool, location_image_attached: bool = False
) -> str:
    if location_changed and location_image_attached:
        location_note = (
            "The LOCATION CHANGED for this frame: Image 2 is the new canonical "
            "background — your changes MUST move the scene into it.\n"
        )
    elif location_changed:
        location_note = (
            "The LOCATION CHANGED for this frame (no reference image attached): "
            "rely on the packet's location context — your changes MUST move the "
            "scene out of Image 1's background.\n"
        )
    else:
        location_note = "The location is unchanged from Image 1.\n"
    return (
        "NEXT FRAME PACKET:\n"
        f"{expected_summary}\n\n"
        f"{location_note}"
        "Output the FrameDirection JSON now."
    )


async def direct_frame(
    *,
    prior_image: Path,
    expected_summary: str,
    location_changed: bool = False,
    location_ref: Path | None = None,
    context: FrameDirectorContext | None = None,
) -> FrameDirection | None:
    """Return grounded directions for the next frame, or None (never raises)."""
    prior_image = Path(prior_image)
    if not prior_image.exists() or prior_image.stat().st_size <= 1000:
        logger.debug("frame_director skipped: prior image missing or too small: %s", prior_image)
        return None

    ctx = context or FrameDirectorContext()
    xai_client = ctx.xai_client
    if xai_client is None:
        try:
            from pipeline.llm.xai_client import XAIClient

            xai_client = XAIClient()
        except Exception:  # noqa: BLE001 - director is best-effort
            logger.debug("frame_director skipped: vision client unavailable", exc_info=True)
            return None

    image_paths = [str(prior_image)]
    location_image_attached = bool(
        location_changed and location_ref is not None and Path(location_ref).exists()
    )
    if location_image_attached:
        image_paths.append(str(location_ref))

    try:
        raw = await xai_client.generate_json_with_images(
            image_paths=image_paths,
            schema=FrameDirection.model_json_schema(),
            prompt=_build_user_prompt(
                expected_summary,
                location_changed=location_changed,
                location_image_attached=location_image_attached,
            ),
            system_prompt=_SYSTEM_PROMPT,
            schema_name="frame_direction",
        )
        direction = FrameDirection.model_validate(raw)
    except Exception:  # noqa: BLE001 - fall back to mechanical EDIT lines
        logger.debug("frame_director skipped: generation/validation failed", exc_info=True)
        return None

    # A direction with an empty camera but non-empty changes is still useful
    # (the driver only overrides camera_text when camera is non-empty); bail
    # only when BOTH are empty.
    if not direction.camera.strip() and not direction.changes:
        return None
    return direction


def direct_frame_sync(
    *,
    prior_image: Path,
    expected_summary: str,
    location_changed: bool = False,
    location_ref: Path | None = None,
    context: FrameDirectorContext | None = None,
) -> FrameDirection | None:
    """Synchronous entry point for the sequential Phase 5 driver."""
    try:
        return asyncio.run(
            direct_frame(
                prior_image=prior_image,
                expected_summary=expected_summary,
                location_changed=location_changed,
                location_ref=location_ref,
                context=context,
            )
        )
    except Exception as exc:  # noqa: BLE001 - never block frame generation
        # Includes RuntimeError from asyncio.run inside an existing event loop.
        logger.debug("frame_director fell back to mechanical EDIT lines: %s", exc)
        return None


__all__ = [
    "FrameDirection",
    "FrameDirectorContext",
    "direct_frame",
    "direct_frame_sync",
]
