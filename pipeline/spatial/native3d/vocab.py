"""Controlled output vocabularies for the directional engine.

These mirror the original Morpheus Wire engine (``pipeline/directional/js/
directional-engine.js`` and ``pipeline/graph/phase2_node_rep.py``). Every solved
field the engine emits is drawn from one of these closed sets, so downstream
consumers (an LLM agent, a prompt assembler, a future node graph) can treat the
output as a finite, enumerable contract rather than free text.
"""

from __future__ import annotations

# Camera cardinal/vertical facing.
CAM_DIRECTION_VOCAB: tuple[str, ...] = ("north", "south", "east", "west", "above", "low")

# On-screen horizontal placement + depth band.
SCREEN_POS_VOCAB: tuple[str, ...] = (
    "frame_left_third", "frame_left_quarter", "frame_center",
    "frame_right_quarter", "frame_right_third",
    "background", "midground", "foreground", "off_screen",
)

# Body / head orientation relative to the camera.
FACING_VOCAB: tuple[str, ...] = (
    "forward", "backward",
    "profile_left", "profile_right",
    "three_quarter_left", "three_quarter_right",
    "down", "up",
)

# Gaze direction.
EYE_DIR_VOCAB: tuple[str, ...] = (
    "forward", "at_camera", "closed",
    "glancing_left", "glancing_right", "glancing_up", "glancing_down",
    "at_target",
)

# Depth bands (subset of SCREEN_POS used for the `depth` field).
DEPTH_TOKENS: tuple[str, ...] = ("foreground", "midground", "background")

# Logical primitive + compound prefab shapes a structure/prop may take.
STRUCT_SHAPES: tuple[str, ...] = (
    "box", "low_box", "cylinder", "pillar", "sphere", "cone",
    # taxonomy-driven solids (geom_profile / render3d)
    "slab", "flat", "mat", "shelf", "counter", "alcove",
    # pretuned compound prefabs (geom_prefabs)
    "lamp", "chair", "stool", "table", "desk", "bench", "bed", "cabinet",
    "sofa", "crate", "tree", "plant", "sign", "stall", "fridge", "stove",
    "sink", "toilet", "tub", "well", "road", "path", "building", "building_shell",
    # v2 unique meshes (mapcog_v2.mmap) — specialized common items
    "door", "stairs", "fence", "railing", "bush", "car", "truck",
    "stage", "skyscraper", "house", "strip", "plane",
)

# ---------------------------------------------------------------------------
# Multi-scale map graph (the t2PV expansion layer). These are additive: the
# existing single-room engine is the LEAF ("room") of this ladder, and nothing
# above re-defines anything below.
# ---------------------------------------------------------------------------

# The scope ladder, coarsest first. "room" is the leaf and the ONLY scale that
# resolves to the existing scene contract ({env, entities, camera}).
SCALE_LADDER: tuple[str, ...] = (
    "galactic", "solar_system", "global", "continental", "country",
    "regional", "city", "provenance", "floorplan", "building_level", "room",
)
# name -> ladder index (galactic=0 ... room=10). Larger index == finer scale.
SCALE_INDEX: dict[str, int] = {name: i for i, name in enumerate(SCALE_LADDER)}

# Node kinds: a map region, the leaf room scene, or a named point/area.
NODE_KINDS: tuple[str, ...] = ("map", "room", "feature")

# Footprint primitives a map/feature node may occupy (top-down).
FOOTPRINT_SHAPES: tuple[str, ...] = ("rect", "disc", "poly")

# Cross-node / cross-scale link relations (the `edges[]` vocabulary).
#   contains  — A spatially encloses B
#   adjacent  — A borders B
#   road      — a traversable connection (streets/paths)
#   portal    — a zoom seam: A at one scale IS B at another (door <-> street)
#   ref       — a generic typed reference
#   water     — a waterway connection (emitted by terrain)
#   corridor  — landmass link (settlement ↔ remote / trail / flight); place_map
#   vista     — line-of-sight landmark (place_map vistas)
#   infra     — infrastructure attachment (antenna, pad, relay under a place)
EDGE_REL_VOCAB: tuple[str, ...] = (
    "contains", "adjacent", "road", "portal", "ref", "water",
    "corridor", "vista", "infra",
)

# Terrain feature classes (for the Phase-6 terrain layer; declared here so the
# vocabulary stays in one closed place).
TERRAIN_KINDS: tuple[str, ...] = ("river", "lake", "coast", "ridge", "slope", "plain")

__all__ = [
    "CAM_DIRECTION_VOCAB",
    "SCREEN_POS_VOCAB",
    "FACING_VOCAB",
    "EYE_DIR_VOCAB",
    "DEPTH_TOKENS",
    "STRUCT_SHAPES",
    "SCALE_LADDER",
    "SCALE_INDEX",
    "NODE_KINDS",
    "FOOTPRINT_SHAPES",
    "EDGE_REL_VOCAB",
    "TERRAIN_KINDS",
]
