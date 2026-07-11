"""Native world/construct build and project pin storage.

The request-shaped audit file remains for compatibility, but the build is now
executed entirely in-process by Morpheuse. No MapCog HTTP service is contacted.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional


def world_pin_path(project_dir: Path | str) -> Path:
    return Path(project_dir) / "spatial" / "world_pin.json"


def load_world_pin(project_dir: Path | str) -> dict[str, Any]:
    path = world_pin_path(project_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_world_pin(project_dir: Path | str, pin: Mapping[str, Any]) -> Path:
    path = world_pin_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(pin), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _loc_payload(loc: Any) -> dict[str, Any]:
    if hasattr(loc, "model_dump"):
        data = loc.model_dump(mode="json")
    elif isinstance(loc, Mapping):
        data = dict(loc)
    else:
        data = {
            "id": getattr(loc, "location_id", None) or getattr(loc, "id", ""),
            "label": getattr(loc, "name", "") or getattr(loc, "display_name", ""),
            "description": getattr(loc, "description", "") or getattr(loc, "summary", ""),
        }
    lid = str(data.get("location_id") or data.get("id") or "").strip()
    return {
        "id": lid,
        "label": str(data.get("name") or data.get("label") or data.get("display_name") or lid),
        "kind_hint": str(data.get("location_type") or data.get("kind_hint") or "unknown"),
        "parent_id": data.get("parent_location_id") or data.get("parent_id"),
        "description": str(data.get("description") or data.get("summary") or ""),
        "atmosphere": str(data.get("atmosphere") or ""),
        "floorplan_seed": data.get("floorplan"),
        "sublocations": [],
    }


def build_world_build_request(
    graph: Any,
    *,
    project_token: str = "",
    run_id: str = "",
) -> dict[str, Any]:
    """Mechanical graph → native world-build audit request."""
    world = getattr(graph, "world", None)
    w: dict[str, Any] = {}
    if world is not None:
        if hasattr(world, "model_dump"):
            w = world.model_dump(mode="json")
        elif isinstance(world, Mapping):
            w = dict(world)

    locations = getattr(graph, "locations", None) or {}
    sublocations = getattr(graph, "sublocations", None) or {}
    loc_payloads: dict[str, dict[str, Any]] = {}
    for lid, node in (locations.items() if isinstance(locations, Mapping) else []):
        loc_payloads[str(lid)] = _loc_payload(node)

    for sid, sub in (sublocations.items() if isinstance(sublocations, Mapping) else []):
        sub_d = _loc_payload(sub)
        parent = str(sub_d.get("parent_id") or getattr(sub, "parent_location_id", "") or "")
        if parent and parent in loc_payloads:
            loc_payloads[parent].setdefault("sublocations", []).append(
                {
                    "id": sub_d["id"] or sid,
                    "label": sub_d["label"],
                    "kind_hint": sub_d.get("kind_hint") or "room",
                    "description": sub_d.get("description") or "",
                    "parent_id": parent,
                }
            )
        else:
            # promote orphan subloc as root
            loc_payloads[str(sid)] = sub_d

    pid = project_token or f"mw_{getattr(getattr(graph, 'project', None), 'project_id', 'project')}"
    return {
        "project_token": pid,
        "run_id": run_id or "build_local",
        "graph": {
            "world": {
                "era": str(w.get("era") or ""),
                "culture": str(w.get("culture") or ""),
                "technology_level": str(w.get("technology_level") or ""),
                "world_description": str(w.get("world_description") or ""),
                "visuals": str(w.get("visuals") or ""),
                "architecture_style": str(w.get("architecture_style") or ""),
                "principles": str(w.get("principles") or ""),
            },
            "locations": list(loc_payloads.values()),
            "style_tags": list(w.get("style_tags") or []) if isinstance(w.get("style_tags"), list) else [],
        },
        "options": {
            "scope": "auto",
            "rep_rounds": 2,
            "provider": "native3d",
            "force_rebuild": False,
            "supersede_scopes": True,
        },
    }


def mock_world_build_response(request: Mapping[str, Any]) -> dict[str, Any]:
    """Deterministic pin for an explicitly selected degraded test/run mode."""
    locs = (request.get("graph") or {}).get("locations") or []
    construct_ref_map: dict[str, str] = {}
    unmapped: list[str] = []
    room_ids: list[str] = []
    for loc in locs:
        if not isinstance(loc, Mapping):
            continue
        lid = str(loc.get("id") or "").strip()
        if not lid:
            continue
        construct_ref_map[lid] = f"node://{lid}"
        for sub in loc.get("sublocations") or []:
            if isinstance(sub, Mapping) and sub.get("id"):
                sid = str(sub["id"])
                room = f"room_{sid}"
                construct_ref_map[sid] = room
                room_ids.append(room)
        if not loc.get("sublocations"):
            room_ids.append(f"room_{lid}")
    token = str(request.get("project_token") or "mw_local")
    return {
        "ok": True,
        "meta": {"service": "morpheuse-native3d", "version": "explicit-degraded-mock", "run_id": request.get("run_id")},
        "project_token": token,
        "world_version": 1,
        "world_url": f"worlds/{token}?v=1",
        "input_hash": "mock",
        "construct_ref_map": construct_ref_map,
        "unmapped_location_ids": unmapped,
        "catalog_summary": {"node_count": len(construct_ref_map), "room_ids": room_ids},
        "previs": {},
        "source": "mock_soft_fail",
    }


def run_world_build(
    project_dir: Path | str,
    graph: Any,
    *,
    force_mock: bool = False,
    run_id: str = "",
) -> dict[str, Any]:
    """Compile native location constructs and persist the content-addressed pin."""
    from pipeline.spatial.constructs import build_project_location_constructs
    from pipeline.spatial.dirty import clear_world_stale_after_rebuild

    project_dir = Path(project_dir)
    project_id = str(
        getattr(getattr(graph, "project", None), "project_id", None) or project_dir.name
    )
    request = build_world_build_request(
        graph,
        project_token=f"mw_{project_id}",
        run_id=run_id or "gate_b",
    )
    req_path = project_dir / "spatial" / "world_build_request.json"
    req_path.parent.mkdir(parents=True, exist_ok=True)
    req_path.write_text(
        json.dumps(request, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    if force_mock:
        response = mock_world_build_response(request)
        response["source"] = "explicit_degraded_mock"
        used_mock = True
        build_summary: dict[str, Any] = {
            "ok": True,
            "world_version": response.get("world_version"),
            "world_hash": "mock",
            "construct_ref_map": response.get("construct_ref_map") or {},
            "unmapped_location_ids": response.get("unmapped_location_ids") or [],
            "errors": [],
        }
    else:
        build_summary = build_project_location_constructs(
            project_dir,
            graph,
            save_graph=True,
        )
        graph_refs = build_summary.get("construct_ref_map") or {}
        compact_refs = {
            str(location_id): str((ref or {}).get("construct_path") or "")
            for location_id, ref in graph_refs.items()
            if isinstance(ref, Mapping)
        }
        response = {
            "ok": bool(build_summary.get("ok")),
            "meta": {
                "service": "morpheuse-native3d",
                "version": "morpheus.location_construct/v1",
                "run_id": run_id or "gate_b",
                "in_process": True,
            },
            "project_token": request.get("project_token"),
            "world_version": build_summary.get("world_version"),
            "world_url": "spatial/world_pin.json",
            "input_hash": build_summary.get("world_hash"),
            "construct_ref_map": compact_refs,
            "construct_records": graph_refs,
            "unmapped_location_ids": build_summary.get("unmapped_location_ids") or [],
            "catalog_summary": {"node_count": len(compact_refs)},
            "previs": {},
            "source": "native3d",
            "errors": build_summary.get("errors") or [],
        }
        used_mock = False

    pin = {
        "project_token": response.get("project_token"),
        "world_version": response.get("world_version"),
        "world_url": response.get("world_url"),
        "world_hash": build_summary.get("world_hash"),
        "construct_ref_map": response.get("construct_ref_map") or {},
        "construct_records": response.get("construct_records") or {},
        "unmapped_location_ids": response.get("unmapped_location_ids") or [],
        "source": response.get("source"),
        "mock": used_mock,
        "softFail": {},
        "phase2Allowed": bool(response.get("ok")),
        "blocking": not bool(response.get("ok")),
    }
    save_world_pin(project_dir, pin)
    try:
        clear_world_stale_after_rebuild(
            project_dir, world_version=str(pin.get("world_version") or "")
        )
    except Exception:  # noqa: BLE001
        pass

    resp_path = project_dir / "spatial" / "world_build_response.json"
    resp_path.write_text(
        json.dumps(response, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return {
        "ok": bool(response.get("ok")),
        "pin": pin,
        "request": request,
        "response": response,
        "mock": used_mock,
        "native": build_summary,
    }

__all__ = [
    "build_world_build_request",
    "load_world_pin",
    "mock_world_build_response",
    "run_world_build",
    "save_world_pin",
    "world_pin_path",
]
