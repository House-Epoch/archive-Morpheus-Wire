"""Story-Atom-native deliverable assembly.

Provider work ends with rendered page and clip artifacts in Morpheus
production state. This module assembles those artifacts without consulting
the retired narrative graph v5.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipeline.project_runtime_config import project_scopes_from_config, read_onboarding_config
from pipeline.storyatom.adapter import map_scope
from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph
from pipeline.storyatom.packages.clip_runtime import VIDEO_V2_SCHEMA
from pipeline.storyatom.packages.registry import PackageRegistry
from pipeline.storyatom.production_state import artifact_rel


@dataclass(frozen=True, slots=True)
class ComicPageRecord:
    page_id: str
    scene_id: str
    number: int
    beat_ids: tuple[str, ...]
    frame_ids: tuple[str, ...]
    media_artifact_id: str


@dataclass
class NativeExportReport:
    operation: str = "final_export"
    expected: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)

    def fail(self, item_id: str, error: str) -> None:
        self.failed.append({"id": item_id, "error": str(error)})

    def to_dict(self) -> dict[str, object]:
        return {
            "operation": self.operation,
            "expected": self.expected,
            "completed": self.completed,
            "rendered": self.rendered,
            "skipped": self.skipped,
            "failed": self.failed,
        }


def _rel(project_dir: Path, path: Path) -> str:
    return path.relative_to(project_dir).as_posix()


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def _ensure_local(project_dir: Path, rels: list[str]) -> list[str]:
    """Hydrate only the exact media inputs needed for this assembly."""
    missing: list[str] = []
    persistence = None
    try:
        from persistence import get_assets_persistence
        persistence = get_assets_persistence()
    except Exception:
        persistence = None

    for rel in dict.fromkeys(item for item in rels if item):
        target = project_dir / rel
        if target.is_file() and target.stat().st_size > 0:
            continue
        data = None
        if persistence is not None:
            try:
                from pipeline.export_archives import read_project_export_asset
                data = await read_project_export_asset(project_dir, rel, persistence)
            except Exception:
                data = None
        if not data:
            missing.append(rel)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return missing


def _comic_pages(sa: StoryAtomGraph) -> list[ComicPageRecord]:
    pages: list[ComicPageRecord] = []
    for index, row in enumerate(sa.pages(), start=1):
        page_id = str(row.get("cid") or "").strip()
        if not page_id:
            continue
        panels = sa.panels_for_page(page_id)
        try:
            number = int(row.get("number") or row.get("ordinal") or index)
        except (TypeError, ValueError):
            number = index
        pages.append(
            ComicPageRecord(
                page_id=page_id,
                scene_id=str(row.get("scene_id") or "").strip(),
                number=number,
                beat_ids=tuple(dict.fromkeys(p.beat_id for p in panels if p.beat_id)),
                frame_ids=tuple(p.cid for p in panels),
                media_artifact_id=artifact_rel(sa.production, page_id, "image_artifact_id"),
            )
        )
    return pages


async def _export_comic(sa: StoryAtomGraph, report: NativeExportReport, *, project_name: str) -> None:
    from pipeline.export_archives import ExportArchiveError, assemble_comic_pages_zip, write_comic_pdf, zip_safe_name

    item_id = "export:comic"
    pages = _comic_pages(sa)
    missing_ids = [page.page_id for page in pages if not page.media_artifact_id]
    if not pages or missing_ids:
        error = "missing rendered pages: " + ", ".join(missing_ids or ["all pages"])
        sa.stamp_export("comic", status="failed", error=error)
        report.fail(item_id, error)
        return
    missing_files = await _ensure_local(sa.project_dir, [p.media_artifact_id for p in pages])
    if missing_files:
        error = "rendered page files are unavailable: " + ", ".join(missing_files)
        sa.stamp_export("comic", status="failed", error=error)
        report.fail(item_id, error)
        return

    safe = zip_safe_name(sa.project_dir.name, "project")
    export_dir = sa.project_dir / "comic" / "export"
    zip_path = export_dir / f"project_{safe}_comic_pages.zip"
    pdf_path = export_dir / f"project_{safe}_comic.pdf"
    try:
        await assemble_comic_pages_zip(sa.project_dir, pages, zip_path, project_id=sa.project_dir.name, project_name=project_name)
        write_comic_pdf(sa.project_dir, pages, pdf_path)
    except ExportArchiveError as exc:
        sa.stamp_export("comic", status="failed", error=str(exc)[:1000])
        report.fail(item_id, str(exc))
        return

    pdf_rel = _rel(sa.project_dir, pdf_path)
    zip_rel = _rel(sa.project_dir, zip_path)
    sa.stamp_export(
        "comic", artifact_id=pdf_rel, archive_artifact_id=zip_rel,
        content_hash=_hash(pdf_path), size_bytes=pdf_path.stat().st_size,
        page_ids=[page.page_id for page in pages], error="",
    )
    report.rendered.extend([zip_rel, pdf_rel])
    report.completed.append(item_id)


def _v2_export_rows(sa: StoryAtomGraph, scope: str) -> tuple[list[str], list[str]]:
    """Return logical v2 clip ids/artifacts in Story Atom package sequence."""
    try:
        registry = PackageRegistry.load(sa.project_dir, scope=map_scope(scope))
    except Exception:
        return [], []
    records = [
        record
        for record in registry.of_kind("clip")
        if str(record.package.get("schema") or "") == VIDEO_V2_SCHEMA
    ]
    if not records:
        return [], []
    records.sort(
        key=lambda record: (
            record.sequence is None,
            record.sequence if record.sequence is not None else 10**9,
            record.identity,
        )
    )
    ids: list[str] = []
    rels: list[str] = []
    for record in records:
        ids.append(record.identity)
        rel = artifact_rel(sa.production, record.identity, "video_artifact_id")
        if not rel:
            rel = artifact_rel(sa.production, str(record.package.get("clip_id") or ""), "video_artifact_id")
        rels.append(rel)
    return ids, rels


async def _export_video(sa: StoryAtomGraph, report: NativeExportReport, scope: str) -> None:
    from pipeline.ensemble.export_runtime import ExportRuntimeError, export_ordered_clips

    item_id = f"export:{scope}"
    logical_ids, v2_rels = _v2_export_rows(sa, scope)
    if logical_ids:
        missing_ids = [clip_id for clip_id, rel in zip(logical_ids, v2_rels) if not rel]
        if missing_ids:
            error = "missing complete clips: " + ", ".join(missing_ids)
            sa.stamp_export(scope, status="failed", error=error)
            report.fail(item_id, error)
            return
        rels = list(v2_rels)
        ordered_frame_ids = [frame.cid for frame in sa.frames()]
    else:
        # Legacy packages still use frame aliases as their historical export
        # ordering surface. V2 never does: its package sequence is authoritative.
        frames = sa.frames()
        missing_ids = [frame.cid for frame in frames if not sa.video_artifact(frame.cid)]
        if not frames or missing_ids:
            error = "missing complete clips: " + ", ".join(missing_ids or ["all clips"])
            sa.stamp_export(scope, status="failed", error=error)
            report.fail(item_id, error)
            return
        rels = list(dict.fromkeys(sa.video_artifact(frame.cid) for frame in frames if sa.video_artifact(frame.cid)))
        ordered_frame_ids = [frame.cid for frame in frames]

    missing_files = await _ensure_local(sa.project_dir, rels)
    if missing_files:
        error = "rendered clip files are unavailable: " + ", ".join(missing_files)
        sa.stamp_export(scope, status="failed", error=error)
        report.fail(item_id, error)
        return
    try:
        result = export_ordered_clips(
            sa.project_dir,
            project_id=sa.project_dir.name,
            ordered_clip_paths=[sa.project_dir / rel for rel in rels],
            variant="final" if scope != "trailer" else "trailer",
        )
    except ExportRuntimeError as exc:
        sa.stamp_export(scope, status="failed", error=str(exc)[:1000])
        report.fail(item_id, str(exc))
        return
    sa.stamp_export(
        scope,
        artifact_id=result.artifact_id,
        content_hash=result.content_hash,
        size_bytes=result.size_bytes,
        duration_seconds=result.duration_seconds,
        video_codec=result.video_codec,
        audio_codec=result.audio_codec,
        resolution=result.resolution,
        ordered_frame_ids=ordered_frame_ids,
        ordered_clip_ids=logical_ids,
        ordered_clip_artifacts=rels,
        error="",
    )
    (report.skipped if result.reused else report.rendered).append(result.artifact_id)
    report.completed.append(item_id)


async def run_native_export(project_dir: Path | str) -> NativeExportReport:
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise RuntimeError(f"Story Atom graph is unavailable for {Path(project_dir)}")
    config = read_onboarding_config(sa.project_dir)
    scopes = project_scopes_from_config(config)
    exportable = [scope for scope in scopes if scope in {"film", "short_story", "trailer", "comic"}]
    report = NativeExportReport(expected=[f"export:{scope}" for scope in exportable])
    project_name = str(config.get("projectName") or sa.project_dir.name).strip()
    for scope in exportable:
        if scope == "comic":
            await _export_comic(sa, report, project_name=project_name)
        else:
            await _export_video(sa, report, scope)
    sa.save_production()
    return report


__all__ = ["ComicPageRecord", "NativeExportReport", "run_native_export"]
