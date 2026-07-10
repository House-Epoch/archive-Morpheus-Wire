"""D2 — Spatial backend selection (leaf | leaf_http | mapcog | mapcog_native).

``mapcog_native`` runs MapCog.ai directional_engine in-process via
``MORPHEUSWIRE_MAPCOG_REPO`` (no HTTP). Soft-fail to leaf when unavailable.
"""

from __future__ import annotations

import os
from typing import Any


def spatial_backend() -> str:
    """Spatial backend selector.

    Local quality default: ``mapcog_native``.
    Rollback: ``MORPHEUSWIRE_SPATIAL_BACKEND=leaf``.
    """
    raw = (
        os.getenv("MORPHEUSWIRE_SPATIAL_BACKEND")
        or os.getenv("SPATIAL_BACKEND")
        or "mapcog_native"
    ).strip().lower()
    if raw in {"leaf", "inprocess", "local"}:
        return "leaf"
    if raw in {"leaf_http", "http_leaf", "mapcog_leaf"}:
        return "leaf_http"
    if raw in {"mapcog_native", "native", "mapcog_local", "inproc_mapcog"}:
        return "mapcog_native"
    if raw in {"mapcog", "mapcog_full", "remote"}:
        return "mapcog"
    return "mapcog_native"


def resolve_spatial_backend(*, probe: bool = True) -> dict[str, Any]:
    """Return active backend after optional health probe.

    Soft-skip to leaf when configured remote/native is down (never block).
    """
    wanted = spatial_backend()
    result: dict[str, Any] = {
        "requested": wanted,
        "active": wanted,
        "softSkipped": False,
        "health": None,
    }
    if wanted == "leaf" or not probe:
        return result
    if wanted == "mapcog_native":
        try:
            from pipeline.spatial.native_mapcog import native_mapcog_available

            health = native_mapcog_available()
            result["health"] = health
            if not health.get("ok"):
                result["active"] = "leaf"
                result["softSkipped"] = True
        except Exception as exc:  # noqa: BLE001
            result["active"] = "leaf"
            result["softSkipped"] = True
            result["error"] = str(exc)[:200]
        return result
    try:
        from pipeline.spatial.mapcog_client import probe_health

        health = probe_health()
        result["health"] = health.to_dict()
        if not health.ok:
            result["active"] = "leaf"
            result["softSkipped"] = True
            result["softFail"] = health.soft_fail
    except Exception as exc:  # noqa: BLE001
        result["active"] = "leaf"
        result["softSkipped"] = True
        result["error"] = str(exc)[:200]
    return result


__all__ = ["resolve_spatial_backend", "spatial_backend"]
