"""Export archive rows from packages + production_state, not NarrativeGraphV5."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.export_archives import ArchiveEntry
from pipeline.storyatom.packages import (
    LANE_LEGACY_GRAPH,
    resolve_package_authority,
)
from pipeline.storyatom.packages.planner import COMPLETE, plan_packages
from pipeline.storyatom.production_state import get_artifact, load_production_state


def package_export_entries(
    project_dir: Path | str,
    *,
    kinds: set[str],
) -> list[ArchiveEntry] | None:
    authority = resolve_package_authority(project_dir)
    if authority.lane == LANE_LEGACY_GRAPH:
        return None
    registry = authority.registry
    if registry is None:
        return None
    state = load_production_state(project_dir)
    planned = {
        item.identity: item
        for item in plan_packages(project_dir, registry, kinds=kinds, state=state)
    }
    entries: list[ArchiveEntry] = []
    index = 0
    records = [record for record in registry.iter_records() if record.kind in kinds]
    if not records or not all(record.kind == "clip" for record in records):
        records.sort(
            key=lambda record: (
                record.sequence is None,
                record.sequence if record.sequence is not None else 0,
                registry.order.index(record.identity),
            )
        )
    # Clip sequence is container-local and may restart. Story Atom's package
    # manifest already places containers and their clips in authored order;
    # preserve it rather than manufacturing a global sort for the archive.
    for record in records:
        index += 1
        cid = record.identity
        item = planned.get(record.identity)
        row = item.production if item is not None else {}
        if registry.file_authoring_revision and (
            item is None or item.readiness != COMPLETE
        ):
            raise RuntimeError(
                f"{record.identity} is not current/complete for export: "
                f"{item.readiness if item is not None else 'unplanned'}"
            )
        if not row and not authority.authoring_revision:
            for alt in (
                record.package.get("frame_id"),
                record.package.get("page_id"),
                record.package.get("clip_id"),
            ):
                if alt:
                    row = get_artifact(state, str(alt))
                    if row:
                        cid = str(alt)
                        break
        artifact = str(
            row.get("image_artifact_id") or row.get("video_artifact_id") or ""
        ).strip()
        folder = {
            "frame": "frames",
            "comic_page": "pages",
            "clip": "clips",
            "cast_base": "cast",
            "cast_variant": "cast",
        }.get(record.kind, "media")
        ext = Path(artifact).suffix if artifact else (".mp4" if record.kind == "clip" else ".png")
        entries.append(
            ArchiveEntry(
                entry_name=f"{folder}/{index:03d}_{cid}{ext}",
                source_rel=artifact or None,
                row={
                    "sequence": index,
                    "id": cid,
                    "packageKind": record.kind,
                    "authoringRevision": authority.authoring_revision or None,
                    "imagePath": None,
                    "sourceRel": artifact or None,
                },
                path_key="imagePath",
            )
        )
    return entries
