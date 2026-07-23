"""Symbolic catalog families for Spatial3D (mapcog_v2).

Thin view over worldform symbol_index + native3d STRUCT_SHAPES — used by
Studio/docs and optional agent tooling without pulling full primer text.
"""

from __future__ import annotations

from typing import Any


def catalog_snapshot() -> dict[str, Any]:
    """Machine-readable catalog summary for Spatial3D health/debug."""
    from pipeline.spatial.native3d.vocab import STRUCT_SHAPES

    out: dict[str, Any] = {
        "struct_shapes": list(STRUCT_SHAPES),
        "struct_shape_count": len(STRUCT_SHAPES),
        "families": {
            "@": "scene / domain / plate",
            "+": "static / unique mesh",
            "&": "actor / mannequin",
            "^": "camera",
        },
        "unicode_sigils": {
            "⌂＠△": "@",
            "▣＋■": "+",
            "☺＆●": "&",
            "◎＾◉": "^",
        },
        "pcg_laws": [
            "outer_walls_enclose",
            "doors_open_inward",
            "hall_gap_fill",
            "open_floor_enclose",
            "stair_voids_multilevel",
            "auto_bathroom_ge4_rooms",
            "outer_windows",
            "balcony_entry",
        ],
    }
    try:
        from pipeline.spatial.worldform.form.symbol_index import build_symbol_index

        index = build_symbol_index()
        families = index.get("families") if isinstance(index, dict) else {}
        if isinstance(families, dict):
            out["family_counts"] = {
                k: len(v) if isinstance(v, (list, dict)) else 1 for k, v in families.items()
            }
    except Exception as exc:  # noqa: BLE001
        out["symbol_index_error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out


__all__ = ["catalog_snapshot"]
