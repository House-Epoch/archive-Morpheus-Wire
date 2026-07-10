"""Northstar P3 — preferred MapCog / act_frame path (soft-fail retained).

After Stage 1 topology + Stage 2 graph field fills, the product path prefers:

1. Gate B world construct when MapCog is healthy (or mock pin when not)
2. Per-frame act_frame stamps (MapCog place/cam when available)
3. Otherwise **FCW shells from FrameNode fields** so Phase 5 still has
   ``act_frame.json`` + stamp-ready camera_facing from the graph

Never hard-blocks the pipeline (Q-A / G-H8). See
``docs/LUCID_SUITE_ENGINE_NORTHSTAR.md`` §6 P3.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("morpheuswire.spatial.preferred_path")


def preferred_spatial_enabled() -> bool:
    try:
        from pipeline.spatial.runtime_defaults import ensure_pipeline_visual_standards

        ensure_pipeline_visual_standards()
    except Exception:  # noqa: BLE001
        pass
    raw = (os.getenv("MORPHEUSWIRE_PREFERRED_SPATIAL") or "1").strip().lower()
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

    Source ``fcw_shell`` — preferred soft path when MapCog acts did not stamp.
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
            if existing is not None and str(existing.source or "") in {
                "mapcog",
                "mapcog_live",
                "place_cam",
            }:
                skipped.append(frame_id)
                continue
            # Refresh shells when mapcog missing so graph fields win after Stage 2
            if existing is not None and existing.source not in {"", "fcw_shell", "draft", "manual"}:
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
            source="fcw_shell",
            meta={
                "preferredPath": True,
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
    """Preferred spatial path after Stage 2 graph fill (soft-fail).

    Steps:
      1. Load graph if needed
      2. Optionally run Gate B world+acts when not already approved/pinned
      3. Ensure FCW shell act_frames for any frame still without MapCog stamp
    """
    project_dir = Path(project_dir)
    summary: dict[str, Any] = {
        "enabled": preferred_spatial_enabled(),
        "gateB": None,
        "shells": None,
        "mapcogConfigured": False,
        "blocking": False,
    }
    if not summary["enabled"]:
        summary["skipped_reason"] = "MORPHEUSWIRE_PREFERRED_SPATIAL disabled"
        return summary

    try:
        from pipeline.spatial.gates import mapcog_configured, load_gate_state

        summary["mapcogConfigured"] = mapcog_configured()
    except Exception:
        pass

    if graph is None:
        try:
            from pipeline.graph.store import GraphStore

            store = GraphStore(project_dir)
            if store.exists():
                graph = store.load()
        except Exception as exc:  # noqa: BLE001
            summary["skipped_reason"] = f"graph load failed: {exc}"
            return summary

    if graph is None:
        summary["skipped_reason"] = "no narrative graph"
        return summary

    # Native MapCog grounding (in-process previs) when backend resolves to
    # mapcog_native — produces cam/plan PNGs + lead instructions for agents.
    try:
        from pipeline.spatial.backend import resolve_spatial_backend

        be = resolve_spatial_backend(probe=True)
        summary["spatialBackend"] = be
        if be.get("active") == "mapcog_native":
            from pipeline.spatial.grounding_pipeline import run_native_grounding

            # Full episode: no frame cap (was 40 — left most frames without cam previs).
            summary["nativeGrounding"] = run_native_grounding(
                project_dir,
                graph=graph,
                save_graph=True,
                max_frames=0,
            )
            # Reload graph after stamps
            try:
                from pipeline.graph.store import GraphStore

                store = GraphStore(project_dir)
                if store.exists():
                    graph = store.load()
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001
        summary["nativeGroundingError"] = str(exc)[:240]

    # Gate B when not already approved (preferred MapCog world pin)
    if run_gate_b:
        try:
            from pipeline.spatial.gates import (
                GATE_B_APPROVED,
                GATE_B_SKIPPED_SPATIAL,
                approve_graph_gate_b,
                load_gate_state,
            )

            state = load_gate_state(project_dir)
            gate_b = state.get("gateB") or {}
            status = str(gate_b.get("status") or "").strip().lower()
            if status not in {GATE_B_APPROVED, GATE_B_SKIPPED_SPATIAL, "approved"}:
                mode = "mock" if force_mock_world else None
                summary["gateB"] = approve_graph_gate_b(
                    project_dir,
                    graph=graph,
                    force_spatial_mode=mode,
                    run_acts=True,
                )
                # Reload graph — acts wave may have mutated it
                try:
                    from pipeline.graph.store import GraphStore

                    store = GraphStore(project_dir)
                    if store.exists():
                        graph = store.load()
                except Exception:
                    pass
            else:
                summary["gateB"] = {
                    "ok": True,
                    "skipped": True,
                    "status": status,
                    "note": "Gate B already settled",
                }
        except Exception as exc:  # noqa: BLE001
            summary["gateB"] = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "blocking": False,
            }
            logger.warning("preferred_path Gate B soft-failed: %s", exc)

    if ensure_shells:
        try:
            summary["shells"] = ensure_fcw_shell_act_frames(
                project_dir, graph, only_missing=True, save_graph=True
            )
        except Exception as exc:  # noqa: BLE001
            summary["shells"] = {
                "written": 0,
                "error": f"{type(exc).__name__}: {exc}",
            }
            logger.warning("preferred_path shells soft-failed: %s", exc)

    summary["ok"] = True
    return summary


__all__ = [
    "ensure_fcw_shell_act_frames",
    "preferred_spatial_enabled",
    "run_preferred_spatial_path",
]
