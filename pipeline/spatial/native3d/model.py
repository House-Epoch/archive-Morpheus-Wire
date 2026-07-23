# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Typed, graph-ready data model for map + geometry data.

The geometry core (:mod:`directional_engine.geometry`) operates on plain JSON
dicts so the wire contract round-trips untouched through the CLI / HTTP layers.
This module is the *typed* layer over that contract: a set of dataclasses that
validate, document, and normalize a scene.

It is deliberately structured as a flat collection of identified nodes
(walls, openings, structures, entities — each with an ``id`` and a position),
which is the natural seed for the planned DAG / node-graph architecture: every
``*.id`` is a graph node key and the anchor grammar ("table:n", "cast_a") is an
edge reference between them. Keep this module the single source of truth for the
schema; geometry stays schema-agnostic.

Every dataclass provides ``to_dict()`` / ``from_dict()`` so a typed scene and
the raw engine contract are interchangeable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .vocab import CAM_DIRECTION_VOCAB

# ---------------------------------------------------------------------------
# Small helpers.
# ---------------------------------------------------------------------------
Number = float


def _vec(d: Any, default: Optional[dict] = None) -> Optional[dict[str, float]]:
    if d is None:
        return default
    if isinstance(d, dict):
        return {"x": float(d.get("x", 0.0)), "z": float(d.get("z", 0.0))}
    return default


def _drop_none(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


# ---------------------------------------------------------------------------
# Environment nodes.
# ---------------------------------------------------------------------------
@dataclass
class Opening:
    """A door / window / arch / passage cut into a wall.

    ``offset`` runs -1..1 along the wall span (0 = centered). ``elevation`` is
    "lifted" for windows (off the floor) else "floor".
    """

    type: str = "passage"
    desc: str = ""
    offset: Number = 0.0
    elevation: str = ""
    id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "id": self.id, "type": self.type, "desc": self.desc,
            "offset": self.offset, "elevation": self.elevation or None,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Opening":
        return cls(
            type=str(d.get("type") or "passage"),
            desc=str(d.get("desc") or ""),
            offset=float(d.get("offset") or 0.0),
            elevation=str(d.get("elevation") or ""),
            id=d.get("id"),
        )


@dataclass
class Wall:
    """One cardinal wall of the room and its openings."""

    side: str  # north | south | east | west
    desc: str = ""
    height: Optional[Number] = None
    openings: list[Opening] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "side": self.side, "desc": self.desc,
            "height": self.height,
            "openings": [o.to_dict() for o in self.openings] or None,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Wall":
        return cls(
            side=str(d.get("side") or ""),
            desc=str(d.get("desc") or ""),
            height=(float(d["height"]) if d.get("height") is not None else None),
            openings=[Opening.from_dict(o) for o in (d.get("openings") or [])],
        )


@dataclass
class Structure:
    """A fixed feature / furniture node placed on the floor.

    Positions are WORLD units (room-center origin). ``shape`` is one of the
    STRUCT_SHAPES vocab; ``size`` is {w,d,h} world dims; ``landmark`` flags it
    for the location-view derivation.
    """

    id: str
    pos: dict[str, float] = field(default_factory=lambda: {"x": 0.0, "z": 0.0})
    desc: str = ""
    shape: str = "box"
    size: Optional[dict[str, float]] = None
    height: Optional[Number] = None
    landmark: bool = False
    color: Optional[str] = None
    label: Optional[str] = None
    kind_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "id": self.id, "pos": self.pos, "desc": self.desc,
            "shape": self.shape, "size": self.size, "height": self.height,
            "landmark": self.landmark or None,
            "color": self.color, "label": self.label,
            "kind_id": self.kind_id,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Structure":
        return cls(
            id=str(d.get("id") or ""),
            pos=_vec(d.get("pos"), {"x": 0.0, "z": 0.0}),
            desc=str(d.get("desc") or ""),
            shape=str(d.get("shape") or "box"),
            size=d.get("size"),
            height=(float(d["height"]) if d.get("height") is not None else None),
            landmark=bool(d.get("landmark")),
            color=d.get("color"),
            label=d.get("label"),
            kind_id=d.get("kind_id"),
        )


@dataclass
class Env:
    """The top-down room model: grid extent, walls, structures."""

    id: str = "loc"
    grid: dict[str, float] = field(default_factory=lambda: {"width": 8.0, "depth": 8.0})
    walls: list[Wall] = field(default_factory=list)
    structures: list[Structure] = field(default_factory=list)
    exterior: str = ""
    kind_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "id": self.id, "grid": self.grid,
            "walls": [w.to_dict() for w in self.walls],
            "structures": [s.to_dict() for s in self.structures],
            "exterior": self.exterior or None,
            "kind_id": self.kind_id,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Env":
        return cls(
            id=str(d.get("id") or "loc"),
            grid={"width": float((d.get("grid") or {}).get("width", 8.0)),
                  "depth": float((d.get("grid") or {}).get("depth", 8.0))},
            walls=[Wall.from_dict(w) for w in (d.get("walls") or [])],
            structures=[Structure.from_dict(s) for s in (d.get("structures") or [])],
            exterior=str(d.get("exterior") or ""),
            kind_id=d.get("kind_id"),
        )


# ---------------------------------------------------------------------------
# Cast / prop nodes.
# ---------------------------------------------------------------------------
@dataclass
class Entity:
    """A cast member or prop to place and orient in the scene.

    Position is given by either ``pos`` (world {x,z}) or ``anchor`` (a name in
    the anchor grammar, e.g. "table:n"). ``facing`` may be a cardinal, "camera",
    or another entity/structure id (= face that target). ``looking_at`` drives
    gaze. ``posture`` + ``surface`` lift the figure off the floor.
    """

    id: str
    kind: str = "cast"  # cast | prop
    pos: Optional[dict[str, float]] = None
    anchor: Optional[str] = None
    facing: str = ""
    looking_at: str = ""
    posture: str = "standing"
    surface: str = "floor"
    shape: Optional[str] = None
    size: Optional[dict[str, float]] = None
    color: Optional[str] = None
    label: Optional[str] = None
    kind_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "id": self.id, "kind": self.kind,
            "pos": self.pos, "anchor": self.anchor,
            "facing": self.facing or None, "looking_at": self.looking_at or None,
            "posture": self.posture, "surface": self.surface,
            "shape": self.shape, "size": self.size,
            "color": self.color, "label": self.label,
            "kind_id": self.kind_id,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Entity":
        return cls(
            id=str(d.get("id") or ""),
            kind=str(d.get("kind") or "cast"),
            pos=_vec(d.get("pos"), None),
            anchor=d.get("anchor"),
            facing=str(d.get("facing") or ""),
            looking_at=str(d.get("looking_at") or ""),
            posture=str(d.get("posture") or "standing"),
            surface=str(d.get("surface") or "floor"),
            shape=d.get("shape"),
            size=d.get("size"),
            color=d.get("color"),
            label=d.get("label"),
            kind_id=d.get("kind_id"),
        )


@dataclass
class Camera:
    """The shot camera.

    ``global`` positions by pos + cardinal facing; ``rig`` positions by a named
    ``position`` anchor + cardinal facing, eye at ``height_m``, framing
    ``targets``; ``focus`` orbits a subject (optionally over a shoulder / ots),
    with extra in-shot subjects in ``also``.
    """

    mode: str = "global"  # global | rig | focus
    # global / rig
    pos: Optional[dict[str, float]] = None
    facing: str = "north"
    position: str = ""                 # rig: anchor for the camera location
    height_m: Optional[Number] = None  # rig/focus: eye height in metres
    targets: list[str] = field(default_factory=list)  # rig: framed subjects
    # focus
    on: str = ""
    ots: str = ""
    angle: str = ""
    dist: Number = 0.0
    also: list[str] = field(default_factory=list)      # focus: extra subjects

    def to_dict(self) -> dict[str, Any]:
        if self.mode == "rig":
            return _drop_none({
                "mode": "rig", "facing": self.facing or "north",
                "position": self.position or None, "height_m": self.height_m,
                "targets": self.targets or None,
            })
        if self.mode == "focus":
            return _drop_none({
                "mode": "focus", "on": self.on or None, "ots": self.ots or None,
                "facing": self.facing or None, "angle": self.angle or None,
                "dist": self.dist or None, "height_m": self.height_m,
                "also": self.also or None,
            })
        return _drop_none({"mode": "global", "pos": self.pos, "facing": self.facing or "north"})

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Camera":
        mode = str(d.get("mode") or "global")
        return cls(
            mode=mode,
            pos=_vec(d.get("pos"), None),
            facing=str(d.get("facing") or ("" if mode == "focus" else "north")),
            position=str(d.get("position") or ""),
            height_m=(float(d["height_m"]) if d.get("height_m") is not None else None),
            targets=list(d.get("targets") or []),
            on=str(d.get("on") or ""),
            ots=str(d.get("ots") or ""),
            angle=str(d.get("angle") or ""),
            dist=float(d.get("dist") or 0.0),
            also=list(d.get("also") or []),
        )


@dataclass
class Scene:
    """A complete solve request: one env, its entities, and a camera."""
    env: Env = field(default_factory=Env)
    entities: list[Entity] = field(default_factory=list)
    camera: Camera = field(default_factory=Camera)

    def to_dict(self) -> dict[str, Any]:
        return {
            "env": self.env.to_dict(),
            "entities": [e.to_dict() for e in self.entities],
            "camera": self.camera.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Scene":
        return cls(
            env=Env.from_dict(d.get("env") or {}),
            entities=[Entity.from_dict(e) for e in (d.get("entities") or [])],
            camera=Camera.from_dict(d.get("camera") or {}),
        )

    def validate(self) -> list[str]:
        """Return a list of human-readable problems (empty = valid)."""
        problems: list[str] = []
        if self.camera.mode not in ("global", "rig", "focus"):
            problems.append(f"camera.mode must be 'global', 'rig' or 'focus', got {self.camera.mode!r}")
        if self.camera.mode == "focus" and not self.camera.on:
            problems.append("focus camera requires 'on' (a subject entity id)")
        if self.camera.mode in ("global", "rig") and self.camera.facing not in CAM_DIRECTION_VOCAB:
            problems.append(
                f"{self.camera.mode} camera.facing must be one of {CAM_DIRECTION_VOCAB}, "
                f"got {self.camera.facing!r}"
            )
        ids = [e.id for e in self.entities]
        for dup in {i for i in ids if ids.count(i) > 1}:
            problems.append(f"duplicate entity id: {dup!r}")
        for e in self.entities:
            if e.pos is None and not e.anchor:
                problems.append(f"entity {e.id!r} needs either 'pos' or 'anchor'")
        return problems


# ---------------------------------------------------------------------------
# Multi-scale map graph nodes (the t2PV expansion layer).
#
# These mirror the plain-dict world contract handled by
# :mod:`directional_engine.worldgraph`, with the same ``to_dict``/``from_dict``
# discipline as the scene dataclasses above. A ``room`` node REUSES the existing
# :class:`Scene` as its payload, so the leaf typed layer is shared, not forked.
# ---------------------------------------------------------------------------
@dataclass
class Frame:
    """A node's placement inside its parent: integer µu origin + 90°-step yaw."""

    origin_uu: dict[str, int] = field(default_factory=lambda: {"x": 0, "y": 0, "z": 0})
    rot_quarter: int = 0

    def to_dict(self) -> dict[str, Any]:
        o = self.origin_uu or {}
        return {
            "origin_uu": {"x": int(o.get("x", 0)), "y": int(o.get("y", 0)), "z": int(o.get("z", 0))},
            "rot_quarter": int(self.rot_quarter) % 4,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Frame":
        o = (d or {}).get("origin_uu") or {}
        return cls(
            origin_uu={"x": int(o.get("x", 0)), "y": int(o.get("y", 0)), "z": int(o.get("z", 0))},
            rot_quarter=int((d or {}).get("rot_quarter", 0)) % 4,
        )


@dataclass
class Footprint:
    """A node's top-down extent (in its own scale's display units)."""

    shape: str = "rect"
    w: Number = 0.0
    d: Number = 0.0
    r: Number = 0.0
    pts: list = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "shape": self.shape,
            "w": self.w or None, "d": self.d or None, "r": self.r or None,
            "pts": self.pts or None,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Footprint":
        return cls(
            shape=str((d or {}).get("shape") or "rect"),
            w=float((d or {}).get("w") or 0.0),
            d=float((d or {}).get("d") or 0.0),
            r=float((d or {}).get("r") or 0.0),
            pts=list((d or {}).get("pts") or []),
        )


@dataclass
class MapNode:
    """A region (``kind=='map'``) or named point/area (``kind=='feature'``)."""

    id: str
    scale: str
    kind: str = "map"
    label: str = ""
    frame: Frame = field(default_factory=Frame)
    footprint: Optional[Footprint] = None
    features: list[str] = field(default_factory=list)
    children: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    expand: str = "lazy"
    terrain: Optional[dict] = None
    kind_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "id": self.id, "scale": self.scale, "kind": self.kind,
            "label": self.label or None,
            "frame": self.frame.to_dict(),
            "footprint": self.footprint.to_dict() if self.footprint else None,
            "features": self.features or None,
            "children": self.children or None,
            "tags": self.tags or None,
            "expand": self.expand if self.expand and self.expand != "lazy" else None,
            "terrain": self.terrain or None,
            "kind_id": self.kind_id,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MapNode":
        fp = d.get("footprint")
        return cls(
            id=str(d.get("id") or ""),
            scale=str(d.get("scale") or ""),
            kind=str(d.get("kind") or "map"),
            label=str(d.get("label") or ""),
            frame=Frame.from_dict(d.get("frame") or {}),
            footprint=Footprint.from_dict(fp) if fp else None,
            features=[str(x) for x in (d.get("features") or [])],
            children=[str(x) for x in (d.get("children") or [])],
            tags=[str(x) for x in (d.get("tags") or [])],
            expand=str(d.get("expand") or "lazy"),
            terrain=d.get("terrain"),
            kind_id=d.get("kind_id"),
        )


@dataclass
class RoomNode:
    """The leaf: a frame plus the existing ``Scene`` as its rendered payload."""

    id: str
    scale: str = "room"
    label: str = ""
    frame: Frame = field(default_factory=Frame)
    payload: Scene = field(default_factory=Scene)
    kind_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "id": self.id, "scale": "room", "kind": "room",
            "label": self.label or None,
            "frame": self.frame.to_dict(),
            "payload": self.payload.to_dict(),
            "kind_id": self.kind_id,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RoomNode":
        return cls(
            id=str(d.get("id") or ""),
            scale=str(d.get("scale") or "room"),
            label=str(d.get("label") or ""),
            frame=Frame.from_dict(d.get("frame") or {}),
            payload=Scene.from_dict(d.get("payload") or {}),
            kind_id=d.get("kind_id"),
        )


@dataclass
class Link:
    """A cross-node / cross-scale edge (serialized as ``{from, to, rel, ...}``)."""

    src: str
    dst: str
    rel: str = "ref"
    via: str = ""
    len_uu: Optional[int] = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none({
            "from": self.src, "to": self.dst, "rel": self.rel,
            "via": self.via or None, "len_uu": self.len_uu,
        })

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Link":
        return cls(
            src=str(d.get("from") or ""),
            dst=str(d.get("to") or ""),
            rel=str(d.get("rel") or "ref"),
            via=str(d.get("via") or ""),
            len_uu=(int(d["len_uu"]) if d.get("len_uu") is not None else None),
        )


def _node_from_dict(d: dict[str, Any]):
    """Route a node dict to RoomNode (kind=='room') or MapNode."""
    return RoomNode.from_dict(d) if str(d.get("kind") or "") == "room" else MapNode.from_dict(d)


@dataclass
class WorldGraph:
    """A complete multi-scale world: a node map + cross-scale edges."""

    schema: str = "t2pv/1"
    root: str = ""
    nodes: dict[str, Any] = field(default_factory=dict)  # id -> MapNode | RoomNode
    edges: list[Link] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"world": {
            "schema": self.schema,
            "root": self.root,
            "nodes": {nid: n.to_dict() for nid, n in self.nodes.items()},
            "edges": [e.to_dict() for e in self.edges],
        }}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "WorldGraph":
        inner = d.get("world") if isinstance(d, dict) and "world" in d else (d or {})
        nodes_in = (inner or {}).get("nodes") or {}
        return cls(
            schema=str((inner or {}).get("schema") or "t2pv/1"),
            root=str((inner or {}).get("root") or ""),
            nodes={str(nid): _node_from_dict({**nd, "id": nd.get("id", nid)})
                   for nid, nd in nodes_in.items()},
            edges=[Link.from_dict(e) for e in ((inner or {}).get("edges") or [])],
        )

    def validate(self) -> list[str]:
        """Delegate to the worldgraph validator over the serialized dict."""
        from . import worldgraph
        return worldgraph.validate_world(self.to_dict())


__all__ = [
    "Opening", "Wall", "Structure", "Env", "Entity", "Camera", "Scene",
    "Frame", "Footprint", "MapNode", "RoomNode", "Link", "WorldGraph",
]
