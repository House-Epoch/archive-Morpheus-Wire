"""Export archive rows from packages + production_state, not NarrativeGraphV5."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.export_archives import ArchiveEntry
from pipeline.storyatom.packages import PackageRegistry, packages_available
from pipeline.storyatom.production_state import get_artifact, load_production_state


def package_export_entries(
    project_dir: Path | str,
    *,
    kinds: set[str],
) -> list[ArchiveEntry] | None:
    if not packages_available(project_dir):
        return None
    registry = PackageRegistry.load(project_dir)
    state = load_production_state(project_dir)
    entries: list[ArchiveEntry] = []
    index = 0
    for record in registry.iter_records():
        if record.kind not in kinds:
            continue
        index += 1
        cid = record.identity
        row = get_artifact(state, cid)
        if not row:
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
                    "imagePath": None,
                    "sourceRel": artifact or None,
                },
                path_key="imagePath",
            )
        )
    return entries
