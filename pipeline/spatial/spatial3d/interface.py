"""Spatial3D process API — MapCog v2 product surface for Morpheus.

Maps the mindmap pipeline to in-process ops:

1. **emit** — natural string → condensed ``!mc1`` command (symbols only)
2. **compile** — command → plan/construct hashes + geometry_index + mesh_index
3. **env bridge** — construct → location-grid ``env`` (buildings/paths/walls)
4. **primer** — system prompt block (catalog + language; cache-friendly)

All ops are fail-closed: unknown symbols and empty input return ``ok=False``
envelopes rather than inventing geometry.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional


@dataclass
class Spatial3DResult:
    """Unified result for Spatial3D ops (Studio / pipeline friendly)."""

    ok: bool
    op: str
    command: str = ""
    command_hash: str = ""
    plan_hash: str = ""
    construct_hash: str = ""
    geometry_index: dict[str, Any] = field(default_factory=dict)
    mesh_index: dict[str, Any] = field(default_factory=dict)
    symbol_bindings: list[Any] = field(default_factory=list)
    env: dict[str, Any] = field(default_factory=dict)
    errors: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "op": self.op,
            "command": self.command,
            "command_hash": self.command_hash,
            "plan_hash": self.plan_hash,
            "construct_hash": self.construct_hash,
            "geometry_index": self.geometry_index,
            "mesh_index": self.mesh_index,
            "symbol_bindings": self.symbol_bindings,
            "env": self.env,
            "errors": self.errors,
            "meta": self.meta,
        }


def health() -> dict[str, Any]:
    """In-process Spatial3D readiness (no HTTP)."""
    from .policy import geometry_first_enabled

    status: dict[str, Any] = {
        "ok": True,
        "service": "spatial3d",
        "mode": "in_process",
        "mapcog_v2": True,
        "geometry_first": geometry_first_enabled(),
        "components": {},
    }
    try:
        from pipeline.spatial.native3d.vocab import STRUCT_SHAPES

        status["components"]["struct_shapes"] = len(STRUCT_SHAPES)
    except Exception as exc:  # noqa: BLE001
        status["ok"] = False
        status["components"]["struct_shapes"] = f"error:{type(exc).__name__}"
    try:
        from pipeline.spatial.worldform.form import building_pcg, unicode_sigils

        status["components"]["building_pcg"] = bool(building_pcg.apply_building_pcg)
        status["components"]["unicode_sigils"] = bool(unicode_sigils.normalize_unicode_sigils)
    except Exception as exc:  # noqa: BLE001
        status["ok"] = False
        status["components"]["form"] = f"error:{type(exc).__name__}"
    try:
        # Geometry-first probe (not scene kit @t)
        probe = compile_form("!mc1 @r:room(8,6,3) +table@0,0 +chair@-1,0")
        status["components"]["compile_geometry"] = bool(probe.ok)
        if not probe.ok:
            status["ok"] = False
            status["components"]["compile_geometry_errors"] = probe.errors
        # Preset kits must be rejected when geometry_first is on
        if geometry_first_enabled():
            blocked = compile_form("!mc1 @t")
            status["components"]["scene_presets_blocked"] = (
                not blocked.ok
                and any(
                    (e.get("code") if isinstance(e, dict) else "") == "SCENE_PRESET_DISABLED"
                    for e in (blocked.errors or [])
                )
            )
            if not status["components"]["scene_presets_blocked"]:
                status["ok"] = False
    except Exception as exc:  # noqa: BLE001
        status["ok"] = False
        status["components"]["compile"] = f"error:{type(exc).__name__}"
    try:
        from pipeline.spatial.native_provider import native3d_health

        status["components"]["native3d"] = native3d_health()
    except Exception as exc:  # noqa: BLE001
        status["components"]["native3d"] = f"error:{type(exc).__name__}"
    return status


def primer(*, include_catalog: bool = True, include_micro: bool = True) -> str:
    """System-prompt block: geometry-first language + catalog."""
    from pipeline.spatial.worldform import primer as wf_primer

    from .policy import geometry_first_enabled, geometry_first_primer_block

    base = wf_primer(include_catalog=include_catalog, include_micro=include_micro)
    if geometry_first_enabled():
        return geometry_first_primer_block() + "\n\n" + base
    return base


def emit_form(
    *,
    brief: str = "",
    world_slide: Optional[Mapping[str, Any]] = None,
    location_slide: Optional[Mapping[str, Any]] = None,
    mock: bool = True,
    provider: str = "mock",
) -> Spatial3DResult:
    """Natural language / slides → condensed ``!mc1`` command only.

    Spatial3D default mock path is **geometry-first** (blank shell + meshes),
    not scene-kit shorthand.
    """
    from .geometry_emit import mock_emit_geometry
    from .policy import geometry_first_enabled

    # Prefer geometry mock when no structured slides force the legacy emitter.
    use_geometry_mock = (
        mock
        and geometry_first_enabled()
        and not world_slide
        and not location_slide
        and (provider in {"", "mock", "geometry", "geometry_mock"})
    )
    if use_geometry_mock:
        from pipeline.spatial.worldform.envelopes import command_hash, ok_emit

        cmd = mock_emit_geometry(brief or "")
        env = ok_emit(cmd, op="spatial3d.form.emit")
        # ok_emit already sets command_hash
        return Spatial3DResult(
            ok=bool(env.get("ok")),
            op="spatial3d.form.emit",
            command=str(env.get("command") or cmd),
            command_hash=str(env.get("command_hash") or command_hash(cmd)),
            errors=list(env.get("errors") or []),
            meta={
                "source": "spatial3d.geometry_emit.mock_emit_geometry",
                "mock": True,
                "geometry_first": True,
            },
        )

    from pipeline.spatial.worldform import emit_command

    env = emit_command(
        world_slide=world_slide,
        location_slide=location_slide,
        brief=brief,
        mock=mock,
        provider=provider,
        op="spatial3d.form.emit",
    )
    return Spatial3DResult(
        ok=bool(env.get("ok")),
        op=str(env.get("op") or "spatial3d.form.emit"),
        command=str(env.get("command") or ""),
        command_hash=str(env.get("command_hash") or ""),
        errors=list(env.get("errors") or []),
        meta={
            "source": "worldform.emit_command",
            "mock": mock,
            "geometry_first": geometry_first_enabled(),
        },
    )


def compile_form(command: str) -> Spatial3DResult:
    """Compile ``!mc1`` symbols → cut envelope (geometry + mesh indices).

    Geometry-first policy rejects full scene presets (``@t``, ``@c``, …).
    """
    from pipeline.spatial.worldform import compile_command
    from pipeline.spatial.worldform.envelopes import command_hash

    from .policy import assert_geometry_first_command, geometry_first_enabled

    blocked = assert_geometry_first_command(command)
    if blocked is not None:
        return Spatial3DResult(
            ok=False,
            op="spatial3d.form.compile",
            command=str(command or ""),
            command_hash=command_hash(str(command or "")),
            errors=[
                {
                    "code": blocked.get("code") or "SCENE_PRESET_DISABLED",
                    "message": blocked.get("message") or "scene preset disabled",
                    "where": "spatial3d.policy",
                    "preset_id": blocked.get("preset_id"),
                }
            ],
            meta={
                "source": "spatial3d.policy",
                "geometry_first": geometry_first_enabled(),
            },
        )

    env = compile_command(command, op="spatial3d.form.compile")
    return Spatial3DResult(
        ok=bool(env.get("ok")),
        op=str(env.get("op") or "spatial3d.form.compile"),
        command=str(env.get("command") or command),
        command_hash=str(env.get("command_hash") or ""),
        plan_hash=str(env.get("plan_hash") or ""),
        construct_hash=str(env.get("construct_hash") or ""),
        geometry_index=dict(env.get("geometry_index") or {}),
        mesh_index=dict(env.get("mesh_index") or {}),
        symbol_bindings=list(env.get("symbol_bindings") or []),
        errors=list(env.get("errors") or []),
        meta={
            "source": "worldform.compile_command",
            "geometry_first": geometry_first_enabled(),
        },
    )


def _construct_from_command(command: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Internal: full construct for env bridge (not returned in cut envelopes)."""
    from pipeline.spatial.worldform import worldform as wf

    compiled = wf.compile_text(command)
    construct = compiled.get("construct") if isinstance(compiled.get("construct"), dict) else {}
    hashes = compiled.get("hashes") if isinstance(compiled.get("hashes"), dict) else {}
    return construct, hashes


def to_location_env(construct: Mapping[str, Any]) -> dict[str, Any]:
    """Project a WorldForm construct into location-grid media3d ``env``.

    Surfaces walls, freestanding structures, **building masses**, and **paths**
    for solid-lit orbit/spectrum previs.
    """
    world = construct.get("world") if isinstance(construct.get("world"), dict) else construct
    nodes = world.get("nodes") if isinstance(world.get("nodes"), dict) else {}
    if not nodes and isinstance(construct.get("nodes"), dict):
        nodes = construct["nodes"]

    buildings: list[dict[str, Any]] = []
    structures: list[dict[str, Any]] = []
    paths: list[dict[str, Any]] = []
    walls: list[dict[str, Any]] = []
    width_m = 12.0
    depth_m = 12.0

    for nid, node in nodes.items():
        if not isinstance(node, Mapping):
            continue
        kind = str(node.get("kind") or node.get("type") or "").lower()
        pos = node.get("pos") if isinstance(node.get("pos"), Mapping) else {}
        x = float(pos.get("x") or node.get("x") or 0.0)
        z = float(pos.get("z") or node.get("z") or 0.0)
        w = float(node.get("w") or node.get("width") or node.get("w_m") or 0.0)
        d = float(node.get("d") or node.get("depth") or node.get("d_m") or 0.0)
        h = float(node.get("h") or node.get("height") or node.get("h_m") or 0.0)
        label = str(node.get("label") or node.get("name") or nid)

        if "building" in kind or kind in {"mass", "house", "skyscraper", "mall", "shack"}:
            bw = w or 6.0
            bd = d or 5.0
            bh = h or 4.0
            buildings.append(
                {
                    "id": str(nid),
                    "label": label,
                    "pos": {"x": x, "z": z},
                    "w": bw,
                    "d": bd,
                    "h": bh,
                }
            )
            width_m = max(width_m, abs(x) * 2 + bw + 4)
            depth_m = max(depth_m, abs(z) * 2 + bd + 4)
        elif "path" in kind or "road" in kind or "street" in kind:
            pts = node.get("points") or node.get("path") or []
            if isinstance(pts, list) and len(pts) >= 2:
                paths.append(
                    {
                        "id": str(nid),
                        "points": pts,
                        "width": float(node.get("width") or 2.0),
                        "elev": float(node.get("elev") or 0.0),
                    }
                )
        elif kind in {"structure", "static", "prop", "furniture"} or node.get("shape"):
            structures.append(
                {
                    "id": str(nid),
                    "pos": {"x": x, "z": z},
                    "shape": str(node.get("shape") or "box"),
                    "desc": label,
                    "w": w or 1.0,
                    "d": d or 1.0,
                    "h": h or 1.0,
                }
            )
        elif kind == "wall" or node.get("side"):
            walls.append(
                {
                    "side": str(node.get("side") or "north"),
                    "desc": label,
                    "design": str(node.get("design") or label),
                }
            )

        # room footprint extents
        if "room" in kind or kind == "leaf":
            rw = float(node.get("w") or node.get("width") or 8.0)
            rd = float(node.get("d") or node.get("depth") or 8.0)
            width_m = max(width_m, rw)
            depth_m = max(depth_m, rd)

    if not walls:
        walls = [
            {"side": "north", "desc": "north wall"},
            {"side": "south", "desc": "south wall"},
            {"side": "east", "desc": "east wall"},
            {"side": "west", "desc": "west wall"},
        ]

    return {
        "id": str(world.get("root") or world.get("id") or construct.get("id") or "spatial3d"),
        "grid": {"width": float(width_m), "depth": float(depth_m)},
        "walls": walls,
        "structures": structures,
        "buildings": buildings,
        "paths": paths,
    }


def build_from_command(
    command: str,
    *,
    include_env: bool = True,
) -> Spatial3DResult:
    """Full Spatial3D build from a symbolic command (compile + optional env)."""
    compiled = compile_form(command)
    if not compiled.ok:
        return compiled
    meta = dict(compiled.meta)
    meta["pipeline"] = ["compile"]
    env: dict[str, Any] = {}
    if include_env:
        try:
            construct, hashes = _construct_from_command(command)
            env = to_location_env(construct)
            meta["pipeline"].append("env_bridge")
            if hashes.get("construct_sha256") and not compiled.construct_hash:
                compiled.construct_hash = f"sha256:{hashes['construct_sha256']}"
        except Exception as exc:  # noqa: BLE001
            compiled.errors.append(
                {"code": "ENV_BRIDGE_ERROR", "message": f"{type(exc).__name__}: {exc}"[:400]}
            )
            # still ok if compile succeeded
    compiled.env = env
    compiled.meta = meta
    compiled.op = "spatial3d.build"
    return compiled


def build_from_prose(
    brief: str,
    *,
    mock_emit: bool = True,
    include_env: bool = True,
) -> Spatial3DResult:
    """End-to-end mapcog_v2 process: prose → symbols → mechanical world.

    When ``mock_emit`` is True, uses the mechanical mock emitter (no LLM).
    Live LLM emit uses form_agent when mock_emit=False and provider configured.
    """
    emitted = emit_form(brief=brief, mock=mock_emit)
    if not emitted.ok or not emitted.command:
        emitted.op = "spatial3d.build_from_prose"
        emitted.meta["pipeline"] = ["emit"]
        return emitted
    built = build_from_command(emitted.command, include_env=include_env)
    built.meta = {
        **built.meta,
        "pipeline": ["emit", *list(built.meta.get("pipeline") or [])],
        "brief_sha256": hashlib.sha256(brief.encode("utf-8")).hexdigest()[:16],
        "emit_command_hash": emitted.command_hash,
    }
    built.op = "spatial3d.build_from_prose"
    return built


__all__ = [
    "Spatial3DResult",
    "build_from_command",
    "build_from_prose",
    "compile_form",
    "emit_form",
    "health",
    "primer",
    "to_location_env",
]
