"""Pipeline visual standards — defaults applied at process boot.

Northstar (Morpheuswire.io.md location_reference_handler): SpatialLang is
**optional**. Product default is spatial **off** until Media3D outputs improve;
locations use the non-spatial bypass (base still → nano-banana grid).

Group B (location grid product) keeps spectrum 3×3 cut/tag for frame lookup.
Override any key explicitly via environment (``setdefault`` never clobbers).
"""

from __future__ import annotations

import os
from typing import Any


# Group B — location grid product
LOCATION_GRID_MODE_DEFAULT = "shot_spectrum_3x3"
# solid_lit Media3D skeleton OFF by default (spatial optional / inactive)
LOCATION_PREVIS_DEFAULT = "off"
LOCATION_PREVIS_LAYOUT_DEFAULT = "spectrum"
# When spatial is off, full prose density (no skeleton-first i2i)
LOCATION_PROMPT_DENSITY_DEFAULT = "full"
# Group A — SpatialLang preferred path OFF by default (optional until quality improves)
PREFERRED_SPATIAL_DEFAULT = "0"
SPATIAL_BACKEND_DEFAULT = "native3d"
REQUIRE_FRAME_SPATIAL_REFERENCE_DEFAULT = "0"
NATIVE3D_REQUIRED_DEFAULT = "0"


def _env_truthy(raw: str | None, *, default: bool = False) -> bool:
    text = str(raw if raw is not None else ("1" if default else "0")).strip().lower()
    if not text:
        return default
    return text not in {"0", "false", "no", "off"}


def preferred_spatial_on() -> bool:
    """True when preferred spatial path is enabled (after standards setdefault)."""
    ensure_pipeline_visual_standards()
    return _env_truthy(os.getenv("MORPHEUSWIRE_PREFERRED_SPATIAL"), default=False)


def native_spatial_required() -> bool:
    """Whether missing constructs/act frames are a blocking contract failure."""
    ensure_pipeline_visual_standards()
    try:
        from pipeline.graph.directional import scene_construction_bypassed

        if scene_construction_bypassed():
            return False
    except Exception:  # noqa: BLE001
        pass
    # Default must match NATIVE3D_REQUIRED_DEFAULT ("0"). It previously said
    # True, so correctness depended on ensure_pipeline_visual_standards()
    # having already stamped the env -- any caller that reached this before
    # standards were applied got "native3d required" on a product path where
    # spatial is optional and off.
    return _env_truthy(
        os.getenv("MORPHEUSWIRE_NATIVE3D_REQUIRED"),
        default=_env_truthy(NATIVE3D_REQUIRED_DEFAULT),
    )


def require_frame_spatial_reference() -> bool:
    """Whether Phase 5 may hard-fail on incomplete cam previs.

    False when scene construction is bypassed. When preferred spatial is off
    this defers to :func:`native_spatial_required`, which is False on the
    default product path -- so a normal spatial-off run can never hard-fail.
    It stays True only for the contradictory config where an operator
    explicitly sets NATIVE3D_REQUIRED=1 while spatial is disabled; blocking
    there is deliberate (see
    tests/test_engine_contract_freeze.py::test_ensure_frame_cam_previs_blocks_when_required_but_preferred_off).

    The previous docstring claimed "always False when preferred spatial is
    off", which the code never did; the wording is corrected rather than the
    behaviour, because the guard is intentional.
    """
    ensure_pipeline_visual_standards()
    try:
        from pipeline.graph.directional import scene_construction_bypassed

        if scene_construction_bypassed():
            return False
    except Exception:  # noqa: BLE001
        pass
    if not preferred_spatial_on():
        return native_spatial_required()
    return _env_truthy(
        os.getenv("MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE"),
        default=True,
    )


def ensure_pipeline_visual_standards() -> dict[str, str]:
    """Apply location-grid + frame-previs standards when env keys are unset.

    Returns the effective values (after setdefault) for logging/diagnostics.
    """
    pairs = (
        ("MORPHEUSWIRE_LOCATION_GRID_MODE", LOCATION_GRID_MODE_DEFAULT),
        ("MORPHEUSWIRE_LOCATION_PREVIS", LOCATION_PREVIS_DEFAULT),
        ("MORPHEUSWIRE_LOCATION_PREVIS_LAYOUT", LOCATION_PREVIS_LAYOUT_DEFAULT),
        ("MORPHEUSWIRE_LOCATION_PROMPT_DENSITY", LOCATION_PROMPT_DENSITY_DEFAULT),
        ("MORPHEUSWIRE_PREFERRED_SPATIAL", PREFERRED_SPATIAL_DEFAULT),
        ("MORPHEUSWIRE_SPATIAL_BACKEND", SPATIAL_BACKEND_DEFAULT),
        ("MORPHEUSWIRE_NATIVE3D_REQUIRED", NATIVE3D_REQUIRED_DEFAULT),
        (
            "MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE",
            REQUIRE_FRAME_SPATIAL_REFERENCE_DEFAULT,
        ),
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

    Batch path for Phase 5 when native spatial is active. Explicit bypass is
    non-blocking; disabling the preferred path while native3d is required is a
    contract failure reported as ``ok=False``.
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

        try:
            from pipeline.graph.directional import scene_construction_bypassed

            if scene_construction_bypassed():
                summary["ok"] = True
                summary["skipped_reason"] = "bypass"
                summary["missing_before"] = 0
                summary["written"] = 0
                return summary
        except Exception:  # noqa: BLE001
            pass

        if not preferred_spatial_on():
            # Spatial off is a deliberate product configuration, so this is a
            # clean skip (Morpheuswire.io.md:449 -- "skip SpatialLang BUILD +
            # act previs only") UNLESS the operator explicitly asked for
            # native3d, which is a contradictory config worth blocking on.
            # native_spatial_required() now defaults to NATIVE3D_REQUIRED_DEFAULT
            # ("0"), so the default product path returns ok=True here; before,
            # its default=True could report a failure nobody asked for.
            summary["ok"] = not native_spatial_required()
            summary["skipped_reason"] = "preferred_off"
            summary["missing_before"] = 0
            summary["written"] = 0
            if not summary["ok"]:
                summary["errors"].append(
                    "native3d is required but preferred spatial is disabled"
                )
            return summary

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
            try:
                from pipeline.spatial.act_frame import (
                    load_act_frame,
                    validate_act_frame_lineage,
                )

                frame = frames.get(fid)
                ref = getattr(frame, "act_frame", None) if frame is not None else None
                payload = load_act_frame(
                    project_dir,
                    frame_id=fid,
                    scene_id=str(getattr(frame, "scene_id", "") or ""),
                    beat_id=str(getattr(frame, "parent_beat_id", "") or ""),
                    ref=ref,
                )
                if payload is None or validate_act_frame_lineage(
                    project_dir, payload, ref=ref
                ):
                    return False
                p = project_dir / (payload.clean_pov_path or payload.pov_path)
                return p.is_file() and p.stat().st_size > 2048
            except Exception:  # noqa: BLE001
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
        summary["ok"] = len(still) == 0
        if still:
            summary["still_missing_sample"] = still[:12]
        return summary
    except Exception as exc:  # noqa: BLE001 - soft-fail
        summary["errors"].append(f"{type(exc).__name__}: {exc}")
        return summary


__all__ = [
    "LOCATION_GRID_MODE_DEFAULT",
    "LOCATION_PREVIS_DEFAULT",
    "LOCATION_PREVIS_LAYOUT_DEFAULT",
    "NATIVE3D_REQUIRED_DEFAULT",
    "LOCATION_PROMPT_DENSITY_DEFAULT",
    "PREFERRED_SPATIAL_DEFAULT",
    "REQUIRE_FRAME_SPATIAL_REFERENCE_DEFAULT",
    "ensure_frame_cam_previs",
    "ensure_pipeline_visual_standards",
    "native_spatial_required",
    "preferred_spatial_on",
    "require_frame_spatial_reference",
]
