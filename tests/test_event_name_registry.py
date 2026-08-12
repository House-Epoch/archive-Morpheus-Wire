from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from core.event_registry import KNOWN_EVENT_NAMES, KNOWN_EVENT_NAMES_LIST


REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOTS = ("access", "alpha_gating", "core", "persistence", "pipeline", "web", "workers")
EVENT_FUNCTIONS = {"emit_event", "log_event", "log_exception", "gateway_log"}
EVENT_NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")


@dataclass(frozen=True)
class EventUse:
    name: str
    path: Path
    line: int

    def display(self) -> str:
        return f"{self.path.relative_to(REPO_ROOT)}:{self.line} event={self.name!r}"


def _literal_string(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _event_arg_index(function_name: str) -> int | None:
    if function_name == "log_event":
        return 2
    if function_name == "log_exception":
        return 1
    if function_name == "gateway_log":
        return 1
    return None


def _production_python_files() -> list[Path]:
    paths: list[Path] = []
    for root in SOURCE_ROOTS:
        paths.extend(REPO_ROOT.joinpath(root).rglob("*.py"))
    paths.extend(REPO_ROOT.glob("*.py"))
    return sorted(
        path
        for path in paths
        if "__pycache__" not in path.parts and path.name != "event_registry.py"
    )


def _iter_literal_event_uses() -> list[EventUse]:
    uses: list[EventUse] = []
    for path in _production_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        # Only a dict handed to a logging call as `extra=` names an event. Any
        # other dict literal with an "event" key is unrelated data -- e.g. the
        # graph-v5 node-type map `_NODE_ID_COLLECTIONS` in
        # pipeline/llm/project_tools.py, whose "event" key means the events
        # collection, not an observability event.
        extra_dicts = {
            id(keyword.value)
            for call in ast.walk(tree)
            if isinstance(call, ast.Call)
            for keyword in call.keywords
            if keyword.arg == "extra" and isinstance(keyword.value, ast.Dict)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                function_name = _call_name(node.func)
                for keyword in node.keywords:
                    if keyword.arg == "event_name":
                        value = _literal_string(keyword.value)
                        if value is not None:
                            uses.append(EventUse(value, path, node.lineno))
                if function_name in EVENT_FUNCTIONS:
                    for keyword in node.keywords:
                        if keyword.arg == "event":
                            value = _literal_string(keyword.value)
                            if value is not None:
                                uses.append(EventUse(value, path, node.lineno))
                    index = _event_arg_index(function_name)
                    if index is not None and len(node.args) > index:
                        value = _literal_string(node.args[index])
                        if value is not None:
                            uses.append(EventUse(value, path, node.lineno))
            elif isinstance(node, ast.Dict) and id(node) in extra_dicts:
                for key, value_node in zip(node.keys, node.values):
                    if _literal_string(key) == "event":
                        value = _literal_string(value_node)
                        if value is not None:
                            uses.append(EventUse(value, path, node.lineno))
    return uses


def test_event_registry_has_unique_well_formed_names() -> None:
    duplicates = sorted(
        name
        for name in set(KNOWN_EVENT_NAMES_LIST)
        if KNOWN_EVENT_NAMES_LIST.count(name) > 1
    )
    malformed = sorted(name for name in KNOWN_EVENT_NAMES if not EVENT_NAME_PATTERN.fullmatch(name))

    assert duplicates == []
    assert malformed == []


def test_literal_observability_events_are_registered() -> None:
    unknown = [
        use.display()
        for use in _iter_literal_event_uses()
        if use.name not in KNOWN_EVENT_NAMES
    ]

    assert unknown == []


def _referenced_event_names() -> set[str]:
    """Registry names appearing as a string literal anywhere in production source.

    Deliberately textual rather than AST-based. An event name is often bound to
    a local before it is emitted -- see ``_event_name`` in web/sidecar_app.py,
    where the credit-refusal branch picks one of two names and passes it by
    variable -- and the literal-call scanner cannot see through that. Judging
    "still used" with it marked two live billing events as dead, and the
    obvious way to green the test would have deleted them.
    """
    blobs = [path.read_text(encoding="utf-8") for path in _production_python_files()]
    return {
        name
        for name in KNOWN_EVENT_NAMES
        if any(f'"{name}"' in blob or f"'{name}'" in blob for blob in blobs)
    }


def test_registered_events_are_still_used_or_intentionally_reserved() -> None:
    unused = sorted(KNOWN_EVENT_NAMES - _referenced_event_names())

    assert unused == []
