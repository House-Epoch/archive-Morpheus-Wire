"""D8 — Morpheus spatial tools: re-S-PLACE / re-S-CAM without full world rebuild.

Used by dual-approval agent tools and Studio dirty resolve. Soft-fail always
(Q-A / G-H8). Never invents MapCog world pins.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional, Sequence


def re_place_frames(
    project_dir: Path | str,
    graph: Any,
    *,
    frame_ids: Optional[Sequence[str]] = None,
    dual_approval: bool = True,
    approved: bool = False,
) -> dict[str, Any]:
    """Re-run place+camera for frames. Requires dual_approval unless approved=True."""
    if dual_approval and not approved:
        return {
            "ok": False,
            "error": "dual_approval_required",
            "message": "Confirm re-place before mutating spatial stamps (D8).",
            "kind": "place",
            "worldExported": False,
        }
    from pipeline.spatial.dirty import resolve_spatial_dirty

    result = resolve_spatial_dirty(
        project_dir,
        graph,
        kind="place",
        frame_ids=list(frame_ids) if frame_ids is not None else None,
        confirm_world=False,
    )
    result["tool"] = "spatial_re_place"
    result["dualApproval"] = True
    return result


def re_camera_frames(
    project_dir: Path | str,
    graph: Any,
    *,
    frame_ids: Optional[Sequence[str]] = None,
    dual_approval: bool = True,
    approved: bool = False,
) -> dict[str, Any]:
    """Re-run camera stamp only — never world BUILD."""
    if dual_approval and not approved:
        return {
            "ok": False,
            "error": "dual_approval_required",
            "message": "Confirm re-camera before mutating camera stamps (D8).",
            "kind": "camera",
            "worldExported": False,
        }
    from pipeline.spatial.dirty import resolve_spatial_dirty

    result = resolve_spatial_dirty(
        project_dir,
        graph,
        kind="camera",
        frame_ids=list(frame_ids) if frame_ids is not None else None,
        confirm_world=False,
    )
    result["tool"] = "spatial_re_camera"
    result["dualApproval"] = True
    assert result.get("worldExported") is False
    return result


__all__ = ["re_camera_frames", "re_place_frames"]
