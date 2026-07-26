"""Shared export archive assembly for web routes and the terminal CLI.

One zip-assembly path serves both delivery surfaces: the Studio web routes
(which read assets from the local project dir with a Supabase storage
fallback) and the terminal envelope (which walks the project dir / graph-v5
directly, no web stack). Partial archives are never silent — every archive
embeds an index JSON recording each missing entry, and ``strict`` assembly
deletes the archive and raises instead of shipping a partial.
"""

from __future__ import annotations

import asyncio
import json
import re
import zipfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.ensemble.media_plan import (
    narrative_beat_order,
    timeline_selected_frame_ids,
)
from pipeline.graph.v5.models import NarrativeGraphV5, PageNode


class ExportArchiveError(RuntimeError):
    """An export archive or comic deliverable could not be assembled completely."""


AssetReader = Callable[[str | None], Awaitable[bytes | None]]

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".webm", ".m4v"})


def zip_safe_name(value: Any, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "").strip()).strip("._-")
    return (text or fallback)[:90]


def resolve_project_asset(project_dir: Path, rel_path: str | None) -> Path | None:
    """Normalize a project-relative ref (query strings stripped, URL schemes and
    path escapes rejected) and resolve it inside the project directory."""
    if not rel_path:
        return None
    normalized = Path(str(rel_path).split("?", 1)[0]).as_posix().lstrip("./")
    if not normalized or normalized.startswith(("http://", "https://", "data:", "blob:")):
        return None
    target = (Path(project_dir) / normalized).resolve()
    if not str(target).startswith(str(Path(project_dir).resolve())):
        return None
    return target


async def read_project_export_asset(
    project_dir: Path,
    rel_path: str | None,
    persistence: Any,
    *,
    should_persist_rel_path: Callable[[str], bool] | None = None,
    log_exception: Callable[..., None] | None = None,
) -> bytes | None:
    """Read one export asset: local project file first, Supabase storage fallback."""
    if not rel_path:
        return None
    normalized = Path(str(rel_path).split("?", 1)[0]).as_posix().lstrip("./")
    target = resolve_project_asset(project_dir, rel_path)
    if target is None:
        return None
    if target.exists() and target.is_file():
        return target.read_bytes()
    if persistence is None:
        return None
    if should_persist_rel_path is not None and not should_persist_rel_path(normalized):
        return None
    try:
        row = await persistence.get_asset_by_rel_path(Path(project_dir).name, normalized)
        if not row:
            return None
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        if not bucket or not object_path:
            return None
        return await persistence.download_storage_object(bucket, object_path)
    except Exception as exc:  # noqa: BLE001 - remote export fallback is advisory
        if log_exception is not None:
            log_exception(
                "FrameExport",
                "frame_export_asset_read_failed",
                exc,
                project_id=Path(project_dir).name,
                asset_path=normalized,
            )
        return None


def project_disk_reader(project_dir: Path) -> AssetReader:
    """Local-only asset reader for CLI/testbed archive assembly."""

    async def read(rel_path: str | None) -> bytes | None:
        target = resolve_project_asset(project_dir, rel_path)
        if target is not None and target.is_file():
            return target.read_bytes()
        return None

    return read


@dataclass(frozen=True)
class ArchiveEntry:
    """One planned archive member plus its index row.

    ``row`` should pre-seed ``path_key`` (with ``None``) when index key order
    matters; the assembler overwrites it with the entry name or ``None``.
    """

    entry_name: str
    source_rel: str | None
    row: dict[str, Any]
    path_key: str


@dataclass(frozen=True)
class ArchiveAssembly:
    archive_path: Path
    written: int
    rows: list[dict[str, Any]]
    missing: list[dict[str, Any]]


async def assemble_export_archive(
    archive_path: Path,
    entries: Sequence[ArchiveEntry],
    *,
    index_name: str,
    index_meta: dict[str, Any],
    count_key: str,
    rows_key: str,
    read_asset: AssetReader,
    strict: bool = False,
) -> ArchiveAssembly:
    """Write the archive plus an index JSON that accounts for every entry.

    ``strict`` deletes the archive and raises on any missing entry, so a
    partial deliverable never survives on disk; non-strict callers get the
    web-route behavior — missing entries are listed in the index.
    """
    rows: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    missing_names: list[str] = []
    written = 0
    archive_path = Path(archive_path)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for entry in entries:
            data = await read_asset(entry.source_rel)
            row = dict(entry.row)
            row[entry.path_key] = entry.entry_name if data else None
            rows.append(row)
            if not data:
                missing.append(row)
                missing_names.append(entry.entry_name)
                continue
            archive.writestr(entry.entry_name, data)
            written += 1
        archive.writestr(
            index_name,
            json.dumps(
                {
                    **index_meta,
                    "generatedAt": datetime.now(timezone.utc).isoformat(),
                    count_key: written,
                    "missingCount": len(missing),
                    rows_key: rows,
                    "missing": missing,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
        )
    if strict and missing:
        archive_path.unlink(missing_ok=True)
        raise ExportArchiveError(
            f"{archive_path.name} is missing {len(missing)} entries: "
            + ", ".join(missing_names)
        )
    return ArchiveAssembly(
        archive_path=archive_path, written=written, rows=rows, missing=missing
    )


# ── graph-v5 walkers (CLI/testbed parity with the web zip routes) ────────────


def _entry_ext(source_rel: str | None, allowed: frozenset[str], default: str) -> str:
    ext = Path(source_rel or "").suffix.lower()
    return ext if ext in allowed else default


def frame_image_entries(graph: NarrativeGraphV5) -> list[ArchiveEntry]:
    """Timeline-curated frame images in story order."""
    frames = {frame.frame_id: frame for frame in graph.frames}
    entries: list[ArchiveEntry] = []
    index = 0
    for beat in narrative_beat_order(graph):
        # Read BOTH slot representations: curation may write `frame_ids`
        # rather than `frames`, and reading only `frames` silently exported an
        # empty frames/ directory (see media_plan.timeline_selected_frame_ids).
        for frame_id in timeline_selected_frame_ids(beat):
            frame = frames.get(frame_id)
            if frame is None:
                continue
            index += 1
            source_rel = frame.image_artifact_id or None
            ext = _entry_ext(source_rel, IMAGE_EXTENSIONS, ".png")
            entries.append(
                ArchiveEntry(
                    entry_name=(
                        f"frames/{index:03d}_"
                        f"{zip_safe_name(frame.frame_id, f'frame_{index:03d}')}{ext}"
                    ),
                    source_rel=source_rel,
                    row={
                        "sequence": index,
                        "frameId": frame.frame_id,
                        "sceneId": frame.scene_id,
                        "beatId": frame.beat_id,
                        "cameraRole": frame.camera.role if frame.camera else "",
                        "imagePath": None,
                        "sourceImageRel": source_rel,
                    },
                    path_key="imagePath",
                )
            )
    return entries


def video_clip_entries(graph: NarrativeGraphV5) -> list[ArchiveEntry]:
    """Rendered beat clips in story order, deduplicated by source path."""
    clips = {clip.beat_id: clip for clip in graph.video_clips}
    seen_sources: set[str] = set()
    entries: list[ArchiveEntry] = []
    for index, beat in enumerate(narrative_beat_order(graph), start=1):
        clip = clips.get(beat.beat_id)
        source_rel = (clip.video_artifact_id if clip else "") or beat.clip.asset_ref
        if not source_rel or source_rel in seen_sources:
            continue
        seen_sources.add(source_rel)
        ext = _entry_ext(source_rel, VIDEO_EXTENSIONS, ".mp4")
        entries.append(
            ArchiveEntry(
                entry_name=(
                    f"clips/{index:03d}_"
                    f"{zip_safe_name(beat.beat_id, f'beat_{index:03d}')}{ext}"
                ),
                source_rel=source_rel,
                row={
                    "sequence": index,
                    "beatId": beat.beat_id,
                    "clipId": clip.clip_id if clip else beat.timeline_slot.clip_id,
                    "videoPath": None,
                    "sourceVideoRel": source_rel,
                    "duration": beat.duration_target,
                },
                path_key="videoPath",
            )
        )
    return entries


def comic_page_entries(pages: Sequence[PageNode]) -> list[ArchiveEntry]:
    """Rendered comic pages in supplied (reading) order."""
    entries: list[ArchiveEntry] = []
    for index, page in enumerate(pages, start=1):
        source_rel = page.media_artifact_id or None
        ext = _entry_ext(source_rel, IMAGE_EXTENSIONS, ".png")
        entries.append(
            ArchiveEntry(
                entry_name=(
                    f"pages/{index:03d}_"
                    f"{zip_safe_name(page.page_id, f'page_{index:03d}')}{ext}"
                ),
                source_rel=source_rel,
                row={
                    "sequence": index,
                    "pageId": page.page_id,
                    "sceneId": page.scene_id,
                    "number": page.number,
                    "beatIds": list(page.beat_ids),
                    "frameIds": list(page.frame_ids),
                    "pagePath": None,
                    "sourcePageRel": source_rel,
                },
                path_key="pagePath",
            )
        )
    return entries


def _load_graph(project_dir: Path) -> NarrativeGraphV5:
    path = Path(project_dir) / "graph" / "narrative_graph.v5.json"
    if not path.is_file():
        raise ExportArchiveError(f"graph-v5 checkpoint is missing: {path}")
    return NarrativeGraphV5.model_validate_json(path.read_text(encoding="utf-8"))


def build_frame_images_zip(
    project_dir: Path,
    archive_path: Path | None = None,
    *,
    graph: NarrativeGraphV5 | None = None,
    strict: bool = True,
) -> ArchiveAssembly:
    """CLI images-zip: timeline-curated frame images straight from the project dir."""
    project_dir = Path(project_dir)
    graph = graph if graph is not None else _load_graph(project_dir)
    entries = frame_image_entries(graph)
    if not entries:
        raise ExportArchiveError("no timeline-curated frames are available to archive")
    safe = zip_safe_name(graph.project.project_id, "project")
    target = Path(archive_path) if archive_path else (
        project_dir / "reports" / "exports" / f"{safe}_frame_images.zip"
    )
    return asyncio.run(
        assemble_export_archive(
            target,
            entries,
            index_name="frame_index.json",
            index_meta={
                "projectId": graph.project.project_id,
                "projectName": graph.project.title or graph.project.project_id,
            },
            count_key="imageCount",
            rows_key="frames",
            read_asset=project_disk_reader(project_dir),
            strict=strict,
        )
    )


def build_video_clips_zip(
    project_dir: Path,
    archive_path: Path | None = None,
    *,
    graph: NarrativeGraphV5 | None = None,
    strict: bool = True,
) -> ArchiveAssembly:
    """CLI clips-zip: rendered beat clips straight from the project dir."""
    project_dir = Path(project_dir)
    graph = graph if graph is not None else _load_graph(project_dir)
    entries = video_clip_entries(graph)
    if not entries:
        raise ExportArchiveError("no rendered video clips are available to archive")
    safe = zip_safe_name(graph.project.project_id, "project")
    target = Path(archive_path) if archive_path else (
        project_dir / "reports" / "exports" / f"{safe}_video_clips.zip"
    )
    return asyncio.run(
        assemble_export_archive(
            target,
            entries,
            index_name="clip_index.json",
            index_meta={
                "projectId": graph.project.project_id,
                "projectName": graph.project.title or graph.project.project_id,
            },
            count_key="clipCount",
            rows_key="clips",
            read_asset=project_disk_reader(project_dir),
            strict=strict,
        )
    )


async def assemble_comic_pages_zip(
    project_dir: Path,
    pages: Sequence[PageNode],
    archive_path: Path,
    *,
    project_id: str,
    project_name: str = "",
    empty_page_ids: Sequence[str] = (),
) -> ArchiveAssembly:
    """Strict comic pages zip; ``empty_page_ids`` are recorded (not silently lost)."""
    if not pages:
        raise ExportArchiveError("comic pages zip requires at least one rendered page")
    return await assemble_export_archive(
        Path(archive_path),
        comic_page_entries(pages),
        index_name="page_index.json",
        index_meta={
            "projectId": project_id,
            "projectName": project_name or project_id,
            "emptyPages": list(empty_page_ids),
        },
        count_key="pageCount",
        rows_key="pages",
        read_asset=project_disk_reader(Path(project_dir)),
        strict=True,
    )


def write_comic_pdf(
    project_dir: Path,
    pages: Sequence[PageNode],
    pdf_path: Path,
) -> Path:
    """Full-bleed-within-margins comic PDF: one US-Letter sheet per rendered page."""
    from PIL import Image

    from core.pdf_report import StandardReportPDF

    project_dir = Path(project_dir)
    if not pages:
        raise ExportArchiveError("comic PDF requires at least one rendered page")
    missing = [
        page.page_id
        for page in pages
        if not page.media_artifact_id
        or not (project_dir / page.media_artifact_id).is_file()
    ]
    if missing:
        raise ExportArchiveError("comic PDF is missing rendered pages: " + ", ".join(missing))
    pdf = StandardReportPDF()  # no title -> no running header over the art
    for page in pages:
        image_path = project_dir / page.media_artifact_id
        try:
            with Image.open(image_path) as image:
                width, height = image.size
        except OSError as exc:
            raise ExportArchiveError(f"page {page.page_id} image is unreadable: {exc}") from exc
        pdf.add_page()
        scale = min(pdf.epw / width, pdf.eph / height)
        draw_w = width * scale
        draw_h = height * scale
        pdf.image(
            str(image_path),
            x=pdf.l_margin + (pdf.epw - draw_w) / 2,
            y=pdf.t_margin + (pdf.eph - draw_h) / 2,
            w=draw_w,
            h=draw_h,
        )
    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(pdf_path))
    return pdf_path


__all__ = [
    "ArchiveAssembly",
    "ArchiveEntry",
    "AssetReader",
    "ExportArchiveError",
    "IMAGE_EXTENSIONS",
    "VIDEO_EXTENSIONS",
    "assemble_comic_pages_zip",
    "assemble_export_archive",
    "build_frame_images_zip",
    "build_video_clips_zip",
    "comic_page_entries",
    "frame_image_entries",
    "project_disk_reader",
    "read_project_export_asset",
    "resolve_project_asset",
    "video_clip_entries",
    "write_comic_pdf",
    "zip_safe_name",
]
