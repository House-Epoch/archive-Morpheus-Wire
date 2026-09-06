"""Revision-pinned exact dependency traversal without a fixed hop cutoff."""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Iterable
from storyatom.contracts import ContractError


@dataclass(frozen=True)
class Closure:
    records: dict[str, Any]
    required_ids: tuple[str, ...]
    unresolved_ids: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return not self.unresolved_ids


def resolve_required(roots: Iterable[str], *, revision: str,
                     lookup: Callable[[str, str], Any | None],
                     dependencies: Callable[[Any], Iterable[str]],
                     max_objects: int = 100_000) -> Closure:
    """The caller supplies typed required edges, never fuzzy prose matches.

    Resource exhaustion is an explicit failure; a partial closure is not
    returned as success. Missing records remain named and are never replaced.
    """
    queue = deque(sorted(set(roots)))
    visited: set[str] = set()
    records: dict[str, Any] = {}
    missing: set[str] = set()
    while queue:
        identity = queue.popleft()
        if identity in visited:
            continue
        if len(visited) >= max_objects:
            raise ContractError("CONTEXT_OVERFLOW", "/required_ids", "required closure exceeds configured capacity")
        visited.add(identity)
        value = lookup(identity, revision)
        if value is None:
            missing.add(identity)
            continue
        records[identity] = value
        queue.extend(sorted(set(dependencies(value)) - visited))
    return Closure(records, tuple(sorted(visited)), tuple(sorted(missing)))
