"""Pipeline step_type catalog (G-H2) — re-export + job payload helpers.

Canonical list lives in :mod:`core.morpheuswire_contracts`. Prefer importing
from this module inside the pipeline/worker for a stable path
(``pipeline.steps.STEP_TYPES``).
"""

from __future__ import annotations

from typing import Any

from core.morpheuswire_contracts import (
    DEFAULT_STATUS_SUBSTEPS_BY_PHASE,
    STEP_TYPE_CATALOG,
    STEP_TYPES,
    is_known_step_type,
    normalize_step_type,
    step_type_meta,
    step_types_for_phase,
)


def attach_step_type(payload: dict[str, Any] | None, step_type: str, **extra: Any) -> dict[str, Any]:
    """Return a copy of *payload* with ``step_type`` set (job envelope helper)."""
    out = dict(payload or {})
    out["step_type"] = normalize_step_type(step_type)
    for key, value in extra.items():
        if value is not None:
            out[key] = value
    return out


def require_step_type(payload: dict[str, Any] | None) -> str:
    """Extract step_type from a job payload; empty string if missing (non-fatal)."""
    if not isinstance(payload, dict):
        return ""
    return normalize_step_type(
        payload.get("step_type") or payload.get("stepType") or ""
    )


__all__ = [
    "DEFAULT_STATUS_SUBSTEPS_BY_PHASE",
    "STEP_TYPE_CATALOG",
    "STEP_TYPES",
    "attach_step_type",
    "is_known_step_type",
    "normalize_step_type",
    "require_step_type",
    "step_type_meta",
    "step_types_for_phase",
]
