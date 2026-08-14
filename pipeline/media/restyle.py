"""Restyle native production images without consulting an authored mirror."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from pipeline.handlers.models import RestyleImageInput
from pipeline.media.workflow import MediaWorkflowError, WorkflowReport
from pipeline.storyatom.graph_handle import open_story_atom_graph


async def run_media_restyle(
    project_dir: Path | str,
    *,
    handler: Any,
    only: Sequence[str] | None = None,
) -> WorkflowReport:
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise MediaWorkflowError(f"no Story Atom graph to restyle at {project_dir}")
    wanted = {str(item).strip() for item in (only or []) if str(item).strip()}
    by_path: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for cid, row in (sa.production.get("artifacts") or {}).items():
        if not isinstance(row, dict) or (wanted and str(cid) not in wanted):
            continue
        rel = str(row.get("image_artifact_id") or "").strip()
        if rel:
            by_path.setdefault(rel, []).append((str(cid), row))

    report = WorkflowReport(kind="media_restyle", stage="restyle")
    report.planned = list(by_path)
    if not by_path:
        report.notes.append("no production images are recorded for restyling")
        return report

    pictures = {picture.cid: picture for picture in sa.pictures()}
    page_ids = {
        str(page.get("cid") or "").strip()
        for page in sa.pages()
        if str(page.get("cid") or "").strip()
    }

    async with handler:
        for rel, records in by_path.items():
            source = sa.project_dir / rel
            if not source.is_file():
                report.fail(rel, "source image is not hydrated")
                continue
            staged = source.with_name(f"{source.stem}.restyled{source.suffix}")
            try:
                output = await handler.generate(
                    RestyleImageInput(
                        source_path=source,
                        output_path=staged,
                        media_style_prefix=sa.media_style_prefix,
                        media_style=sa.media_style,
                        asset_kind=str(records[0][1].get("kind") or "image"),
                        asset_id=records[0][0],
                    )
                )
                produced = Path(output.image_path) if getattr(output, "image_path", None) else None
                if produced is None or not produced.is_file():
                    raise MediaWorkflowError(getattr(output, "error", "restyle provider returned no image"))
                produced.replace(source)
                report.rendered.append(rel)
                for cid, row in records:
                    row["status"] = "complete"
                    row["media_style"] = sa.media_style
                    row["media_style_prefix"] = sa.media_style_prefix
                    if cid in pictures:
                        row["input_hash"] = sa.unit_input_hash(pictures[cid])
                    elif cid in page_ids:
                        row["input_hash"] = sa.page_input_hash(cid)
                    else:
                        # Reference hashes are owned by their native reference
                        # task. Absence is safer than retaining a provably old
                        # hash that would silently authorize another paid draw.
                        row.pop("input_hash", None)
            except Exception as exc:  # noqa: BLE001 - preserve original on failure
                staged.unlink(missing_ok=True)
                report.fail(rel, f"{type(exc).__name__}: {exc}")

    # Existing clips depict the old still/style. Keep their artifact pointer
    # for branch restore, but make the production status explicit so the next
    # native clip operation re-renders them.
    for cid, row in (sa.production.get("artifacts") or {}).items():
        if isinstance(row, dict) and (str(cid).startswith("video_") or row.get("video_artifact_id")):
            row["status"] = "stale"
    sa.save_production()
    return report


__all__ = ["run_media_restyle"]
