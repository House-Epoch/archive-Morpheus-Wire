# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Act instance — the dynamic overlay that acts out a scene on a world_construct.

The **world_construct** (a :mod:`worldgraph` DAG: walls, structures, terrain,
roads, levels — everything *locked in place*) is the stage. An **act instance**
is a separate, thin overlay document that places *named, movable* items —
people, cameras, objects, routes — ANYWHERE on that map (inside a room, out on a
street, across the whole quarter) and moves them **beat by beat**, so an agent
can act a scene out as stop-motion storyboard frames over time.

Design:

* The overlay never mutates the construct. Items reference construct geometry by
  id/name (via :func:`worldgraph.resolve_ref`) or sit at raw map coordinates, and
  every item carries a stable ``id`` + human ``name`` so an agent can address it
  ("move Ann to the doorway", "aim Cam A at the desk").
* A **beat** is a set of per-item overrides (position + pose/aim/points). Beats
  **fold cumulatively**: an item stays put until a later beat moves it — the
  claymation model. Each folded beat is a complete, independently renderable
  overlay state.
* Positions are resolved to exact integer **world µu** against the construct, so
  the overlay shares the construct's deterministic coordinate frame and can be
  rendered at any zoom by :mod:`render_world3d`.

This module is pure (no I/O, no randomness): it validates an act doc and resolves
its beats to world-µu item states. Rendering lives in :mod:`render_world3d`
(``opts["overlay"]``) and the ``render_act`` wrapper in :mod:`engine`.
"""

from __future__ import annotations

import copy
from typing import Any, Optional

from . import locomotion, worldgraph

# Dynamic item kinds an act instance can place on the construct.
ITEM_KINDS: tuple[str, ...] = (
    "person", "camera", "object", "furniture", "vehicle", "route")

# Structural item kind -> world-vocab category. Cameras and routes are
# stagecraft, not world elements, so they never get a kind_id.
ITEM_CATEGORIES: dict[str, tuple[str, ...]] = {
    "person": ("character",),
    "object": ("prop",),
    "furniture": ("furniture",),
    "vehicle": ("vehicle", "ground_vehicle", "water_vehicle", "air_vehicle"),
}

_ATTACHMENT_KEYS: tuple[str, ...] = (
    "attach", "attachment", "attached_to", "on", "inside", "container",
    "enter", "driving")
_ATTACHMENT_CLEAR = "_attachment_cleared"

_MUU_PER_M = 1000     # 1 map metre == 1000 µu (matches scales.MUU_PER_WORLD_UNIT)


def _m_to_uu(v: Any) -> int:
    return int(round(float(v) * _MUU_PER_M))


# ---------------------------------------------------------------------------
# Position resolution — a point anywhere on the map.
# ---------------------------------------------------------------------------
def _frame_origin(world: dict[str, Any], frame: Optional[str]) -> tuple[int, int, int]:
    """World-µu origin of the frame node raw ``{x,z}`` coords are relative to."""
    if not frame:
        return (0, 0, 0)
    try:
        o = worldgraph.world_origin_uu(world, frame)
        return (int(o["x"]), int(o["y"]), int(o["z"]))
    except ValueError:
        return (0, 0, 0)


def resolve_point(spec: Any, world: dict[str, Any], *,
                  here: Optional[str] = None,
                  frame: Optional[str] = None) -> dict[str, int]:
    """Resolve one position spec to exact world µu ``{x, y, z}``.

    A spec is one of:
      * ``{"x": .., "z": .., "y"?: ..}``  — MAP metres relative to ``frame`` (the
        node you're acting near); ``frame`` defaults to the construct root.
      * a **ref string** — ``node://id`` / ``id#feature`` / ``id`` / the leaf
        anchor grammar ``base:side:frac`` (needs ``in``/``here`` for the room).
        Refs are absolute; ``frame`` does not apply to them.
      * ``{"ref": <ref string>, "dx"?, "dz"?, "dy"?, "x"?, "y"?, "z"?, "in"?}``
        — a ref plus an offset in metres (``dx/dy/dz`` or ``x/y/z`` aliases);
        ``in`` supplies the room context for anchor refs.
    """
    if spec is None:
        raise ValueError("position spec is required")
    fx, fy, fz = _frame_origin(world, frame)

    # dict form -----------------------------------------------------------
    if isinstance(spec, dict):
        if "ref" in spec:
            base = resolve_point(str(spec["ref"]), world,
                                 here=str(spec.get("in") or here or "") or None)
            # Prefer dx/dy/dz; fall back to x/y/z as metre offsets from the ref
            # (authors often write {ref, x, y, z} for camera stands).
            ox = spec["dx"] if "dx" in spec else spec.get("x", 0)
            oy = spec["dy"] if "dy" in spec else spec.get("y", 0)
            oz = spec["dz"] if "dz" in spec else spec.get("z", 0)
            return {"x": base["x"] + _m_to_uu(ox),
                    "y": base["y"] + _m_to_uu(oy),
                    "z": base["z"] + _m_to_uu(oz)}
        return {"x": fx + _m_to_uu(spec.get("x", 0)),
                "y": fy + _m_to_uu(spec.get("y", 0)),
                "z": fz + _m_to_uu(spec.get("z", 0))}

    # string ref form -----------------------------------------------------
    s = str(spec).strip()
    if not s:
        raise ValueError("empty position spec")
    if "," in s and ":" not in s and "#" not in s and not s.startswith("node://"):
        # convenience: "x,z" or "x,y,z" map metres (in the frame)
        parts = [p.strip() for p in s.split(",")]
        try:
            nums = [float(p) for p in parts]
        except ValueError:
            nums = None
        if nums is not None and len(nums) in (2, 3):
            if len(nums) == 2:
                return {"x": fx + _m_to_uu(nums[0]), "y": fy, "z": fz + _m_to_uu(nums[1])}
            return {"x": fx + _m_to_uu(nums[0]), "y": fy + _m_to_uu(nums[1]),
                    "z": fz + _m_to_uu(nums[2])}
    r = worldgraph.resolve_ref(s, world, here=here)
    wu = r["world_uu"]
    return {"x": int(wu["x"]), "y": int(wu["y"]), "z": int(wu["z"])}


def _resolve_target(spec: Any, world: dict[str, Any], here: Optional[str],
                    siblings: dict[str, dict],
                    frame: Optional[str] = None) -> dict[str, int]:
    """Resolve a position that may name a sibling act item (by id) or the map.

    A bare string equal to a sibling item id resolves to that item's world µu;
    everything else falls through to :func:`resolve_point`.
    """
    if isinstance(spec, str) and spec.strip() in siblings:
        return dict(siblings[spec.strip()])
    return resolve_point(spec, world, here=here, frame=frame)


# ---------------------------------------------------------------------------
# Act-instance document access.
# ---------------------------------------------------------------------------
def _unwrap_act(doc: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(doc, dict):
        raise ValueError("act instance must be a dict")
    return doc.get("act_instance") if "act_instance" in doc else doc


def _item_defaults(doc: dict[str, Any]) -> dict[str, dict]:
    """``item_id -> declared defaults`` (kind/name/color/size/preset/...)."""
    out: dict[str, dict] = {}
    for it in (_unwrap_act(doc).get("items") or []):
        iid = str(it.get("id") or "")
        if not iid:
            raise ValueError("each declared item needs an 'id'")
        out[iid] = copy.deepcopy(it)
    return out


def _has_attachment_value(src: dict[str, Any]) -> bool:
    return any(src.get(k) is not None for k in _ATTACHMENT_KEYS)


def _clears_attachment(src: dict[str, Any]) -> bool:
    if src.get("exit"):
        return True
    return any(k in src and src.get(k) is None for k in _ATTACHMENT_KEYS)


def _clear_attachment_state(state: dict[str, Any]) -> None:
    for key in _ATTACHMENT_KEYS:
        state.pop(key, None)
    state.pop("attachment", None)
    state[_ATTACHMENT_CLEAR] = True


def _clean_patch(patch: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(patch or {})
    for key in _ATTACHMENT_KEYS:
        if key in out and out[key] is None:
            out.pop(key, None)
    return out


def _apply_action(state: dict[str, dict], action: dict[str, Any]) -> None:
    """Fold first-class enter/exit/sit/drive actions into item patch state."""
    if not isinstance(action, dict):
        return
    typ = str(action.get("type") or action.get("action") or "").lower()
    iid = str(action.get("item") or action.get("subject") or "").strip()
    if not typ or not iid:
        return
    cur = state.setdefault(iid, {})
    if typ in ("enter", "board"):
        target = action.get("target") or action.get("to") or action.get("vehicle")
        if target is not None:
            _clear_attachment_state(cur)
            cur.pop(_ATTACHMENT_CLEAR, None)
            cur["inside"] = str(target)
            if action.get("posture") is not None:
                cur["posture"] = action["posture"]
    elif typ in ("sit", "attach", "mount"):
        target = action.get("target") or action.get("to") or action.get("on")
        if target is not None:
            _clear_attachment_state(cur)
            cur.pop(_ATTACHMENT_CLEAR, None)
            cur["on" if typ == "sit" else "attach"] = str(target)
            if action.get("posture") is not None:
                cur["posture"] = action["posture"]
    elif typ in ("drive", "pilot"):
        target = action.get("target") or action.get("vehicle") or action.get("to")
        if target is not None:
            _clear_attachment_state(cur)
            cur.pop(_ATTACHMENT_CLEAR, None)
            cur["driving"] = str(target)
            cur.setdefault("posture", "sitting")
    elif typ in ("exit", "leave", "dismount"):
        _clear_attachment_state(cur)
        if action.get("at") is not None:
            cur["at"] = action["at"]
        if action.get("posture") is not None:
            cur["posture"] = action["posture"]


# ---------------------------------------------------------------------------
# World-vocab integration (optional kind_id on declared items). Additive:
# resolve_beat already carries extra declared props through to resolved
# items, so a stamped kind_id reaches the overlay renderer untouched.
# ---------------------------------------------------------------------------
def stamp_kind_ids(doc: dict[str, Any], *, registry=None,
                   overwrite: bool = False) -> dict[str, Any]:
    """Stamp an optional ``kind_id`` on declared person/object items by
    resolving desc/name/preset text against the world vocab. Persons that
    resolve no finer default to ``character.human`` (a person IS a
    character); objects fall to ``custom.prop`` (typed, unclassified).
    Mutates ``doc``; returns ``{"stamped": {item_id: kind_id}}``."""
    from .world_vocab import WorldTaxonomyRegistry
    reg = registry or WorldTaxonomyRegistry.core()
    stamped: dict[str, str] = {}
    for it in (_unwrap_act(doc).get("items") or []):
        iid = str(it.get("id") or "")
        cats = ITEM_CATEGORIES.get(str(it.get("kind") or ""))
        if not iid or cats is None:
            continue
        if it.get("kind_id") and not overwrite:
            stamped[iid] = str(it["kind_id"])
            continue
        kid = None
        for text in (it.get("desc"), it.get("name"), it.get("preset")):
            if not text:
                continue
            for cat in cats:
                hit = reg.resolve(str(text), category=cat)
                if hit["method"] != "custom":
                    kid = str(hit["id"])
                    break
            if kid is not None:
                break
        if kid is None:
            cat0 = cats[0]
            kid = "character.human" if cat0 == "character" else f"custom.{cat0}"
        it["kind_id"] = kid
        stamped[iid] = kid
    return {"stamped": stamped}


# ---------------------------------------------------------------------------
# Validation.
# ---------------------------------------------------------------------------
def validate_act(doc: dict[str, Any],
                 world: Optional[dict[str, Any]] = None) -> list[str]:
    """Return a list of problems (empty == valid).

    Structural checks always run; if ``world`` (the construct) is given, every
    position spec is resolved so dangling refs surface too.
    """
    problems: list[str] = []
    try:
        act = _unwrap_act(doc)
    except ValueError as e:
        return [str(e)]

    defaults = {}
    for it in (act.get("items") or []):
        iid = str(it.get("id") or "")
        if not iid:
            problems.append("declared item without 'id'")
            continue
        kind = str(it.get("kind") or "")
        if kind and kind not in ITEM_KINDS:
            problems.append(f"item {iid!r}: unknown kind {kind!r} (one of {ITEM_KINDS})")
        defaults[iid] = it

    beats = act.get("beats") or []
    if not isinstance(beats, list) or not beats:
        problems.append("act instance has no beats")

    known_ids = set(defaults)
    for beat in (beats if isinstance(beats, list) else []):
        known_ids |= set((beat.get("place") or {}).keys())
        for action in (beat.get("actions") or []):
            if isinstance(action, dict) and action.get("item"):
                known_ids.add(str(action["item"]))

    for bi, beat in enumerate(beats if isinstance(beats, list) else []):
        place = beat.get("place") or {}
        for iid, patch in place.items():
            kind = str((patch or {}).get("kind") or (defaults.get(iid) or {}).get("kind") or "")
            if not kind:
                problems.append(f"beat {bi}: item {iid!r} has no kind (declare it in items[])")
            elif kind not in ITEM_KINDS:
                problems.append(f"beat {bi}: item {iid!r} unknown kind {kind!r}")
            if world is not None:
                _validate_positions(problems, bi, iid, kind, patch, world, known_ids)
        for action in (beat.get("actions") or []):
            _validate_action(problems, bi, action, world, known_ids)
        cam = beat.get("camera")
        if isinstance(cam, str) and cam not in defaults and cam not in place:
            # a camera referenced by id must exist as an item (declared or placed)
            problems.append(f"beat {bi}: camera {cam!r} is not a declared/placed item")
    return problems


def _validate_positions(problems, bi, iid, kind, patch, world, known_ids):
    here = str((patch or {}).get("in") or "") or None

    def check(spec):
        # a spec that names a sibling item is resolved at render time, not here
        if isinstance(spec, str) and spec.strip() in known_ids:
            return
        resolve_point(spec, world, here=here)

    try:
        if kind == "route":
            for p in (patch.get("points") or []):
                check(p)
        else:
            move = patch.get("move") if isinstance(patch.get("move"), dict) else {}
            for p in (patch.get("path") or patch.get("waypoints") or
                      move.get("path") or move.get("waypoints") or []):
                check(p)
            for p in (move.get("from"), move.get("to")):
                if p is not None:
                    check(p)
            if patch.get("at") is not None:
                check(patch["at"])
            if kind == "camera" and patch.get("look") is not None:
                check(patch["look"])
    except ValueError as e:
        problems.append(f"beat {bi}: item {iid!r}: {e}")

    attach = _attachment_spec(patch or {})
    if attach and attach.get("target") not in known_ids:
        problems.append(f"beat {bi}: item {iid!r}: attachment target "
                        f"{attach.get('target')!r} is not declared/placed")


def _validate_action(problems, bi, action, world, known_ids):
    if not isinstance(action, dict):
        problems.append(f"beat {bi}: action must be an object")
        return
    typ = str(action.get("type") or action.get("action") or "").lower()
    iid = str(action.get("item") or action.get("subject") or "").strip()
    if not typ or not iid:
        problems.append(f"beat {bi}: action needs type and item")
        return
    if iid not in known_ids:
        problems.append(f"beat {bi}: action item {iid!r} is not declared/placed")
    if typ in ("enter", "board", "sit", "attach", "mount", "drive", "pilot"):
        target = (action.get("target") or action.get("to")
                  or action.get("vehicle") or action.get("on"))
        if str(target or "").strip() not in known_ids:
            problems.append(f"beat {bi}: action target {target!r} "
                            "is not declared/placed")
    elif typ in ("exit", "leave", "dismount"):
        if world is not None and action.get("at") is not None:
            resolve_point(action["at"], world)
    else:
        problems.append(f"beat {bi}: unknown action type {typ!r}")


# ---------------------------------------------------------------------------
# Beat folding + resolution.
# ---------------------------------------------------------------------------
def _fold_states(act: dict[str, Any], upto: int) -> dict[str, dict]:
    """Cumulative per-item state after applying beats ``0..upto`` (inclusive)."""
    state: dict[str, dict] = {}
    beats = act.get("beats") or []
    for bi in range(min(upto, len(beats) - 1) + 1):
        beat = beats[bi]
        for iid in (beat.get("remove") or []):
            state.pop(str(iid), None)
        for action in (beat.get("actions") or []):
            _apply_action(state, action)
        for iid, patch in (beat.get("place") or {}).items():
            cur = state.setdefault(str(iid), {})
            patch = patch or {}
            if _clears_attachment(patch):
                _clear_attachment_state(cur)
            if _has_attachment_value(patch):
                cur.pop(_ATTACHMENT_CLEAR, None)
            cur.update(_clean_patch(patch))
    return state


def _look_uu_for_item(it: dict[str, Any]) -> dict[str, int]:
    """Aim point for a camera looking at an item (torso height for people)."""
    wu = dict(it.get("world_uu") or {"x": 0, "y": 0, "z": 0})
    if str(it.get("kind") or "") == "person":
        # µu: ~1.4 m torso — looking at feet fills the frame with ground
        wu["y"] = int(wu.get("y", 0)) + 1400
    elif str(it.get("kind") or "") in ("object", "vehicle", "prop"):
        wu["y"] = int(wu.get("y", 0)) + 600
    return wu


def _camera_of(beat: dict[str, Any], resolved_items: dict[str, dict],
               world: dict[str, Any], frame: Optional[str]) -> Optional[dict]:
    """Resolve a beat's camera to ``{eye_uu, look_uu?, fov?, shot?, eye_height?}``."""
    cam = beat.get("camera")
    if cam is None:
        return None
    if isinstance(cam, str):
        it = resolved_items.get(cam)
        if it is None or it.get("kind") != "camera":
            return None
        out = {"eye_uu": it["world_uu"], "fov": it.get("fov") or 50,
               "eye_height": it.get("eye_height"),
               "source": f"item:{cam}"}
        if it.get("look_uu") is not None:
            out["look_uu"] = it["look_uu"]
            # If look is ground-level and we can find a person target, raise aim.
            for other in resolved_items.values():
                if other.get("kind") == "person" and other.get("world_uu"):
                    owu = other["world_uu"]
                    lu = out["look_uu"]
                    if (abs(int(lu.get("x", 0)) - int(owu.get("x", 0))) < 500
                            and abs(int(lu.get("z", 0)) - int(owu.get("z", 0))) < 500
                            and int(lu.get("y", 0)) <= int(owu.get("y", 0)) + 200):
                        out["look_uu"] = _look_uu_for_item(other)
                        break
        return out
    if isinstance(cam, dict):
        if cam.get("shot") and cam.get("eye") is None and not cam.get("at"):
            # Framing preset only — not a placed lens. Callers wanting a true
            # camera POV should use ensure_camera_view() to promote a camera item.
            return {"shot": str(cam["shot"]), "fov": cam.get("fov"),
                    "source": "shot_preset"}
        out: dict[str, Any] = {"fov": cam.get("fov"), "eye_height": cam.get("eye_height"),
                               "source": "inline"}
        here = str(cam.get("in") or "") or None
        fr = here or frame
        pos = {i["id"]: i["world_uu"] for i in resolved_items.values() if i.get("world_uu")}
        if cam.get("eye") is not None:
            out["eye_uu"] = _resolve_target(cam["eye"], world, here, pos, fr)
        if cam.get("at") is not None and "eye_uu" not in out:
            out["eye_uu"] = resolve_point(cam["at"], world, here=here, frame=fr)
        if cam.get("look") is not None:
            look_raw = cam["look"]
            if isinstance(look_raw, str) and look_raw in resolved_items:
                out["look_uu"] = _look_uu_for_item(resolved_items[look_raw])
            else:
                out["look_uu"] = _resolve_target(look_raw, world, here, pos, fr)
        return out
    return None


def ensure_camera_view(resolved_beat: dict[str, Any]) -> dict[str, Any]:
    """Guarantee a placed-lens camera for a true POV render.

    If the beat already has ``eye_uu``, return it (with torso look fix).
    Otherwise promote the first camera item looking at the primary person, or
    synthesize an eye-level over-the-shoulder aim at the primary subject.
    Returns a camera dict always containing ``eye_uu`` + ``look_uu``.
    """
    cam = dict(resolved_beat.get("camera") or {})
    items = list(resolved_beat.get("items") or [])
    people = [it for it in items if it.get("kind") == "person" and it.get("world_uu")]
    cams = [it for it in items if it.get("kind") == "camera" and it.get("world_uu")]
    subject = people[0] if people else None
    look = _look_uu_for_item(subject) if subject else None

    if cam.get("eye_uu"):
        if look and (not cam.get("look_uu")
                     or int((cam.get("look_uu") or {}).get("y", 0))
                     <= int((subject or {}).get("world_uu", {}).get("y", 0) or 0) + 200):
            cam["look_uu"] = look
        cam.setdefault("fov", 50)
        cam["strict"] = True
        cam["source"] = cam.get("source") or "beat_eye"
        return cam

    if cams and look:
        c0 = cams[0]
        out = {
            "eye_uu": dict(c0["world_uu"]),
            "look_uu": look,
            "fov": float(c0.get("fov") or cam.get("fov") or 50),
            "strict": True,
            "source": f"promoted:{c0.get('id')}",
        }
        # If camera sits on the subject, pull back 4 m along -Z for a readable OTS
        ex, ey, ez = out["eye_uu"]["x"], out["eye_uu"]["y"], out["eye_uu"]["z"]
        lx, ly, lz = look["x"], look["y"], look["z"]
        if abs(ex - lx) < 800 and abs(ez - lz) < 800:
            out["eye_uu"] = {
                "x": lx + 2500, "y": max(ey, ly + 300, 1700), "z": lz + 3500,
            }
        elif int(out["eye_uu"].get("y", 0)) < 1200:
            out["eye_uu"]["y"] = 1700  # eye-level if camera was ground-stuck
        return out

    if look:
        # Synthesize an eye-level three-quarter on the subject
        lx, ly, lz = look["x"], look["y"], look["z"]
        return {
            "eye_uu": {"x": lx + 2800, "y": ly + 400, "z": lz + 3800},
            "look_uu": look,
            "fov": float(cam.get("fov") or 50),
            "strict": True,
            "source": "synthesized_ots",
        }
    # Fallback: origin look
    return {
        "eye_uu": {"x": 4000, "y": 1700, "z": 5000},
        "look_uu": {"x": 0, "y": 1400, "z": 0},
        "fov": 50,
        "strict": True,
        "source": "fallback",
    }


def _movement_specs(patch: dict[str, Any], base: dict[str, Any]) -> tuple[list[Any], dict]:
    move = patch.get("move")
    if move is None:
        move = base.get("move")
    move = dict(move) if isinstance(move, dict) else {}
    path = move.get("path", move.get("waypoints"))
    if path is None:
        path = patch.get("path", patch.get("waypoints"))
    if path is not None:
        return list(path), move
    if move.get("to") is not None:
        specs = []
        if move.get("from") is not None:
            specs.append(move["from"])
        specs.append(move["to"])
        return specs, move
    return [], move


def _attachment_spec(src: dict[str, Any]) -> Optional[dict[str, Any]]:
    raw = None
    key_used = ""
    for key in ("attach", "attachment", "attached_to", "on",
                "inside", "container", "enter", "driving"):
        if src.get(key) is not None:
            raw = src.get(key)
            key_used = key
            break
    if raw is None:
        return None
    if isinstance(raw, dict):
        target = raw.get("to") or raw.get("target") or raw.get("id")
        typ = raw.get("type") or raw.get("role") or key_used
        offset = raw.get("offset") or {}
    else:
        target = raw
        typ = key_used
        offset = {}
    target_s = str(target or "").strip()
    if not target_s:
        return None
    try:
        dx = _m_to_uu(offset.get("dx", offset.get("x", 0))) \
            if isinstance(offset, dict) else 0
        dy = _m_to_uu(offset.get("dy", offset.get("y", 0))) \
            if isinstance(offset, dict) else 0
        dz = _m_to_uu(offset.get("dz", offset.get("z", 0))) \
            if isinstance(offset, dict) else 0
    except (TypeError, ValueError):
        dx = dy = dz = 0
    return {"target": target_s, "type": str(typ or "attached"),
            "offset_uu": {"x": dx, "y": dy, "z": dz}}


def _apply_attachment(item: dict[str, Any], attach: dict[str, Any],
                      pos_by_id: dict[str, dict[str, int]]) -> bool:
    target = attach["target"]
    base = pos_by_id.get(target)
    if base is None:
        return False
    off = attach.get("offset_uu") or {}
    item["world_uu"] = {"x": int(base["x"]) + int(off.get("x", 0)),
                        "y": int(base["y"]) + int(off.get("y", 0)),
                        "z": int(base["z"]) + int(off.get("z", 0))}
    item["attachment"] = {"target": target, "type": attach.get("type")}
    if attach.get("type") in ("on", "sitting", "seat") and \
            not item.get("posture"):
        item["posture"] = "sitting"
    return True


def resolve_beat(doc: dict[str, Any], world: dict[str, Any],
                 beat_index: int) -> dict[str, Any]:
    """Resolve one folded beat to world-µu item states + a camera.

    Returns ``{beat, id, event, items:[...], camera}`` where each item is
    ``{id, name, kind, world_uu, ...props}`` (routes carry ``points_uu``).
    """
    act = _unwrap_act(doc)
    defaults = _item_defaults(doc)
    beats = act.get("beats") or []
    if not beats:
        raise ValueError("act instance has no beats")
    beat_index = max(0, min(int(beat_index), len(beats) - 1))
    state = _fold_states(act, beat_index)
    prev_resolved = {}
    if beat_index > 0:
        try:
            prev_resolved = {i["id"]: i for i in
                             resolve_beat(doc, world, beat_index - 1)["items"]}
        except Exception:
            prev_resolved = {}
    act_frame = str(act.get("construct") or "") or None
    prev_positions = {
        iid: dict(item["world_uu"]) for iid, item in prev_resolved.items()
        if item.get("world_uu")
    }

    # Pass 1: build every item's own position. Movement paths may target a
    # sibling's previous folded position (walk to the car, then enter it).
    items: list[dict[str, Any]] = []
    resolved_by_id: dict[str, dict] = {}
    for iid in sorted(state):
        patch = state[iid]
        base = defaults.get(iid, {})
        kind = str(patch.get("kind") or base.get("kind") or "object")
        here = str(patch.get("in") or base.get("in") or "") or None
        frame = here or act_frame
        item: dict[str, Any] = {
            "id": iid,
            "name": str(patch.get("name") or base.get("name") or iid),
            "kind": kind,
        }
        # carry declared + per-beat presentation props (color/size/preset/posture/...)
        for src in (base, patch):
            for k, v in src.items():
                if k.startswith("_"):
                    continue
                if k not in ("id", "at", "look", "eye", "points",
                             "name", "kind", "exit"):
                    item[k] = v
        # Keep room context for interior auto-root selection at render time.
        if here:
            item["in"] = here
        if kind == "route":
            pts = patch.get("points") or base.get("points") or []
            item["points_uu"] = [
                _resolve_target(p, world, here, prev_positions, frame)
                for p in pts]
        else:
            path_specs, move = _movement_specs(patch, base)
            points_uu: list[dict[str, int]] = []
            if path_specs:
                if move.get("to") is not None and move.get("from") is None \
                        and len(path_specs) == 1 \
                        and (prev_resolved.get(iid) or {}).get("world_uu"):
                    points_uu.append(dict(prev_resolved[iid]["world_uu"]))
                points_uu.extend(
                    _resolve_target(p, world, here, prev_positions, frame)
                    for p in path_specs)
            if points_uu:
                item["path_uu"] = points_uu
                item["world_uu"] = dict(points_uu[-1])
                movement = locomotion.movement_metadata(
                    kind, item.get("kind_id"), patch, base, points_uu,
                    posture=item.get("posture"))
                path_refs = [str(p) for p in path_specs if isinstance(p, str)]
                if path_refs:
                    movement["path_refs"] = path_refs
                item["movement"] = movement
                hv = locomotion.heading_vec(points_uu)
                if hv:
                    item["facing_vec"] = hv
                if kind == "person" and not item.get("posture"):
                    item["posture"] = "walking"
                item["gait_phase"] = round((movement["distance_uu"] / 1000.0) % 1.0, 3)
            else:
                at = patch.get("at", base.get("at"))
                if at is not None:
                    item["world_uu"] = resolve_point(at, world, here=here, frame=frame)
        items.append(item)
        resolved_by_id[iid] = item

    # Pass 2: attachments/containers snap characters to sibling furniture or
    # vehicles, then aim targets can reference the attached final positions.
    pos_by_id = {i["id"]: i["world_uu"] for i in items if i.get("world_uu")}
    occupants: dict[str, list[str]] = {}
    for item in items:
        patch = state[item["id"]]
        base = defaults.get(item["id"], {})
        attach = None if patch.get(_ATTACHMENT_CLEAR) else (
            _attachment_spec(patch) or _attachment_spec(base))
        if not attach:
            continue
        if _apply_attachment(item, attach, pos_by_id):
            pos_by_id[item["id"]] = item["world_uu"]
            occupants.setdefault(attach["target"], []).append(item["id"])
    for item in items:
        occ = sorted(occupants.get(item["id"], []))
        if occ:
            item["occupants"] = occ
    for item in items:
        if item["kind"] != "camera":
            continue
        patch = state[item["id"]]
        base = defaults.get(item["id"], {})
        here = str(patch.get("in") or base.get("in") or "") or None
        frame = here or act_frame
        look = patch.get("look", base.get("look"))
        if look is not None:
            item["look_uu"] = _resolve_target(look, world, here, pos_by_id, frame)

    beat = beats[beat_index]
    return {
        "beat": beat_index,
        "id": str(beat.get("id") or f"beat_{beat_index}"),
        "event": str(beat.get("event") or ""),
        "items": items,
        "camera": _camera_of(beat, resolved_by_id, world, act_frame),
    }


def resolve(doc: dict[str, Any], world: dict[str, Any]) -> list[dict[str, Any]]:
    """Resolve every beat cumulatively — the full storyboard, world-µu grounded."""
    n = len(_unwrap_act(doc).get("beats") or [])
    return [resolve_beat(doc, world, i) for i in range(n)]


# ---------------------------------------------------------------------------
# Agent tool-spec.
# ---------------------------------------------------------------------------
def act_tool_spec() -> dict[str, Any]:
    """Anthropic/OpenAI function-tool definition for authoring an act instance."""
    return {
        "name": "act_instance",
        "description": (
            "Overlay named, movable items (people, cameras, objects, routes) onto "
            "a locked world_construct and act a scene out beat by beat. Items may "
            "sit anywhere on the map — inside a room, on a street, spanning the whole "
            "quarter — and persist across beats until moved (stop-motion). Positions "
            "are map metres {x,z}, or a construct reference: node://<id>, <id>#<feature>, "
            "a bare <id>, or the anchor grammar base:side:frac (with 'in':<room id>)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "act_instance": {
                    "type": "object",
                    "properties": {
                        "construct": {"type": "string",
                                      "description": "id of the world_construct this acts on"},
                        "items": {
                            "type": "array",
                            "description": "declared items with defaults (kind/name/color/size/preset/kind_id)",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "name": {"type": "string"},
                                    "kind": {"type": "string", "enum": list(ITEM_KINDS)},
                                    "kind_id": {"type": "string"},
                                },
                                "required": ["id", "kind"],
                            },
                        },
                        "beats": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "event": {"type": "string"},
                                    "place": {
                                        "type": "object",
                                        "description": "item_id -> {at|points|path|move, look, posture, attach/on/inside, ...}",
                                    },
                                    "actions": {
                                        "type": "array",
                                        "description": "first-class actions such as {type:'enter', item, target}, {type:'exit', item, at}, {type:'sit', item, target}, {type:'drive', item, target}",
                                    },
                                    "remove": {"type": "array", "items": {"type": "string"}},
                                    "camera": {
                                        "description": "camera item id, {eye,look,fov}, or {shot}",
                                    },
                                },
                            },
                        },
                    },
                    "required": ["beats"],
                }
            },
            "required": ["act_instance"],
        },
    }


__all__ = [
    "ITEM_KINDS", "resolve_point", "validate_act",
    "resolve_beat", "resolve", "ensure_camera_view", "act_tool_spec",
]
