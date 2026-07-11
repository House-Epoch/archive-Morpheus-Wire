#!/usr/bin/env python3
"""Repair collapsed location hierarchy + empty cast identity for spatial/frame quality.

Fixes common hermetic collapse modes seen on Inter Knotted ep1:
- all sublocations parented under one root
- tailor structures stamped onto observatory
- single hybrid architecture_style on every room
- Lyrans mis-tagged as species=human
- cast appearance empty → Phase 4 fashion-lookbook drift

Usage::
    venv\\Scripts\\python.exe scripts\\validation\\repair_location_cast_mapping.py ^
      --project-dir %USERPROFILE%\\.morpheuswire-local-data\\projects\\<id>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# Canonical multi-structure recipes by location class (for structures field + spatial seed)
_ROOM_RECIPES: dict[str, dict] = {
    "observatory_control": {
        "structures": "workstation banks, oscilloscope racks, radio receiver console, antenna cable loom, rolling chair, forgotten tea cup",
        "architecture_style": "mid-century utilitarian radio lab; concrete and metal, green phosphor displays",
        "appearance": "dim cavernous control room; green phosphor glow; ozone and old paper",
        "northfacing": "reinforced glass looking onto rain-slicked mountain antenna field",
        "southfacing": "equipment racks and cable trays into the mountain facility",
        "eastfacing": "steel door to corridor",
        "westfacing": "filing cabinets and paper charts",
        "parent_root": "loc_observatory",
        "root_meta": {
            "name": "Mikasa Radio Observatory",
            "description": "Mountain radio observatory in Hokkaidō; antenna array outside, reinforced walls.",
            "structures": "antenna array, control building, dish mount",
            "architecture_style": "utilitarian mountain research facility; concrete, steel, weather seals",
            "appearance": "rain, ozone, remote mountain night",
        },
    },
    "tailor_shop": {
        "structures": "large cutting table, industrial sewing machine, steam press, wall of thread spools, dress forms, fabric bolt shelves, ironing board",
        "architecture_style": "traditional Japanese wooden machiya workshop; warm timber, paper screens, shop front glass",
        "appearance": "organized craft studio; silk and wool scent; late afternoon warm light",
        "northfacing": "tall shop windows onto quiet side street",
        "southfacing": "sliding door to storage and fitting room",
        "eastfacing": "pegboard of shears and tools",
        "westfacing": "racks of unfinished garments",
        "parent_root": "loc_tailor_shop",
        "root_meta": {
            "name": "Petey's Tailor Shop",
            "description": "Small-town Japanese tailor shop inherited from Petey's father.",
            "structures": "workshop floor, cutting area, storefront",
            "architecture_style": "traditional Japanese wooden storefront and workshop",
            "appearance": "quiet craft sanctuary; raw silk and cedar",
        },
    },
    "starship": {
        "structures": "pilot consoles, holographic navigation displays, dual pilot seats, overhead status rails, airlock threshold",
        "architecture_style": "Lyran interstellar utilitarian; dark composite panels, cool ambient strips, force-field hangar beyond",
        "appearance": "gleaming cool bridge; recycled air; soft blue instrument light",
        "northfacing": "forward viewport (or hangar opening) into dark void or bay",
        "southfacing": "corridor bulkhead to crew quarters",
        "eastfacing": "co-pilot console bank",
        "westfacing": "captain standing rail and holoscreen",
        "parent_root": "loc_starlight_weaver",
        "root_meta": {
            "name": "Starlight Weaver",
            "description": "Lyran command ship; hangars, flight deck, living quarters.",
            "structures": "hangar bays, flight deck, living modules",
            "architecture_style": "advanced Lyran spacecraft interiors",
            "appearance": "vast metal and light; interstellar scale",
        },
    },
    "docking_ramp": {
        "structures": "boarding ramp, hangar deck plating, cargo crates, ceiling floodlights, ship hull doorway",
        "architecture_style": "Lyran hangar bay; matte grey deck, industrial lighting",
        "appearance": "loud industrial hangar; ramp between deck and ship door",
        "northfacing": "open hangar toward parked craft",
        "southfacing": "ship airlock and ramp foot",
        "eastfacing": "stacked cargo modules",
        "westfacing": "service vehicles and bulkhead",
        "parent_root": "loc_starlight_weaver",
        "root_meta": None,
    },
    "forest_crash": {
        "structures": "half-buried emergency pod, scorched crater rim, broken trees, smoke wisps",
        "architecture_style": "natural Hokkaidō forest exterior; no buildings",
        "appearance": "smoke, scorched earth, wet undergrowth after rain",
        "northfacing": "dense trees",
        "southfacing": "clearing edge and smoke trail",
        "eastfacing": "pod hull and hatch",
        "westfacing": "fallen trunks",
        "parent_root": "loc_forest_exterior",
        "root_meta": {
            "name": "Hokkaidō Forest Exterior",
            "description": "Remote forest near civilization where craft may come down.",
            "structures": "trees, clearing, dirt track",
            "architecture_style": "natural forest exterior",
            "appearance": "wet evergreen, mountain air",
        },
    },
    "hotel": {
        "structures": "single bed, bedside lamp, small desk, window with curtains",
        "architecture_style": "simple Japanese business hotel interior; plain walls, linoleum",
        "appearance": "sparse rented room; temporary and impersonal",
        "northfacing": "window to street lights",
        "southfacing": "door to corridor",
        "eastfacing": "bathroom door",
        "westfacing": "wardrobe closet",
        "parent_root": "loc_hotel",
        "root_meta": {
            "name": "Town Hotel",
            "description": "Small local hotel for temporary stays.",
            "structures": "rooms along corridor",
            "architecture_style": "modest Japanese hotel",
            "appearance": "clean but bland",
        },
    },
    "market": {
        "structures": "cooking grills, steam hoods, food stalls, hanging lanterns, plastic stools",
        "architecture_style": "Japanese covered market street; lanterns, steam, wet pavement",
        "appearance": "steamy, bright, crowded with food smells",
        "northfacing": "market aisle receding under roof",
        "southfacing": "open street end",
        "eastfacing": "grill stations",
        "westfacing": "customer seating",
        "parent_root": "loc_market",
        "root_meta": {
            "name": "Town Market",
            "description": "Covered food stall market in the Japanese town.",
            "structures": "stalls, grills, lanterns",
            "architecture_style": "Japanese market arcade",
            "appearance": "steam and lantern glow",
        },
    },
    "sushi": {
        "structures": "low wooden sushi counter, cushioned stools, refrigerated glass case, chef station",
        "architecture_style": "intimate Japanese sushi bar; dark wood and warm lamps",
        "appearance": "intimate counter seating; quiet service",
        "northfacing": "chef and glass case",
        "southfacing": "door to street",
        "eastfacing": "stool row",
        "westfacing": "wall menu",
        "parent_root": "loc_sushi_restaurant",
        "root_meta": {
            "name": "Sushi Restaurant",
            "description": "Small counter sushi restaurant in town.",
            "structures": "counter, kitchen pass",
            "architecture_style": "Japanese sushi bar interior",
            "appearance": "warm wood, intimate",
        },
    },
    "park": {
        "structures": "wooden park bench, cherry tree trunk, gravel path",
        "architecture_style": "small Japanese town park exterior",
        "appearance": "shaded bench under large tree at dusk",
        "northfacing": "tree canopy and sky",
        "southfacing": "path toward street lamps",
        "eastfacing": "grass and shrubs",
        "westfacing": "distant shrine roof",
        "parent_root": "loc_town_park",
        "root_meta": {
            "name": "Town Park",
            "description": "Quiet park with cherry tree and benches.",
            "structures": "bench, path, trees",
            "architecture_style": "Japanese town park exterior",
            "appearance": "peaceful dusk",
        },
    },
}


def _class_for_id(lid: str, name: str = "", desc: str = "") -> str:
    blob = f"{lid} {name} {desc}".lower()
    if "docking" in blob or "hangar" in blob or "ramp" in blob:
        return "docking_ramp"
    if "flight" in blob or "starlight" in blob or "weaver" in blob and "dock" not in blob:
        if "dock" in blob or "ramp" in blob:
            return "docking_ramp"
        if "flight" in blob or "bridge" in blob or "deck" in blob:
            return "starship"
    if "starlight" in blob or "starship" in blob or "hangar" in blob:
        return "starship" if "dock" not in blob and "ramp" not in blob else "docking_ramp"
    if "observatory" in blob or "control_room" in blob or "mikasa" in blob:
        return "observatory_control"
    if "tailor" in blob or "workshop" in blob or "shop_main" in blob:
        return "tailor_shop"
    if "forest" in blob or "crash" in blob or "clearing" in blob:
        return "forest_crash"
    if "hotel" in blob:
        return "hotel"
    if "market" in blob or "stall" in blob:
        return "market"
    if "sushi" in blob or "restaurant" in blob:
        return "sushi"
    if "park" in blob or "bench" in blob:
        return "park"
    return "hotel"  # neutral fallback


def _ensure_root(locations: dict, root_id: str, meta: dict, world: dict) -> None:
    if root_id in locations:
        loc = locations[root_id]
    else:
        loc = {
            "location_id": root_id,
            "name": meta.get("name") or root_id,
            "entity_type": "location",
            "scenes_used": [],
            "direction_variants": {},
            "field_provenance": {},
            "provenance": {"source": "repair_location_cast_mapping"},
        }
        locations[root_id] = loc
    for k, v in (meta or {}).items():
        if v:
            loc[k] = v
    # Era from world; architecture room-specific already in meta
    loc["era"] = loc.get("era") or world.get("era") or "2025 (near future)"
    loc["culture"] = loc.get("culture") or world.get("culture") or ""
    loc["technology_level"] = loc.get("technology_level") or world.get("technology_level") or ""
    loc["world_description"] = loc.get("world_description") or world.get("world_description") or ""


def _apply_recipe(node: dict, recipe: dict, world: dict) -> None:
    for k in (
        "structures",
        "architecture_style",
        "appearance",
        "northfacing",
        "southfacing",
        "eastfacing",
        "westfacing",
    ):
        if recipe.get(k):
            node[k] = recipe[k]
    node["era"] = world.get("era") or node.get("era") or "2025 (near future)"
    node["culture"] = world.get("culture") or node.get("culture") or ""
    node["technology_level"] = world.get("technology_level") or node.get("technology_level") or ""
    # Clear bad floorplan seed so spatial rebuilds from structures text
    if isinstance(node.get("floorplan"), dict):
        fp = node["floorplan"]
        if not (fp.get("objects") or []):
            node["floorplan"] = None


def repair_locations(graph: dict) -> list[str]:
    notes: list[str] = []
    world = graph.get("world") or {}
    if not isinstance(world, dict):
        world = {}
    locations = graph.setdefault("locations", {})
    sublocations = graph.setdefault("sublocations", {})
    if not isinstance(locations, dict):
        locations = {}
        graph["locations"] = locations
    if not isinstance(sublocations, dict):
        sublocations = {}
        graph["sublocations"] = sublocations

    # Ensure roots exist for each class
    for cls, recipe in _ROOM_RECIPES.items():
        root = recipe.get("parent_root")
        meta = recipe.get("root_meta")
        if root and meta:
            _ensure_root(locations, root, meta, world)
            notes.append(f"root ensured: {root}")

    # Reparent + restructure every sublocation
    for lid, node in list(sublocations.items()):
        if not isinstance(node, dict):
            continue
        cls = _class_for_id(lid, str(node.get("name") or ""), str(node.get("description") or ""))
        recipe = _ROOM_RECIPES[cls]
        old_parent = node.get("parent_location_id")
        new_parent = recipe["parent_root"]
        node["parent_location_id"] = new_parent
        node["location_id"] = lid
        _apply_recipe(node, recipe, world)
        if old_parent != new_parent:
            notes.append(f"reparent {lid}: {old_parent} -> {new_parent}")
        notes.append(f"structures fixed {lid} class={cls}")

    # Create missing docking ramp used by frames
    docking_id = "loc_starlight_weaver_docking_ramp"
    if docking_id not in sublocations:
        recipe = _ROOM_RECIPES["docking_ramp"]
        sublocations[docking_id] = {
            "location_id": docking_id,
            "name": "Docking Ramp / Hangar",
            "parent_location_id": recipe["parent_root"],
            "description": "Hangar deck with boarding ramp into the Starlight Weaver.",
            "size": "large",
            "scenes_used": [],
            "direction_variants": {},
            "landmarks": [],
            "provenance": {"source": "repair_location_cast_mapping"},
            "field_provenance": {},
        }
        _apply_recipe(sublocations[docking_id], recipe, world)
        notes.append(f"created missing sublocation {docking_id}")

    # Fix root architecture (observatory should not claim spacecraft)
    if "loc_observatory" in locations:
        locations["loc_observatory"]["architecture_style"] = (
            "utilitarian mountain research facility; concrete, steel, weather seals"
        )
        locations["loc_observatory"]["structures"] = "antenna array, control building, dish mount"

    return notes


def _identity_dict(cast: dict) -> dict:
    ident = cast.get("identity")
    if isinstance(ident, dict):
        return ident
    return {}


def repair_cast(graph: dict) -> list[str]:
    notes: list[str] = []
    world = graph.get("world") or {}
    cast = graph.get("cast") or {}
    if not isinstance(cast, dict):
        return notes

    # Canonical appearance/wardrobe by id patterns
    recipes = {
        "cast_watanabe": {
            "species": "human",
            "appearance": (
                "Older Japanese man, long grey hair, full grey beard, wire-frame glasses, "
                "weathered sincere face; lab coat over shirt; practical shoes — radio astronomer on duty, not street fashion."
            ),
            "wardrobe": "white lab coat, collared shirt, dark trousers, practical shoes",
        },
        "cast_petey": {
            "species": "human",
            "appearance": (
                "Young adult Japanese man, dark short hair, kind sharp features, wire-rim glasses optional; "
                "working tailor — waistcoat or apron over white shirt, chalk marks, shears nearby."
            ),
            "wardrobe": "white shirt, dark waistcoat or tailor apron, dark trousers, leather shoes",
        },
        "cast_lyra": {
            "species": "lyran",
            "appearance": (
                "Adolescent Lyran female: golden fur, four pointed ears, amethyst eyes, delicate elongated face, "
                "long tail; trying Earth fashion (crop top / shorts) but clearly non-human Lyran anatomy."
            ),
            "wardrobe": "improvised Earth streetwear on Lyran body: white crop top, black shorts",
        },
        "cast_lyron": {
            "species": "lyran",
            "appearance": (
                "Mature Lyran male commander: black fur, four upright ears, silver eyes, stern noble face, "
                "massive imposing frame; ceremonial Lyran robes with large sleeves."
            ),
            "wardrobe": "deep blue ceremonial Lyran command robes with silver trim",
        },
        "cast_masles": {
            "species": "lyran",
            "appearance": "Tall female Lyran security officer; black fur, grey skin tones, silver eyes; armored duty uniform.",
            "wardrobe": "Lyran security uniform, dark tactical layers",
        },
        "cast_ssiwo": {
            "species": "nmeemba",
            "appearance": (
                "Nmeemba pilot: smooth purple skin, elongated humanoid form, four arms, multifaceted dark eyes; "
                "fluid posture at consoles."
            ),
            "wardrobe": "fitted pilot suit, multi-limb gloves",
        },
    }

    for cid, node in cast.items():
        if not isinstance(node, dict):
            continue
        # Pattern match recipes
        recipe = recipes.get(cid)
        if not recipe:
            name = str(node.get("name") or "").lower()
            for key, r in recipes.items():
                if key.replace("cast_", "") in cid.lower() or key.replace("cast_", "") in name:
                    recipe = r
                    break
        if not recipe:
            # Lyran ethnicity fix from identity
            ident = _identity_dict(node)
            eth = str(ident.get("ethnicity") or "").lower()
            if eth == "lyran" or "lyran" in str(node.get("summary") or "").lower():
                recipe = {
                    "species": "lyran",
                    "appearance": str(ident.get("head") or node.get("summary") or "Lyran being"),
                    "wardrobe": "Lyran attire appropriate to role",
                }
        if not recipe:
            continue

        old_species = node.get("species")
        node["species"] = recipe["species"]
        node["appearance"] = recipe["appearance"]
        node["era"] = world.get("era") or "2025 (near future)"
        node["culture"] = world.get("culture") or node.get("culture") or ""
        # identity block
        ident = _identity_dict(node)
        ident["species"] = recipe["species"]
        if recipe["species"] != "human":
            ident["ethnicity"] = recipe["species"]
        if "wardrobe" in recipe:
            ident["wardrobe"] = recipe["wardrobe"]
            # schema: identity.clothing is list[str], not a free string
            clothes = [p.strip() for p in re.split(r"[,;]", recipe["wardrobe"]) if p.strip()]
            ident["clothing"] = clothes
            if "outfit" not in ident:
                ident["outfit"] = recipe["wardrobe"]
        node["identity"] = ident
        # age_variants default wardrobe if present
        av = (node.get("age_variants") or {}).get("default")
        if isinstance(av, dict):
            av["summary"] = av.get("summary") or "present day"
            states = av.get("states")
            if isinstance(states, dict):
                for st in states.values():
                    if isinstance(st, dict) and not st.get("wardrobe"):
                        st["wardrobe"] = recipe.get("wardrobe")
        notes.append(f"cast {cid}: species {old_species!r}->{recipe['species']!r}; appearance set")

    return notes


def repair_frame_location_ids(graph: dict) -> list[str]:
    notes: list[str] = []
    frames = graph.get("frames") or {}
    subs = graph.get("sublocations") or {}
    locs = graph.get("locations") or {}
    for fid, fr in frames.items():
        if not isinstance(fr, dict):
            continue
        lid = str(fr.get("location_id") or "")
        if lid and lid not in subs and lid not in locs:
            # map docking alias
            if "docking" in lid or "hangar" in lid:
                fr["location_id"] = "loc_starlight_weaver_docking_ramp"
                notes.append(f"{fid}: location_id {lid} -> loc_starlight_weaver_docking_ramp")
            elif "flight" in lid:
                fr["location_id"] = "loc_starlight_weaver_flight_deck"
                notes.append(f"{fid}: location_id {lid} -> loc_starlight_weaver_flight_deck")
    return notes


_OFF_SCREEN_TOKENS = (
    "off screen",
    "off-screen",
    "offscreen",
    "not visible",
    "not in frame",
    "not in shot",
    "unseen",
    "off camera",
    "off-camera",
)


def _prop_visible_on_screen(pv: dict) -> bool:
    screen = str(pv.get("screen_position") or "").strip().lower()
    if screen in {"off_screen", "off-screen", "offscreen", "not_visible", "hidden"}:
        return False
    visibility = str(pv.get("visibility") or "").strip().lower()
    if visibility in {"hidden", "off_screen", "off-screen", "not_visible", "none"}:
        return False
    spatial = " ".join(
        str(pv.get(k) or "")
        for k in ("spatial_position", "condition_or_action", "condition", "condition_detail")
    ).lower()
    if any(t in spatial for t in _OFF_SCREEN_TOKENS):
        return False
    return True


# Location-class → prop id prefixes that are allowed to remain on-screen
_LOC_PROP_ALLOW: dict[str, tuple[str, ...]] = {
    "observatory": ("oscilloscope", "tea_cup", "recorder", "antenna", "radio"),
    "tailor": ("indigo", "scissors", "measuring", "silk", "dress", "thread", "sketch"),
    "hangar": ("pod", "crate", "ramp", "ship"),
    "starship": ("console", "holo", "pod"),
    "forest": ("pod", "smoke", "tree"),
    "market": ("fish", "grill", "lantern", "stall"),
    "sushi": ("fish", "sushi", "plate", "knife"),
    "hotel": ("bag", "key", "lamp"),
    "park": ("bench",),
}


def _loc_class_for_frame(lid: str) -> str:
    blob = lid.lower()
    if "observatory" in blob or "control" in blob:
        return "observatory"
    if "tailor" in blob or "workshop" in blob:
        return "tailor"
    if "docking" in blob or "hangar" in blob or "ramp" in blob:
        return "hangar"
    if "flight" in blob or "starlight" in blob:
        return "starship"
    if "forest" in blob or "crash" in blob:
        return "forest"
    if "market" in blob or "stall" in blob:
        return "market"
    if "sushi" in blob:
        return "sushi"
    if "hotel" in blob:
        return "hotel"
    if "park" in blob:
        return "park"
    return ""


def _prop_fits_location(prop_id: str, loc_class: str) -> bool:
    if not loc_class:
        return True
    allow = _LOC_PROP_ALLOW.get(loc_class) or ()
    if not allow:
        return True
    pid = prop_id.lower()
    return any(tok in pid for tok in allow)


# Canonical clean backgrounds when Stage-1 mixed rooms into the text brief
_FRAME_BG_FIXES: dict[str, str] = {
    "f_001": (
        "Cavernous mid-century radio observatory control room: concrete bunker walls, "
        "green phosphor oscilloscope banks, cable looms, rolling chairs, cold tea cup; "
        "north window opens onto rain-slicked mountain antenna field. No sewing machines, "
        "no fabric, no wooden shop interiors."
    ),
    "f_002": (
        "Same pure radio control room facing south: equipment racks, cable trays, green "
        "phosphor screens, cluttered metal desk, oscilloscope waveform, cold tea cup; "
        "reinforced facility interior only. No side-street alley, no sewing machine, "
        "no wooden workshop walls."
    ),
    "f_003": (
        "Traditional Japanese tailor workshop: large wooden cutting table, industrial "
        "sewing machine, wall of thread spools, dress forms, fabric bolts, warm timber "
        "and paper screens. No radio gear, no lab coats, no oscilloscopes."
    ),
    "f_005": (
        "Lyran hangar bay: matte grey deck plating, industrial floodlights, cargo crates, "
        "boarding ramp into ship hull doorway, distant craft. No Earth fashion props, "
        "no finished dress, no tailor tools."
    ),
    "f_009": (
        "Japanese covered food-market arcade at night: hanging paper lanterns, steam from "
        "grills, plastic stools, wet pavement. Central subject is bipedal anthropomorphic "
        "Lyran (golden fur, four ears, tail) — not a quadruped dog."
    ),
}


def repair_frame_props_and_backgrounds(graph: dict) -> list[str]:
    """Strip off-screen / wrong-room props; clean contaminated background briefs."""
    notes: list[str] = []
    frames = graph.get("frames") or {}
    fpn = graph.get("frame_prompt_nodes") or {}
    if not isinstance(frames, dict):
        return notes

    for fid, fr in frames.items():
        if not isinstance(fr, dict):
            continue
        lid = str(fr.get("location_id") or "")
        loc_class = _loc_class_for_frame(lid)

        # prop_visible: keep only on-screen + location-plausible
        pvs = fr.get("prop_visible") or []
        if isinstance(pvs, list) and pvs:
            kept: list[dict] = []
            for pv in pvs:
                if not isinstance(pv, dict):
                    continue
                pid = str(pv.get("prop_id") or "")
                if not _prop_visible_on_screen(pv):
                    notes.append(f"{fid}: drop off-screen prop {pid}")
                    continue
                if not _prop_fits_location(pid, loc_class):
                    notes.append(f"{fid}: drop wrong-room prop {pid} for {loc_class}")
                    continue
                kept.append(pv)
            fr["prop_visible"] = kept
            fr["prop_ids"] = [str(p.get("prop_id")) for p in kept if p.get("prop_id")]
            notes.append(f"{fid}: prop_ids -> {fr['prop_ids']}")

        # Lyra on hangar must not hold finished dress
        if loc_class in {"hangar", "starship", "forest"}:
            for cv in fr.get("cast_visible") or []:
                if not isinstance(cv, dict):
                    continue
                if "lyra" not in str(cv.get("cast_id") or "").lower():
                    continue
                held = list(cv.get("props_held") or [])
                interacted = list(cv.get("props_interacted") or [])
                new_held = [p for p in held if "dress" not in p.lower() and "silk" not in p.lower()]
                new_int = [p for p in interacted if "dress" not in p.lower() and "silk" not in p.lower()]
                if new_held != held or new_int != interacted:
                    cv["props_held"] = new_held
                    cv["props_interacted"] = new_int
                    rel = cv.get("prop_relations") or {}
                    if isinstance(rel, dict):
                        for k in list(rel.keys()):
                            if "dress" in k.lower() or "silk" in k.lower():
                                del rel[k]
                    notes.append(f"{fid}: cleared dress/silk from Lyra hands")

        # Clean contaminated backgrounds
        if fid in _FRAME_BG_FIXES:
            old = str(fr.get("background_visual_description") or "")
            new = _FRAME_BG_FIXES[fid]
            if "side alley" in old.lower() or "sewing" in old.lower() or fid in _FRAME_BG_FIXES:
                # Always apply canonical pure-room bg for known contaminated frames
                fr["background_visual_description"] = new
                notes.append(f"{fid}: background_visual_description purified")

        # Sync frame_prompt_node media paths + nested frame snapshot
        node = fpn.get(fid) if isinstance(fpn, dict) else None
        if isinstance(node, dict):
            node["visible_prop_ids"] = list(fr.get("prop_ids") or [])
            pmp = node.get("prop_media_paths") or {}
            if isinstance(pmp, dict):
                allow = set(fr.get("prop_ids") or [])
                node["prop_media_paths"] = {k: v for k, v in pmp.items() if k in allow}
            node["location_prompt_text"] = (
                f"{lid}; {fr.get('background_visual_description') or node.get('location_prompt_text') or ''}"
            )[:800]
            # Nested frame copy must match repaired top-level frame or assembly
            # will re-pack contaminated props/backgrounds from the snapshot.
            nested = node.get("frame")
            if isinstance(nested, dict):
                for key in (
                    "prop_ids",
                    "prop_visible",
                    "cast_visible",
                    "background_visual_description",
                    "location_id",
                ):
                    if key in fr:
                        nested[key] = deepcopy(fr[key])
                notes.append(f"{fid}: synced nested frame_prompt_node.frame")

    return notes


def repair_cast_states_species_lock(graph: dict) -> list[str]:
    """Push hard species anatomy into age_variant state descriptions."""
    notes: list[str] = []
    cast = graph.get("cast") or {}
    locks = {
        "cast_lyra": (
            "BIPEDAL anthropomorphic Lyran adolescent female (NOT a dog, NOT a quadruped, NOT human-only): "
            "golden body fur, FOUR pointed ears, amethyst eyes, thick expressive tail, digitigrade legs; "
            "stands upright on two legs. Earth streetwear: white crop top, black shorts, bare feet."
        ),
        "cast_lyron": (
            "BIPEDAL anthropomorphic Lyran mature male commander (NOT human Starfleet, NOT grey elf only): "
            "black body fur, FOUR upright ears, silver eyes, stern noble muzzle, imposing height, tail; "
            "deep blue ceremonial Lyran robes with large sleeves and silver trim."
        ),
        "cast_petey": (
            "Young adult Japanese man (NOT elderly, NOT Watanabe): short dark hair, kind sharp features, "
            "lean; working tailor — white shirt, dark waistcoat, cloth apron, dark trousers, leather shoes."
        ),
        "cast_watanabe": (
            "Older Japanese radio astronomer: long grey hair, full grey beard, wire glasses, weathered face; "
            "white lab coat over collared shirt — pure scientist, never tailor wardrobe."
        ),
    }
    for cid, lock in locks.items():
        node = cast.get(cid)
        if not isinstance(node, dict):
            continue
        node["appearance"] = lock
        av = (node.get("age_variants") or {}).get("default")
        if isinstance(av, dict):
            states = av.get("states") or {}
            if isinstance(states, dict):
                for st in states.values():
                    if isinstance(st, dict):
                        desc = str(st.get("description") or "")
                        if lock[:40] not in desc:
                            st["description"] = lock + " | " + desc
                            st["summary"] = (st.get("summary") or "") + " [species-locked]"
        notes.append(f"species-lock {cid}")
    return notes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-dir", required=True, type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    project_dir = args.project_dir.resolve()
    graph_path = project_dir / "graph" / "narrative_graph.json"
    if not graph_path.is_file():
        print("FAIL: no graph", graph_path, file=sys.stderr)
        return 2

    raw = json.loads(graph_path.read_text(encoding="utf-8"))
    notes: list[str] = []
    notes.extend(repair_locations(raw))
    notes.extend(repair_cast(raw))
    notes.extend(repair_cast_states_species_lock(raw))
    notes.extend(repair_frame_location_ids(raw))
    notes.extend(repair_frame_props_and_backgrounds(raw))

    report = {
        "projectDir": str(project_dir),
        "noteCount": len(notes),
        "notes": notes,
    }
    out = project_dir / "spatial" / "repair_location_cast_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.dry_run:
        print(json.dumps(report, indent=2)[:4000])
        return 0

    # Backup
    bak = graph_path.with_suffix(".json.pre_repair_bak")
    if not bak.is_file():
        bak.write_text(graph_path.read_text(encoding="utf-8"), encoding="utf-8")
    graph_path.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("wrote", graph_path)
    print("backup", bak)
    print("report", out)
    print("notes", len(notes))
    for n in notes[:40]:
        print(" -", n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
