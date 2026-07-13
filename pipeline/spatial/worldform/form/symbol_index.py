"""Versioned, deterministic Dewey-style hierarchical registry view.

This is a *generated view* over pinned catalog truth (worldform families +
STRUCT_SHAPES + fixed parameter/relationship surfaces). It is not a second
mutable catalog: Dewey codes are **explicit, persistent, append-only**
assignments per semantic target (never derived from sorted ordinals).
Complete typed tokens resolve fail-closed. Caller-supplied family tables must
prove exact STRUCT_SHAPES ownership before the index claims coverage.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from types import MappingProxyType
from typing import Any, Mapping, Optional

from pipeline.spatial.native3d.vocab import STRUCT_SHAPES

SYMBOL_INDEX_SCHEMA = "mapcog.form.symbol-index/1"
SYMBOL_INDEX_VERSION = 1

# Dewey-style roots (stable codes). Leaf codes are explicit assignments below.
ROOT_DEFS: tuple[dict[str, str], ...] = (
    {
        "code": "1",
        "id": "scene",
        "label": "scene/domain",
        "family": "scene",
        "role": "domain_recipe_or_pcg",
    },
    {
        "code": "2",
        "id": "static",
        "label": "static/geometry",
        "family": "static",
        "role": "exact_or_prefab_geometry",
    },
    {
        "code": "3",
        "id": "actor",
        "label": "actor",
        "family": "actor",
        "role": "mannequin_state",
    },
    {
        "code": "4",
        "id": "camera",
        "label": "camera",
        "family": "camera",
        "role": "deterministic_camera",
    },
    {
        "code": "5",
        "id": "parameters",
        "label": "parameters",
        "family": "parameters",
        "role": "parameter_contract",
    },
    {
        "code": "6",
        "id": "relationships",
        "label": "relationships/process",
        "family": "relationships",
        "role": "relationship_or_process",
    },
)

_TRIGGER_BY_FAMILY: dict[str, str] = {
    "scene": "@",
    "static": "+",
    "actor": "&",
    "camera": "^",
}

# Documented Unicode alternatives (normalized to ASCII at parse time).
_UNICODE_TRIGGERS_BY_FAMILY: dict[str, tuple[str, ...]] = {
    "scene": ("\u2302", "\uff20", "\u25b3", "\u25b2"),  # ⌂＠△▲
    "static": ("\u25a3", "\uff0b", "\u25a0", "\u25a1"),  # ▣＋■□
    "actor": ("\u263a", "\uff06", "\u25cf", "\u25cb"),   # ☺＆●○
    "camera": ("\u25ce", "\uff3e", "\u25c9", "\u25c8"),  # ◎＾◉◈
}

_REQUIRED_CATALOG_FAMILIES: tuple[str, ...] = ("scene", "static", "actor", "camera")
_ONE_CHAR_ALIAS_RE = re.compile(r"^[a-z0-9]$")

# ---------------------------------------------------------------------------
# Explicit, append-only Dewey code assignments keyed by semantic_target.
# Released codes are permanent: never renumber when presets are inserted or
# reordered. New semantic targets must receive a fresh unused code before the
# index will build (fail closed).
#
# Source of truth is an *immutable* tuple of (target, code) pairs — not a
# module-level mutable dict. No private dict reference is retained that could
# rebind released pairs under a MappingProxyType view. Custom
# ``code_assignments`` must be a preserving superset of this released map.
# ---------------------------------------------------------------------------
_RELEASED_DEWEY_ASSIGNMENT_PAIRS: tuple[tuple[str, str], ...] = (
    # Roots
    ("root:scene", "1"),
    ("root:static", "2"),
    ("root:actor", "3"),
    ("root:camera", "4"),
    ("root:parameters", "5"),
    ("root:relationships", "6"),
    # Scene presets (frozen at first release; sorted-ordinal derivation banned)
    ("plate.apartment@1", "1.01"),
    ("plate.city_grid@1", "1.02"),
    ("plate.farmstead@1", "1.03"),
    ("plate.lantern_quarter@1", "1.04"),
    ("plate.suburb@1", "1.05"),
    ("plate.valley_region@1", "1.06"),
    ("room.apartment_living@1", "1.07"),
    ("room.bathroom@1", "1.08"),
    ("room.bedroom@1", "1.09"),
    ("room.blank@1", "1.10"),
    ("room.hallway@1", "1.11"),
    ("room.inn_lobby@1", "1.12"),
    ("room.kitchen@1", "1.13"),
    ("room.market@1", "1.14"),
    ("room.office@1", "1.15"),
    ("room.teahouse@1", "1.16"),
    # Twin-stream scenario kits (append-only; stable 1.17–1.23)
    ("room.hill_home@1", "1.17"),
    ("room.dojo_courtyard@1", "1.18"),
    ("room.dojo_practice@1", "1.19"),
    ("room.barbershop@1", "1.20"),
    ("room.grocery@1", "1.21"),
    ("room.drive_through@1", "1.22"),
    ("plate.twin_stream_town@1", "1.23"),
    # Diverse common phases (append-only)
    ("room.garage@1", "1.24"),
    ("room.parking_lot@1", "1.25"),
    ("room.warehouse@1", "1.26"),
    ("room.park@1", "1.27"),
    ("room.street@1", "1.28"),
    ("room.path_way@1", "1.29"),
    ("room.bridge@1", "1.30"),
    ("room.plaza@1", "1.31"),
    ("room.alley@1", "1.32"),
    ("room.classroom@1", "1.33"),
    ("room.restaurant@1", "1.34"),
    ("room.cafe@1", "1.35"),
    ("room.library@1", "1.36"),
    ("room.clinic@1", "1.37"),
    ("room.gym@1", "1.38"),
    ("room.workshop@1", "1.39"),
    ("room.loft@1", "1.40"),
    ("room.rooftop@1", "1.41"),
    ("room.mall@1", "1.42"),
    ("room.gas_station@1", "1.43"),
    ("room.shack@1", "1.44"),
    ("room.house_det@1", "1.45"),
    ("room.balcony@1", "1.46"),
    ("room.yard@1", "1.47"),
    # Static presets
    ("fixture.fridge@1", "2.01"),
    ("fixture.sink@1", "2.02"),
    ("fixture.stove@1", "2.03"),
    ("fixture.toilet@1", "2.04"),
    ("fixture.tub@1", "2.05"),
    ("furniture.bed@1", "2.06"),
    ("furniture.bench@1", "2.07"),
    ("furniture.cabinet@1", "2.08"),
    ("furniture.chair@1", "2.09"),
    ("furniture.counter@1", "2.10"),
    ("furniture.desk@1", "2.11"),
    ("furniture.screen@1", "2.12"),
    ("furniture.shelf@1", "2.13"),
    ("furniture.sofa@1", "2.14"),
    ("furniture.stool@1", "2.15"),
    ("furniture.table@1", "2.16"),
    ("path.road@1", "2.17"),
    ("path.surface@1", "2.18"),
    ("prop.crate@1", "2.19"),
    ("prop.lamp@1", "2.20"),
    ("prop.mat@1", "2.21"),
    ("prop.plant@1", "2.22"),
    ("prop.sign@1", "2.23"),
    ("prop.stall@1", "2.24"),
    ("prop.tea_set@1", "2.25"),
    ("prop.tree@1", "2.26"),
    ("solid.cone@1", "2.27"),
    ("solid.cylinder@1", "2.28"),
    ("solid.flat@1", "2.29"),
    ("solid.slab@1", "2.30"),
    ("solid.sphere@1", "2.31"),
    ("structure.alcove@1", "2.32"),
    ("structure.building@1", "2.33"),
    ("structure.building_shell@1", "2.34"),
    ("structure.pillar@1", "2.35"),
    ("structure.well@1", "2.36"),
    # v2 unique meshes (append-only)
    ("opening.door@1", "2.37"),
    ("structure.stairs@1", "2.38"),
    ("structure.fence@1", "2.39"),
    ("structure.railing@1", "2.40"),
    ("vegetation.bush@1", "2.41"),
    ("vehicle.car@1", "2.42"),
    ("vehicle.truck@1", "2.43"),
    ("structure.stage@1", "2.44"),
    ("structure.skyscraper@1", "2.45"),
    ("structure.house@1", "2.46"),
    ("solid.strip@1", "2.47"),
    ("vehicle.plane@1", "2.48"),
    # Actor / camera
    ("actor.person@1", "3.01"),
    ("camera.focus@1", "4.01"),
    ("camera.global@1", "4.02"),
    ("camera.rig@1", "4.03"),
    # Parameters (descriptive contracts — not executable wire tokens)
    ("param.dimensions", "5.01"),
    ("param.posture", "5.02"),
    ("param.placement", "5.03"),
    ("param.seed", "5.04"),
    # Relationships
    ("rel.interact", "6.01"),
    ("rel.portal", "6.02"),
    ("rel.road", "6.03"),
    ("rel.process_pcg", "6.04"),
    ("rel.enclose_from_relations", "6.05"),
    ("rel.level_stack", "6.06"),
    ("rel.opening_role", "6.07"),
    # STRUCT_SHAPES enum view (navigation / descriptive; not + wire tokens)
    ("struct_shape:box", "2.90"),
    ("struct_shape:low_box", "2.91"),
    ("struct_shape:cylinder", "2.92"),
    ("struct_shape:pillar", "2.93"),
    ("struct_shape:sphere", "2.94"),
    ("struct_shape:cone", "2.95"),
    ("struct_shape:slab", "2.96"),
    ("struct_shape:flat", "2.97"),
    ("struct_shape:mat", "2.98"),
    ("struct_shape:shelf", "2.99"),
    ("struct_shape:counter", "2.100"),
    ("struct_shape:alcove", "2.101"),
    ("struct_shape:lamp", "2.102"),
    ("struct_shape:chair", "2.103"),
    ("struct_shape:stool", "2.104"),
    ("struct_shape:table", "2.105"),
    ("struct_shape:desk", "2.106"),
    ("struct_shape:bench", "2.107"),
    ("struct_shape:bed", "2.108"),
    ("struct_shape:cabinet", "2.109"),
    ("struct_shape:sofa", "2.110"),
    ("struct_shape:crate", "2.111"),
    ("struct_shape:tree", "2.112"),
    ("struct_shape:plant", "2.113"),
    ("struct_shape:sign", "2.114"),
    ("struct_shape:stall", "2.115"),
    ("struct_shape:fridge", "2.116"),
    ("struct_shape:stove", "2.117"),
    ("struct_shape:sink", "2.118"),
    ("struct_shape:toilet", "2.119"),
    ("struct_shape:tub", "2.120"),
    ("struct_shape:well", "2.121"),
    ("struct_shape:road", "2.122"),
    ("struct_shape:path", "2.123"),
    ("struct_shape:building", "2.124"),
    ("struct_shape:building_shell", "2.125"),
    ("struct_shape:door", "2.126"),
    ("struct_shape:stairs", "2.127"),
    ("struct_shape:fence", "2.128"),
    ("struct_shape:railing", "2.129"),
    ("struct_shape:bush", "2.130"),
    ("struct_shape:car", "2.131"),
    ("struct_shape:truck", "2.132"),
    ("struct_shape:stage", "2.133"),
    ("struct_shape:skyscraper", "2.134"),
    ("struct_shape:house", "2.135"),
    ("struct_shape:strip", "2.136"),
    ("struct_shape:plane", "2.137"),
)


def _released_dewey_code_by_target() -> dict[str, str]:
    """Fresh mapping reconstructed from the immutable released pair table.

    Callers never receive a retained mutable module-level dict. Builds and
    preserving-superset checks always re-materialize from
    :data:`_RELEASED_DEWEY_ASSIGNMENT_PAIRS`.
    """
    return dict(_RELEASED_DEWEY_ASSIGNMENT_PAIRS)


# Immutable public view. Built from a throwaway dict so no mutable private
# dict reference remains aliased at module level (MappingProxyType alone is
# not enough if a mutable backing dict is retained).
DEWEY_CODE_BY_TARGET: Mapping[str, str] = MappingProxyType(
    _released_dewey_code_by_target()
)

# Honest geometry classes for STRUCT_SHAPES (not a 232-mesh taxonomy).
_PRIMITIVE_SOLIDS = frozenset({"box", "low_box", "cylinder", "sphere", "cone"})
_SURFACE_SOLIDS = frozenset({"slab", "flat", "mat", "path", "road", "strip"})
_NICHE_SOLIDS = frozenset({"alcove"})
_SHELL_SOLIDS = frozenset({"building", "building_shell", "house", "skyscraper"})
_COMPOUND_PREFABS = frozenset({
    "pillar", "lamp", "chair", "stool", "table", "desk", "bench", "bed",
    "cabinet", "shelf", "counter", "sofa", "crate", "tree", "plant", "sign",
    "stall", "fridge", "stove", "sink", "toilet", "tub", "well",
    "door", "stairs", "fence", "railing", "bush", "car", "truck", "stage",
    "plane",
})


def geometry_class_for_shape(shape: str) -> str:
    """Map a STRUCT_SHAPES token to a coarse geometry class."""
    s = str(shape or "").strip().lower()
    if s in _PRIMITIVE_SOLIDS:
        return "primitive_solid"
    if s in _SURFACE_SOLIDS:
        return "surface_slab"
    if s in _NICHE_SOLIDS:
        return "niche_box_fallback"
    if s in _SHELL_SOLIDS:
        return "building_shell_prefab"
    if s in _COMPOUND_PREFABS:
        return "compound_prefab"
    if s in STRUCT_SHAPES:
        return "struct_shape"
    return "unknown"


def _stable_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hashed_symbol_payload(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Exact fields covered by ``sha256`` (byte-for-byte recompute surface)."""
    return {
        "schema": doc["schema"],
        "version": doc["version"],
        "roots": copy.deepcopy(doc["roots"]),
        "struct_shapes": list(doc["struct_shapes"]),
        "entries": copy.deepcopy(doc["entries"]),
    }


def compute_symbol_sha256(doc: Mapping[str, Any]) -> str:
    """Recompute symbol-index sha256 from a document or lock fragment."""
    return _sha256_text(_stable_json(hashed_symbol_payload(doc)))


def _preset_operations(family: str, spec: Mapping[str, Any]) -> list[str]:
    if family == "scene":
        operations = ["domain", "geometry_recipe"]
        if str(spec.get("shell") or "room") == "plate":
            operations.append("relationship_edges")
        if spec.get("pcg") or spec.get("terrain") or spec.get("pcg_rules"):
            operations.append("seeded_pcg")
        if spec.get("relations") or (spec.get("meta") or {}).get("relations"):
            if "relationship_edges" not in operations:
                operations.append("relationship_edges")
        if spec.get("terrain"):
            operations.extend(["terrain", "hydrology", "state"])
        if spec.get("includes"):
            operations.append("module_composition")
        return operations
    return {
        "static": ["geometry"],
        "actor": ["mannequin", "state"],
        "camera": ["camera"],
        "parameters": ["parameter"],
        "relationships": ["relationship", "process"],
    }.get(family, ["registry"])


def _parameter_contract(family: str, spec: Mapping[str, Any]) -> dict[str, Any]:
    """Slots an author may bind for this registry surface."""
    if family == "scene":
        return {
            "slots": ["width_m", "depth_m", "height_m", "instance_id"],
            "units": "metres_input_mm_storage",
            "defaults_mm": list(spec.get("dimensions_mm") or []),
        }
    if family == "static":
        return {
            "slots": [
                "width_m", "depth_m", "height_m",
                "orientation", "location", "instance_id", "placement",
            ],
            "units": "metres_input_mm_storage",
            "defaults_mm": list(spec.get("size_mm") or []),
            "shape": str(spec.get("shape") or ""),
            "parameters": {
                "height": "size height_m / size_mm[2]",
                "width": "size width_m / size_mm[0]",
                "depth": "size depth_m / size_mm[1]",
                "orientation": "placement facing / rot",
                "location": "placement x,z or socket",
            },
            "note": (
                "Basic geometry (+strip,+box solids) and unique meshes share the "
                "same parameter slots; values quantize to 1 mm."
            ),
        }
    if family == "actor":
        return {
            "slots": ["posture", "color", "size", "instance_id", "placement"],
            "postures": sorted(spec.get("postures") or []),
            "colors": sorted((spec.get("color_hex_by_name") or {}).keys()),
            "sizes": sorted((spec.get("height_mm_by_size") or {}).keys()),
        }
    if family == "camera":
        return {
            "slots": ["placement", "target", "fov", "instance_id"],
            "default_id": str(spec.get("default_id") or ""),
        }
    if family == "parameters":
        return dict(spec.get("parameter_contract") or {"slots": list(spec.get("slots") or [])})
    if family == "relationships":
        return dict(spec.get("parameter_contract") or {"slots": list(spec.get("slots") or [])})
    return {"slots": []}


def _canonical_short_alias(aliases: list[str]) -> str:
    if not aliases:
        return ""
    return min(aliases, key=lambda value: (len(value), len(value.encode("utf-8")), value))


def _complete_token(family: str, aliases: list[str], *, fallback: str = "") -> str:
    trigger = _TRIGGER_BY_FAMILY.get(family)
    short = _canonical_short_alias(aliases) or fallback
    if trigger is None:
        return short
    return f"{trigger}{short}"


def _entry(
    *,
    code: str,
    root: str,
    family: str,
    complete_token: str,
    semantic_target: str,
    operations: list[str],
    geometry_class: str,
    parameter_contract: dict[str, Any],
    aliases: list[str],
    surface_status: str,
    label: str = "",
    shape: str = "",
) -> dict[str, Any]:
    return {
        "code": code,
        "root": root,
        "family": family,
        "complete_token": complete_token,
        "semantic_target": semantic_target,
        "operations": list(operations),
        "geometry_class": geometry_class,
        "parameter_contract": copy.deepcopy(parameter_contract),
        "aliases": list(aliases),
        "surface_status": surface_status,
        "label": label,
        "shape": shape,
    }


def _require_code(
    semantic_target: str,
    assignments: Mapping[str, str],
) -> str:
    code = assignments.get(semantic_target)
    if not code:
        raise RuntimeError(
            f"no explicit Dewey code assigned for semantic target "
            f"{semantic_target!r}; fail closed until assigned (append-only)"
        )
    return str(code)


def _param_and_relationship_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fixed, versioned parameter + relationship surfaces (not free-form).

    Parameter rows are *descriptive* contracts (embedded in @/+/&/^ forms).
    Relationship rows are *indirect* except ActForm ``~`` which is an
    executable act wire token — not a WorldForm geometry token.
    """
    params = [
        {
            "id": "param.dimensions",
            "aliases": ["dims"],
            "label": "dimensions",
            "slots": ["width_m", "depth_m", "height_m"],
            "parameter_contract": {
                "slots": ["width_m", "depth_m", "height_m"],
                "units": "metres",
                "quantize_mm": 1,
            },
            "operations": ["parameter"],
            "surface_status": "descriptive",
            # Not a standalone executable wire token; describes @/+ args.
            "complete_token": "param:dims",
        },
        {
            "id": "param.posture",
            "aliases": ["posture"],
            "label": "actor posture",
            "slots": ["posture"],
            "parameter_contract": {
                "slots": ["posture"],
                "examples": ["i", "n", "e", "w", "r", "c", "k", "y", "sitting", "standing"],
            },
            "operations": ["parameter", "state"],
            "surface_status": "descriptive",
            "complete_token": "param:posture",
        },
        {
            "id": "param.placement",
            "aliases": ["place"],
            "label": "placement",
            "slots": ["x_m", "z_m", "anchor", "side", "offset_m"],
            "parameter_contract": {
                "slots": ["point_xz", "anchor_side_offset"],
                "forms": ["x,z", "id[:n|s|e|w[:offset_m]]"],
            },
            "operations": ["parameter"],
            "surface_status": "descriptive",
            "complete_token": "param:place",
        },
        {
            "id": "param.seed",
            "aliases": ["seed"],
            "label": "form seed",
            "slots": ["seed"],
            "parameter_contract": {
                "slots": ["seed"],
                "range": "0..2^63-1",
                "header": "!mc1[:seed]",
            },
            "operations": ["parameter", "seeded_pcg"],
            "surface_status": "descriptive",
            "complete_token": "param:seed",
        },
    ]
    rels = [
        {
            "id": "rel.interact",
            "aliases": ["~"],
            "label": "act interact edge",
            "slots": ["type", "a", "b"],
            "parameter_contract": {
                "slots": ["edge_type", "actor_a", "actor_or_anchor_b"],
                "form": "~type:a:b",
            },
            "operations": ["relationship", "actform"],
            # ActForm wire token (timeline), not WorldForm @/+ geometry.
            "surface_status": "executable",
            "complete_token": "~",
        },
        {
            "id": "rel.portal",
            "aliases": ["portal"],
            "label": "portal relationship",
            "slots": ["from", "to", "door"],
            "parameter_contract": {
                "slots": ["from_node", "to_node", "door_meta"],
                "source": "plate_and_modular_building_presets",
            },
            "operations": ["relationship_edges", "portal"],
            "surface_status": "indirect",
            "complete_token": "rel:portal",
        },
        {
            "id": "rel.road",
            "aliases": ["road_edge"],
            "label": "road relationship",
            "slots": ["from", "to"],
            "parameter_contract": {
                "slots": ["from_node", "to_node"],
                "source": "plate_path_features",
            },
            "operations": ["relationship_edges", "road"],
            "surface_status": "indirect",
            "complete_token": "rel:road",
        },
        {
            "id": "rel.process_pcg",
            "aliases": ["pcg"],
            "label": "seeded process / PCG",
            "slots": ["seed", "pack"],
            "parameter_contract": {
                "slots": ["seed", "plate_preset"],
                "note": "process is selected by @ plate complete tokens, not free code",
            },
            "operations": ["seeded_pcg", "process"],
            "surface_status": "indirect",
            "complete_token": "rel:pcg",
        },
        {
            "id": "rel.enclose_from_relations",
            "aliases": ["enclose", "outer_wrap"],
            "label": "outer wall wrap from related rooms/levels",
            "slots": ["building", "levels", "rooms"],
            "parameter_contract": {
                "slots": ["building_id", "level_ids", "room_ids"],
                "note": (
                    "When rooms/levels share a building relation, compute the "
                    "outer hull per level and emit enclosing wall mesh; punch "
                    "entry/exit openings; keep internal portal mates open."
                ),
                "source": "modular_building_and_phase_meta.pcg_rules",
            },
            "operations": ["relationship_edges", "seeded_pcg", "geometry_recipe"],
            "surface_status": "indirect",
            "complete_token": "rel:enclose",
        },
        {
            "id": "rel.level_stack",
            "aliases": ["level_stack", "storey"],
            "label": "vertical level stacking relation",
            "slots": ["lower", "upper"],
            "parameter_contract": {
                "slots": ["lower_level_id", "upper_level_id", "y_m"],
                "source": "modular_building floors",
            },
            "operations": ["relationship_edges", "module_composition"],
            "surface_status": "indirect",
            "complete_token": "rel:level_stack",
        },
        {
            "id": "rel.opening_role",
            "aliases": ["opening_role", "entry_exit"],
            "label": "opening role (internal|entry|exit)",
            "slots": ["opening", "role", "wall"],
            "parameter_contract": {
                "slots": ["opening_id", "role", "wall_side"],
                "roles": ["internal", "entry", "exit", "loading", "building_entry"],
                "note": (
                    "Internal mates open to connected rooms; entry/exit punch "
                    "the outer enclose wrap."
                ),
            },
            "operations": ["relationship_edges", "portal"],
            "surface_status": "indirect",
            "complete_token": "rel:opening_role",
        },
    ]
    return params, rels


def validate_static_shape_ownership(
    static_table: Mapping[str, Mapping[str, Any]],
) -> None:
    """Require exact STRUCT_SHAPES ownership before claiming shape coverage.

    Every STRUCT_SHAPES member exactly once, no extras. At most one unique
    [a-z0-9] one-character alias per static (extended v2 meshes may omit
    one-char aliases once the 36 slots are exhausted).
    """
    if not isinstance(static_table, Mapping) or not static_table:
        raise ValueError(
            "static family is empty or malformed; cannot claim STRUCT_SHAPES coverage"
        )
    if len(STRUCT_SHAPES) < 36:
        raise RuntimeError(
            f"STRUCT_SHAPES unexpectedly short; got {len(STRUCT_SHAPES)}"
        )

    by_shape: dict[str, str] = {}
    one_chars: dict[str, str] = {}
    for preset_id, spec in static_table.items():
        if not isinstance(spec, Mapping):
            raise ValueError(f"static preset {preset_id!r} is malformed (not a mapping)")
        shape = str(spec.get("shape") or "").strip()
        if not shape:
            raise ValueError(f"static preset {preset_id!r} missing shape")
        if shape in by_shape:
            raise ValueError(
                f"duplicate STATIC shape owner for {shape!r}: "
                f"{by_shape[shape]!r} vs {preset_id!r}"
            )
        by_shape[shape] = str(preset_id)

        aliases = [str(a) for a in (spec.get("aliases") or [])]
        if not aliases:
            raise ValueError(f"static preset {preset_id!r} needs aliases")
        ones = [a for a in aliases if len(a) == 1]
        if len(ones) > 1:
            raise ValueError(
                f"static preset {preset_id!r} may have at most one "
                f"single-character alias; got {ones!r}"
            )
        if len(ones) == 1:
            ch = ones[0]
            if not _ONE_CHAR_ALIAS_RE.fullmatch(ch):
                raise ValueError(
                    f"static one-char alias must be [a-z0-9]; got {ch!r} for {preset_id!r}"
                )
            if ch in one_chars:
                raise ValueError(
                    f"static one-char alias collision {ch!r}: "
                    f"{one_chars[ch]!r} vs {preset_id!r}"
                )
            one_chars[ch] = str(preset_id)

    expected = set(STRUCT_SHAPES)
    got = set(by_shape)
    if got != expected:
        missing = sorted(expected - got)
        extra = sorted(got - expected)
        raise ValueError(
            "STATIC table does not own STRUCT_SHAPES exactly once; "
            f"missing={missing!r} extra={extra!r}"
        )
    if len(one_chars) > 36:
        raise ValueError(
            f"at most 36 unique one-char static aliases; got {len(one_chars)}"
        )


def validate_catalog_families(
    families: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> None:
    """Validate caller-supplied or live catalog families before indexing."""
    if not isinstance(families, Mapping) or not families:
        raise ValueError("families mapping is empty or malformed")
    for name in _REQUIRED_CATALOG_FAMILIES:
        if name not in families:
            raise ValueError(f"families missing required family {name!r}")
        table = families[name]
        if not isinstance(table, Mapping):
            raise ValueError(f"family {name!r} is malformed (not a mapping)")
        if not table:
            raise ValueError(f"family {name!r} is empty")
        for preset_id, spec in table.items():
            if not isinstance(spec, Mapping):
                raise ValueError(
                    f"family {name!r} preset {preset_id!r} is malformed"
                )
            aliases = spec.get("aliases")
            if not isinstance(aliases, (list, tuple)) or not aliases:
                raise ValueError(
                    f"family {name!r} preset {preset_id!r} needs non-empty aliases"
                )
    validate_static_shape_ownership(families["static"])


def _validate_assignment_table(assignments: Mapping[str, str]) -> None:
    if not assignments:
        raise RuntimeError("Dewey assignment table is empty")
    codes = list(assignments.values())
    if len(codes) != len(set(codes)):
        seen: dict[str, str] = {}
        for target, code in assignments.items():
            if code in seen:
                raise RuntimeError(
                    f"Dewey code collision {code!r}: {seen[code]!r} vs {target!r}"
                )
            seen[code] = target
        raise RuntimeError("Dewey code collision in assignment table")


def _resolve_code_assignments(
    code_assignments: Optional[Mapping[str, str]],
) -> dict[str, str]:
    """Return the Dewey table used for this build.

    Released codes are append-only and immutable. A caller-supplied table
    must be a **preserving superset** of :data:`DEWEY_CODE_BY_TARGET`:

    * every released target retains its released code (no rebind)
    * every released target remains present (no removal)
    * additions may only use codes not already claimed
    * internal collisions fail closed
    """
    # Always reconstruct from the immutable pair table — never from a retained
    # mutable dict, and not solely from the public MappingProxyType (which a
    # monkeypatch could rebind without changing released truth).
    released = _released_dewey_code_by_target()
    if code_assignments is None:
        _validate_assignment_table(released)
        return released

    custom = {str(k): str(v) for k, v in dict(code_assignments).items()}

    missing = sorted(t for t in released if t not in custom)
    if missing:
        preview = ", ".join(repr(t) for t in missing[:5])
        more = f" (+{len(missing) - 5} more)" if len(missing) > 5 else ""
        raise RuntimeError(
            f"released Dewey assignment(s) removed or omitted: {preview}{more}; "
            f"custom code_assignments must be a preserving superset"
        )

    for target, code in released.items():
        got = custom[target]
        if got != code:
            raise RuntimeError(
                f"released Dewey rebind forbidden for {target!r}: "
                f"released {code!r}, custom {got!r}"
            )

    released_codes = {code: target for target, code in released.items()}
    for target, code in custom.items():
        if target in released:
            continue
        owner = released_codes.get(code)
        if owner is not None:
            raise RuntimeError(
                f"Dewey code collision: new target {target!r} claims released "
                f"code {code!r} (owned by {owner!r})"
            )

    _validate_assignment_table(custom)
    return custom


def build_symbol_index(
    families: Optional[Mapping[str, Mapping[str, Mapping[str, Any]]]] = None,
    *,
    code_assignments: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """Build the full symbol-index document from pinned family tables.

    If ``families`` is omitted, import the live worldform catalog tables.
    Caller-supplied families are validated for exact STATIC shape ownership
    and required family shape before any complete-looking index is emitted.

    Dewey codes come only from ``code_assignments`` (default:
    :data:`DEWEY_CODE_BY_TARGET`) — never from sorted ordinals. Custom
    assignment tables must preserve every released target/code pair.
    """
    caller_supplied = families is not None
    if families is None:
        from pipeline.spatial.worldform.worldform_catalog import ACTORS, CAMERAS, SCENES, STATICS

        families = {
            "scene": SCENES,
            "static": STATICS,
            "actor": ACTORS,
            "camera": CAMERAS,
        }

    try:
        validate_catalog_families(families)
    except ValueError as exc:
        # Caller-supplied malformed input is ValueError; live catalog
        # integrity failures are RuntimeError so import-time issues are loud.
        if caller_supplied:
            raise
        raise RuntimeError(f"live catalog failed symbol-index validation: {exc}") from exc

    assignments = _resolve_code_assignments(code_assignments)

    roots = [copy.deepcopy(row) for row in ROOT_DEFS]
    entries: list[dict[str, Any]] = []

    # Root entries (navigation — not executable wire tokens)
    for root in roots:
        target = f"root:{root['id']}"
        entries.append(
            _entry(
                code=_require_code(target, assignments),
                root=root["id"],
                family=root["family"],
                complete_token=f"root:{root['id']}",
                semantic_target=target,
                operations=[root["role"]],
                geometry_class="root",
                parameter_contract={"slots": []},
                aliases=[root["id"]],
                surface_status="navigation",
                label=root["label"],
            )
        )

    # Catalog families 1–4 (executable wire tokens @ + & ^)
    for root in roots:
        family = root["family"]
        if family not in ("scene", "static", "actor", "camera"):
            continue
        table = families.get(family) or {}
        # Deterministic entry order only; codes are explicit per target.
        for preset_id in sorted(table):
            spec = table[preset_id]
            aliases = [str(a) for a in (spec.get("aliases") or [])]
            shape = str(spec.get("shape") or "")
            geom = geometry_class_for_shape(shape) if family == "static" else (
                "domain_recipe" if family == "scene" else (
                    "mannequin" if family == "actor" else "camera"
                )
            )
            code = _require_code(str(preset_id), assignments)
            entries.append(
                _entry(
                    code=code,
                    root=root["id"],
                    family=family,
                    complete_token=_complete_token(family, aliases),
                    semantic_target=str(preset_id),
                    operations=_preset_operations(family, spec),
                    geometry_class=geom,
                    parameter_contract=_parameter_contract(family, spec),
                    aliases=aliases,
                    surface_status="executable",
                    label=str(spec.get("label") or preset_id),
                    shape=shape,
                )
            )

    # Parameters (5) and relationships (6)
    params, rels = _param_and_relationship_rows()
    for row in params:
        aliases = list(row["aliases"])
        target = str(row["id"])
        entries.append(
            _entry(
                code=_require_code(target, assignments),
                root="parameters",
                family="parameters",
                complete_token=str(row["complete_token"]),
                semantic_target=target,
                operations=list(row.get("operations") or ["parameter"]),
                geometry_class="parameter",
                parameter_contract=_parameter_contract("parameters", row),
                aliases=aliases,
                surface_status=str(row["surface_status"]),
                label=str(row.get("label") or row["id"]),
            )
        )
    for row in rels:
        aliases = list(row["aliases"])
        target = str(row["id"])
        entries.append(
            _entry(
                code=_require_code(target, assignments),
                root="relationships",
                family="relationships",
                complete_token=str(row["complete_token"]),
                semantic_target=target,
                operations=list(row.get("operations") or ["relationship"]),
                geometry_class="relationship",
                parameter_contract=_parameter_contract("relationships", row),
                aliases=aliases,
                surface_status=str(row["surface_status"]),
                label=str(row.get("label") or row["id"]),
            )
        )

    # STRUCT_SHAPES coverage index (descriptive enum view — not + wire tokens)
    for shape in STRUCT_SHAPES:
        target = f"struct_shape:{shape}"
        entries.append(
            _entry(
                code=_require_code(target, assignments),
                root="static",
                family="static",
                complete_token=f"shape:{shape}",
                semantic_target=target,
                operations=["geometry_enum"],
                geometry_class=geometry_class_for_shape(shape),
                parameter_contract={
                    "slots": ["w", "d", "h"],
                    "units": "world_metres_at_render",
                    "note": "renderer mesh enum; targetable via STATICS shape field",
                },
                aliases=[shape],
                surface_status="descriptive",
                label=shape,
                shape=shape,
            )
        )

    # Fail-closed uniqueness
    codes = [e["code"] for e in entries]
    tokens = [e["complete_token"] for e in entries]
    if len(codes) != len(set(codes)):
        raise RuntimeError("symbol index code collision")
    if len(tokens) != len(set(tokens)):
        raise RuntimeError("symbol index complete_token collision")

    # Every catalog preset must appear (assignments without live targets are
    # allowed as reserved history; live targets without assignments fail above).
    for family in _REQUIRED_CATALOG_FAMILIES:
        for preset_id in families[family]:
            if not any(e["semantic_target"] == preset_id for e in entries):
                raise RuntimeError(f"missing symbol entry for preset {preset_id!r}")

    doc = {
        "schema": SYMBOL_INDEX_SCHEMA,
        "version": SYMBOL_INDEX_VERSION,
        "roots": roots,
        "struct_shapes": list(STRUCT_SHAPES),
        "struct_shape_count": len(STRUCT_SHAPES),
        "coverage_note": (
            "Enum-shape coverage is the STRUCT_SHAPES renderer mesh enum "
            f"({len(STRUCT_SHAPES)} shapes) with one STATICS targetable preset each. "
            "This is not 232 bespoke taxonomy meshes."
        ),
        "entries": entries,
    }
    doc["sha256"] = compute_symbol_sha256(doc)
    return doc


def symbol_index_hash(
    families: Optional[Mapping[str, Mapping[str, Mapping[str, Any]]]] = None,
    *,
    code_assignments: Optional[Mapping[str, str]] = None,
) -> str:
    return str(build_symbol_index(families, code_assignments=code_assignments)["sha256"])


def resolve_code(
    code: str,
    index: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Resolve a Dewey code fail-closed."""
    doc = index if index is not None else build_symbol_index()
    key = str(code or "").strip()
    for entry in doc.get("entries") or []:
        if entry.get("code") == key:
            return copy.deepcopy(entry)
    raise KeyError(f"unknown symbol code {code!r}")


def resolve_token(
    token: str,
    index: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Resolve a complete typed token fail-closed."""
    doc = index if index is not None else build_symbol_index()
    key = str(token or "").strip()
    for entry in doc.get("entries") or []:
        if entry.get("complete_token") == key:
            return copy.deepcopy(entry)
    raise KeyError(f"unknown symbol token {token!r}")


def primer_summary(index: Optional[Mapping[str, Any]] = None) -> str:
    """Concise primer block (bounded; not the full entry list)."""
    doc = index if index is not None else build_symbol_index()
    roots = ", ".join(
        f"{r['code']}={r['label']}" for r in (doc.get("roots") or [])
    )
    n_entries = len(doc.get("entries") or [])
    n_shapes = int(doc.get("struct_shape_count") or 0)
    n_exec = sum(
        1 for e in (doc.get("entries") or [])
        if e.get("surface_status") == "executable"
    )
    return (
        f"Symbol index ({doc.get('schema')}) v{doc.get('version')}: "
        f"{n_entries} entries ({n_exec} executable wire tokens); roots {roots}; "
        f"STRUCT_SHAPES={n_shapes} (not 232 bespoke taxonomy meshes); "
        f"sha256:{doc.get('sha256')}"
    )


__all__ = [
    "SYMBOL_INDEX_SCHEMA",
    "SYMBOL_INDEX_VERSION",
    "ROOT_DEFS",
    "DEWEY_CODE_BY_TARGET",
    "geometry_class_for_shape",
    "validate_static_shape_ownership",
    "validate_catalog_families",
    "hashed_symbol_payload",
    "compute_symbol_sha256",
    "build_symbol_index",
    "symbol_index_hash",
    "resolve_code",
    "resolve_token",
    "primer_summary",
]
