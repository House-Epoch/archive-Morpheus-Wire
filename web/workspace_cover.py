from __future__ import annotations

from pathlib import Path
from typing import Any

from web.workspace_state import load_json


_PROJECT_COVER_IMAGE_REL = "reports/project_cover.png"
_PROJECT_COVER_SUMMARY_REL = "reports/project_cover_summary.md"
_PROJECT_COVER_META_REL = "reports/project_cover_meta.json"


def _load_project_cover_meta(project_dir: Path) -> dict[str, Any]:
    meta = load_json(project_dir / "reports" / "project_cover_meta.json", {})
    return meta if isinstance(meta, dict) else {}


def _manifest_phase_complete(manifest: dict[str, Any], phase_number: int) -> bool:
    phases = manifest.get("phases") if isinstance(manifest, dict) else {}
    phase = (phases or {}).get(f"phase_{phase_number}") if isinstance(phases, dict) else None
    return isinstance(phase, dict) and str(phase.get("status") or "").strip().lower() == "complete"


def _manifest_project_cover(manifest: dict[str, Any]) -> dict[str, Any]:
    project = manifest.get("project") if isinstance(manifest, dict) else {}
    project = project if isinstance(project, dict) else {}
    cover = project.get("cover")
    cover = cover if isinstance(cover, dict) else {}
    return {
        "imagePath": cover.get("imagePath") or project.get("coverImagePath") or manifest.get("coverImagePath"),
        "summaryPath": cover.get("summaryPath") or project.get("coverSummaryPath") or manifest.get("coverSummaryPath"),
        "metaPath": cover.get("metaPath") or project.get("coverMetaPath") or manifest.get("coverMetaPath"),
        "summary": cover.get("summary") or project.get("coverSummary") or manifest.get("coverSummary"),
    }


def _project_cover_known(
    project_dir: Path,
    *,
    manifest: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> bool:
    if (project_dir / _PROJECT_COVER_IMAGE_REL).exists():
        return True
    cover_meta = _load_project_cover_meta(project_dir)
    if str(cover_meta.get("imagePath") or "").strip():
        return True
    if str(_manifest_project_cover(manifest).get("imagePath") or "").strip():
        return True
    if completion_state is not None:
        return bool(completion_state.get(4))
    return _manifest_phase_complete(manifest, 4)


def _project_cover_rel(
    project_dir: Path,
    *,
    manifest: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> str | None:
    cover_meta = _load_project_cover_meta(project_dir)
    manifest_cover = _manifest_project_cover(manifest)
    image_rel = (
        cover_meta.get("imagePath")
        or manifest_cover.get("imagePath")
        or _PROJECT_COVER_IMAGE_REL
    )
    if _project_cover_known(project_dir, manifest=manifest, completion_state=completion_state):
        return Path(str(image_rel)).as_posix().lstrip("./")
    return None
