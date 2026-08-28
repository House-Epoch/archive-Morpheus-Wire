"""Provider-neutral mechanical instruction for every video clip request."""

from __future__ import annotations


VIDEO_CLIP_MECHANICAL_PREFIX = (
    "[must start with provided cinematic still as starting point to the video, "
    "from there the is proffessionally acted motions and quality execution of "
    "the descriptions intent]"
)


def lead_with_video_clip_prefix(prompt: str) -> str:
    """Place the mechanical provider instruction first, exactly once."""
    body = str(prompt or "").replace(VIDEO_CLIP_MECHANICAL_PREFIX, "").strip()
    return "\n\n".join(part for part in (VIDEO_CLIP_MECHANICAL_PREFIX, body) if part)


__all__ = ["VIDEO_CLIP_MECHANICAL_PREFIX", "lead_with_video_clip_prefix"]
