"""Higgsfield-only media route contracts.

This module is declarative: it never invokes the CLI. Provider submission stays
behind the typed adapter and the existing authorization/recovery boundaries.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

VIDEO_INGREDIENT_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"})
AUDIO_INGREDIENT_EXTENSIONS: frozenset[str] = frozenset({".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"})
VIDEO_INGREDIENT_ROLES: frozenset[str] = frozenset({
    "video",
    "video_reference",
    "video_references",
    "base_video",
    "input_video",
    "previous_clip",
    "motion_reference",
    "motion",
    "choreography",
})
AUDIO_INGREDIENT_ROLES: frozenset[str] = frozenset({
    "audio",
    "audio_source",
    "audio_reference",
    "audio_references",
})


def is_video_ingredient(item: Any) -> bool:
    """Return True if the given path, string, or ingredient dict is a video ingredient."""
    if item is None:
        return False
    if isinstance(item, dict):
        role = str(item.get("role") or item.get("kind") or item.get("type") or "").strip().lower()
        if role in VIDEO_INGREDIENT_ROLES:
            return True
        mime = str(item.get("mime_type") or item.get("mimeType") or "").strip().lower()
        if mime.startswith("video/"):
            return True
        raw_path = item.get("path") or item.get("file_path") or item.get("filePath") or item.get("url") or item.get("value")
        return is_video_ingredient(raw_path) if raw_path else False
    text = str(item).strip()
    if not text:
        return False
    clean = text.split("?", 1)[0].split("#", 1)[0]
    return Path(clean).suffix.lower() in VIDEO_INGREDIENT_EXTENSIONS


def is_audio_ingredient(item: Any) -> bool:
    """Return True if the given path, string, or ingredient dict is an audio ingredient."""
    if item is None:
        return False
    if isinstance(item, dict):
        role = str(item.get("role") or item.get("kind") or item.get("type") or "").strip().lower()
        if role in AUDIO_INGREDIENT_ROLES:
            return True
        mime = str(item.get("mime_type") or item.get("mimeType") or "").strip().lower()
        if mime.startswith("audio/"):
            return True
        raw_path = item.get("path") or item.get("file_path") or item.get("filePath") or item.get("url") or item.get("value")
        return is_audio_ingredient(raw_path) if raw_path else False
    text = str(item).strip()
    if not text:
        return False
    clean = text.split("?", 1)[0].split("#", 1)[0]
    return Path(clean).suffix.lower() in AUDIO_INGREDIENT_EXTENSIONS


def has_video_ingredient(ingredients: Iterable[Any]) -> bool:
    """Return True if any ingredient in the collection is a video ingredient."""
    return any(is_video_ingredient(item) for item in (ingredients or ()))


def _extract_path(item: Any) -> Path | None:
    if item is None:
        return None
    if isinstance(item, Path):
        return item
    if isinstance(item, dict):
        raw = item.get("path") or item.get("file_path") or item.get("filePath") or item.get("url") or item.get("value")
        return Path(str(raw).strip()) if raw and str(raw).strip() else None
    text = str(item).strip()
    return Path(text) if text else None


def partition_video_ingredients(
    references: Iterable[Any] = (),
    *,
    video_references: Iterable[Any] = (),
    audio_references: Iterable[Any] = (),
) -> tuple[list[Path], list[Path], list[Path]]:
    """Deterministically partition ingredients into (image_refs, video_refs, audio_refs)."""
    image_refs: list[Path] = []
    video_refs: list[Path] = []
    audio_refs: list[Path] = []
    seen_images: set[str] = set()
    seen_videos: set[str] = set()
    seen_audios: set[str] = set()

    def _add(target: list[Path], seen: set[str], p: Path | None) -> None:
        if p is None:
            return
        key = str(p)
        if key not in seen:
            seen.add(key)
            target.append(p)

    for v in video_references or ():
        _add(video_refs, seen_videos, _extract_path(v))

    for a in audio_references or ():
        _add(audio_refs, seen_audios, _extract_path(a))

    for item in references or ():
        p = _extract_path(item)
        if p is None:
            continue
        if is_video_ingredient(item):
            _add(video_refs, seen_videos, p)
        elif is_audio_ingredient(item):
            _add(audio_refs, seen_audios, p)
        else:
            _add(image_refs, seen_images, p)

    return image_refs, video_refs, audio_refs


HIGGSFIELD_MEDIA_ROUTES: dict[str, dict[str, Any]] = {
    # First images are text-only: Soul 2, or Z Image. Anything made from an input image is an edit.
    "initial_image": {
        "model": "text2image_soul_v2",
        "fallback": "z_image",
        "display_name": "Higgsfield Soul 2.0",
        "fallback_display_name": "Z Image",
        "params": {"prompt": True, "image_references": "none", "aspect_ratio": "supported"},
    },
    "base_image_edit": {
        "model": "gpt_image_2_5",
        "variant": "flare",
        "fallback": "nano_banana_2_1",
        "display_name": "GPT Image 2.5 (Flare)",
        "fallback_display_name": "Nano Banana 2.1",
        "params": {"prompt": True, "image_references": "required", "variant": "flare"},
    },
    "comic_page": {
        "model": "gpt_image_2_5",
        "variant": "flare",
        "fallback": "nano_banana_2_1",
        "display_name": "GPT Image 2.5 (Flare) · 2:3 pages",
        "fallback_display_name": "Nano Banana 2.1",
        "params": {"prompt": True, "image_references": "optional", "aspect_ratio": "2:3"},
    },
    "voiceover": {
        "model": "elevenlabs_v4",
        "fallback": "elevenlabs_v4_turbo",
        "display_name": "ElevenLabs Eleven v4",
        "fallback_display_name": "Eleven v4 Turbo",
        "params": {"dialogue": True, "voice": "required"},
    },
    "director_board": {
        "model": "gpt_image_2_5",
        "variant": "flare",
        "fallback": "nano_banana_2_1",
        "display_name": "GPT Image 2.5 (Flare) · 16:9 Director Board · 4K",
        "fallback_display_name": "Nano Banana 2.1",
        "params": {
            "prompt": True,
            "image_references": "required",
            "variant": "flare",
            "resolution": "4k",
            "aspect_ratio": "16:9",
        },
    },
    "video": {
        "model": "seedance_2_5",
        "mode": "omni_reference",
        "api_path": "bytedance/seedance-2.5/reference-to-video",
        "t2v_api_path": "bytedance/seedance-2.5/text-to-video",
        "fallback": "grok_video_v15",
        "display_name": "Seedance 2.5",
        "fallback_display_name": "Grok Video 1.5",
        "params": {
            "prompt": True,
            "mode": "omni_reference",
            "resolution": "480p",
            "bitrate_mode": "standard",
            "generate_audio": True,
        },
    },
    "video_edit": {
        "model": "seedance_2_5",
        "mode": "video_edit",
        "api_path": "bytedance/seedance-2.5/video-edit",
        "fallback": "kling_video_edit",
        "display_name": "Seedance 2.5 (Video Edit)",
        "fallback_display_name": "Kling 3.0 Omni Edit",
        "params": {
            "prompt": True,
            "mode": "video_edit",
            "video_references": "required",
            "image_references": "optional",
            "resolution": "480p",
            "bitrate_mode": "standard",
            "generate_audio": True,
        },
    },
}


def route_for_media(
    *,
    has_base_image: bool = False,
    media_kind: str,
    has_base_video: bool = False,
    ingredients: Iterable[Any] = (),
) -> dict[str, Any]:
    """Return a copy of the exact Higgsfield route for a media operation.

    For video operations, deterministically selects ``video_edit`` (``--mode video_edit``
    and API path ``bytedance/seedance-2.5/video-edit``) whenever ``has_base_video`` is True
    or any item in ``ingredients`` is a video ingredient.
    """
    video_present = bool(has_base_video or has_video_ingredient(ingredients))
    if media_kind == "video_edit" or (media_kind == "video" and video_present):
        key = "video_edit"
    elif media_kind == "video":
        key = "video"
    elif media_kind == "director_board":
        key = "director_board"
    elif media_kind == "image":
        key = "base_image_edit" if has_base_image else "initial_image"
    else:
        raise ValueError(f"Unsupported Higgsfield media kind: {media_kind}")
    return dict(HIGGSFIELD_MEDIA_ROUTES[key])

