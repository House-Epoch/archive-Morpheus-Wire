"""G-H1 — Gate A / Gate B state + Q-F auto S0 on scene approve.

Persists lightweight gate state under::

    {project}/spatial/gates.json
    {project}/spatial/draft/{scene_id}/scope.json   # S0 draft metadata

**Q-F (locked):** every scene Gate A approve **auto-fires S0** (MapCog scope
draft). Soft-fail when MapCog is unavailable: warn, skip draft, continue —
never blocks the pipeline (pairs with G-H8 / Q-A matrix).

**Gate B:** full-graph approve. On MapCog down → skip spatial (no world pin);
status ``skipped_spatial``; Phase 2+ still allowed.

No MapCog HTTP client here (D0/D1). S0 records an attempt + soft-skip until
a client is wired; tests can force ``force_s0_status``.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

logger = logging.getLogger("morpheuswire.spatial.gates")

GATES_FILENAME = "gates.json"
SCOPE_FILENAME = "scope.json"

# Gate A scene status
GATE_A_PENDING = "pending"
GATE_A_APPROVED = "approved"

# mapcog_scope_status values (design §8.3.0)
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
    """True when a MapCog base URL/token is present (client may still be down)."""
    url = (
        os.getenv("MORPHEUSWIRE_MAPCOG_URL")
        or os.getenv("MAPCOG_URL")
        or os.getenv("MAPCOG_BASE_URL")
        or ""
    ).strip()
    return bool(url)


def run_scope_s0(
    project_dir: Path | str,
    scene_id: str,
    *,
    force_status: Optional[str] = None,
    locations: Optional[list[Any]] = None,
    frame_ids: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Attempt MapCog S0 scope draft for a scene (Gate A auto step).

    Soft-fail matrix (Q-A / G-H8 precursor):
    - MapCog not configured / down → status ``skipped``, warning, continue
    - Success → status ``draft`` + scope ref under spatial/draft/{scene_id}/

    Returns a public result dict (never raises for MapCog unavailability).
    """
    root = Path(project_dir)
    sid = str(scene_id or "").strip()
    warnings: list[str] = []
    status = (force_status or "").strip().lower()

    mapcog_response: dict[str, Any] = {}
    if not status:
        if not mapcog_configured():
            status = SCOPE_SKIPPED
            warnings.append(
                "MapCog not configured — S0 scope draft skipped (Gate A continues)."
            )
        else:
            # Live POST /v1/scope/scene when healthy; soft-skip when down (G-H8).
            try:
                from pipeline.spatial.mapcog_client import (
                    MapCogClient,
                    MapCogError,
                    MapCogUnavailable,
                )
                from pipeline.spatial.scope_export import build_scope_scene_request

                client = MapCogClient(
                    project_id=root.name,
                    run_id=f"s0_{_safe_seg(sid) or 'scene'}",
                )
                health = client.health()
                if not health.ok:
                    status = SCOPE_SKIPPED
                    warnings.append(
                        f"MapCog health {health.status}: S0 skipped — "
                        f"{health.error or 'unavailable'} (soft-fail; Gate A continues)."
                    )
                else:
                    # Need graph for body — load if not in kwargs
                    graph_for_scope = None
                    try:
                        from pipeline.graph.store import GraphStore

                        gs = GraphStore(root)
                        if gs.exists():
                            graph_for_scope = gs.load()
                    except Exception:  # noqa: BLE001
                        graph_for_scope = None
                    if graph_for_scope is None:
                        status = SCOPE_SKIPPED
                        warnings.append(
                            "S0 skipped — graph not loadable for scope payload (soft-fail)."
                        )
                    else:
                        body = build_scope_scene_request(
                            graph_for_scope,
                            sid,
                            project_id=root.name,
                            run_id=client.run_id,
                            frame_ids=frame_ids,
                        )
                        try:
                            mapcog_response = client.scope_scene(body)
                            status = str(mapcog_response.get("status") or SCOPE_DRAFT).lower()
                            if status not in {
                                SCOPE_DRAFT,
                                SCOPE_SKIPPED,
                                SCOPE_STALE,
                                SCOPE_SUPERSEDED,
                            }:
                                status = SCOPE_DRAFT
                            warnings.append("MapCog S0 scope/scene OK.")
                        except (MapCogError, MapCogUnavailable) as exc:
                            status = SCOPE_SKIPPED
                            warnings.append(
                                f"MapCog scope/scene failed — S0 skipped ({exc}); soft-fail."
                            )
            except Exception as exc:  # noqa: BLE001
                status = SCOPE_SKIPPED
                warnings.append(
                    f"MapCog S0 path failed — skipped ({exc}); soft-fail continue."
                )

    if status not in {SCOPE_DRAFT, SCOPE_SKIPPED, SCOPE_STALE, SCOPE_SUPERSEDED, SCOPE_NONE}:
        status = SCOPE_SKIPPED
        warnings.append(f"Unknown S0 status forced; treating as {SCOPE_SKIPPED}.")

    scope_ref = ""
    rel_dir = ""
    if sid:
        ddir = draft_scope_dir(root, sid)
        ddir.mkdir(parents=True, exist_ok=True)
        rel_dir = f"spatial/draft/{_safe_seg(sid)}"
        scope_ref = str(
            mapcog_response.get("scope_ref")
            or mapcog_response.get("scopeRef")
            or f"{rel_dir}/{SCOPE_FILENAME}"
        )
        scope_payload = {
            "schemaVersion": 1,
            "sceneId": sid,
            "status": status,
            "mode": "draft",
            "autoS0": True,
            "createdAt": _now_iso(),
            "locations": list(locations or []),
            "frameIds": list(frame_ids or []),
            "warnings": warnings,
            "mapcogConfigured": mapcog_configured(),
            "mapcogResponse": {
                k: mapcog_response.get(k)
                for k in ("ok", "scope_ref", "scene_id", "status", "meta")
                if k in mapcog_response
            }
            if mapcog_response
            else {},
            "note": (
                "S0 soft-skipped (MapCog down/unconfigured/error)."
                if status != SCOPE_DRAFT
                else "S0 draft from MapCog POST /v1/scope/scene (or force)."
            ),
        }
        # Persist full response for agent rewrite loop
        if mapcog_response:
            (ddir / "scope_response.json").write_text(
                json.dumps(mapcog_response, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        draft_scope_path(root, sid).write_text(
            json.dumps(scope_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    for w in warnings:
        logger.warning("s0_scope scene_id=%s %s", sid, w)

    result = {
        "sceneId": sid,
        "mapcogScopeStatus": status,
        "mapcogScopeRef": scope_ref,
        "draftDir": rel_dir,
        "warnings": warnings,
        "autoS0": True,
        "blocking": False,
        "stepType": "spatial.scope_beat",
    }
    # G-H8: attach locked soft-fail decision (Gate A S0 never blocks)
    try:
        from pipeline.spatial.soft_fail import annotate_gate_a_s0_result

        result = annotate_gate_a_s0_result(result)
    except Exception:  # noqa: BLE001
        result["continuePipeline"] = True
    return result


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
    """Gate B: approve full graph; S-BUILD pin + optional place/cam wave (D3–D5).

    Soft-fail (Q-A / G-H8): when MapCog is down/unconfigured, still writes a
    **mock** world pin + act_frame stamps so Phase 5 stamp lock is testable.
    Never blocks Phase 2+.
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
        # D3: always attempt world export (mock when MapCog down)
        if graph is not None:
            try:
                from pipeline.spatial.world_export import run_world_build
                from pipeline.spatial.location_map import validate_construct_ref_map

                # Live BUILD when MapCog up; force_mock only if explicitly skipped mode
                # or MORPHEUSWIRE_MAPCOG_FORCE_MOCK=1
                force_mock = (
                    mode in {"mock"}
                    or (os.getenv("MORPHEUSWIRE_MAPCOG_FORCE_MOCK") or "").strip().lower()
                    in {"1", "true", "yes", "on"}
                )
                build_result = run_world_build(root, graph, force_mock=force_mock)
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
                    spatial_mode = "mock_pin"
                    gate_status = GATE_B_SKIPPED_SPATIAL if not mapcog_configured() else GATE_B_APPROVED
                    warnings.append(
                        "World pin via mock soft path (MapCog soft-fail / offline) — Phase 2+ allowed."
                    )
                else:
                    spatial_mode = "mapcog"
                    gate_status = GATE_B_APPROVED

                # D4+D5 place + camera wave
                if run_acts:
                    from pipeline.spatial.camera_wave import run_place_and_camera_wave
                    from pipeline.graph.store import GraphStore

                    acts_result = run_place_and_camera_wave(root, graph, pin=pin)
                    try:
                        GraphStore(root).save(graph)
                    except Exception as save_exc:  # noqa: BLE001
                        warnings.append(f"graph save after acts wave: {save_exc}")
            except Exception as exc:  # noqa: BLE001 — never block Gate B
                warnings.append(f"Gate B spatial pipeline soft-failed: {exc}")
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
        "ok": True,
        "gate": "B",
        "status": gate_status,
        "approvedAt": approved_at,
        "worldVersion": world_version,
        "spatialMode": spatial_mode,
        "warnings": warnings,
        "blocking": False,
        "stepType": "stage1.gate_b",
        "gateState": state,
        "build": {
            "mock": (build_result or {}).get("mock"),
            "pin": (build_result or {}).get("pin"),
        },
        "acts": acts_result,
    }
    # G-H8: Gate B MapCog down / skip spatial must not block Phase 2+
    try:
        from pipeline.spatial.soft_fail import annotate_gate_b_result

        annotated = annotate_gate_b_result(result)
        result.update({k: v for k, v in annotated.items() if k != "gateState"})
        result["phase2Allowed"] = True
    except Exception:  # noqa: BLE001
        result["phase2Allowed"] = True
        result["continuePipeline"] = True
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
