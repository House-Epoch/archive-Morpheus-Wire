"""Cut machine-readable envelopes for Spatial3d form / orbit ops.

Doctrine: symbols point to **geometry** and **meshes** (when each applies).
Results never embed worldgraph nodes, mesh buffers, base64 PNGs, or agent prose.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Mapping, Optional

SPATIAL_CMD_RESULT_SCHEMA = "morpheus.spatial_cmd_result/v1"

# Keys that must never appear in a cut envelope (machine-read contract).
_FORBIDDEN_TOP_KEYS = frozenset(
    {
        "nodes",
        "world",
        "worldgraph",
        "png_base64",
        "base64",
        "vertices",
        "mesh_buffers",
        "primer",
        "raw_completion",
        "llm_raw",
        "reasoning",
    }
)

_SHA256_RE = re.compile(r"^sha256:[a-f0-9]{64}$")
_HEX64_RE = re.compile(r"^[a-f0-9]{64}$")


def content_sha256(value: Any) -> str:
    """Stable sha256 of a JSON-serializable value (no ``sha256:`` prefix)."""
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def command_hash(command: str) -> str:
    """Content address a WorldForm command line."""
    text = " ".join(str(command or "").split())
    return f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"


def _sha_field(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if raw.startswith("sha256:"):
        return raw if _SHA256_RE.match(raw) else ""
    if _HEX64_RE.match(raw):
        return f"sha256:{raw}"
    return ""


def _clean_str_list(values: Any) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    out: list[str] = []
    for item in values:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def _clean_anchors(value: Any) -> dict[str, str]:
    if not isinstance(value, Mapping):
        return {}
    out: dict[str, str] = {}
    for key, node in value.items():
        k = str(key or "").strip()
        n = str(node or "").strip()
        if k and n:
            out[k] = n
    return out


def _clean_mesh_refs(values: Any) -> list[dict[str, str]]:
    if not isinstance(values, (list, tuple)):
        return []
    out: list[dict[str, str]] = []
    for item in values:
        if not isinstance(item, Mapping):
            continue
        mid = str(item.get("id") or "").strip()
        kind = str(item.get("mesh_kind") or "").strip()
        if not mid or not kind:
            continue
        row: dict[str, str] = {"id": mid, "mesh_kind": kind}
        for key in ("symbol", "shape", "posture", "at", "node"):
            val = str(item.get(key) or "").strip()
            if val:
                row[key] = val
        out.append(row)
    return out


def geometry_index(
    *,
    root: str = "",
    leaf: str = "",
    buildings: Optional[list[str]] = None,
    rooms: Optional[list[str]] = None,
    anchors: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """Compact geometry pointer map (node ids + anchors only)."""
    return {
        "root": str(root or "").strip(),
        "leaf": str(leaf or "").strip(),
        "buildings": _clean_str_list(buildings or []),
        "rooms": _clean_str_list(rooms or []),
        "anchors": _clean_anchors(anchors or {}),
    }


def mesh_index(
    *,
    statics: Optional[list[Mapping[str, Any]]] = None,
    dynamics: Optional[list[Mapping[str, Any]]] = None,
    masses: Optional[list[Mapping[str, Any]]] = None,
) -> dict[str, Any]:
    """Compact mesh pointer map (kind + attachment; never vertex buffers)."""
    return {
        "statics": _clean_mesh_refs(statics or []),
        "dynamics": _clean_mesh_refs(dynamics or []),
        "masses": _clean_mesh_refs(masses or []),
    }


def symbol_binding(
    symbol: str,
    *,
    family: str = "unknown",
    geometry: Optional[list[str]] = None,
    meshes: Optional[list[str]] = None,
) -> dict[str, Any]:
    """One emitted symbol → geometry ids and/or mesh ids it resolved to."""
    fam = str(family or "unknown").strip().lower()
    if fam not in {"scene", "static", "actor", "camera", "anchor", "unknown"}:
        fam = "unknown"
    return {
        "symbol": str(symbol or "").strip(),
        "family": fam,
        "geometry": _clean_str_list(geometry or []),
        "meshes": _clean_str_list(meshes or []),
    }


def error_row(code: str, message: str, *, where: str = "") -> dict[str, str]:
    row = {"code": str(code or "ERROR"), "message": str(message or "")[:500]}
    if where:
        row["where"] = str(where)[:200]
    return row


def fail(
    code: str,
    message: str,
    *,
    op: str = "",
    where: str = "",
    command: str = "",
) -> dict[str, Any]:
    """Fail-closed cut envelope."""
    env: dict[str, Any] = {
        "ok": False,
        "schema": SPATIAL_CMD_RESULT_SCHEMA,
        "errors": [error_row(code, message, where=where)],
    }
    if op:
        env["op"] = op
    if command:
        env["command"] = " ".join(str(command).split())
        env["command_hash"] = command_hash(env["command"])
    return env


def ok_emit(
    command: str,
    *,
    op: str = "spatial.form.emit",
) -> dict[str, Any]:
    """Emit path: command + hash only (no geometry/mesh expansion)."""
    text = " ".join(str(command or "").split())
    if not text:
        return fail("EMPTY_COMMAND", "emit produced empty command", op=op)
    return {
        "ok": True,
        "schema": SPATIAL_CMD_RESULT_SCHEMA,
        "op": op,
        "command": text,
        "command_hash": command_hash(text),
        "errors": [],
    }


def ok_compile(
    command: str,
    *,
    plan_hash: str,
    construct_hash: str,
    catalog_sha256: str = "",
    geometry: Optional[Mapping[str, Any]] = None,
    meshes: Optional[Mapping[str, Any]] = None,
    bindings: Optional[list[Mapping[str, Any]]] = None,
    op: str = "spatial.form.compile",
    artifacts: Optional[Mapping[str, Any]] = None,
    orbit: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Compile path: hashes + geometry_index + mesh_index + symbol_bindings."""
    text = " ".join(str(command or "").split())
    ph = _sha_field(plan_hash)
    ch = _sha_field(construct_hash)
    if not text:
        return fail("EMPTY_COMMAND", "compile requires a command", op=op)
    if not ph or not ch:
        return fail(
            "MISSING_HASH",
            "compile requires plan_hash and construct_hash",
            op=op,
            command=text,
        )

    geo_in = dict(geometry or {})
    mesh_in = dict(meshes or {})
    env: dict[str, Any] = {
        "ok": True,
        "schema": SPATIAL_CMD_RESULT_SCHEMA,
        "op": op,
        "command": text,
        "command_hash": command_hash(text),
        "plan_hash": ph,
        "construct_hash": ch,
        "geometry_index": geometry_index(
            root=str(geo_in.get("root") or ""),
            leaf=str(geo_in.get("leaf") or ""),
            buildings=list(geo_in.get("buildings") or []),
            rooms=list(geo_in.get("rooms") or []),
            anchors=geo_in.get("anchors") if isinstance(geo_in.get("anchors"), Mapping) else {},
        ),
        "mesh_index": mesh_index(
            statics=list(mesh_in.get("statics") or []),
            dynamics=list(mesh_in.get("dynamics") or []),
            masses=list(mesh_in.get("masses") or []),
        ),
        "symbol_bindings": [],
        "errors": [],
    }
    cat = str(catalog_sha256 or "").strip()
    if cat:
        env["catalog_sha256"] = cat[7:] if cat.startswith("sha256:") else cat

    for row in bindings or []:
        if not isinstance(row, Mapping):
            continue
        env["symbol_bindings"].append(
            symbol_binding(
                str(row.get("symbol") or ""),
                family=str(row.get("family") or "unknown"),
                geometry=list(row.get("geometry") or []),
                meshes=list(row.get("meshes") or []),
            )
        )

    if artifacts:
        art: dict[str, str] = {}
        for key in (
            "previs_grid",
            "previs_grid_sha256",
            "photo_grid_mode",
            "previs_mode",
        ):
            val = str(artifacts.get(key) or "").strip()
            if val:
                art[key] = val
        if art:
            env["artifacts"] = art

    if orbit and isinstance(orbit, Mapping):
        env["orbit"] = {
            "mode": "orbit_facing_3x3",
            "cells": list(orbit.get("cells") or [])[:9],
        }

    return env


def assert_cut_envelope(env: Mapping[str, Any]) -> list[str]:
    """Return violation messages if envelope breaks the cut contract."""
    problems: list[str] = []
    if not isinstance(env, Mapping):
        return ["envelope is not an object"]
    for key in _FORBIDDEN_TOP_KEYS:
        if key in env:
            problems.append(f"forbidden key present: {key}")
    if env.get("schema") != SPATIAL_CMD_RESULT_SCHEMA:
        problems.append("schema mismatch")
    if "ok" not in env:
        problems.append("missing ok")
    if not isinstance(env.get("errors"), list):
        problems.append("errors must be a list")
    # mesh_index must not smuggle buffers
    meshes = env.get("mesh_index")
    if isinstance(meshes, Mapping):
        blob = json.dumps(meshes, default=str)
        for bad in ("vertices", "triangles", "base64", "positions", "normals"):
            if bad in blob.lower():
                problems.append(f"mesh_index must not contain {bad}")
    return problems


__all__ = [
    "SPATIAL_CMD_RESULT_SCHEMA",
    "assert_cut_envelope",
    "command_hash",
    "content_sha256",
    "fail",
    "geometry_index",
    "mesh_index",
    "ok_compile",
    "ok_emit",
    "symbol_binding",
    "error_row",
]
