"""Strict in-process boundary for vendored SpatialLang BUILD and ACTS source.

The complete JavaScript reference processor remains vendored under ``src/``.
Morpheus Wire uses this Python boundary in its production process so projects do
not depend on a Node service or sibling checkout. It validates the MW profile,
canonicalizes accepted statements, and produces hash-pinned IR for the existing
LocationConstruct/render layer.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

from pipeline.spatial.spatiallang.registry import SpatialRegistry, load_registry


PREFIX_RE = re.compile(r"^(E[!?]?|[WPRLCXAKMDQ])(?:\s|$)")
RULE_RE = re.compile(r"^([a-z][a-z0-9]{1,4})\(")
CAMERA_RE = re.compile(r"^([a-z][a-z0-9]{1,8})\(")
POSITION_RE = re.compile(
    r"@(-?(?:\d+(?:\.\d+)?|\.\d+)),(-?(?:\d+(?:\.\d+)?|\.\d+)),(-?(?:\d+(?:\.\d+)?|\.\d+))"
)
TIME_RE = re.compile(r"^@t=(-?(?:\d+(?:\.\d+)?|\.\d+))$")
EXTRA_RE = re.compile(r"^Xt([1-9]\d*)$")


@dataclass(frozen=True, slots=True)
class SpatialDiagnostic:
    line: int
    code: str
    message: str
    repair_line: str
    severity: Literal["error", "warning"] = "error"


class SpatialLangCompileError(ValueError):
    def __init__(self, diagnostics: Iterable[SpatialDiagnostic]):
        self.diagnostics = tuple(diagnostics)
        super().__init__("; ".join(item.message for item in self.diagnostics))


@dataclass(frozen=True, slots=True)
class CompiledSpatialDocument:
    profile: Literal["BUILD", "ACTS"]
    canonical_source: str
    source_hash: str
    world_hash: str
    registry_hash: str
    statements: tuple[str, ...]
    scene_ir: dict[str, Any] = field(default_factory=dict)
    diagnostics: tuple[SpatialDiagnostic, ...] = ()


def _strip_comment(value: str) -> str:
    quoted = False
    escaped = False
    out: list[str] = []
    for char in value:
        if escaped:
            out.append(char)
            escaped = False
            continue
        if char == "\\" and quoted:
            out.append(char)
            escaped = True
            continue
        if char == '"':
            quoted = not quoted
            out.append(char)
            continue
        if char == "#" and not quoted:
            break
        out.append(char)
    return "".join(out).strip()


def _normalize_space(value: str) -> str:
    quoted = False
    escaped = False
    pending_space = False
    out: list[str] = []
    for char in value.strip():
        if escaped:
            out.append(char)
            escaped = False
            continue
        if char == "\\" and quoted:
            out.append(char)
            escaped = True
            continue
        if char == '"':
            if pending_space and out:
                out.append(" ")
            pending_space = False
            quoted = not quoted
            out.append(char)
            continue
        if char.isspace() and not quoted:
            pending_space = True
            continue
        if pending_space and out:
            out.append(" ")
        pending_space = False
        out.append(char)
    return "".join(out)


def _lines(source: str) -> list[tuple[int, str]]:
    if "\x00" in source:
        raise SpatialLangCompileError(
            [SpatialDiagnostic(0, "MCG100", "NUL is forbidden", "E! SOURCE nul-byte")]
        )
    result: list[tuple[int, str]] = []
    for number, raw in enumerate(source.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        line = _normalize_space(_strip_comment(raw))
        if line:
            result.append((number, line))
    return result


def _prefix(line: str) -> str:
    match = PREFIX_RE.match(line)
    return match.group(1) if match else ""


def _error(line: int, code: str, message: str, *, site: str = "SOURCE") -> SpatialDiagnostic:
    return SpatialDiagnostic(line, code, message, f"E! {site} {code} line={line}")


def _canonical_sort(lines: list[str], *, profile: str) -> list[str]:
    if profile == "ACTS":
        return lines
    world = [line for line in lines if _prefix(line) == "W"]
    preserved = [line for line in lines if _prefix(line) in {"X", "D"}]
    sortable = [line for line in lines if _prefix(line) not in {"W", "X", "D"}]
    return world + sorted(sortable, key=lambda line: (_prefix(line), line)) + preserved


def _validate_world(line_no: int, line: str) -> list[SpatialDiagnostic]:
    problems: list[SpatialDiagnostic] = []
    fields = {token.split("=", 1)[0] for token in line.split()[1:] if "=" in token}
    for required in ("seed", "u", "tod"):
        if required not in fields:
            problems.append(_error(line_no, "MCG210", f"W requires {required}=", site="W"))
    if "u=m" not in line.split():
        problems.append(_error(line_no, "MCG211", "W units must be meters", site="W"))
    return problems


def _validate_build_line(
    line_no: int,
    line: str,
    registry: SpatialRegistry,
    entity_ids: set[str],
    cast_names: set[str],
) -> list[SpatialDiagnostic]:
    prefix = _prefix(line)
    tokens = line.split()
    problems: list[SpatialDiagnostic] = []
    if not prefix:
        return [_error(line_no, "MCG101", "unknown statement prefix")]
    if prefix.startswith("E"):
        return [_error(line_no, "MCG102", "E lines are engine output, not executable input")]
    if prefix not in {"W", "P", "R", "L", "C", "X", "M"}:
        return [_error(line_no, "MCG220", f"{prefix} is forbidden in BUILD", site=prefix)]
    if prefix == "W":
        return _validate_world(line_no, line)
    if prefix == "P":
        if len(tokens) < 3:
            return [_error(line_no, "MCG120", "P requires object code and stable id", site="P")]
        code = registry.canonical_code(tokens[1])
        if code not in registry.objects:
            problems.append(_error(line_no, "MCG220", f"unknown object code {tokens[1]}", site="P"))
        entity_id = tokens[2]
        if entity_id in entity_ids or entity_id in cast_names:
            problems.append(_error(line_no, "MCG301", f"duplicate entity id {entity_id}", site="P"))
        entity_ids.add(entity_id)
    elif prefix == "R":
        if len(tokens) < 2 or not (match := RULE_RE.match(tokens[1])):
            problems.append(_error(line_no, "MCG121", "R requires an assembly call", site="R"))
        elif registry.canonical_code(match.group(1)) not in registry.rules:
            problems.append(_error(line_no, "MCG221", f"unknown assembly {match.group(1)}", site="R"))
    elif prefix == "C":
        if len(tokens) < 2:
            problems.append(_error(line_no, "MCG122", "C requires a cast name", site="C"))
        else:
            name = tokens[1]
            if name in entity_ids or name in cast_names:
                problems.append(_error(line_no, "MCG302", f"cast name collision {name}", site="C"))
            cast_names.add(name)
    elif prefix == "X":
        if len(tokens) < 2 or not tokens[1].isdigit() or int(tokens[1]) < 1:
            problems.append(_error(line_no, "MCG123", "X requires a positive count", site="X"))
    elif prefix == "M":
        if len(tokens) < 3 or registry.canonical_code(tokens[-1]) not in registry.materials:
            problems.append(_error(line_no, "MCG222", "M requires a registered material", site="M"))
    return problems


def _scene_ir(lines: list[str]) -> dict[str, Any]:
    entities: list[dict[str, Any]] = []
    cast: list[dict[str, Any]] = []
    rules: list[str] = []
    extra_count = 0
    for line in lines:
        tokens = line.split()
        prefix = _prefix(line)
        if prefix == "P" and len(tokens) >= 3:
            position = POSITION_RE.search(line)
            entities.append(
                {
                    "code": tokens[1],
                    "id": tokens[2],
                    "position": [float(item) for item in position.groups()] if position else None,
                    "source": line,
                }
            )
        elif prefix == "C" and len(tokens) >= 2:
            cast.append({"name": tokens[1], "source": line})
        elif prefix == "R":
            rules.append(line)
        elif prefix == "X" and len(tokens) >= 2 and tokens[1].isdigit():
            extra_count += int(tokens[1])
    return {
        "entities": entities,
        "cast": cast,
        "rules": rules,
        "extra_count": extra_count,
        "statement_count": len(lines),
    }


def _act_subjects(line: str) -> list[str]:
    """Extract the acting subject from every semicolon-delimited A clause."""
    body = line[1:].strip()
    subjects: list[str] = []
    for clause in body.split(";"):
        tokens = [token for token in clause.strip().split() if not TIME_RE.match(token)]
        if tokens:
            subjects.append(tokens[0])
    return subjects


def compile_build(source: str, *, registry: SpatialRegistry | None = None) -> CompiledSpatialDocument:
    registry = registry or load_registry()
    numbered = _lines(source)
    diagnostics: list[SpatialDiagnostic] = []
    if not numbered:
        raise SpatialLangCompileError([_error(0, "MCG103", "BUILD source is empty")])
    if _prefix(numbered[0][1]) != "W":
        diagnostics.append(_error(numbered[0][0], "MCG124", "BUILD must start with W", site="W"))
    if sum(1 for _, line in numbered if _prefix(line) == "W") != 1:
        diagnostics.append(_error(0, "MCG125", "BUILD must contain exactly one W line", site="W"))

    entity_ids: set[str] = set()
    cast_names: set[str] = set()
    for line_no, line in numbered:
        diagnostics.extend(_validate_build_line(line_no, line, registry, entity_ids, cast_names))
    if diagnostics:
        raise SpatialLangCompileError(diagnostics)

    canonical_lines = _canonical_sort([line for _, line in numbered], profile="BUILD")
    canonical = "\n".join(canonical_lines) + "\n"
    source_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    world_hash = hashlib.sha256(
        f"{registry.sha256}:{source_hash}".encode("ascii")
    ).hexdigest()
    return CompiledSpatialDocument(
        profile="BUILD",
        canonical_source=canonical,
        source_hash=source_hash,
        world_hash=world_hash,
        registry_hash=registry.sha256,
        statements=tuple(canonical_lines),
        scene_ir=_scene_ir(canonical_lines),
    )


def compile_acts(
    source: str,
    *,
    canonical_world: str,
    registry: SpatialRegistry | None = None,
) -> CompiledSpatialDocument:
    """Validate MW ACTS output.

    Morpheus Wire owns camera placement mechanically, so its ACTS profile is a
    stricter consumer than the generic SpatialLang profile: K is rejected.
    """
    registry = registry or load_registry()
    world = compile_build(canonical_world, registry=registry)
    cast_names = {str(item.get("name") or "") for item in world.scene_ir.get("cast") or []}
    extra_count = int(world.scene_ir.get("extra_count") or 0)
    numbered = _lines(source)
    diagnostics: list[SpatialDiagnostic] = []
    if not numbered:
        diagnostics.append(_error(0, "MCG130", "ACTS source is empty", site="A"))
    for line_no, line in numbered:
        prefix = _prefix(line)
        if prefix.startswith("E"):
            diagnostics.append(_error(line_no, "MCG102", "E lines are not executable input"))
        elif prefix == "K":
            diagnostics.append(
                _error(line_no, "MCG230", "K is forbidden in MW ACTS; cameras are mechanical", site="K")
            )
        elif prefix not in {"A", "Q", "D"}:
            diagnostics.append(_error(line_no, "MCG231", f"{prefix or 'unknown'} is forbidden in ACTS"))
        elif prefix == "A":
            tokens = line.split()
            time_tokens = [token for token in tokens if token.startswith("@t=")]
            if len(time_tokens) != 1 or not TIME_RE.match(time_tokens[0]):
                diagnostics.append(_error(line_no, "MCG131", "A requires one numeric @t=", site="A"))
            subjects = _act_subjects(line)
            if not subjects:
                diagnostics.append(_error(line_no, "MCG133", "A requires an acting subject", site="A"))
            for subject in subjects:
                extra = EXTRA_RE.match(subject)
                if subject not in cast_names and not (
                    extra and int(extra.group(1)) <= extra_count
                ):
                    diagnostics.append(
                        _error(
                            line_no,
                            "MCG303",
                            f"A references unspawned cast subject {subject}",
                            site="A",
                        )
                    )
    if not any(_prefix(line) == "A" for _, line in numbered):
        diagnostics.append(_error(0, "MCG132", "ACTS requires at least one A line", site="A"))
    if diagnostics:
        raise SpatialLangCompileError(diagnostics)

    canonical_lines = [line for _, line in numbered]
    canonical = "\n".join(canonical_lines) + "\n"
    source_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    act_hash = hashlib.sha256(
        json.dumps(
            {"registry": registry.sha256, "world": world.world_hash, "acts": source_hash},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return CompiledSpatialDocument(
        profile="ACTS",
        canonical_source=canonical,
        source_hash=source_hash,
        world_hash=act_hash,
        registry_hash=registry.sha256,
        statements=tuple(canonical_lines),
        scene_ir={"world_hash": world.world_hash, "act_lines": canonical_lines},
    )


__all__ = [
    "CompiledSpatialDocument",
    "SpatialDiagnostic",
    "SpatialLangCompileError",
    "compile_acts",
    "compile_build",
]
