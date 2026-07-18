"""Morpheuse-owned native 3D solve and previs provider.

This module is the authoritative handoff from authored ``FrameSceneIntent`` to
persisted camera/placement truth. It uses the factored deterministic kernel and
the packaged software renderer in-process; it never probes HTTP, Node, or a
sibling checkout.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Optional

from PIL import Image, ImageDraw, ImageFont

from pipeline.spatial.constructs import (
    CANONICAL_COORDINATE_SYSTEM,
    LocationConstruct,
    SpatialContractError,
    content_hash,
    file_hash,
)


class NativeSpatialProvider:
    """Small compatibility facade over the native geometry/render kernel."""

    backend = "native3d"

    def __init__(self) -> None:
        from pipeline.spatial.native3d import engine

        self.engine = engine

    def health(self) -> dict[str, Any]:
        ping = self.engine.ping()
        return {
            "ok": bool(ping.get("pong")),
            "backend": self.backend,
            "in_process": True,
            "packaged": True,
            "ops": list(ping.get("ops") or []),
        }

    def ping(self) -> dict[str, Any]:
        return self.health()

    def solve_frame(
        self, env: dict[str, Any], entities: list[dict[str, Any]], camera: dict[str, Any]
    ) -> dict[str, Any]:
        return self.engine.solve_frame(env or {}, entities or [], camera or {})

    def build_location(self, env: dict[str, Any]) -> dict[str, Any]:
        return self.engine.build_location(env or {})

    def render_svg(
        self,
        env: dict[str, Any],
        entities: list[dict[str, Any]],
        camera: dict[str, Any],
        solve: Optional[dict[str, Any]] = None,
        opts: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        return self.engine.render_svg(
            env or {}, entities or [], camera or {}, solve=solve, opts=opts or {}
        )

    def render_capture(
        self,
        env: dict[str, Any],
        entities: list[dict[str, Any]],
        camera: dict[str, Any],
        out_path: str | Path,
        solve: Optional[dict[str, Any]] = None,
        opts: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        return self.engine.render_capture(
            env or {},
            entities or [],
            camera or {},
            out_path=str(out_path),
            solve=solve,
            opts=opts or {},
        )


def native3d_health() -> dict[str, Any]:
    try:
        from pipeline.spatial.media3d.render import render_labeled_frame  # noqa: F401

        return NativeSpatialProvider().health()
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "backend": "native3d",
            "in_process": True,
            "error": f"{type(exc).__name__}: {exc}"[:300],
        }


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if hasattr(value, "model_dump"):
        return dict(value.model_dump(mode="json"))
    return {}


def _canonicalize_conflicting_rig_camera(frame: Any) -> bool:
    """Convert a model-style target rig into a solver-valid focus camera.

    A rig is an exact pose plus auto-aim, so it cannot also promise an
    independent cardinal direction. When it targets cast, focus retains the
    narrative intent (the cast remains framed and the cardinal stays the
    background contract) without an impossible position/aim constraint.
    """
    intent = getattr(frame, "scene_intent", None)
    camera = getattr(intent, "camera", None) if intent is not None else None
    if camera is None or str(getattr(camera, "mode", "") or "").lower() != "rig":
        return False

    targets = [str(item).strip() for item in (getattr(camera, "targets", None) or []) if str(item).strip()]
    cast_ids = [
        str(getattr(item, "entity_id", "") or "").strip()
        for item in (getattr(intent, "placements", None) or [])
        if str(getattr(item, "entity_id", "") or "").startswith("cast_")
    ]
    target = next((item for item in targets if item in cast_ids), "")
    if not target:
        return False

    camera.mode = "focus"
    camera.x = 0.0
    camera.z = 0.0
    camera.on = target
    camera.also = [item for item in targets if item.startswith("cast_") and item != target]
    camera.ots = ""
    camera.angle = ""
    camera.dist = 0.0
    camera.targets = []
    camera.position = ""
    camera.pos_dist = None
    return True


def _engine_to_canonical_point(point: Mapping[str, Any]) -> dict[str, float]:
    return {
        "x": float(point.get("x") or 0.0),
        "y": float(point.get("y") or 0.0),
        "z": -float(point.get("z") or 0.0),
    }


def _entity_chest_y(entity: Mapping[str, Any], solved: Mapping[str, Any]) -> float:
    base = float(solved.get("base_y") or entity.get("elevation") or 0.0)
    posture = str(entity.get("posture") or "standing").lower()
    if posture in {"sitting", "seated", "crouching", "kneeling"}:
        return base + 0.8
    if posture in {"lying", "falling", "prone"}:
        return base + 0.35
    return base + 1.15


def _resolved_camera(
    *,
    env: Mapping[str, Any],
    entities: list[dict[str, Any]],
    input_camera: Mapping[str, Any],
    solve: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(engine/media camera, canonical persisted camera)``."""
    solved_camera = dict(solve.get("camera") or {})
    pos = dict(solved_camera.get("pos") or input_camera.get("pos") or {})
    forward = dict(solved_camera.get("forward") or {"x": 0.0, "z": -1.0})
    elevation = float(input_camera.get("elevation_m") or 0.0)
    explicit_height = solved_camera.get("height_m")
    if explicit_height is None:
        explicit_height = input_camera.get("height_m")
    vertical = str(solved_camera.get("vertical") or "level")
    if explicit_height is None:
        height = 4.0 if vertical == "above" else 0.55 if vertical == "low" else 1.6
    else:
        height = float(explicit_height)
    eye = {
        "x": float(pos.get("x") or 0.0),
        "y": elevation + height,
        "z": float(pos.get("z") or 0.0),
    }

    entity_by_id = {str(item.get("id") or ""): item for item in entities}
    solve_by_id = {
        str(item.get("id") or ""): item for item in (solve.get("entities") or [])
    }
    target_ids = [str(x) for x in (solved_camera.get("targets") or []) if str(x)]
    if not target_ids:
        look_id = str(input_camera.get("look_at") or "")
        if look_id:
            target_ids = [look_id]
    targets: list[dict[str, float]] = []
    for target_id in target_ids:
        ent = entity_by_id.get(target_id)
        solved = solve_by_id.get(target_id) or {}
        if not ent:
            continue
        point = dict(ent.get("pos") or {})
        targets.append({
            "x": float(point.get("x") or 0.0),
            "y": _entity_chest_y(ent, solved),
            "z": float(point.get("z") or 0.0),
        })

    if targets:
        look = {
            axis: sum(point[axis] for point in targets) / len(targets)
            for axis in ("x", "y", "z")
        }
    else:
        grid = env.get("grid") or {}
        reach = max(
            3.0,
            0.45 * max(float(grid.get("width") or 8.0), float(grid.get("depth") or 8.0)),
        )
        look = {
            "x": eye["x"] + float(forward.get("x") or 0.0) * reach,
            "y": elevation + (0.2 if vertical == "above" else 1.2),
            "z": eye["z"] + float(forward.get("z") or 0.0) * reach,
        }
    fov = float(input_camera.get("fov_deg") or input_camera.get("fov") or 48.0)
    engine_camera = {
        "eye": eye,
        "look": look,
        "look_at": look,
        "up": {"x": 0.0, "y": 1.0, "z": 0.0},
        "fov_deg": fov,
    }
    canonical = {
        "coordinate_system": CANONICAL_COORDINATE_SYSTEM,
        "mode": str(solved_camera.get("mode") or input_camera.get("mode") or "global"),
        "facing": str(solve.get("camera_facing") or solved_camera.get("cardinal") or ""),
        "eye": _engine_to_canonical_point(eye),
        "look_at": _engine_to_canonical_point(look),
        "up": {"x": 0.0, "y": 1.0, "z": 0.0},
        "forward": {
            "x": float(forward.get("x") or 0.0),
            "y": 0.0,
            "z": -float(forward.get("z") or 0.0),
        },
        "fov_deg": fov,
        "aspect_ratio": "16:9",
        "engine_input": {
            "coordinate_system": "native3d_engine_xz_v1",
            **dict(input_camera),
        },
    }
    return engine_camera, canonical


def _resolved_placements(
    entities: list[dict[str, Any]], solve: Mapping[str, Any]
) -> list[dict[str, Any]]:
    solved_by_id = {
        str(item.get("id") or ""): item for item in (solve.get("entities") or [])
    }
    out: list[dict[str, Any]] = []
    for entity in entities:
        entity_id = str(entity.get("id") or "")
        solved = solved_by_id.get(entity_id) or {}
        pos = dict(entity.get("pos") or solved.get("world_pos") or {})
        canonical_pos = _engine_to_canonical_point({
            "x": pos.get("x") or 0.0,
            "y": solved.get("base_y") or entity.get("elevation") or 0.0,
            "z": pos.get("z") or 0.0,
        })
        world_facing = dict(solved.get("world_facing") or {})
        out.append({
            "entity_id": entity_id,
            "kind": str(entity.get("kind") or ""),
            "coordinate_system": CANONICAL_COORDINATE_SYSTEM,
            "position": canonical_pos,
            "facing": entity.get("facing") or "",
            "facing_vector": {
                "x": float(world_facing.get("x") or 0.0),
                "y": 0.0,
                "z": -float(world_facing.get("z") or 0.0),
            },
            "looking_at": entity.get("looking_at") or "",
            "posture": entity.get("posture") or "standing",
            "surface": entity.get("surface") or "floor",
            "pose": dict(entity.get("pose") or {}),
            "screen_projection": {
                "position": solved.get("screen_position") or "",
                "x_norm": solved.get("screen_x_norm"),
                "vertical_screen": solved.get("vertical_screen") or "level",
                "depth": solved.get("depth") or "",
                "forward_distance_m": solved.get("forward_distance"),
                "off_screen": bool(solved.get("off_screen")),
                "block_token": solved.get("position_block_token") or "",
            },
        })
    return out


def resolve_authored_frame_scene(
    location: Any,
    frame: Any,
    construct: LocationConstruct,
    *,
    registry: Optional[Mapping[str, Any]] = None,
    provider: Optional[NativeSpatialProvider] = None,
) -> dict[str, Any]:
    """Compile one exact authored frame without heuristic replacement."""
    from pipeline.graph.directional_bridge import build_engine_inputs

    provider = provider or NativeSpatialProvider()
    _canonicalize_conflicting_rig_camera(frame)
    inputs = build_engine_inputs(location, frame, registry=registry)
    if inputs is None:
        raise SpatialContractError(
            f"frame {getattr(frame, 'frame_id', '')} requires floorplan + scene_intent + camera"
        )
    built_env, entities, input_camera = inputs
    if content_hash(built_env) != content_hash(construct.engine_env):
        raise SpatialContractError(
            f"frame {getattr(frame, 'frame_id', '')} floorplan does not match construct {construct.construct_hash[:12]}"
        )
    env = construct.engine_env
    solve = provider.solve_frame(env, entities, input_camera)
    render_camera, canonical_camera = _resolved_camera(
        env=env,
        entities=entities,
        input_camera=input_camera,
        solve=solve,
    )
    placements = _resolved_placements(entities, solve)
    intent = getattr(frame, "scene_intent", None)
    intent_payload = _as_dict(intent)
    canonical_camera["authored_intent"] = dict(intent_payload.get("camera") or {})
    canonical_camera["authored_intent_coordinate_system"] = (
        "morpheus_normalized_location_v1 (+x east, +z north, range -1..1)"
    )
    authored_facing = str(
        _as_dict(getattr(intent, "camera", None)).get("facing")
        or input_camera.get("facing")
        or ""
    ).lower()
    resolved_facing = str(solve.get("camera_facing") or "").lower()
    solved_camera = _as_dict(solve.get("camera"))
    authored_engine_pos = None
    if input_camera.get("position_authored"):
        candidate = input_camera.get("pos") or input_camera.get("position")
        if isinstance(candidate, Mapping):
            authored_engine_pos = {
                "x": float(candidate.get("x") or 0.0),
                "z": float(candidate.get("z") or 0.0),
            }
    resolved_engine_pos = _as_dict(solved_camera.get("pos"))
    position_preserved = True
    if authored_engine_pos is not None:
        position_preserved = all(
            abs(float(resolved_engine_pos.get(axis) or 0.0) - authored_engine_pos[axis])
            <= 1e-6
            for axis in ("x", "z")
        )
    offscreen = [
        item["entity_id"]
        for item in placements
        if item.get("kind") == "cast"
        and bool((item.get("screen_projection") or {}).get("off_screen"))
    ]
    required_targets: set[str] = set()
    mode = str(input_camera.get("mode") or "global")
    if mode == "rig":
        required_targets.update(str(item) for item in input_camera.get("targets") or [])
    elif mode == "focus":
        required_targets.add(str(input_camera.get("on") or ""))
        required_targets.update(str(item) for item in input_camera.get("also") or [])
        required_targets.add(str(input_camera.get("ots") or ""))
    elif str(input_camera.get("look_at") or "").startswith("cast_"):
        required_targets.add(str(input_camera.get("look_at")))
    required_targets.discard("")
    required_offscreen = sorted(required_targets.intersection(offscreen))
    facing_preserved = (
        not authored_facing
        or authored_facing in {"above", "low"}
        or authored_facing == resolved_facing
    )
    validation = {
        "construct_hash_matches": True,
        "authored_camera_facing": authored_facing,
        "resolved_camera_facing": resolved_facing,
        "camera_facing_preserved": facing_preserved,
        "camera_position_preserved": position_preserved,
        "authored_camera_preserved": facing_preserved and position_preserved,
        "authored_placement_count": len(intent_payload.get("placements") or []),
        "resolved_placement_count": len(placements),
        "offscreen_cast_ids": offscreen,
        "required_offscreen_cast_ids": required_offscreen,
    }
    if not facing_preserved:
        raise SpatialContractError(
            f"frame {getattr(frame, 'frame_id', '')} authored camera facing "
            f"{authored_facing!r} but native solve produced {resolved_facing!r}"
        )
    if not position_preserved:
        raise SpatialContractError(
            f"frame {getattr(frame, 'frame_id', '')} native solve moved the authored camera position"
        )
    if required_offscreen:
        raise SpatialContractError(
            f"frame {getattr(frame, 'frame_id', '')} required targets are off screen: "
            + ", ".join(required_offscreen)
        )
    return {
        "env": env,
        "entities": entities,
        "input_camera": input_camera,
        "solve": solve,
        "render_camera": render_camera,
        "canonical_camera": canonical_camera,
        "placements": placements,
        "intent_hash": content_hash(intent_payload),
        "solve_hash": content_hash(solve),
        "validation": validation,
    }


def _spawn_token(value: str) -> str:
    import re

    return re.sub(r"[^A-Za-z0-9]+", "_", str(value or "")).strip("_")


def _structure_position(env: Mapping[str, Any], identifier: str) -> dict[str, float] | None:
    for item in env.get("structures") or []:
        if isinstance(item, Mapping) and str(item.get("id") or "") == identifier:
            pos = item.get("pos") or {}
            return {"x": float(pos.get("x") or 0.0), "z": float(pos.get("z") or 0.0)}
    return None


def _selector_position(env: Mapping[str, Any], identifier: str) -> dict[str, float] | None:
    """Resolve an exact BUILD id or the stable first match for ``prefix*``."""

    exact = _structure_position(env, identifier)
    if exact is not None or not identifier.endswith("*"):
        return exact
    prefix = identifier[:-1]
    candidates = sorted(
        str(item.get("id") or "")
        for item in env.get("structures") or []
        if isinstance(item, Mapping) and str(item.get("id") or "").startswith(prefix)
    )
    return _structure_position(env, candidates[0]) if candidates else None


def _act_tableau(lines: list[str]) -> dict[str, dict[str, str]]:
    """Parse the operational subset of compiled SpatialLang A statements."""

    tableau: dict[str, dict[str, str]] = {}
    for raw in lines:
        line = str(raw or "").strip()
        if not line.startswith("A "):
            continue
        for clause in line[1:].strip().split(";"):
            tokens = [token for token in clause.strip().split() if not token.startswith("@t=")]
            if not tokens:
                continue
            subject = tokens[0]
            fields = tableau.setdefault(subject, {})
            for token in tokens[1:]:
                if "=" in token:
                    key, value = token.split("=", 1)
                    if key and value:
                        fields[key] = value
    return tableau


def _validate_spatial_slice(
    spatial_slice: Mapping[str, Any],
    *,
    construct: LocationConstruct,
    graph: Any,
    beat: Any,
    frame: Any,
) -> None:
    expected = {
        "slice_kind": "spatial_frame_acts",
        "scene_id": str(beat.scene_id),
        "beat_id": str(beat.beat_id),
        "frame_id": str(frame.frame_id),
        "location_id": str(beat.location_id),
        "world_hash": str(graph.spatial_world.world_hash),
        "construct_hash": str(construct.construct_hash),
        "act_hash": str(beat.act.act_hash),
    }
    mismatches = [
        f"{key}={spatial_slice.get(key)!r} expected {value!r}"
        for key, value in expected.items()
        if str(spatial_slice.get(key) or "") != value
    ]
    if list(spatial_slice.get("act_lines") or []) != list(beat.act.lines):
        mismatches.append("act_lines differ from the compiled beat ACTS")
    if list(spatial_slice.get("visible_entity_ids") or []) != list(frame.visible_entity_ids):
        mismatches.append("visible_entity_ids differ from the mechanical frame")
    if mismatches:
        raise SpatialContractError(
            f"frame {frame.frame_id} rejected spatial ACTS slice: " + "; ".join(mismatches)
        )


def _camera_position_clear(env: Mapping[str, Any], x: float, z: float) -> bool:
    grid = env.get("grid") or {}
    half_w = max(1.0, float(grid.get("width") or 8.0) / 2.0) - 0.35
    half_d = max(1.0, float(grid.get("depth") or 8.0) / 2.0) - 0.35
    if abs(x) > half_w or abs(z) > half_d:
        return False
    for item in env.get("structures") or []:
        if not isinstance(item, Mapping):
            continue
        pos = item.get("pos") or {}
        size = item.get("size") or {}
        width = float(size.get("w") or size.get("width") or 0.0)
        depth = float(size.get("d") or size.get("depth") or 0.0)
        height = float(size.get("h") or size.get("height") or 0.0)
        # Floors and paths are not camera-volume collisions.
        if height <= 0.25:
            continue
        if (
            abs(x - float(pos.get("x") or 0.0)) <= width / 2.0 + 0.35
            and abs(z - float(pos.get("z") or 0.0)) <= depth / 2.0 + 0.35
        ):
            return False
    return True


def resolve_graph_v5_frame_scene(
    construct: LocationConstruct,
    graph: Any,
    beat: Any,
    frame: Any,
    *,
    provider: Optional[NativeSpatialProvider] = None,
    spatial_slice: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve one graph-v5 camera against its compiled native construct.

    Graph-v5 ACTS intentionally omit camera statements.  Cast spawn anchors
    come from BUILD ``C`` statements, beat positions override those anchors,
    and the six camera intents are solved mechanically with collision checks.
    """
    provider = provider or NativeSpatialProvider()
    env = dict(construct.engine_env or {})
    if not isinstance(env.get("grid"), Mapping) or not isinstance(env.get("structures"), list):
        raise SpatialContractError(
            f"construct {construct.construct_hash[:12]} has no native3d geometry"
        )
    if spatial_slice is not None:
        _validate_spatial_slice(
            spatial_slice,
            construct=construct,
            graph=graph,
            beat=beat,
            frame=frame,
        )

    casts = {str(item.cast_id): item for item in getattr(graph, "cast", [])}
    props = {str(item.prop_id): item for item in getattr(graph, "props", [])}
    positions = {
        str(item.entity_id): item for item in (getattr(beat, "entity_positions", None) or [])
    }
    spawn_anchors = dict(env.get("spawn_anchors") or {})
    visible_ids = list(dict.fromkeys(str(item) for item in (frame.visible_entity_ids or []) if str(item)))
    tableau = _act_tableau(list(getattr(beat.act, "lines", None) or []))
    token_to_cast_id = {
        _spawn_token(str(item.name or item.cast_id)): cast_id for cast_id, item in casts.items()
    }
    base_positions: dict[str, dict[str, float]] = {}
    base_facing: dict[str, float] = {}
    anchor_counts: dict[str, int] = {}
    for entity_id in visible_ids:
        authored = positions.get(entity_id)
        if authored is not None:
            base_positions[entity_id] = {"x": float(authored.x), "z": -float(authored.z)}
            base_facing[entity_id] = float(authored.facing_degrees)
        elif entity_id in props and (structure_pos := _structure_position(env, entity_id)) is not None:
            base_positions[entity_id] = structure_pos
            base_facing[entity_id] = 0.0
        elif entity_id in casts:
            token = _spawn_token(str(casts[entity_id].name or entity_id))
            anchor_id = str(spawn_anchors.get(token) or "")
            anchor = _structure_position(env, anchor_id) or {"x": 0.0, "z": 0.0}
            serial = anchor_counts.get(anchor_id, 0)
            anchor_counts[anchor_id] = serial + 1
            base_positions[entity_id] = {
                "x": anchor["x"] + (serial % 3 - 1) * 0.65,
                "z": anchor["z"] + (serial // 3) * 0.65,
            }
            base_facing[entity_id] = 0.0
        else:
            raise SpatialContractError(
                f"frame {frame.frame_id} entity {entity_id} has no authored position or BUILD anchor"
            )

    entities: list[dict[str, Any]] = []
    for index, entity_id in enumerate(visible_ids):
        authored = positions.get(entity_id)
        pos = dict(base_positions[entity_id])
        facing_degrees = base_facing[entity_id]
        act = tableau.get(_spawn_token(str(casts[entity_id].name or entity_id)), {}) if entity_id in casts else {}
        relation = next(
            ((key, act[key]) for key in ("sit", "lay", "kne", "on", "adj", "sep", "dep") if act.get(key)),
            None,
        )
        if relation is not None and authored is None:
            relation_name, target_name = relation
            target_id = token_to_cast_id.get(target_name, target_name)
            target_pos = base_positions.get(target_id) or _selector_position(env, target_name)
            if target_pos is None:
                raise SpatialContractError(
                    f"frame {frame.frame_id} ACTS relation {relation_name} references "
                    f"unresolved target {target_name}"
                )
            offsets = {
                "sit": (0.0, 0.15),
                "lay": (0.0, 0.0),
                "kne": (0.0, 0.35),
                "on": (0.0, 0.25),
                "adj": (0.8, 0.0),
                "sep": (1.8, 0.0),
                "dep": (0.0, 1.5),
            }
            offset_x, offset_z = offsets[relation_name]
            pos = {"x": target_pos["x"] + offset_x, "z": target_pos["z"] + offset_z}
        face_target = act.get("face")
        if face_target:
            target_id = token_to_cast_id.get(face_target, face_target)
            target_pos = base_positions.get(target_id) or _selector_position(env, face_target)
            if target_pos is not None:
                facing_degrees = math.degrees(
                    math.atan2(target_pos["x"] - pos["x"], target_pos["z"] - pos["z"])
                ) % 360.0
        facing_cardinal = ("north", "east", "south", "west")[
            int((facing_degrees + 45.0) // 90.0) % 4
        ]
        state = next(
            (item.state_id for item in frame.bound_states if item.entity_id == entity_id),
            "",
        )
        label = (
            str(casts[entity_id].name or entity_id)
            if entity_id in casts
            else str(props[entity_id].name or entity_id)
        )
        posture = act.get("pose") or (
            "seated" if "sit" in act else "lying" if "lay" in act else "kneeling" if "kne" in act else "standing"
        )
        entities.append(
            {
                "id": entity_id,
                "kind": "cast" if entity_id in casts else "prop",
                "label": label,
                "pos": pos,
                "elevation": float(getattr(authored, "y", 0.0) or 0.0),
                "facing": facing_cardinal,
                "posture": posture,
                "surface": "floor",
                "looking_at": face_target or "",
                "pose": {"state_id": state},
            }
        )

    targets = [item for item in frame.camera.target_entity_ids if item in visible_ids]
    if not targets:
        targets = visible_ids[:]
    points = [item["pos"] for item in entities if item["id"] in targets]
    target = {
        "x": sum(float(item["x"]) for item in points) / len(points) if points else 0.0,
        "z": sum(float(item["z"]) for item in points) / len(points) if points else 0.0,
    }
    distance_by_scale = {
        "establishing": 10.0, "wide": 7.5, "medium": 5.0,
        "close": 3.0, "detail": 2.2,
    }
    grid = env.get("grid") or {}
    room_limit = max(
        1.5,
        min(float(grid.get("width") or 8.0), float(grid.get("depth") or 8.0)) * 0.40,
    )
    distance = min(distance_by_scale.get(str(frame.camera.shot_scale), 5.0), room_limit)
    authored_azimuth = float(frame.camera.azimuth_degrees)
    chosen: tuple[float, float, float] | None = None
    for step in range(24):
        azimuth = (authored_azimuth + step * 15.0) % 360.0
        radians = math.radians(azimuth)
        x = target["x"] + math.sin(radians) * distance
        z = target["z"] + math.cos(radians) * distance
        if _camera_position_clear(env, x, z):
            chosen = (x, z, azimuth)
            break
    if chosen is None:
        raise SpatialContractError(f"frame {frame.frame_id} has no collision-free camera position")
    x, z, solved_azimuth = chosen
    height = 4.0 if frame.camera.elevation == "high" else 0.65 if frame.camera.elevation == "low" else 1.6
    fov = 58.0 if frame.camera.shot_scale in {"establishing", "wide"} else 46.0 if frame.camera.shot_scale == "medium" else 35.0
    input_camera = {
        "mode": "rig",
        "position_authored": True,
        "position": {"x": x, "z": z},
        "pos": {"x": x, "z": z},
        "targets": targets,
        "height_m": height,
        "fov_deg": fov,
        "authored_azimuth_degrees": authored_azimuth,
        "solved_azimuth_degrees": solved_azimuth,
    }
    solve = provider.solve_frame(env, entities, input_camera)
    render_camera, canonical_camera = _resolved_camera(
        env=env,
        entities=entities,
        input_camera=input_camera,
        solve=solve,
    )
    placements = _resolved_placements(entities, solve)
    required_offscreen = [
        item["entity_id"]
        for item in placements
        if item["entity_id"] in targets and bool((item.get("screen_projection") or {}).get("off_screen"))
    ]
    if required_offscreen:
        raise SpatialContractError(
            f"frame {frame.frame_id} required targets are off screen: {', '.join(required_offscreen)}"
        )
    intent_payload = frame.camera.model_dump(mode="json")
    canonical_camera["authored_intent"] = intent_payload
    validation = {
        "construct_hash_matches": True,
        "collision_free": True,
        "required_targets_visible": True,
        "authored_azimuth_degrees": authored_azimuth,
        "solved_azimuth_degrees": solved_azimuth,
        "camera_adjusted_for_collision": abs(solved_azimuth - authored_azimuth) > 1e-6,
        "resolved_placement_count": len(placements),
        "spatial_acts_slice_valid": spatial_slice is not None,
        "act_tableau_subject_count": len(tableau),
    }
    return {
        "env": env,
        "entities": entities,
        "input_camera": input_camera,
        "solve": solve,
        "render_camera": render_camera,
        "canonical_camera": canonical_camera,
        "placements": placements,
        "intent_hash": content_hash(intent_payload),
        "solve_hash": content_hash(solve),
        "validation": validation,
    }


def _scene3d(scene: Mapping[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    env = dict(scene.get("env") or {})
    entities = list(scene.get("entities") or [])
    structures = [dict(item) for item in (env.get("structures") or []) if isinstance(item, Mapping)]
    solved_by_id = {
        str(item.get("id") or ""): item for item in ((scene.get("solve") or {}).get("entities") or [])
    }
    actors: list[dict[str, Any]] = []
    for entity in entities:
        kind = str(entity.get("kind") or "").lower()
        solved = solved_by_id.get(str(entity.get("id") or "")) or {}
        pos = dict(entity.get("pos") or {})
        base_y = float(solved.get("base_y") or entity.get("elevation") or 0.0)
        if kind in {"cast", "person", "actor", "character"}:
            actors.append({
                "cast_id": str(entity.get("id") or ""),
                "name": str(entity.get("label") or entity.get("id") or "actor"),
                "pos": {
                    "x": float(pos.get("x") or 0.0),
                    "y": base_y,
                    "z": float(pos.get("z") or 0.0),
                },
                "posture": entity.get("posture") or "standing",
                "facing": entity.get("facing") or "",
                "look_at": entity.get("looking_at") or "",
                "pose_description": json.dumps(entity.get("pose") or {}, sort_keys=True),
                "expression": "neutral",
            })
        else:
            prop = dict(entity)
            prop["id"] = str(entity.get("id") or "prop")
            prop["label"] = str(entity.get("label") or prop["id"])
            prop["desc"] = str(entity.get("label") or prop["id"])
            prop["pos"] = {
                "x": float(pos.get("x") or 0.0),
                "y": base_y,
                "z": float(pos.get("z") or 0.0),
            }
            structures.append(prop)
    walls = []
    for wall in env.get("walls") or []:
        if not isinstance(wall, Mapping):
            continue
        item = dict(wall)
        item.setdefault("design", item.get("desc") or f"{item.get('side', 'wall')} wall")
        walls.append(item)
    return ({
        "location_id": str(env.get("id") or "location"),
        "units": "m",
        "env": {
            **env,
            "walls": walls,
            "structures": structures,
        },
    }, actors)


def _artifact_ref(project_dir: Path, path: Path, kind: str) -> dict[str, Any]:
    width = height = 0
    try:
        with Image.open(path) as image:
            width, height = image.size
    except Exception:  # noqa: BLE001
        pass
    return {
        "kind": kind,
        "path": str(path.relative_to(project_dir)).replace("\\", "/"),
        "sha256": file_hash(path),
        "media_type": "image/png" if path.suffix.lower() == ".png" else "application/octet-stream",
        "width": int(width),
        "height": int(height),
    }


def _render_plan(scene: Mapping[str, Any], out_path: Path, *, width: int = 1024, height: int = 768) -> None:
    """Render a genuine top-down plan with camera cone and exact placements."""
    env = scene.get("env") or {}
    grid = env.get("grid") or {}
    room_w = max(1.0, float(grid.get("width") or 8.0))
    room_d = max(1.0, float(grid.get("depth") or 8.0))
    margin = 64
    scale = min((width - 2 * margin) / room_w, (height - 2 * margin) / room_d)
    cx, cy = width * 0.5, height * 0.5

    def xy(point: Mapping[str, Any]) -> tuple[float, float]:
        return (
            cx + float(point.get("x") or 0.0) * scale,
            cy + float(point.get("z") or 0.0) * scale,
        )

    image = Image.new("RGB", (width, height), (22, 25, 31))
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default()
    except Exception:  # noqa: BLE001
        font = None
    left, top = xy({"x": -room_w / 2, "z": -room_d / 2})
    right, bottom = xy({"x": room_w / 2, "z": room_d / 2})
    draw.rectangle((left, top, right, bottom), fill=(215, 218, 222), outline=(40, 44, 50), width=5)
    for step in range(1, int(math.ceil(room_w))):
        x, _ = xy({"x": -room_w / 2 + step, "z": 0})
        draw.line((x, top, x, bottom), fill=(186, 190, 196), width=1)
    for step in range(1, int(math.ceil(room_d))):
        _, y = xy({"x": 0, "z": -room_d / 2 + step})
        draw.line((left, y, right, y), fill=(186, 190, 196), width=1)

    for structure in env.get("structures") or []:
        if not isinstance(structure, Mapping):
            continue
        pos = structure.get("pos") or {}
        size = structure.get("size") or {}
        sw = float(size.get("w") or size.get("width") or 0.8) * scale
        sd = float(size.get("d") or size.get("depth") or 0.8) * scale
        x, y = xy(pos)
        draw.rectangle((x - sw / 2, y - sd / 2, x + sw / 2, y + sd / 2), fill=(105, 113, 124), outline=(36, 40, 46), width=2)
        draw.text((x + 4, y + 4), str(structure.get("label") or structure.get("id") or "set"), fill=(20, 22, 26), font=font)

    for entity in scene.get("entities") or []:
        pos = entity.get("pos") or {}
        x, y = xy(pos)
        kind = str(entity.get("kind") or "")
        fill = (58, 112, 190) if kind == "cast" else (184, 124, 48)
        draw.ellipse((x - 10, y - 10, x + 10, y + 10), fill=fill, outline=(255, 255, 255), width=2)
        draw.text((x + 12, y - 8), str(entity.get("id") or kind), fill=(12, 14, 18), font=font)

    camera = (scene.get("solve") or {}).get("camera") or {}
    cam_pos = camera.get("pos") or {}
    forward = camera.get("forward") or {"x": 0.0, "z": -1.0}
    x, y = xy(cam_pos)
    fx = float(forward.get("x") or 0.0)
    fz = float(forward.get("z") or 0.0)
    draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=(226, 52, 73), outline=(255, 255, 255), width=2)
    draw.line((x, y, x + fx * 80, y + fz * 80), fill=(226, 52, 73), width=5)
    draw.text((margin, 20), f"{env.get('id', 'location')} · exact native3d plan · N ↑", fill=(235, 238, 242), font=font)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path, format="PNG", optimize=True)


def render_native_frame_artifacts(
    project_dir: Path | str,
    *,
    frame_id: str,
    scene: Mapping[str, Any],
    width: int = 1280,
    height: int = 720,
) -> dict[str, Any]:
    """Write separate clean conditioning, labeled review, and top-plan plates."""
    from pipeline.spatial.media3d.render import render_labeled_frame

    project_dir = Path(project_dir)
    out_dir = project_dir / "frames" / "grounding"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in frame_id)
    clean_path = out_dir / f"{safe}_cam.png"
    review_path = out_dir / f"{safe}_review.png"
    plan_path = out_dir / f"{safe}_plan.png"
    scene3d, actors = _scene3d(scene)
    camera = dict(scene.get("render_camera") or {})

    clean = render_labeled_frame(
        scene3d,
        actors,
        camera,
        width=int(width),
        height=int(height),
        conditioning=True,
        show_labels=False,
        clamp_camera=False,
    )
    clean.save(clean_path, format="PNG", optimize=True)
    review = render_labeled_frame(
        scene3d,
        actors,
        camera,
        width=min(int(width), 1024),
        height=min(int(height), 576),
        conditioning=True,
        show_labels=True,
        clamp_camera=False,
    )
    review.save(review_path, format="PNG", optimize=True)
    _render_plan(scene, plan_path)
    artifacts = {
        "clean_pov": _artifact_ref(project_dir, clean_path, "clean_pov"),
        "review_pov": _artifact_ref(project_dir, review_path, "review_pov"),
        "plan": _artifact_ref(project_dir, plan_path, "plan"),
    }
    return {
        "clean_pov_path": artifacts["clean_pov"]["path"],
        "review_pov_path": artifacts["review_pov"]["path"],
        "plan_path": artifacts["plan"]["path"],
        "artifacts": artifacts,
        "actor_count": len(actors),
        "renderer": "native3d_media3d",
    }


__all__ = [
    "NativeSpatialProvider",
    "native3d_health",
    "render_native_frame_artifacts",
    "resolve_authored_frame_scene",
    "resolve_graph_v5_frame_scene",
]
