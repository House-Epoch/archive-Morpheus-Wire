"""Pipeline visual standards — defaults applied at process boot.

Northstar (docs/00-overview/Product Outline.md location_reference_handler): SpatialLang is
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


def scene_construction_bypassed() -> bool:
    """Scene construction is always bypassed.

    The SpatialLang / native3d previz lane shipped default-off and retired
    with the legacy narrative graphs (2026-09-03), so there is no construction
    pass left to run. Kept as a named predicate because several spatial
    helpers read it to decide whether a missing construct is a contract
    failure; the answer is now a constant.
    """
    return True


def native_spatial_required() -> bool:
    """Whether missing constructs/act frames are a blocking contract failure.

    Never: scene construction is bypassed, so nothing is owed a construct.
    """
    ensure_pipeline_visual_standards()
    return False


def require_frame_spatial_reference() -> bool:
    """Whether Phase 5 may hard-fail on incomplete cam previs.

    Never: scene construction is bypassed, so no frame is owed cam previs.
    """
    ensure_pipeline_visual_standards()
    return False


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
    """No-op: solid-lit camera previs retired with the native3d previz lane.

    Kept so the phase-5 call site and ``pipeline.spatial``'s re-export keep
    their shape. Reports the same clean bypass summary the explicit
    ``scene_construction_bypassed`` branch always produced.
    """
    from pathlib import Path

    ensure_pipeline_visual_standards()
    return {
        "ok": True,
        "missing_before": 0,
        "written": 0,
        "errors": [],
        "grounding_dir": str(Path(project_dir) / "frames" / "grounding"),
        "skipped_reason": "bypass",
    }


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
    "scene_construction_bypassed",
    "native_spatial_required",
    "preferred_spatial_on",
    "require_frame_spatial_reference",
]
