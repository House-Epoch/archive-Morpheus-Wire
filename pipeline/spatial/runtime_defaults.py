"""Pipeline visual standards — defaults applied at process boot.

These are the production standards for location grids + frame cam previs so a
fresh deploy on ``dev`` does not require operator env flags.

Override any key explicitly via environment (``setdefault`` never clobbers).
"""

from __future__ import annotations

import os
from typing import Any


# Canonical product defaults (2026-07 spatial grounding R&D)
LOCATION_GRID_MODE_DEFAULT = "shot_spectrum_3x3"
LOCATION_PREVIS_DEFAULT = "solid_lit"
LOCATION_PROMPT_DENSITY_DEFAULT = "skeleton_first"
PREFERRED_SPATIAL_DEFAULT = "1"
SPATIAL_BACKEND_DEFAULT = "mapcog_native"


def ensure_pipeline_visual_standards() -> dict[str, str]:
    """Apply location-grid + frame-previs standards when env keys are unset.

    Returns the effective values (after setdefault) for logging/diagnostics.
    """
    pairs = (
        ("MORPHEUSWIRE_LOCATION_GRID_MODE", LOCATION_GRID_MODE_DEFAULT),
        ("MORPHEUSWIRE_LOCATION_PREVIS", LOCATION_PREVIS_DEFAULT),
        ("MORPHEUSWIRE_LOCATION_PROMPT_DENSITY", LOCATION_PROMPT_DENSITY_DEFAULT),
        ("MORPHEUSWIRE_PREFERRED_SPATIAL", PREFERRED_SPATIAL_DEFAULT),
        ("MORPHEUSWIRE_SPATIAL_BACKEND", SPATIAL_BACKEND_DEFAULT),
    )
    applied: dict[str, str] = {}
    for key, default in pairs:
        if not str(os.environ.get(key) or "").strip():
            os.environ[key] = default
        applied[key] = str(os.environ.get(key) or "").strip()
    return applied


def ensure_frame_cam_previs(
    project_dir: Any,
    graph: Any = None,
    *,
    frame_ids: list[str] | None = None,
    force: bool = False,
    save_graph: bool = True,
) -> dict[str, Any]:
    """Ensure solid-lit camera previs exists under ``frames/grounding/*_cam.png``.

    Batch path for Phase 5: generate any missing plates before frame composition
    so ``reference_images`` always includes the POV cam as slot 1.

    Soft-fail: returns a summary; never raises into the pipeline.
    """
    from pathlib import Path

    project_dir = Path(project_dir)
    summary: dict[str, Any] = {
        "ok": False,
        "missing_before": 0,
        "written": 0,
        "errors": [],
        "grounding_dir": str(project_dir / "frames" / "grounding"),
    }
    try:
        ensure_pipeline_visual_standards()
        if graph is None:
            from pipeline.graph.store import GraphStore

            store = GraphStore(project_dir)
            if not store.exists():
                summary["errors"].append("no narrative graph")
                return summary
            graph = store.load()

        order = list(getattr(graph, "frame_order", None) or [])
        frames = getattr(graph, "frames", None) or {}
        if not order and isinstance(frames, dict):
            order = list(frames.keys())
        want = list(frame_ids) if frame_ids else [str(f) for f in order if f in frames]
        if not want:
            summary["errors"].append("no frames")
            return summary

        gdir = project_dir / "frames" / "grounding"
        gdir.mkdir(parents=True, exist_ok=True)

        def _cam_ok(fid: str) -> bool:
            for name in (f"{fid}_cam.png", f"{fid}_cam_color.png"):
                p = gdir / name
                if p.is_file() and p.stat().st_size > 2048:
                    return True
            return False

        missing = [fid for fid in want if force or not _cam_ok(str(fid))]
        summary["missing_before"] = len(missing)
        summary["requested"] = len(want)
        if not missing:
            summary["ok"] = True
            summary["skipped_all_present"] = True
            return summary

        from pipeline.spatial.grounding_pipeline import run_native_grounding

        result = run_native_grounding(
            project_dir,
            graph=graph,
            frame_ids=[str(f) for f in missing],
            save_graph=save_graph,
            max_frames=0,  # unlimited — generate every missing plate
        )
        summary["native"] = {
            "ok": result.get("ok"),
            "written": result.get("written"),
            "errors": (result.get("errors") or [])[:12],
        }
        summary["written"] = int(result.get("written") or 0)
        still = [fid for fid in missing if not _cam_ok(str(fid))]
        summary["missing_after"] = len(still)
        summary["ok"] = len(still) == 0 or summary["written"] > 0
        if still:
            summary["still_missing_sample"] = still[:12]
        return summary
    except Exception as exc:  # noqa: BLE001 - soft-fail
        summary["errors"].append(f"{type(exc).__name__}: {exc}")
        return summary


__all__ = [
    "LOCATION_GRID_MODE_DEFAULT",
    "LOCATION_PREVIS_DEFAULT",
    "LOCATION_PROMPT_DENSITY_DEFAULT",
    "ensure_frame_cam_previs",
    "ensure_pipeline_visual_standards",
]
