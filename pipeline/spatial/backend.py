"""Native spatial backend selection.

Production is packaged ``native3d``. Legacy MapCog/media3d selector names are
accepted as aliases during migration, but they resolve to the same in-process
provider and never probe a service or sibling checkout.
"""

from __future__ import annotations

import os
from typing import Any


def spatial_backend() -> str:
    raw = (
        os.getenv("MORPHEUSWIRE_SPATIAL_BACKEND")
        or os.getenv("SPATIAL_BACKEND")
        or "native3d"
    ).strip().lower()
    if raw in {"leaf", "degraded", "degraded_text_only", "text_only", "off"}:
        return "leaf"
    # Migration aliases all use the packaged Morpheuse provider. In particular,
    # mapcog_native no longer loads MORPHEUSWIRE_MAPCOG_REPO.
    if raw in {
        "native3d",
        "native",
        "inprocess",
        "local",
        "media3d_local",
        "media3d",
        "solid_lit",
        "packaged",
        "mapcog_native",
        "mapcog_local",
        "inproc_mapcog",
        "mapcog",
        "mapcog_full",
        "remote",
        "leaf_http",
        "http_leaf",
        "mapcog_leaf",
    }:
        return "native3d"
    return "native3d"


def resolve_spatial_backend(*, probe: bool = True) -> dict[str, Any]:
    wanted = spatial_backend()
    result: dict[str, Any] = {
        "requested": wanted,
        "active": wanted,
        "softSkipped": False,
        "health": None,
    }
    if wanted == "leaf":
        result["health"] = {
            "ok": True,
            "backend": "leaf",
            "degraded": True,
            "in_process": True,
        }
        return result
    if not probe:
        return result
    try:
        from pipeline.spatial.native_provider import native3d_health

        health = native3d_health()
        result["health"] = health
        if not health.get("ok"):
            result["active"] = "unavailable"
    except Exception as exc:  # noqa: BLE001
        result["active"] = "unavailable"
        result["health"] = {
            "ok": False,
            "backend": "native3d",
            "error": f"{type(exc).__name__}: {exc}"[:300],
        }
    return result


__all__ = ["resolve_spatial_backend", "spatial_backend"]
