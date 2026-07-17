"""Compact, deterministic MapCog WorldForm compiler.

WorldForm is the narrow mechanical boundary after semantic interpretation:

    rich prompt + catalog -> LLM emits !mc1 -> parser -> canonical plan
                          -> pinned presets -> t2pv/1 world construct

The compact text is a replaceable wire representation.  The canonical typed
plan is the meaning.  Compilation performs no I/O, model calls, clock reads, or
ambient randomness; packaging/rendering is a separate helper at the bottom of
this module.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import platform
import re
import shutil
import tempfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping, Optional


MAGIC = "!mc1"
ACT_MAGIC = "!ma1"
# Accepted act headers: !ma1, !a1, !a  (micro prefers !a)
_ACT_HEADERS = ("!ma1", "!a1", "!a")
PLAN_SCHEMA = "mapcog.worldform.plan/1"
ACT_PLAN_SCHEMA = "mapcog.worldform.actplan/1"
CATALOG_SCHEMA = "mapcog.worldform.catalog/1"
LOCK_SCHEMA = "mapcog.worldform.catalog-lock/1"
COMPILER_VERSION = "mapcog.worldform.compiler/14"
TARGET_SCHEMA = "t2pv/1"

_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
# Letter-leading aliases, or a lone ASCII digit (digit-leading multi-char names rejected).
_ALIAS_RE = re.compile(r"^(?:[a-z][a-z0-9_.-]*|[0-9])$")
_HEADER_RE = re.compile(r"^!mc1(?::([0-9]+))?$")
_METRES_RE = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]{1,3})?$")
_SIDES = {"", "c", "n", "s", "e", "w"}
_MAX_I64 = 2**63 - 1
_MIN_I64 = -(2**63)
class WorldFormError(ValueError):
    """Stable fail-closed diagnostic for one compact source error."""

    def __init__(self, code: str, message: str, *, statement: Optional[str] = None):
        self.code = code
        self.message = message
        self.statement = statement
        suffix = f"; statement={statement!r}" if statement is not None else ""
        super().__init__(f"{code}: {message}{suffix}")


@dataclass(frozen=True)
class Placement:
    kind: str
    x_mm: Optional[int] = None
    z_mm: Optional[int] = None
    ref: Optional[str] = None
    side: str = ""
    offset_mm: Optional[int] = None

    def to_dict(self) -> dict[str, Any]:
        if self.kind == "point":
            return {"kind": "point", "x_mm": self.x_mm, "z_mm": self.z_mm}
        out: dict[str, Any] = {"kind": "anchor", "ref": self.ref}
        if self.side:
            out["side"] = self.side
        if self.offset_mm is not None:
            out["offset_mm"] = self.offset_mm
        return out


@dataclass(frozen=True)
class Invocation:
    family: str
    preset_id: str
    instance_id: str
    params: tuple[tuple[str, Any], ...]
    placement: Optional[Placement] = None
    target: Optional[str] = None

    def param_dict(self) -> dict[str, Any]:
        return dict(self.params)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "family": self.family,
            "preset_id": self.preset_id,
            "id": self.instance_id,
            "params": self.param_dict(),
        }
        if self.placement is not None:
            out["placement"] = self.placement.to_dict()
        if self.target is not None:
            out["target"] = self.target
        return out


@dataclass(frozen=True)
class WorldPlan:
    seed: int
    catalog_hash: str
    root: Invocation
    statics: tuple[Invocation, ...]
    actors: tuple[Invocation, ...]
    camera: Optional[Invocation]
    schema: str = PLAN_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "seed": self.seed,
            "catalog": {
                "id": CATALOG_SCHEMA,
                "sha256": self.catalog_hash,
            },
            "root": self.root.to_dict(),
            "statics": [item.to_dict() for item in self.statics],
            "actors": [item.to_dict() for item in self.actors],
        }
        if self.camera is not None:
            out["camera"] = self.camera.to_dict()
        return out


# Catalog records are data, not executable callbacks.  Content digest pins every
# default and composite expansion (dense kits live in worldform_catalog).
from .worldform_catalog import (
    ACTORS as _ACTORS,
    CAMERAS as _CAMERAS,
    SCENES as _SCENES,
    STATICS as _STATICS,
)

_FAMILIES: dict[str, dict[str, dict[str, Any]]] = {
    "scene": _SCENES,
    "static": _STATICS,
    "actor": _ACTORS,
    "camera": _CAMERAS,
}

_TRIGGER_CONTRACT: dict[str, dict[str, str]] = {
    "@": {"family": "scene", "role": "domain_recipe_or_pcg"},
    "+": {"family": "static", "role": "exact_or_prefab_geometry"},
    "&": {"family": "actor", "role": "mannequin_state"},
    "^": {"family": "camera", "role": "deterministic_camera"},
    # Unicode / fullwidth aliases (normalized to ASCII before parse)
    "⌂": {"family": "scene", "role": "domain_recipe_or_pcg", "ascii": "@"},
    "＠": {"family": "scene", "role": "domain_recipe_or_pcg", "ascii": "@"},
    "▣": {"family": "static", "role": "exact_or_prefab_geometry", "ascii": "+"},
    "＋": {"family": "static", "role": "exact_or_prefab_geometry", "ascii": "+"},
    "☺": {"family": "actor", "role": "mannequin_state", "ascii": "&"},
    "＆": {"family": "actor", "role": "mannequin_state", "ascii": "&"},
    "◎": {"family": "camera", "role": "deterministic_camera", "ascii": "^"},
    "＾": {"family": "camera", "role": "deterministic_camera", "ascii": "^"},
}


def _preset_operations(family: str, spec: Mapping[str, Any]) -> list[str]:
    """Describe the pinned machine operations reached by a registry token."""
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
    }[family]


def _stable_json(value: Any, *, pretty: bool = False) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        indent=2 if pretty else None,
        separators=None if pretty else (",", ":"),
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _catalog_payload() -> dict[str, Any]:
    families: dict[str, list[dict[str, Any]]] = {}
    for family in sorted(_FAMILIES):
        rows = []
        for preset_id in sorted(_FAMILIES[family]):
            row = copy.deepcopy(_FAMILIES[family][preset_id])
            row = {
                "id": preset_id,
                "operations": _preset_operations(family, row),
                **row,
            }
            rows.append(row)
        families[family] = rows
    return {
        "schema": CATALOG_SCHEMA,
        "units": "millimetres",
        "axis": "+x=east,+y=up,+z=south",
        "quantization_mm": 1,
        "target": TARGET_SCHEMA,
        "trigger_contract": copy.deepcopy(_TRIGGER_CONTRACT),
        "families": families,
    }


def _validate_catalog(payload: Mapping[str, Any]) -> None:
    owners: dict[tuple[str, str], str] = {}
    static_one_char: dict[str, str] = {}
    for family, rows in (payload.get("families") or {}).items():
        for row in rows:
            preset_id = str(row.get("id") or "")
            one_chars = [
                str(alias).casefold().strip()
                for alias in (row.get("aliases") or [])
                if len(str(alias).casefold().strip()) == 1
            ]
            if family == "static":
                # Legacy shapes keep exactly one [a-z0-9] alias. Extended v2
                # meshes may omit one-char aliases (alphabet exhausted at 36).
                if len(one_chars) > 1:
                    raise RuntimeError(
                        f"static preset {preset_id} may have at most one "
                        f"single-character alias; got {one_chars!r}"
                    )
                if len(one_chars) == 1:
                    ch = one_chars[0]
                    if not re.fullmatch(r"[a-z0-9]", ch):
                        raise RuntimeError(
                            f"static one-char alias must be lowercase ASCII letter "
                            f"or digit; got {ch!r} for {preset_id}"
                        )
                    other = static_one_char.get(ch)
                    if other is not None and other != preset_id:
                        raise RuntimeError(
                            f"static one-char alias collision {ch!r}: {other} vs {preset_id}"
                        )
                    static_one_char[ch] = preset_id
                aliases_all = [
                    str(a).casefold().strip() for a in (row.get("aliases") or [])
                ]
                if not aliases_all:
                    raise RuntimeError(f"static preset {preset_id} needs aliases")
            for alias in row.get("aliases") or []:
                normalized = str(alias).casefold().strip()
                if not _ALIAS_RE.fullmatch(normalized):
                    raise RuntimeError(f"invalid catalog alias {alias!r} for {preset_id}")
                key = (str(family), normalized)
                other = owners.get(key)
                if other is not None and other != preset_id:
                    raise RuntimeError(
                        f"catalog alias collision in {family} {normalized!r}: {other} vs {preset_id}"
                    )
                owners[key] = preset_id


_INITIAL_CATALOG = _catalog_payload()
_validate_catalog(_INITIAL_CATALOG)
_CATALOG_SNAPSHOT_JSON = _stable_json(_INITIAL_CATALOG)
_CATALOG_HASH = _sha256_text(_CATALOG_SNAPSHOT_JSON)
del _INITIAL_CATALOG


def _assert_catalog_integrity() -> None:
    """Fail closed if process-local code mutates the pinned preset tables."""
    current = _catalog_payload()
    try:
        _validate_catalog(current)
    except RuntimeError as exc:
        raise WorldFormError(
            "MCG-E-CATALOG-002", "compiler catalog is no longer valid"
        ) from exc
    if (_sha256_text(_CATALOG_SNAPSHOT_JSON) != _CATALOG_HASH
            or _stable_json(current) != _CATALOG_SNAPSHOT_JSON):
        raise WorldFormError(
            "MCG-E-CATALOG-002", "compiler catalog changed after its digest was pinned"
        )


def catalog_lock() -> dict[str, Any]:
    """Return the immutable registry snapshot identity and public aliases."""
    _assert_catalog_integrity()
    rows: list[dict[str, Any]] = []
    for family in sorted(_FAMILIES):
        for preset_id in sorted(_FAMILIES[family]):
            spec = _FAMILIES[family][preset_id]
            rows.append({
                "family": family,
                "id": preset_id,
                "aliases": list(spec["aliases"]),
                "operations": _preset_operations(family, spec),
                "version": preset_id.rsplit("@", 1)[-1],
            })
    from .form import symbol_index as _symbol_index

    # Full hashed symbol payload (aliases + struct_shapes + entries) so a
    # standalone consumer can recompute sha256 byte-for-byte from lock data.
    symbol_doc = _symbol_index.build_symbol_index(_FAMILIES)
    hashed = _symbol_index.hashed_symbol_payload(symbol_doc)
    return {
        "schema": LOCK_SCHEMA,
        "catalog_id": CATALOG_SCHEMA,
        "catalog_sha256": _CATALOG_HASH,
        "compiler": COMPILER_VERSION,
        "target": TARGET_SCHEMA,
        "units": "millimetres",
        "axis": "+x=east,+y=up,+z=south",
        "quantization_mm": 1,
        "trigger_contract": copy.deepcopy(_TRIGGER_CONTRACT),
        "presets": rows,
        "catalog": copy.deepcopy(_catalog_payload()),
        "symbol_index": {
            **hashed,
            "sha256": symbol_doc["sha256"],
            "struct_shape_count": symbol_doc["struct_shape_count"],
            "coverage_note": symbol_doc["coverage_note"],
        },
    }


def _alias_index(family: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for preset_id, spec in _FAMILIES[family].items():
        for alias in spec["aliases"]:
            out[str(alias)] = preset_id
    return out


def _canonical_alias(family: str, preset_id: str) -> str:
    aliases = [str(value) for value in _FAMILIES[family][preset_id]["aliases"]]
    # Canonical compact output serves the governing character-count objective;
    # catalog display order must never silently select a longer spelling.
    return min(aliases, key=lambda value: (len(value), len(value.encode("utf-8")), value))


def _default_instance_id_stem(family: str, preset_id: str) -> str:
    """Letter-leading alias stem for default instance ids.

    Prefer the first letter-leading alias in declaration order so appending a
    shorter canonical render alias (including lone digits) does not rename
    historical default instance ids. Digit aliases are never used as id stems.
    """
    for raw in _FAMILIES[family][preset_id]["aliases"]:
        alias = str(raw)
        if alias and alias[0].isalpha():
            candidate = f"{alias}_0"
            if _ID_RE.fullmatch(candidate):
                return alias
    stem = re.sub(r"[^a-z0-9]+", "_", preset_id.split("@", 1)[0].casefold()).strip("_")
    if not stem or not stem[0].isalpha():
        stem = f"item_{stem}" if stem else "item"
    return stem


def _resolve_alias(family: str, alias: str, statement: str) -> str:
    aliases = _alias_index(family)
    preset_id = aliases.get(alias)
    if preset_id is None:
        known = ", ".join(sorted(aliases))
        raise WorldFormError(
            "MCG-E-ALIAS-001",
            f"unknown {family} alias {alias!r}; expected one of: {known}",
            statement=statement,
        )
    return preset_id


def _clean_source(source: str) -> str:
    text = source or ""
    if text.startswith("\ufeff"):
        text = text[1:]
    # Unicode / fullwidth family sigils → ASCII @+&^ before scan/parse.
    from .form.unicode_sigils import normalize_unicode_sigils
    text = normalize_unicode_sigils(text)
    lines: list[str] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # Whole-line comments keep hexadecimal color arguments unambiguous.
        lines.append(raw)
    return "\n".join(lines)


def _scan(source: str) -> tuple[str, list[str]]:
    """Scan header + sigil statements while allowing spaces inside tuples."""
    text = _clean_source(source)
    match = re.match(r"^\s*(!mc1(?::[0-9]+)?)(?=\s|$)", text)
    if not match:
        raise WorldFormError("MCG-E-MAGIC-001", f"source must begin with {MAGIC}")
    header = match.group(1)
    index = match.end()
    statements: list[str] = []
    length = len(text)
    while True:
        while index < length and text[index].isspace():
            index += 1
        if index >= length:
            break
        if text[index] not in "@+&^":
            rest = text[index:].strip()
            raise WorldFormError(
                "MCG-E-TOKEN-001",
                "unexpected text; every statement must begin with @, +, &, or ^",
                statement=rest,
            )
        start = index
        depth = 0
        index += 1
        while index < length:
            char = text[index]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth < 0:
                    raise WorldFormError(
                        "MCG-E-SYNTAX-001", "unmatched closing parenthesis",
                        statement=text[start:index + 1],
                    )
            elif char.isspace() and depth == 0:
                look = index
                while look < length and text[look].isspace():
                    look += 1
                if look >= length or text[look] in "@+&^":
                    break
                previous = text[index - 1] if index > start else ""
                following = text[look]
                if previous in ",:@>" or following in ",:@>":
                    index = look
                    continue
                raise WorldFormError(
                    "MCG-E-WHITESPACE-001",
                    "whitespace may only separate records or appear inside a tuple",
                    statement=text[start:look].strip(),
                )
            index += 1
        if depth != 0:
            raise WorldFormError(
                "MCG-E-SYNTAX-002", "unclosed parameter tuple",
                statement=text[start:index].strip(),
            )
        statement = re.sub(r"\s+", "", text[start:index].strip())
        if not statement:
            raise WorldFormError("MCG-E-TOKEN-002", "empty statement")
        statements.append(statement)
    return header, statements


def is_worldform(source: str) -> bool:
    """True only when the first non-comment token is an exact !mc1 header."""
    text = _clean_source(source)
    return bool(re.match(r"^\s*!mc1(?::[0-9]+)?(?=\s|$)", text))


def is_worldform_candidate(source: str) -> bool:
    """True when input claims the reserved MapCog compact-language prefix.

    Candidate detection is broader than version acceptance so malformed or
    future ``!mc`` programs never fall through to an interpretive LLM.
    """
    return _clean_source(source).lstrip().startswith("!mc")


def _split_args(statement: str) -> tuple[str, list[str]]:
    if "(" not in statement:
        if ")" in statement:
            raise WorldFormError("MCG-E-SYNTAX-003", "unexpected )", statement=statement)
        return statement, []
    if not statement.endswith(")"):
        raise WorldFormError(
            "MCG-E-SYNTAX-004", "parameter tuple must end the statement",
            statement=statement,
        )
    base, body = statement.split("(", 1)
    body = body[:-1]
    if "(" in body or ")" in body:
        raise WorldFormError(
            "MCG-E-SYNTAX-005", "nested parameter tuples are not supported",
            statement=statement,
        )
    args = body.split(",") if body else []
    if any(arg == "" for arg in args):
        raise WorldFormError(
            "MCG-E-ARG-001", "empty positional parameter",
            statement=statement,
        )
    return base, args


def _split_alias_id(value: str, statement: str) -> tuple[str, Optional[str]]:
    parts = value.split(":")
    if len(parts) > 2 or not parts[0]:
        raise WorldFormError(
            "MCG-E-SYNTAX-006", "expected alias or alias:id",
            statement=statement,
        )
    alias = parts[0]
    if not _ALIAS_RE.fullmatch(alias):
        raise WorldFormError("MCG-E-ALIAS-002", f"invalid alias {alias!r}", statement=statement)
    instance_id = parts[1] if len(parts) == 2 else None
    if instance_id is not None and not _ID_RE.fullmatch(instance_id):
        raise WorldFormError(
            "MCG-E-ID-001", f"invalid id {instance_id!r}; use lowercase ASCII ids",
            statement=statement,
        )
    return alias, instance_id


def _meters_to_mm(value: str, *, positive: bool = False, statement: str) -> int:
    if len(value) > 24:
        raise WorldFormError(
            "MCG-E-NUMBER-005", "metres exceed the signed 64-bit millimetre range",
            statement=statement,
        )
    if not _METRES_RE.fullmatch(value):
        raise WorldFormError(
            "MCG-E-NUMBER-001",
            f"metres must be plain ASCII decimal with at most 3 fractional digits: {value!r}",
            statement=statement,
        )
    try:
        decimal = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise WorldFormError(
            "MCG-E-NUMBER-001", f"invalid decimal metres {value!r}",
            statement=statement,
        ) from exc
    if not decimal.is_finite():
        raise WorldFormError("MCG-E-NUMBER-002", "number must be finite", statement=statement)
    sign, digits, exponent = decimal.as_tuple()
    coefficient = 0
    for digit in digits:
        coefficient = coefficient * 10 + int(digit)
    power = int(exponent) + 3
    if power >= 0:
        magnitude = coefficient * (10 ** power)
    else:
        divisor = 10 ** (-power)
        if coefficient % divisor:
            raise WorldFormError(
                "MCG-E-NUMBER-003", "coordinates quantize to exactly 1 mm",
                statement=statement,
            )
        magnitude = coefficient // divisor
    out = -magnitude if sign else magnitude
    if decimal.is_signed() and out == 0:
        out = 0
    if positive and out <= 0:
        raise WorldFormError("MCG-E-NUMBER-004", "dimension must be positive", statement=statement)
    if not _MIN_I64 <= out <= _MAX_I64:
        raise WorldFormError(
            "MCG-E-NUMBER-005", "metres exceed the signed 64-bit millimetre range",
            statement=statement,
        )
    return out


def _dimensions(args: list[str], defaults: Iterable[int], statement: str) -> tuple[int, int, int]:
    default_values = tuple(int(value) for value in defaults)
    if len(args) > 3:
        raise WorldFormError(
            "MCG-E-ARG-002", "dimensions accept at most width,depth,height",
            statement=statement,
        )
    values = list(default_values)
    for index, raw in enumerate(args):
        values[index] = _meters_to_mm(raw, positive=True, statement=statement)
    return values[0], values[1], values[2]


def _parse_placement(raw: str, statement: str) -> Placement:
    if not raw:
        raise WorldFormError("MCG-E-PLACE-001", "placement is required", statement=statement)
    if "," in raw:
        coords = raw.split(",")
        if len(coords) != 2:
            raise WorldFormError(
                "MCG-E-PLACE-002", "point placement is x,z",
                statement=statement,
            )
        return Placement(
            kind="point",
            x_mm=_meters_to_mm(coords[0], statement=statement),
            z_mm=_meters_to_mm(coords[1], statement=statement),
        )
    parts = raw.split(":")
    if len(parts) > 3 or not parts[0] or not _ID_RE.fullmatch(parts[0]):
        raise WorldFormError(
            "MCG-E-PLACE-003", "anchor is id[:n|s|e|w[:offset_m]]",
            statement=statement,
        )
    side = parts[1] if len(parts) >= 2 else ""
    if side not in _SIDES:
        raise WorldFormError(
            "MCG-E-PLACE-004", f"unknown anchor side {side!r}",
            statement=statement,
        )
    offset = None
    if len(parts) == 3:
        if not side or side == "c":
            raise WorldFormError(
                "MCG-E-PLACE-005", "offset requires n, s, e, or w",
                statement=statement,
            )
        offset = _meters_to_mm(parts[2], positive=True, statement=statement)
    return Placement(kind="anchor", ref=parts[0], side=side, offset_mm=offset)


def _params(**values: Any) -> tuple[tuple[str, Any], ...]:
    return tuple(sorted(values.items()))


def _parse_scene(statement: str) -> Invocation:
    base, args = _split_args(statement)
    alias, instance_id = _split_alias_id(base[1:], statement)
    preset_id = _resolve_alias("scene", alias, statement)
    spec = _SCENES[preset_id]
    width, depth, height = _dimensions(args, spec["dimensions_mm"], statement)
    return Invocation(
        family="scene", preset_id=preset_id,
        instance_id=instance_id or str(spec["default_id"]),
        params=_params(width_mm=width, depth_mm=depth, height_mm=height),
    )


def _parse_static(statement: str, index: int) -> Invocation:
    base, args = _split_args(statement)
    body = base[1:]
    if body.count("@") != 1:
        raise WorldFormError(
            "MCG-E-PLACE-006", "static syntax is +alias[:id]@placement",
            statement=statement,
        )
    left, place = body.split("@", 1)
    alias, instance_id = _split_alias_id(left, statement)
    preset_id = _resolve_alias("static", alias, statement)
    spec = _STATICS[preset_id]
    width, depth, height = _dimensions(args, spec["size_mm"], statement)
    if instance_id is None:
        stem = _default_instance_id_stem("static", preset_id)
        instance_id = f"{stem}_{index}"
        if not _ID_RE.fullmatch(instance_id):
            raise WorldFormError(
                "MCG-E-ID-001",
                f"invalid default id {instance_id!r}; use lowercase ASCII ids",
                statement=statement,
            )
    return Invocation(
        family="static", preset_id=preset_id,
        instance_id=instance_id,
        params=_params(width_mm=width, depth_mm=depth, height_mm=height),
        placement=_parse_placement(place, statement),
    )


def _parse_actor(statement: str, index: int) -> Invocation:
    base, args = _split_args(statement)
    body = base[1:]
    if body.count("@") != 1:
        raise WorldFormError(
            "MCG-E-PLACE-007", "actor syntax is &alias[:id]@placement or &id@placement",
            statement=statement,
        )
    left, place = body.split("@", 1)
    alias, instance_id = _split_alias_id(left, statement)
    # Micro bare id: &h@tt:w → default person with id h (unique short cast tokens)
    try:
        preset_id = _resolve_alias("actor", alias, statement)
    except WorldFormError:
        if instance_id is None and _ID_RE.fullmatch(alias):
            person_aliases = _alias_index("actor")
            # prefer canonical "p" / first person preset
            preset_id = person_aliases.get("p") or next(iter(_ACTORS))
            instance_id = alias
        else:
            raise
    # Expand micro structure anchors in placement (tt → tea_table)
    from .form import microform as micro
    if place and not re.fullmatch(r"-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?", place):
        place = micro.expand_place_at(place)
    spec = _ACTORS[preset_id]
    if len(args) > 3:
        raise WorldFormError(
            "MCG-E-ARG-003", "actor accepts posture,color,size",
            statement=statement,
        )
    from .form import microform as micro
    posture = args[0] if len(args) >= 1 else str(spec["default_posture"])
    color = args[1] if len(args) >= 2 else str(spec["default_color"])
    size = args[2] if len(args) >= 3 else str(spec["default_size"])
    posture = micro.expand_posture(posture)
    color = micro.expand_color(color)
    size = micro.expand_size(size)
    if posture not in set(spec["postures"]):
        raise WorldFormError("MCG-E-ACTOR-001", f"unknown posture {posture!r}", statement=statement)
    if color not in spec["color_hex_by_name"] and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise WorldFormError("MCG-E-ACTOR-002", f"unknown actor color {color!r}", statement=statement)
    if color.startswith("#"):
        color = color.lower()
    if size not in spec["height_mm_by_size"]:
        raise WorldFormError("MCG-E-ACTOR-003", f"unknown actor size {size!r}", statement=statement)
    short_id = instance_id or f"person_{index}"
    if short_id.startswith("cast_"):
        raise WorldFormError(
            "MCG-E-ID-006", "actor source id cannot begin with reserved cast_ prefix",
            statement=statement,
        )
    if len(short_id) > 43:
        raise WorldFormError(
            "MCG-E-ID-007", "actor source id is limited to 43 characters",
            statement=statement,
        )
    actor_id = f"cast_{short_id}"
    return Invocation(
        family="actor", preset_id=preset_id, instance_id=actor_id,
        params=_params(posture=posture, color=color, size=size),
        placement=_parse_placement(place, statement),
    )


def _parse_camera(statement: str) -> Invocation:
    base, args = _split_args(statement)
    body = base[1:]
    if len(args) > 1:
        raise WorldFormError("MCG-E-ARG-004", "camera accepts only fov", statement=statement)
    target = None
    if ">" in body:
        if body.count(">") != 1:
            raise WorldFormError("MCG-E-CAMERA-001", "camera has one target", statement=statement)
        body, target = body.split(">", 1)
        if not target or not _ID_RE.fullmatch(target):
            raise WorldFormError("MCG-E-CAMERA-002", "invalid camera target", statement=statement)
    placement = None
    if "@" in body:
        if body.count("@") != 1:
            raise WorldFormError("MCG-E-CAMERA-003", "camera has one placement", statement=statement)
        body, raw_place = body.split("@", 1)
        placement = _parse_placement(raw_place, statement)
    alias, instance_id = _split_alias_id(body, statement)
    preset_id = _resolve_alias("camera", alias, statement)
    spec = _CAMERAS[preset_id]
    if instance_id is not None:
        raise WorldFormError(
            "MCG-E-CAMERA-010", "camera ids are fixed to reserved id 'camera'",
            statement=statement,
        )
    fov = int(spec["default_fov"])
    if args:
        if not re.fullmatch(r"[0-9]+", args[0]):
            raise WorldFormError("MCG-E-CAMERA-004", "fov must be an integer", statement=statement)
        if len(args[0]) > 3:
            raise WorldFormError("MCG-E-CAMERA-005", "fov must be 10..160", statement=statement)
        fov = int(args[0])
    if not 10 <= fov <= 160:
        raise WorldFormError("MCG-E-CAMERA-005", "fov must be 10..160", statement=statement)
    if preset_id in {"camera.focus@1", "camera.rig@1"} and target is None:
        raise WorldFormError(
            "MCG-E-CAMERA-006", "focus and rig cameras require >target",
            statement=statement,
        )
    if preset_id == "camera.global@1" and target is not None:
        raise WorldFormError(
            "MCG-E-CAMERA-008", "global camera does not accept >target",
            statement=statement,
        )
    if preset_id == "camera.focus@1" and placement is not None:
        raise WorldFormError(
            "MCG-E-CAMERA-009", "focus camera position is derived from its target",
            statement=statement,
        )
    return Invocation(
        family="camera", preset_id=preset_id,
        instance_id=instance_id or str(spec["default_id"]),
        params=_params(fov=fov), placement=placement, target=target,
    )


def parse(source: str) -> WorldPlan:
    """Parse and fully resolve one compact source into a canonical typed plan."""
    _assert_catalog_integrity()
    header, statements = _scan(source)
    header_match = _HEADER_RE.fullmatch(header)
    if header_match is None:
        raise WorldFormError("MCG-E-MAGIC-002", f"unsupported header {header!r}")
    seed_text = header_match.group(1) or "0"
    if (len(seed_text) > 19
            or (len(seed_text) == 19 and seed_text > str(_MAX_I64))):
        raise WorldFormError("MCG-E-SEED-001", "seed exceeds signed 64-bit range")
    seed = int(seed_text)

    root: Optional[Invocation] = None
    statics: list[Invocation] = []
    actors: list[Invocation] = []
    camera: Optional[Invocation] = None
    static_count = 0
    actor_count = 0
    for statement in statements:
        prefix = statement[0]
        if root is None and prefix != "@":
            raise WorldFormError(
                "MCG-E-ROOT-003", "the @ scene record must be first",
                statement=statement,
            )
        if prefix == "@":
            if root is not None:
                raise WorldFormError("MCG-E-ROOT-001", "exactly one @ scene is allowed", statement=statement)
            root = _parse_scene(statement)
        elif prefix == "+":
            static_count += 1
            statics.append(_parse_static(statement, static_count))
        elif prefix == "&":
            actor_count += 1
            actors.append(_parse_actor(statement, actor_count))
        elif prefix == "^":
            if camera is not None:
                raise WorldFormError("MCG-E-CAMERA-007", "only one ^ camera is allowed", statement=statement)
            camera = _parse_camera(statement)
        else:  # pragma: no cover - scanner guarantees the prefix set
            raise WorldFormError("MCG-E-TOKEN-003", f"unknown prefix {prefix!r}")
    if root is None:
        raise WorldFormError("MCG-E-ROOT-002", "one @ scene preset is required")

    ids: dict[str, str] = {}

    def declare(symbol: str, family: str) -> None:
        old = ids.get(symbol)
        if old is not None:
            raise WorldFormError(
                "MCG-E-ID-002",
                f"duplicate id {symbol!r} ({old} and {family})",
            )
        ids[symbol] = family

    declare(root.instance_id, "scene")
    declare("camera", "camera")
    for item in [*statics, *actors]:
        declare(item.instance_id, item.family)

    # Resolve short actor target names once all declarations are known.
    if camera is not None and camera.target is not None:
        target = camera.target
        cast_target = target if target.startswith("cast_") else f"cast_{target}"
        if cast_target in ids:
            camera = Invocation(
                family=camera.family, preset_id=camera.preset_id,
                instance_id=camera.instance_id, params=camera.params,
                placement=camera.placement, target=cast_target,
            )

    expanded_ids = {
        str(row["id"])
        for row in (_SCENES[root.preset_id].get("structures") or [])
    }
    # Plate recipes expand nested room kits — furniture anchors like tea_table /
    # desk live inside those rooms, not on the plate root itself.
    nested_ids = _nested_anchor_ids(root.preset_id)
    authored_ids = {item.instance_id for item in statics}
    expansion_collisions = sorted(expanded_ids & authored_ids)
    if expansion_collisions:
        raise WorldFormError(
            "MCG-E-ID-003",
            "authored id collides with scene preset expansion: "
            + ", ".join(expansion_collisions),
        )
    known_refs = set(ids) | expanded_ids | nested_ids | {root.instance_id, "room"}
    for item in [*statics, *actors]:
        place = item.placement
        if place is not None and place.kind == "anchor" and place.ref not in known_refs:
            raise WorldFormError(
                "MCG-E-REF-001", f"unknown placement reference {place.ref!r}"
            )
        if place is not None and place.kind == "anchor" and ids.get(str(place.ref)) == "camera":
            raise WorldFormError(
                "MCG-E-REF-005", "objects and actors cannot anchor to the camera"
            )
    if camera is not None:
        place = camera.placement
        if place is not None and place.kind == "anchor" and place.ref not in known_refs:
            raise WorldFormError(
                "MCG-E-REF-003", f"unknown camera placement reference {place.ref!r}"
            )
        if place is not None and place.kind == "anchor" and ids.get(str(place.ref)) == "camera":
            raise WorldFormError(
                "MCG-E-REF-005", "camera placement cannot anchor to itself"
            )
        if camera.target is not None and camera.target not in known_refs:
            raise WorldFormError(
                "MCG-E-REF-004", f"unknown camera target {camera.target!r}"
            )
        if camera.target is not None and ids.get(str(camera.target)) == "camera":
            raise WorldFormError("MCG-E-REF-005", "camera cannot target itself")

    return WorldPlan(
        seed=seed,
        catalog_hash=_CATALOG_HASH,
        root=root,
        statics=tuple(sorted(statics, key=lambda item: item.instance_id)),
        actors=tuple(sorted(actors, key=lambda item: item.instance_id)),
        camera=camera,
    )


def canonical_plan(plan: WorldPlan) -> dict[str, Any]:
    if not isinstance(plan, WorldPlan):
        raise TypeError("plan must be a WorldPlan")
    return plan.to_dict()


def _strict_keys(value: Mapping[str, Any], required: set[str], optional: set[str],
                 label: str) -> None:
    keys = set(value)
    missing = sorted(required - keys)
    extra = sorted(keys - required - optional)
    if missing or extra:
        detail = []
        if missing:
            detail.append("missing " + ", ".join(missing))
        if extra:
            detail.append("unknown " + ", ".join(extra))
        raise WorldFormError("MCG-E-PLAN-002", f"{label}: {'; '.join(detail)}")


def _int_value(value: Any, label: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise WorldFormError("MCG-E-PLAN-003", f"{label} must be an integer")
    if positive and value <= 0:
        raise WorldFormError("MCG-E-PLAN-003", f"{label} must be positive")
    if not _MIN_I64 <= value <= _MAX_I64:
        raise WorldFormError(
            "MCG-E-PLAN-003", f"{label} must fit a signed 64-bit integer"
        )
    return value


def _placement_from_dict(raw: Any, label: str) -> Placement:
    if not isinstance(raw, Mapping):
        raise WorldFormError("MCG-E-PLAN-004", f"{label} must be an object")
    kind = raw.get("kind")
    if kind == "point":
        _strict_keys(raw, {"kind", "x_mm", "z_mm"}, set(), label)
        return Placement(
            kind="point",
            x_mm=_int_value(raw["x_mm"], f"{label}.x_mm"),
            z_mm=_int_value(raw["z_mm"], f"{label}.z_mm"),
        )
    if kind == "anchor":
        _strict_keys(raw, {"kind", "ref"}, {"side", "offset_mm"}, label)
        ref = raw.get("ref")
        side = raw.get("side", "")
        if not isinstance(ref, str) or not _ID_RE.fullmatch(ref):
            raise WorldFormError("MCG-E-PLAN-004", f"{label}.ref is invalid")
        if not isinstance(side, str) or side not in _SIDES:
            raise WorldFormError("MCG-E-PLAN-004", f"{label}.side is invalid")
        offset = raw.get("offset_mm")
        if offset is not None:
            offset = _int_value(offset, f"{label}.offset_mm", positive=True)
        return Placement(kind="anchor", ref=ref, side=side, offset_mm=offset)
    raise WorldFormError("MCG-E-PLAN-004", f"{label}.kind must be point or anchor")


def _invocation_from_dict(raw: Any, family: str, label: str) -> Invocation:
    if not isinstance(raw, Mapping):
        raise WorldFormError("MCG-E-PLAN-005", f"{label} must be an object")
    required = {"family", "preset_id", "id", "params"}
    optional = ({"placement"} if family in {"static", "actor"} else set())
    if family == "camera":
        optional = {"placement", "target"}
    _strict_keys(raw, required, optional, label)
    if raw.get("family") != family:
        raise WorldFormError("MCG-E-PLAN-005", f"{label}.family must be {family!r}")
    preset_id = raw.get("preset_id")
    if not isinstance(preset_id, str) or preset_id not in _FAMILIES[family]:
        raise WorldFormError("MCG-E-PLAN-005", f"{label}.preset_id is not in the pinned catalog")
    instance_id = raw.get("id")
    if not isinstance(instance_id, str) or not _ID_RE.fullmatch(instance_id):
        raise WorldFormError("MCG-E-PLAN-005", f"{label}.id is invalid")
    params = raw.get("params")
    if not isinstance(params, Mapping):
        raise WorldFormError("MCG-E-PLAN-005", f"{label}.params must be an object")
    expected = {
        "scene": {"width_mm", "depth_mm", "height_mm"},
        "static": {"width_mm", "depth_mm", "height_mm"},
        "actor": {"posture", "color", "size"},
        "camera": {"fov"},
    }[family]
    _strict_keys(params, expected, set(), f"{label}.params")
    if family in {"scene", "static"}:
        # plates use height_mm=0; rooms require positive width/depth/height
        normalized_params = {}
        for key in expected:
            positive = not (family == "scene" and key == "height_mm")
            normalized_params[key] = _int_value(
                params[key], f"{label}.params.{key}", positive=positive,
            )
        if family == "scene":
            for key in ("width_mm", "depth_mm"):
                if normalized_params[key] <= 0:
                    raise WorldFormError(
                        "MCG-E-PLAN-003", f"{label}.params.{key} must be positive",
                    )
            if normalized_params["height_mm"] < 0:
                raise WorldFormError(
                    "MCG-E-PLAN-003", f"{label}.params.height_mm must be >= 0",
                )
        elif any(normalized_params[key] <= 0 for key in expected):
            raise WorldFormError(
                "MCG-E-PLAN-003", f"{label} static sizes must be positive",
            )
    elif family == "camera":
        normalized_params = {"fov": _int_value(params["fov"], f"{label}.params.fov")}
        if not 10 <= normalized_params["fov"] <= 160:
            raise WorldFormError("MCG-E-PLAN-005", f"{label}.params.fov must be 10..160")
    else:
        if any(not isinstance(params[key], str) for key in expected):
            raise WorldFormError("MCG-E-PLAN-005", f"{label} actor params must be strings")
        normalized_params = {key: params[key] for key in expected}
    placement = None
    if "placement" in raw:
        placement = _placement_from_dict(raw["placement"], f"{label}.placement")
    if family in {"static", "actor"} and placement is None:
        raise WorldFormError("MCG-E-PLAN-005", f"{label}.placement is required")
    target = raw.get("target")
    if target is not None and (not isinstance(target, str) or not _ID_RE.fullmatch(target)):
        raise WorldFormError("MCG-E-PLAN-005", f"{label}.target is invalid")
    return Invocation(
        family=family,
        preset_id=preset_id,
        instance_id=instance_id,
        params=tuple(sorted(normalized_params.items())),
        placement=placement,
        target=target,
    )


def plan_from_dict(raw: Mapping[str, Any]) -> WorldPlan:
    """Strictly decode, normalize-check, and validate an emitted plan artifact."""
    _assert_catalog_integrity()
    if not isinstance(raw, Mapping):
        raise WorldFormError("MCG-E-PLAN-001", "plan must be an object")
    _strict_keys(raw, {"schema", "seed", "catalog", "root", "statics", "actors"},
                 {"camera"}, "plan")
    if raw.get("schema") != PLAN_SCHEMA:
        raise WorldFormError("MCG-E-PLAN-001", f"unsupported plan schema {raw.get('schema')!r}")
    seed = _int_value(raw.get("seed"), "plan.seed")
    if not 0 <= seed <= _MAX_I64:
        raise WorldFormError("MCG-E-SEED-001", "seed must be 0..2^63-1")
    catalog = raw.get("catalog")
    if not isinstance(catalog, Mapping):
        raise WorldFormError("MCG-E-PLAN-001", "plan.catalog must be an object")
    _strict_keys(catalog, {"id", "sha256"}, set(), "plan.catalog")
    if catalog.get("id") != CATALOG_SCHEMA or catalog.get("sha256") != _CATALOG_HASH:
        raise WorldFormError("MCG-E-CATALOG-001", "plan catalog identity does not match compiler snapshot")
    statics_raw = raw.get("statics")
    actors_raw = raw.get("actors")
    if not isinstance(statics_raw, list) or not isinstance(actors_raw, list):
        raise WorldFormError("MCG-E-PLAN-001", "plan statics and actors must be arrays")
    plan = WorldPlan(
        seed=seed,
        catalog_hash=_CATALOG_HASH,
        root=_invocation_from_dict(raw["root"], "scene", "plan.root"),
        statics=tuple(_invocation_from_dict(row, "static", f"plan.statics[{index}]")
                      for index, row in enumerate(statics_raw)),
        actors=tuple(_invocation_from_dict(row, "actor", f"plan.actors[{index}]")
                     for index, row in enumerate(actors_raw)),
        camera=(_invocation_from_dict(raw["camera"], "camera", "plan.camera")
                if "camera" in raw else None),
    )
    try:
        normalized = parse(render(plan))
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, WorldFormError):
            raise
        raise WorldFormError("MCG-E-PLAN-006", f"plan cannot be normalized: {exc}") from exc
    if normalized.to_dict() != dict(raw):
        raise WorldFormError(
            "MCG-E-PLAN-007", "plan is not in the unique canonical representation"
        )
    return normalized


def canonical_text(plan: WorldPlan) -> str:
    return _stable_json(canonical_plan(plan))


def _mm_text(value: int) -> str:
    decimal = Decimal(int(value)) / Decimal(1000)
    text = format(decimal, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _placement_text(place: Placement) -> str:
    if place.kind == "point":
        return f"{_mm_text(int(place.x_mm or 0))},{_mm_text(int(place.z_mm or 0))}"
    text = str(place.ref)
    if place.side:
        text += f":{place.side}"
    if place.offset_mm is not None:
        text += f":{_mm_text(place.offset_mm)}"
    return text


def _dimension_suffix(values: tuple[int, int, int], defaults: Iterable[int]) -> str:
    if values == tuple(int(value) for value in defaults):
        return ""
    return "(" + ",".join(_mm_text(value) for value in values) + ")"


def render(plan: WorldPlan) -> str:
    """Render the shortest canonical ASCII form for a resolved plan."""
    tokens = [MAGIC + (f":{plan.seed}" if plan.seed else "")]
    root_spec = _SCENES[plan.root.preset_id]
    root_alias = _canonical_alias("scene", plan.root.preset_id)
    root_id = "" if plan.root.instance_id == root_spec["default_id"] else f":{plan.root.instance_id}"
    rp = plan.root.param_dict()
    root_dims = (rp["width_mm"], rp["depth_mm"], rp["height_mm"])
    tokens.append(f"@{root_alias}{root_id}{_dimension_suffix(root_dims, root_spec['dimensions_mm'])}")

    for item in plan.statics:
        alias = _canonical_alias("static", item.preset_id)
        params = item.param_dict()
        dims = (params["width_mm"], params["depth_mm"], params["height_mm"])
        suffix = _dimension_suffix(dims, _STATICS[item.preset_id]["size_mm"])
        tokens.append(f"+{alias}:{item.instance_id}@{_placement_text(item.placement)}{suffix}")

    for item in plan.actors:
        alias = _canonical_alias("actor", item.preset_id)
        short_id = item.instance_id.removeprefix("cast_")
        values = item.param_dict()
        defaults = _ACTORS[item.preset_id]
        args = [values["posture"], values["color"], values["size"]]
        default_args = [defaults["default_posture"], defaults["default_color"], defaults["default_size"]]
        last = -1
        for index, (value, default) in enumerate(zip(args, default_args)):
            if value != default:
                last = index
        suffix = "(" + ",".join(args[:last + 1]) + ")" if last >= 0 else ""
        tokens.append(f"&{alias}:{short_id}@{_placement_text(item.placement)}{suffix}")

    if plan.camera is not None:
        item = plan.camera
        alias = _canonical_alias("camera", item.preset_id)
        spec = _CAMERAS[item.preset_id]
        camera_id = "" if item.instance_id == spec["default_id"] else f":{item.instance_id}"
        placement = f"@{_placement_text(item.placement)}" if item.placement else ""
        target = item.target or ""
        if target.startswith("cast_"):
            target = target.removeprefix("cast_")
        target_text = f">{target}" if target else ""
        fov = int(item.param_dict()["fov"])
        fov_text = f"({fov})" if fov != int(spec["default_fov"]) else ""
        tokens.append(f"^{alias}{camera_id}{placement}{target_text}{fov_text}")
    return " ".join(tokens)


def _point_mm(place: Placement) -> tuple[int, int]:
    if place.kind != "point" or place.x_mm is None or place.z_mm is None:
        raise WorldFormError("MCG-E-INTERNAL-001", "expected resolved point placement")
    return int(place.x_mm), int(place.z_mm)


def _half_extent(invocation: Invocation, side: str) -> int:
    params = invocation.param_dict()
    if side in {"n", "s"}:
        return int(params.get("depth_mm", 500)) // 2
    if side in {"e", "w"}:
        return int(params.get("width_mm", 500)) // 2
    return 0


def _anchor_position(
    place: Placement,
    invocation: Invocation,
    positions: Mapping[str, tuple[int, int]],
    instances: Mapping[str, Invocation],
    root: Invocation,
) -> Optional[tuple[int, int]]:
    """Resolve one semantic socket; None means its dependency is unresolved."""
    ref = str(place.ref or "")
    if ref in {root.instance_id, "room"}:
        base = (0, 0)
        target = root
    else:
        if ref not in positions:
            return None
        base = positions[ref]
        target = instances[ref]
    side = place.side
    if not side or side == "c":
        return base
    direction = {
        "n": (0, -1), "s": (0, 1), "e": (1, 0), "w": (-1, 0),
    }[side]
    if place.offset_mm is not None:
        distance = int(place.offset_mm)
    elif target.family == "scene":
        # Root sockets sit just inside the wall, so a placed item stays in-bounds.
        root_params = root.param_dict()
        room_half = (
            int(root_params["depth_mm"]) // 2
            if side in {"n", "s"}
            else int(root_params["width_mm"]) // 2
        )
        distance = max(0, room_half - _half_extent(invocation, side) - 150)
    else:
        # Default object sockets include both footprints plus 150 mm clearance.
        distance = _half_extent(target, side) + _half_extent(invocation, side) + 150
    return base[0] + direction[0] * distance, base[1] + direction[1] * distance


def _resolve_positions(
    root: Invocation,
    statics: Iterable[Invocation],
    actors: Iterable[Invocation],
) -> dict[str, tuple[int, int]]:
    all_items = [*statics, *actors]
    instances = {item.instance_id: item for item in all_items}
    positions: dict[str, tuple[int, int]] = {}
    pending: dict[str, Invocation] = {}
    for item in all_items:
        if item.placement is None:
            raise WorldFormError(
                "MCG-E-PLACE-008", f"{item.instance_id!r} has no placement"
            )
        if item.placement.kind == "point":
            positions[item.instance_id] = _point_mm(item.placement)
        else:
            pending[item.instance_id] = item

    while pending:
        progressed = False
        for item_id in sorted(list(pending)):
            item = pending[item_id]
            resolved = _anchor_position(
                item.placement, item, positions, instances, root
            )
            if resolved is None:
                continue
            positions[item_id] = resolved
            del pending[item_id]
            progressed = True
        if progressed:
            continue
        refs = {
            item_id: str(item.placement.ref)
            for item_id, item in sorted(pending.items())
        }
        unknown = sorted(
            ref for ref in refs.values()
            if ref not in instances and ref not in {root.instance_id, "room"}
        )
        if unknown:
            raise WorldFormError(
                "MCG-E-REF-001", f"unknown placement reference(s): {', '.join(unknown)}"
            )
        detail = ", ".join(f"{item}->{ref}" for item, ref in refs.items())
        raise WorldFormError("MCG-E-REF-002", f"cyclic placement references: {detail}")
    return positions


def _is_plate(preset_id: str) -> bool:
    return str(_SCENES[preset_id].get("shell") or "room") == "plate"


def _base_statics(plan: WorldPlan) -> list[Invocation]:
    rows: list[Invocation] = []
    if _is_plate(plan.root.preset_id):
        return rows
    for raw in _SCENES[plan.root.preset_id].get("structures") or []:
        preset_id = str(raw["preset"])
        spec = _STATICS[preset_id]
        size = tuple(int(value) for value in raw.get("size_mm") or spec["size_mm"])
        pos = raw["pos_mm"]
        label = str(raw.get("label") or spec.get("label") or raw["id"])
        desc = str(
            raw.get("desc")
            or spec.get("desc")
            or _honest_catalog_desc(
                label=label,
                kind_id=str(spec.get("kind_id") or "prop.unknown"),
                shape=str(spec.get("shape") or ""),
                preset_id=preset_id,
            )
        )
        meta_src: dict[str, Any] = {}
        if isinstance(raw.get("meta"), dict):
            # Stored as stable JSON string so Invocation params stay hashable.
            meta_src.update(copy.deepcopy(raw["meta"]))
        meta_src.setdefault("geometry", "catalog_proxy")
        meta_src.setdefault("proxy_of", preset_id)
        param_kw: dict[str, Any] = {
            "width_mm": size[0], "depth_mm": size[1], "height_mm": size[2],
            "label": label,
            "desc": desc,
            "meta": _stable_json(meta_src),
        }
        rows.append(Invocation(
            family="static",
            preset_id=preset_id,
            instance_id=str(raw["id"]),
            params=_params(**param_kw),
            placement=Placement(kind="point", x_mm=int(pos[0]), z_mm=int(pos[1])),
        ))
    return rows


def _clamp_actor_xy(
    x_mm: int,
    z_mm: int,
    footprint: tuple[int, int] | list[int],
    width_mm: int,
    depth_mm: int,
) -> tuple[int, int]:
    """Pull an actor footprint fully inside the room (LLM side sockets often clip)."""
    half_w = max(0, int(footprint[0]) // 2)
    half_d = max(0, int(footprint[1]) // 2)
    max_x = max(0, width_mm // 2 - half_w)
    max_z = max(0, depth_mm // 2 - half_d)
    return (
        max(-max_x, min(max_x, int(x_mm))),
        max(-max_z, min(max_z, int(z_mm))),
    )


def _validate_bounds(plan: WorldPlan, statics: Iterable[Invocation],
                     actors: Iterable[Invocation],
                     positions: dict[str, tuple[int, int]]) -> None:
    root = plan.root.param_dict()
    room_height = int(root["height_mm"])
    width_mm = int(root["width_mm"])
    depth_mm = int(root["depth_mm"])
    for item in statics:
        x_mm, z_mm = positions[item.instance_id]
        params = item.param_dict()
        item_width = int(params["width_mm"])
        item_depth = int(params["depth_mm"])
        if (abs(x_mm) * 2 + item_width > width_mm
                or abs(z_mm) * 2 + item_depth > depth_mm):
            raise WorldFormError(
                "MCG-E-BOUNDS-001",
                f"{item.instance_id!r} footprint leaves room bounds",
            )
        if int(params["height_mm"]) > room_height:
            raise WorldFormError(
                "MCG-E-BOUNDS-002", f"{item.instance_id!r} exceeds room height"
            )
    for item in actors:
        spec = _ACTORS[item.preset_id]
        values = item.param_dict()
        footprint = spec["footprint_mm"]
        actor_height = int(spec["height_mm_by_size"][values["size"]])
        x_mm, z_mm = positions[item.instance_id]
        # Soft clamp: furniture side sockets (e.g. lounge:s) often push large
        # cast footprints a few cm past the wall — keep them inside rather than
        # fail-closed on otherwise valid LLM forms.
        cx, cz = _clamp_actor_xy(x_mm, z_mm, footprint, width_mm, depth_mm)
        if (cx, cz) != (x_mm, z_mm):
            positions[item.instance_id] = (cx, cz)
            x_mm, z_mm = cx, cz
        if (abs(x_mm) * 2 + int(footprint[0]) > width_mm
                or abs(z_mm) * 2 + int(footprint[1]) > depth_mm):
            raise WorldFormError(
                "MCG-E-BOUNDS-004", f"{item.instance_id!r} leaves room bounds"
            )
        if actor_height > room_height:
            raise WorldFormError(
                "MCG-E-BOUNDS-005", f"{item.instance_id!r} exceeds room height"
            )


def _metres(mm: int) -> float:
    return float(Decimal(int(mm)) / Decimal(1000))


def _honest_catalog_desc(
    *,
    label: str,
    kind_id: str,
    shape: str = "",
    preset_id: str = "",
    role: str = "structure",
) -> str:
    """Deterministic proxy description that never implies bespoke geometry."""
    bits = [label]
    if role:
        bits.append(f"({role})")
    bits.append(f"catalog proxy kind={kind_id}")
    if shape:
        bits.append(f"shape={shape}")
    if preset_id:
        bits.append(f"preset={preset_id}")
    bits.append("not bespoke geometry")
    return " ".join(bits)


def _parse_param_meta(raw_meta: Any) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if isinstance(raw_meta, dict):
        meta.update(copy.deepcopy(raw_meta))
    elif isinstance(raw_meta, str) and raw_meta:
        try:
            parsed = json.loads(raw_meta)
            if isinstance(parsed, dict):
                meta.update(parsed)
            else:
                meta["note"] = raw_meta
        except (TypeError, ValueError):
            meta["note"] = raw_meta
    return meta


def _enrich_walls(
    walls: list[dict[str, Any]],
    *,
    room_id: str,
) -> list[dict[str, Any]]:
    """Stable namespaced ids + label/desc/meta for walls and openings."""
    out: list[dict[str, Any]] = []
    for wall in walls or []:
        side = str(wall.get("side") or "unknown")
        wall_id = str(wall.get("id") or f"{room_id}_wall_{side}")
        label = str(wall.get("label") or f"{room_id} {side} wall")
        desc = str(
            wall.get("desc")
            or f"{label}: room wall (side={side}); catalog envelope, not bespoke mesh"
        )
        meta = copy.deepcopy(wall.get("meta")) if isinstance(wall.get("meta"), dict) else {}
        # Always bind to the enclosing (post-namespace) room — never preserve stale refs.
        meta["semantic_owner"] = room_id
        meta["room_id"] = room_id
        meta.setdefault("side", side)
        meta.setdefault("semantic_kind", "wall")
        meta.setdefault("geometry", "catalog_proxy")
        openings: list[dict[str, Any]] = []
        for op in wall.get("openings") or []:
            op = copy.deepcopy(op) if isinstance(op, dict) else {}
            oid = str(op.get("id") or "opening")
            # Namespace opening ids under room when not already qualified.
            if not oid.startswith(f"{room_id}_"):
                full_oid = f"{room_id}_{oid}"
            else:
                full_oid = oid
            otype = str(op.get("type") or "opening")
            olabel = str(op.get("label") or f"{room_id} {side} {otype}")
            odesc = str(
                op.get("desc")
                or f"{olabel}: {otype} on {side} wall of {room_id} (catalog opening)"
            )
            ometa = copy.deepcopy(op.get("meta")) if isinstance(op.get("meta"), dict) else {}
            ometa["semantic_owner"] = room_id
            ometa["room_id"] = room_id
            ometa["wall_id"] = wall_id
            ometa.setdefault("side", side)
            ometa.setdefault("semantic_kind", otype)
            ometa.setdefault("geometry", "catalog_proxy")
            openings.append({
                **op,
                "id": full_oid,
                "label": olabel,
                "desc": odesc,
                "type": otype,
                "meta": ometa,
            })
        out.append({
            **copy.deepcopy(wall),
            "id": wall_id,
            "label": label,
            "desc": desc,
            "side": side,
            "meta": meta,
            "openings": openings,
        })
    return out


def _structure(
    item: Invocation,
    pos: tuple[int, int],
    *,
    owner: Optional[str] = None,
) -> dict[str, Any]:
    spec = _STATICS[item.preset_id]
    params = item.param_dict()
    size = {
        "w": _metres(int(params["width_mm"])),
        "d": _metres(int(params["depth_mm"])),
        "h": _metres(int(params["height_mm"])),
    }
    label = str(params.get("label") or spec.get("label") or item.instance_id)
    authored_desc = params.get("desc") or spec.get("desc")
    if authored_desc:
        desc = str(authored_desc)
    else:
        desc = _honest_catalog_desc(
            label=label,
            kind_id=str(spec.get("kind_id") or "prop.unknown"),
            shape=str(spec.get("shape") or ""),
            preset_id=item.preset_id,
            role="structure",
        )
    out: dict[str, Any] = {
        "id": item.instance_id,
        "kind_id": spec["kind_id"],
        "pos": {"x": _metres(pos[0]), "z": _metres(pos[1])},
        "desc": desc,
        "label": label,
        "shape": spec["shape"],
        "size": size,
        "height": size["h"],
        "color": spec["color"],
        "landmark": False,
        "geometry_mode": "exact",
    }
    meta = _parse_param_meta(params.get("meta"))
    # Honest catalog-proxy declaration; never imply bespoke geometry.
    meta.setdefault("geometry", "catalog_proxy")
    meta.setdefault("proxy_of", item.preset_id)
    meta.setdefault("shape", spec.get("shape"))
    meta.setdefault("kind_id", spec.get("kind_id"))
    if owner:
        # Overwrite — composed worlds must not keep pre-namespace owners.
        meta["semantic_owner"] = owner
        meta["room_id"] = owner
    out["meta"] = meta
    return out


def _actor(
    item: Invocation,
    pos: tuple[int, int],
    *,
    owner: Optional[str] = None,
) -> dict[str, Any]:
    values = item.param_dict()
    spec = _ACTORS[item.preset_id]
    color_name = str(values["color"])
    color = spec["color_hex_by_name"].get(color_name, color_name)
    size_name = str(values["size"])
    bare = item.instance_id.removeprefix("cast_")
    # Prefer authored label/desc/meta when present; else synthesize honestly.
    label = str(values.get("label") or bare.replace("_", " ").title())
    if values.get("desc"):
        desc = str(values["desc"])
    elif bare.lower() == "noah":
        desc = "Noah (character.human); authored hill-home resident cast"
    else:
        desc = f"{label} (character.human cast; catalog mannequin, not bespoke mesh)"
    meta = _parse_param_meta(values.get("meta"))
    meta.setdefault("semantic", "character.human")
    meta.setdefault("proxy_of", item.preset_id)
    meta.setdefault("cast_id", bare)
    meta.setdefault("geometry", "catalog_proxy")
    if owner:
        meta["semantic_owner"] = owner
        meta["room_id"] = owner
    # Canonical nested cast taxonomy: character.human (not actor.person fallback).
    return {
        "id": item.instance_id,
        "kind": "cast",
        "kind_id": "character.human",
        "posture": str(values["posture"]),
        "surface": "floor",
        "color": color,
        "size": {"h": _metres(int(spec["height_mm_by_size"][size_name]))},
        "label": label,
        "desc": desc,
        "pos": {"x": _metres(pos[0]), "z": _metres(pos[1])},
        "facing": "camera",
        "looking_at": "scene",
        "meta": meta,
    }


def _resolve_camera_position(
    place: Optional[Placement],
    plan: WorldPlan,
    positions: Mapping[str, tuple[int, int]],
    instances: Mapping[str, Invocation],
    default_mm: Iterable[int],
) -> tuple[int, int]:
    if place is None:
        values = tuple(int(value) for value in default_mm)
        return values[0], values[1]
    if place.kind == "point":
        return _point_mm(place)
    dummy = Invocation(
        family="camera", preset_id="camera.global@1", instance_id="camera",
        params=_params(width_mm=0, depth_mm=0, height_mm=0), placement=place,
    )
    resolved = _anchor_position(place, dummy, positions, instances, plan.root)
    if resolved is None:
        raise WorldFormError(
            "MCG-E-REF-003", f"unknown camera placement reference {place.ref!r}"
        )
    return resolved


def _camera(
    plan: WorldPlan,
    positions: Mapping[str, tuple[int, int]],
    instances: Mapping[str, Invocation],
) -> dict[str, Any]:
    def validate_room_camera_point(x_mm: int, z_mm: int) -> None:
        if _is_plate(plan.root.preset_id):
            return
        root = plan.root.param_dict()
        # plates / flat scenes may have height 0; still clamp to footprint
        x_limit_twice = max(200, int(root["width_mm"]) - 600)
        z_limit_twice = max(200, int(root["depth_mm"]) - 600)
        if abs(x_mm) * 2 > x_limit_twice or abs(z_mm) * 2 > z_limit_twice:
            raise WorldFormError(
                "MCG-E-CAMERA-012",
                "camera would be clamped by the room solver; move it inside",
            )

    scene = _SCENES[plan.root.preset_id]
    scene_default = scene.get("camera") or {
        "pos_mm": [0, 3000], "facing": "north", "fov": 56,
    }
    item = plan.camera
    if item is None:
        x_mm, z_mm = tuple(int(value) for value in scene_default["pos_mm"])
        if not _is_plate(plan.root.preset_id):
            validate_room_camera_point(x_mm, z_mm)
        return {
            "mode": "global",
            "pos": {"x": _metres(x_mm), "z": _metres(z_mm)},
            "facing": scene_default["facing"],
            "fov": int(scene_default["fov"]),
        }

    spec = _CAMERAS[item.preset_id]
    fov = int(item.param_dict()["fov"])
    target = item.target
    known = set(instances) | {plan.root.instance_id, "room"}
    if target is not None and target not in known:
        raise WorldFormError("MCG-E-REF-004", f"unknown camera target {target!r}")
    if item.preset_id == "camera.focus@1":
        return {
            "mode": "focus",
            "on": target,
            "facing": "north",
            "angle": spec["angle"],
            "dist": spec["dist_m"],
            "fov": fov,
        }
    default_pos = spec.get("default_pos_mm") or scene_default["pos_mm"]
    x_mm, z_mm = _resolve_camera_position(
        item.placement, plan, positions, instances, default_pos
    )
    validate_room_camera_point(x_mm, z_mm)
    if item.preset_id == "camera.rig@1":
        return {
            "mode": "rig",
            "position": {"x": _metres(x_mm), "z": _metres(z_mm)},
            "targets": [target],
            "facing": spec["facing"],
            "height_m": spec["height_m"],
            "fov": fov,
        }
    return {
        "mode": "global",
        "pos": {"x": _metres(x_mm), "z": _metres(z_mm)},
        "facing": spec["facing"],
        "fov": fov,
    }


def _namespace_structure_id(room_id: str, local_id: str) -> str:
    """Room-qualified structure id for disambiguating repeated kit anchors."""
    local = str(local_id)
    rid = str(room_id)
    if not rid or rid == "room" or local.startswith(rid + "_"):
        return local
    return f"{rid}_{local}"


def _strip_room_namespace(room_id: str, ref: Optional[str]) -> Optional[str]:
    if ref is None:
        return None
    rid = str(room_id)
    key = str(ref)
    prefix = rid + "_"
    if rid and rid != "room" and key.startswith(prefix):
        return key[len(prefix):]
    return key


def _room_payload_from_preset(
    room_preset_id: str,
    room_id: str,
    *,
    extra_statics: tuple[Invocation, ...] = (),
    actors: tuple[Invocation, ...] = (),
    camera: Optional[Invocation] = None,
    seed: int = 0,
    namespace_ids: bool = False,
    namespace_only: Optional[set[str]] = None,
) -> dict[str, Any]:
    """Expand a room scene preset (+ optional overlays) into a leaf payload."""
    scene = _SCENES[room_preset_id]
    dims = tuple(int(v) for v in scene["dimensions_mm"])
    root = Invocation(
        family="scene",
        preset_id=room_preset_id,
        instance_id=room_id,
        params=_params(width_mm=dims[0], depth_mm=dims[1], height_mm=dims[2]),
    )

    def _localize_item(item: Invocation) -> Invocation:
        place = item.placement
        if place is None or place.kind != "anchor" or not place.ref:
            return item
        local_ref = _strip_room_namespace(room_id, place.ref)
        if local_ref == place.ref:
            return item
        return Invocation(
            family=item.family,
            preset_id=item.preset_id,
            instance_id=item.instance_id,
            params=item.params,
            placement=Placement(
                kind="anchor",
                ref=local_ref,
                side=place.side,
                offset_mm=place.offset_mm,
            ),
            target=item.target,
        )

    loc_statics = tuple(_localize_item(s) for s in extra_statics)
    loc_actors = tuple(_localize_item(a) for a in actors)
    loc_camera = _localize_item(camera) if camera is not None else None

    fake = WorldPlan(
        seed=seed,
        catalog_hash=_CATALOG_HASH,
        root=root,
        statics=loc_statics,
        actors=loc_actors,
        camera=loc_camera,
    )
    # Force base statics even when root is a plate room id.
    # Preserve authored label/desc/meta; synthesize honest proxy text when missing.
    base_rows: list[Invocation] = []
    for raw in scene.get("structures") or []:
        preset_id = str(raw["preset"])
        spec = _STATICS[preset_id]
        size = tuple(int(value) for value in raw.get("size_mm") or spec["size_mm"])
        pos = raw["pos_mm"]
        label = str(raw.get("label") or spec.get("label") or raw["id"])
        desc = str(
            raw.get("desc")
            or spec.get("desc")
            or _honest_catalog_desc(
                label=label,
                kind_id=str(spec.get("kind_id") or "prop.unknown"),
                shape=str(spec.get("shape") or ""),
                preset_id=preset_id,
            )
        )
        meta_src: dict[str, Any] = {}
        if isinstance(raw.get("meta"), dict):
            meta_src.update(copy.deepcopy(raw["meta"]))
        meta_src.setdefault("geometry", "catalog_proxy")
        meta_src.setdefault("proxy_of", preset_id)
        meta_src["semantic_owner"] = room_id
        meta_src["room_id"] = room_id
        param_kw: dict[str, Any] = {
            "width_mm": size[0], "depth_mm": size[1], "height_mm": size[2],
            "label": label,
            "desc": desc,
            "meta": _stable_json(meta_src),
        }
        local_id = str(raw["id"])
        should_ns = namespace_ids and (
            namespace_only is None or local_id in namespace_only
        )
        inst_id = (
            _namespace_structure_id(room_id, local_id) if should_ns else local_id
        )
        base_rows.append(Invocation(
            family="static",
            preset_id=preset_id,
            instance_id=inst_id,
            params=_params(**param_kw),
            placement=Placement(kind="point", x_mm=int(pos[0]), z_mm=int(pos[1])),
        ))
    # When namespaced, rewrite localized anchor refs to namespaced structure ids.
    if namespace_ids:
        def _maybe_ns_ref(ref: str) -> str:
            if namespace_only is not None and ref not in namespace_only:
                return ref
            return _namespace_structure_id(room_id, ref)

        remapped_statics: list[Invocation] = []
        for item in loc_statics:
            place = item.placement
            if place is not None and place.kind == "anchor" and place.ref:
                ns_ref = _maybe_ns_ref(str(place.ref))
                item = Invocation(
                    family=item.family, preset_id=item.preset_id,
                    instance_id=item.instance_id, params=item.params,
                    placement=Placement(
                        kind="anchor", ref=ns_ref,
                        side=place.side, offset_mm=place.offset_mm,
                    ),
                    target=item.target,
                )
            remapped_statics.append(item)
        remapped_actors: list[Invocation] = []
        for item in loc_actors:
            place = item.placement
            if place is not None and place.kind == "anchor" and place.ref:
                ns_ref = _maybe_ns_ref(str(place.ref))
                item = Invocation(
                    family=item.family, preset_id=item.preset_id,
                    instance_id=item.instance_id, params=item.params,
                    placement=Placement(
                        kind="anchor", ref=ns_ref,
                        side=place.side, offset_mm=place.offset_mm,
                    ),
                    target=item.target,
                )
            remapped_actors.append(item)
        loc_statics = tuple(remapped_statics)
        loc_actors = tuple(remapped_actors)
        if loc_camera is not None and loc_camera.placement is not None:
            place = loc_camera.placement
            if place.kind == "anchor" and place.ref:
                ns_ref = _maybe_ns_ref(str(place.ref))
                loc_camera = Invocation(
                    family=loc_camera.family, preset_id=loc_camera.preset_id,
                    instance_id=loc_camera.instance_id, params=loc_camera.params,
                    placement=Placement(
                        kind="anchor", ref=ns_ref,
                        side=place.side, offset_mm=place.offset_mm,
                    ),
                    target=loc_camera.target,
                )
        fake = WorldPlan(
            seed=seed, catalog_hash=_CATALOG_HASH, root=root,
            statics=loc_statics, actors=loc_actors, camera=loc_camera,
        )

    statics = tuple(sorted([*base_rows, *loc_statics], key=lambda item: item.instance_id))
    positions = _resolve_positions(root, statics, loc_actors)
    _validate_bounds(fake, statics, loc_actors, positions)
    env = {
        "id": room_id,
        "grid": {
            "width": _metres(dims[0]),
            "depth": _metres(dims[1]),
        },
        "height": _metres(dims[2]),
        "exterior": scene["exterior"],
        "walls": _enrich_walls(copy.deepcopy(scene["walls"]), room_id=room_id),
        "structures": [
            _structure(item, positions[item.instance_id], owner=room_id)
            for item in statics
        ],
    }
    actor_rows = [
        _actor(item, positions[item.instance_id], owner=room_id)
        for item in loc_actors
    ]
    instances = {item.instance_id: item for item in [*statics, *loc_actors]}
    cam = _camera(fake, positions, instances)
    return {"env": env, "entities": actor_rows, "camera": cam}


def _footprint_display(w_m: float, d_m: float, scale: str) -> dict[str, Any]:
    """Footprint in the node's declared scale display units."""
    from pipeline.spatial.native3d.scales import MUU_PER_WORLD_UNIT, unit_uu
    display_unit_m = unit_uu(scale) / MUU_PER_WORLD_UNIT
    return {
        "shape": "rect",
        "w": w_m / display_unit_m,
        "d": d_m / display_unit_m,
    }


def _feature_node(feat: dict[str, Any], *, scale: str) -> dict[str, Any]:
    """Emit a feature node with a typed geometry contract for renderers.

    Streams carry long-channel extents, bridges spanning decks, roads/paths
    their ribbon sizes, hills landform footprints, and trees vegetation
    extents — never identical default cylinders.
    """
    fid = str(feat["id"])
    pos = feat["pos_mm"]
    label = str(feat.get("label") or fid)
    kid = str(feat.get("kind_id") or "utility.well")
    size = list(feat.get("size_mm") or [1000, 1000])
    while len(size) < 3:
        size.append(0)
    w_m = _metres(int(size[0]))
    d_m = _metres(int(size[1]))
    h_m = _metres(int(size[2])) if int(size[2]) else None
    shape = str(feat.get("shape") or "rect")
    authored_desc = feat.get("desc")
    if authored_desc:
        desc = str(authored_desc)
    else:
        desc = _honest_catalog_desc(
            label=label, kind_id=kid, shape=shape, role="feature",
        )
    node: dict[str, Any] = {
        "id": fid,
        "scale": scale,
        "kind": "feature",
        "kind_id": kid,
        "label": label,
        "desc": desc,
        "frame": {
            "origin_uu": {"x": int(pos[0]), "y": 0, "z": int(pos[1])},
            "rot_quarter": 0,
        },
        "shape": shape,
        "size_mm": [int(size[0]), int(size[1]), int(size[2])],
        "size": {"w": w_m, "d": d_m, **({"h": h_m} if h_m is not None else {})},
        "footprint": _footprint_display(w_m, d_m, scale),
    }
    # Typed geometry contract (renderer adaptation is a separate wave).
    geom_meta: dict[str, Any] = {}
    if isinstance(feat.get("meta"), dict):
        geom_meta = copy.deepcopy(feat["meta"])
    geometry = geom_meta.get("geometry") if isinstance(geom_meta.get("geometry"), dict) else {}
    if not geometry:
        if "stream" in kid or "waterway" in kid or "river" in kid:
            draw = "long_water_channel"
            gclass = "water_channel"
        elif "bridge" in kid:
            draw = "spanning_deck"
            gclass = "bridge_deck"
        elif "street" in kid or "road" in kid or kid.startswith("path."):
            draw = "road_ribbon" if "trail" not in kid and "lane" not in kid else "path_ribbon"
            gclass = "road_extent" if draw == "road_ribbon" else "path_extent"
        elif "hill" in kid or "landform" in kid:
            draw = "landform_mound"
            gclass = "landform"
        elif "tree" in kid or "vegetation" in kid:
            draw = "tree_canopy"
            gclass = "vegetation"
        else:
            draw = "feature_footprint"
            gclass = "feature"
        geometry = {
            "class": gclass,
            "draw": draw,
            "w_m": w_m,
            "d_m": d_m,
            "shape": shape,
        }
        if h_m is not None:
            geometry["h_m"] = h_m
        geom_meta["geometry"] = geometry
    else:
        geometry.setdefault("w_m", w_m)
        geometry.setdefault("d_m", d_m)
        geometry.setdefault("shape", shape)
        if h_m is not None:
            geometry.setdefault("h_m", h_m)
        geom_meta["geometry"] = geometry
    geom_meta.setdefault("semantic_owner", fid)
    geom_meta.setdefault("semantic_kind", "feature")
    node["geometry"] = copy.deepcopy(geometry)
    node["meta"] = geom_meta
    return node


def _iter_building_room_specs(bld: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Collect room specs from rooms[], floors[].rooms, and floors[].units[].rooms.

    Nested unit rooms (apartment/suburb modular plates) must participate in
    plate room catalogs, structure-id collision detection, and anchor addressability.
    """
    out: list[dict[str, Any]] = []
    for room in bld.get("rooms") or []:
        if isinstance(room, Mapping):
            out.append(dict(room))
    for floor in bld.get("floors") or []:
        if not isinstance(floor, Mapping):
            continue
        for room in floor.get("rooms") or []:
            if isinstance(room, Mapping):
                out.append(dict(room))
        for unit in floor.get("units") or []:
            if not isinstance(unit, Mapping):
                continue
            for room in unit.get("rooms") or []:
                if isinstance(room, Mapping):
                    row = dict(room)
                    if unit.get("id") and "unit_id" not in row:
                        row["unit_id"] = unit.get("id")
                    out.append(row)
    return out


def _building_rooms(bld: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize building room list (rooms[] / floors / units or legacy room_preset)."""
    rooms = _iter_building_room_specs(bld)
    if rooms:
        return rooms
    if bld.get("room_preset"):
        return [{
            "preset": bld["room_preset"],
            "id": bld.get("room_id") or f"{bld['id']}_room",
            "origin_mm": [0, 0],
        }]
    return []


def _street_lines(extent_m: float, pitch_m: float) -> list[float]:
    n = max(2, int(extent_m // pitch_m))
    start = -((n - 1) / 2) * pitch_m
    return [round(start + k * pitch_m, 3) for k in range(n)]


def _pcg_fillers(
    *,
    seed: int,
    density: float,
    width_m: float,
    depth_m: float,
    block_w: float,
    block_d: float,
    street_w: float,
    clear_m: float,
    occupied: list[tuple[float, float, float, float]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Deterministic block fill (massing only). occupied = (x0,z0,x1,z1) metres."""
    import math
    import random

    rng = random.Random(int(seed))
    pitch_x = block_w + street_w
    pitch_z = block_d + street_w
    xs = _street_lines(width_m, pitch_x)
    zs = _street_lines(depth_m, pitch_z)
    x_edges = [-width_m / 2] + xs + [width_m / 2]
    z_edges = [-depth_m / 2] + zs + [depth_m / 2]
    fillers: list[dict[str, Any]] = []

    def intersects(a, b, pad: float) -> bool:
        return (a[0] - pad < b[2] and a[2] + pad > b[0]
                and a[1] - pad < b[3] and a[3] + pad > b[1])

    for i in range(len(x_edges) - 1):
        bx0 = x_edges[i] + (street_w / 2 if i > 0 else 0)
        bx1 = x_edges[i + 1] - (street_w / 2 if i + 1 < len(x_edges) - 1 else 0)
        for j in range(len(z_edges) - 1):
            bz0 = z_edges[j] + (street_w / 2 if j > 0 else 0)
            bz1 = z_edges[j + 1] - (street_w / 2 if j + 1 < len(z_edges) - 1 else 0)
            bw, bd = bx1 - bx0, bz1 - bz0
            if bw < 14 or bd < 14:
                continue
            nx = max(1, int(bw // 20))
            nz = max(1, int(bd // 20))
            for u in range(nx):
                for v in range(nz):
                    if rng.random() > density:
                        continue
                    lw, ld = bw / nx, bd / nz
                    cx = bx0 + (u + 0.5) * lw + rng.uniform(-0.06, 0.06) * lw
                    cz = bz0 + (v + 0.5) * ld + rng.uniform(-0.06, 0.06) * ld
                    fw = lw * rng.uniform(0.52, 0.78)
                    fd = ld * rng.uniform(0.52, 0.78)
                    box = (cx - fw / 2, cz - fd / 2, cx + fw / 2, cz + fd / 2)
                    if any(intersects(box, ab, clear_m) for ab in occupied):
                        continue
                    cent = 1.0 - min(
                        1.0,
                        math.hypot(cx / max(1.0, width_m / 2), cz / max(1.0, depth_m / 2)),
                    )
                    floors = 1 + int(rng.random() * (2 + 5 * cent))
                    fillers.append({
                        "id": f"pcg_{len(fillers):04d}",
                        "x_m": round(cx, 2),
                        "z_m": round(cz, 2),
                        "w_m": round(fw, 2),
                        "d_m": round(fd, 2),
                        "floors": floors,
                        "h_m": round(floors * 3.5, 2),
                    })
    streets = {
        "xs": xs,
        "zs": zs,
        "width": street_w,
        "block_w": block_w,
        "block_d": block_d,
    }
    return fillers, streets


_SUBSEED_ALGORITHM = "mapcog.worldform.subseed-sha256/1"


def _derive_subseed(parent_seed: int, slot_id: str, preset_id: str) -> int:
    """Derive one sibling-order-independent signed-63-bit recipe seed."""
    digest = hashlib.sha256()
    digest.update(b"mapcog.worldform.subseed/1\0")
    digest.update(str(int(parent_seed)).encode("ascii"))
    digest.update(b"\0")
    digest.update(str(slot_id).encode("utf-8"))
    digest.update(b"\0")
    digest.update(str(preset_id).encode("utf-8"))
    return int.from_bytes(digest.digest()[:8], "big") & _MAX_I64


def _remap_graph_ref(value: Any, mapping: Mapping[str, str]) -> Any:
    """Remap only graph-node reference syntax, never labels or free-form text."""
    if not isinstance(value, str):
        return value
    prefix = ""
    raw = value
    if raw.startswith("node://"):
        prefix = "node://"
        raw = raw[len(prefix):]
    base, marker, suffix = raw.partition("#")
    mapped = _remap_id_string(base, mapping)
    if mapped == base and base not in mapping:
        return value
    return f"{prefix}{mapped}{marker}{suffix}" if marker else f"{prefix}{mapped}"


# Reference-bearing keys rewritten during child namespacing (not labels/descriptions).
# Includes structured owner/reference keys (building_id, room_id, …) so composed
# children never retain pre-namespace ids like ``bld_teahouse`` under ``city_core__``.
# ``crosses`` / ``serves`` are plate semantic refs (bridge→stream, path→building)
# and must rewrite with the @s child so namespaced targets resolve.
_NAMESPACE_REF_KEYS = frozenset({
    "id",
    "semantic_owner",
    "room_id",
    "building_id",
    "wall_id",
    "opening_id",
    "from_door",
    "to_door",
    "owner",
    "parent",
    "parent_id",
    "host_id",
    "container_id",
    "anchor_id",
    "target_id",
    "level_id",
    "detail_leaf_id",
    "detail_building_id",
    "crosses",
    "serves",
    # Equivalents sometimes used for the same semantic edges
    "crosses_id",
    "serves_id",
    "serves_building",
    "bridge_crosses",
    "path_serves",
})


def _remap_id_string(value: str, mapping: Mapping[str, str]) -> str:
    """Exact or longest-prefix id rewrite using old→namespaced node mapping.

    Prefix matches require a boundary (``_``, ``__``, ``#``, ``/``) so
    ``room_tea`` does not rewrite ``room_teahouse``.
    """
    if not value or not mapping:
        return value
    if value in mapping:
        return mapping[value]
    best_old = ""
    best_new = ""
    for old, new in mapping.items():
        if len(old) <= len(best_old):
            continue
        if not value.startswith(old):
            continue
        if len(value) == len(old):
            best_old, best_new = old, new
            continue
        boundary = value[len(old)]
        if boundary in {"_", "#", "/"}:
            best_old, best_new = old, new
    if best_old:
        return best_new + value[len(best_old):]
    return value


def _rewrite_namespace_refs(obj: Any, mapping: Mapping[str, str]) -> Any:
    """Recursively rewrite reference-bearing keys; leave labels/desc untouched."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for key, val in obj.items():
            if key in _NAMESPACE_REF_KEYS and isinstance(val, str):
                out[key] = _remap_id_string(val, mapping)
            elif key in {"from", "to"} and isinstance(val, str):
                # Edge endpoints (and any nested from/to) use graph-ref syntax.
                out[key] = _remap_graph_ref(val, mapping)
            elif key in {"children", "features"} and isinstance(val, list):
                out[key] = [
                    mapping.get(str(item), str(item)) if not isinstance(item, (dict, list))
                    else _rewrite_namespace_refs(item, mapping)
                    for item in val
                ]
            else:
                out[key] = _rewrite_namespace_refs(val, mapping)
        return out
    if isinstance(obj, list):
        return [_rewrite_namespace_refs(item, mapping) for item in obj]
    return obj


def _namespace_child_world(
    child_world: Mapping[str, Any],
    *,
    embedded_root_id: str,
    origin_uu: Mapping[str, int],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, str]]:
    """Namespace and rebase a compiled child graph for deterministic composition.

    Builds the complete old→namespaced node id mapping, then recursively rewrites
    reference-bearing keys in nodes/payloads/meta/structures/entities/walls/
    openings and edge portal metadata. Free-form labels/descriptions are left
    unchanged.
    """
    old_root = str(child_world.get("root") or "")
    source_nodes = child_world.get("nodes") or {}
    if old_root not in source_nodes:
        raise WorldFormError("MCG-E-COMPOSE-001", "composed child has no valid root")
    mapping: dict[str, str] = {}
    for old_id in source_nodes:
        old = str(old_id)
        mapping[old] = (
            embedded_root_id if old == old_root else f"{embedded_root_id}__{old}"
        )
    if len(set(mapping.values())) != len(mapping):
        raise WorldFormError("MCG-E-COMPOSE-002", "composed child namespace collided")

    nodes: dict[str, Any] = {}
    for old_id, source in source_nodes.items():
        old = str(old_id)
        new_id = mapping[old]
        node = _rewrite_namespace_refs(copy.deepcopy(source), mapping)
        node["id"] = new_id
        if old == old_root:
            node["frame"] = {
                "origin_uu": {
                    "x": int(origin_uu["x"]),
                    "y": int(origin_uu.get("y", 0)),
                    "z": int(origin_uu["z"]),
                },
                "rot_quarter": int((node.get("frame") or {}).get("rot_quarter", 0)),
            }
        if str(node.get("kind") or "") == "room":
            payload = node.get("payload")
            if isinstance(payload, dict) and isinstance(payload.get("env"), dict):
                payload["env"]["id"] = new_id
        nodes[new_id] = node

    edges: list[dict[str, Any]] = []
    for source_edge in child_world.get("edges") or []:
        edge = _rewrite_namespace_refs(copy.deepcopy(source_edge), mapping)
        edge["from"] = _remap_graph_ref(edge.get("from"), mapping)
        edge["to"] = _remap_graph_ref(edge.get("to"), mapping)
        edges.append(edge)
    return nodes, edges, mapping


def _build_parent_map(nodes: Mapping[str, Any], root: Optional[str] = None) -> dict[str, str]:
    """Authoritative parent map from features/children (not the edge list).

    Covers root features/children, building levels/units/rooms, and nested nodes.
    First declared parent wins when a node appears under multiple parents.
    """
    parent: dict[str, str] = {}
    for nid, node in nodes.items():
        if not isinstance(node, dict):
            continue
        sid = str(nid)
        for key in ("children", "features"):
            for child in node.get(key) or []:
                cid = str(child)
                if cid and cid not in parent:
                    parent[cid] = sid
    return parent


def _ancestor_ids(node_id: str, parent: Mapping[str, str]) -> list[str]:
    """Ordered ancestors from nearest parent to root (excludes self)."""
    out: list[str] = []
    seen: set[str] = set()
    cur = str(node_id)
    while cur in parent and cur not in seen:
        seen.add(cur)
        p = parent[cur]
        out.append(p)
        cur = p
    return out


def _is_building_node(node: Mapping[str, Any]) -> bool:
    """True for building-scale map nodes (floorplan / building kind)."""
    scale = str(node.get("scale") or "")
    kind = str(node.get("kind") or "")
    kid = str(node.get("kind_id") or "")
    if scale == "floorplan":
        return True
    if kind == "building":
        return True
    if kid.startswith("building."):
        return True
    return False


def audit_referential_integrity(world: Mapping[str, Any]) -> dict[str, Any]:
    """Exhaustive referential-integrity counts for composed/nested worlds.

    Returns stale owner/room/building/wall/door reference counts, true owner
    containment violations (self or actual ancestor — not merely existence),
    edge endpoint missing_node counts, portal door endpoint-room membership,
    crosses/serves resolution, and id collisions. Zero stale is the gate for
    @v and composites.

    ``building_id`` is audited independently so stale pre-namespace values
    cannot hide behind ``stale_total=0``. Portal ``from_door``/``to_door`` must
    belong to the correct endpoint room — global existence alone is not enough.
    """
    nodes = world.get("nodes") or {}
    node_ids = {str(k) for k in nodes}
    parent = _build_parent_map(nodes, str(world.get("root") or "") or None)
    stale = {
        "semantic_owner": 0,
        "room_id": 0,
        "building_id": 0,
        "wall_id": 0,
        "opening_id": 0,
        "from_door": 0,
        "to_door": 0,
        "owner_invariant": 0,
        "owner_containment": 0,
        "id_collisions": 0,
        "missing_node": 0,
        "edge_endpoint": 0,
        "portal_door_endpoint": 0,
        "crosses": 0,
        "serves": 0,
    }
    examples: list[str] = []

    # Collect emitted wall/opening ids per room for local resolution.
    room_walls: dict[str, set[str]] = {}
    room_openings: dict[str, set[str]] = {}
    all_wall_ids: set[str] = set()
    all_opening_ids: set[str] = set()
    structure_ids: list[str] = []
    for nid, node in nodes.items():
        if not isinstance(node, dict):
            continue
        env = ((node.get("payload") or {}).get("env") or {})
        wset: set[str] = set()
        oset: set[str] = set()
        for wall in env.get("walls") or []:
            if not isinstance(wall, dict):
                continue
            wid = str(wall.get("id") or "")
            if wid:
                wset.add(wid)
                all_wall_ids.add(wid)
            for op in wall.get("openings") or []:
                if isinstance(op, dict) and op.get("id"):
                    oid = str(op["id"])
                    oset.add(oid)
                    all_opening_ids.add(oid)
        room_walls[str(nid)] = wset
        room_openings[str(nid)] = oset
        for st in env.get("structures") or []:
            if isinstance(st, dict) and st.get("id"):
                structure_ids.append(str(st["id"]))

    # Structure id collisions across the whole world (global uniqueness gate).
    from collections import Counter as _Counter
    scounts = _Counter(structure_ids)
    stale["id_collisions"] = sum(1 for _k, v in scounts.items() if v > 1)

    def _note(kind: str, msg: str) -> None:
        stale[kind] = stale.get(kind, 0) + 1
        if len(examples) < 24:
            examples.append(f"{kind}: {msg}")

    def _enclosing_building(room_id: str) -> Optional[str]:
        for anc in _ancestor_ids(room_id, parent):
            n = nodes.get(anc)
            if isinstance(n, dict) and _is_building_node(n):
                return anc
        return None

    def _check_node_owner(nid: str, so: Any) -> None:
        """Owner must be self or an actual containing ancestor (schema-permitted)."""
        if so is None:
            return
        so_s = str(so)
        if so_s == str(nid):
            return
        if so_s not in node_ids:
            _note("semantic_owner", f"node {nid} owner {so_s}")
            return
        # Exists but not a container ancestor → containment violation
        # (e.g. room owned by unrelated valley river).
        ancestors = set(_ancestor_ids(str(nid), parent))
        if so_s not in ancestors:
            _note("owner_containment", f"node {nid} owner {so_s} not ancestor")
            _note("owner_invariant", f"node {nid} owner {so_s} not ancestor")

    def _check_nested_owner(obj_kind: str, obj_id: Any, owner: Any, room_id: str) -> None:
        if owner is None:
            return
        so_s = str(owner)
        if so_s != str(room_id):
            # Structures/entities/walls/openings must equal enclosing room.
            if so_s not in node_ids:
                _note("semantic_owner", f"{obj_kind} {obj_id} owner {so_s}")
            else:
                _note(
                    "owner_containment",
                    f"{obj_kind} {obj_id} owner {so_s} != enclosing room {room_id}",
                )
                _note(
                    "semantic_owner",
                    f"{obj_kind} {obj_id} owner {so_s} != {room_id}",
                )

    def _check_building_id(obj_kind: str, obj_id: Any, bid: Any, room_id: str) -> None:
        if bid is None:
            return
        bid_s = str(bid)
        if bid_s not in node_ids:
            _note("building_id", f"{obj_kind} {obj_id} building_id {bid_s}")
            return
        # Must be the enclosing building ancestor of the room (or self if building).
        expected = _enclosing_building(str(room_id))
        if expected is None:
            # Room has no building ancestor; ref must still be an ancestor building node.
            ancestors = set(_ancestor_ids(str(room_id), parent)) | {str(room_id)}
            bnode = nodes.get(bid_s)
            if bid_s not in ancestors or not (
                isinstance(bnode, dict) and _is_building_node(bnode)
            ):
                _note(
                    "building_id",
                    f"{obj_kind} {obj_id} building_id {bid_s} not enclosing building",
                )
            return
        if bid_s != expected:
            # Allow any ancestor building (multi-level nests), not unrelated buildings.
            ancestors = set(_ancestor_ids(str(room_id), parent))
            bnode = nodes.get(bid_s)
            if bid_s not in ancestors or not (
                isinstance(bnode, dict) and _is_building_node(bnode)
            ):
                _note(
                    "building_id",
                    f"{obj_kind} {obj_id} building_id {bid_s} != enclosing {expected}",
                )

    for nid, node in nodes.items():
        if not isinstance(node, dict):
            continue
        sid = str(nid)
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        _check_node_owner(sid, meta.get("semantic_owner"))
        # Room/building-level building_id must resolve to enclosing building ancestor.
        if meta.get("building_id") is not None:
            _check_building_id("node", sid, meta.get("building_id"), sid)

        payload = node.get("payload")
        if not isinstance(payload, dict):
            continue
        env = payload.get("env") if isinstance(payload.get("env"), dict) else {}
        for st in env.get("structures") or []:
            if not isinstance(st, dict):
                continue
            sm = st.get("meta") if isinstance(st.get("meta"), dict) else {}
            _check_nested_owner("structure", st.get("id"), sm.get("semantic_owner"), sid)
            rid = sm.get("room_id")
            if rid is not None and str(rid) != sid:
                if str(rid) not in node_ids:
                    _note("room_id", f"structure {st.get('id')} room_id {rid}")
                else:
                    _note("room_id", f"structure {st.get('id')} room_id {rid} != {sid}")
            if sm.get("building_id") is not None:
                _check_building_id("structure", st.get("id"), sm.get("building_id"), sid)
        for ent in payload.get("entities") or []:
            if not isinstance(ent, dict):
                continue
            em = ent.get("meta") if isinstance(ent.get("meta"), dict) else {}
            _check_nested_owner("entity", ent.get("id"), em.get("semantic_owner"), sid)
            rid = em.get("room_id")
            if rid is not None and str(rid) != sid:
                _note("room_id", f"entity {ent.get('id')} room_id {rid} != {sid}")
            if em.get("building_id") is not None:
                _check_building_id("entity", ent.get("id"), em.get("building_id"), sid)
        for wall in env.get("walls") or []:
            if not isinstance(wall, dict):
                continue
            wm = wall.get("meta") if isinstance(wall.get("meta"), dict) else {}
            _check_nested_owner("wall", wall.get("id"), wm.get("semantic_owner"), sid)
            rid = wm.get("room_id")
            if rid is not None and str(rid) != sid:
                _note("room_id", f"wall {wall.get('id')} room_id {rid} != {sid}")
            if wm.get("building_id") is not None:
                _check_building_id("wall", wall.get("id"), wm.get("building_id"), sid)
            for op in wall.get("openings") or []:
                if not isinstance(op, dict):
                    continue
                om = op.get("meta") if isinstance(op.get("meta"), dict) else {}
                _check_nested_owner("opening", op.get("id"), om.get("semantic_owner"), sid)
                rid = om.get("room_id")
                if rid is not None and str(rid) != sid:
                    _note("room_id", f"opening {op.get('id')} room_id {rid} != {sid}")
                wid = om.get("wall_id")
                if wid is not None and str(wid) not in room_walls.get(sid, set()):
                    _note("wall_id", f"opening {op.get('id')} wall_id {wid}")
                if om.get("building_id") is not None:
                    _check_building_id(
                        "opening", op.get("id"), om.get("building_id"), sid
                    )

    def _edge_endpoint_base(ref: Any) -> str:
        """Strip graph-ref decorations (#slot, @anchor) to the node id base."""
        s = str(ref or "")
        if not s:
            return s
        # graph refs may be ``node``, ``node#slot``, ``node@anchor``
        for sep in ("#", "@"):
            if sep in s:
                s = s.split(sep, 1)[0]
        return s

    for edge in world.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        meta = edge.get("meta") if isinstance(edge.get("meta"), dict) else {}
        fa_raw, ta_raw = edge.get("from"), edge.get("to")
        fa, ta = str(fa_raw or ""), str(ta_raw or "")
        fa_base, ta_base = _edge_endpoint_base(fa_raw), _edge_endpoint_base(ta_raw)
        # Every graph edge from/to must resolve to an existing node.
        if fa_base and fa_base not in node_ids:
            _note("missing_node", f"edge from {fa}")
            _note("edge_endpoint", f"edge from {fa}")
        if ta_base and ta_base not in node_ids:
            _note("missing_node", f"edge to {ta}")
            _note("edge_endpoint", f"edge to {ta}")
        fd, td = meta.get("from_door"), meta.get("to_door")
        # Portal doors must belong to the correct endpoint room (not merely
        # exist globally). A real door from an unrelated room fails.
        if fd is not None:
            fd_s = str(fd)
            in_from = fd_s in room_openings.get(fa_base, set())
            if not in_from:
                _note("from_door", f"edge {fa}->{ta} from_door {fd}")
                if fd_s in all_opening_ids:
                    _note(
                        "portal_door_endpoint",
                        f"from_door {fd} not in from-room {fa_base}",
                    )
                else:
                    _note("missing_node", f"from_door {fd}")
        if td is not None:
            td_s = str(td)
            in_to = td_s in room_openings.get(ta_base, set())
            if not in_to:
                _note("to_door", f"edge {fa}->{ta} to_door {td}")
                if td_s in all_opening_ids:
                    _note(
                        "portal_door_endpoint",
                        f"to_door {td} not in to-room {ta_base}",
                    )
                else:
                    _note("missing_node", f"to_door {td}")

    # Node meta crosses/serves (and equivalents) must resolve after namespacing.
    _SEMANTIC_REF_KEYS = (
        "crosses", "serves", "crosses_id", "serves_id",
        "serves_building", "bridge_crosses", "path_serves",
    )
    for nid, node in nodes.items():
        if not isinstance(node, dict):
            continue
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        for key in _SEMANTIC_REF_KEYS:
            val = meta.get(key)
            if val is None:
                continue
            val_s = str(val)
            if val_s and val_s not in node_ids:
                cat = "crosses" if "cross" in key else "serves"
                _note(cat, f"node {nid} {key}={val_s}")
                _note("missing_node", f"node {nid} {key}={val_s}")

    stale["examples"] = examples
    stale["nodes"] = len(nodes)
    stale["stale_total"] = sum(
        v for k, v in stale.items()
        if k not in {"examples", "nodes", "stale_total"} and isinstance(v, int)
    )
    return stale


def _synthesize_detail_level(
    nodes: dict[str, Any], building_id: str, detail_leaf_id: str
) -> str:
    """Insert an explicit level between a legacy flat building and its rooms."""
    building = nodes.get(building_id)
    if not isinstance(building, dict):
        raise WorldFormError(
            "MCG-E-COMPOSE-003", f"detail building {building_id!r} is missing"
        )
    direct_rooms = [
        str(child) for child in building.get("children") or []
        if isinstance(nodes.get(str(child)), dict)
        and nodes[str(child)].get("kind") == "room"
    ]
    if detail_leaf_id not in direct_rooms:
        raise WorldFormError(
            "MCG-E-COMPOSE-004",
            f"detail leaf {detail_leaf_id!r} is not in {building_id!r}",
        )
    level_id = f"{building_id}__level_0"
    if level_id in nodes:
        raise WorldFormError("MCG-E-COMPOSE-002", "detail level id collided")
    other_children = [
        str(child) for child in building.get("children") or []
        if str(child) not in direct_rooms
    ]
    level = {
        "id": level_id,
        "scale": "building_level",
        "kind": "map",
        "kind_id": "interior_space.level",
        "label": f"{building.get('label') or building_id} Level 0",
        "frame": {
            "origin_uu": {"x": 0, "y": 0, "z": 0},
            "rot_quarter": 0,
        },
        "footprint": copy.deepcopy(building.get("footprint") or {}),
        "children": direct_rooms,
        "meta": {"floor_id": "L0", "y_m": 0, "synthesized_by": COMPILER_VERSION},
    }
    building["children"] = [*other_children, level_id]
    nodes[level_id] = level
    return level_id


def _compile_composite_plate(plan: WorldPlan, scene: Mapping[str, Any]) -> dict[str, Any]:
    """Compile a pinned regional terrain recipe and namespaced child plates."""
    from .form.terrain import TerrainRegionError, generate_region_terrain

    root_id = plan.root.instance_id
    root_params = plan.root.param_dict()
    width_mm = int(root_params["width_mm"])
    depth_mm = int(root_params["depth_mm"])
    terrain_spec = dict(scene.get("terrain") or {})
    terrain_keys = {
        "tile_span_mm", "base_step_mm", "lod_levels", "base_elevation_mm",
        "relief_mm", "valley_depth_mm", "river_drop_mm", "river_segments",
        "river_bed_width_mm", "flood_half_width_mm", "settlement_clearance_mm",
    }
    terrain_kwargs = {
        key: int(terrain_spec[key]) for key in sorted(terrain_keys)
        if key in terrain_spec
    }
    try:
        terrain = generate_region_terrain(
            int(plan.seed), region_id=root_id, width_mm=width_mm,
            depth_mm=depth_mm, **terrain_kwargs,
        )
    except TerrainRegionError as exc:
        raise WorldFormError(exc.code, exc.message) from exc

    scale = str(scene.get("scale") or "regional")
    root_label = str(scene.get("label") or root_id)
    root_kind = "biome_region"
    root_desc = str(
        scene.get("desc")
        or _honest_catalog_desc(label=root_label, kind_id=root_kind, role="plate")
    )
    root_meta: dict[str, Any] = {
        "biome": str(terrain_spec.get("biome") or "temperate_forest"),
        "state": str(terrain_spec.get("state") or "default"),
        "rules": list(scene.get("rules") or []),
        "terrain_recipe_id": str(terrain_spec.get("recipe_id") or ""),
        "semantic_owner": root_id,
        "semantic_kind": "plate",
        "geometry": "catalog_proxy",
        "preset_id": plan.root.preset_id,
    }
    if isinstance(scene.get("meta"), dict):
        root_meta = {**copy.deepcopy(scene["meta"]), **root_meta}
    root_node: dict[str, Any] = {
        "id": root_id,
        "scale": scale,
        "kind": "map",
        "kind_id": root_kind,
        "label": root_label,
        "desc": root_desc,
        "frame": {"origin_uu": {"x": 0, "y": 0, "z": 0}, "rot_quarter": 0},
        "footprint": _footprint_display(_metres(width_mm), _metres(depth_mm), scale),
        "features": [],
        "children": [],
        "terrain": terrain,
        "meta": root_meta,
    }
    nodes: dict[str, Any] = {root_id: root_node}
    edges: list[dict[str, Any]] = []

    river = terrain["river"]
    river_points = list(river["points"])
    min_x = min(int(point["x_mm"]) for point in river_points)
    max_x = max(int(point["x_mm"]) for point in river_points)
    min_z = min(int(point["z_mm"]) for point in river_points)
    max_z = max(int(point["z_mm"]) for point in river_points)
    river_id = f"{root_id}__river"
    river_w = max_x - min_x + int(river["bed_width_mm"])
    river_d = max_z - min_z + int(river["bed_width_mm"])
    middle = river_points[len(river_points) // 2]
    river_label = "Valley River"
    river_kind = "waterway"
    nodes[river_id] = {
        "id": river_id,
        "scale": scale,
        "kind": "feature",
        "kind_id": river_kind,
        "label": river_label,
        "desc": _honest_catalog_desc(
            label=river_label, kind_id=river_kind, shape="polyline", role="feature",
        ),
        "frame": {
            "origin_uu": {
                "x": (min_x + max_x) // 2,
                "y": int(middle["elevation_mm"]),
                "z": (min_z + max_z) // 2,
            },
            "rot_quarter": 0,
        },
        "footprint": _footprint_display(_metres(river_w), _metres(river_d), scale),
        "polyline_mm": river_points,
        "flood_corridor": copy.deepcopy(terrain["flood_corridor"]),
        "meta": {
            "bed_width_mm": int(river["bed_width_mm"]),
            "semantic_owner": river_id,
            "semantic_kind": "feature",
            "geometry": {
                "class": "water_channel",
                "draw": "long_water_channel",
                "shape": "polyline",
            },
        },
    }
    route_id = f"{root_id}__regional_route"
    route_label = "Regional Access"
    route_kind = "path.road"
    nodes[route_id] = {
        "id": route_id,
        "scale": scale,
        "kind": "feature",
        "kind_id": route_kind,
        "label": route_label,
        "desc": _honest_catalog_desc(
            label=route_label, kind_id=route_kind, shape="path", role="feature",
        ),
        "frame": {"origin_uu": {"x": 0, "y": 0, "z": 0}, "rot_quarter": 0},
        "meta": {
            "semantic_owner": route_id,
            "semantic_kind": "feature",
            "geometry": {
                "class": "road_extent",
                "draw": "road_ribbon",
                "shape": "path",
            },
        },
    }
    root_node["features"] = [river_id, route_id]
    edges.append({"rel": "water", "from": root_id, "to": river_id})

    sockets = {
        str(row["id"]): row for row in terrain.get("settlement_sockets") or []
    }
    composition: list[dict[str, Any]] = []
    detail_leaf_id: Optional[str] = None
    zoom_targets: list[str] = [root_id]
    overlay_consumed = False
    total_fillers = 0
    total_levels = 0
    for include in scene.get("includes") or []:
        child_preset = str(include.get("preset") or "")
        child_id = str(include.get("id") or "")
        if child_preset not in _SCENES or not _is_plate(child_preset):
            raise WorldFormError(
                "MCG-E-COMPOSE-005", f"invalid included plate {child_preset!r}"
            )
        socket_id = str(include.get("socket") or "")
        socket = sockets.get(socket_id)
        if socket is None:
            raise WorldFormError(
                "MCG-E-COMPOSE-006", f"unknown terrain socket {socket_id!r}"
            )
        child_dims = tuple(int(value) for value in _SCENES[child_preset]["dimensions_mm"])
        child_x = int(socket["x_mm"])
        child_z = int(socket["z_mm"])
        if (abs(child_x) * 2 + child_dims[0] > width_mm
                or abs(child_z) * 2 + child_dims[1] > depth_mm):
            raise WorldFormError(
                "MCG-E-COMPOSE-007", f"included plate {child_id!r} leaves region bounds"
            )
        child_seed = _derive_subseed(plan.seed, child_id, child_preset)
        use_overlay = not overlay_consumed and str(include.get("role")) == "focus_detail"
        child_plan = WorldPlan(
            seed=child_seed,
            catalog_hash=_CATALOG_HASH,
            root=Invocation(
                family="scene", preset_id=child_preset, instance_id=child_id,
                params=_params(
                    width_mm=child_dims[0], depth_mm=child_dims[1],
                    height_mm=child_dims[2],
                ),
            ),
            statics=plan.statics if use_overlay else (),
            actors=plan.actors if use_overlay else (),
            camera=plan.camera if use_overlay else None,
        )
        child_doc = _compile_plate(child_plan)["world"]
        child_nodes, child_edges, mapping = _namespace_child_world(
            child_doc,
            embedded_root_id=child_id,
            origin_uu={
                "x": child_x,
                "y": int(socket.get("elevation_mm", 0)),
                "z": child_z,
            },
        )
        overlap = sorted(set(nodes) & set(child_nodes))
        if overlap:
            raise WorldFormError(
                "MCG-E-COMPOSE-002", f"composed node collision: {', '.join(overlap)}"
            )
        nodes.update(child_nodes)
        edges.extend(child_edges)
        root_node["children"].append(child_id)
        edges.extend([
            {"rel": "contains", "from": root_id, "to": child_id},
            {"rel": "road", "from": child_id, "to": route_id},
        ])
        detail_building_old = str(include.get("detail_building") or "")
        detail_leaf_old = str(include.get("detail_leaf") or "")
        detail_level_id = None
        if detail_building_old and detail_leaf_old:
            detail_building_id = mapping.get(detail_building_old)
            detail_leaf = mapping.get(detail_leaf_old)
            if detail_building_id is None or detail_leaf is None:
                raise WorldFormError(
                    "MCG-E-COMPOSE-008", "declared detail path is absent from child"
                )
            detail_level_id = _synthesize_detail_level(
                nodes, detail_building_id, detail_leaf
            )
            detail_leaf_id = detail_leaf
            zoom_targets.extend([
                child_id, detail_building_id, detail_level_id, detail_leaf,
            ])
            total_levels += 1
        child_meta = child_doc.get("meta") or {}
        total_fillers += int(child_meta.get("pcg_fillers") or 0)
        total_levels += int(child_meta.get("levels") or 0)
        composition.append({
            "slot_id": child_id,
            "preset_id": child_preset,
            "seed": child_seed,
            "socket_id": socket_id,
            "root_id": child_id,
            "detail_leaf_id": detail_leaf_id if use_overlay else None,
        })
        overlay_consumed = overlay_consumed or use_overlay

    if not composition or detail_leaf_id is None:
        raise WorldFormError(
            "MCG-E-COMPOSE-009", "regional recipe requires an explicit detail leaf"
        )
    if (plan.statics or plan.actors or plan.camera) and not overlay_consumed:
        raise WorldFormError(
            "MCG-E-COMPOSE-010", "regional recipe has no focus target for overlays"
        )

    plan_digest = _sha256_text(canonical_text(plan))
    world = {
        "schema": TARGET_SCHEMA,
        "root": root_id,
        "nodes": nodes,
        "edges": edges,
        "meta": {
            "source": "worldform",
            "worldform_schema": PLAN_SCHEMA,
            "worldform_plan_sha256": plan_digest,
            "preset_catalog_sha256": _CATALOG_HASH,
            "compiler": COMPILER_VERSION,
            "seed": plan.seed,
            "shell": "plate",
            "authoring_scale": scale,
            "pcg_fillers": total_fillers,
            "levels": total_levels,
            "terrain_algorithm": terrain["algorithm"],
            "terrain_digest_sha256": terrain["summary"]["terrain_digest_sha256"],
            "terrain_recipe_id": str(terrain_spec.get("recipe_id") or ""),
            "subseed_algorithm": _SUBSEED_ALGORITHM,
            "composed": composition,
            "detail_leaf_id": detail_leaf_id,
            "zoom_targets": list(dict.fromkeys(zoom_targets)),
            "units": "integer millimetres in plan; t2pv micro-units in worldgraph",
        },
    }
    return {"world": world}


def _structure_ids_of_preset(preset_id: str) -> set[str]:
    scene = _SCENES.get(preset_id) or {}
    return {str(row["id"]) for row in (scene.get("structures") or []) if row.get("id")}


def _nested_anchor_ids(preset_id: str) -> set[str]:
    """All addressable ids a plate/room recipe may expose for placement anchors.

    Structure ids that repeat across rooms are *not* bare-addressable: only the
    room-qualified form ``{room_id}_{struct_id}`` is accepted (no silent first match).
    """
    scene = _SCENES.get(preset_id) or {}
    ids: set[str] = set(_structure_ids_of_preset(preset_id))
    for feat in scene.get("features") or []:
        fid = str(feat.get("id") or "")
        if fid:
            ids.add(fid)

    struct_owners: dict[str, set[str]] = {}
    room_rows: list[tuple[str, str]] = []

    def _note_room(rid: str, rp: str) -> None:
        if not rid or not rp:
            return
        room_rows.append((rid, rp))
        for sid in _structure_ids_of_preset(rp):
            struct_owners.setdefault(sid, set()).add(rid)

    for bld in scene.get("buildings") or []:
        bid = str(bld.get("id") or "")
        if bid:
            ids.add(bid)
        for room in _iter_building_room_specs(bld):
            rid = str(room.get("id") or "")
            if rid:
                ids.add(rid)
            _note_room(rid, str(room.get("preset") or ""))

    # Room-qualified anchors always. Bare structure ids remain parse-addressable
    # for backward-compatible city/micro forms (tt/dk/lg), but repeated kit
    # furniture is also exported under room-qualified ids so room B is exact.
    # When a structure id collides across rooms, only the namespaced form is
    # considered uniquely addressable at partition time (MCG-E-REF-006).
    for rid, rp in room_rows:
        for sid in _structure_ids_of_preset(rp):
            ids.add(_namespace_structure_id(rid, sid))
            # Bare id stays listed for unique kit aliases; ambiguous ones fail
            # closed in _pick_overlay_room via multi-owner detection.
            ids.add(sid)

    for include in scene.get("includes") or []:
        child = str(include.get("preset") or "")
        if child:
            ids |= _nested_anchor_ids(child)
        for key in ("detail_building", "detail_leaf", "id"):
            val = str(include.get(key) or "")
            if val:
                ids.add(val)
    return ids


def _plate_room_catalog(scene: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Ordered room index for overlay routing (building recipe order).

    Traverses floors[].rooms and floors[].units[].rooms so nested modular
    units (apartment/suburb) participate in collision/namespace detection.
    """
    draft: list[dict[str, Any]] = []
    for bld in scene.get("buildings") or []:
        bid = str(bld.get("id") or "")
        room_specs = _iter_building_room_specs(bld)
        if not room_specs and bld.get("room_preset"):
            room_specs = [{
                "preset": bld.get("room_preset"),
                "id": f"{bid}_room" if bid else "room",
            }]
        for room in room_specs:
            rid = str(room.get("id") or "")
            rp = str(room.get("preset") or "")
            if not rid or not rp or rp not in _SCENES:
                continue
            local = _structure_ids_of_preset(rp)
            draft.append({
                "room_id": rid,
                "preset_id": rp,
                "building_id": bid,
                "local_structs": local,
            })
    rows: list[dict[str, Any]] = []
    for row in draft:
        rid = str(row["room_id"])
        local: set[str] = set(row["local_structs"])
        anchors = {rid, "room"}
        for sid in local:
            anchors.add(_namespace_structure_id(rid, sid))
            anchors.add(sid)
        rows.append({
            "room_id": rid,
            "preset_id": row["preset_id"],
            "building_id": row["building_id"],
            "anchors": anchors,
            "local_structs": local,
        })
    return rows


def _pick_overlay_room(
    ref: Optional[str],
    catalog: list[dict[str, Any]],
    *,
    fallback: Optional[str] = None,
    allow_ambiguous: bool = False,
) -> Optional[str]:
    """Choose the room that uniquely hosts the placement ref.

    Ambiguous bare kit anchors (e.g. practice_mat in two dojo rooms) do not
    silently resolve to the first match — callers must use room-qualified ids.
    """
    if not catalog:
        return fallback
    if not ref:
        return fallback or str(catalog[0]["room_id"])
    key = str(ref)
    # Exact room id
    for row in catalog:
        if key == row["room_id"]:
            return str(row["room_id"])
    # Prefer room-qualified / unique anchors. For bare ids that collide across
    # rooms, only room-qualified forms are unambiguous; bare first-match is
    # allowed only when allow_ambiguous=True (plate overlay partition keeps
    # city micro-anchors working). Exact room-B placement must use
    # ``{room_id}_{struct_id}``.
    matches = [str(row["room_id"]) for row in catalog if key in row["anchors"]]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        # Public compile fails closed on any multi-room anchor (bare kit ids
        # and non-unique aliases). Room-qualified / instance-namespaced forms
        # resolve to a single match above.
        local_hits = [
            str(row["room_id"])
            for row in catalog
            if key in (row.get("local_structs") or set())
        ]
        if not allow_ambiguous:
            hits = local_hits if len(local_hits) > 1 else matches
            sample = str(hits[-1])
            is_local = any(
                key in (row.get("local_structs") or set()) for row in catalog
            )
            hint = f"{sample}_{key}" if is_local else sample
            raise WorldFormError(
                "MCG-E-REF-006",
                f"ambiguous placement reference {key!r} matches rooms {hits}; "
                f"use a room-qualified id like {hint}",
            )
        return matches[0]
    # Prefix match: room_dojo_practice_b_practice_mat
    for row in catalog:
        rid = str(row["room_id"])
        prefix = rid + "_"
        if key.startswith(prefix):
            local = key[len(prefix):]
            if local in (row.get("local_structs") or set()) or local in row["anchors"]:
                return rid
    return fallback


def _partition_plate_overlays(
    plan: WorldPlan,
    catalog: list[dict[str, Any]],
) -> tuple[
    dict[str, list[Invocation]],
    dict[str, list[Invocation]],
    Optional[str],
]:
    """Route authored statics/actors/camera to rooms that own their anchors."""
    actors_by: dict[str, list[Invocation]] = {}
    statics_by: dict[str, list[Invocation]] = {}
    fallback = str(catalog[0]["room_id"]) if catalog else None

    def _room_for(item: Invocation) -> Optional[str]:
        place = item.placement
        ref = place.ref if place is not None and place.kind == "anchor" else None
        # Public partition is fail-closed: multi-room anchors raise MCG-E-REF-006.
        # Truly unique city/room aliases (e.g. tea_table) still resolve.
        return _pick_overlay_room(
            ref, catalog, fallback=fallback, allow_ambiguous=False,
        )

    for item in plan.actors:
        rid = _room_for(item)
        if rid is None:
            continue
        actors_by.setdefault(rid, []).append(item)
    for item in plan.statics:
        rid = _room_for(item)
        if rid is None:
            continue
        statics_by.setdefault(rid, []).append(item)

    cam_room: Optional[str] = None
    if plan.camera is not None:
        place = plan.camera.placement
        if place is not None and place.kind == "anchor":
            cam_room = _pick_overlay_room(
                place.ref, catalog, fallback=fallback, allow_ambiguous=False,
            )
        elif plan.camera.target:
            # Focus camera: host room of the named cast/static if present.
            target = str(plan.camera.target)
            bare = target[5:] if target.startswith("cast_") else target
            for rid, items in actors_by.items():
                if any(i.instance_id in (target, bare, f"cast_{bare}") for i in items):
                    cam_room = rid
                    break
            if cam_room is None:
                for rid, items in statics_by.items():
                    if any(i.instance_id == bare for i in items):
                        cam_room = rid
                        break
        if cam_room is None:
            # Prefer the busiest actor room so cast focus stays coherent.
            if actors_by:
                cam_room = max(actors_by.items(), key=lambda kv: len(kv[1]))[0]
            else:
                cam_room = fallback
    return actors_by, statics_by, cam_room


def _compile_plate(plan: WorldPlan) -> dict[str, Any]:
    """Expand a plate preset into a multi-scale t2pv construct."""
    scene = _SCENES[plan.root.preset_id]
    if scene.get("terrain") or scene.get("includes"):
        return _compile_composite_plate(plan, scene)
    root_id = plan.root.instance_id
    root_params = plan.root.param_dict()
    w_m = _metres(int(root_params["width_mm"]))
    d_m = _metres(int(root_params["depth_mm"]))
    plate_scale = str(scene.get("scale") or "provenance")
    # Prefer plan seed when set so !mc1:7 changes PCG layout.
    pcg_cfg = dict(scene.get("pcg") or {})
    if plan.seed:
        pcg_cfg["seed"] = int(plan.seed)
    kind_id = str(
        scene.get("kind_id")
        or (
            "settlement.city" if plate_scale == "city"
            else "settlement.neighborhood"
        )
    )
    root_label = str(scene.get("label") or root_id)
    root_desc = str(
        scene.get("desc")
        or _honest_catalog_desc(label=root_label, kind_id=kind_id, role="plate")
    )
    root_node: dict[str, Any] = {
        "id": root_id,
        "scale": plate_scale,
        "kind": "map",
        "kind_id": kind_id,
        "label": root_label,
        "desc": root_desc,
        "frame": {"origin_uu": {"x": 0, "y": 0, "z": 0}, "rot_quarter": 0},
        "footprint": _footprint_display(w_m, d_m, plate_scale),
        "features": [],
        "children": [],
    }
    root_meta: dict[str, Any] = {}
    if scene.get("meta"):
        root_meta.update(copy.deepcopy(scene["meta"]))
    root_meta["semantic_owner"] = root_id
    root_meta.setdefault("semantic_kind", "plate")
    root_meta.setdefault("geometry", "catalog_proxy")
    root_meta.setdefault("preset_id", plan.root.preset_id)
    root_node["meta"] = root_meta
    nodes: dict[str, Any] = {root_id: root_node}
    feature_ids: list[str] = []
    all_edges: list[dict[str, Any]] = []
    # Hierarchy is authoritative on nodes (root.features / children). Do not
    # also emit contains edges that duplicate membership, and never encode
    # root→feature membership as road/water (those become false radial lines).
    for feat in scene.get("features") or []:
        fid = str(feat["id"])
        feature_ids.append(fid)
        nodes[fid] = _feature_node(feat, scale=plate_scale)
        kid = str(feat.get("kind_id") or "")
        fmeta = feat.get("meta") if isinstance(feat.get("meta"), dict) else {}
        # Bridge crosses stream: nondrawable typed ref (not a water polyline).
        if "bridge" in kid:
            crosses = fmeta.get("crosses")
            if crosses:
                all_edges.append({
                    "rel": "ref", "from": fid, "to": str(crosses),
                    "meta": {"semantics": "crosses", "kind": "bridge_crosses_stream"},
                })
        # Access path → destination building: nondrawable serves/connects.
        serves = fmeta.get("serves")
        if serves:
            all_edges.append({
                "rel": "ref", "from": fid, "to": str(serves),
                "meta": {
                    "semantics": "serves",
                    "kind": "path_serves_building",
                    "connects": True,
                },
            })
    nodes[root_id]["features"] = feature_ids

    child_ids: list[str] = []
    occupied: list[tuple[float, float, float, float]] = []
    portal_count = 0
    level_count = 0
    # Route cast/statics/camera to rooms that own their furniture anchors
    # (city + &h@tt / &w@dk must land in tea/office kits, not the plate root).
    room_catalog = _plate_room_catalog(scene)
    actors_by_room, statics_by_room, camera_room = _partition_plate_overlays(
        plan, room_catalog,
    )
    has_routed = bool(actors_by_room or statics_by_room or camera_room)
    overlay_target: Optional[str] = camera_room or (
        next(iter([*actors_by_room.keys(), *statics_by_room.keys()]), None)
    )
    if overlay_target is None and room_catalog:
        overlay_target = str(room_catalog[0]["room_id"])

    def _payload_for(preset_id: str, room_id: str) -> dict[str, Any]:
        nonlocal overlay_target
        if overlay_target is None:
            overlay_target = room_id
        if has_routed:
            act = tuple(actors_by_room.get(room_id) or ())
            st = tuple(statics_by_room.get(room_id) or ())
            cam = plan.camera if (
                plan.camera is not None and room_id == camera_room
            ) else None
        else:
            # Legacy: dump all overlays into the first room encountered.
            hit = room_id == overlay_target
            act = plan.actors if hit else ()
            st = plan.statics if hit else ()
            cam = plan.camera if hit else None
        # Only namespace structure ids that collide across rooms on this plate.
        ambig = {
            sid for row in room_catalog
            for sid in (row.get('local_structs') or set())
            if sum(1 for r in room_catalog if sid in (r.get('local_structs') or set())) > 1
        }
        return _room_payload_from_preset(
            preset_id, room_id,
            extra_statics=st,
            actors=act,
            camera=cam,
            seed=plan.seed,
            namespace_ids=bool(ambig),
            namespace_only=ambig or None,
        )

    for bld in scene.get("buildings") or []:
        bid = str(bld["id"])
        child_ids.append(bid)
        pos = list(bld["pos_mm"])
        size = bld.get("size_mm") or [10000, 8000]
        use_modular = bool(bld.get("floors") or bld.get("modular")
                           or any((r.get("doors") or r.get("grid"))
                                  for r in (bld.get("rooms") or [])))
        if use_modular or bld.get("floors"):
            from .form.modular_building import ModularBuildError, assemble_building
            try:
                assembled = assemble_building(
                    bld,
                    scenes=_SCENES,
                    building_origin_mm=pos,
                    building_id=bid,
                    building_label=str(bld.get("label") or bid),
                    kind_id=str(bld.get("kind_id") or "building.residence"),
                    size_mm=list(size),
                    room_payload_fn=_payload_for,
                    seed=plan.seed,
                )
            except ModularBuildError as exc:
                raise WorldFormError(exc.code, str(exc)) from exc
            nodes.update(assembled["nodes"])
            all_edges.extend(assembled["edges"])
            # Containment lives on root.children / building.children only.
            occupied.extend(assembled["occupied"])
            portal_count += int(assembled.get("portals") or 0)
            level_count += int(assembled.get("levels") or 0)
            continue

        # Legacy flat rooms under building (no portal law)
        bw = _metres(int(size[0]))
        bd = _metres(int(size[1]))
        room_specs = _building_rooms(bld)
        bld_label = str(bld.get("label") or bid)
        bld_kind = str(bld.get("kind_id") or "building.residence")
        bld_desc = str(
            bld.get("desc")
            or _honest_catalog_desc(
                label=bld_label, kind_id=bld_kind, role="building",
            )
        )
        bld_node: dict[str, Any] = {
            "id": bid,
            "scale": "floorplan",
            "kind": "map",
            "kind_id": bld_kind,
            "label": bld_label,
            "desc": bld_desc,
            "frame": {
                "origin_uu": {"x": int(pos[0]), "y": 0, "z": int(pos[1])},
                "rot_quarter": 0,
            },
            "footprint": {"shape": "rect", "w": bw, "d": bd},
            "children": [],
        }
        bld_meta: dict[str, Any] = {}
        if bld.get("meta"):
            bld_meta.update(copy.deepcopy(bld["meta"]))
        bld_meta["semantic_owner"] = bid
        bld_meta.setdefault("semantic_kind", "building")
        bld_meta.setdefault("geometry", "catalog_proxy")
        bld_node["meta"] = bld_meta
        room_child_ids: list[str] = []
        for room_spec in room_specs:
            room_preset = str(room_spec["preset"])
            room_id = str(room_spec.get("id") or f"{bid}_room")
            origin = room_spec.get("origin_mm") or [0, 0]
            if overlay_target is None:
                overlay_target = room_id
            payload = _payload_for(room_preset, room_id)
            preset_scene = _SCENES[room_preset]
            room_dims = preset_scene["dimensions_mm"]
            room_label = str(
                room_spec.get("label") or preset_scene.get("label") or room_id
            )
            room_desc = str(
                room_spec.get("desc")
                or preset_scene.get("desc")
                or room_label
            )
            room_kind = str(
                room_spec.get("kind_id")
                or preset_scene.get("kind_id")
                or "interior_space.room"
            )
            room_node: dict[str, Any] = {
                "id": room_id,
                "scale": "room",
                "kind": "room",
                "kind_id": room_kind,
                "label": room_label,
                "desc": room_desc,
                "frame": {
                    "origin_uu": {
                        "x": int(origin[0]),
                        "y": 0,
                        "z": int(origin[1]),
                    },
                    "rot_quarter": 0,
                },
                "footprint": {
                    "shape": "rect",
                    "w": _metres(int(room_dims[0])),
                    "d": _metres(int(room_dims[1])),
                },
                "payload": payload,
            }
            room_meta: dict[str, Any] = {}
            if preset_scene.get("meta"):
                room_meta.update(copy.deepcopy(preset_scene["meta"]))
            if room_spec.get("meta"):
                room_meta.update(copy.deepcopy(room_spec["meta"]))
            room_meta["semantic_owner"] = room_id
            room_meta.setdefault("semantic_kind", "room")
            room_meta.setdefault("geometry", "catalog_proxy")
            room_meta.setdefault("preset_id", room_preset)
            room_meta.setdefault("building_id", bid)
            room_node["meta"] = room_meta
            nodes[room_id] = room_node
            room_child_ids.append(room_id)
            # Hierarchy: building.children only (no duplicate contains edge).
        bld_node["children"] = room_child_ids
        nodes[bid] = bld_node
        # Hierarchy: root.children only (no duplicate contains edge).
        cx, cz = _metres(int(pos[0])), _metres(int(pos[1]))
        occupied.append((cx - bw / 2, cz - bd / 2, cx + bw / 2, cz + bd / 2))

    nodes[root_id]["children"] = child_ids

    if (plan.statics or plan.actors or plan.camera) and overlay_target is None:
        raise WorldFormError(
            "MCG-E-PLATE-001",
            "plate has no room_preset to host authored statics/actors/camera",
        )

    # Parks / open features also occupy land
    for feat in scene.get("features") or []:
        if "park" in str(feat.get("kind_id") or "") or "plaza" in str(
                feat.get("kind_id") or ""
        ) or "park" in str(feat.get("label") or "").lower():
            pos = feat["pos_mm"]
            size = feat.get("size_mm") or [20000, 20000]
            cx, cz = _metres(int(pos[0])), _metres(int(pos[1]))
            bw, bd = _metres(int(size[0])), _metres(int(size[1]))
            occupied.append((cx - bw / 2, cz - bd / 2, cx + bw / 2, cz + bd / 2))

    # PCG: prefer road-parcel law when paths exist; else classic block fill
    pcg_count = 0
    if pcg_cfg:
        from .form.road_parcel import parcelize, paths_from_features
        network = paths_from_features(list(scene.get("features") or []))
        if network.paths:
            parcel = parcelize(
                width_m=w_m,
                depth_m=d_m,
                network=network,
                occupied=occupied,
                seed=int(pcg_cfg.get("seed", plan.seed or 7)),
                lot_w=float(pcg_cfg.get("block_w_m", 28)),
                lot_d=float(pcg_cfg.get("block_d_m", 22)),
                density=float(pcg_cfg.get("density", 0.75)),
                clear_m=float(pcg_cfg.get("clear_m", 8)),
            )
            fillers = parcel["fillers"]
            streets = parcel["streets"]
            # Path geometry is already on feature nodes; do not emit
            # root→path membership as road edges (false radial spokes).
            _ = network.paths  # network still drives parcelization
        else:
            fillers, streets = _pcg_fillers(
                seed=int(pcg_cfg.get("seed", plan.seed or 7)),
                density=float(pcg_cfg.get("density", 0.8)),
                width_m=w_m,
                depth_m=d_m,
                block_w=float(pcg_cfg.get("block_w_m", 56)),
                block_d=float(pcg_cfg.get("block_d_m", 44)),
                street_w=float(pcg_cfg.get("street_w_m", 10)),
                clear_m=float(pcg_cfg.get("clear_m", 12)),
                occupied=occupied,
            )
        nodes[root_id]["streets"] = streets
        for fill in fillers:
            fid = str(fill["id"])
            child_ids.append(fid)
            fill_label = f"Block {fid.split('_')[-1]}"
            fill_kind = "building.residence"
            fill_desc = _honest_catalog_desc(
                label=fill_label,
                kind_id=fill_kind,
                shape="rect",
                role="pcg_building",
            )
            nodes[fid] = {
                "id": fid,
                "scale": "floorplan",
                "kind": "map",
                "kind_id": fill_kind,
                "label": fill_label,
                "desc": fill_desc,
                "pcg": True,
                "floors": int(fill["floors"]),
                "height_m": float(fill["h_m"]),
                "frame": {
                    "origin_uu": {
                        "x": int(round(fill["x_m"] * 1000)),
                        "y": 0,
                        "z": int(round(fill["z_m"] * 1000)),
                    },
                    "rot_quarter": 0,
                },
                "footprint": {
                    "shape": "rect",
                    "w": float(fill["w_m"]),
                    "d": float(fill["d_m"]),
                },
                "children": [],
                "meta": {
                    "semantic_owner": fid,
                    "semantic_kind": "pcg_building",
                    "geometry": "catalog_proxy",
                    "pcg": True,
                    "floors": int(fill["floors"]),
                    "height_m": float(fill["h_m"]),
                    "shape": "rect",
                    "kind_id": fill_kind,
                },
            }
            pcg_count += 1
        nodes[root_id]["children"] = child_ids

    # Deterministic road/path network adjacency among path/bridge feature
    # nodes only (AABB touch/overlap). Never involve the plate root.
    def _feat_aabb_m(feat: Mapping[str, Any]) -> tuple[float, float, float, float]:
        pos = feat.get("pos_mm") or [0, 0]
        size = feat.get("size_mm") or [1000, 1000]
        cx, cz = _metres(int(pos[0])), _metres(int(pos[1]))
        bw, bd = _metres(int(size[0])), _metres(int(size[1]))
        return (cx - bw / 2, cz - bd / 2, cx + bw / 2, cz + bd / 2)

    def _aabb_touch(a: tuple[float, float, float, float],
                    b: tuple[float, float, float, float],
                    pad: float = 0.0) -> bool:
        # Exact touch/overlap (zero positive gap); pad reserved for float noise.
        return (a[0] - pad <= b[2] and a[2] + pad >= b[0]
                and a[1] - pad <= b[3] and a[3] + pad >= b[1])

    pathish = []
    for feat in scene.get("features") or []:
        kid = str(feat.get("kind_id") or "")
        if kid.startswith("path."):
            pathish.append(feat)
    seen_links: set[tuple[str, str]] = set()
    for i, fa in enumerate(pathish):
        for fb in pathish[i + 1:]:
            if _aabb_touch(_feat_aabb_m(fa), _feat_aabb_m(fb), pad=1e-9):
                a_id, b_id = str(fa["id"]), str(fb["id"])
                key = (a_id, b_id) if a_id < b_id else (b_id, a_id)
                if key in seen_links:
                    continue
                seen_links.add(key)
                all_edges.append({
                    "rel": "road", "from": a_id, "to": b_id,
                    "meta": {"kind": "network_link", "connects": True},
                })

    # Authoritative detail leaf: camera/actor overlay routing, then declared leaf.
    declared_detail = str(scene.get("detail_leaf") or "")
    if camera_room and camera_room in nodes:
        detail_leaf_id: Optional[str] = camera_room
    elif has_routed and overlay_target and overlay_target in nodes:
        detail_leaf_id = overlay_target
    elif declared_detail and declared_detail in nodes:
        detail_leaf_id = declared_detail
    elif overlay_target and overlay_target in nodes:
        detail_leaf_id = overlay_target
    else:
        detail_leaf_id = None

    zoom_targets: list[str] = [root_id]
    if detail_leaf_id:
        parent_found = False
        for bid in child_ids:
            bnode = nodes.get(bid)
            if not isinstance(bnode, dict):
                continue
            direct = [str(c) for c in (bnode.get("children") or [])]
            if detail_leaf_id in direct:
                zoom_targets.extend([bid, detail_leaf_id])
                parent_found = True
                break
            for lid in direct:
                lnode = nodes.get(lid)
                if not isinstance(lnode, dict):
                    continue
                nested = [str(c) for c in (lnode.get("children") or [])]
                if detail_leaf_id in nested:
                    zoom_targets.extend([bid, lid, detail_leaf_id])
                    parent_found = True
                    break
            if parent_found:
                break
        if not parent_found:
            zoom_targets.append(detail_leaf_id)

    plan_digest = _sha256_text(canonical_text(plan))
    meta: dict[str, Any] = {
        "source": "worldform",
        "worldform_schema": PLAN_SCHEMA,
        "worldform_plan_sha256": plan_digest,
        "preset_catalog_sha256": _CATALOG_HASH,
        "compiler": COMPILER_VERSION,
        "seed": plan.seed,
        "shell": "plate",
        "pcg_fillers": pcg_count,
        "declared_buildings": len(scene.get("buildings") or []),
        "portals": portal_count,
        "levels": level_count,
        "units": "integer millimetres in plan; t2pv micro-units in worldgraph",
    }
    if detail_leaf_id:
        meta["detail_leaf_id"] = detail_leaf_id
        meta["zoom_targets"] = list(dict.fromkeys(zoom_targets))
    if scene.get("meta"):
        meta["plate_meta"] = copy.deepcopy(scene["meta"])
    world = {
        "schema": TARGET_SCHEMA,
        "root": root_id,
        "nodes": nodes,
        "edges": all_edges,
        "meta": meta,
    }
    return {"world": world}


def _ensure_semantic_fields(
    obj: dict[str, Any],
    *,
    owner: str,
    role: str,
    kind_id_default: str = "",
    shape: str = "",
) -> None:
    """Fill missing id/label/desc/meta/owner/kind_id in place (authored first)."""
    oid = str(obj.get("id") or owner or role or "object")
    if not obj.get("id"):
        obj["id"] = oid
    label = str(obj.get("label") or oid)
    if not obj.get("label"):
        obj["label"] = label
    kid = str(obj.get("kind_id") or kind_id_default or "")
    if kid and not obj.get("kind_id"):
        obj["kind_id"] = kid
    if not obj.get("desc"):
        obj["desc"] = _honest_catalog_desc(
            label=label,
            kind_id=kid or f"{role}.unknown",
            shape=shape or str(obj.get("shape") or ""),
            role=role,
        )
    meta = obj.get("meta")
    if not isinstance(meta, dict):
        meta = {}
    else:
        meta = copy.deepcopy(meta)
    # Deterministic owner binding: overwrite stale pre-namespace refs (no setdefault).
    meta["semantic_owner"] = owner or oid
    meta.setdefault("semantic_kind", role)
    meta.setdefault("geometry", "catalog_proxy")
    if kid:
        meta.setdefault("kind_id", kid)
    obj["meta"] = meta


def enrich_construct_semantic_metadata(construct: dict[str, Any]) -> dict[str, Any]:
    """Deterministic postcompile semantic contract for every camera-renderable group.

    Applied inside ``compile_plan`` *before* construct hashing so all routes
    (room/plate/composite) share identical id/label/desc/meta/owner/kind_id
    guarantees without mutating bytes after hashes are taken.

    Preserves authored fields; synthesizes honest catalog-proxy fallbacks only
    when missing. Does not invent bespoke geometry claims.
    """
    world = construct.get("world")
    if not isinstance(world, dict):
        return construct
    nodes = world.get("nodes")
    if not isinstance(nodes, dict):
        return construct

    for nid, node in list(nodes.items()):
        if not isinstance(node, dict):
            continue
        kind = str(node.get("kind") or "")
        scale = str(node.get("scale") or "")
        is_pcg = bool(node.get("pcg"))
        if kind == "feature":
            role = "feature"
            kid_default = "utility.well"
        elif is_pcg:
            role = "pcg_building"
            kid_default = "building.residence"
        elif kind == "map" and scale == "floorplan":
            role = "building"
            kid_default = "building.residence"
        elif kind == "map" and scale == "building_level":
            role = "level"
            kid_default = "interior_space.level"
        elif kind == "room" or scale == "room":
            role = "room"
            kid_default = "interior_space.room"
        elif kind == "map":
            role = "plate"
            kid_default = str(node.get("kind_id") or "settlement.neighborhood")
        else:
            role = kind or "node"
            kid_default = str(node.get("kind_id") or "")
        _ensure_semantic_fields(
            node,
            owner=str(nid),
            role=role,
            kind_id_default=kid_default,
            shape=str((node.get("footprint") or {}).get("shape") or node.get("shape") or ""),
        )
        payload = node.get("payload")
        if not isinstance(payload, dict):
            continue
        env = payload.get("env")
        if isinstance(env, dict):
            for st in env.get("structures") or []:
                if isinstance(st, dict):
                    _ensure_semantic_fields(
                        st,
                        owner=str(nid),
                        role="structure",
                        kind_id_default=str(st.get("kind_id") or "prop.unknown"),
                        shape=str(st.get("shape") or ""),
                    )
            walls = env.get("walls")
            if isinstance(walls, list):
                env["walls"] = _enrich_walls(walls, room_id=str(nid))
        for ent in payload.get("entities") or []:
            if isinstance(ent, dict):
                _ensure_semantic_fields(
                    ent,
                    owner=str(nid),
                    role="entity",
                    kind_id_default=str(ent.get("kind_id") or "character.human"),
                )
                meta = ent.get("meta") if isinstance(ent.get("meta"), dict) else {}
                meta.setdefault("semantic", "character.human")
                ent["meta"] = meta
    return construct


def compile_plan(plan: WorldPlan) -> dict[str, Any]:
    """Purely expand a canonical plan into the authoritative t2pv construct."""
    if not isinstance(plan, WorldPlan):
        raise TypeError("plan must be a WorldPlan")
    plan = plan_from_dict(plan.to_dict())
    if _is_plate(plan.root.preset_id):
        construct = _compile_plate(plan)
    else:
        base = _base_statics(plan)
        base_ids = {item.instance_id for item in base}
        duplicates = sorted(base_ids & {item.instance_id for item in plan.statics})
        if duplicates:
            raise WorldFormError(
                "MCG-E-ID-003",
                f"authored id collides with scene preset expansion: {', '.join(duplicates)}",
            )
        statics = tuple(sorted([*base, *plan.statics], key=lambda item: item.instance_id))
        positions = _resolve_positions(plan.root, statics, plan.actors)
        _validate_bounds(plan, statics, plan.actors, positions)

        scene = _SCENES[plan.root.preset_id]
        root_params = plan.root.param_dict()
        room_id = plan.root.instance_id
        room_label = str(scene.get("label") or room_id)
        room_desc = str(scene.get("desc") or room_label)
        room_kind = str(scene.get("kind_id") or "interior_space.room")
        room_meta: dict[str, Any] = {}
        if isinstance(scene.get("meta"), dict):
            room_meta.update(copy.deepcopy(scene["meta"]))
        room_meta["semantic_owner"] = room_id
        room_meta.setdefault("semantic_kind", "room")
        room_meta.setdefault("geometry", "catalog_proxy")
        room_meta.setdefault("preset_id", plan.root.preset_id)
        env = {
            "id": room_id,
            "grid": {
                "width": _metres(int(root_params["width_mm"])),
                "depth": _metres(int(root_params["depth_mm"])),
            },
            "height": _metres(int(root_params["height_mm"])),
            "exterior": scene["exterior"],
            "walls": _enrich_walls(copy.deepcopy(scene["walls"]), room_id=room_id),
            "structures": [
                _structure(item, positions[item.instance_id], owner=room_id)
                for item in statics
            ],
        }
        actors = [
            _actor(item, positions[item.instance_id], owner=room_id)
            for item in plan.actors
        ]
        instances = {item.instance_id: item for item in [*statics, *plan.actors]}
        camera = _camera(plan, positions, instances)

        plan_digest = _sha256_text(canonical_text(plan))
        world = {
            "schema": TARGET_SCHEMA,
            "root": room_id,
            "nodes": {
                room_id: {
                    "id": room_id,
                    "scale": "room",
                    "kind": "room",
                    "kind_id": room_kind,
                    "label": room_label,
                    "desc": room_desc,
                    "frame": {
                        "origin_uu": {"x": 0, "y": 0, "z": 0},
                        "rot_quarter": 0,
                    },
                    "footprint": {
                        "shape": "rect",
                        "w": _metres(int(root_params["width_mm"])),
                        "d": _metres(int(root_params["depth_mm"])),
                    },
                    "payload": {"env": env, "entities": actors, "camera": camera},
                    "meta": room_meta,
                },
            },
            "edges": [],
            "meta": {
                "source": "worldform",
                "worldform_schema": PLAN_SCHEMA,
                "worldform_plan_sha256": plan_digest,
                "preset_catalog_sha256": _CATALOG_HASH,
                "compiler": COMPILER_VERSION,
                "seed": plan.seed,
                "shell": "room",
                "units": "integer millimetres in plan; t2pv micro-units in worldgraph",
            },
        }
        construct = {"world": world}

    # Centralized semantic contract for all routes (room/plate/composite).
    # Must run before hashing consumers (compile_text) so construct bytes are
    # enrichment-stable and identical across entry points.
    enrich_construct_semantic_metadata(construct)

    from pipeline.spatial.native3d import world_construct
    from pipeline.spatial.native3d.model import Scene

    problems = world_construct.validate(construct)
    for node_id, node in sorted((construct.get("world", {}).get("nodes") or {}).items()):
        payload = node.get("payload") if isinstance(node, Mapping) else None
        if not isinstance(payload, Mapping) or not isinstance(payload.get("env"), Mapping):
            continue
        scene_doc = {
            "env": payload["env"],
            "entities": payload.get("entities") or [],
            "camera": payload.get("camera") or {},
        }
        problems.extend(
            f"{node_id}: {problem}" for problem in Scene.from_dict(scene_doc).validate()
        )
    if problems:
        raise WorldFormError(
            "MCG-E-WORLD-001", "compiled construct is invalid: " + "; ".join(problems)
        )
    return construct


def _solved_leaf_digest(construct: Mapping[str, Any]) -> tuple[str, int]:
    """Hash every renderable leaf solve in canonical node order."""
    from pipeline.spatial.native3d import geometry

    solved: dict[str, Any] = {}
    nodes = ((construct.get("world") or {}).get("nodes") or {})
    for node_id, node in sorted(nodes.items()):
        payload = node.get("payload") if isinstance(node, Mapping) else None
        if not isinstance(payload, Mapping) or not isinstance(payload.get("env"), Mapping):
            continue
        solved[str(node_id)] = geometry.solve_frame(
            payload["env"], payload.get("entities") or [], payload.get("camera") or {}
        )
    return _sha256_text(_stable_json(solved)), len(solved)


def compile_text(source: str) -> dict[str, Any]:
    """Parse and compile without I/O; return replayable plan/construct hashes."""
    plan = parse(source)
    plan_dict = canonical_plan(plan)
    construct = compile_plan(plan)
    plan_hash = _sha256_text(_stable_json(plan_dict))
    construct_hash = _sha256_text(_stable_json(construct))
    leaf_solve_hash, solved_leaf_count = _solved_leaf_digest(construct)
    route_hash = _sha256_text(
        "\n".join((plan_hash, _CATALOG_HASH, COMPILER_VERSION, TARGET_SCHEMA))
    )
    return {
        "plan": plan_dict,
        "construct": construct,
        "hashes": {
            "plan_sha256": plan_hash,
            "construct_sha256": construct_hash,
            "leaf_solve_sha256": leaf_solve_hash,
            "catalog_sha256": _CATALOG_HASH,
            "compiler_route_sha256": route_hash,
        },
        "metrics": {
            "node_count": len(((construct.get("world") or {}).get("nodes") or {})),
            "edge_count": len(((construct.get("world") or {}).get("edges") or [])),
            "solved_leaf_count": solved_leaf_count,
        },
    }


def _unicode_primer_block() -> str:
    from .form.unicode_sigils import primer_unicode_block
    return primer_unicode_block()


def primer(
    *,
    include_catalog: bool = False,
    include_micro: bool = True,
) -> str:
    """Rich LLM input primer whose required output is only compact WorldForm.

    Catalog content is rebuilt mechanically from the pinned lock on every call
    (``catalog_lock`` / ``_catalog_payload``). Live form-agent replies pass
    ``include_catalog=True`` so each LLM turn receives the full current registry;
    default False keeps the short CLI/primer dump bounded.
    """
    _assert_catalog_integrity()
    scene_rows = ", ".join(
        f"@{_canonical_alias('scene', preset_id)}={preset_id}"
        for preset_id in sorted(_SCENES)
    )
    static_rows = ", ".join(
        f"+{_canonical_alias('static', preset_id)}={preset_id}"
        for preset_id in sorted(_STATICS)
    )
    actor_spec = _ACTORS["actor.person@1"]
    # Dense phase index: every scene alias → specialized geometry recipe id.
    phase_lines = []
    for preset_id in sorted(_SCENES):
        spec = _SCENES[preset_id]
        aliases = list(spec.get("aliases") or [])
        label = str(spec.get("label") or preset_id)
        kind = str(spec.get("kind_id") or "")
        alias_txt = ",".join(f"@{a}" for a in aliases)
        phase_lines.append(
            f"  - {alias_txt} → {preset_id} | {label}"
            + (f" | kind={kind}" if kind else "")
        )
    phase_index = "\n".join(phase_lines)
    micro_block = ""
    if include_micro:
        from .form import microform as micro
        micro_block = "\n\n" + micro.micro_primer_snippet()
    catalog_block = ""
    if include_catalog:
        catalog_json = _stable_json(_catalog_payload(), pretty=True)
        catalog_block = (
            "\n\nFULL PINNED CATALOG (mechanically generated from catalog_lock; "
            f"sha256={_CATALOG_HASH}):\n"
            f"{catalog_json}"
        )
    from .form import symbol_index as _symbol_index

    symbol_summary = _symbol_index.primer_summary()
    return f"""MAPCOG WORLDFORM ENCODER PRIMER

Product model: registry symbols → mechanical deterministic 3D world
(docs/Architecture/NATIVE_3D_ENGINE.md). Prefer specialized phase kits for common places;
compose many symbols (often 1k–5k chars) for customized freeform worlds. Prefab
plates (@v/@c/@s/…) are accelerators when they match — not the only path.

Catalog maintenance: SCENE/STATIC/ACTOR/CAMERA rows and this primer are rebuilt
from the pinned catalog lock every reply (digest {_CATALOG_HASH[:16]}…).

INPUT: You receive rich natural-language prose plus the mechanically generated
registry below. Understand the brief, then encode with catalog symbols only.

OUTPUT: Return only one compact {MAGIC} WorldForm program. Do not return prose,
Markdown, JSON, explanations, or invented aliases. The program is mechanically
parsed and compiled; the compiler will not ask another LLM what a symbol means.

Grammar (records separated by whitespace; spaces inside tuples OK):
  !mc1[:seed]                       required versioned header; seed 0..2^63-1
  @scene[:id][(width[,depth[,height]])]  one scene or plate; metres
  +static:id@x,z[(w[,d[,h]])]       exact floor geometry
  +static:id@other:n[:offset]       semantic socket / exact offset
  &p:id@placement[(posture[,color[,size]])]  or bare &id@placement (person)
  ^g[@placement][(fov)]             global camera
  ^f>target[(fov)]                  focus camera
  ^rg[@placement]>target[(fov)]     rig camera

Prefixes have one meaning each: @ scene/plate, + static, & mannequin, ^ camera.
Unicode sigils also accepted (normalized to ASCII): ⌂＠△→@  ▣＋■→+  ☺＆●→&  ◎＾◉→^.
All ids are lowercase ASCII ≤48 chars. Unknown or trailing text is an error.
Defaults and trailing default args may be elided. Metres: plain decimal, ≤3
fractionals, quantize to 1 mm. Prefer the shortest correct catalog alias.
Static + aliases may be a lone digit (0-9); multi-character digit-leading names are invalid.

Scene/plate presets: {scene_rows}
PHASE INDEX (specialized geometry; single-char @ aliases where assigned):
{phase_index}
Static presets: {static_rows}
Actor presets: &p=actor.person@1 (bare &id also defaults to person)
Actor posture enum: {','.join(sorted(actor_spec['postures']))}
Actor color enum: {','.join(sorted(actor_spec['color_hex_by_name']))} or #RRGGBB
Actor size enum: {','.join(sorted(actor_spec['height_mm_by_size']))}
Camera presets: ^g=camera.global@1, ^f=camera.focus@1, ^rg=camera.rig@1

{symbol_summary}

{_unicode_primer_block()}

ActForm (timeline on a locked construct):
  !a   (also !a1 / !ma1)
  @0 &h@tt:w(i,j) &g@tt:e(i,m) ~t:h:g ^f>g
  sit auto-inferred when posture=sitting/i on a structure anchor
{micro_block}

Catalog lock: {CATALOG_SCHEMA} sha256:{_CATALOG_HASH}
Compiler: {COMPILER_VERSION}; target: {TARGET_SCHEMA}

Examples:
  {MAGIC} @v
  {MAGIC} @t
  {MAGIC}:7 @t &h@tt:w(i,j) &g@tt:e(i,m) ^f>g
  {MAGIC}:7 @r:studio(8,6,3) +t:desk@0,0 +c:seat@desk:n &p:nova@desk:s:1(sitting,azure,m) ^f>nova(52)
  {MAGIC}:7 @q
  {MAGIC}:3 @f
  {MAGIC}:7 @a
  {MAGIC}:7 @c
{catalog_block}
""".strip()


_ACT_HEADER_RE = re.compile(r"^!(?:ma1|a1|a)(?::([0-9]+))?$")
_BEAT_TIME_RE = re.compile(r"^@([0-9]+(?:\.[0-9]+)?)$")


def is_actform(source: str) -> bool:
    text = _clean_source(source)
    return bool(re.match(r"^\s*!(?:ma1|a1|a)(?::[0-9]+)?(?=\s|$)", text))


def _scan_act(source: str) -> tuple[str, list[tuple[str, list[str]]]]:
    """Scan !a / !a1 / !ma1 header and beat groups: each @t starts a new beat."""
    text = _clean_source(source)
    match = re.match(r"^\s*(!(?:ma1|a1|a)(?::[0-9]+)?)(?=\s|$)", text)
    if not match:
        raise WorldFormError(
            "MCG-E-MAGIC-001",
            f"act source must begin with !a / !a1 / {ACT_MAGIC}",
        )
    header = match.group(1)
    index = match.end()
    length = len(text)
    beats: list[tuple[str, list[str]]] = []
    current_t: Optional[str] = None
    current_stmts: list[str] = []

    def flush():
        nonlocal current_t, current_stmts
        if current_t is not None:
            beats.append((current_t, current_stmts))
        current_t = None
        current_stmts = []

    while True:
        while index < length and text[index].isspace():
            index += 1
        if index >= length:
            break
        if text[index] not in "@+&^~":
            rest = text[index:].strip()
            raise WorldFormError(
                "MCG-E-TOKEN-001",
                "unexpected act text; statements begin with @, +, &, ^, or ~",
                statement=rest,
            )
        start = index
        depth = 0
        index += 1
        while index < length:
            char = text[index]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth < 0:
                    raise WorldFormError(
                        "MCG-E-SYNTAX-001", "unmatched closing parenthesis",
                        statement=text[start:index + 1],
                    )
            elif char.isspace() and depth == 0:
                look = index
                while look < length and text[look].isspace():
                    look += 1
                if look < length and text[look] in "@+&^~":
                    break
            index += 1
        if depth != 0:
            raise WorldFormError(
                "MCG-E-SYNTAX-002", "unclosed parameter tuple",
                statement=text[start:index].strip(),
            )
        statement = re.sub(r"\s+", "", text[start:index].strip())
        if statement.startswith("@") and _BEAT_TIME_RE.fullmatch(statement):
            flush()
            current_t = statement[1:]
            current_stmts = []
        elif statement.startswith("@"):
            # @scene not allowed in act form — only beat times
            raise WorldFormError(
                "MCG-E-ACT-001",
                "act form uses @seconds for beat times, not scene presets",
                statement=statement,
            )
        else:
            if current_t is None:
                raise WorldFormError(
                    "MCG-E-ACT-002",
                    "act statements must follow a @seconds beat marker",
                    statement=statement,
                )
            current_stmts.append(statement)
    flush()
    if not beats:
        raise WorldFormError("MCG-E-ACT-003", "act form needs at least one @seconds beat")
    return header, beats


def compile_act(source: str, world: dict[str, Any]) -> dict[str, Any]:
    """Compile !ma1 ActForm into an act_instance document for ``mapcog act``.

    Each beat may place actors and one camera. Anchors must already exist in
    the locked construct catalog (or be structure ids from a room payload).
    """
    if not is_actform(source):
        raise WorldFormError("MCG-E-MAGIC-001", f"act source must begin with {ACT_MAGIC}")
    header, beats = _scan_act(source)
    header_match = _ACT_HEADER_RE.fullmatch(header)
    if header_match is None:
        raise WorldFormError("MCG-E-MAGIC-002", f"unsupported act header {header!r}")

    from pipeline.spatial.native3d import world_construct as wc

    cat = wc.catalog(world)
    known = {str(item.get("id") or "") for item in cat.get("items") or []}
    known |= {str(item.get("ref") or "") for item in cat.get("items") or []}
    # bare structure names from room payloads
    inner = world.get("world") if isinstance(world.get("world"), dict) else world
    root = str((inner or {}).get("root") or cat.get("root") or "")
    for node in ((inner or {}).get("nodes") or {}).values():
        if not isinstance(node, dict):
            continue
        payload = node.get("payload") or {}
        env = payload.get("env") or {}
        for s in env.get("structures") or []:
            if isinstance(s, dict) and s.get("id"):
                known.add(str(s["id"]))

    items: dict[str, dict[str, Any]] = {}
    beat_rows: list[dict[str, Any]] = []
    for index, (t_s, statements) in enumerate(beats):
        place: dict[str, Any] = {}
        relations: list[dict[str, Any]] = []
        camera_id = "cam_a"
        actors_here: list[Invocation] = []
        camera_inv: Optional[Invocation] = None
        static_count = 0
        actor_count = 0
        for statement in statements:
            prefix = statement[0]
            if prefix == "+":
                static_count += 1
                # movable props on acts
                inv = _parse_static(statement, static_count)
                actors_here.append(inv)  # treated as objects below
            elif prefix == "&":
                actor_count += 1
                actors_here.append(_parse_actor(statement, actor_count))
            elif prefix == "^":
                if camera_inv is not None:
                    raise WorldFormError(
                        "MCG-E-CAMERA-007", "only one ^ camera per beat",
                        statement=statement,
                    )
                camera_inv = _parse_camera(statement)
            elif prefix == "~":
                # Preferred micro: ~s:h:tt  (type token first)
                # Legacy: ~host:sit:tea_table:seat
                from .form import microform as micro
                rel = micro.parse_relation_micro(statement)
                if not rel:
                    raise WorldFormError(
                        "MCG-E-ACT-004",
                        "relation: ~s:from:to[:socket] (s sit k lean t talk f face g argue v follow)",
                        statement=statement,
                    )
                # expand anchor micro with known structure set
                rel["to"] = micro.expand_anchor(str(rel["to"]), known)
                relations.append(rel)
            else:
                raise WorldFormError(
                    "MCG-E-TOKEN-003", f"unknown act prefix {prefix!r}",
                    statement=statement,
                )

        for inv in actors_here:
            if inv.family == "actor":
                short = inv.instance_id.removeprefix("cast_")
                items.setdefault(short, {
                    "id": short, "name": short.title(), "kind": "person",
                    "color": inv.param_dict().get("color", "azure"),
                    "size": inv.param_dict().get("size", "m"),
                })
                place_row: dict[str, Any] = {
                    "posture": inv.param_dict().get("posture", "standing"),
                }
                pl = inv.placement
                if pl is None:
                    raise WorldFormError("MCG-E-PLACE-008", f"{inv.instance_id} needs placement")
                if pl.kind == "point":
                    place_row["at"] = {
                        "x": _metres(int(pl.x_mm or 0)),
                        "z": _metres(int(pl.z_mm or 0)),
                    }
                else:
                    ref = str(pl.ref)
                    if ref not in known and f"node://{ref}" not in known:
                        # allow structure anchors; act_instance resolves later
                        pass
                    if pl.side and pl.side != "c":
                        place_row["at"] = f"{ref}:{pl.side}"
                        if pl.offset_mm is not None:
                            place_row["at"] = f"{ref}:{pl.side}:{_metres(pl.offset_mm)}"
                    else:
                        place_row["at"] = ref
                place[short] = place_row
            else:
                # static as object item
                oid = inv.instance_id
                spec = _STATICS[inv.preset_id]
                items.setdefault(oid, {
                    "id": oid, "name": spec["label"], "kind": "object",
                    "preset": _canonical_alias("static", inv.preset_id),
                })
                pl = inv.placement
                if pl is None:
                    raise WorldFormError("MCG-E-PLACE-008", f"{oid} needs placement")
                if pl.kind == "point":
                    place[oid] = {
                        "at": {
                            "x": _metres(int(pl.x_mm or 0)),
                            "z": _metres(int(pl.z_mm or 0)),
                        }
                    }
                else:
                    ref = str(pl.ref)
                    at = ref if not pl.side or pl.side == "c" else f"{ref}:{pl.side}"
                    place[oid] = {"at": at}

        if camera_inv is not None:
            items.setdefault(camera_id, {"id": camera_id, "name": "Cam A", "kind": "camera"})
            cam_place: dict[str, Any] = {}
            if camera_inv.target:
                cam_place["look"] = camera_inv.target.removeprefix("cast_")
            if camera_inv.placement and camera_inv.placement.kind == "point":
                cam_place["at"] = {
                    "x": _metres(int(camera_inv.placement.x_mm or 0)),
                    "y": 1.6,
                    "z": _metres(int(camera_inv.placement.z_mm or 0)),
                }
            elif camera_inv.placement and camera_inv.placement.kind == "anchor":
                ref = str(camera_inv.placement.ref)
                cam_place["at"] = ref
            else:
                cam_place["at"] = {"x": 0, "y": 1.6, "z": 4}
            cam_place["fov"] = int(camera_inv.param_dict().get("fov") or 52)
            place[camera_id] = cam_place
        else:
            items.setdefault(camera_id, {"id": camera_id, "name": "Cam A", "kind": "camera"})
            place[camera_id] = {"at": {"x": 0, "y": 1.6, "z": 4}, "fov": 54}

        beat_row: dict[str, Any] = {
            "id": f"b{index}",
            "t": float(t_s),
            "event": f"beat at t={t_s}s",
            "place": place,
            "camera": camera_id,
        }
        # Auto-infer sit when posture is sitting and place is on a furniture-like ref
        # (micro can omit ~s:h:tt when &h@tt:w(i) already says sitting)
        for iid, prow in list(place.items()):
            if not isinstance(prow, dict):
                continue
            if str(prow.get("posture") or "") != "sitting":
                continue
            at = prow.get("at")
            if not isinstance(at, str) or not at:
                continue
            # bare structure id or side-anchored furniture (ref:side[:offset])
            ref = at.split(":")[0]
            if not ref or not re.fullmatch(r"[a-z][a-z0-9_]*", ref):
                continue
            if any(r.get("from") == iid and r.get("type") == "sit" for r in relations):
                continue
            relations.append({"type": "sit", "from": iid, "to": ref})
        if relations:
            beat_row["relations"] = relations
            for rel in relations:
                src = str(rel.get("from") or "")
                if src not in place:
                    place.setdefault(src, {})
                typ = str(rel.get("type") or "")
                if typ in ("sit", "lean", "stand_at"):
                    place[src][typ] = rel.get("to")
                    if rel.get("socket"):
                        place[src]["socket"] = rel["socket"]
                elif typ == "talk":
                    place[src]["talk"] = rel.get("to")
        beat_rows.append(beat_row)

    return {
        "act_instance": {
            "construct": root,
            "items": [items[k] for k in sorted(items)],
            "beats": beat_rows,
            "meta": {
                "source": "worldform_act",
                "schema": ACT_PLAN_SCHEMA,
                "compiler": COMPILER_VERSION,
            },
        }
    }


def _write_text(path: str, text: str) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".worldform-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _write_json(path: str, value: Any) -> None:
    _write_text(path, _stable_json(value))


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _implementation_hashes() -> dict[str, str]:
    """Fingerprint direct compiler, PCG, solver, and renderer modules."""
    from pipeline.spatial.native3d import (
        engine, figures, geom_prefabs, geom_profile, geometry, model, render3d,
        render_map, render_world3d, schema, softgl, world_construct, world_vocab,
        worldgraph,
    )
    from . import construct_world, measure, render as product_render, worldform_catalog
    from .form import modular_building, road_parcel, terrain
    from mapcog_delivery import viewer_payload
    from worldloom import export as worldloom_export

    modules = {
        "worldform_compiler": os.path.abspath(__file__),
        "worldform_catalog": os.path.abspath(worldform_catalog.__file__),
        "modular_building": os.path.abspath(modular_building.__file__),
        "road_parcel": os.path.abspath(road_parcel.__file__),
        "terrain": os.path.abspath(terrain.__file__),
        "zoom_compiler": os.path.abspath(construct_world.__file__),
        "leaf_geometry": os.path.abspath(geometry.__file__),
        "leaf_engine": os.path.abspath(engine.__file__),
        "leaf_model": os.path.abspath(model.__file__),
        "leaf_schema": os.path.abspath(schema.__file__),
        "worldgraph": os.path.abspath(worldgraph.__file__),
        "world_construct_validation": os.path.abspath(world_construct.__file__),
        "world_taxonomy": os.path.abspath(world_vocab.__file__),
        "geometry_profiles": os.path.abspath(geom_profile.__file__),
        "geometry_prefabs": os.path.abspath(geom_prefabs.__file__),
        "software_rasterizer": os.path.abspath(softgl.__file__),
        "actor_figures": os.path.abspath(figures.__file__),
        "map_renderer": os.path.abspath(render_map.__file__),
        "camera_renderer": os.path.abspath(render3d.__file__),
        "product_renderer": os.path.abspath(product_render.__file__),
        "world_renderer": os.path.abspath(render_world3d.__file__),
        "measurement": os.path.abspath(measure.__file__),
        "viewer_export": os.path.abspath(worldloom_export.__file__),
        "viewer_payload": os.path.abspath(viewer_payload.__file__),
        "viewer_template": os.path.abspath(os.path.join(
            os.path.dirname(worldloom_export.__file__), "viewer_template.html"
        )),
    }
    return {name: _sha256_file(path) for name, path in sorted(modules.items())}


def _runtime_versions() -> dict[str, str]:
    import numpy
    import PIL
    from PIL import ImageFont

    font: dict[str, str] = {"selected": "pillow-default"}
    for candidate in ("arial.ttf", "DejaVuSans.ttf", "segoeui.ttf"):
        try:
            resolved = ImageFont.truetype(candidate, 12)
        except OSError:
            continue
        path = str(getattr(resolved, "path", "") or "")
        font = {"selected": candidate}
        if path and os.path.isfile(path):
            font["file"] = os.path.basename(path)
            font["sha256"] = _sha256_file(path)
        break
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "numpy": str(numpy.__version__),
        "pillow": str(PIL.__version__),
        **{f"font_{key}": value for key, value in font.items()},
    }


def _clear_previous_pack_outputs(run: str) -> None:
    """Remove only artifacts owned by a prior WorldForm pack in ``run``."""
    owned = {
        "world.form", "world.form.canonical", "world.plan.json",
        "preset.lock.json", "compile_manifest.json", "construct.json",
        "world.build", "world.graph.json", "world.json", "world.html",
        "run_summary.json",
        "construct_block_3d.png", "construct_block_plan.png",
    }
    previous_manifest = os.path.join(run, "compile_manifest.json")
    if os.path.isfile(previous_manifest):
        try:
            with open(previous_manifest, "r", encoding="utf-8") as handle:
                prior = json.load(handle)
            owned.update(str(name) for name in (prior.get("artifact_sha256") or {}))
        except (OSError, ValueError, TypeError):
            pass
    root = os.path.abspath(run)
    for name in sorted(owned):
        path = os.path.abspath(os.path.join(root, name.replace("/", os.sep)))
        if os.path.commonpath((root, path)) != root:
            continue
        if os.path.isfile(path):
            os.remove(path)
    views_dir = os.path.join(root, "views")
    if os.path.isdir(views_dir):
        for name in os.listdir(views_dir):
            if (name == "worldform_camera.png"
                    or re.fullmatch(r"zoom_[a-zA-Z0-9_-]+_(?:plan|3d)\.png", name)):
                path = os.path.join(views_dir, name)
                if os.path.isfile(path):
                    os.remove(path)


def _world_expansion_metrics(world: Mapping[str, Any], character_count: int) -> dict[str, Any]:
    """Quantify deterministic world expansion without treating size as fidelity."""
    nodes = world.get("nodes") or {}
    edges = world.get("edges") or []
    root = str(world.get("root") or "")
    depths: dict[str, int] = {root: 1} if root else {}
    pending = [root] if root else []
    while pending:
        node_id = pending.pop(0)
        node = nodes.get(node_id) if isinstance(nodes, Mapping) else None
        if not isinstance(node, Mapping):
            continue
        for child in node.get("children") or []:
            child_id = str(child)
            if child_id not in depths:
                depths[child_id] = depths[node_id] + 1
                pending.append(child_id)
    scales = sorted({
        str(node.get("scale")) for node in nodes.values()
        if isinstance(node, Mapping) and node.get("scale")
    })
    root_node = nodes.get(root) if isinstance(nodes, Mapping) else None
    area = _root_area_m2(root_node)
    count = len(nodes)
    chars = max(1, int(character_count))
    renderable_leaves = 0
    local_items = 0
    for node in nodes.values():
        if not isinstance(node, Mapping):
            continue
        payload = node.get("payload")
        if not isinstance(payload, Mapping) or not isinstance(payload.get("env"), Mapping):
            continue
        renderable_leaves += 1
        local_items += len(payload["env"].get("structures") or [])
        local_items += len(payload.get("entities") or [])
    return {
        "canonical_character_count": int(character_count),
        "node_count": count,
        "edge_count": len(edges),
        "hierarchy_depth": max(depths.values(), default=0),
        "scale_count": len(scales),
        "scales": scales,
        "root_area_m2": area,
        "renderable_leaf_count": renderable_leaves,
        "local_item_count": local_items,
        "nodes_per_character": count / chars,
        "edges_per_character": len(edges) / chars,
        "root_area_m2_per_character": area / chars if area is not None else None,
        "renderable_leaves_per_character": renderable_leaves / chars,
        "local_items_per_character": local_items / chars,
    }


def _root_area_m2(root_node: Any) -> Optional[float]:
    """Return a root footprint's physical area, independent of display scale."""
    if not isinstance(root_node, Mapping):
        return None
    footprint = root_node.get("footprint")
    if not isinstance(footprint, Mapping):
        return None
    try:
        width = float(footprint.get("w"))
        depth = float(footprint.get("d"))
        scale = str(root_node.get("scale") or "")
        from pipeline.spatial.native3d.scales import MUU_PER_WORLD_UNIT, unit_uu
        unit_m = unit_uu(scale) / MUU_PER_WORLD_UNIT
        return width * depth * unit_m * unit_m
    except (TypeError, ValueError):
        return None


def construct(
    source: str,
    *,
    project: str,
    out_dir: str,
    width: int = 1024,
    max_rooms: int = 16,
) -> dict[str, Any]:
    """Compile, validate, persist, and render a deterministic Construct pack."""
    if isinstance(width, bool) or not isinstance(width, int) or not 64 <= width <= 8192:
        raise WorldFormError(
            "MCG-E-RENDER-001", "render width must be an integer from 64 to 8192"
        )
    if isinstance(max_rooms, bool) or not isinstance(max_rooms, int) or max_rooms < 1:
        raise WorldFormError(
            "MCG-E-RENDER-002", "max_rooms must be a positive integer"
        )
    compiled = compile_text(source)
    plan = parse(source)
    canonical_source = render(plan)
    construct_doc = compiled["construct"]
    world = construct_doc["world"]
    run = os.path.abspath(out_dir)
    os.makedirs(run, exist_ok=True)
    _clear_previous_pack_outputs(run)

    source_path = os.path.join(run, "world.form")
    canonical_source_path = os.path.join(run, "world.form.canonical")
    plan_path = os.path.join(run, "world.plan.json")
    lock_path = os.path.join(run, "preset.lock.json")
    manifest_path = os.path.join(run, "compile_manifest.json")
    construct_path = os.path.join(run, "construct.json")
    world_build_path = os.path.join(run, "world.build")
    world_graph_path = os.path.join(run, "world.graph.json")
    world_path = os.path.join(run, "world.json")
    viewer_path = os.path.join(run, "world.html")

    _write_text(source_path, source)
    _write_text(canonical_source_path, canonical_source)
    _write_json(plan_path, compiled["plan"])
    _write_json(lock_path, catalog_lock())
    # All four graph/build handoffs contain the exact same authoritative bytes.
    construct_text = _stable_json(construct_doc)
    for path in (construct_path, world_build_path, world_graph_path, world_path):
        _write_text(path, construct_text)
    artifact_paths = {
        source_path, canonical_source_path, plan_path, lock_path,
        construct_path, world_build_path, world_graph_path, world_path,
    }

    viewer_error: Optional[str] = None
    try:
        from mapcog_delivery.viewer_payload import build_viewer_data, inject_viewer_html
        root_id = str(world["root"])
        root_node = (world.get("nodes") or {}).get(root_id) or {}
        viewer_data = build_viewer_data(
            construct_doc,
            title=str(root_node.get("label") or project),
            logline="Deterministic WorldForm construct",
        )
        _write_text(viewer_path, inject_viewer_html(viewer_data))
        artifact_paths.add(viewer_path)
    except Exception as exc:  # noqa: BLE001
        viewer_error = f"{type(exc).__name__}: {exc}"

    from . import construct_world as construct_world_module

    try:
        zoom = construct_world_module.render_zoom_ladder(
            construct_doc, run, width=width, max_rooms=max_rooms,
        )
    except Exception as exc:  # noqa: BLE001
        zoom = {
            "views": {}, "zooms": [],
            "zoom_error": f"{type(exc).__name__}: {exc}",
        }
    if viewer_error is not None:
        zoom["viewer_error"] = viewer_error
    root = str(world["root"])
    views = zoom.get("views") or {}
    nodes = world.get("nodes") or {}
    # Preserve declaration order (plate buildings expand rooms in recipe order).
    room_ids = [
        nid for nid, node in nodes.items()
        if isinstance(node, dict) and node.get("kind") == "room"
    ]
    building_ids = [
        nid for nid, node in nodes.items()
        if isinstance(node, dict)
        and node.get("kind") == "map"
        and str(node.get("scale") or "") == "floorplan"
    ]
    # Composed worlds declare their authoritative local evidence leaf.
    declared_leaf = str((world.get("meta") or {}).get("detail_leaf_id") or "")
    leaf_id = (
        declared_leaf
        if isinstance(nodes.get(declared_leaf), dict)
        and nodes[declared_leaf].get("kind") == "room"
        else root
    )
    root_node = nodes.get(root) if isinstance(nodes.get(root), dict) else {}
    if leaf_id == root:
        for bid in (root_node.get("children") or []) if isinstance(root_node, dict) else []:
            bnode = nodes.get(bid) if isinstance(nodes.get(bid), dict) else {}
            for rid in (bnode.get("children") or []) if isinstance(bnode, dict) else []:
                rnode = nodes.get(rid)
                if isinstance(rnode, dict) and rnode.get("kind") == "room":
                    leaf_id = rid
                    break
            if leaf_id != root:
                break
    if leaf_id == root and room_ids:
        leaf_id = room_ids[0]
    leaf_node = nodes.get(leaf_id) or {}
    payload = leaf_node.get("payload") if isinstance(leaf_node, dict) else None
    shell = str((world.get("meta") or {}).get("shell") or "room")
    if isinstance(payload, dict) and payload.get("env"):
        scene = {
            "env": payload["env"],
            "entities": payload.get("entities") or [],
            "camera": payload.get("camera") or {},
        }
        # Room leaf: replace empty map plate with exact leaf plan + camera POV.
        try:
            from . import render as mapcog_render
            leaf_plan_path = views.get(f"plan:{leaf_id}") or os.path.join(
                run, "views", f"zoom_{leaf_id}_plan.png"
            )
            mapcog_render.render_topdown(scene, leaf_plan_path, width=width)
            views[f"plan:{leaf_id}"] = leaf_plan_path
        except Exception as exc:  # noqa: BLE001
            zoom["leaf_plan_error"] = f"{type(exc).__name__}: {exc}"
        try:
            from pipeline.spatial.native3d import render3d
            camera_path = os.path.join(run, "views", "worldform_camera.png")
            render3d.render_capture(
                payload["env"], payload.get("entities") or [],
                payload.get("camera") or {}, camera_path,
                opts={
                    "width": width,
                    "height": max(64, int(width * 0.625)),
                    "style": "product",  # greyscale + height + green/blue depth
                },
            )
            views[f"camera:{leaf_id}"] = camera_path
            views[f"camera:{root}"] = camera_path
        except Exception as exc:  # noqa: BLE001
            zoom["camera_view_error"] = f"{type(exc).__name__}: {exc}"

    if _stable_json(construct_doc) != construct_text:
        raise WorldFormError(
            "MCG-E-AUTHORITY-001", "rendering mutated the authoritative construct"
        )

    declared_zooms = (world.get("meta") or {}).get("zoom_targets")
    if isinstance(declared_zooms, list) and declared_zooms:
        required_views = [
            views.get(f"{kind}:{node_id}")
            for node_id in declared_zooms
            for kind in ("plan", "3d")
        ]
    else:
        required_views = [views.get(f"plan:{root}"), views.get(f"3d:{root}")]
    if isinstance(payload, Mapping) and payload.get("env"):
        required_views.extend([
            views.get(f"plan:{leaf_id}"), views.get(f"3d:{leaf_id}"),
            views.get(f"camera:{leaf_id}"),
        ])
    complete = (
        all(path and os.path.isfile(path) for path in required_views)
        and os.path.isfile(viewer_path)
    )
    expansion = _world_expansion_metrics(world, len(canonical_source))
    expansion["source_character_count"] = len(source)
    expansion["canonical_non_whitespace_characters"] = len(re.sub(r"\s+", "", canonical_source))
    result: dict[str, Any] = {
        "project_token": project,
        "out_dir": run,
        "authoring_breadth": (
            "region" if str(root_node.get("scale") or "") == "regional"
            else "city" if shell == "plate" else "room"
        ),
        "provider": "deterministic",
        "model": None,
        "complete": complete,
        "title": nodes.get(root, {}).get("label") if isinstance(nodes.get(root), dict) else root,
        "world_path": world_path,
        "world_html": viewer_path if os.path.isfile(viewer_path) else None,
        "construct_path": construct_path,
        "world_build_path": world_build_path,
        "world_graph_path": world_graph_path,
        "worldform_source_path": source_path,
        "worldform_canonical_path": canonical_source_path,
        "worldform_plan_path": plan_path,
        "preset_lock_path": lock_path,
        "compile_manifest_path": manifest_path,
        "hashes": compiled["hashes"],
        "root": root,
        "building_ids": building_ids,
        "room_ids": room_ids if room_ids else ([root] if shell == "room" else []),
        "zooms": zoom.get("zooms"),
        "views": views,
        "cameras": zoom.get("cameras") or [],
        "camera_pack": zoom.get("camera_pack") or {},
        "node_count": len(nodes),
        "expansion": expansion,
        "enrichment_agents": [],
        "zoom_world_plan": views.get(f"plan:{root}"),
        "zoom_world_3d": views.get(f"3d:{root}"),
        "zoom_room_plan": views.get(f"plan:{leaf_id}"),
        "zoom_room_3d": views.get(f"3d:{leaf_id}"),
        "worldform_camera": views.get(f"camera:{leaf_id}") or views.get(f"camera:{root}"),
        "pipeline": {
            "verb": "construct",
            "mode": "worldform",
            "shell": shell,
            "semantic_interpretation": "complete_before_compile",
            "llm_calls_after_form": 0,
            "architect": {"ran": False, "skipped": "worldform is authoritative"},
            "fulfillment": {"provider": "deterministic", "model": None},
            "enrich": False,
            "compiler": COMPILER_VERSION,
            "catalog_sha256": _CATALOG_HASH,
            "default_camera_pack": True,
        },
    }

    for source_key, alias in (
        (f"3d:{root}", "construct_block_3d.png"),
        (f"plan:{root}", "construct_block_plan.png"),
    ):
        source_view = views.get(source_key)
        if source_view and os.path.isfile(source_view):
            destination = os.path.join(run, alias)
            shutil.copy2(source_view, destination)
            result[alias.removesuffix(".png")] = destination
            artifact_paths.add(destination)
    room_view = views.get(f"3d:{leaf_id}") or views.get(f"3d:{root}")
    if room_view and os.path.isfile(room_view):
        room_copy = os.path.join(run, f"{leaf_id}_3d.png")
        shutil.copy2(room_view, room_copy)
        artifact_paths.add(room_copy)

    artifact_paths.update(
        path for path in views.values()
        if isinstance(path, str) and os.path.isfile(path)
    )
    artifact_hashes: dict[str, str] = {}
    for artifact in sorted(artifact_paths):
        rel = os.path.relpath(artifact, run).replace("\\", "/")
        artifact_hashes[rel] = _sha256_file(artifact)

    render_errors = {
        key: value for key, value in zoom.items() if key.endswith("_error")
    }
    for entry in zoom.get("zooms") or []:
        if not isinstance(entry, Mapping):
            continue
        entry_id = str(entry.get("id") or "unknown")
        for key, value in entry.items():
            if key.endswith("_error"):
                render_errors[f"{entry_id}:{key}"] = value

    manifest = {
        "schema": "mapcog.worldform.compile-manifest/1",
        "complete": complete,
        "source": "world.form",
        "canonical_source": "world.form.canonical",
        "plan": "world.plan.json",
        "construct": "construct.json",
        "authoritative_graph": "world.graph.json",
        "catalog_lock": "preset.lock.json",
        "hashes": compiled["hashes"],
        "semantic_hashes": compiled["hashes"],
        "expansion": expansion,
        "artifact_sha256": artifact_hashes,
        "implementation_sha256": _implementation_hashes(),
        "render_settings": {
            "width": int(width),
            "zoom_height": max(64, int(width * 0.625)),
            "camera_height": max(64, int(width * 0.625)),
            "max_rooms": int(max_rooms),
            "zoom_shot": "birdseye",
            "zoom_style": "product",
            "fov_axis": "horizontal",
        },
        "runtime": _runtime_versions(),
        "render_errors": render_errors,
        "compiler": COMPILER_VERSION,
        "target": TARGET_SCHEMA,
    }
    _write_json(manifest_path, manifest)
    result["artifact_sha256"] = artifact_hashes

    summary_path = os.path.join(run, "run_summary.json")
    _write_json(summary_path, result)
    result["world"] = world
    result["world_doc"] = construct_doc
    result["plan"] = compiled["plan"]
    return result


__all__ = [
    "MAGIC", "ACT_MAGIC", "PLAN_SCHEMA", "ACT_PLAN_SCHEMA", "CATALOG_SCHEMA",
    "COMPILER_VERSION",
    "WorldFormError", "WorldPlan", "catalog_lock", "is_worldform",
    "is_worldform_candidate", "is_actform", "parse", "plan_from_dict",
    "canonical_plan", "canonical_text", "render", "compile_plan",
    "compile_text", "compile_act", "primer", "construct",
    "audit_referential_integrity", "enrich_construct_semantic_metadata",
]
