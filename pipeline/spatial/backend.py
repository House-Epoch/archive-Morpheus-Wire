"""D2 — Spatial backend selection (leaf | leaf_http | mapcog).

Default remains in-process ``leaf`` so production is unchanged until MapCog
is deployed. ``leaf_http`` / ``mapcog`` soft-fail to leaf when health is down
(G-H8).
"""

from __future__ import annotations

import os
from typing import Any


def spatial_backend() -> str:
    """D7 default is ``mapcog`` (remote). Soft-fail to leaf when MapCog down.

    Rollback: ``MORPHEUSWIRE_SPATIAL_BACKEND=leaf``.
    """
    raw = (
        os.getenv("MORPHEUSWIRE_SPATIAL_BACKEND")
        or os.getenv("SPATIAL_BACKEND")
        or "mapcog"
    ).strip().lower()
    if raw in {"leaf", "inprocess", "local"}:
        return "leaf"
    if raw in {"leaf_http", "http_leaf", "mapcog_leaf"}:
        return "leaf_http"
    if raw in {"mapcog", "mapcog_full", "remote", ""}:
        return "mapcog"
    return "mapcog"


def resolve_spatial_backend(*, probe: bool = True) -> dict[str, Any]:
    """Return active backend after optional health probe.

    If configured backend is leaf_http/mapcog and MapCog is down → soft-skip
    to leaf (never block).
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
