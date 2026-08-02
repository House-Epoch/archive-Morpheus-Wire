"""Frame still prompt presets (Morpheuswire.io.md frame_handler).

Spatial-off (default product path) uses a single hidden-instruction lead
followed by media_style prefix and the authored frame slice. Spatial-on
keeps the same still cardinality; optional act previs is image-order only.
"""

from __future__ import annotations

import os

from pipeline.ensemble.prompt_stack import read_prompt_module

FRAME_NO_SPATIAL_TEMPLATE = "shared/R_templates/frame_no_spatial.md"

# Verbatim product lead (R_templates/frame_no_spatial.md). Kept as a fallback
# constant so unit tests and offline assemblers never ship an empty instruction
# if the prompt root is unavailable.
FRAME_NO_SPATIAL_HIDDEN_INSTRUCTION = (
    "[get a new image existing in the world defined and showcased in the images "
    "provided, image1 is the location this story takes place and grounding for "
    "camera angles, never generate a gridded image only single still image "
    "snapshot of the events described in textual embedded prompt guidance, "
    "prompt. (NEVER reproduce multi-panel grid layout from location refs); "
    "preserve location identity and canonical cast_state references; "
    "respect media_style; place cast from the structured frame packet and canonical cast references; "
    "do not restate cast anatomy, species, physiology, age appearance, or wardrobe in text; "
    "canonical cast reference images are the sole appearance authority; "
    "always get a new angle according to the instruction]"
)

FRAME_EDIT_MODE_HIDDEN_INSTRUCTION = (
    "[edit image, maintain original pose and camera angle, render only the "
    "figures shown (do not add, remove, or duplicate people; treat tall "
    "screens or props as set dressing, not people). The attached LOCATION "
    "reference image IS the canonical background: preserve its architecture, "
    "walls, windows, doors, furniture, materials, colour palette, and lighting "
    "EXACTLY — do not invent, add, remove, move, or redesign any part of the "
    "environment, and never substitute a different room; the camera only views "
    "that same established space from its stated angle. Transform into a "
    "single shot from the demonstrated composition, no labelling]"
)


def frame_edit_mode_enabled() -> bool:
    return os.getenv("MORPHEUSWIRE_FRAME_EDIT_MODE", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def frame_no_spatial_hidden_instruction() -> str:
    """Hidden instruction for spatial-off frame stills (product frame_handler)."""
    try:
        text = read_prompt_module(FRAME_NO_SPATIAL_TEMPLATE).strip()
    except Exception:  # noqa: BLE001 — never block frame assembly on prompt I/O
        text = ""
    return text or FRAME_NO_SPATIAL_HIDDEN_INSTRUCTION


def frame_still_hidden_instruction() -> str:
    """Active hidden instruction for one frame still (edit-mode or no-spatial)."""
    if frame_edit_mode_enabled():
        return FRAME_EDIT_MODE_HIDDEN_INSTRUCTION
    return frame_no_spatial_hidden_instruction()


__all__ = [
    "FRAME_EDIT_MODE_HIDDEN_INSTRUCTION",
    "FRAME_NO_SPATIAL_HIDDEN_INSTRUCTION",
    "FRAME_NO_SPATIAL_TEMPLATE",
    "frame_edit_mode_enabled",
    "frame_no_spatial_hidden_instruction",
    "frame_still_hidden_instruction",
]
