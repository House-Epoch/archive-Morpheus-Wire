# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Map kind_id / rendering_hint / labels → concrete solid geometry.

LLM scenes often emit everything as a generic ``box`` with inflated height
(e.g. a dirt path as a 0.5 m cube). This module is the single place that
forces geometry to resemble the closed taxonomy:

* paths / roads / trails → thin ground slabs
* water → flat translucent slabs
* fields / mats / rugs → barely-raised ground planes
* shelves / counters / tables / stools → preset solids
* walls / fences → thin verticals
* buildings / farmhouses (when indoors as props) → low massing, not cubes

Pure: no I/O. Safe to call from any renderer.
"""

from __future__ import annotations

import re
from typing import Any, Optional

# shape tokens understood by render3d._shape_geom (extended)
#   box | low_box | cylinder | pillar | sphere | cone | slab | flat | mat | shelf | counter

# Rendering-hint → default solid profile
HINT_PROFILE: dict[str, dict[str, Any]] = {
    "road_polyline":      {"shape": "slab", "h": 0.04, "color": "#5a5e66"},
    "route_polyline":     {"shape": "slab", "h": 0.035, "color": "#6a5238"},
    "water_polyline":     {"shape": "slab", "h": 0.05, "color": "#3a6a8a"},
    "water_polygon":      {"shape": "slab", "h": 0.04, "color": "#2f5f80"},
    "greenspace_polygon": {"shape": "flat", "h": 0.03, "color": "#4a6a48"},
    "vegetation_scatter": {"shape": "cone", "h": 1.8, "color": "#3d5c3a"},
    "building_mass":      {"shape": "box", "h_min": 2.4, "color": "#6a6e78"},
    "fortification_mass": {"shape": "box", "h_min": 3.0, "color": "#5a5c62"},
    "struct_shape":       {"shape": "box"},
    "interactive_furniture": {"shape": "low_box", "h": 0.55, "color": "#7a5a3a"},
    "utility_point":      {"shape": "cylinder", "h": 1.2, "color": "#8a9098"},
    "planting_point":     {"shape": "cone", "h": 1.4, "color": "#3f6a3a"},
    "vehicle_body":       {"shape": "box", "h": 1.4, "color": "#38506f"},
    "vehicle_ground":     {"shape": "box", "h": 1.4, "color": "#38506f"},
    "vehicle_water":      {"shape": "low_box", "h": 0.55, "color": "#5f6f82"},
    "vehicle_air":        {"shape": "box", "h": 1.0, "color": "#6a7090"},
    "terrain_heightfield": {"shape": "flat", "h": 0.02},
    "terrain_relief":     {"shape": "flat", "h": 0.02},
}

# kind_id prefix / exact → profile (most specific first via longest match)
KIND_PROFILE: dict[str, dict[str, Any]] = {
    "path":               {"shape": "slab", "h": 0.04, "color": "#6a6048"},
    "path.trail":         {"shape": "slab", "h": 0.03, "color": "#6a5238"},
    "path.street":        {"shape": "slab", "h": 0.05, "color": "#555860"},
    "path.road":          {"shape": "slab", "h": 0.05, "color": "#4e5258"},
    "path.lane":          {"shape": "slab", "h": 0.04, "color": "#5a5548"},
    "path.alley":         {"shape": "slab", "h": 0.04, "color": "#4a4840"},
    "path.bridge":        {"shape": "low_box", "h": 0.35, "color": "#6a6048"},
    "waterway":           {"shape": "slab", "h": 0.05, "color": "#3a6a8a"},
    "waterbody":          {"shape": "slab", "h": 0.04, "color": "#2f5f80"},
    "greenspace":         {"shape": "flat", "h": 0.03, "color": "#4a6a48"},
    "vegetation":         {"shape": "cone", "h": 1.6, "color": "#3d5c3a"},
    "building":           {"shape": "box", "h_min": 2.5, "color": "#6a6e78"},
    "prop.table":         {"shape": "low_box", "h": 0.42, "color": "#7a5a3a"},
    "prop.chair":         {"shape": "box", "h": 0.85, "w": 0.45, "d": 0.45, "color": "#6a4a32"},
    "prop.bench":         {"shape": "low_box", "h": 0.45, "color": "#6a4a32"},
    "prop.stool":         {"shape": "cylinder", "h": 0.45, "w": 0.38, "d": 0.38, "color": "#5a4a36"},
    "prop.shelf":         {"shape": "shelf", "h": 1.6, "d_max": 0.35, "color": "#6a5a48"},
    "prop.bed":           {"shape": "low_box", "h": 0.5, "color": "#7a6a5a"},
    "prop.lamp":          {"shape": "pillar", "h": 1.5, "w": 0.18, "d": 0.18, "color": "#c8b070"},
    "prop.sign":          {"shape": "box", "h": 1.2, "d_max": 0.12, "color": "#5a4838"},
    "prop.crate":         {"shape": "box", "h": 0.7, "color": "#8a6a3a"},
    "prop.cart":          {"shape": "box", "h": 0.85, "color": "#7a5634"},
    "prop.counter":       {"shape": "counter", "h": 0.95, "color": "#6a5040"},
    "furniture.table":    {"shape": "low_box", "h": 0.45, "color": "#7a5a3a"},
    "furniture.stool":    {"shape": "cylinder", "h": 0.45, "color": "#5a4a36"},
    "furniture.shelf":    {"shape": "shelf", "h": 1.6, "d_max": 0.35, "color": "#6a5a48"},
    "furniture.counter":  {"shape": "counter", "h": 0.95, "color": "#6a5040"},
    "furniture.cabinet":  {"shape": "box", "h": 1.8, "d_max": 0.55, "color": "#5a4838"},
    "furniture.bench":    {"shape": "low_box", "h": 0.45, "color": "#6a4a32"},
    "utility.well":       {"shape": "cylinder", "h": 1.0, "color": "#8a9098"},
    "utility.fountain":   {"shape": "cylinder", "h": 1.1, "color": "#8a9aaa"},
    "boundary":           {"shape": "box", "h": 1.4, "d_max": 0.15, "color": "#6a6a6a"},
    "planting":           {"shape": "cone", "h": 1.2, "color": "#3f6a3a"},
}

# label/desc regex → profile (applied when kind is weak/custom)
_LABEL_RULES: list[tuple[re.Pattern[str], dict[str, Any]]] = [
    (re.compile(r"\b(dirt\s*)?(path|trail|track|walkway|footpath|lane|road|street|alley)\b", re.I),
     {"shape": "slab", "h": 0.04, "color": "#6a5238"}),
    (re.compile(r"\b(stream|river|brook|creek|pond|pool|canal|water)\b", re.I),
     {"shape": "slab", "h": 0.05, "color": "#3a6a8a"}),
    (re.compile(r"\b(crop\s*fields?|fields?|meadow|lawn|grass|pasture)\b", re.I),
     {"shape": "flat", "h": 0.03, "color": "#4a6a48"}),
    (re.compile(r"\b(rug|mat|carpet|tatami)\b", re.I),
     {"shape": "mat", "h": 0.03, "color": "#8a6a4a"}),
    (re.compile(r"\b(shelf|shelving|bookcase)\b", re.I),
     {"shape": "shelf", "h": 1.55, "d_max": 0.35, "color": "#6a5a48"}),
    (re.compile(r"\b(counter|bar\s*top|checkout)\b", re.I),
     {"shape": "counter", "h": 0.95, "color": "#6a5040"}),
    (re.compile(r"\b(table|desk)\b", re.I),
     {"shape": "low_box", "h": 0.45, "color": "#7a5a3a"}),
    (re.compile(r"\b(stool|chair|seat)\b", re.I),
     {"shape": "cylinder", "h": 0.45, "w_max": 0.5, "d_max": 0.5, "color": "#5a4a36"}),
    (re.compile(r"\b(bench)\b", re.I),
     {"shape": "low_box", "h": 0.45, "color": "#6a4a32"}),
    (re.compile(r"\b(alcove|tokonoma|niche)\b", re.I),
     {"shape": "alcove", "h": 1.8, "d_max": 0.7, "color": "#6a6870"}),
    (re.compile(r"\b(porch|veranda|balcony)\b", re.I),
     {"shape": "low_box", "h": 0.25, "color": "#7a7468"}),
    (re.compile(r"\b(lamp|lantern|light)\b", re.I),
     {"shape": "pillar", "h": 1.4, "w_max": 0.25, "d_max": 0.25, "color": "#c8b070"}),
    (re.compile(r"\b(cooler|fridge|refrigerat)\b", re.I),
     {"shape": "box", "h": 1.5, "color": "#5a6a78"}),
    (re.compile(r"\b(crate|box of|barrel)\b", re.I),
     {"shape": "box", "h": 0.7, "color": "#8a6a3a"}),
    (re.compile(r"\b(register|cash)\b", re.I),
     {"shape": "box", "h": 0.35, "w_max": 0.5, "d_max": 0.4, "color": "#3a3a3a"}),
    (re.compile(r"\b(farmhouse|mill|barn|cottage|house|building|tower|store|shop)\b", re.I),
     {"shape": "box", "h_min": 2.2, "color": "#6a6e78"}),
    (re.compile(r"\b(fence|railing|hedge)\b", re.I),
     {"shape": "box", "h": 1.2, "d_max": 0.18, "color": "#5a6a48"}),
    (re.compile(r"\b(wall)\b", re.I),
     {"shape": "box", "h": 2.2, "d_max": 0.2, "color": "#6a6e78"}),
    (re.compile(r"\b(tree|pine|oak)\b", re.I),
     {"shape": "cone", "h": 3.5, "color": "#3d5c3a"}),
    (re.compile(r"\b(rock|boulder|stone)\b", re.I),
     {"shape": "sphere", "h": 0.6, "color": "#7a7a7a"}),
]


def _hint_for_kind(kind_id: Optional[str]) -> str:
    if not kind_id:
        return ""
    try:
        from .world_vocab import WorldTaxonomyRegistry
        reg = WorldTaxonomyRegistry.core()
        spec = reg.get_spec(str(kind_id))
        return str(reg.effective(spec, "rendering_hint") or "")
    except Exception:
        return ""


def _merge_profile(*parts: Optional[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for p in parts:
        if p:
            out.update(p)
    return out


def profile_for(
    *,
    kind_id: Optional[str] = None,
    label: str = "",
    desc: str = "",
    shape: Optional[str] = None,
    rendering_hint: Optional[str] = None,
) -> dict[str, Any]:
    """Resolve a geometry profile from taxonomy + free text."""
    kid = str(kind_id or "")
    hint = rendering_hint or _hint_for_kind(kid) or ""
    text = f"{label} {desc} {kid}"

    prof: dict[str, Any] = {}
    # label rules first for free-text path/field (often custom.prop)
    for rx, p in _LABEL_RULES:
        if rx.search(text):
            prof = dict(p)
            break
    # kind_id longest-prefix match
    if kid:
        best = ""
        for key, p in KIND_PROFILE.items():
            if (kid == key or kid.startswith(key + ".") or kid.startswith(key)) \
                    and len(key) >= len(best):
                best = key
                prof = _merge_profile(prof, p) if prof else dict(p)
                # exact subtype wins hard
                if kid == key or kid.startswith(key + "."):
                    prof = dict(p)
                    best = key
        if best:
            for key, p in KIND_PROFILE.items():
                if kid == key or kid.startswith(key + "."):
                    if len(key) > len(best):
                        prof = dict(p)
                        best = key
    if hint and hint in HINT_PROFILE:
        # hint fills gaps; path-like hints override generic box
        hp = HINT_PROFILE[hint]
        if not prof or prof.get("shape") in (None, "box") \
                or hp.get("shape") in ("slab", "flat", "mat"):
            prof = _merge_profile(prof, hp)

    # explicit shape from author only if profile didn't force a ground type
    if shape and prof.get("shape") not in ("slab", "flat", "mat"):
        # table forced as box by LLM → override if we know it's a table
        if str(shape).lower() == "box" and prof.get("shape") in (
                "low_box", "shelf", "counter", "cylinder", "slab", "flat"):
            pass  # keep profile
        elif not prof.get("shape"):
            prof["shape"] = str(shape).lower()

    if not prof.get("shape"):
        prof["shape"] = str(shape or "box").lower()
    return prof


def apply_profile_to_dims(
    prof: dict[str, Any],
    w: float, d: float, h: float,
) -> tuple[str, float, float, float]:
    """Return (shape, w, d, h) after profile clamps."""
    shape = str(prof.get("shape") or "box").lower()
    w, d, h = float(w), float(d), float(h)

    if "h" in prof:
        h = float(prof["h"])
    if "h_min" in prof:
        h = max(h, float(prof["h_min"]))
    if "h_max" in prof:
        h = min(h, float(prof["h_max"]))
    if "w" in prof:
        w = float(prof["w"])
    if "d" in prof:
        d = float(prof["d"])
    if "w_max" in prof:
        w = min(w, float(prof["w_max"]))
    if "d_max" in prof:
        d = min(d, float(prof["d_max"]))

    # Ground-like: force very low height even if LLM sent 0.5–2 m cubes
    if shape in ("slab", "flat", "mat", "path", "road"):
        h = min(h, float(prof.get("h", 0.05)))
        h = max(0.02, min(h, 0.08))
        # paths should cover area — if tiny footprint, expand slightly
        if max(w, d) < 1.0 and shape in ("slab", "flat", "path", "road"):
            w, d = max(w, 2.0), max(d, 0.6)
        shape = "slab" if shape in ("path", "road") else shape

    if shape == "shelf":
        # thin front-to-back
        if d > w:
            w, d = d, w
        d = min(d, float(prof.get("d_max", 0.35)))
        h = max(h, 1.2)
    if shape == "counter":
        h = float(prof.get("h", 0.95))
        # long axis preferred
        if w < d:
            w, d = d, w
        d = min(d, 0.7)
    if shape == "alcove":
        d = min(d, float(prof.get("d_max", 0.7)))
        h = max(h, 1.5)
    if shape == "low_box" and h > 0.7:
        h = float(prof.get("h", 0.45))
    if shape == "cylinder" and "stool" in str(prof.get("_tag", "")):
        pass

    return shape, max(0.05, w), max(0.05, d), max(0.02, h)


def normalize_structure(st: dict[str, Any]) -> dict[str, Any]:
    """Mutate a structure/prop dict so shape/size match kind/label enums."""
    if not isinstance(st, dict):
        return st
    size = dict(st.get("size") or {})
    w = float(size.get("w", 1.0) or 1.0)
    d = float(size.get("d", 1.0) or 1.0)
    h = float(st.get("height") or size.get("h") or 0.5 or 0.5)
    label = str(st.get("label") or st.get("name") or st.get("id") or "")
    desc = str(st.get("desc") or st.get("description") or "")
    prof = profile_for(
        kind_id=st.get("kind_id"),
        label=label,
        desc=desc,
        shape=st.get("shape"),
    )
    shape, w, d, h = apply_profile_to_dims(prof, w, d, h)
    st["shape"] = shape
    st["size"] = {"w": round(w, 3), "d": round(d, 3), "h": round(h, 3)}
    st["height"] = round(h, 3)
    if prof.get("color") and not st.get("color"):
        st["color"] = prof["color"]
    # mark ground-hugging for renderers
    if shape in ("slab", "flat", "mat"):
        st["surface"] = st.get("surface") or "floor"
        st["_ground"] = True
    return st


def normalize_scene_geometry(scene: dict[str, Any]) -> dict[str, Any]:
    """Normalize every structure + prop entity in a room scene (in place)."""
    env = (scene or {}).get("env") or {}
    for st in env.get("structures") or []:
        normalize_structure(st)
    for e in (scene or {}).get("entities") or []:
        if str(e.get("kind") or "prop") == "prop":
            normalize_structure(e)
    return scene

def normalize_resolved_object(o: dict[str, Any]) -> dict[str, Any]:
    """Normalize a measure.resolved_objects row."""
    prof = profile_for(
        kind_id=o.get("kind_id"),
        label=str(o.get("name") or ""),
        desc=str(o.get("desc") or ""),
        shape=o.get("shape"),
    )
    shape, w, d, h = apply_profile_to_dims(
        prof, float(o.get("w", 1)), float(o.get("d", 1)), float(o.get("h", 0.5)))
    o["shape"] = shape
    o["w"], o["d"], o["h"] = w, d, h
    if prof.get("color") and not o.get("color"):
        o["color"] = prof["color"]
    if shape in ("slab", "flat", "mat"):
        o["_ground"] = True
    # recompute bounds if present
    if "x" in o and "z" in o:
        o["bounds"] = {
            "x0": o["x"] - w / 2, "x1": o["x"] + w / 2,
            "z0": o["z"] - d / 2, "z1": o["z"] + d / 2,
        }
    return o


__all__ = [
    "HINT_PROFILE", "KIND_PROFILE", "profile_for", "apply_profile_to_dims",
    "normalize_structure", "normalize_scene_geometry", "normalize_resolved_object",
]
