"""Dense deterministic WorldForm preset catalog (geometry memory).

Pinned content: room kits, furniture, outdoor features, multi-room plates.
Short form aliases trigger these packs; compilers never invent free mesh.
"""

from __future__ import annotations

from typing import Any, Optional


def wall(side: str, desc: str, openings: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    row: dict[str, Any] = {"side": side, "desc": desc}
    if openings:
        row["openings"] = openings
    return row


def S(
    preset: str,
    id: str,
    pos: list[int],
    *,
    size: Optional[list[int]] = None,
    label: Optional[str] = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {"preset": preset, "id": id, "pos_mm": pos}
    if size is not None:
        row["size_mm"] = size
    if label is not None:
        row["label"] = label
    return row


# ---------------------------------------------------------------------------
# Static geometry memory
# ---------------------------------------------------------------------------
STATICS: dict[str, dict[str, Any]] = {
    # shape tokens map to STRUCT_SHAPES / geom_prefabs (label-matched form).
    # Every preset has exactly one unique single-character + alias (a-z / 0-9).
    # Multi-character aliases are preserved for backward compatibility; new
    # single-character aliases are appended so default instance-id stems stay stable.
    "furniture.table@1": {
        "aliases": ["t", "table"], "label": "table", "desc": "table",
        "kind_id": "furniture.table", "shape": "table",
        "size_mm": [1400, 900, 450], "color": "#7a5a3a",
    },
    "furniture.desk@1": {
        "aliases": ["dk", "desk", "d"], "label": "desk", "desc": "work desk",
        "kind_id": "furniture.table", "shape": "desk",
        "size_mm": [1600, 800, 750], "color": "#5a4a3a",
    },
    "furniture.chair@1": {
        "aliases": ["c", "chair"], "label": "chair", "desc": "chair",
        "kind_id": "furniture.chair", "shape": "chair",
        "size_mm": [480, 500, 900], "color": "#6a4a32",
    },
    "furniture.shelf@1": {
        "aliases": ["sh", "shelf", "s"], "label": "shelf", "desc": "shelf",
        "kind_id": "furniture.shelf", "shape": "shelf",
        "size_mm": [1200, 320, 1800], "color": "#6a5a48",
    },
    "furniture.counter@1": {
        "aliases": ["ct", "counter", "k"], "label": "counter", "desc": "counter",
        "kind_id": "furniture.counter", "shape": "counter",
        "size_mm": [2200, 650, 950], "color": "#6a5040",
    },
    "furniture.stool@1": {
        "aliases": ["st", "stool", "o"], "label": "stool", "desc": "stool",
        "kind_id": "furniture.stool", "shape": "stool",
        "size_mm": [420, 420, 450], "color": "#5a4a36",
    },
    "furniture.screen@1": {
        "aliases": ["sc", "screen", "e"], "label": "screen",
        "desc": "screen panel (box solid)",
        "kind_id": "furniture.screen", "shape": "box",
        "size_mm": [1600, 120, 1800], "color": "#3a4660",
    },
    "furniture.bench@1": {
        "aliases": ["bn", "bench", "b"], "label": "bench", "desc": "bench",
        "kind_id": "furniture.bench", "shape": "bench",
        "size_mm": [1800, 500, 450], "color": "#6a4a32",
    },
    "furniture.bed@1": {
        "aliases": ["bed", "y"], "label": "bed", "desc": "bed",
        "kind_id": "furniture.bed", "shape": "bed",
        "size_mm": [2000, 1600, 550], "color": "#7a6a5a",
    },
    "furniture.cabinet@1": {
        "aliases": ["cab", "cabinet", "a"], "label": "cabinet", "desc": "cabinet",
        "kind_id": "furniture.cabinet", "shape": "cabinet",
        "size_mm": [900, 450, 1800], "color": "#5a4838",
    },
    "furniture.sofa@1": {
        "aliases": ["sf", "sofa", "f"], "label": "sofa", "desc": "sofa",
        "kind_id": "furniture.bench", "shape": "sofa",
        "size_mm": [2200, 900, 750], "color": "#4a5a6a",
    },
    "prop.crate@1": {
        "aliases": ["cr", "crate", "r"], "label": "crate", "desc": "crate",
        "kind_id": "prop.crate", "shape": "crate",
        "size_mm": [700, 700, 700], "color": "#8a6a3a",
    },
    "prop.tea_set@1": {
        "aliases": ["ts", "tea_set", "x"], "label": "tea set",
        "desc": "tea set (low_box solid)",
        "kind_id": "prop.tea_set", "shape": "low_box",
        "size_mm": [450, 450, 160], "color": "#cfd6e4",
    },
    "prop.lamp@1": {
        "aliases": ["lp", "lamp", "l"], "label": "lamp", "desc": "lamp",
        "kind_id": "prop.lamp", "shape": "lamp",
        "size_mm": [280, 280, 1600], "color": "#c8b070",
    },
    "prop.plant@1": {
        "aliases": ["pl", "plant", "p"], "label": "plant", "desc": "potted plant",
        "kind_id": "planting.single", "shape": "plant",
        "size_mm": [450, 450, 1100], "color": "#3f6a3a",
    },
    "prop.mat@1": {
        "aliases": ["mat", "m"], "label": "mat", "desc": "floor mat",
        "kind_id": "prop.mat", "shape": "mat",
        "size_mm": [2000, 2000, 30], "color": "#8a6a4a",
    },
    "prop.stall@1": {
        "aliases": ["sl", "stall", "j"], "label": "stall", "desc": "market stall",
        "kind_id": "prop.stall", "shape": "stall",
        "size_mm": [2400, 1400, 2200], "color": "#8a6a3a",
    },
    "prop.sign@1": {
        "aliases": ["sg", "sign", "g"], "label": "sign", "desc": "sign post",
        "kind_id": "prop.sign", "shape": "sign",
        "size_mm": [600, 120, 1800], "color": "#5a4838",
    },
    "prop.tree@1": {
        "aliases": ["tr", "tree", "v"], "label": "tree", "desc": "street tree",
        "kind_id": "vegetation.tree", "shape": "tree",
        "size_mm": [2200, 2200, 5000], "color": "#2f5a32",
    },
    "fixture.toilet@1": {
        "aliases": ["wc", "toilet", "w"], "label": "toilet", "desc": "toilet",
        "kind_id": "fixture.toilet", "shape": "toilet",
        "size_mm": [550, 700, 800], "color": "#d8d8d2",
    },
    "fixture.sink@1": {
        "aliases": ["sk", "sink", "i"], "label": "sink", "desc": "sink",
        "kind_id": "fixture.sink", "shape": "sink",
        "size_mm": [900, 550, 900], "color": "#d2d5d8",
    },
    "fixture.tub@1": {
        "aliases": ["tub", "u"], "label": "tub", "desc": "tub",
        "kind_id": "fixture.tub", "shape": "tub",
        "size_mm": [1700, 750, 600], "color": "#d2d5d8",
    },
    "fixture.stove@1": {
        "aliases": ["stv", "stove", "z"], "label": "stove", "desc": "stove",
        "kind_id": "fixture.stove", "shape": "stove",
        "size_mm": [900, 700, 900], "color": "#3a3a3a",
    },
    "fixture.fridge@1": {
        "aliases": ["fr", "fridge", "h"], "label": "fridge", "desc": "fridge",
        "kind_id": "fixture.fridge", "shape": "fridge",
        "size_mm": [750, 700, 1800], "color": "#8a9aaa",
    },
    # ---- STRUCT_SHAPES coverage: honest primitives / prefabs (not bespoke taxonomy) ----
    "structure.alcove@1": {
        "aliases": ["alcove", "n"], "label": "alcove",
        "desc": "alcove niche (box solid fallback; not bespoke joinery)",
        "kind_id": "structure.alcove", "shape": "alcove",
        "size_mm": [1200, 600, 2200], "color": "#6a5a48",
    },
    "structure.building@1": {
        "aliases": ["building", "q"], "label": "building",
        "desc": "building mass shell prefab (body/roof/door modules)",
        "kind_id": "structure.building", "shape": "building",
        "size_mm": [4000, 3000, 2800], "color": "#8a7a6a",
    },
    "structure.building_shell@1": {
        "aliases": ["building_shell", "bshell", "0"], "label": "building shell",
        "desc": "building shell prefab (body/plinth/roof/facade modules)",
        "kind_id": "structure.building_shell", "shape": "building_shell",
        "size_mm": [4000, 3000, 2800], "color": "#7a6a5a",
    },
    "solid.cone@1": {
        "aliases": ["cone", "1"], "label": "cone",
        "desc": "primitive cone solid",
        "kind_id": "solid.cone", "shape": "cone",
        "size_mm": [800, 800, 1200], "color": "#9a7a5a",
    },
    "solid.cylinder@1": {
        "aliases": ["cylinder", "cyl", "2"], "label": "cylinder",
        "desc": "primitive cylinder solid",
        "kind_id": "solid.cylinder", "shape": "cylinder",
        "size_mm": [600, 600, 1200], "color": "#7a8a9a",
    },
    "solid.flat@1": {
        "aliases": ["flat", "3"], "label": "flat",
        "desc": "thin flat surface (box slab fallback)",
        "kind_id": "solid.flat", "shape": "flat",
        "size_mm": [2000, 2000, 40], "color": "#6a6a68",
    },
    "path.surface@1": {
        "aliases": ["path", "4"], "label": "path",
        "desc": "path surface (thin slab / road primitive)",
        "kind_id": "path.surface", "shape": "path",
        "size_mm": [4000, 1200, 40], "color": "#5a5a52",
    },
    "structure.pillar@1": {
        "aliases": ["pillar", "5"], "label": "pillar",
        "desc": "pillar compound prefab (base/shaft/cap)",
        "kind_id": "structure.pillar", "shape": "pillar",
        "size_mm": [400, 400, 2800], "color": "#c8c0b0",
    },
    "path.road@1": {
        "aliases": ["road", "6"], "label": "road",
        "desc": "road surface (thin slab primitive)",
        "kind_id": "path.road", "shape": "road",
        "size_mm": [6000, 3000, 50], "color": "#3a3a38",
    },
    "solid.slab@1": {
        "aliases": ["slab", "7"], "label": "slab",
        "desc": "thin slab surface (box primitive)",
        "kind_id": "solid.slab", "shape": "slab",
        "size_mm": [2000, 2000, 50], "color": "#6a6860",
    },
    "solid.sphere@1": {
        "aliases": ["sphere", "8"], "label": "sphere",
        "desc": "primitive sphere solid",
        "kind_id": "solid.sphere", "shape": "sphere",
        "size_mm": [800, 800, 800], "color": "#8a9aaa",
    },
    "structure.well@1": {
        "aliases": ["well", "9"], "label": "well",
        "desc": "well compound prefab (ring/posts/beam)",
        "kind_id": "utility.well", "shape": "well",
        "size_mm": [2200, 2200, 1400], "color": "#7a7a72",
    },
}

# ---------------------------------------------------------------------------
# Room kits (dense)
# ---------------------------------------------------------------------------
SCENES: dict[str, dict[str, Any]] = {
    "room.blank@1": {
        "aliases": ["r", "room"], "default_id": "room",
        "label": "Room", "dimensions_mm": [8000, 6000, 3000],
        "exterior": "neutral exterior",
        "walls": [
            wall("north", "north wall"),
            wall("south", "south wall", [{"id": "south_door", "type": "door", "offset": 0, "desc": "entry door"}]),
            wall("east", "east wall"),
            wall("west", "west wall"),
        ],
        "structures": [
            S("furniture.chair@1", "chair_a", [-1500, 800], label="chair"),
            S("prop.lamp@1", "lamp_a", [2200, -1800], label="lamp"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 2400], "facing": "north", "fov": 56},
    },
    "room.teahouse@1": {
        "aliases": ["tea", "teahouse", "t"], "default_id": "room",
        "label": "Tea Room", "dimensions_mm": [8000, 8000, 3000],
        "exterior": "moss garden under soft rain",
        "walls": [
            wall("north", "shoji screen wall",
                 [{"id": "garden_window", "type": "window", "offset": 0, "desc": "garden window"}]),
            wall("south", "hanging scroll wall"),
            wall("east", "tokonoma alcove wall"),
            wall("west", "sliding corridor wall",
                 [{"id": "corridor_door", "type": "door", "offset": 0, "desc": "corridor door"}]),
        ],
        "structures": [
            S("prop.mat@1", "tatami", [0, 0], size=[2800, 2800, 30], label="tatami"),
            S("furniture.table@1", "tea_table", [0, 0], size=[1600, 1000, 400], label="tea table"),
            S("prop.tea_set@1", "tea_set", [0, -200], label="tea set"),
            S("furniture.stool@1", "host_seat", [-1300, 0], label="host seat"),
            S("furniture.stool@1", "guest_seat", [1300, 0], label="guest seat"),
            S("furniture.stool@1", "side_seat", [0, 1400], label="side seat"),
            S("furniture.shelf@1", "tea_shelf", [2900, -2600], label="tea shelf"),
            S("furniture.screen@1", "shoji_screen", [-2800, 2200], label="shoji screen"),
            S("prop.lamp@1", "lantern", [-2600, -2600], label="lantern"),
            S("prop.plant@1", "bonsai", [2600, 2400], label="bonsai"),
            S("prop.crate@1", "supply_crate", [2800, 600], label="supply crate"),
            S("furniture.cabinet@1", "tea_cabinet", [-2900, -800], label="tea cabinet"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 3200], "facing": "north", "fov": 54},
    },
    "room.kitchen@1": {
        "aliases": ["kit", "kitchen", "k"], "default_id": "room",
        "label": "Kitchen", "dimensions_mm": [8000, 6000, 3000],
        "exterior": "service yard",
        "walls": [
            wall("north", "work wall with cabinets"),
            wall("south", "entry wall", [{"id": "kit_door", "type": "door", "offset": 0, "desc": "kitchen door"}]),
            wall("east", "window wall", [{"id": "kit_window", "type": "window", "offset": 0, "desc": "kitchen window"}]),
            wall("west", "pantry wall"),
        ],
        "structures": [
            S("furniture.counter@1", "counter_n", [0, -2200], size=[3200, 650, 950], label="counter"),
            S("fixture.sink@1", "sink", [-900, -2200], label="sink"),
            S("fixture.stove@1", "stove", [900, -2200], label="stove"),
            S("fixture.fridge@1", "fridge", [-2800, -1600], label="fridge"),
            S("furniture.table@1", "island", [400, 400], size=[1400, 900, 900], label="prep table"),
            S("furniture.stool@1", "stool_a", [400, 1400], label="stool"),
            S("furniture.stool@1", "stool_b", [-400, 1400], label="stool"),
            S("furniture.shelf@1", "pantry_shelf", [2800, 1600], label="pantry shelf"),
            S("furniture.cabinet@1", "cupboard", [2800, -1600], label="cupboard"),
            S("prop.crate@1", "produce_crate", [-2000, 1600], label="produce crate"),
            S("prop.lamp@1", "kit_lamp", [0, 2200], label="lamp"),
            S("prop.plant@1", "herb_pot", [2000, 2200], label="herbs"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 2400], "facing": "north", "fov": 58},
    },
    "room.office@1": {
        "aliases": ["off", "office", "o"], "default_id": "room",
        "label": "Office", "dimensions_mm": [8000, 6000, 3000],
        "exterior": "corridor",
        "walls": [
            wall("north", "window wall", [{"id": "off_window", "type": "window", "offset": 0, "desc": "office window"}]),
            wall("south", "entry wall", [{"id": "off_door", "type": "door", "offset": 0, "desc": "office door"}]),
            wall("east", "bookshelf wall"),
            wall("west", "side wall"),
        ],
        "structures": [
            S("furniture.desk@1", "desk", [0, -800], label="desk"),
            S("furniture.chair@1", "desk_chair", [0, 200], label="desk chair"),
            S("furniture.chair@1", "guest_a", [-1600, 1200], label="guest chair"),
            S("furniture.chair@1", "guest_b", [1600, 1200], label="guest chair"),
            S("furniture.shelf@1", "bookcase", [2800, -1600], label="bookcase"),
            S("furniture.cabinet@1", "file_cab", [-2800, -1600], label="file cabinet"),
            S("furniture.table@1", "side_table", [-2400, 1800], size=[800, 600, 500], label="side table"),
            S("prop.lamp@1", "desk_lamp", [700, -800], label="desk lamp"),
            S("prop.plant@1", "office_plant", [2600, 1800], label="plant"),
            S("furniture.sofa@1", "lounge", [0, 2000], size=[2000, 800, 700], label="lounge"),
            S("prop.mat@1", "rug", [0, 0], size=[3000, 2000, 30], label="rug"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 2400], "facing": "north", "fov": 56},
    },
    "room.bathroom@1": {
        "aliases": ["bath", "bathroom", "b"], "default_id": "room",
        "label": "Bathroom", "dimensions_mm": [4200, 3400, 2700],
        "exterior": "service corridor",
        "walls": [
            wall("north", "tiled wet wall"),
            wall("south", "entry wall", [{"id": "bath_door", "type": "door", "offset": 0, "desc": "bathroom door"}]),
            wall("east", "window wall", [{"id": "bath_window", "type": "window", "offset": 0, "desc": "frosted window"}]),
            wall("west", "plumbing wall"),
        ],
        "structures": [
            S("fixture.toilet@1", "toilet", [-1250, -850], label="toilet"),
            S("fixture.sink@1", "sink", [1150, -900], label="sink"),
            S("fixture.tub@1", "tub", [0, 950], label="tub"),
            S("furniture.shelf@1", "linen_shelf", [1450, 900], size=[800, 280, 1600], label="linen shelf"),
            S("prop.mat@1", "bath_mat", [0, 0], size=[1000, 600, 30], label="bath mat"),
            S("prop.plant@1", "bath_plant", [-1450, 900], size=[300, 300, 800], label="plant"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 1200], "facing": "north", "fov": 62},
    },
    "room.hallway@1": {
        "aliases": ["hall", "hallway", "h"], "default_id": "room",
        "label": "Hallway", "dimensions_mm": [12000, 2800, 3000],
        "exterior": "adjoining rooms",
        "walls": [
            wall("north", "north corridor wall",
                 [{"id": "north_door", "type": "door", "offset": -0.35, "desc": "north room door"},
                  {"id": "north_door_b", "type": "door", "offset": 0.35, "desc": "north side door"}]),
            wall("south", "south corridor wall",
                 [{"id": "south_door", "type": "door", "offset": 0, "desc": "south room door"}]),
            wall("east", "far end wall"),
            wall("west", "entry end wall",
                 [{"id": "hall_entry", "type": "door", "offset": 0, "desc": "hall entry"}]),
        ],
        "structures": [
            S("furniture.bench@1", "bench_w", [-3500, 700], label="bench"),
            S("furniture.bench@1", "bench_e", [3500, -700], label="bench"),
            S("prop.lamp@1", "hall_lamp_a", [-2000, 0], label="lamp"),
            S("prop.lamp@1", "hall_lamp_b", [2000, 0], label="lamp"),
            S("prop.plant@1", "hall_plant", [0, 700], label="plant"),
            S("furniture.cabinet@1", "hall_cabinet", [4500, 0], size=[600, 400, 1600], label="cabinet"),
            S("prop.mat@1", "runner", [0, 0], size=[8000, 900, 30], label="runner"),
            S("prop.sign@1", "room_sign", [-4500, -700], label="sign"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [-5000, 0], "facing": "east", "fov": 58},
    },
    "room.market@1": {
        "aliases": ["mkt", "market"], "default_id": "room",
        "label": "Market Hall", "dimensions_mm": [14000, 10000, 4000],
        "exterior": "plaza",
        "walls": [
            wall("north", "open arcade north"),
            wall("south", "entry wall", [{"id": "mkt_door", "type": "door", "offset": 0, "desc": "market entry"}]),
            wall("east", "east stall wall"),
            wall("west", "west stall wall"),
        ],
        "structures": [
            S("prop.stall@1", "stall_a", [-3500, -2000], label="produce stall"),
            S("prop.stall@1", "stall_b", [0, -2000], label="tea stall"),
            S("prop.stall@1", "stall_c", [3500, -2000], label="craft stall"),
            S("prop.stall@1", "stall_d", [-3500, 2500], label="fish stall"),
            S("prop.stall@1", "stall_e", [3500, 2500], label="textile stall"),
            S("furniture.table@1", "center_table", [0, 800], size=[2000, 1000, 800], label="display table"),
            S("furniture.bench@1", "bench_a", [-2000, 3500], label="bench"),
            S("furniture.bench@1", "bench_b", [2000, 3500], label="bench"),
            S("prop.crate@1", "crate_a", [-5000, 0], label="crate"),
            S("prop.crate@1", "crate_b", [5000, 0], label="crate"),
            S("prop.crate@1", "crate_c", [-5000, 2800], label="crate"),
            S("prop.lamp@1", "mkt_lamp_a", [-2000, 0], label="lamp"),
            S("prop.lamp@1", "mkt_lamp_b", [2000, 0], label="lamp"),
            S("prop.sign@1", "mkt_sign", [0, -3800], label="market sign"),
            S("prop.plant@1", "mkt_plant", [0, 3800], label="planter"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 4200], "facing": "north", "fov": 60},
    },
    "room.inn_lobby@1": {
        "aliases": ["inn", "lobby"], "default_id": "room",
        "label": "Inn Lobby", "dimensions_mm": [10000, 8000, 3200],
        "exterior": "street porch",
        "walls": [
            wall("north", "hearth wall"),
            wall("south", "street entry", [{"id": "inn_door", "type": "door", "offset": 0, "desc": "inn door"}]),
            wall("east", "stair wall"),
            wall("west", "window wall", [{"id": "inn_window", "type": "window", "offset": 0, "desc": "street window"}]),
        ],
        "structures": [
            S("furniture.counter@1", "desk", [2500, -2200], size=[2400, 700, 1000], label="front desk"),
            S("furniture.stool@1", "clerk_stool", [2500, -1200], label="clerk stool"),
            S("furniture.sofa@1", "sofa", [-2000, 1800], label="sofa"),
            S("furniture.table@1", "coffee_table", [-2000, 600], size=[1200, 700, 400], label="coffee table"),
            S("furniture.chair@1", "chair_a", [-3200, 600], label="chair"),
            S("furniture.chair@1", "chair_b", [-800, 600], label="chair"),
            S("furniture.bench@1", "bench", [2000, 2500], label="bench"),
            S("furniture.shelf@1", "shelf", [-3500, -2200], label="shelf"),
            S("prop.lamp@1", "lamp_a", [-3500, 2500], label="lamp"),
            S("prop.lamp@1", "lamp_b", [3500, 2500], label="lamp"),
            S("prop.plant@1", "plant_a", [3500, -2200], label="plant"),
            S("prop.mat@1", "lobby_rug", [0, 0], size=[4000, 3000, 30], label="rug"),
            S("prop.sign@1", "inn_sign", [0, -3200], label="inn sign"),
            S("furniture.cabinet@1", "key_cabinet", [3500, -800], label="key cabinet"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 3400], "facing": "north", "fov": 56},
    },
    "room.bedroom@1": {
        "aliases": ["bedr", "bedroom"], "default_id": "room",
        "label": "Bedroom", "dimensions_mm": [7000, 5500, 2800],
        "exterior": "garden",
        "walls": [
            wall("north", "headboard wall"),
            wall("south", "entry wall", [{"id": "bed_door", "type": "door", "offset": 0, "desc": "bedroom door"}]),
            wall("east", "window wall", [{"id": "bed_window", "type": "window", "offset": 0, "desc": "bedroom window"}]),
            wall("west", "closet wall"),
        ],
        "structures": [
            S("furniture.bed@1", "bed", [0, -1200], size=[2000, 1600, 550], label="bed"),
            S("furniture.table@1", "nightstand_a", [-1400, -1200], size=[500, 400, 550], label="nightstand"),
            S("furniture.table@1", "nightstand_b", [1400, -1200], size=[500, 400, 550], label="nightstand"),
            S("prop.lamp@1", "bed_lamp", [-1400, -800], size=[180, 180, 900], label="lamp"),
            S("furniture.cabinet@1", "wardrobe", [-2400, 1500], label="wardrobe"),
            S("furniture.chair@1", "chair", [2000, 1500], label="chair"),
            S("furniture.shelf@1", "shelf", [2400, -1500], size=[900, 300, 1600], label="shelf"),
            S("prop.mat@1", "rug", [0, 800], size=[2200, 1400, 30], label="rug"),
            S("prop.plant@1", "plant", [2200, 500], label="plant"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 2200], "facing": "north", "fov": 56},
    },
    # ---- plates ----
    "plate.lantern_quarter@1": {
        "aliases": ["lantern", "quarter", "q", "w.city.lantern"],
        "default_id": "block_lantern", "shell": "plate",
        "label": "Lantern Quarter", "scale": "provenance",
        "dimensions_mm": [140000, 110000, 0],
        "features": [
            {"id": "feat_well", "label": "Stone Well", "kind_id": "utility.well",
             "pos_mm": [0, 0], "size_mm": [3000, 3000]},
            {"id": "feat_plaza", "label": "Town Plaza", "kind_id": "greenspace.plaza_garden",
             "pos_mm": [0, 0], "size_mm": [22000, 18000]},
            {"id": "road_main_ns", "label": "Main Street", "kind_id": "path.street",
             "pos_mm": [0, 0], "size_mm": [6000, 100000]},
            {"id": "road_cross_ew", "label": "Cross Lane", "kind_id": "path.lane",
             "pos_mm": [0, 0], "size_mm": [120000, 5000]},
            {"id": "path_tea", "label": "Tea Path", "kind_id": "path.trail",
             "pos_mm": [-18000, -12000], "size_mm": [3000, 16000]},
            {"id": "path_market", "label": "Market Path", "kind_id": "path.trail",
             "pos_mm": [16000, 12000], "size_mm": [3000, 14000]},
            {"id": "park_east", "label": "Lantern Park", "kind_id": "greenspace.city_park",
             "pos_mm": [42000, -28000], "size_mm": [24000, 20000]},
            {"id": "park_bench_a", "label": "Park Bench A", "kind_id": "prop.bench",
             "pos_mm": [38000, -24000], "size_mm": [2000, 600]},
            {"id": "park_bench_b", "label": "Park Bench B", "kind_id": "prop.bench",
             "pos_mm": [46000, -32000], "size_mm": [2000, 600]},
            {"id": "tree_a", "label": "Tree A", "kind_id": "vegetation.tree",
             "pos_mm": [36000, -30000], "size_mm": [4000, 4000]},
            {"id": "tree_b", "label": "Tree B", "kind_id": "vegetation.tree",
             "pos_mm": [48000, -26000], "size_mm": [4000, 4000]},
            {"id": "tree_c", "label": "Tree C", "kind_id": "vegetation.tree",
             "pos_mm": [-45000, 30000], "size_mm": [4000, 4000]},
            {"id": "lamp_n", "label": "Street Lamp N", "kind_id": "prop.lamp",
             "pos_mm": [-4000, -25000], "size_mm": [800, 800]},
            {"id": "lamp_s", "label": "Street Lamp S", "kind_id": "prop.lamp",
             "pos_mm": [4000, 25000], "size_mm": [800, 800]},
            {"id": "lamp_e", "label": "Street Lamp E", "kind_id": "prop.lamp",
             "pos_mm": [30000, -4000], "size_mm": [800, 800]},
            {"id": "lamp_w", "label": "Street Lamp W", "kind_id": "prop.lamp",
             "pos_mm": [-30000, 4000], "size_mm": [800, 800]},
            {"id": "highway_north", "label": "North Highway", "kind_id": "travelway.highway",
             "pos_mm": [0, -52000], "size_mm": [130000, 8000]},
        ],
        "buildings": [
            {
                "id": "bld_teahouse", "label": "Tea House", "kind_id": "building.tea_house",
                "pos_mm": [-32000, -22000], "size_mm": [18000, 14000],
                "rooms": [
                    {"preset": "room.teahouse@1", "id": "room_tea", "origin_mm": [-3000, -2000]},
                    {"preset": "room.kitchen@1", "id": "room_tea_kitchen", "origin_mm": [5000, -2000]},
                    {"preset": "room.hallway@1", "id": "room_tea_hall", "origin_mm": [0, 4000]},
                ],
            },
            {
                "id": "bld_inn", "label": "Crane Inn", "kind_id": "building.inn",
                "pos_mm": [22000, -28000], "size_mm": [16000, 14000],
                "rooms": [
                    {"preset": "room.inn_lobby@1", "id": "room_inn_lobby", "origin_mm": [0, -2000]},
                    {"preset": "room.bedroom@1", "id": "room_inn_bed", "origin_mm": [0, 4000]},
                    {"preset": "room.bathroom@1", "id": "room_inn_bath", "origin_mm": [5000, 4000]},
                ],
            },
            {
                "id": "bld_market", "label": "Market Hall", "kind_id": "building.market_hall",
                "pos_mm": [30000, 22000], "size_mm": [22000, 18000],
                "rooms": [
                    {"preset": "room.market@1", "id": "room_market", "origin_mm": [0, 0]},
                ],
            },
            {
                "id": "bld_house", "label": "Wisteria House", "kind_id": "building.residence",
                "pos_mm": [-40000, 28000], "size_mm": [14000, 12000],
                "rooms": [
                    {"preset": "room.office@1", "id": "room_study", "origin_mm": [-2000, -1500]},
                    {"preset": "room.bedroom@1", "id": "room_bed", "origin_mm": [3000, 2000]},
                    {"preset": "room.kitchen@1", "id": "room_house_kit", "origin_mm": [-2000, 3500]},
                ],
            },
            {
                "id": "bld_shop", "label": "Corner Shop", "kind_id": "building.shop",
                "pos_mm": [-22000, 8000], "size_mm": [12000, 10000],
                "rooms": [
                    {"preset": "room.market@1", "id": "room_shop", "origin_mm": [0, 0]},
                ],
            },
        ],
    },
    "plate.farmstead@1": {
        "aliases": ["farm", "farmstead", "f", "w.nature.farm"],
        "default_id": "farmstead", "shell": "plate",
        "label": "Farmstead", "scale": "provenance",
        "dimensions_mm": [180000, 140000, 0],
        "features": [
            {"id": "feat_well", "label": "Yard Well", "kind_id": "utility.well",
             "pos_mm": [5000, 2000], "size_mm": [2500, 2500]},
            {"id": "path_drive", "label": "Dirt Drive", "kind_id": "path.trail",
             "pos_mm": [0, 20000], "size_mm": [5000, 90000]},
            {"id": "path_yard", "label": "Yard Path", "kind_id": "path.lane",
             "pos_mm": [0, 0], "size_mm": [80000, 4000]},
            {"id": "field_east", "label": "Crop Field", "kind_id": "vegetation.field",
             "pos_mm": [50000, 10000], "size_mm": [50000, 40000]},
            {"id": "paddock_west", "label": "Paddock", "kind_id": "vegetation.paddock",
             "pos_mm": [-55000, -10000], "size_mm": [40000, 35000]},
            {"id": "orchard", "label": "Orchard", "kind_id": "vegetation.orchard",
             "pos_mm": [20000, -45000], "size_mm": [30000, 25000]},
            {"id": "tree_a", "label": "Oak", "kind_id": "vegetation.tree",
             "pos_mm": [-15000, 8000], "size_mm": [5000, 5000]},
            {"id": "tree_b", "label": "Elm", "kind_id": "vegetation.tree",
             "pos_mm": [12000, -12000], "size_mm": [5000, 5000]},
            {"id": "bench_yard", "label": "Yard Bench", "kind_id": "prop.bench",
             "pos_mm": [-8000, 0], "size_mm": [2000, 600]},
            {"id": "road_county", "label": "County Road", "kind_id": "path.road",
             "pos_mm": [0, 65000], "size_mm": [160000, 7000]},
        ],
        "buildings": [
            {
                "id": "bld_farmhouse", "label": "Farmhouse", "kind_id": "building.residence",
                "pos_mm": [-22000, -16000], "size_mm": [16000, 12000],
                "rooms": [
                    {"preset": "room.kitchen@1", "id": "room_kitchen", "origin_mm": [-2000, -1500]},
                    {"preset": "room.bedroom@1", "id": "room_bedroom", "origin_mm": [4000, 2000]},
                    {"preset": "room.office@1", "id": "room_parlor", "origin_mm": [-2000, 3500]},
                ],
            },
            {
                "id": "bld_barn", "label": "Barn", "kind_id": "building.barn",
                "pos_mm": [28000, -12000], "size_mm": [20000, 14000],
                "rooms": [
                    {"preset": "room.market@1", "id": "room_barn", "origin_mm": [0, 0]},
                ],
            },
            {
                "id": "bld_shed", "label": "Tool Shed", "kind_id": "building.workshop",
                "pos_mm": [-8000, 18000], "size_mm": [8000, 6000],
                "rooms": [
                    {"preset": "room.blank@1", "id": "room_shed", "origin_mm": [0, 0]},
                ],
            },
        ],
    },
    "room.apartment_living@1": {
        "aliases": ["apt_living", "living"], "default_id": "room",
        "label": "Apartment Living", "dimensions_mm": [7000, 5500, 2800],
        "exterior": "shared corridor",
        "walls": [
            wall("north", "window wall",
                 [{"id": "liv_window", "type": "window", "offset": 0, "desc": "street window"}]),
            wall("south", "entry wall"),
            wall("east", "party wall"),
            wall("west", "party wall"),
        ],
        "structures": [
            S("furniture.sofa@1", "sofa", [0, 1200], label="sofa"),
            S("furniture.table@1", "coffee", [0, 200], size=[1000, 600, 400], label="coffee table"),
            S("furniture.chair@1", "chair_a", [-1800, 200], label="chair"),
            S("furniture.chair@1", "chair_b", [1800, 200], label="chair"),
            S("furniture.shelf@1", "shelf", [2400, -1600], label="shelf"),
            S("prop.lamp@1", "lamp", [-2200, -1600], label="lamp"),
            S("prop.plant@1", "plant", [2200, 1600], label="plant"),
            S("prop.mat@1", "rug", [0, 400], size=[2800, 2000, 30], label="rug"),
            S("furniture.cabinet@1", "media", [0, -1800], size=[1400, 400, 600], label="media cabinet"),
            S("prop.crate@1", "storage", [-2400, 1400], label="storage"),
        ],
        "camera": {"preset": "camera.global@1", "pos_mm": [0, 2200], "facing": "north", "fov": 56},
    },
    # City scope: deliberate dense locations + deterministic PCG block fill.
    # Form stays short (@city); expand fills streets, parks, declared interiors,
    # and seeded filler massing for the rest of the grid.
    "plate.city_grid@1": {
        "aliases": ["city", "grid", "c", "w.city.grid", "w.city"],
        "default_id": "city_anchor", "shell": "plate",
        "label": "Anchorpoint City", "scale": "city",
        "dimensions_mm": [480000, 360000, 0],  # 480 m × 360 m
        "pcg": {
            "seed": 7,
            "density": 0.9,
            "block_w_m": 32,
            "block_d_m": 26,
            "street_w_m": 10,
            "clear_m": 6,
        },
        "features": [
            {"id": "hwy_ring_n", "label": "North Highway", "kind_id": "travelway.highway",
             "pos_mm": [0, -165000], "size_mm": [460000, 14000]},
            {"id": "hwy_ring_s", "label": "South Highway", "kind_id": "travelway.highway",
             "pos_mm": [0, 165000], "size_mm": [460000, 14000]},
            {"id": "hwy_ring_e", "label": "East Arterial", "kind_id": "travelway.highway",
             "pos_mm": [220000, 0], "size_mm": [12000, 320000]},
            {"id": "ave_ns", "label": "Central Avenue", "kind_id": "path.street",
             "pos_mm": [0, 0], "size_mm": [12000, 300000]},
            {"id": "ave_ew", "label": "Market Boulevard", "kind_id": "path.street",
             "pos_mm": [0, 0], "size_mm": [420000, 12000]},
            {"id": "lane_a", "label": "Lantern Lane", "kind_id": "path.lane",
             "pos_mm": [-90000, -20000], "size_mm": [6000, 160000]},
            {"id": "lane_b", "label": "Harbor Lane", "kind_id": "path.lane",
             "pos_mm": [90000, 20000], "size_mm": [6000, 160000]},
            {"id": "park_central", "label": "Central Park", "kind_id": "greenspace.city_park",
             "pos_mm": [0, 0], "size_mm": [70000, 55000]},
            {"id": "plaza_market", "label": "Market Plaza", "kind_id": "greenspace.plaza_garden",
             "pos_mm": [95000, 55000], "size_mm": [28000, 22000]},
            {"id": "feat_well", "label": "City Well", "kind_id": "utility.well",
             "pos_mm": [-5000, 8000], "size_mm": [4000, 4000]},
            {"id": "park_bench_1", "label": "Park Bench 1", "kind_id": "prop.bench",
             "pos_mm": [-18000, -12000], "size_mm": [2500, 700]},
            {"id": "park_bench_2", "label": "Park Bench 2", "kind_id": "prop.bench",
             "pos_mm": [18000, 12000], "size_mm": [2500, 700]},
            {"id": "park_bench_3", "label": "Park Bench 3", "kind_id": "prop.bench",
             "pos_mm": [0, 22000], "size_mm": [2500, 700]},
            {"id": "tree_1", "label": "Park Tree 1", "kind_id": "vegetation.tree",
             "pos_mm": [-24000, 0], "size_mm": [7000, 7000]},
            {"id": "tree_2", "label": "Park Tree 2", "kind_id": "vegetation.tree",
             "pos_mm": [24000, 0], "size_mm": [7000, 7000]},
            {"id": "tree_3", "label": "Park Tree 3", "kind_id": "vegetation.tree",
             "pos_mm": [0, -24000], "size_mm": [7000, 7000]},
            {"id": "tree_4", "label": "Park Tree 4", "kind_id": "vegetation.tree",
             "pos_mm": [0, 24000], "size_mm": [7000, 7000]},
            {"id": "lamp_n", "label": "Ave Lamp N", "kind_id": "prop.lamp",
             "pos_mm": [-8000, -40000], "size_mm": [1000, 1000]},
            {"id": "lamp_s", "label": "Ave Lamp S", "kind_id": "prop.lamp",
             "pos_mm": [8000, 40000], "size_mm": [1000, 1000]},
        ],
        # Declared locations — full room kits (same fidelity as @tea)
        "buildings": [
            {
                "id": "bld_teahouse", "label": "Lantern Tea House", "kind_id": "building.tea_house",
                "pos_mm": [-70000, -45000], "size_mm": [20000, 16000],
                "rooms": [
                    {"preset": "room.teahouse@1", "id": "room_tea", "origin_mm": [-3000, -2000]},
                    {"preset": "room.kitchen@1", "id": "room_tea_kit", "origin_mm": [5000, -2000]},
                    {"preset": "room.hallway@1", "id": "room_tea_hall", "origin_mm": [0, 4500]},
                ],
            },
            {
                "id": "bld_inn", "label": "Crane Inn", "kind_id": "building.inn",
                "pos_mm": [55000, -60000], "size_mm": [18000, 15000],
                "rooms": [
                    {"preset": "room.inn_lobby@1", "id": "room_inn_lobby", "origin_mm": [0, -2500]},
                    {"preset": "room.bedroom@1", "id": "room_inn_bed", "origin_mm": [-3000, 4000]},
                    {"preset": "room.bathroom@1", "id": "room_inn_bath", "origin_mm": [4500, 4000]},
                ],
            },
            {
                "id": "bld_market", "label": "Grand Market", "kind_id": "building.market_hall",
                "pos_mm": [95000, 55000], "size_mm": [36000, 28000],
                "rooms": [
                    {"preset": "room.market@1", "id": "room_market", "origin_mm": [0, 0]},
                ],
            },
            {
                "id": "bld_office", "label": "Civic Office", "kind_id": "building.tower",
                "pos_mm": [-110000, -70000], "size_mm": [28000, 24000],
                "rooms": [
                    {"preset": "room.office@1", "id": "room_off_a", "origin_mm": [-5000, -3000]},
                    {"preset": "room.office@1", "id": "room_off_b", "origin_mm": [5000, -3000]},
                    {"preset": "room.hallway@1", "id": "room_off_hall", "origin_mm": [0, 4500]},
                    {"preset": "room.kitchen@1", "id": "room_break", "origin_mm": [-5000, 5500]},
                ],
            },
            {
                "id": "bld_housing", "label": "Riverside Flats", "kind_id": "building.residence",
                "pos_mm": [-100000, 80000], "size_mm": [26000, 20000],
                "rooms": [
                    {"preset": "room.bedroom@1", "id": "room_apt_bed", "origin_mm": [-4000, -2000]},
                    {"preset": "room.kitchen@1", "id": "room_apt_kit", "origin_mm": [4000, -2000]},
                    {"preset": "room.bathroom@1", "id": "room_apt_bath", "origin_mm": [0, 3500]},
                    {"preset": "room.office@1", "id": "room_apt_study", "origin_mm": [-4000, 4000]},
                ],
            },
            {
                "id": "bld_shop", "label": "Corner General", "kind_id": "building.shop",
                "pos_mm": [-40000, 25000], "size_mm": [14000, 12000],
                "rooms": [
                    {"preset": "room.market@1", "id": "room_shop", "origin_mm": [0, 0]},
                ],
            },
        ],
    },
    # ---- apartment courtyard walk-up (modular levels + portals + open_space) ----
    "plate.apartment@1": {
        "aliases": ["apartment", "apt", "a", "w.apartment"],
        "default_id": "block_apt", "shell": "plate",
        "label": "Courtyard Apartments", "scale": "provenance",
        "dimensions_mm": [160000, 120000, 0],
        "pcg": {"seed": 7, "density": 0.7, "block_w_m": 24, "block_d_m": 20,
                "street_w_m": 8, "clear_m": 6},
        "features": [
            {"id": "road_main", "label": "Apartment Street", "kind_id": "path.street",
             "pos_mm": [0, 45000], "size_mm": [150000, 9000]},
            {"id": "alley", "label": "Service Alley", "kind_id": "path.lane",
             "pos_mm": [0, -40000], "size_mm": [140000, 6000]},
            {"id": "sidewalk_tree_a", "label": "Street Tree A", "kind_id": "vegetation.tree",
             "pos_mm": [-30000, 35000], "size_mm": [4000, 4000]},
            {"id": "sidewalk_tree_b", "label": "Street Tree B", "kind_id": "vegetation.tree",
             "pos_mm": [30000, 35000], "size_mm": [4000, 4000]},
            {"id": "lamp_a", "label": "Street Lamp", "kind_id": "prop.lamp",
             "pos_mm": [0, 38000], "size_mm": [800, 800]},
        ],
        "buildings": [
            {
                "id": "bld_walkup", "label": "Courtyard Walk-up",
                "kind_id": "building.residence", "modular": True,
                "pos_mm": [0, 0], "size_mm": [32000, 28000],
                "floors": [
                    {
                        "id": "L0", "y_m": 0,
                        "units": [
                            {
                                "id": "unit_a",
                                "rooms": [
                                    {
                                        "preset": "room.apartment_living@1",
                                        "id": "room_a_living",
                                        "grid": {"u": 0, "v": 0},
                                        "doors": [
                                            {"id": "d_entry", "wall": "south", "offset": 0,
                                             "role": "building_entry", "label": "street entry"},
                                            {"id": "d_hall", "wall": "east", "offset": 0,
                                             "role": "internal", "mates": "room_a_hall.d_west"},
                                        ],
                                    },
                                    {
                                        "preset": "room.hallway@1",
                                        "id": "room_a_hall",
                                        "grid": {"u": 1, "v": 0},
                                        "doors": [
                                            {"id": "d_west", "wall": "west", "offset": 0,
                                             "role": "internal", "mates": "room_a_living.d_hall"},
                                            {"id": "d_bed", "wall": "north", "offset": 0,
                                             "role": "internal", "mates": "room_a_bed.d_south"},
                                        ],
                                    },
                                    {
                                        "preset": "room.bedroom@1",
                                        "id": "room_a_bed",
                                        "grid": {"u": 1, "v": 1},
                                        "doors": [
                                            {"id": "d_south", "wall": "south", "offset": 0,
                                             "role": "internal", "mates": "room_a_hall.d_bed"},
                                        ],
                                    },
                                    {
                                        "preset": "room.bathroom@1",
                                        "id": "room_a_bath",
                                        "grid": {"u": 0, "v": 1},
                                        "doors": [],
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "id": "L1", "y_m": 3.2,
                        "units": [
                            {
                                "id": "unit_b",
                                "rooms": [
                                    {
                                        "preset": "room.apartment_living@1",
                                        "id": "room_b_living",
                                        "grid": {"u": 0, "v": 0},
                                        "doors": [
                                            {"id": "d_hall", "wall": "east", "offset": 0,
                                             "role": "internal", "mates": "room_b_hall.d_west"},
                                        ],
                                    },
                                    {
                                        "preset": "room.hallway@1",
                                        "id": "room_b_hall",
                                        "grid": {"u": 1, "v": 0},
                                        "doors": [
                                            {"id": "d_west", "wall": "west", "offset": 0,
                                             "role": "internal", "mates": "room_b_living.d_hall"},
                                            {"id": "d_bed", "wall": "north", "offset": 0,
                                             "role": "internal", "mates": "room_b_bed.d_south"},
                                        ],
                                    },
                                    {
                                        "preset": "room.bedroom@1",
                                        "id": "room_b_bed",
                                        "grid": {"u": 1, "v": 1},
                                        "doors": [
                                            {"id": "d_south", "wall": "south", "offset": 0,
                                             "role": "internal", "mates": "room_b_hall.d_bed"},
                                        ],
                                    },
                                    {
                                        "preset": "room.kitchen@1",
                                        "id": "room_b_kit",
                                        "grid": {"u": 0, "v": 1},
                                        "doors": [],
                                    },
                                ],
                            },
                        ],
                    },
                ],
                "open_space": [
                    {
                        "id": "courtyard",
                        "kind": "courtyard",
                        "label": "Shared Courtyard",
                        "grid_cells": [[2, 0], [2, 1]],
                        "gap_m": 2.5,
                        "links": ["unit_a", "unit_b"],
                    },
                ],
            },
        ],
    },
    # ---- suburb large-house lots ----
    "plate.suburb@1": {
        "aliases": ["suburb", "suburbs", "u", "w.suburb"],
        "default_id": "suburb_loop", "shell": "plate",
        "label": "Willow Suburb", "scale": "provenance",
        "dimensions_mm": [220000, 180000, 0],
        "pcg": {"seed": 7, "density": 0.55, "block_w_m": 36, "block_d_m": 30,
                "street_w_m": 9, "clear_m": 8},
        "features": [
            {"id": "loop_n", "label": "Willow Loop N", "kind_id": "path.street",
             "pos_mm": [0, -60000], "size_mm": [180000, 9000]},
            {"id": "loop_s", "label": "Willow Loop S", "kind_id": "path.street",
             "pos_mm": [0, 60000], "size_mm": [180000, 9000]},
            {"id": "loop_e", "label": "Willow Loop E", "kind_id": "path.street",
             "pos_mm": [80000, 0], "size_mm": [9000, 140000]},
            {"id": "loop_w", "label": "Willow Loop W", "kind_id": "path.street",
             "pos_mm": [-80000, 0], "size_mm": [9000, 140000]},
            {"id": "drive", "label": "Main Driveway", "kind_id": "path.trail",
             "pos_mm": [-20000, 25000], "size_mm": [5000, 40000]},
            {"id": "park_pocket", "label": "Pocket Park", "kind_id": "greenspace.city_park",
             "pos_mm": [50000, -20000], "size_mm": [30000, 25000]},
            {"id": "tree_a", "label": "Oak", "kind_id": "vegetation.tree",
             "pos_mm": [40000, -15000], "size_mm": [5000, 5000]},
            {"id": "tree_b", "label": "Maple", "kind_id": "vegetation.tree",
             "pos_mm": [55000, -25000], "size_mm": [5000, 5000]},
        ],
        "buildings": [
            {
                "id": "bld_mainhouse", "label": "Willow House",
                "kind_id": "building.residence", "modular": True,
                "pos_mm": [-25000, 0], "size_mm": [24000, 20000],
                "floors": [
                    {
                        "id": "L0", "y_m": 0,
                        "units": [
                            {
                                "id": "house",
                                "rooms": [
                                    {
                                        "preset": "room.inn_lobby@1",
                                        "id": "room_foyer",
                                        "grid": {"u": 0, "v": 0},
                                        "doors": [
                                            {"id": "d_front", "wall": "south", "offset": 0,
                                             "role": "building_entry"},
                                            {"id": "d_liv", "wall": "north", "offset": 0,
                                             "role": "internal", "mates": "room_living.d_south"},
                                        ],
                                    },
                                    {
                                        "preset": "room.apartment_living@1",
                                        "id": "room_living",
                                        "grid": {"u": 0, "v": 1},
                                        "doors": [
                                            {"id": "d_south", "wall": "south", "offset": 0,
                                             "role": "internal", "mates": "room_foyer.d_liv"},
                                            {"id": "d_kit", "wall": "east", "offset": 0,
                                             "role": "internal", "mates": "room_kitchen.d_west"},
                                        ],
                                    },
                                    {
                                        "preset": "room.kitchen@1",
                                        "id": "room_kitchen",
                                        "grid": {"u": 1, "v": 1},
                                        "doors": [
                                            {"id": "d_west", "wall": "west", "offset": 0,
                                             "role": "internal", "mates": "room_living.d_kit"},
                                        ],
                                    },
                                    {
                                        "preset": "room.office@1",
                                        "id": "room_study",
                                        "grid": {"u": 1, "v": 0},
                                        "doors": [],
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "id": "L1", "y_m": 3.2,
                        "units": [
                            {
                                "id": "upper",
                                "rooms": [
                                    {
                                        "preset": "room.bedroom@1",
                                        "id": "room_master",
                                        "grid": {"u": 0, "v": 0},
                                        "doors": [
                                            {"id": "d_bath", "wall": "east", "offset": 0,
                                             "role": "internal", "mates": "room_mbath.d_west"},
                                        ],
                                    },
                                    {
                                        "preset": "room.bathroom@1",
                                        "id": "room_mbath",
                                        "grid": {"u": 1, "v": 0},
                                        "doors": [
                                            {"id": "d_west", "wall": "west", "offset": 0,
                                             "role": "internal", "mates": "room_master.d_bath"},
                                        ],
                                    },
                                    {
                                        "preset": "room.bedroom@1",
                                        "id": "room_guest",
                                        "grid": {"u": 0, "v": 1},
                                        "doors": [],
                                    },
                                ],
                            },
                        ],
                    },
                ],
                "open_space": [
                    {
                        "id": "front_yard",
                        "kind": "yard",
                        "label": "Front Yard",
                        "rect_m": [-8, 12, 8, 22],
                        "gap_m": 3.0,
                        "links": ["house"],
                    },
                    {
                        "id": "back_yard",
                        "kind": "yard",
                        "label": "Back Yard",
                        "rect_m": [-10, -18, 10, -8],
                        "gap_m": 4.0,
                        "links": ["house"],
                    },
                ],
            },
            {
                "id": "bld_garage", "label": "Garage",
                "kind_id": "building.workshop",
                "pos_mm": [15000, 20000], "size_mm": [10000, 8000],
                "rooms": [
                    {"preset": "room.blank@1", "id": "room_garage", "origin_mm": [0, 0]},
                ],
            },
        ],
    },
    # ---- regional terrain composition: one symbol -> terrain -> city -> rooms ----
    "plate.valley_region@1": {
        "aliases": ["v", "w", "valley", "region", "world"],
        "default_id": "valley_world", "shell": "plate",
        "label": "River Valley Region", "scale": "regional",
        "dimensions_mm": [64_000_000, 48_000_000, 0],
        "terrain": {
            "recipe_id": "terrain.valley-river@1",
            "algorithm": "mapcog.terrain.sha256-fixed-q16/1",
            "biome": "temperate_forest",
            "state": "lush",
            "tile_span_mm": 8_000_000,
            "base_step_mm": 1_000_000,
            "lod_levels": 3,
            "base_elevation_mm": 500_000,
            "relief_mm": 600_000,
            "valley_depth_mm": 240_000,
            "river_drop_mm": 180_000,
            "river_segments": 16,
            "river_bed_width_mm": 120_000,
            "flood_half_width_mm": 800_000,
            "settlement_clearance_mm": 1_500_000,
        },
        "rules": [
            "rule.terrain.tile-seams-exact@1",
            "rule.hydrology.descending-river@1",
            "rule.settlement.flood-clearance@1",
            "rule.detail.city-to-room-focus@1",
        ],
        "includes": [
            {
                "preset": "plate.city_grid@1",
                "id": "city_core",
                "socket": "settlement_primary",
                "role": "focus_detail",
                "detail_building": "bld_teahouse",
                "detail_leaf": "room_tea",
            },
        ],
    },
}

ACTORS: dict[str, dict[str, Any]] = {
    "actor.person@1": {
        "aliases": ["p", "person"], "default_posture": "standing",
        "default_color": "azure", "default_size": "m",
        "postures": [
            "standing", "walking", "running", "leaning", "hunched", "striking",
            "sitting", "crouching", "kneeling", "lying", "falling",
        ],
        "height_mm_by_size": {"xs": 1350, "s": 1600, "m": 1740, "l": 1900, "xl": 2100},
        "color_hex_by_name": {
            "azure": "#4f8fe0", "vermilion": "#e0654f", "jade": "#5fbf8f",
            "amber": "#d9a441", "violet": "#8f6fe0", "slate": "#8fa0c0",
            "rose": "#e07a9f", "teal": "#3fb6b6",
        },
        "footprint_mm": [500, 500],
    },
}

CAMERAS: dict[str, dict[str, Any]] = {
    "camera.global@1": {
        "aliases": ["g", "global"], "default_id": "camera", "default_fov": 56,
        "default_pos_mm": [0, 4000], "facing": "north",
    },
    "camera.focus@1": {
        "aliases": ["f", "focus"], "default_id": "camera", "default_fov": 52,
        "angle": "front", "dist_m": 3.0,
    },
    "camera.rig@1": {
        "aliases": ["rg", "rig"], "default_id": "camera", "default_fov": 56,
        "default_pos_mm": [0, 3500], "facing": "north", "height_m": 1.6,
    },
}
