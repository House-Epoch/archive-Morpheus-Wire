"""Higgsfield-only media route contracts.

This module is declarative: it never invokes the CLI. Provider submission stays
behind the typed adapter and the existing authorization/recovery boundaries.
"""
from __future__ import annotations

from typing import Any


HIGGSFIELD_MEDIA_ROUTES: dict[str, dict[str, Any]] = {
    "initial_image": {
        "model": "text2image_soul_v2",
        "fallback": "z_image",
        "display_name": "Higgsfield Soul 2.0",
        "fallback_display_name": "Z Image",
        "params": {"prompt": True, "image_references": "optional", "aspect_ratio": "supported"},
    },
    "base_image_edit": {
        "model": "gpt_image_2_5",
        "variant": "flare",
        "fallback": "nano_banana_2_lite",
        "display_name": "GPT Image 2.5 (Flair variant)",
        "fallback_display_name": "Nano Banana 2 Lite",
        "params": {"prompt": True, "image_references": "required", "variant": "flare"},
    },
    "video": {
        "model": "seedance_2_5",
        "fallback": "grok_video_v15",
        "display_name": "Seedance 2.5",
        "fallback_display_name": "Grok Video 1.5",
        "params": {"prompt": True, "resolution": "480p", "bitrate_mode": "standard"},
    },
}


def route_for_media(*, has_base_image: bool, media_kind: str) -> dict[str, Any]:
    """Return a copy of the exact Higgsfield route for a media operation."""
    if media_kind == "video":
        key = "video"
    elif media_kind == "image":
        key = "base_image_edit" if has_base_image else "initial_image"
    else:
        raise ValueError(f"Unsupported Higgsfield media kind: {media_kind}")
    return dict(HIGGSFIELD_MEDIA_ROUTES[key])
