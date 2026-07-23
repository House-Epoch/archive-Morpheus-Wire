"""Native Gate A / Gate B state and local scene-scope drafts.

Persists lightweight gate state under::

    {project}/spatial/gates.json
    {project}/spatial/draft/{scene_id}/scope.json   # S0 draft metadata

Every scene Gate A approval creates a local S0 scope draft. Gate B compiles
content-addressed location constructs and, when requested, exact native acts.

Native-required failures block advancement. A mock pin is accepted only when
``force_spatial_mode='mock'`` explicitly requests degraded operation. No HTTP
client, external checkout, or process launcher exists on this path.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

logger = logging.getLogger("morpheuswire.spatial.gates")

GATES_FILENAME = "gates.json"
SCOPE_FILENAME = "scope.json"

# Gate A scene status
GATE_A_PENDING = "pending"
GATE_A_APPROVED = "approved"

# Serialized legacy field name: values now describe local native scope drafts.
SCOPE_NONE = "none"
SCOPE_DRAFT = "draft"
SCOPE_SKIPPED = "skipped"
SCOPE_STALE = "stale"
SCOPE_SUPERSEDED = "superseded"

# Gate B
GATE_B_PENDING = "pending"
GATE_B_APPROVED = "approved"
GATE_B_SKIPPED_SPATIAL = "skipped_spatial"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def gates_path(project_dir: Path | str) -> Path:
    return Path(project_dir) / "spatial" / GATES_FILENAME


def draft_scope_dir(project_dir: Path | str, scene_id: str) -> Path:
    safe = _safe_seg(scene_id) or "scene"
    return Path(project_dir) / "spatial" / "draft" / safe


def draft_scope_path(project_dir: Path | str, scene_id: str) -> Path:
    return draft_scope_dir(project_dir, scene_id) / SCOPE_FILENAME


def _safe_seg(value: str) -> str:
    text = (value or "").strip().replace("\\", "/").split("/")[-1]
    text = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in text)
    return text.strip("._") or ""


def _empty_state() -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "scenes": {},
        "gateB": {
            "status": GATE_B_PENDING,
            "approvedAt": None,
            "worldVersion": None,
            "spatialMode": "none",
            "warnings": [],
        },
    }


def load_gate_state(project_dir: Path | str) -> dict[str, Any]:
    path = gates_path(project_dir)
    if not path.is_file():
        return _empty_state()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return _empty_state()
    if not isinstance(raw, dict):
        return _empty_state()
    state = _empty_state()
    scenes = raw.get("scenes")
    if isinstance(scenes, dict):
        state["scenes"] = {
            str(k): dict(v) if isinstance(v, dict) else {} for k, v in scenes.items()
        }
    gate_b = raw.get("gateB") or raw.get("gate_b")
    if isinstance(gate_b, dict):
        state["gateB"].update({k: v for k, v in gate_b.items()})
    if "schemaVersion" in raw:
        state["schemaVersion"] = raw.get("schemaVersion") or 1
    return state


def save_gate_state(project_dir: Path | str, state: Mapping[str, Any]) -> Path:
    path = gates_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(state)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def mapcog_configured() -> bool:
    """Legacy name: native packaged spatial capability is always local."""
    try:
        from pipeline.spatial.native_provider import native3d_health

        return bool(native3d_health().get("ok"))
    except Exception:  # noqa: BLE001
        return False


def run_scope_s0(
    project_dir: Path | str,
    scene_id: str,
    *,
    force_status: Optional[str] = None,
    locations: Optional[list[Any]] = None,
    frame_ids: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Persist a local native scene-scope draft; no service call is made."""
    root = Path(project_dir)
    sid = str(scene_id or "").strip()
    warnings: list[str] = []
    status = str(force_status or SCOPE_DRAFT).strip().lower()
    valid = {SCOPE_DRAFT, SCOPE_SKIPPED, SCOPE_STALE, SCOPE_SUPERSEDED, SCOPE_NONE}
    if status not in valid:
        warnings.append(f"Unknown S0 status {status!r}; using {SCOPE_DRAFT}.")
        status = SCOPE_DRAFT
    rel_dir = f"spatial/draft/{_safe_seg(sid)}" if sid else ""
    scope_ref = f"{rel_dir}/{SCOPE_FILENAME}" if rel_dir else ""
    if sid:
        ddir = draft_scope_dir(root, sid)
        ddir.mkdir(parents=True, exist_ok=True)
        scope_payload = {
            "schemaVersion": 2,
            "sceneId": sid,
            "status": status,
            "mode": "draft",
            "provider": "native3d",
            "inProcess": True,
            "autoS0": True,
            "createdAt": _now_iso(),
            "locations": list(locations or []),
            "frameIds": list(frame_ids or []),
            "warnings": warnings,
            "note": "Local scope draft; location constructs are pinned at Gate B/Phase 3.",
        }
        draft_scope_path(root, sid).write_text(
            json.dumps(scope_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return {
        "sceneId": sid,
        "mapcogScopeStatus": status,
        "mapcogScopeRef": scope_ref,
        "draftDir": rel_dir,
        "warnings": warnings,
        "autoS0": True,
        "blocking": False,
        "continuePipeline": True,
        "provider": "native3d",
        "stepType": "spatial.scope_beat",
    }

def approve_scene_gate_a(
    project_dir: Path | str,
    scene_id: str,
    *,
    graph: Any = None,
    force_s0_status: Optional[str] = None,
    skip_s0: bool = False,
) -> dict[str, Any]:
    """Gate A: approve one scene and **auto-fire S0** (Q-F).

    ``skip_s0`` is only for tests that isolate approve bookkeeping; product
    path always runs S0 (``skip_s0=False``).
    """
    root = Path(project_dir)
    sid = str(scene_id or "").strip()
    if not sid:
        raise ValueError("scene_id is required for Gate A approve")

    state = load_gate_state(root)
    scenes = state.setdefault("scenes", {})
    if not isinstance(scenes, dict):
        scenes = {}
        state["scenes"] = scenes

    frame_ids: list[str] = []
    locations: list[str] = []
    if graph is not None:
        try:
            from pipeline.graph.ontology import iter_frames, resolve_scene_id
            from pipeline.graph.outline_tree import build_outline_tree

            tree = build_outline_tree(graph, project_dir=root, gate_state=state)
            match = next((s for s in tree.get("scenes") or [] if s.get("id") == sid), None)
            if match:
                loc = str(match.get("locationId") or "").strip()
                if loc:
                    locations.append(loc)
                for beat in match.get("beats") or []:
                    for cam in beat.get("cameras") or []:
                        fid = str(cam.get("id") or "").strip()
                        if fid:
                            frame_ids.append(fid)
            if not frame_ids:
                for fid, frame in iter_frames(graph):
                    if resolve_scene_id(graph, frame) == sid or resolve_scene_id(graph, fid) == sid:
                        frame_ids.append(fid)
        except Exception as exc:  # noqa: BLE001
            logger.warning("gate_a_graph_context_failed scene_id=%s err=%s", sid, exc)

    s0_result: dict[str, Any]
    if skip_s0:
        s0_result = {
            "sceneId": sid,
            "mapcogScopeStatus": SCOPE_NONE,
            "mapcogScopeRef": "",
            "warnings": ["S0 skipped by caller (non-product path)"],
            "autoS0": False,
            "blocking": False,
        }
    else:
        s0_result = run_scope_s0(
            root,
            sid,
            force_status=force_s0_status,
            locations=locations,
            frame_ids=frame_ids,
        )

    approved_at = _now_iso()
    scenes[sid] = {
        "status": GATE_A_APPROVED,
        "approvedAt": approved_at,
        "mapcogScopeStatus": s0_result.get("mapcogScopeStatus") or SCOPE_SKIPPED,
        "mapcogScopeRef": s0_result.get("mapcogScopeRef") or "",
        "warnings": list(s0_result.get("warnings") or []),
        "autoS0": bool(s0_result.get("autoS0", True)),
        "frameIds": frame_ids,
    }
    save_gate_state(root, state)

    return {
        "ok": True,
        "gate": "A",
        "sceneId": sid,
        "status": GATE_A_APPROVED,
        "approvedAt": approved_at,
        "autoS0": bool(s0_result.get("autoS0", True)),
        "s0": s0_result,
        "blocking": False,
        "stepType": "stage1.gate_a",
        "gateState": state,
    }


def approve_graph_gate_b(
    project_dir: Path | str,
    *,
    force_spatial_mode: Optional[str] = None,
    graph: Any = None,
    run_acts: bool = True,
) -> dict[str, Any]:
    """Approve the full graph after native construct and optional act build.

    ``force_spatial_mode='mock'`` is the sole explicit degraded pin path.
    Any implicit native failure is returned as blocking.
    """
    root = Path(project_dir)
    state = load_gate_state(root)
    warnings: list[str] = []

    # Load graph if not provided
    if graph is None:
        try:
            from pipeline.graph.store import GraphStore

            store = GraphStore(root)
            if store.exists():
                graph = store.load()
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"graph load for Gate B skipped: {exc}")

    mode = (force_spatial_mode or "").strip().lower()
    build_result: dict[str, Any] = {}
    acts_result: dict[str, Any] = {}
    world_version: Any = None
    spatial_mode = "skipped"
    gate_status = GATE_B_SKIPPED_SPATIAL

    if mode in {"skip", "skipped", "skipped_spatial", "none"}:
        spatial_mode = "skipped"
        gate_status = GATE_B_SKIPPED_SPATIAL
        warnings.append("Gate B spatial explicitly skipped.")
    else:
        # D3: compile the native world, or mock only when explicitly requested.
        if graph is not None:
            try:
                from pipeline.spatial.world_export import run_world_build
                from pipeline.spatial.location_map import validate_construct_ref_map

                # Mock construction exists only as an explicit degraded caller mode.
                force_mock = mode in {"mock"}
                build_result = run_world_build(root, graph, force_mock=force_mock)
                if not build_result.get("ok"):
                    errors = (
                        (build_result.get("native") or {}).get("errors")
                        or (build_result.get("response") or {}).get("errors")
                        or ["native world build failed"]
                    )
                    raise RuntimeError("; ".join(str(item) for item in errors))
                pin = build_result.get("pin") or {}
                world_version = pin.get("world_version")
                # G-M3: validate locations (warn, don't hard-block unless forced)
                try:
                    validate_construct_ref_map(
                        graph,
                        pin.get("construct_ref_map") or {},
                        unmapped=pin.get("unmapped_location_ids") or [],
                        fail_closed=False,
                    )
                except Exception as vexc:  # noqa: BLE001
                    warnings.append(f"construct_ref_map validation: {vexc}")

                if pin.get("mock"):
                    spatial_mode = "degraded_mock"
                    gate_status = GATE_B_APPROVED
                    warnings.append(
                        "Explicit degraded mock world pin selected; native geometry is not authoritative for this run."
                    )
                else:
                    spatial_mode = "native3d"
                    gate_status = GATE_B_APPROVED

                # D4+D5 place + camera wave
                if run_acts:
                    from pipeline.spatial.camera_wave import run_place_and_camera_wave
                    from pipeline.graph.store import GraphStore

                    acts_result = run_place_and_camera_wave(
                        root,
                        graph,
                        pin=pin,
                        force_mock=force_mock,
                    )
                    if not acts_result.get("ok"):
                        raise RuntimeError(
                            "; ".join(
                                str(item)
                                for item in (acts_result.get("errors") or ["native frame act wave failed"])
                            )
                        )
                    try:
                        GraphStore(root).save(graph)
                    except Exception as save_exc:  # noqa: BLE001
                        warnings.append(f"graph save after acts wave: {save_exc}")
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Gate B native spatial pipeline failed: {exc}")
                spatial_mode = "skipped"
                gate_status = GATE_B_SKIPPED_SPATIAL
        else:
            spatial_mode = "skipped"
            gate_status = GATE_B_SKIPPED_SPATIAL
            warnings.append("No graph available for S-BUILD; spatial skipped.")

    # Supersede all scene S0 drafts on Gate B (design §8.3.0)
    scenes = state.get("scenes") if isinstance(state.get("scenes"), dict) else {}
    for sid, entry in list(scenes.items()):
        if not isinstance(entry, dict):
            continue
        prev = str(entry.get("mapcogScopeStatus") or "")
        if prev in {SCOPE_DRAFT, SCOPE_STALE, SCOPE_SKIPPED, SCOPE_NONE, ""}:
            entry["mapcogScopeStatus"] = SCOPE_SUPERSEDED
            entry["warnings"] = list(entry.get("warnings") or []) + [
                "Scope superseded by Gate B full graph approve."
            ]
            scenes[sid] = entry
    state["scenes"] = scenes

    approved_at = _now_iso()
    state["gateB"] = {
        "status": gate_status,
        "approvedAt": approved_at,
        "worldVersion": world_version,
        "spatialMode": spatial_mode,
        "warnings": warnings,
        "acts": {
            "stamped": (acts_result or {}).get("stamped"),
            "placeForms": (acts_result or {}).get("placeForms"),
        },
    }
    save_gate_state(root, state)

    for w in warnings:
        logger.warning("gate_b %s", w)

    result = {
        "ok": gate_status == GATE_B_APPROVED,
        "gate": "B",
        "status": gate_status,
        "approvedAt": approved_at,
        "worldVersion": world_version,
        "spatialMode": spatial_mode,
        "warnings": warnings,
        "blocking": gate_status != GATE_B_APPROVED,
        "degraded": spatial_mode == "degraded_mock",
        "stepType": "stage1.gate_b",
        "gateState": state,
        "build": {
            "mock": (build_result or {}).get("mock"),
            "pin": (build_result or {}).get("pin"),
        },
        "acts": acts_result,
    }
    # Apply native-required vs explicit project-level degraded policy.
    try:
        from pipeline.spatial.soft_fail import annotate_gate_b_result

        annotated = annotate_gate_b_result(result)
        result.update({k: v for k, v in annotated.items() if k != "gateState"})
    except Exception:  # noqa: BLE001
        from pipeline.spatial.runtime_defaults import native_spatial_required

        required = native_spatial_required()
        result["phase2Allowed"] = not required
        result["continuePipeline"] = not required
        result["blocking"] = required
        result["ok"] = not required
    return result


def scene_ids_from_graph(graph: Any) -> list[str]:
    """List ontology scene ids (dual-read)."""
    try:
        from pipeline.graph.ontology import iter_scenes

        return [sid for sid, _ in iter_scenes(graph)]
    except Exception:  # noqa: BLE001
        return []


__all__ = [
    "GATE_A_APPROVED",
    "GATE_A_PENDING",
    "GATE_B_APPROVED",
    "GATE_B_PENDING",
    "GATE_B_SKIPPED_SPATIAL",
    "SCOPE_DRAFT",
    "SCOPE_NONE",
    "SCOPE_SKIPPED",
    "SCOPE_STALE",
    "SCOPE_SUPERSEDED",
    "approve_graph_gate_b",
    "approve_scene_gate_a",
    "draft_scope_path",
    "gates_path",
    "load_gate_state",
    "mapcog_configured",
    "run_scope_s0",
    "save_gate_state",
    "scene_ids_from_graph",
]
