"""Deterministic COLD item placement — skeleton frame → FrameSceneIntent.

The directional engine wants concrete top-down coordinates: each cast member /
prop pinned to an ``(x, z)`` in the room and a camera with a cardinal facing.
The LLM, however, authors *intent* loosely — a skeleton frame names the visible
cast/props (and may carry structured ``cast_placements`` / ``camera_intent``),
the set designer proposes where objects live, and the spatial sensitivities
nudge inter-entity distances. This module collapses all of that into ONE
deterministic, FrameSceneIntent-shaped placement — **pure Python, no LLM** — so
the same inputs always yield the same staging across re-runs.

Output shape (mirrors :class:`pipeline.graph.schema_support.FrameSceneIntent`)::

    {
      "placements": [
        {"entity_id": "cast_mei", "x": -0.4, "z": 0.1,
         "facing": "cast_lin", "looking_at": "cast_lin"},
        ...
      ],
      "camera": {"mode": "global", "x": 0.0, "z": 0.7,
                 "facing": "north", "on": "", "ots": ""},
    }

Coordinates are top-down room coords clamped to ``-1..1`` (consistent with
:func:`pipeline.graph.directional_bridge.build_env_from_floorplan`, which scales
them by the floorplan grid extent). Placement priority per entity:

  1. an explicit ``cast_placements`` record on the skeleton frame (authored x/z),
  2. a set-designer placement for that entity id,
  3. a spatial sensitivity that pins/nudges the entity,
  4. a deterministic fallback ring spread that **varies per frame** (the frame
     id seeds a small rotation/jitter) so cast members move between shots rather
     than freezing in place.

The camera honors the skeleton's ``camera_intent.facing`` when authored; absent
that, it rotates the cardinal by a per-frame seed so consecutive shots differ
(the "camera CHANGES between shots" requirement). Movement + camera variety are
both keyed off a stable hash of the frame id, so they are deterministic but not
identical frame-to-frame.

Additive + fail-safe by contract: every input is optional and loosely typed.
A missing floorplan, empty sensitivities, or absent set design degrades to the
deterministic spread; malformed records are skipped; nothing here raises on
ordinary input. A frame with no resolvable cast/props yields empty placements
(and the caller's legacy LLM screen-space path then applies unchanged).
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Mapping, Optional, Sequence

from pipeline.graph.directional_bridge import stable_layer_enabled

# Cardinal rotation order used to vary the camera per frame.
_CARDINALS = ["north", "east", "south", "west"]
_VALID_FACINGS = set(_CARDINALS) | {"above", "low"}

# Posture render BUCKETS (mirror schema_enums.Posture + EntityPlacement docs):
#   FULL height   — standing|walking|running|leaning|hunched|striking|lunging
#   HALF height   — sitting|crouching|kneeling
#   HORIZONTAL    — lying|falling
# Only the HALF postures want a seat/surface snap (someone seated/kneeling sits
# AT a structure); the engine resolves base_y from the chosen surface.
_HALF_POSTURES = frozenset({"sitting", "crouching", "kneeling"})
# How close (normalized -1..1 room coords) a structure must be to a HALF-posture
# cast's (x,z) to count as the seat it rests on. A tight radius so we only snap
# to a structure the author actually placed the cast AT, not a distant object.
_SEAT_SNAP_RADIUS = 0.22
# Tight flank radius: the LARGEST normalized offset from a shared surface that
# keeps BOTH principals inside the 60° focus FOV across all four cardinal orbit
# angles at the default focus dist 2.4 in a 6x6 room. 0.20 is the boundary;
# 0.30+ pushes the 2nd principal off-screen on front/back (verified by
# replicating resolveCamera+solveEntity). Coupled to focus_dist/FOV — if either
# the focus dist or the engine's HALF_FOV_RAD (30°) changes, re-derive this. See (B).
FLANK_RADIUS = 0.18
# Pairwise spread above which a co-present, NON-authored cast pair is treated as
# incoherent and re-flanked. Between the healthy flank (~0.36) and the broken
# corners (~2.83).
_COFRAME_INCOHERENCE_DIST = 2.0 * FLANK_RADIUS + 0.30
# Focus-camera orbit angles cycled per frame so the engine swaps camera_facing
# (and therefore the location's directional view) every shot while keeping the
# focal subject framed. Eight 45° steps give denser camera variety than the four
# cardinals; intercardinals resolve to a diagonal camera position in the JS engine
# and snap to the nearest cardinal for the location-view lookup:
#   front -> faces NORTH    back  -> faces SOUTH
#   right -> faces WEST      left  -> faces EAST
#   (front-right/back-right/back-left/front-left = the 45° diagonals between)
# Ordered CARDINALS-FIRST so the first four shots of a scene cover all four world
# views evenly (front->N, right->W, back->S, left->E) — even background variety —
# and the four 45° intercardinals follow to add camera-POSITION/framing variety on
# longer scenes. (A naive 0..315° order clusters the intercardinals onto N/S when
# they snap to the nearest cardinal view, skewing the location-view distribution.)
_FOCUS_ANGLES = (
    "front", "right", "back", "left",
    "front-right", "back-right", "back-left", "front-left",
)


# ── helpers ──────────────────────────────────────────────────────────────────
def _clamp(value: float, lo: float = -1.0, hi: float = 1.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(v) or math.isinf(v):
        return 0.0
    return max(lo, min(hi, v))


def _round(value: float) -> float:
    return round(float(value), 3)


def _frame_seed(frame_id: str) -> int:
    """Stable 0..(2^31-1) seed from a frame id (deterministic across runs)."""
    digest = hashlib.sha1(str(frame_id or "frame").encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def _scene_key(frame_id: str) -> str:
    """The scene a frame belongs to, from its id (``scene_beat_01__f003`` ->
    ``scene_beat_01``). Frames without the scene-local form fall back to their
    own id (each its own scene)."""
    fid = str(frame_id or "frame")
    return fid.rsplit("__", 1)[0] if "__" in fid else fid


def _scene_seed(frame_id: str) -> int:
    """Stable seed keyed by the SCENE, so cast placement is IDENTICAL across all
    frames of a scene — cast stay put where they belong; only the camera moves
    between shots. Authored per-frame placements still override this default."""
    digest = hashlib.sha1(_scene_key(frame_id).encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def _local_frame_index(frame_id: str) -> Optional[int]:
    """The frame's 1-based position within its scene from the id
    (``scene_beat_01__f003`` -> 3). Used to ROTATE the camera deterministically
    so consecutive shots never share the same angle. None when the id has no
    trailing frame number."""
    m = re.search(r"f(\d+)\s*$", str(frame_id or ""))
    return int(m.group(1)) if m else None


def _as_float(value: Any) -> Optional[float]:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _coerce_xz(record: Mapping[str, Any]) -> Optional[tuple[float, float]]:
    """Pull an (x, z) pair from a loose record; None when neither is present."""
    if not isinstance(record, Mapping):
        return None
    x = _as_float(record.get("x"))
    z = _as_float(record.get("z"))
    if x is None and z is None:
        return None
    return (_clamp(x if x is not None else 0.0), _clamp(z if z is not None else 0.0))


def _visible_entity_ids(skeleton_frame: Mapping[str, Any]) -> list[str]:
    """Ordered, de-duplicated list of cast + prop ids visible in the frame.

    Accepts the manifest skeleton shapes: ``cast_visible``/``props`` as lists of
    dicts (``{"id": ...}`` or ``{"cast_id": ...}``/``{"prop_id": ...}``) or bare
    id strings, plus flat ``cast_ids``/``prop_ids`` lists. Cast first, then props
    (so cast members draw cast colors / lead the deterministic spread).
    """
    out: list[str] = []
    seen: set[str] = set()

    def _add(raw: Any, *, prefix_hint: str = "") -> None:
        if isinstance(raw, Mapping):
            eid = (raw.get("id") or raw.get("cast_id") or raw.get("prop_id")
                   or raw.get("entity_id") or "")
        else:
            eid = raw
        eid = str(eid or "").strip()
        if eid and eid not in seen:
            seen.add(eid)
            out.append(eid)

    for key in ("cast_visible", "cast_ids"):
        for item in (skeleton_frame.get(key) or []):
            _add(item)
    for key in ("props", "prop_visible", "prop_ids"):
        for item in (skeleton_frame.get(key) or []):
            _add(item)
    return out


def _placement_index(records: Any) -> dict[str, Mapping[str, Any]]:
    """Index loose placement records by entity id (first occurrence wins)."""
    index: dict[str, Mapping[str, Any]] = {}
    if isinstance(records, Mapping):
        # set_design may be {entity_id: {x,z,...}} OR {"placements": [...]}.
        if "placements" in records or "objects" in records:
            records = records.get("placements") or records.get("objects") or []
        else:
            for key, val in records.items():
                eid = str(key or "").strip()
                if eid and isinstance(val, Mapping) and eid not in index:
                    index[eid] = val
            return index
    for rec in (records or []):
        if not isinstance(rec, Mapping):
            continue
        eid = str(rec.get("entity_id") or rec.get("id") or rec.get("object_id")
                  or rec.get("node_id") or "").strip()
        if eid and eid not in index:
            index[eid] = rec
    return index


def _spatial_index(spatial_sensitivities: Any) -> dict[str, Mapping[str, Any]]:
    """Index spatial sensitivities by the entity (node_id) they target.

    A sensitivity record (see phase2_node_rep._record_sensitivity) carries
    ``node_id`` + ``proposed_value``; ``proposed_value`` may itself be a
    ``{x, z}`` dict (a hard pin). Only the first spatial-ish record per node is
    used. Loosely typed + fail-safe.
    """
    index: dict[str, Mapping[str, Any]] = {}
    for rec in (spatial_sensitivities or []):
        if not isinstance(rec, Mapping):
            continue
        kind = str(rec.get("kind") or "")
        field = str(rec.get("field") or "")
        # Only spatial-distance / position style sensitivities concern us.
        if not ("spatial" in kind or "distance" in kind or "position" in kind
                or "spatial" in field or "position" in field):
            continue
        eid = str(rec.get("node_id") or rec.get("entity_id") or "").strip()
        if eid and eid not in index:
            index[eid] = rec
    return index


def _ring_position(i: int, n: int, seed: int) -> tuple[float, float]:
    """Deterministic fallback spread of ``n`` entities in a tight cluster.

    Called with the SCENE seed, so the layout is IDENTICAL across every frame of
    a scene — the environment is static and cast hold their positions; the camera
    is what moves between shots. Cast only relocate when the story authors a new
    placement (which overrides this fallback). Deterministic for a (scene, roster).
    """
    n = max(1, int(n))
    # The whole cast group sits in a TIGHT cluster around a centroid that DRIFTS
    # per frame: the drift gives motion (the group moves between shots), the tight
    # intra-group radius keeps every member inside the focus camera's FOV so a
    # two-/three-shot frames everyone (a wide ring scattered companions
    # off-screen). The focal subject (i=0) anchors near the centroid.
    drift_ang = (seed % 360) * math.pi / 180.0
    drift_r = 0.30 + 0.12 * (((seed >> 8) % 4) / 3.0)        # centroid 0.30..0.42 from center
    cx = math.cos(drift_ang) * drift_r
    cz = math.sin(drift_ang) * drift_r
    intra_r = 0.0 if n <= 1 else 0.13                        # tight co-visible spread
    jitter = ((seed >> (i % 16)) % 17 - 8) * (math.pi / 180.0)  # ±8°
    ang = drift_ang + (2.0 * math.pi * i / n) + jitter
    x = cx + math.cos(ang) * intra_r
    z = cz + math.sin(ang) * intra_r
    return (_clamp(x), _clamp(z))


def _camera_facing(skeleton_frame: Mapping[str, Any], seed: int) -> str:
    """Honor authored camera_intent.facing; else rotate cardinal per frame."""
    cam_intent = skeleton_frame.get("camera_intent")
    if isinstance(cam_intent, Mapping):
        authored = str(cam_intent.get("facing") or "").strip().lower()
        if authored in _VALID_FACINGS:
            return authored
    return _CARDINALS[seed % len(_CARDINALS)]


def _camera_pos_for_facing(facing: str, seed: int) -> tuple[float, float]:
    """Stand near the wall opposite the one the camera looks toward.

    Mirrors directional_bridge.cardinal_camera's convention (camera retreats
    toward the far edge so the faced wall fills frame), but in normalized -1..1
    room coords. A small per-frame depth wobble keeps successive same-facing
    shots from being pixel-identical.
    """
    back = 0.65 + 0.12 * ((seed >> 12) % 3) / 2.0  # 0.65..0.71
    table = {
        "north": (0.0, back),
        "south": (0.0, -back),
        "east": (-back, 0.0),
        "west": (back, 0.0),
        "above": (0.0, 0.0),
        "low": (0.0, back),
    }
    return table.get(facing, (0.0, back))


def _floorplan_structures(floorplan: Any) -> list[tuple[str, float, float]]:
    """Extract (object_id, x, z) for each set/structure object on the floorplan.

    Loosely typed + fail-safe: accepts a Floorplan-like object exposing
    ``objects`` (a list of FloorplanObject-ish records with ``object_id``/``x``/
    ``z``), or a bare mapping; skips records missing an id or coords. Returns an
    empty list for any malformed / absent floorplan so the caller degrades to a
    plain floor placement.
    """
    objects: Any = None
    if floorplan is not None:
        objects = getattr(floorplan, "objects", None)
        if objects is None and isinstance(floorplan, Mapping):
            objects = floorplan.get("objects")
    out: list[tuple[str, float, float]] = []
    for obj in (objects or []):
        if isinstance(obj, Mapping):
            oid = str(obj.get("object_id") or obj.get("id") or "").strip()
            ox = _as_float(obj.get("x"))
            oz = _as_float(obj.get("z"))
        else:
            oid = str(getattr(obj, "object_id", "") or getattr(obj, "id", "") or "").strip()
            ox = _as_float(getattr(obj, "x", None))
            oz = _as_float(getattr(obj, "z", None))
        if not oid or ox is None or oz is None:
            continue
        out.append((oid, _clamp(ox), _clamp(oz)))
    return out


def _floorplan_object_meta(floorplan: Any) -> dict[str, dict[str, Any]]:
    """Extract ``{object_id: {landmark, shape, size}}`` for each floorplan object.

    Sibling of :func:`_floorplan_structures` (same Mapping/attr dual access,
    same fail-safe contract). Used by :func:`_primary_surface` to rank candidate
    shared surfaces (a landmark / table-like / large object the cast flank). The
    metadata comes off ``FloorplanObject.landmark/.shape/.size`` — CameraIntent
    exposes none of these. Returns an empty dict for any absent/malformed
    floorplan.
    """
    objects: Any = None
    if floorplan is not None:
        objects = getattr(floorplan, "objects", None)
        if objects is None and isinstance(floorplan, Mapping):
            objects = floorplan.get("objects")
    out: dict[str, dict[str, Any]] = {}
    for obj in (objects or []):
        if isinstance(obj, Mapping):
            oid = str(obj.get("object_id") or obj.get("id") or "").strip()
            landmark = obj.get("landmark")
            shape = obj.get("shape")
            size = obj.get("size")
        else:
            oid = str(getattr(obj, "object_id", "") or getattr(obj, "id", "") or "").strip()
            landmark = getattr(obj, "landmark", None)
            shape = getattr(obj, "shape", None)
            size = getattr(obj, "size", None)
        if not oid:
            continue
        out[oid] = {"landmark": bool(landmark), "shape": shape, "size": size}
    return out


def _primary_surface(
    structures: list[tuple[str, float, float]],
    floorplan: Any,
    cast_centroid: tuple[float, float],
) -> Optional[tuple[str, float, float]]:
    """Deterministically pick the shared surface two cast flank.

    Order: prefer floorplan objects flagged landmark==True; among candidates
    prefer table-like shapes ('low_box','box') and largest size
    ('large'>'medium'>'small'); tie-break by distance to the cast centroid, then
    by object_id sort. Returns (oid, x, z) in normalized coords or None.
    Pure function of (floorplan, structures, centroid).
    """
    objs = _floorplan_object_meta(floorplan)  # {oid: {landmark,shape,size}}
    cx, cz = cast_centroid
    _SIZE = {"large": 3, "medium": 2, "small": 1}

    def _key(item: tuple[str, float, float]) -> tuple:
        oid, x, z = item
        m = objs.get(oid, {})
        landmark = 1 if m.get("landmark") else 0
        tablelike = 1 if str(m.get("shape") or "").lower() in ("low_box", "box") else 0
        size = _SIZE.get(str(m.get("size") or "").lower(), 0)
        d2 = (x - cx) ** 2 + (z - cz) ** 2
        # Higher landmark/tablelike/size win; nearer centroid wins; id sort last.
        return (-landmark, -tablelike, -size, round(d2, 6), oid)

    cands = sorted(structures, key=_key)
    return cands[0] if cands else None


def _flank_around(
    center: tuple[float, float], members: list[str], seed: int, radius: float
) -> dict[str, tuple[float, float]]:
    """Place members on opposite sides of ``center`` along a scene-seed-stable
    lateral axis. Left/right slot assignment is by sorted(member ids) so the
    arrangement is byte-identical across every frame of the scene and across
    re-runs. 2 members straddle the center; 3+ form a shallow symmetric arc.
    Pure function of (center, members, seed, radius).
    """
    cx, cz = center
    ids = sorted(members)
    # Scene-seed picks the lateral axis (x-straddle vs z-straddle), stable per scene.
    axis_x = (seed % 2 == 0)
    out: dict[str, tuple[float, float]] = {}
    n = len(ids)
    if n == 0:
        return out
    # offsets symmetric about 0 in [-radius, +radius]
    for k, eid in enumerate(ids):
        frac = 0.0 if n == 1 else (k / (n - 1)) * 2.0 - 1.0  # -1..+1
        off = frac * radius
        out[eid] = (_clamp(cx + off), _clamp(cz)) if axis_x else (_clamp(cx), _clamp(cz + off))
    return out


def _claimed_prop_ids(floorplan: Any) -> set[str]:
    """Prop ids CLAIMED on the floorplan stable layer (Phase B).

    A claimed prop is PINNED by the floorplan (directional_bridge owns its
    position), so the deterministic placer must NOT also spread it on the ring —
    doing so would consume a slot and perturb the other entities' placement, only
    for the bridge to drop it. Loosely typed + fail-safe, mirroring
    :func:`_floorplan_structures`: returns an empty set for any absent/malformed
    floorplan."""
    objects: Any = None
    if floorplan is not None:
        objects = getattr(floorplan, "objects", None)
        if objects is None and isinstance(floorplan, Mapping):
            objects = floorplan.get("objects")
    out: set[str] = set()
    for obj in (objects or []):
        if isinstance(obj, Mapping):
            claims = obj.get("claimed_props")
        else:
            claims = getattr(obj, "claimed_props", None)
        for c in (claims or []):
            pid = (c.get("prop_id") if isinstance(c, Mapping)
                   else getattr(c, "prop_id", "")) or ""
            pid = str(pid).strip()
            # claimed_props are for PROPS; never skip a cast member off the spread
            # because of an author-error claim on a cast id (mirrors the bridge guard).
            if pid and not pid.startswith("cast_"):
                out.add(pid)
    return out


def _nearest_seat(
    x: float, z: float, structures: Sequence[tuple[str, float, float]]
) -> str:
    """Return the id of the structure nearest (x,z) within ``_SEAT_SNAP_RADIUS``.

    The seat-snap for a HALF posture: a seated/kneeling cast placed AT a set
    object snaps its base to that structure's TOP. Empty string when no
    structure sits within the radius (-> the caller leaves surface="floor").
    Fail-safe: bad coords yield no snap.
    """
    best_id = ""
    best_d2 = _SEAT_SNAP_RADIUS * _SEAT_SNAP_RADIUS
    for oid, ox, oz in structures:
        dx = x - ox
        dz = z - oz
        d2 = dx * dx + dz * dz
        if d2 <= best_d2:
            best_d2 = d2
            best_id = oid
    return best_id


# ── public: single-frame cold placement ───────────────────────────────────────
def cold_place_items(
    skeleton_frame: Mapping[str, Any],
    floorplan: Any,
    spatial_sensitivities: Sequence[Mapping[str, Any]],
    set_design: Mapping[str, Any],
    *,
    registry: Optional[Mapping[str, Any]] = None,
) -> dict:
    """Collapse a skeleton frame + advisory inputs into a FrameSceneIntent dict.

    Pure Python + deterministic. See the module docstring for the placement
    priority and the per-frame variation contract. ``registry`` is accepted for
    signature symmetry with the rest of the pipeline (colors/labels are stamped
    later by the directional bridge); it does not affect coordinates.

    Returns a ``{"placements": [...], "camera": {...}}`` dict that
    :func:`pipeline.graph.directional_bridge.build_engine_inputs` and
    :func:`solve_frame_geometry` accept. Never raises on ordinary input.
    """
    if not isinstance(skeleton_frame, Mapping):
        skeleton_frame = {}

    frame_id = str(skeleton_frame.get("id") or skeleton_frame.get("frame_id") or "frame")
    seed = _frame_seed(frame_id)          # per-FRAME — drives the camera (varies per shot)
    scene_seed = _scene_seed(frame_id)    # per-SCENE — drives placement (cast stay put across the scene)

    entity_ids = _visible_entity_ids(skeleton_frame)

    # Stable layer (Phase B): a prop CLAIMED on the floorplan is PINNED by the
    # directional bridge (host coords / a mark / a literal). Drop it from the
    # deterministic spread so it neither takes a ring slot (perturbing the other
    # entities) nor lands at a per-frame position the bridge would just discard.
    # Gated by the SAME flag the bridge uses — when OFF, the prop must stay here
    # (the bridge won't pin it) so it isn't lost from the scene entirely.
    if stable_layer_enabled():
        claimed_ids = _claimed_prop_ids(floorplan)
        if claimed_ids:
            entity_ids = [eid for eid in entity_ids if eid not in claimed_ids]

    # Authored structured placements on the skeleton (highest priority).
    authored = _placement_index(skeleton_frame.get("cast_placements"))
    set_index = _placement_index(set_design)
    spatial_index = _spatial_index(spatial_sensitivities)
    # Set/structure objects on the floorplan — used to snap a seated/kneeling
    # cast's base to the nearest seat. Computed once; empty when no floorplan.
    structures = _floorplan_structures(floorplan)

    placements: list[dict] = []
    # Entities whose (x,z) came from AUTHORED branch-(1) cast_placements. These
    # are sacrosanct — the co-framing floor below only re-flanks ADVISORY tiers
    # (set-designer / spatial pin / ring), never an operator-authored placement.
    authored_xz: set[str] = set()
    n = len(entity_ids)
    for i, eid in enumerate(entity_ids):
        x: Optional[float] = None
        z: Optional[float] = None
        facing = ""
        looking_at = ""
        # Body posture (Posture vocab) + support surface. Default to the legacy
        # standing capsule on the floor so an entity with no authored posture
        # renders exactly as today. Carried through to the emitted placement so
        # the FrameSceneIntent (and the directional engine) see them.
        posture = ""
        surface = ""

        # (1) authored cast_placements on the frame.
        rec = authored.get(eid)
        if isinstance(rec, Mapping):
            xz = _coerce_xz(rec)
            if xz is not None:
                x, z = xz
                authored_xz.add(eid)
            facing = str(rec.get("facing") or facing)
            looking_at = str(rec.get("looking_at") or looking_at)
            # Carry an authored posture/surface through untouched (mirrors the
            # facing/looking_at passthrough). Missing -> resolved below.
            posture = str(rec.get("posture") or posture).strip().lower()
            surface = str(rec.get("surface") or surface).strip()

        # (2) set-designer placement — PROPS ONLY. The set designer designs the
        # ENVIRONMENT and never stages people: cast positions come from the
        # frame contracts (1) and spatial sensitivities (3) exclusively.
        if (x is None or z is None) and eid in set_index \
                and not str(eid).startswith("cast_"):
            xz = _coerce_xz(set_index[eid])
            if xz is not None:
                x, z = xz
            if not facing:
                facing = str(set_index[eid].get("facing") or "")

        # (3) spatial sensitivity pin (proposed_value may be {x,z}).
        if (x is None or z is None) and eid in spatial_index:
            proposed = spatial_index[eid].get("proposed_value")
            if isinstance(proposed, Mapping):
                xz = _coerce_xz(proposed)
                if xz is not None:
                    x, z = xz

        # (4) deterministic per-frame ring spread (movement fallback).
        if x is None or z is None:
            x, z = _ring_position(i, n, scene_seed)

        # Posture: authored wins; else infer a HALF posture from the spatial
        # record's relationship/reason text (conservative — only clear
        # kneel/sit/crouch tokens), else standing. Lets the existing
        # _nearest_seat seat-snap fire for LLM-spatial cast (today posture
        # defaults to standing, so that snap is dead code for them).
        if not posture and eid in spatial_index:
            _rel = str(spatial_index[eid].get("reason")
                       or spatial_index[eid].get("relationship") or "").lower()
            if any(t in _rel for t in ("kneel", "sitting", " sit", "crouch", "seated")):
                posture = "kneeling" if "kneel" in _rel else (
                    "crouching" if "crouch" in _rel else "sitting")
        posture = posture or "standing"

        # Surface resolution. An authored surface always wins. Otherwise, when
        # the posture is a HALF posture (sitting/kneeling/crouching) and a set/
        # structure object sits within a small radius of this cast's (x,z), snap
        # the base to that structure's TOP (its height) — the seat. Else floor.
        if not surface:
            if posture in _HALF_POSTURES:
                surface = _nearest_seat(_clamp(x), _clamp(z), structures) or "floor"
            else:
                surface = "floor"

        # Story elevation (meters above ground level): authored placement wins,
        # then the spatial-distance sensitivity record. Drives the engine's
        # vertical truth (solve metrics + previs + spatial grounding text).
        elevation_m = 0.0
        for _src in (authored.get(eid), spatial_index.get(eid), set_index.get(eid)):
            if isinstance(_src, Mapping):
                try:
                    _ev = float(_src.get("elevation_m") or 0.0)
                except (TypeError, ValueError):
                    _ev = 0.0
                if _ev:
                    elevation_m = _ev
                    break

        placement: dict[str, Any] = {
            "entity_id": eid,
            "x": _round(_clamp(x)),
            "z": _round(_clamp(z)),
            "facing": facing,
            "looking_at": looking_at,
            "posture": posture,
            "surface": surface,
            "elevation_m": elevation_m,
        }
        # ZONE-SNAP: an entity whose story elevation matches a floorplan zone
        # (within 1m) STANDS IN that zone — without this, a lane vendor with
        # elevation -7 floats below an empty floor inside the room shell.
        if elevation_m and not placement.get("zone"):
            for zn in (getattr(floorplan, "zones", None) or []):
                try:
                    if abs(float(getattr(zn, "elevation_m", 0.0) or 0.0) - elevation_m) <= 1.0:
                        placement["zone"] = str(getattr(zn, "zone_id", "") or "")
                        break
                except (TypeError, ValueError):
                    continue
        # Mannequin pose detail (authored on the frame contract; optional).
        if isinstance(rec, Mapping):
            for pose_key in ("left_arm", "right_arm", "left_leg", "right_leg",
                             "weight_on", "zone"):
                if rec.get(pose_key):
                    placement[pose_key] = str(rec[pose_key])
            for pose_key in ("torso_lean_deg", "head_yaw_deg", "head_pitch_deg"):
                if isinstance(rec.get(pose_key), (int, float)):
                    placement[pose_key] = float(rec[pose_key])
        placements.append(placement)

    # ── Deterministic co-framing floor ──────────────────────────────────────
    # ANY upstream advisory tier (bad spatial pin / ring) can fling two co-present
    # cast to opposite corners (the teahouse (-1,-1)/(1,1) case). When 2+ NON-
    # authored cast share the frame, a shared surface exists, and their spread is
    # incoherent, re-flank them tight around that surface so the focus camera
    # frames both. Authored (branch-1) cast are sacrosanct and untouched. Pure
    # function of (floorplan, placements, scene_seed) -> byte-identical across the
    # scene's frames.
    cast_pl = [p for p in placements if str(p["entity_id"]).startswith("cast_")]
    # Boundary-authored coords (|x| or |z| pinned at ~1.0) are the normalized-
    # units confusion (the writer thought in meters): treat them as ADVISORY so
    # the co-framing floor can pull an impossible wall-to-wall "conversation"
    # back to a frameable spread. Deliberate interior placements are untouched.
    def _boundary(p):
        return abs(float(p.get("x") or 0.0)) >= 0.95 or abs(float(p.get("z") or 0.0)) >= 0.95
    advisory = [p for p in cast_pl
                if p["entity_id"] not in authored_xz or _boundary(p)]
    if len(advisory) >= 2:
        ax = [p["x"] for p in advisory]
        az = [p["z"] for p in advisory]
        centroid = (sum(ax) / len(ax), sum(az) / len(az))
        surf = _primary_surface(structures, floorplan, centroid)
        if surf is not None:
            _, sx, sz = surf
            max_pair = max(
                ((a["x"] - b["x"]) ** 2 + (a["z"] - b["z"]) ** 2) ** 0.5
                for i, a in enumerate(advisory) for b in advisory[i + 1:]
            )
            far_from_surface = any(
                ((p["x"] - sx) ** 2 + (p["z"] - sz) ** 2) ** 0.5 > 0.6 for p in advisory
            )
            if max_pair > _COFRAME_INCOHERENCE_DIST or far_from_surface:
                flank = _flank_around((sx, sz), [p["entity_id"] for p in advisory],
                                      scene_seed, FLANK_RADIUS)
                for p in advisory:
                    nx, nz = flank[p["entity_id"]]
                    p["x"], p["z"] = _round(_clamp(nx)), _round(_clamp(nz))
                    # Re-resolve seat surface at the NEW position so HALF-posture
                    # cast snap onto the table top (existing _nearest_seat path).
                    if p["posture"] in _HALF_POSTURES:
                        p["surface"] = _nearest_seat(p["x"], p["z"], structures) or "floor"

    # Default facing/looking when two cast share the frame: face each other so
    # the engine yields across-the-room profiles (the common two-shot). Only
    # fills empties — authored facings win.
    cast_placements = [p for p in placements if str(p["entity_id"]).startswith("cast_")]
    if len(cast_placements) == 2:
        a, b = cast_placements
        if not a["facing"]:
            a["facing"] = b["entity_id"]
        if not a["looking_at"]:
            a["looking_at"] = b["entity_id"]
        if not b["facing"]:
            b["facing"] = a["entity_id"]
        if not b["looking_at"]:
            b["looking_at"] = a["entity_id"]

    # Camera. Authored camera_intent wins. Otherwise, for any frame with cast we
    # default to FOCUS-on-the-subject: the engine orbits the focal cast by
    # `angle` and looks AT it, so the subject is always on-screen (a global wall
    # camera scatters cast outside the 60° FOV). Cycling `angle` per frame seed
    # swaps camera_facing through all four cardinals (front->N, right->W,
    # left->E, back->S) — the "different directions of a location" requirement —
    # while keeping the subject framed. Frames with no cast fall back to a global
    # cardinal establishing shot.
    cam_intent = skeleton_frame.get("camera_intent")
    facing = _camera_facing(skeleton_frame, seed)
    primary = cast_placements[0]["entity_id"] if cast_placements else (
        placements[0]["entity_id"] if placements else "")

    # Focus distance scaled to the room: a fixed 4.0 world units puts the camera
    # OUTSIDE a small room (a 6x6 room has a half-extent of only 3), rendering a
    # dark exterior with the cast tiny in the distance. Keep the camera inside.
    try:
        _gw = float(getattr(floorplan, "grid_width", 8.0) or 8.0)
        _gd = float(getattr(floorplan, "grid_depth", 8.0) or 8.0)
        focus_dist = round(max(1.8, min(4.0, 0.8 * (min(_gw, _gd) / 2.0))), 2)
    except Exception:  # noqa: BLE001 - bad grid -> safe default
        focus_dist = 3.0

    # The DIRECTIONAL ENGINE owns the per-frame camera direction. Cycle the focus
    # orbit angle deterministically by the frame's position in the scene so the
    # engine swaps camera_facing (and the location's directional view) every shot.
    # Falls back to the frame seed when the id carries no local index.
    _li = _local_frame_index(frame_id)
    det_angle = _FOCUS_ANGLES[((_li - 1) if _li else seed) % len(_FOCUS_ANGLES)]

    if isinstance(cam_intent, Mapping) and str(cam_intent.get("mode") or "").lower() == "rig" \
            and cam_intent.get("targets"):
        # RIG: position + targets + auto-aim. Carried verbatim — the engine
        # owns the aim; the author owns the position.
        cam_xz = _coerce_xz(cam_intent)
        rx, rz = cam_xz if cam_xz is not None else (0.0, 0.0)
        camera = {"mode": "rig", "x": _round(_clamp(rx)), "z": _round(_clamp(rz)),
                  "facing": facing, "on": "", "ots": "", "angle": "", "dist": 0.0,
                  "targets": [str(t) for t in cam_intent.get("targets") if str(t)]}
        for key in ("position", "camera_zone"):
            if cam_intent.get(key):
                camera[key] = str(cam_intent[key])
        for key in ("pos_dist", "height_m", "elevation_m"):
            val = _as_float(cam_intent.get(key))
            if val is not None:
                camera[key] = val
    elif isinstance(cam_intent, Mapping) and str(cam_intent.get("mode") or "").lower() in ("global", "focus"):
        # An EXPLICITLY authored angle/facing is intentional operator cinematography
        # and still wins; but a flat auto-authored focus intent (no angle) no longer
        # flattens the per-frame variety — it falls back to the engine's det_angle.
        mode = str(cam_intent.get("mode")).lower()
        if mode == "focus":
            authored_angle = str(cam_intent.get("angle") or "").strip()
            # Honor authored `also` (round-tripped two-shot); else default to the
            # other co-present cast so a re-run keeps both principals framed.
            authored_also = cam_intent.get("also")
            if cam_intent.get("solo"):
                # Authored SINGLE-SUBJECT shot: never conscript co-present cast.
                also = []
            elif isinstance(authored_also, (list, tuple)) and authored_also:
                # cast-only: `also` keeps co-PRINCIPALS in frame; a stray prop id
                # (camera_intent is additionalProperties:True) must not skew the
                # centroid. Mirrors the cast scoping of the default branch below.
                also = [str(a) for a in authored_also if str(a).startswith("cast_")]
            elif not cam_intent.get("solo"):
                _on = str(cam_intent.get("on") or primary)
                also = [p["entity_id"] for p in cast_placements
                        if p["entity_id"] != _on]
            camera = {"mode": "focus", "x": 0.0, "z": 0.0, "facing": facing,
                      "on": str(cam_intent.get("on") or primary),
                      "ots": str(cam_intent.get("ots") or ""),
                      "angle": authored_angle or det_angle,
                      "dist": _as_float(cam_intent.get("dist")) or focus_dist,
                      "also": also}
            _orbit = _as_float(cam_intent.get("orbit_deg"))
            if _orbit is not None:
                camera["orbit_deg"] = _orbit
        else:
            cam_xz = _coerce_xz(cam_intent)
            cam_x, cam_y = cam_xz if cam_xz is not None else _camera_pos_for_facing(facing, seed)
            camera = {"mode": "global", "x": _round(_clamp(cam_x)),
                      "z": _round(_clamp(cam_y)), "facing": facing,
                      "on": "", "ots": "", "angle": "", "dist": 0.0}
            _look = str(cam_intent.get("look_at") or "").strip()
            if _look:
                camera["look_at"] = _look
        _height = _as_float(cam_intent.get("height_m"))
        if _height is not None and _height > 0:
            camera["height_m"] = _height
    elif primary:
        # Default for cast frames: focus on the subject, swap angle per frame so
        # consecutive shots never repeat an angle and cycle the eight 45° steps.
        # Declare the OTHER co-present cast as `also` so the engine aims at their
        # centroid and widens to keep every principal framed (a single-subject
        # focus camera throws a second cast off-screen). `on` stays the subject the
        # shot is ABOUT; `also` is the cast roster only (no props).
        co_principals = [p["entity_id"] for p in cast_placements
                         if p["entity_id"] != primary]
        # The camera stands on the SAME level as its focal subject — shooting a
        # balcony scene from the balcony, not floating at street level.
        _primary_elev = next(
            (float(pl.get("elevation_m") or 0.0) for pl in placements
             if pl.get("entity_id") == primary),
            0.0,
        )
        camera = {"mode": "focus", "x": 0.0, "z": 0.0, "facing": facing,
                  "on": primary, "ots": "", "angle": det_angle, "dist": focus_dist,
                  "also": co_principals, "elevation_m": _primary_elev}
    else:
        # Empty / establishing frame: global cardinal master.
        cam_x, cam_y = _camera_pos_for_facing(facing, seed)
        camera = {"mode": "global", "x": _round(_clamp(cam_x)),
                  "z": _round(_clamp(cam_y)), "facing": facing,
                  "on": "", "ots": "", "angle": "", "dist": 0.0}

    return {"placements": placements, "camera": camera}


# ── public: graph-wide cold placement ─────────────────────────────────────────
def build_scene_intents_for_graph(
    graph: Any,
    *,
    spatial_by_scene: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
    setdesign_by_scene: Optional[Mapping[str, Mapping[str, Any]]] = None,
    registry: Optional[Mapping[str, Any]] = None,
) -> dict[str, dict]:
    """Cold-place every frame in the graph → ``{frame_id: FrameSceneIntent-json}``.

    Loops the graph's frames, resolves each frame's location floorplan + the
    per-scene spatial sensitivities / set design, and calls
    :func:`cold_place_items`. The returned mapping is exactly what
    :func:`pipeline.manifest_language._persist_frame_intent_sidecar` writes, so a
    caller can persist it and the parser re-attaches it onto
    ``FrameNode.scene_intent``.

    Sensitivities / set design are keyed by ``scene_id`` (advisory + optional);
    a frame whose scene has no entry simply uses the deterministic spread.
    Additive + fail-safe: a frame that yields no placements is omitted (so the
    sidecar stays sparse and the legacy path applies to un-placed frames); a
    malformed frame is skipped without breaking the loop.
    """
    spatial_by_scene = dict(spatial_by_scene or {})
    setdesign_by_scene = dict(setdesign_by_scene or {})

    frames = getattr(graph, "frames", {}) or {}
    locations = getattr(graph, "locations", {}) or {}
    sublocations = getattr(graph, "sublocations", {}) or {}

    out: dict[str, dict] = {}
    for frame_id, frame in (frames.items() if isinstance(frames, Mapping) else []):
        try:
            location_id = str(getattr(frame, "location_id", "") or "")
            location = sublocations.get(location_id) or locations.get(location_id)
            floorplan = getattr(location, "floorplan", None) if location is not None else None
            scene_id = str(getattr(frame, "scene_id", "") or "")

            skeleton_frame = _frame_to_skeleton(frame)
            intent = cold_place_items(
                skeleton_frame,
                floorplan,
                spatial_by_scene.get(scene_id) or [],
                setdesign_by_scene.get(scene_id) or {},
                registry=registry,
            )
        except Exception:  # noqa: BLE001 - one bad frame must not break the loop
            continue
        if intent.get("placements"):
            out[str(frame_id)] = intent
    return out


def _frame_to_skeleton(frame: Any) -> dict:
    """Project a FrameNode onto the loose skeleton-frame shape cold_place_items reads.

    Pulls visible cast/prop ids and any already-authored camera_intent /
    cast_placements off the node. Fail-safe: missing attrs degrade to empty.
    """
    if isinstance(frame, Mapping):
        return dict(frame)

    skeleton: dict[str, Any] = {
        "id": str(getattr(frame, "frame_id", "") or "frame"),
    }
    cast_visible = getattr(frame, "cast_visible", None) or []
    skeleton["cast_ids"] = [
        str(getattr(cv, "cast_id", "") or "") for cv in cast_visible
        if str(getattr(cv, "cast_id", "") or "")
    ] or list(getattr(frame, "cast_ids", []) or [])
    prop_visible = getattr(frame, "prop_visible", None) or []
    skeleton["prop_ids"] = [
        str(getattr(pv, "prop_id", "") or "") for pv in prop_visible
        if str(getattr(pv, "prop_id", "") or "")
    ] or list(getattr(frame, "prop_ids", []) or [])

    # Carry an already-authored scene_intent (camera/placements) forward so a
    # re-run honors prior structured intent rather than re-spreading blindly.
    intent = getattr(frame, "scene_intent", None)
    if intent is not None:
        cam = getattr(intent, "camera", None)
        if cam is not None:
            skeleton["camera_intent"] = {
                "mode": getattr(cam, "mode", "global"),
                "x": getattr(cam, "x", 0.0),
                "z": getattr(cam, "z", 0.0),
                "facing": getattr(cam, "facing", ""),
                "on": getattr(cam, "on", ""),
                "ots": getattr(cam, "ots", ""),
                # Carry co-principals forward so a re-run round-trips the two-shot
                # framing rather than collapsing back to single-subject focus.
                "also": list(getattr(cam, "also", []) or []),
            }
        placements = getattr(intent, "placements", None) or []
        if placements:
            skeleton["cast_placements"] = [
                {"entity_id": getattr(p, "entity_id", ""),
                 "x": getattr(p, "x", 0.0), "z": getattr(p, "z", 0.0),
                 "facing": getattr(p, "facing", ""),
                 "looking_at": getattr(p, "looking_at", ""),
                 # Carry posture/surface forward so a re-run honors prior body
                 # state (mirrors the facing/looking_at passthrough above).
                 "posture": getattr(p, "posture", "") or "standing",
                 "surface": getattr(p, "surface", "") or "floor"}
                for p in placements
            ]
    return skeleton


__all__ = [
    "cold_place_items",
    "build_scene_intents_for_graph",
]
