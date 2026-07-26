"""Native spatial handoff after graph construction.

The preferred product path is packaged and in-process: compile location
constructs, solve exact authored frame acts, render clean previs, persist hashes.
Text-only shells exist only for an explicitly selected degraded mode.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("morpheuswire.spatial.preferred_path")


def preferred_spatial_enabled() -> bool:
    """Whether SpatialLang world/act/Media3D path is active.

    Default **off** (northstar optional spatial). Enable with
    ``MORPHEUSWIRE_PREFERRED_SPATIAL=1`` (and typically
    ``MORPHEUSWIRE_LOCATION_PREVIS=solid_lit`` for location skeletons).
    """
    try:
        from pipeline.spatial.runtime_defaults import ensure_pipeline_visual_standards

        ensure_pipeline_visual_standards()
    except Exception:  # noqa: BLE001
        pass
    raw = (os.getenv("MORPHEUSWIRE_PREFERRED_SPATIAL") or "0").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _frame_ids(graph: Any) -> list[str]:
    frames = getattr(graph, "frames", None) or {}
    if not isinstance(frames, dict):
        return []
    order = list(getattr(graph, "frame_order", None) or [])
    ordered = [fid for fid in order if fid in frames]
    ordered.extend(fid for fid in frames if fid not in set(ordered))
    return [str(fid) for fid in ordered]


def ensure_fcw_shell_act_frames(
    project_dir: Path | str,
    graph: Any,
    *,
    only_missing: bool = True,
    save_graph: bool = True,
) -> dict[str, Any]:
    """Write act_frame.json shells from FrameNode fields for frames lacking stamps.

    This compatibility writer is used only in explicit degraded text-only mode.
    """
    from pipeline.spatial.act_frame import (
        ActFramePayload,
        attach_act_frame_ref_to_frame_node,
        load_act_frame,
        write_act_frame,
    )

    project_dir = Path(project_dir)
    written: list[str] = []
    skipped: list[str] = []
    warnings: list[str] = []

    frames = getattr(graph, "frames", None) or {}
    if not isinstance(frames, dict) or not frames:
        return {
            "written": 0,
            "skipped": 0,
            "frameIds": [],
            "warnings": ["no frames on graph"],
        }

    for frame_id in _frame_ids(graph):
        frame = frames.get(frame_id)
        if frame is None:
            continue
        scene_id = str(getattr(frame, "scene_id", "") or "").strip() or "scene"
        beat_id = str(
            getattr(frame, "parent_beat_id", None)
            or getattr(frame, "beat_id", None)
            or scene_id
        ).strip()

        existing_ref = getattr(frame, "act_frame", None)
        if only_missing:
            existing = load_act_frame(
                project_dir,
                scene_id=scene_id,
                beat_id=beat_id,
                frame_id=frame_id,
                ref=existing_ref,
            )
            if existing is not None and str(existing.source or "") == "native3d":
                skipped.append(frame_id)
                continue
            # Refresh only a previously degraded shell; never replace native lineage.
            if existing is not None and existing.source not in {
                "",
                "fcw_shell",
                "degraded_text_only",
                "draft",
                "manual",
            }:
                skipped.append(frame_id)
                continue

        cast_ids = list(getattr(frame, "cast_ids", None) or [])
        if not cast_ids:
            cast_ids = [
                str(getattr(c, "cast_id", "") or "")
                for c in (getattr(frame, "cast_visible", None) or [])
                if str(getattr(c, "cast_id", "") or "")
            ]
        prop_ids = list(getattr(frame, "prop_ids", None) or [])
        if not prop_ids:
            prop_ids = [
                str(getattr(p, "prop_id", "") or "")
                for p in (getattr(frame, "prop_visible", None) or [])
                if str(getattr(p, "prop_id", "") or "")
            ]

        cast_placement: list[dict[str, Any]] = []
        for cv in getattr(frame, "cast_visible", None) or []:
            cast_placement.append({
                "cast_id": str(getattr(cv, "cast_id", "") or ""),
                "screen_position": str(
                    getattr(cv, "position", None)
                    or getattr(cv, "screen_position", None)
                    or ""
                ),
                "depth": str(getattr(cv, "depth", "") or ""),
                "frame_role": str(
                    getattr(getattr(cv, "frame_role", None), "value", None)
                    or getattr(cv, "frame_role", "")
                    or ""
                ),
            })

        payload = ActFramePayload(
            frame_id=frame_id,
            beat_id=beat_id,
            scene_id=scene_id,
            camera_facing=str(getattr(frame, "camera_facing", "") or ""),
            camera={
                "facing": str(getattr(frame, "camera_facing", "") or ""),
                "setup": str(getattr(frame, "camera_setup", "") or ""),
                "movement": str(getattr(frame, "camera_movement", "") or ""),
            },
            cast_placement=cast_placement,
            shot_description=str(getattr(frame, "shot_description", "") or ""),
            lighting=str(getattr(frame, "lighting", "") or ""),
            emotion=str(getattr(frame, "emotion", "") or ""),
            background_visual_description=str(
                getattr(frame, "background_visual_description", "") or ""
            ),
            cast_ids=cast_ids,
            prop_ids=prop_ids,
            location_id=str(getattr(frame, "location_id", "") or ""),
            source="degraded_text_only",
            meta={
                "preferredPath": False,
                "degraded": True,
                "from": "stage2_graph_fields",
            },
        )
        try:
            ref = write_act_frame(
                project_dir,
                payload,
                scene_id=scene_id,
                beat_id=beat_id,
                frame_id=frame_id,
                project_id=project_dir.name,
            )
            attach_act_frame_ref_to_frame_node(frame, ref)
            written.append(frame_id)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{frame_id}: {type(exc).__name__}: {exc}")

    if save_graph and written:
        try:
            from pipeline.graph.store import GraphStore

            GraphStore(project_dir).save(graph)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"graph save after shells: {exc}")

    return {
        "written": len(written),
        "skipped": len(skipped),
        "frameIds": written,
        "skippedIds": skipped[:40],
        "warnings": warnings[:20],
    }


def run_preferred_spatial_path(
    project_dir: Path | str,
    *,
    graph: Any = None,
    run_gate_b: bool = True,
    ensure_shells: bool = True,
    force_mock_world: bool = False,
) -> dict[str, Any]:
    """Run the packaged native construct + exact act-frame handoff."""
    del run_gate_b
    project_dir = Path(project_dir)
    enabled = preferred_spatial_enabled()
    try:
        from pipeline.spatial.runtime_defaults import native_spatial_required

        required = native_spatial_required()
    except Exception:  # noqa: BLE001
        required = True
    summary: dict[str, Any] = {
        "enabled": enabled,
        "required": required,
        "backend": "native3d",
        "nativeGrounding": None,
        "gateB": None,
        "shells": None,
        "blocking": False,
    }
    if not enabled:
        summary.update({
            "ok": not required,
            "blocking": required,
            "skipped_reason": "MORPHEUSWIRE_PREFERRED_SPATIAL disabled",
        })
        return summary

    if graph is None:
        try:
            from pipeline.graph.store import GraphStore

            store = GraphStore(project_dir)
            graph = store.load() if store.exists() else None
        except Exception as exc:  # noqa: BLE001
            summary.update({
                "ok": False,
                "blocking": required,
                "skipped_reason": f"graph load failed: {exc}",
            })
            return summary
    if graph is None:
        summary.update({
            "ok": False,
            "blocking": required,
            "skipped_reason": "no narrative graph",
        })
        return summary

    if force_mock_world:
        if ensure_shells:
            summary["shells"] = ensure_fcw_shell_act_frames(
                project_dir, graph, only_missing=False, save_graph=True
            )
        summary.update({
            "ok": True,
            "blocking": False,
            "degraded": True,
            "skipped_reason": "explicit degraded mock/text-only mode",
        })
        return summary

    try:
        from pipeline.spatial.grounding_pipeline import run_native_grounding

        native = run_native_grounding(
            project_dir,
            graph=graph,
            save_graph=True,
            max_frames=0,
        )
        summary["nativeGrounding"] = native
        summary["gateB"] = {
            "ok": bool((native.get("constructs") or {}).get("ok")),
            "provider": "native3d",
            "world_version": (native.get("constructs") or {}).get("world_version"),
            "constructs": (native.get("constructs") or {}).get("written", 0),
        }
    except Exception as exc:  # noqa: BLE001
        native = {
            "ok": False,
            "written": 0,
            "errors": [f"{type(exc).__name__}: {exc}"],
        }
        summary["nativeGrounding"] = native
        logger.exception("native spatial handoff failed")

    if not native.get("ok") and ensure_shells and not required:
        try:
            summary["shells"] = ensure_fcw_shell_act_frames(
                project_dir, graph, only_missing=True, save_graph=True
            )
        except Exception as exc:  # noqa: BLE001
            summary["shells"] = {
                "written": 0,
                "error": f"{type(exc).__name__}: {exc}",
            }

    summary["ok"] = bool(native.get("ok"))
    summary["blocking"] = bool(required and not summary["ok"])
    return summary

__all__ = [
    "ensure_fcw_shell_act_frames",
    "preferred_spatial_enabled",
    "run_preferred_spatial_path",
]
