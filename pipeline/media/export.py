"""Story-Atom-native deliverable assembly.

Provider work ends with rendered page and clip artifacts in Morpheus
production state. This module assembles those artifacts without consulting
the retired narrative graph v5.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipeline.project_runtime_config import (
    project_scopes_from_config,
    read_onboarding_config,
)
from pipeline.storyatom.adapter import map_scope
from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph
from pipeline.storyatom.packages import (
    LANE_LEGACY_GRAPH,
    LANE_LEGACY_PACKAGE,
    VIDEO_CONSUME_ALLOWED_GAP_KINDS,
    PackageReadError,
    resolve_package_authority,
)
from pipeline.storyatom.packages.clip_runtime import VIDEO_V2_SCHEMA
from pipeline.storyatom.packages.planner import COMPLETE, plan_packages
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
class VideoExportPlan:
    logical_ids: list[str]
    all_logical_ids: list[str]
    rels: list[str]
    ordered_frame_ids: list[str]
    partial: bool
    variant: str
    error: str = ""


@dataclass
class NativeExportReport:
    operation: str = "final_export"
    expected: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)
    cloud_exports: list[dict[str, Any]] = field(default_factory=list)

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
            "cloud_exports": self.cloud_exports,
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


def _comic_pages(
    sa: StoryAtomGraph,
    *,
    expected_authoring_revision: str | None = None,
) -> list[ComicPageRecord]:
    authority = resolve_package_authority(
        sa.project_dir,
        scope=map_scope("comic"),
        expected_authoring_revision=expected_authoring_revision,
    )
    if authority.registry is not None:
        records = sorted(
            authority.registry.of_kind("comic_page"),
            key=lambda record: (
                record.sequence is None,
                record.sequence if record.sequence is not None else 0,
                authority.registry.order.index(record.identity),
            ),
        )
        if records:
            planned = {
                item.identity: item
                for item in plan_packages(
                    sa.project_dir,
                    authority.registry,
                    kinds=["comic_page"],
                    state=sa.production,
                )
            }
            packaged: list[ComicPageRecord] = []
            for index, record in enumerate(records, start=1):
                package = record.package
                page_id = str(package.get("page_id") or record.identity)
                item = planned.get(record.identity)
                artifact = (
                    str(item.production.get("image_artifact_id") or "").strip()
                    if item is not None and item.readiness == COMPLETE
                    else ""
                )
                panels = package.get("panels") if isinstance(package.get("panels"), list) else []
                panel_ids = tuple(
                    str(panel.get("panel_id") or panel.get("frame_id") or "").strip()
                    for panel in panels
                    if isinstance(panel, dict)
                    and str(panel.get("panel_id") or panel.get("frame_id") or "").strip()
                )
                if not panel_ids:
                    panel_ids = tuple(
                        str(panel_id).strip()
                        for panel_id in package.get("panel_ids") or []
                        if str(panel_id or "").strip()
                    )
                packaged.append(
                    ComicPageRecord(
                        page_id=page_id,
                        scene_id=str(package.get("scene_id") or "").strip(),
                        number=int(record.sequence or index),
                        beat_ids=tuple(
                            dict.fromkeys(
                                str(panel.get("beat_id") or "").strip()
                                for panel in panels
                                if isinstance(panel, dict) and panel.get("beat_id")
                            )
                        ),
                        frame_ids=panel_ids,
                        media_artifact_id=artifact,
                    )
                )
            return packaged
        if authority.authoring_revision:
            raise PackageReadError(
                "current package handoff has no comic_page packages to export"
            )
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


async def _export_comic(
    sa: StoryAtomGraph,
    report: NativeExportReport,
    *,
    project_name: str,
    expected_authoring_revision: str | None = None,
) -> None:
    from pipeline.export_archives import (
        ExportArchiveError,
        assemble_comic_pages_zip,
        write_comic_pdf,
        zip_safe_name,
    )

    item_id = "export:comic"
    try:
        pages = _comic_pages(
            sa,
            expected_authoring_revision=expected_authoring_revision,
        )
    except PackageReadError as exc:
        error = f"{exc.code}: {exc}"
        sa.stamp_export("comic", status="failed", error=error)
        report.fail(item_id, error)
        return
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
        archive_content_hash=_hash(zip_path), archive_size_bytes=zip_path.stat().st_size,
        page_ids=[page.page_id for page in pages], error="",
    )
    report.rendered.extend([zip_rel, pdf_rel])
    report.completed.append(item_id)


def _v2_export_artifact(
    project_dir: Path,
    record: Any,
    item: Any | None,
) -> str:
    """Use the durable rendered clip stamp, even with an advisory QA warning.

    Pod scratch cannot authorize an export: an unstamped file may belong to a
    failed or superseded attempt and will disappear on replacement workers.
    """
    production = item.production if item is not None else {}
    stamped = str(production.get("video_artifact_id") or "").strip()
    if stamped:
        return stamped
    return ""


def _v2_export_rows(
    sa: StoryAtomGraph,
    scope: str,
    *,
    expected_authoring_revision: str | None = None,
) -> tuple[list[str], list[str]]:
    """Return logical v2 clip ids/artifacts in Story Atom package sequence."""
    authority = resolve_package_authority(
        sa.project_dir,
        scope=map_scope(scope),
        expected_authoring_revision=expected_authoring_revision,
        allowed_gap_kinds=VIDEO_CONSUME_ALLOWED_GAP_KINDS,
    )
    if authority.lane == LANE_LEGACY_GRAPH:
        return [], []
    registry = authority.registry
    if registry is None:
        return [], []
    records = [
        record
        for record in registry.clips_in_order()
        if str(record.package.get("schema") or "") == VIDEO_V2_SCHEMA
    ]
    if not records:
        if authority.lane != LANE_LEGACY_PACKAGE:
            raise PackageReadError(
                "current package handoff has no Video v2 clips to export"
            )
        return [], []
    planned = {
        item.identity: item
        for item in plan_packages(
            sa.project_dir,
            registry,
            kinds=["clip"],
            state=sa.production,
        )
    }
    ids: list[str] = []
    rels: list[str] = []
    for record in records:
        ids.append(record.identity)
        rels.append(
            _v2_export_artifact(sa.project_dir, record, planned.get(record.identity))
        )
    return ids, rels


def _plan_video_export(
    sa: StoryAtomGraph,
    scope: str,
    *,
    expected_authoring_revision: str | None = None,
    only_clip_ids: Sequence[str] | None = None,
) -> VideoExportPlan:
    """Resolve the clip files a film/trailer download will stitch."""
    empty = VideoExportPlan(
        logical_ids=[],
        all_logical_ids=[],
        rels=[],
        ordered_frame_ids=[],
        partial=False,
        variant="final",
    )
    try:
        logical_ids, v2_rels = _v2_export_rows(
            sa,
            scope,
            expected_authoring_revision=expected_authoring_revision,
        )
    except PackageReadError as exc:
        empty.error = f"{exc.code}: {exc}"
        return empty
    if logical_ids:
        all_logical_ids = list(logical_ids)
        partial = False
        if only_clip_ids is not None:
            requested = {
                str(clip_id or "").strip()
                for clip_id in only_clip_ids
                if str(clip_id or "").strip()
            }
            unknown = sorted(requested.difference(all_logical_ids))
            if unknown:
                empty.error = "partial export names unknown clips: " + ", ".join(unknown)
                return empty
            selected = [
                (clip_id, rel)
                for clip_id, rel in zip(logical_ids, v2_rels)
                if clip_id in requested
            ]
            if not selected:
                empty.error = "partial export requires at least one authored clip"
                return empty
            logical_ids = [clip_id for clip_id, _ in selected]
            v2_rels = [rel for _, rel in selected]
            partial = len(logical_ids) < len(all_logical_ids)
        present = [
            (clip_id, rel)
            for clip_id, rel in zip(logical_ids, v2_rels)
            if rel
        ]
        missing_ids = [clip_id for clip_id, rel in zip(logical_ids, v2_rels) if not rel]
        if missing_ids or not present:
            empty.all_logical_ids = all_logical_ids
            empty.logical_ids = [clip_id for clip_id, _ in present]
            empty.rels = [rel for _, rel in present]
            empty.error = "missing complete clips: " + ", ".join(missing_ids or ["all clips"])
            return empty
        logical_ids = [clip_id for clip_id, _ in present]
        rels = [rel for _, rel in present]
        ordered_frame_ids: list[str] = []
        for clip_id in logical_ids:
            row = sa.clip_plan_row_for(clip_id)
            if not isinstance(row, dict):
                continue
            ordered_frame_ids.extend(
                str(frame_id or "").strip()
                for frame_id in (row.get("frames_consumed") or row.get("frame_ids") or [])
                if str(frame_id or "").strip()
            )
        ordered_frame_ids = list(dict.fromkeys(ordered_frame_ids))
    else:
        partial = False
        all_logical_ids = []
        if only_clip_ids is not None:
            empty.error = "partial clip export requires Video v2 package authority"
            return empty
        # Legacy packages still use frame aliases as their historical export
        # ordering surface. V2 never does: its package sequence is authoritative.
        frames = sa.frames()
        missing_ids = [frame.cid for frame in frames if not sa.video_artifact(frame.cid)]
        if not frames or missing_ids:
            empty.all_logical_ids = [frame.cid for frame in frames]
            empty.logical_ids = [frame.cid for frame in frames if sa.video_artifact(frame.cid)]
            empty.rels = [sa.video_artifact(cid) for cid in empty.logical_ids]
            empty.error = "missing complete clips: " + ", ".join(missing_ids or ["all clips"])
            return empty
        rels = list(dict.fromkeys(sa.video_artifact(frame.cid) for frame in frames if sa.video_artifact(frame.cid)))
        ordered_frame_ids = [frame.cid for frame in frames]
        logical_ids = list(ordered_frame_ids)
    variant = "preview" if partial else ("final" if scope != "trailer" else "trailer")
    return VideoExportPlan(
        logical_ids=logical_ids,
        all_logical_ids=all_logical_ids,
        rels=rels,
        ordered_frame_ids=ordered_frame_ids,
        partial=partial,
        variant=variant,
    )


async def write_ephemeral_video_export(
    project_dir: Path | str,
    dest_dir: Path | str,
    *,
    scope: str,
    expected_authoring_revision: str | None = None,
    only_clip_ids: Sequence[str] | None = None,
) -> Path:
    """Stitch the film to ``dest_dir`` for a one-shot download. Do not persist."""
    from pipeline.ensemble.export_runtime import export_ordered_clips

    project_dir = Path(project_dir)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    def read_plan() -> VideoExportPlan:
        from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

        with story_atom_graph_read_scope():
            sa = open_story_atom_graph(project_dir)
            if not sa.ready:
                raise RuntimeError(f"Story Atom graph is unavailable for {project_dir}")
            return _plan_video_export(
                sa,
                scope,
                expected_authoring_revision=expected_authoring_revision,
                only_clip_ids=only_clip_ids,
            )

    plan = await asyncio.to_thread(read_plan)
    if plan.error:
        from pipeline.ensemble.export_runtime import ExportRuntimeError

        raise ExportRuntimeError(plan.error)
    missing_files = await _ensure_local(project_dir, plan.rels)
    if missing_files:
        from pipeline.ensemble.export_runtime import ExportRuntimeError

        raise ExportRuntimeError(
            "rendered clip files are unavailable: " + ", ".join(missing_files)
        )
    # FFmpeg assembly is CPU-bound and synchronous. Running it on the ASGI
    # event loop made the entire project sidecar appear frozen for the full
    # export duration (including progress/status reads from the same UI).
    result = await asyncio.to_thread(
        export_ordered_clips,
        project_dir,
        project_id=project_dir.name,
        ordered_clip_paths=[project_dir / rel for rel in plan.rels],
        variant=plan.variant,
        output_dir=dest_dir,
    )
    assembled = dest_dir / Path(result.artifact_id).name
    if not assembled.is_file():
        assembled = dest_dir / f"project_{project_dir.name}_{plan.variant}.mp4"
    return assembled


async def _export_video(
    sa: StoryAtomGraph,
    report: NativeExportReport,
    scope: str,
    *,
    expected_authoring_revision: str | None = None,
    only_clip_ids: Sequence[str] | None = None,
) -> None:
    item_id = f"export:{scope}"
    plan = _plan_video_export(
        sa,
        scope,
        expected_authoring_revision=expected_authoring_revision,
        only_clip_ids=only_clip_ids,
    )
    if plan.error:
        sa.stamp_export(scope, status="failed", error=plan.error)
        report.fail(item_id, plan.error)
        return

    missing_files = await _ensure_local(sa.project_dir, plan.rels)
    if missing_files:
        error = "rendered clip files are unavailable: " + ", ".join(missing_files)
        sa.stamp_export(scope, status="failed", error=error)
        report.fail(item_id, error)
        return
    sa.stamp_export(
        scope,
        artifact_id="",
        status="degraded" if plan.partial else "complete",
        ordered_frame_ids=plan.ordered_frame_ids,
        ordered_clip_ids=plan.logical_ids,
        ordered_clip_artifacts=plan.rels,
        partial=plan.partial,
        omitted_clip_ids=[
            clip_id for clip_id in plan.all_logical_ids if clip_id not in plan.logical_ids
        ],
        error="",
    )
    # Assembly is a browser download. The worker only records that clips are
    # ready; it must not write a stored final MP4 into the project or Storage.
    report.completed.append(item_id)


async def run_native_export(
    project_dir: Path | str,
    *,
    expected_authoring_revision: str | None = None,
    only_clip_ids: Sequence[str] | None = None,
) -> NativeExportReport:
    from pipeline.production.runs import production_director_enabled

    if production_director_enabled():
        from persistence.runtime import get_persistence_client
        from pipeline.production.output import ProductionOutput, ProductionOutputError
        from pipeline.storyatom.adapter import current_authoring_revision
        from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

        user_id = os.environ.get('MORPHEUSWIRE_CURRENT_USER_ID', '').strip()
        if not user_id:
            raise ProductionOutputError('Authenticated worker identity is required for director output')
        root = Path(project_dir)
        def current_revision():
            with story_atom_graph_read_scope():
                return current_authoring_revision(
                    root,
                    expected_authoring_revision=expected_authoring_revision or None,
                )
        revision = await asyncio.to_thread(current_revision)
        if not revision or expected_authoring_revision and expected_authoring_revision != revision:
            raise ProductionOutputError('Current authored revision is required for director output')
        service = ProductionOutput(get_persistence_client())
        identity = {'project_id': root.name, 'user_id': user_id}
        projection = await service.current(**identity, authoring_revision=revision, previews=False)
        scopes = project_scopes_from_config(read_onboarding_config(root))
        if projection is not None and any(scope in {"film", "short_story", "trailer"} for scope in scopes):
            if "trailer" in scopes:
                raise ProductionOutputError(
                    'Configured trailer export requires a current authored cut-to-clip lane binding'
                )
            if only_clip_ids is not None and list(only_clip_ids) != [row['id'] for row in projection['clips']]:
                raise ProductionOutputError('Final director output requires the entire accepted authored clip lane')
            report = NativeExportReport(expected=['export:images','export:storyboard','export:clips','export:film'])
            if 'comic' in scopes:
                report.expected.append('export:comic')
            for kind in ('images','storyboard','clips','film'):
                item_id = 'export:' + kind
                try:
                    with tempfile.TemporaryDirectory(prefix='ms_worker_export_') as scratch:
                        result = await service.export(**identity, projection=projection, kind=kind, destination=Path(scratch))
                    report.cloud_exports.append({'kind': kind, 'artifact': result['artifact'], 'manifest': result['manifest']})
                    report.completed.append(item_id)
                except ProductionOutputError as exc:
                    report.fail(item_id, str(exc))
            if 'comic' in scopes:
                sa = open_story_atom_graph(root)
                if not sa.ready:
                    report.fail('export:comic', 'current comic authoring graph is unavailable')
                else:
                    await _export_comic(sa, report, project_name=str(
                        read_onboarding_config(root).get('projectName') or root.name).strip(),
                        expected_authoring_revision=revision)
                    sa.save_production()
            return report
        if any(scope in {"film", "short_story", "trailer"} for scope in scopes):
            raise ProductionOutputError(
                'Current Director output is required for a durable film export'
            )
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
            await _export_comic(
                sa,
                report,
                project_name=project_name,
                expected_authoring_revision=expected_authoring_revision,
            )
        else:
            await _export_video(
                sa,
                report,
                scope,
                expected_authoring_revision=expected_authoring_revision,
                only_clip_ids=only_clip_ids,
            )
    sa.save_production()
    return report


__all__ = [
    "ComicPageRecord",
    "NativeExportReport",
    "VideoExportPlan",
    "run_native_export",
    "write_ephemeral_video_export",
]
