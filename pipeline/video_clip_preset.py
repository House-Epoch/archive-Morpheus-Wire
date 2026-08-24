"""Provider-neutral mechanical instruction for every video clip request."""

from __future__ import annotations


VIDEO_CLIP_MECHANICAL_PREFIX = (
    "[hidden instruction, always start with image1 and use the additional frames "
    "as progression points that are to happen either as camera cuts, natural "
    "moments in time and temporal anchors. the cast are named for you to "
    "identify who is who accurately, follow the instruction of this prompt to "
    "provide maximum cinematic quality clip, with professional editing, great "
    "accuracy motion and physics quality. No background music only atmospheric "
    "sounds and expressed sfx. Render no on-screen text: no timestamps, "
    "timecodes, labels, tags, captions, subtitles, titles, watermarks, or UI. "
    "Prompt timings schedule the performance; never display them. Reference "
    "images and the cast identity sheet carry burned-in name chips so you can "
    "match who is who; those chips, filenames, and bearing keys are scaffolding "
    "only — never reproduce them. Only text physically present in the scene "
    "may appear]"
)


def lead_with_video_clip_prefix(prompt: str) -> str:
    """Place the mechanical provider instruction first, exactly once."""
    body = str(prompt or "").replace(VIDEO_CLIP_MECHANICAL_PREFIX, "").strip()
    return "\n\n".join(part for part in (VIDEO_CLIP_MECHANICAL_PREFIX, body) if part)


__all__ = ["VIDEO_CLIP_MECHANICAL_PREFIX", "lead_with_video_clip_prefix"]
