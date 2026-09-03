from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from PIL import Image, ImageDraw, ImageFont

from media.image_formats import normalize_png_file
from web.sidecar_upload_helpers import record_cover_upload_meta, save_cover_upload_as_png


@dataclass(frozen=True)
class GatewayBridgeCoverDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    regenerate_project_cover: Callable[[str, Path], Awaitable[dict[str, Any]]]
    read_json_if_exists: Callable[[Path, Any], Any]
    phase_completion_state: Callable[[Path, dict[str, Any]], dict[int, bool]]
    get_assets_persistence: Callable[[Any], Any]
    touch_user_project_row: Callable[..., Awaitable[None]]
    now_utc: Callable[[], datetime]
    gateway_log: Callable[..., None]
    # Tests set True so regenerate finishes before the HTTP handler returns.
    # Production returns 202 the moment the job is queued.
    run_directory_jobs_inline: bool = False
    schedule_background: Callable[[Awaitable[Any]], Any] | None = None


_COVER_JOBS: set[asyncio.Task[Any]] = set()


def _schedule_cover_job(coro: Awaitable[Any]) -> asyncio.Task[Any]:
    task = asyncio.create_task(coro)
    _COVER_JOBS.add(task)
    task.add_done_callback(_COVER_JOBS.discard)
    return task


COVER_REDIRECT_CACHE_CONTROL = "private, max-age=3300"
COVER_PLACEHOLDER_CACHE_CONTROL = "private, max-age=300"
COVER_MIN_VALID_SIZE = 10240
COVER_PLACEHOLDERS = (
    "/storyboard-01.jpg",
    "/storyboard-02.jpg",
    "/storyboard-03.jpg",
    "/storyboard-04.jpg",
    "/storyboard-05.jpg",
    "/storyboard-06.jpg",
    "/timeline-01.jpg",
    "/timeline-02.jpg",
    "/timeline-03.jpg",
)


def placeholder_project_cover_url(project_id: str) -> str:
    seed = sum(ord(ch) for ch in str(project_id or "project"))
    return COVER_PLACEHOLDERS[seed % len(COVER_PLACEHOLDERS)]


def bridge_cover_is_valid(project_dir: Path) -> bool:
    cover_path = project_dir / "reports" / "project_cover.png"
    try:
        if not cover_path.exists() or not cover_path.is_file():
            return False
        if cover_path.stat().st_size >= COVER_MIN_VALID_SIZE:
            return True
        with Image.open(cover_path) as image:
            image.verify()
        return True
    except (OSError, ValueError):
        return False


async def normalize_stored_bridge_cover(
    project_id: str,
    project_dir: Path,
    persistence: Any,
    *,
    deps: GatewayBridgeCoverDependencies,
) -> bool:
    """Hydrate and repair a legacy cover whose extension and bytes disagree.

    Older image-provider responses could contain JPEG bytes at the canonical
    ``reports/project_cover.png`` path. On the first read from a fresh web pod,
    pull just that object, normalize it atomically, and replace the stored
    object before issuing a signed URL. Healthy local PNGs take the fast path.
    """
    rel_path = "reports/project_cover.png"
    cover_path = project_dir / rel_path
    if not cover_path.is_file():
        try:
            row = await persistence.get_asset_by_rel_path(project_id, rel_path)
            if not isinstance(row, dict):
                return False
            bucket = str(row.get("storage_bucket") or "").strip()
            object_path = str(row.get("storage_object_path") or "").strip()
            if not bucket or not object_path:
                return False
            content = await persistence.download_storage_object(bucket, object_path)
            cover_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=cover_path.parent,
                    prefix=f".{cover_path.name}.",
                    suffix=".download",
                    delete=False,
                ) as handle:
                    handle.write(content)
                    temp_path = Path(handle.name)
                os.replace(temp_path, cover_path)
                temp_path = None
            finally:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001 - signed-url fallback remains available
            deps.gateway_log(
                logging.WARNING,
                "bridge_cover_format_hydrate_failed",
                project_id=project_id,
                error=str(exc)[:300],
            )
            return False

    try:
        normalized = normalize_png_file(cover_path)
    except (OSError, ValueError) as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_cover_format_invalid",
            project_id=project_id,
            error=str(exc)[:300],
        )
        return False
    if not normalized:
        return False

    try:
        await persistence.ensure_asset_synced(
            project_dir,
            rel_path,
            local_path=cover_path,
            metadata={"source": "bridge_cover_format_repair", "status": "normalized_png"},
        )
    except Exception as exc:  # noqa: BLE001 - local FileResponse remains safe and correct
        deps.gateway_log(
            logging.WARNING,
            "bridge_cover_format_sync_failed",
            project_id=project_id,
            error=str(exc)[:300],
        )
        return False

    deps.gateway_log(
        logging.INFO,
        "bridge_cover_format_repaired",
        project_id=project_id,
        cover_path=str(cover_path),
    )
    return True


def bridge_cover_heal_allowed(project_dir: Path, *, deps: GatewayBridgeCoverDependencies) -> bool:
    manifest = deps.read_json_if_exists(project_dir / "project_manifest.json", {})
    if not isinstance(manifest, dict):
        manifest = {}
    phase4 = (manifest.get("phases") or {}).get("phase_4") or {}
    if isinstance(phase4, dict) and str(phase4.get("status") or "").strip().lower() == "complete":
        return True
    try:
        completion = deps.phase_completion_state(project_dir, manifest)
        if completion.get(4):
            return True
    except Exception:  # noqa: bare-except-ok
        pass
    # Story Atom package projects often never stamp phase_4 on the hydrate
    # scaffold. A cover sidecar or packaged cast refs still means the poster
    # is allowed to launch / heal instead of 204 / 409 forever.
    meta = project_dir / "reports" / "project_cover_meta.json"
    if meta.is_file():
        return True
    try:
        from pipeline.storyatom.packages import PackageRegistry, packages_available

        if packages_available(project_dir) and PackageRegistry.load(project_dir).of_kind(
            "cast_base", "cast_variant"
        ):
            return True
    except Exception:  # noqa: bare-except-ok
        pass
    return False


def bridge_cover_excerpt(project_dir: Path, *, deps: GatewayBridgeCoverDependencies) -> str:
    candidates = (
        project_dir / "reports" / "project_cover_meta.json",
        project_dir / "source_files" / "onboarding_config.json",
        project_dir / "creative_output" / "creative_output.md",
        project_dir / "creative_output" / "outline_skeleton.md",
    )
    meta = deps.read_json_if_exists(candidates[0], {})
    if isinstance(meta, dict) and isinstance(meta.get("summary"), str) and meta["summary"].strip():
        return meta["summary"].strip()
    onboarding = deps.read_json_if_exists(candidates[1], {})
    if isinstance(onboarding, dict):
        for key in ("extraDetails", "initialDescription", "logline", "synopsis"):
            value = str(onboarding.get(key) or "").strip()
            if value:
                return value
    for path in candidates[2:]:
        if not path.exists():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        cleaned: list[str] = []
        for line in text.splitlines():
            stripped = re.sub(r"^\s*(?:#+|\*\*|///+|//:|/:|\||[-*])\s*", "", line).strip(" *`")
            if len(stripped) >= 24:
                cleaned.append(stripped)
            if len(" ".join(cleaned)) > 320:
                break
        if cleaned:
            return " ".join(cleaned)[:620]
    return "A cinematic Morpheus Wire project is ready for review."


def _graph_nodes(value: Any, id_key: str) -> list[tuple[str, dict[str, Any]]]:
    """Read either the legacy registry or Story Atom's canonical node list."""
    if isinstance(value, dict):
        return [
            (str(node_id), node)
            for node_id, node in value.items()
            if isinstance(node, dict)
        ]
    if isinstance(value, list):
        return [
            (str(node.get(id_key) or node.get("id") or ""), node)
            for node in value
            if isinstance(node, dict) and (node.get(id_key) or node.get("id"))
        ]
    return []


def bridge_cover_entities(project_dir: Path, *, deps: GatewayBridgeCoverDependencies) -> list[dict[str, Any]]:
    from web.workspace_graph_data import load_workspace_graph_data

    graph = load_workspace_graph_data(project_dir)
    if not isinstance(graph, dict):
        return []
    # How often each cast member is actually drawn, so the cover leads with the
    # people the story is about rather than the first ids in the registry.
    counts: dict[str, int] = {}
    for frame in (graph.get("frames") or {}).values():
        if not isinstance(frame, dict):
            continue
        for subject in frame.get("subjects") or []:
            subject_id = str(subject or "").strip()
            if subject_id.startswith("cast_"):
                counts[subject_id] = counts.get(subject_id, 0) + 1
    entities: list[dict[str, Any]] = []
    for cast_id, node in _graph_nodes(graph.get("cast"), "cast_id"):
        identity = node.get("identity") if isinstance(node.get("identity"), dict) else {}
        entities.append(
            {
                "name": str(node.get("display_name") or node.get("name") or cast_id),
                "entityType": "cast",
                "frameCount": counts.get(str(cast_id), 0),
                "description": str(
                    node.get("description")
                    or identity.get("physical_description")
                    or identity.get("wardrobe_description")
                    or ""
                ).strip(),
            }
        )
    for location_id, node in _graph_nodes(graph.get("locations"), "location_id"):
        entities.append(
            {
                "name": str(node.get("name") or location_id),
                "entityType": "location",
                "frameCount": 0,
                "description": str(node.get("description") or node.get("atmosphere") or "").strip(),
            }
        )
    entities.sort(key=lambda item: (-int(item.get("frameCount") or 0), str(item.get("name") or "")))
    return entities[:3]


def bridge_cover_font(size: int, *, bold: bool = False) -> ImageFont.ImageFont:
    names = ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf") if bold else ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size=size)
        except Exception:  # noqa: bare-except-ok
            continue
    return ImageFont.load_default()


def bridge_cover_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    *,
    max_width: int,
    max_lines: int,
) -> list[str]:
    words = str(text or "").replace("\n", " ").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and len(words) > len(" ".join(lines).split()):
        lines[-1] = lines[-1].rstrip(".") + "..."
    return lines


def write_bridge_cover_fallback(project_dir: Path, payload: dict[str, Any]) -> Path:
    width, height = 1536, 2048
    image = Image.new("RGB", (width, height), (8, 11, 18))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(height - 1, 1)
        draw.line((0, y, width, y), fill=(int(9 + 30 * t), int(14 + 20 * t), int(24 + 36 * t)))

    accent = (94, 216, 255)
    warm = (255, 210, 138)
    draw.rectangle((78, 88, width - 78, height - 88), outline=(229, 237, 247), width=5)
    draw.rectangle((116, 126, width - 116, height - 126), outline=accent, width=2)
    draw.line((166, 346, width - 166, 346), fill=warm, width=4)
    draw.line((166, height - 374, width - 166, height - 374), fill=accent, width=4)

    title_font = bridge_cover_font(106, bold=True)
    body_font = bridge_cover_font(40)
    small_font = bridge_cover_font(30, bold=True)

    y = 430
    title = str(payload.get("projectName") or project_dir.name).strip().upper()
    for line in bridge_cover_lines(draw, title, title_font, max_width=width - 300, max_lines=4):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((width - (bbox[2] - bbox[0])) / 2, y), line, font=title_font, fill=(246, 250, 255))
        y += (bbox[3] - bbox[1]) + 18

    summary = str(payload.get("summary") or "").strip()
    y = max(y + 110, 1110)
    for line in bridge_cover_lines(draw, summary, body_font, max_width=width - 360, max_lines=8):
        draw.text((180, y), line, font=body_font, fill=(218, 228, 239))
        bbox = draw.textbbox((180, y), line, font=body_font)
        y += (bbox[3] - bbox[1]) + 12

    entity_names = " / ".join(
        str(item.get("name") or "").strip()
        for item in (payload.get("topEntities") or [])[:3]
        if item.get("name")
    )
    if entity_names:
        footer_y = height - 306
        for line in bridge_cover_lines(draw, entity_names.upper(), small_font, max_width=width - 320, max_lines=2):
            draw.text((180, footer_y), line, font=small_font, fill=(170, 226, 255))
            bbox = draw.textbbox((180, footer_y), line, font=small_font)
            footer_y += (bbox[3] - bbox[1]) + 10

    draw.text((180, height - 188), "MORPHEUS WIRE PROJECT COVER", font=small_font, fill=(116, 132, 150))
    cover_path = project_dir / "reports" / "project_cover.png"
    cover_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(cover_path, format="PNG", optimize=True)
    return cover_path


def write_bridge_cover_meta(
    project_dir: Path,
    payload: dict[str, Any],
    *,
    status: str,
    deps: GatewayBridgeCoverDependencies,
) -> None:
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    now = deps.now_utc().isoformat()
    summary_path = reports_dir / "project_cover_summary.md"
    meta_path = reports_dir / "project_cover_meta.json"
    summary_path.write_text(
        "\n".join(
            [
                "# Project Cover Summary",
                "",
                f"- Project: `{payload.get('projectName') or project_dir.name}`",
                "",
                str(payload.get("summary") or "").strip(),
                "",
            ]
        ),
        encoding="utf-8",
    )
    meta = dict(payload)
    meta.update(
        {
            "imagePath": "reports/project_cover.png",
            "summaryPath": "reports/project_cover_summary.md",
            "model": "local/bridge-fallback-poster",
            "generationStatus": status,
            "generatedAt": now,
        }
    )
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    manifest_path = project_dir / "project_manifest.json"
    manifest = deps.read_json_if_exists(manifest_path, {})
    if isinstance(manifest, dict):
        project = manifest.setdefault("project", {})
        if not isinstance(project, dict):
            project = {}
            manifest["project"] = project
        cover = {
            "imagePath": "reports/project_cover.png",
            "summaryPath": "reports/project_cover_summary.md",
            "metaPath": "reports/project_cover_meta.json",
            "summary": str(payload.get("summary") or "").strip(),
            "generationStatus": status,
            "generatedAt": now,
        }
        project["cover"] = cover
        project["coverImagePath"] = cover["imagePath"]
        project["coverSummaryPath"] = cover["summaryPath"]
        project["coverMetaPath"] = cover["metaPath"]
        tmp_path = manifest_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_path, manifest_path)


def build_bridge_cover_payload(project_dir: Path, *, deps: GatewayBridgeCoverDependencies) -> dict[str, Any]:
    manifest = deps.read_json_if_exists(project_dir / "project_manifest.json", {})
    onboarding = deps.read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {})
    if not isinstance(manifest, dict):
        manifest = {}
    if not isinstance(onboarding, dict):
        onboarding = {}
    return {
        "projectName": manifest.get("projectName") or onboarding.get("projectName") or project_dir.name,
        "mediaStyle": onboarding.get("mediaStyle") or "live_clear",
        "summary": bridge_cover_excerpt(project_dir, deps=deps),
        "tagline": "",
        "topEntities": bridge_cover_entities(project_dir, deps=deps),
    }


async def ensure_bridge_project_cover(
    project_id: str,
    owner_user_id: str,
    project_dir: Path,
    *,
    deps: GatewayBridgeCoverDependencies,
) -> bool:
    cover_path = project_dir / "reports" / "project_cover.png"
    sync_status = "existing"
    if not bridge_cover_is_valid(project_dir):
        if not bridge_cover_heal_allowed(project_dir, deps=deps):
            return False
        payload = build_bridge_cover_payload(project_dir, deps=deps)
        write_bridge_cover_fallback(project_dir, payload)
        write_bridge_cover_meta(project_dir, payload, status="healed_fallback", deps=deps)
        sync_status = "healed_fallback"
        deps.gateway_log(
            logging.INFO,
            "bridge_cover_auto_healed",
            project_id=project_id,
            cover_path=str(cover_path),
        )
    else:
        cover_meta = deps.read_json_if_exists(project_dir / "reports" / "project_cover_meta.json", {})
        if isinstance(cover_meta, dict):
            sync_status = str(cover_meta.get("generationStatus") or sync_status).strip() or sync_status

    persistence = deps.get_assets_persistence(None)
    if persistence is not None:
        # ensure_asset_synced() defaults to re-verifying the project row on
        # every call (see persistence/assets/core.py). Looping it over 4
        # files without _skip_ensure_project meant every /cover request
        # re-ran ensure_project() -- 2 Supabase round trips -- four times in
        # a row, observed live adding up to a ~20s hang on every cover load
        # (all cards falling back to the placeholder). Verify the project
        # row once up front instead, same pattern as the fix in
        # persistence/projects.py:ensure_project's own export-sync call.
        try:
            await persistence.ensure_project(project_dir)
        except Exception as exc:
            deps.gateway_log(
                logging.WARNING,
                "bridge_cover_heal_ensure_project_failed",
                project_id=project_id,
                error=str(exc)[:300],
            )
        for rel in (
            "reports/project_cover.png",
            "reports/project_cover_summary.md",
            "reports/project_cover_meta.json",
            "project_manifest.json",
        ):
            path = project_dir / rel
            if not path.exists() or not path.is_file():
                continue
            try:
                await persistence.ensure_asset_synced(
                    project_dir,
                    rel,
                    local_path=path,
                    metadata={"source": "bridge_cover_heal", "status": sync_status},
                    _skip_ensure_project=True,
                )
            except Exception as exc:
                deps.gateway_log(
                    logging.WARNING,
                    "bridge_cover_heal_sync_failed",
                    project_id=project_id,
                    rel_path=rel,
                    error=str(exc)[:300],
                )
    try:
        await deps.touch_user_project_row(
            owner_user_id,
            project_id,
            cover_image_url=f"/bridge/projects/{project_id}/cover?v={cover_path.stat().st_mtime_ns}",
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_cover_heal_project_row_patch_failed",
            project_id=project_id,
            error=str(exc)[:300],
        )
    return bridge_cover_is_valid(project_dir)


async def sync_bridge_project_cover_outputs(
    project_id: str,
    project_dir: Path,
    *,
    status: str,
    deps: GatewayBridgeCoverDependencies,
) -> None:
    persistence = deps.get_assets_persistence(None)
    if persistence is None:
        return
    for rel in (
        "reports/project_cover.png",
        "reports/project_cover_summary.md",
        "reports/project_cover_meta.json",
        "project_manifest.json",
    ):
        path = project_dir / rel
        if not path.exists() or not path.is_file():
            continue
        try:
            await persistence.ensure_asset_synced(
                project_dir,
                rel,
                local_path=path,
                metadata={"source": "bridge_project_cover", "status": status},
            )
        except Exception as exc:
            deps.gateway_log(
                logging.WARNING,
                "bridge_cover_sync_failed",
                project_id=project_id,
                rel_path=rel,
                status=status,
                error=str(exc)[:300],
            )


async def touch_bridge_project_cover_row(
    owner_user_id: str,
    project_id: str,
    image_url: str,
    *,
    cover_summary: str | None = None,
    cover_generation_status: str | None = None,
    deps: GatewayBridgeCoverDependencies,
    event_name: str,
) -> None:
    try:
        kwargs: dict[str, Any] = {"cover_image_url": image_url}
        summary: dict[str, Any] = {}
        if cover_summary is not None:
            summary["coverSummary"] = cover_summary
        if cover_generation_status:
            summary["coverGenerationStatus"] = cover_generation_status
        if summary:
            kwargs["manifest_summary"] = summary
        await deps.touch_user_project_row(
            owner_user_id,
            project_id,
            **kwargs,
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            event_name,
            project_id=project_id,
            error=str(exc)[:300],
        )


def bridge_project_cover_response(
    project_id: str,
    project_dir: Path,
    *,
    deps: GatewayBridgeCoverDependencies,
) -> dict[str, Any]:
    cover_path = project_dir / "reports" / "project_cover.png"
    meta = deps.read_json_if_exists(project_dir / "reports" / "project_cover_meta.json", {})
    meta = meta if isinstance(meta, dict) else {}
    image_url = f"/bridge/projects/{project_id}/cover?v={cover_path.stat().st_mtime_ns}"
    cover_summary = str(meta.get("summary") or "").strip() or None
    return {
        "applied": True,
        "projectId": project_id,
        "path": "reports/project_cover.png",
        "imageUrl": image_url,
        "coverImageUrl": image_url,
        "coverSummary": cover_summary,
        "generationStatus": meta.get("generationStatus"),
        "bytes": cover_path.stat().st_size,
    }


# Projects whose row has already been told a cover exists, so a hot dashboard
# cannot re-patch on every cover GET.
_cover_row_stamped: set[str] = set()
_COVER_ROW_STAMPED_MAX = 500


def reset_cover_row_stamp_memo() -> None:
    """Drop the per-process stamp memo (tests)."""
    _cover_row_stamped.clear()


def _remember_project_cover_url(
    project_id: str,
    owner_user_id: str,
    *,
    deps: GatewayBridgeCoverDependencies,
) -> None:
    """Record that this project has a cover, at most once per pod.

    Deliberately NOT awaited by the request: serving the image must not block
    on a database write. Deliberately versionless too -- a request-time token
    would differ on every GET, so each fetch would patch the row again AND
    hand the browser a new cache key for an image that never changed. The heal
    and upload paths stamp a real mtime when they run locally; this write only
    needs to answer "does a cover exist at all?" for row-only summaries.
    """
    if project_id in _cover_row_stamped:
        return
    _cover_row_stamped.add(project_id)
    if len(_cover_row_stamped) > _COVER_ROW_STAMPED_MAX:
        _cover_row_stamped.clear()
        _cover_row_stamped.add(project_id)

    async def _patch() -> None:
        try:
            await deps.touch_user_project_row(
                owner_user_id,
                project_id,
                cover_image_url=f"/bridge/projects/{project_id}/cover",
            )
        except Exception as exc:  # noqa: BLE001
            _cover_row_stamped.discard(project_id)
            deps.gateway_log(
                logging.WARNING,
                "bridge_cover_project_row_patch_failed",
                project_id=project_id,
                error=str(exc)[:300],
            )

    task = asyncio.create_task(_patch())
    _cover_row_patch_tasks.add(task)
    task.add_done_callback(_cover_row_patch_tasks.discard)


_cover_row_patch_tasks: set[asyncio.Task[None]] = set()


async def bridge_project_cover(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeCoverDependencies,
):
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    project_dir = await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    persistence = deps.get_assets_persistence(None)
    if persistence is not None:
        cover_was_normalized = await normalize_stored_bridge_cover(
            project_id,
            project_dir,
            persistence,
            deps=deps,
        )
        if cover_was_normalized:
            # Serve the repaired local bytes for this request. Even if the
            # best-effort Storage replacement failed, the browser receives a
            # real PNG rather than being redirected to the stale JPEG object.
            return FileResponse(
                project_dir / "reports" / "project_cover.png",
                media_type="image/png",
                headers={"Cache-Control": COVER_REDIRECT_CACHE_CONTROL},
            )
        try:
            signed_url = await persistence.get_signed_url_for_rel_path(
                project_dir,
                "reports/project_cover.png",
            )
            # The cover exists in Storage. Record that on the row so row-only
            # summaries (cold pod, project dir absent) and the dashboard's
            # listing fallback stop reporting "no cover" for a project that
            # demonstrably has one. Best-effort: serving the image must never
            # fail because the bookkeeping write did.
            _remember_project_cover_url(project_id, owner_user_id, deps=deps)
            return RedirectResponse(
                signed_url,
                status_code=307,
                headers={"Cache-Control": COVER_REDIRECT_CACHE_CONTROL},
            )
        except FileNotFoundError:
            pass
        except Exception as exc:
            deps.gateway_log(
                logging.WARNING,
                "bridge_cover_signed_url_failed",
                project_id=project_id,
                error=str(exc),
            )
        if await ensure_bridge_project_cover(project_id, owner_user_id, project_dir, deps=deps):
            try:
                signed_url = await persistence.get_signed_url_for_rel_path(
                    project_dir,
                    "reports/project_cover.png",
                )
                return RedirectResponse(
                    signed_url,
                    status_code=307,
                    headers={"Cache-Control": COVER_REDIRECT_CACHE_CONTROL},
                )
            except Exception as exc:
                deps.gateway_log(
                    logging.WARNING,
                    "bridge_cover_healed_signed_url_failed",
                    project_id=project_id,
                    error=str(exc),
                )

    if await ensure_bridge_project_cover(project_id, owner_user_id, project_dir, deps=deps):
        return FileResponse(
            project_dir / "reports" / "project_cover.png",
            headers={"Cache-Control": COVER_REDIRECT_CACHE_CONTROL},
        )

    deps.gateway_log(
        logging.INFO,
        "bridge_cover_missing",
        project_id=project_id,
    )
    return Response(status_code=204, headers={"Cache-Control": COVER_PLACEHOLDER_CACHE_CONTROL})


async def bridge_upload_project_cover(
    project_id: str,
    request: Request,
    file: UploadFile,
    *,
    deps: GatewayBridgeCoverDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    project_dir = await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    if file.content_type and not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=400,
            detail=f"Cover must be an image, got {file.content_type}",
        )

    data = await file.read()
    save_cover_upload_as_png(project_dir, data)
    record_cover_upload_meta(project_dir)
    if not bridge_cover_is_valid(project_dir):
        raise HTTPException(status_code=415, detail="Uploaded cover did not produce a valid image.")

    await sync_bridge_project_cover_outputs(project_id, project_dir, status="uploaded", deps=deps)
    response = bridge_project_cover_response(project_id, project_dir, deps=deps)
    await touch_bridge_project_cover_row(
        owner_user_id,
        project_id,
        str(response["coverImageUrl"]),
        cover_summary=response.get("coverSummary"),
        deps=deps,
        event_name="bridge_cover_upload_project_row_patch_failed",
    )
    deps.gateway_log(
        logging.INFO,
        "bridge_cover_uploaded",
        project_id=project_id,
        bytes=response["bytes"],
    )
    return response


async def _finish_project_cover_regenerate(
    owner_user_id: str,
    project_id: str,
    project_dir: Path,
    *,
    deps: GatewayBridgeCoverDependencies,
) -> dict[str, Any]:
    """Hydrate project data, pick a random SA narrative, render the poster."""
    result: dict[str, Any] = {}
    fallback_reason = ""
    try:
        result = await deps.regenerate_project_cover(project_id, project_dir) or {}
    except Exception as exc:
        fallback_reason = str(exc)[:500]
        deps.gateway_log(
            logging.WARNING,
            "bridge_cover_regenerate_failed_writing_fallback",
            project_id=project_id,
            error=fallback_reason,
        )

    if not bridge_cover_is_valid(project_dir):
        payload = build_bridge_cover_payload(project_dir, deps=deps)
        write_bridge_cover_fallback(project_dir, payload)
        write_bridge_cover_meta(project_dir, payload, status="regenerate_fallback", deps=deps)
        result = {
            **result,
            "generationStatus": "regenerate_fallback",
            "generationError": fallback_reason or "regenerate_missing_valid_output",
        }

    status = str(result.get("generationStatus") or "").strip() or "generated"
    await sync_bridge_project_cover_outputs(project_id, project_dir, status=status, deps=deps)
    response = bridge_project_cover_response(project_id, project_dir, deps=deps)
    if result.get("generationStatus") and not response.get("generationStatus"):
        response["generationStatus"] = result.get("generationStatus")
    await touch_bridge_project_cover_row(
        owner_user_id,
        project_id,
        str(response["coverImageUrl"]),
        cover_summary=response.get("coverSummary"),
        cover_generation_status=str(response.get("generationStatus") or status),
        deps=deps,
        event_name="bridge_cover_regenerate_project_row_patch_failed",
    )

    deps.gateway_log(
        logging.INFO,
        "bridge_cover_regenerated",
        project_id=project_id,
        status=str(response.get("generationStatus") or result.get("generationStatus") or ""),
        narrative_id=str(result.get("narrativeId") or ""),
    )
    return response


async def bridge_regenerate_project_cover(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeCoverDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    project_dir = await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    # Cover art is built FROM the project's reference media -- the poster prompt
    # feeds on approved cast states, location plates and props (see
    # pipeline/project_cover.project_cover_reference_image_paths). Before
    # references render there is nothing to compose from, so a "regenerate"
    # could only ever produce the generic fallback poster and would bill the
    # user for it. Refuse with a reason the studio can show verbatim instead of
    # silently handing back the same placeholder.
    if not bridge_cover_heal_allowed(project_dir, deps=deps):
        raise HTTPException(
            status_code=409,
            detail=(
                "Cover art needs your project's reference images. "
                "Progress the project further to unlock cover generation — "
                "once entity references finish rendering you can generate a cover."
            ),
        )

    existing_meta = deps.read_json_if_exists(project_dir / "reports" / "project_cover_meta.json", {})
    existing_summary = None
    if isinstance(existing_meta, dict):
        existing_summary = str(existing_meta.get("summary") or "").strip() or None
    existing_url = f"/bridge/projects/{project_id}/cover"
    cover_file = project_dir / "reports" / "project_cover.png"
    if cover_file.exists():
        existing_url = f"{existing_url}?v={cover_file.stat().st_mtime_ns}"

    await touch_bridge_project_cover_row(
        owner_user_id,
        project_id,
        existing_url,
        cover_summary=existing_summary,
        cover_generation_status="queued",
        deps=deps,
        event_name="bridge_cover_regenerate_queued_row_patch_failed",
    )

    queued = {
        "accepted": True,
        "applied": False,
        "projectId": project_id,
        "path": "reports/project_cover.png",
        "imageUrl": existing_url,
        "coverImageUrl": existing_url,
        "coverSummary": existing_summary,
        "generationStatus": "queued",
    }

    if deps.run_directory_jobs_inline:
        finished = await _finish_project_cover_regenerate(
            owner_user_id,
            project_id,
            project_dir,
            deps=deps,
        )
        return {**finished, "accepted": True}

    scheduler = deps.schedule_background or _schedule_cover_job
    scheduler(
        _finish_project_cover_regenerate(
            owner_user_id,
            project_id,
            project_dir,
            deps=deps,
        )
    )
    deps.gateway_log(
        logging.INFO,
        "bridge_cover_regenerate_queued",
        project_id=project_id,
    )
    return queued


def register_gateway_bridge_cover_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayBridgeCoverDependencies],
) -> None:
    @app.get("/bridge/projects/{project_id}/cover")
    async def bridge_project_cover_route(project_id: str, request: Request):
        return await bridge_project_cover(project_id, request, deps=deps_factory())

    @app.post("/bridge/projects/{project_id}/cover")
    async def bridge_upload_project_cover_route(
        project_id: str,
        request: Request,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        return await bridge_upload_project_cover(project_id, request, file, deps=deps_factory())

    @app.post("/bridge/projects/{project_id}/cover/regenerate")
    async def bridge_regenerate_project_cover_route(project_id: str, request: Request):
        from fastapi.responses import JSONResponse

        result = await bridge_regenerate_project_cover(project_id, request, deps=deps_factory())
        status_code = 202 if result.get("generationStatus") == "queued" else 200
        return JSONResponse(status_code=status_code, content=result)
