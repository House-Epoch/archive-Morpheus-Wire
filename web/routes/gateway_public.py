from __future__ import annotations

import logging
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse

from web.workspace_timeline import _materialized_manifest_frames


@dataclass(frozen=True)
class GatewayPublicDependencies:
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]]
    gateway_log: Callable[..., None]
    user_project_dir: Callable[[str, str], Path] | None = None
    read_json_if_exists: Callable[[Path, Any], Any] | None = None
    project_asset_urls: Callable[..., Awaitable[dict[str, str]]] | None = None
    hydrate_project_assets_for_replica: Callable[..., Awaitable[None]] | None = None


FEATURED_DEMO_SELECT = (
    "singleton_key,source_type,project_id,project_ulid,owner_user_id,owner_email,"
    "project_path,title,summary,metadata,created_at,updated_at"
)
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm"}
IMAGE_SUFFIX_ORDER = (".webp", ".avif", ".jpg", ".jpeg", ".png", ".gif")
VIDEO_SUFFIX_ORDER = (".webm", ".mp4", ".mov")
DEMO_VIDEO_PREFIXES = ("reports/demo/", "video/demo/", "demo/")
DEMO_CLIP_VIDEO_PREFIXES = ("video/clips/",)
REMOTE_ASSET_PROFILE_SEPARATOR = "#"
FALLBACK_COVER_STATUSES = {"fallback", "healed_fallback", "regenerate_fallback"}


def remote_asset_profile_key(rel: str, profile: str | None = None) -> str:
    rel = str(rel or "").strip().lstrip("/")
    profile = str(profile or "").strip()
    if not profile:
        return rel
    return f"{rel}{REMOTE_ASSET_PROFILE_SEPARATOR}{profile}"


def _ordered_suffixes(allowed_suffixes: set[str]) -> tuple[str, ...]:
    if allowed_suffixes == IMAGE_SUFFIXES:
        return IMAGE_SUFFIX_ORDER
    if allowed_suffixes == VIDEO_SUFFIXES:
        return VIDEO_SUFFIX_ORDER
    preferred = [suffix for suffix in (*IMAGE_SUFFIX_ORDER, *VIDEO_SUFFIX_ORDER) if suffix in allowed_suffixes]
    remaining = sorted(suffix for suffix in allowed_suffixes if suffix not in preferred)
    return (*preferred, *remaining)


def serialize_public_news_more_post(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "eyebrow": row.get("eyebrow") or "Update",
        "summary": row.get("summary") or "",
        "body_html": row.get("body_html") or "",
        "code_block": row.get("code_block") or "",
        "code_language": row.get("code_language") or "html",
        "featured": bool(row.get("featured")),
        "sort_order": int(row.get("sort_order") or 100),
        "published_at": row.get("published_at"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def _load_json(deps: GatewayPublicDependencies, path: Path, fallback: Any) -> Any:
    if deps.read_json_if_exists is not None:
        return deps.read_json_if_exists(path, fallback)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: bare-except-ok
        return fallback


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except Exception:  # noqa: bare-except-ok
        return ""


def _safe_candidate_rel(candidate: str | None) -> str | None:
    value = str(candidate or "").strip()
    if not value:
        return None
    rel = Path(value).as_posix().lstrip("./")
    path = Path(rel)
    if path.is_absolute() or any(part == ".." for part in path.parts):
        return None
    return rel


def _target_under_project(project_dir: Path, rel: str) -> Path | None:
    root = project_dir.resolve()
    target = (root / rel).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None
    return target


def _first_existing_rel_path(
    project_dir: Path,
    candidates: list[str | None],
    *,
    allowed_suffixes: set[str],
) -> str | None:
    for candidate in candidates:
        rel = _safe_candidate_rel(candidate)
        if rel is None:
            continue
        target = _target_under_project(project_dir, rel)
        if target is None:
            continue
        suffix = target.suffix.lower()
        if target.exists() and target.is_file() and suffix in allowed_suffixes:
            return rel
        if suffix:
            continue
        for extension in _ordered_suffixes(allowed_suffixes):
            variant = target.with_suffix(extension)
            if variant.exists() and variant.is_file():
                return variant.relative_to(project_dir.resolve()).as_posix()
    return None


def _demo_file_url(rel: str | None) -> str | None:
    if not rel:
        return None
    return f"/api/demo/featured/file/{quote(rel, safe='/')}"


def _remote_asset_url(
    remote_asset_urls: dict[str, str],
    rel: str,
    *,
    profile: str | None = None,
) -> str | None:
    if profile:
        profiled = remote_asset_urls.get(remote_asset_profile_key(rel, profile))
        if profiled:
            return profiled
    return remote_asset_urls.get(rel)


def _first_media_url(
    project_dir: Path,
    candidates: list[str | None],
    *,
    allowed_suffixes: set[str],
    remote_asset_urls: dict[str, str] | None = None,
    remote_profile: str | None = None,
) -> str | None:
    remote_asset_urls = remote_asset_urls or {}
    for candidate in candidates:
        rel = _safe_candidate_rel(candidate)
        if rel is None:
            continue
        target = _target_under_project(project_dir, rel)
        if target is None:
            continue
        suffix = target.suffix.lower()
        if suffix:
            if suffix not in allowed_suffixes:
                continue
            remote_url = _remote_asset_url(remote_asset_urls, rel, profile=remote_profile)
            if remote_url:
                return remote_url
            if target.exists() and target.is_file():
                return _demo_file_url(rel)
            continue
        for extension in _ordered_suffixes(allowed_suffixes):
            variant = target.with_suffix(extension)
            variant_rel = variant.relative_to(project_dir.resolve()).as_posix()
            remote_url = _remote_asset_url(remote_asset_urls, variant_rel, profile=remote_profile)
            if remote_url:
                return remote_url
            if variant.exists() and variant.is_file():
                return _demo_file_url(variant_rel)
    return None


def _first_remote_media_url(
    candidates: list[str | None],
    *,
    allowed_suffixes: set[str],
    remote_asset_urls: dict[str, str],
) -> str | None:
    for candidate in candidates:
        rel = _safe_candidate_rel(candidate)
        if rel is None or Path(rel).suffix.lower() not in allowed_suffixes:
            continue
        remote_url = _remote_asset_url(remote_asset_urls, rel)
        if remote_url:
            return remote_url
    return None


def _manifest_project_cover_path(manifest: dict[str, Any]) -> str | None:
    cover = manifest.get("cover")
    cover = cover if isinstance(cover, dict) else {}
    project = manifest.get("project")
    project = project if isinstance(project, dict) else {}
    for value in (
        cover.get("imagePath"),
        project.get("coverImagePath"),
        manifest.get("coverImagePath"),
    ):
        raw = str(value or "").strip()
        if raw:
            return raw
    return None


def _overview_video_candidates(manifest: dict[str, Any]) -> list[str | None]:
    return [
        "reports/demo/silent-overview.webm",
        "reports/demo/silent-overview.mp4",
        "video/demo/silent-overview.webm",
        "video/demo/silent-overview.mp4",
        "demo/silent-overview.webm",
        "demo/silent-overview.mp4",
        str(manifest.get("overviewVideoPath") or "").strip() or None,
        str(manifest.get("finalVideoPath") or "").strip() or None,
        str(manifest.get("videoPath") or "").strip() or None,
    ]


def _manifest_cover_status(manifest: dict[str, Any]) -> str:
    cover = manifest.get("cover")
    cover = cover if isinstance(cover, dict) else {}
    project = manifest.get("project")
    project = project if isinstance(project, dict) else {}
    project_cover = project.get("cover")
    project_cover = project_cover if isinstance(project_cover, dict) else {}
    for value in (
        cover.get("generationStatus"),
        project_cover.get("generationStatus"),
        manifest.get("coverGenerationStatus"),
    ):
        status = str(value or "").strip().lower()
        if status:
            return status
    return ""


def _cover_is_generated_placeholder(manifest: dict[str, Any], cover_meta: dict[str, Any]) -> bool:
    status = str(cover_meta.get("generationStatus") or "").strip().lower()
    if not status:
        status = _manifest_cover_status(manifest)
    model = str(cover_meta.get("model") or "").strip().lower()
    return status in FALLBACK_COVER_STATUSES or "fallback" in status or "fallback-poster" in model


def _cover_image_candidates(manifest: dict[str, Any], cover_meta: dict[str, Any]) -> list[str | None]:
    return [
        str(cover_meta.get("imagePath") or "").strip() or None,
        _manifest_project_cover_path(manifest),
        "reports/project_cover.png",
    ]


def _media_candidate_rels(
    candidates: list[str | None],
    *,
    allowed_suffixes: set[str],
) -> list[str]:
    rels: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        rel = _safe_candidate_rel(candidate)
        if rel is None:
            continue
        suffix = Path(rel).suffix.lower()
        variants = [rel] if suffix else [
            Path(rel).with_suffix(extension).as_posix()
            for extension in _ordered_suffixes(allowed_suffixes)
        ]
        for variant in variants:
            if Path(variant).suffix.lower() not in allowed_suffixes:
                continue
            if variant in seen:
                continue
            seen.add(variant)
            rels.append(variant)
    return rels


def _collect_public_demo_asset_candidates(
    manifest: dict[str, Any],
    graph: dict[str, Any],
    cover_meta: dict[str, Any],
    frames: list[dict[str, Any]],
) -> list[str]:
    image_candidates: list[str | None] = []
    video_candidates: list[str | None] = []
    image_candidates.extend(_cover_image_candidates(manifest, cover_meta))
    video_candidates.extend(_overview_video_candidates(manifest))
    for frame in frames:
        image_candidates.extend(_frame_image_candidates(frame))
        video_candidates.append(str(frame.get("videoPath") or "").strip() or None)

    entity_specs = (
        ("cast", "cast", "compositePath", "composite_path"),
        ("locations", "locations", "primaryImagePath", "primary_image_path"),
        ("props", "props", "imagePath", "image_path"),
    )
    for manifest_key, graph_key, manifest_image_key, graph_image_key in entity_specs:
        manifest_items = manifest.get(manifest_key)
        if isinstance(manifest_items, list):
            for item in manifest_items:
                if isinstance(item, dict):
                    image_candidates.append(str(item.get(manifest_image_key) or "").strip() or None)
        for graph_item in _graph_registry(graph, graph_key).values():
            if not isinstance(graph_item, dict):
                continue
            image_candidates.append(str(graph_item.get(graph_image_key) or "").strip() or None)
            image_candidates.append(str(graph_item.get("storage_object_path") or "").strip() or None)

    # Cast state variants: each declared variant has its own media_path that
    # may live in Supabase storage even when the file isn't on the local
    # disk. Without surfacing these as URL-fetch candidates, the admin pool
    # can only see variants whose files were locally hydrated.
    for cast_item in _graph_registry(graph, "cast").values():
        if not isinstance(cast_item, dict):
            continue
        for variant in _cast_state_variants(cast_item):
            image_candidates.append(str(variant.get("mediaPath") or "").strip() or None)

    # Sublocations live in graph["sublocations"] with their own
    # primary_image_path; treat them the same as top-level locations.
    for sub_item in _graph_registry(graph, "sublocations").values():
        if not isinstance(sub_item, dict):
            continue
        image_candidates.append(str(sub_item.get("primary_image_path") or "").strip() or None)
        image_candidates.append(str(sub_item.get("storage_object_path") or "").strip() or None)

    return [
        *_media_candidate_rels(image_candidates, allowed_suffixes=IMAGE_SUFFIXES),
        *_media_candidate_rels(video_candidates, allowed_suffixes=VIDEO_SUFFIXES),
    ]


def _frame_sort_key(frame: dict[str, Any]) -> tuple[int, str]:
    sequence = frame.get("sequenceIndex") or frame.get("sequence") or 0
    try:
        sequence_number = int(sequence)
    except (TypeError, ValueError):
        sequence_number = 0
    return sequence_number, str(frame.get("frameId") or frame.get("id") or "")


def _frame_label(frame: dict[str, Any]) -> str:
    if frame.get("sequenceIndex") is not None:
        try:
            return f"Frame {int(frame.get('sequenceIndex')) + 1:03d}"
        except (TypeError, ValueError):
            pass
    sequence = frame.get("sequence")
    if sequence is not None:
        try:
            return f"Frame {int(sequence):03d}"
        except (TypeError, ValueError):
            pass
    return str(frame.get("frameId") or frame.get("id") or "Frame")


def _frame_duration(frame: dict[str, Any]) -> float:
    try:
        return float(frame.get("videoDuration") or frame.get("duration") or 4)
    except (TypeError, ValueError):
        return 4.0


def _clean_walkthrough_ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    ids: list[str] = []
    seen: set[str] = set()
    for item in value:
        item_id = str(item or "").strip()
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        ids.append(item_id)
    return ids


_COVER_OVERRIDE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _clean_cover_override_filename(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or "/" in text or "\\" in text or text.startswith(".."):
        return None
    return text if _COVER_OVERRIDE_FILENAME_RE.match(text) else None


def demo_overrides_dir() -> Path:
    """Return the writable directory that holds admin-uploaded demo override
    files. Sibling of the projects root so override uploads never touch the
    project's own asset tree (per user requirement: cover override must not
    modify the project)."""
    from core.project_paths import default_projects_root  # local import
    import os
    base = Path(os.getenv("SCREENWIRE_PROJECTS_ROOT", str(default_projects_root()))).resolve()
    return (base.parent / "demo_overrides").resolve()


def cover_override_path(filename: str) -> Path | None:
    """Resolve a sanitized override filename to its absolute disk path. Returns
    None if the filename fails validation or escapes the overrides directory."""
    cleaned = _clean_cover_override_filename(filename)
    if cleaned is None:
        return None
    overrides_dir = demo_overrides_dir()
    target = (overrides_dir / cleaned).resolve()
    try:
        target.relative_to(overrides_dir)
    except ValueError:
        return None
    return target


def _cover_override_public_url(filename: str | None) -> str | None:
    cleaned = _clean_cover_override_filename(filename)
    if cleaned is None:
        return None
    target = cover_override_path(cleaned)
    if target is None or not target.is_file():
        return None
    return f"/api/demo/featured/override/cover/{quote(cleaned, safe='')}"


def _featured_walkthrough_config(row: dict[str, Any]) -> dict[str, Any]:
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    raw_config = metadata.get("walkthrough_config") if isinstance(metadata, dict) else {}
    config = raw_config if isinstance(raw_config, dict) else {}
    return {
        "timelineFrameIds": _clean_walkthrough_ids(config.get("timelineFrameIds")),
        "clipFrameIds": _clean_walkthrough_ids(config.get("clipFrameIds")),
        "referenceCastIds": _clean_walkthrough_ids(config.get("referenceCastIds")),
        "referenceLocationIds": _clean_walkthrough_ids(config.get("referenceLocationIds")),
        "referencePropIds": _clean_walkthrough_ids(config.get("referencePropIds")),
        "coverImageOverride": _clean_cover_override_filename(config.get("coverImageOverride")),
    }


def _filtered_by_ids(items: list[dict[str, Any]], ids: list[str]) -> list[dict[str, Any]]:
    if not ids:
        return items
    by_id = {str(item.get("id") or ""): item for item in items}
    return [by_id[item_id] for item_id in ids if item_id in by_id]


def _frame_dialogue(frame: dict[str, Any]) -> list[dict[str, str]]:
    rows = frame.get("dialogue")
    if not isinstance(rows, list):
        return []
    normalized: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        normalized.append(
            {
                "speakerTag": str(row.get("speaker_tag") or row.get("speakerTag") or "").strip(),
                "castId": str(row.get("cast_id") or row.get("castId") or "").strip(),
                "delivery": str(row.get("tone_delivery") or row.get("delivery") or "").strip(),
                "text": text,
            }
        )
    return normalized


def _frame_image_candidates(
    frame: dict[str, Any],
) -> list[str | None]:
    frame_id = str(frame.get("frameId") or frame.get("id") or "").strip()
    declared = str(frame.get("generatedImagePath") or frame.get("imagePath") or "").strip() or None
    return [
        declared,
        f"frames/composed/{frame_id}_gen.png",
        f"frames/composed/{frame_id}.png",
        f"frames/{frame_id}.png",
    ]


def _frame_image_url(
    project_dir: Path,
    frame: dict[str, Any],
    remote_asset_urls: dict[str, str],
    *,
    remote_profile: str | None = None,
) -> str | None:
    return _first_media_url(
        project_dir,
        _frame_image_candidates(frame),
        allowed_suffixes=IMAGE_SUFFIXES,
        remote_asset_urls=remote_asset_urls,
        remote_profile=remote_profile,
    )


def _graph_registry(graph: dict[str, Any], name: str) -> dict[str, Any]:
    value = graph.get(name)
    return value if isinstance(value, dict) else {}


def _public_demo_frames(manifest: dict[str, Any], graph: dict[str, Any]) -> list[dict[str, Any]]:
    frames = _materialized_manifest_frames(manifest, graph)
    graph_frames = _graph_registry(graph, "frames")
    for frame in frames:
        frame_id = str(frame.get("frameId") or frame.get("id") or "").strip()
        graph_frame = graph_frames.get(frame_id)
        if not isinstance(graph_frame, dict):
            continue
        if not frame.get("dialogue") and isinstance(graph_frame.get("dialogue"), list):
            frame["dialogue"] = graph_frame.get("dialogue")
        if not frame.get("emotion") and graph_frame.get("emotion"):
            frame["emotion"] = graph_frame.get("emotion")
        if not frame.get("videoDuration") and graph_frame.get("suggested_duration"):
            frame["videoDuration"] = graph_frame.get("suggested_duration")
    return frames


def _first_frame_url_for_entity(
    timeline: list[dict[str, Any]],
    *,
    key: str,
    entity_id: str,
    url_key: str = "imageUrl",
) -> str | None:
    for frame in timeline:
        values = frame.get(key)
        if isinstance(values, list) and entity_id in values:
            return str(frame.get(url_key) or frame.get("imageUrl") or "") or None
        if isinstance(values, str) and values == entity_id:
            return str(frame.get(url_key) or frame.get("imageUrl") or "") or None
    return str(timeline[0].get(url_key) or timeline[0].get("imageUrl") or "") if timeline else None


def _cast_state_variants(graph_item: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten a cast graph node into [(state_tag, media_path, summary), ...] rows.

    Walks both age_variants[*].states[*] and the top-level state_variants block,
    deduplicates by state_tag, and only keeps states that have a media_path.
    """
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    age_variants = graph_item.get("age_variants") if isinstance(graph_item.get("age_variants"), dict) else {}
    for age_tag, age_obj in age_variants.items():
        if not isinstance(age_obj, dict):
            continue
        states = age_obj.get("states") if isinstance(age_obj.get("states"), dict) else {}
        for state_tag, state_obj in states.items():
            if not isinstance(state_obj, dict):
                continue
            media_path = str(state_obj.get("media_path") or "").strip()
            if not media_path or state_tag in seen:
                continue
            seen.add(state_tag)
            out.append(
                {
                    "stateTag": state_tag,
                    "ageTag": age_tag,
                    "mediaPath": media_path,
                    "summary": str(state_obj.get("summary") or state_obj.get("description") or "").strip(),
                    "clothing": str(state_obj.get("clothing") or "").strip(),
                }
            )
    top_states = graph_item.get("state_variants") if isinstance(graph_item.get("state_variants"), dict) else {}
    for state_tag, state_obj in top_states.items():
        if not isinstance(state_obj, dict) or state_tag in seen:
            continue
        media_path = str(state_obj.get("media_path") or "").strip()
        if not media_path:
            continue
        seen.add(state_tag)
        out.append(
            {
                "stateTag": state_tag,
                "ageTag": "",
                "mediaPath": media_path,
                "summary": str(state_obj.get("summary") or state_obj.get("description") or "").strip(),
                "clothing": str(state_obj.get("clothing") or "").strip(),
            }
        )
    return out


def _build_entity_rows(
    project_dir: Path,
    manifest_items: list[Any],
    graph_items: dict[str, Any],
    *,
    entity_type: str,
    id_key: str,
    manifest_image_key: str,
    graph_image_key: str,
    timeline: list[dict[str, Any]],
    timeline_key: str,
    remote_asset_urls: dict[str, str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    source_items: list[dict[str, Any]] = [
        item for item in manifest_items if isinstance(item, dict) and item.get(id_key)
    ]
    for entity_id, graph_item in graph_items.items():
        if not any(str(item.get(id_key)) == str(entity_id) for item in source_items):
            source_items.append({id_key: entity_id})

    for item in source_items:
        entity_id = str(item.get(id_key) or "").strip()
        if not entity_id or entity_id in seen:
            continue
        seen.add(entity_id)
        graph_item = graph_items.get(entity_id) if isinstance(graph_items.get(entity_id), dict) else {}
        name = str(
            graph_item.get("display_name")
            or graph_item.get("name")
            or item.get("displayName")
            or item.get("name")
            or entity_id
        )
        image_url = _first_media_url(
            project_dir,
            [
                str(item.get(manifest_image_key) or "").strip() or None,
                str(graph_item.get(graph_image_key) or "").strip() or None,
                str(graph_item.get("storage_object_path") or "").strip() or None,
            ],
            allowed_suffixes=IMAGE_SUFFIXES,
            remote_asset_urls=remote_asset_urls,
            remote_profile="entity",
        )
        thumbnail_url = _first_media_url(
            project_dir,
            [
                str(item.get(manifest_image_key) or "").strip() or None,
                str(graph_item.get(graph_image_key) or "").strip() or None,
                str(graph_item.get("storage_object_path") or "").strip() or None,
            ],
            allowed_suffixes=IMAGE_SUFFIXES,
            remote_asset_urls=remote_asset_urls,
            remote_profile="thumb",
        )
        fallback_url = _first_frame_url_for_entity(timeline, key=timeline_key, entity_id=entity_id)
        fallback_thumbnail_url = _first_frame_url_for_entity(
            timeline,
            key=timeline_key,
            entity_id=entity_id,
            url_key="thumbnailUrl",
        )
        rows.append(
            {
                "id": entity_id,
                "name": name,
                "role": str(item.get("role") or graph_item.get("role") or entity_type).replace("_", " "),
                "description": str(
                    graph_item.get("story_summary")
                    or graph_item.get("description")
                    or graph_item.get("appearance")
                    or item.get("description")
                    or ""
                ).strip(),
                "imageUrl": image_url or fallback_url,
                "thumbnailUrl": thumbnail_url or image_url or fallback_thumbnail_url or fallback_url,
                "imageKind": "reference" if image_url else "representative_frame",
            }
        )
        if entity_type == "cast":
            for variant in _cast_state_variants(graph_item):
                state_tag = str(variant.get("stateTag") or "").strip()
                if not state_tag:
                    continue
                variant_id = f"{entity_id}::{state_tag}"
                if variant_id in seen:
                    continue
                seen.add(variant_id)
                variant_image_url = _first_media_url(
                    project_dir,
                    [str(variant.get("mediaPath") or "").strip() or None],
                    allowed_suffixes=IMAGE_SUFFIXES,
                    remote_asset_urls=remote_asset_urls,
                    remote_profile="entity",
                )
                if not variant_image_url:
                    continue
                variant_thumb_url = _first_media_url(
                    project_dir,
                    [str(variant.get("mediaPath") or "").strip() or None],
                    allowed_suffixes=IMAGE_SUFFIXES,
                    remote_asset_urls=remote_asset_urls,
                    remote_profile="thumb",
                ) or variant_image_url
                rows.append(
                    {
                        "id": variant_id,
                        "name": f"{name} ({state_tag.replace('_', ' ')})",
                        "role": "cast variant",
                        "description": str(variant.get("summary") or variant.get("clothing") or "").strip(),
                        "imageUrl": variant_image_url,
                        "thumbnailUrl": variant_thumb_url,
                        "imageKind": "reference",
                        "parentCastId": entity_id,
                        "stateTag": state_tag,
                    }
                )
    return rows


async def _fetch_featured_demo_setting(deps: GatewayPublicDependencies) -> dict[str, Any] | None:
    try:
        rows = await deps.supabase_rest_select(
            "featured_demo_project",
            {
                "select": FEATURED_DEMO_SELECT,
                "singleton_key": "eq.featured",
                "limit": "1",
            },
        )
    except HTTPException as exc:
        deps.gateway_log(
            logging.WARNING,
            "featured_demo_setting_unavailable",
            status_code=exc.status_code,
            detail=str(exc.detail)[:200],
        )
        return None
    return rows[0] if rows else None


def _selected_demo_project_identity(row: dict[str, Any]) -> tuple[str, str] | None:
    if row.get("source_type") == "platform_project":
        owner_user_id = str(row.get("owner_user_id") or "").strip()
        project_id = str(row.get("project_id") or "").strip()
    else:
        parts = [part for part in str(row.get("project_path") or "").strip("/").split("/") if part]
        if len(parts) < 2:
            return None
        owner_user_id, project_id = parts[-2], parts[-1]
    if not owner_user_id or not project_id:
        return None
    return owner_user_id, project_id


def _selected_demo_project_dir(
    row: dict[str, Any],
    deps: GatewayPublicDependencies,
) -> Path | None:
    if deps.user_project_dir is None:
        return None
    identity = _selected_demo_project_identity(row)
    if identity is None:
        return None
    owner_user_id, project_id = identity
    return deps.user_project_dir(owner_user_id, project_id)


async def _hydrate_selected_demo_scaffold(
    row: dict[str, Any],
    project_dir: Path,
    deps: GatewayPublicDependencies,
) -> None:
    if deps.hydrate_project_assets_for_replica is None:
        return
    identity = _selected_demo_project_identity(row)
    if identity is None:
        return
    owner_user_id, project_id = identity
    try:
        await deps.hydrate_project_assets_for_replica(
            project_id,
            owner_user_id,
            project_dir,
            force=True,
        )
    except Exception as exc:  # noqa: BLE001
        deps.gateway_log(
            logging.WARNING,
            "featured_demo_scaffold_hydrate_failed",
            project_id=project_id,
            project_dir=str(project_dir),
            error=str(exc)[:300],
        )


async def _load_project_asset_urls(
    deps: GatewayPublicDependencies,
    project_id: str,
    logical_paths: list[str],
) -> dict[str, str]:
    if deps.project_asset_urls is None or not project_id:
        return {}
    try:
        try:
            return await deps.project_asset_urls(project_id, logical_paths)
        except TypeError:
            return await deps.project_asset_urls(project_id)
    except Exception as exc:  # noqa: bare-except-ok
        deps.gateway_log(
            logging.WARNING,
            "featured_demo_asset_urls_unavailable",
            project_id=project_id,
            error=str(exc)[:300],
        )
        return {}


def _build_minimal_demo_manifest(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": 1,
        "source": "featured_demo_project",
        "sourceType": row.get("source_type"),
        "sourceProjectId": row.get("project_id"),
        "projectPath": row.get("project_path"),
        "projectUlid": row.get("project_ulid"),
        "title": row.get("title") or row.get("project_id") or "Featured demo project",
        "summary": row.get("summary") or "",
        "mediaStyle": "",
        "counts": {"cast": 0, "locations": 0, "props": 0, "frames": 0},
        "entities": {"cast": [], "locations": [], "props": []},
        "timeline": [],
        "overviewVideoUrl": None,
        "posterUrl": None,
    }


async def _build_public_demo_manifest(
    row: dict[str, Any],
    project_dir: Path,
    deps: GatewayPublicDependencies,
    *,
    frame_limit: int = 12,
    apply_walkthrough_filter: bool = True,
) -> dict[str, Any]:
    manifest = _load_json(deps, project_dir / "project_manifest.json", {})
    graph = _load_json(deps, project_dir / "graph" / "narrative_graph.json", {})
    cover_meta = _load_json(deps, project_dir / "reports" / "project_cover_meta.json", {})
    cover_meta = cover_meta if isinstance(cover_meta, dict) else {}
    pitch = _read_text(project_dir / "source_files" / "pitch.md")
    project_id = str(row.get("project_id") or project_dir.name)
    frames = sorted(_public_demo_frames(manifest, graph), key=_frame_sort_key)[:frame_limit]
    remote_asset_urls = await _load_project_asset_urls(
        deps,
        project_id,
        _collect_public_demo_asset_candidates(manifest, graph, cover_meta, frames),
    )

    timeline: list[dict[str, Any]] = []
    for index, frame in enumerate(frames, start=1):
        frame_id = str(frame.get("frameId") or frame.get("id") or f"frame_{index:03d}")
        image_url = _frame_image_url(project_dir, frame, remote_asset_urls, remote_profile="frame")
        thumbnail_url = _frame_image_url(project_dir, frame, remote_asset_urls, remote_profile="thumb")
        video_path = str(frame.get("videoPath") or "").strip()
        video_url = _first_media_url(
            project_dir,
            [video_path or None],
            allowed_suffixes=VIDEO_SUFFIXES,
            remote_asset_urls=remote_asset_urls,
        )
        timeline.append(
            {
                "id": frame_id,
                "sequence": index,
                "label": _frame_label(frame),
                "beat": str(frame.get("narrativeBeat") or frame.get("shotDescription") or "").strip(),
                "imageUrl": image_url,
                "thumbnailUrl": thumbnail_url or image_url,
                "duration": _frame_duration(frame),
                "castIds": [str(value) for value in frame.get("castIds", []) if str(value).strip()],
                "locationId": str(frame.get("locationId") or "").strip() or None,
                "propIds": [str(value) for value in frame.get("propIds", []) if str(value).strip()],
                "emotion": str(frame.get("emotion") or "").strip(),
                "dialogue": _frame_dialogue(frame),
                "videoPath": video_path or None,
                "videoUrl": video_url,
            }
        )

    cast = _build_entity_rows(
        project_dir,
        manifest.get("cast", []) if isinstance(manifest.get("cast"), list) else [],
        _graph_registry(graph, "cast"),
        entity_type="cast",
        id_key="castId",
        manifest_image_key="compositePath",
        graph_image_key="composite_path",
        timeline=timeline,
        timeline_key="castIds",
        remote_asset_urls=remote_asset_urls,
    )
    walkthrough_config = _featured_walkthrough_config(row)
    if apply_walkthrough_filter:
        selected_timeline = _filtered_by_ids(timeline, walkthrough_config["timelineFrameIds"])
        if selected_timeline:
            # Re-sequence + relabel by slot position. The public walkthrough
            # renders "Frame 01", "Frame 02", ... based on where the admin
            # placed each pick — the source project's frame index is ignored
            # so admins can curate any subset without exposing gaps.
            timeline = [
                {
                    **frame,
                    "sequence": index,
                    "label": f"Frame {index:03d}",
                }
                for index, frame in enumerate(selected_timeline, start=1)
            ]
        clip_source_timeline = _filtered_by_ids(timeline, walkthrough_config["clipFrameIds"])
        if not clip_source_timeline and not walkthrough_config["clipFrameIds"]:
            clip_source_timeline = timeline
        clip_timeline = [frame for frame in clip_source_timeline if frame.get("videoUrl")]
        selected_reference_cast = _filtered_by_ids(cast, walkthrough_config["referenceCastIds"])
    else:
        clip_timeline = [frame for frame in timeline if frame.get("videoUrl")]
        selected_reference_cast = cast
    locations = _build_entity_rows(
        project_dir,
        manifest.get("locations", []) if isinstance(manifest.get("locations"), list) else [],
        _graph_registry(graph, "locations"),
        entity_type="locations",
        id_key="locationId",
        manifest_image_key="primaryImagePath",
        graph_image_key="primary_image_path",
        timeline=timeline,
        timeline_key="locationId",
        remote_asset_urls=remote_asset_urls,
    )
    sublocation_rows = _build_entity_rows(
        project_dir,
        [],
        _graph_registry(graph, "sublocations"),
        entity_type="sublocation",
        id_key="locationId",
        manifest_image_key="primaryImagePath",
        graph_image_key="primary_image_path",
        timeline=timeline,
        timeline_key="locationId",
        remote_asset_urls=remote_asset_urls,
    )
    sublocation_graph = _graph_registry(graph, "sublocations")
    for row in sublocation_rows:
        parent = sublocation_graph.get(row["id"]) if isinstance(sublocation_graph.get(row["id"]), dict) else {}
        parent_id = str(parent.get("parent_location_id") or parent.get("parentLocationId") or "").strip()
        if parent_id:
            row["parentLocationId"] = parent_id
        row["isSublocation"] = True
    locations = locations + sublocation_rows
    props = _build_entity_rows(
        project_dir,
        manifest.get("props", []) if isinstance(manifest.get("props"), list) else [],
        _graph_registry(graph, "props"),
        entity_type="props",
        id_key="propId",
        manifest_image_key="imagePath",
        graph_image_key="image_path",
        timeline=timeline,
        timeline_key="propIds",
        remote_asset_urls=remote_asset_urls,
    )
    if apply_walkthrough_filter:
        selected_reference_locations = _filtered_by_ids(locations, walkthrough_config["referenceLocationIds"])
        selected_reference_props = _filtered_by_ids(props, walkthrough_config["referencePropIds"])
    else:
        selected_reference_locations = locations
        selected_reference_props = props

    overview_video_url = _first_media_url(
        project_dir,
        _overview_video_candidates(manifest),
        allowed_suffixes=VIDEO_SUFFIXES,
        remote_asset_urls=remote_asset_urls,
    )
    if overview_video_url is None:
        overview_video_url = _first_remote_media_url(
            [str(frame.get("videoPath") or "").strip() or None for frame in frames],
            allowed_suffixes=VIDEO_SUFFIXES,
            remote_asset_urls=remote_asset_urls,
        )
    project_cover_image_url = _first_media_url(
        project_dir,
        _cover_image_candidates(manifest, cover_meta),
        allowed_suffixes=IMAGE_SUFFIXES,
        remote_asset_urls=remote_asset_urls,
        remote_profile="cover",
    )
    override_url = _cover_override_public_url(walkthrough_config.get("coverImageOverride"))
    cover_image_url = override_url if (apply_walkthrough_filter and override_url) else project_cover_image_url

    project_title = str(
        row.get("title")
        or manifest.get("projectName")
        or graph.get("project", {}).get("title")
        or project_dir.name
    )
    summary = str(row.get("summary") or manifest.get("coverSummary") or "").strip()
    if not summary and pitch:
        summary = next((line.strip() for line in pitch.splitlines() if line.strip()), "")

    return {
        "version": 1,
        "source": "featured_demo_project",
        "sourceType": row.get("source_type"),
        "sourceProjectId": row.get("project_id") or project_dir.name,
        "projectPath": row.get("project_path"),
        "projectUlid": row.get("project_ulid"),
        "title": project_title,
        "summary": summary,
        "mediaStyle": manifest.get("mediaStyle") or graph.get("visual", {}).get("media_style") or "",
        "counts": {
            "cast": len(cast),
            "locations": len(locations),
            "props": len(props),
            "frames": len(timeline),
        },
        "entities": {"cast": cast, "locations": locations, "props": props},
        "timeline": timeline,
        "walkthrough": {
            "timelineFrameIds": [str(frame.get("id") or "") for frame in timeline],
            "clipFrameIds": [str(frame.get("id") or "") for frame in clip_timeline],
            "referenceCastIds": [str(entity.get("id") or "") for entity in selected_reference_cast],
            "referenceLocationIds": [str(entity.get("id") or "") for entity in selected_reference_locations],
            "referencePropIds": [str(entity.get("id") or "") for entity in selected_reference_props],
            "referenceCast": selected_reference_cast,
            "referenceLocations": selected_reference_locations,
            "referenceProps": selected_reference_props,
            "clips": clip_timeline,
            "savedConfig": walkthrough_config,
        },
        "overviewVideoUrl": overview_video_url,
        "coverImageUrl": cover_image_url,
        "projectCoverImageUrl": project_cover_image_url,
        "coverImageOverrideUrl": override_url,
        "posterUrl": timeline[0].get("imageUrl") if timeline else None,
    }


async def public_featured_demo_project(
    *,
    deps: GatewayPublicDependencies,
) -> dict[str, Any]:
    setting = await _fetch_featured_demo_setting(deps)
    if not setting:
        raise HTTPException(status_code=404, detail="featured_demo_project_not_configured")

    project_dir = _selected_demo_project_dir(setting, deps)
    if project_dir is None:
        return _build_minimal_demo_manifest(setting)
    if not project_dir.exists() or not (project_dir / "project_manifest.json").exists():
        await _hydrate_selected_demo_scaffold(setting, project_dir, deps)
    if not project_dir.exists() or not (project_dir / "project_manifest.json").exists():
        raise HTTPException(status_code=404, detail="featured_demo_project_artifacts_missing")
    return await _build_public_demo_manifest(setting, project_dir, deps)


async def build_admin_demo_media_pool(
    *,
    deps: GatewayPublicDependencies,
) -> dict[str, Any]:
    """Return the unfiltered featured-demo media pool for the admin config UI.

    Mirrors :func:`public_featured_demo_project` but skips the walkthrough
    filter pass and removes the public 12-frame cap so the Team Console can
    show every frame/clip/cast/location/prop the project actually contains.
    """
    setting = await _fetch_featured_demo_setting(deps)
    if not setting:
        raise HTTPException(status_code=404, detail="featured_demo_project_not_configured")

    project_dir = _selected_demo_project_dir(setting, deps)
    if project_dir is None:
        return {**_build_minimal_demo_manifest(setting), "walkthrough_config": _featured_walkthrough_config(setting)}
    if not project_dir.exists() or not (project_dir / "project_manifest.json").exists():
        await _hydrate_selected_demo_scaffold(setting, project_dir, deps)
    if not project_dir.exists() or not (project_dir / "project_manifest.json").exists():
        raise HTTPException(status_code=404, detail="featured_demo_project_artifacts_missing")
    pool = await _build_public_demo_manifest(
        setting,
        project_dir,
        deps,
        frame_limit=10_000,
        apply_walkthrough_filter=False,
    )
    pool["walkthrough_config"] = _featured_walkthrough_config(setting)
    return pool


async def public_featured_demo_file(
    requested_path: str,
    *,
    deps: GatewayPublicDependencies,
) -> FileResponse:
    setting = await _fetch_featured_demo_setting(deps)
    if not setting:
        raise HTTPException(status_code=404, detail="featured_demo_project_not_configured")
    project_dir = _selected_demo_project_dir(setting, deps)
    if project_dir is None:
        raise HTTPException(status_code=404, detail="featured_demo_project_file_unavailable")

    rel = _safe_candidate_rel(requested_path)
    if rel is None:
        raise HTTPException(status_code=400, detail="invalid_demo_file_path")
    target = _target_under_project(project_dir, rel)
    if target is None:
        raise HTTPException(status_code=403, detail="invalid_demo_file_path")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="demo_file_not_found")

    suffix = target.suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        is_demo_video = suffix in VIDEO_SUFFIXES and rel.startswith(DEMO_VIDEO_PREFIXES)
        is_silent_video = "silent" in target.name.lower()
        is_project_clip_video = suffix in VIDEO_SUFFIXES and rel.startswith(DEMO_CLIP_VIDEO_PREFIXES)
        if not ((is_demo_video and is_silent_video) or is_project_clip_video):
            raise HTTPException(status_code=403, detail="demo_file_type_not_allowed")
    return FileResponse(target)


async def public_featured_demo_cover_override(filename: str) -> FileResponse:
    """Serve a single admin-uploaded cover override image.

    Lives outside any project tree (under demo_overrides/) so the admin's
    cover-image choice never modifies the underlying project's assets.
    Filename validation is strict (alphanumeric + dot/dash/underscore only,
    no path separators) and the resolved path is reconfirmed to live under
    the overrides dir before serving.
    """
    target = cover_override_path(filename)
    if target is None:
        raise HTTPException(status_code=400, detail="invalid_cover_override_filename")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="cover_override_not_found")
    if target.suffix.lower() not in IMAGE_SUFFIXES:
        raise HTTPException(status_code=403, detail="cover_override_type_not_allowed")
    return FileResponse(target)


async def public_news_more_posts(
    limit: int = 20,
    *,
    deps: GatewayPublicDependencies,
) -> dict[str, Any]:
    try:
        rows = await deps.supabase_rest_select(
            "news_more_posts",
            {
                "select": (
                    "id,title,eyebrow,summary,body_html,code_block,code_language,"
                    "featured,sort_order,published_at,created_at,updated_at"
                ),
                "status": "eq.published",
                "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
                "limit": str(max(1, min(int(limit or 20), 100))),
            },
        )
    except HTTPException as exc:
        deps.gateway_log(
            logging.WARNING,
            "news_more_posts_unavailable",
            status_code=exc.status_code,
            detail=str(exc.detail)[:200],
        )
        return {"posts": []}
    return {"posts": [serialize_public_news_more_post(row) for row in rows]}


def register_gateway_public_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayPublicDependencies],
) -> None:
    @app.get("/api/news-more/posts")
    async def public_news_more_posts_route(limit: int = 20) -> dict[str, Any]:
        return await public_news_more_posts(limit, deps=deps_factory())

    @app.get("/api/demo/featured")
    async def public_featured_demo_project_route(response: Response) -> dict[str, Any]:
        response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=300"
        return await public_featured_demo_project(deps=deps_factory())

    @app.get("/api/demo/featured/file/{requested_path:path}")
    async def public_featured_demo_file_route(requested_path: str) -> FileResponse:
        return await public_featured_demo_file(requested_path, deps=deps_factory())

    @app.get("/api/demo/featured/override/cover/{filename}")
    async def public_featured_demo_cover_override_route(
        filename: str, response: Response
    ) -> FileResponse:
        response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=300"
        return await public_featured_demo_cover_override(filename)
