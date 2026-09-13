"""Resolve an explicitly positioned instant on independent state-change chains.

Only authored endpoint identity establishes order. Node/trigger IDs, input row
order and clip timestamps never supply a missing temporal relationship. A chain
represents one mutually exclusive state progression; independent chains may be
active together. Cycles or forks require a richer occurrence contract.
"""
from __future__ import annotations

from collections.abc import Mapping


class StateTransitionError(ValueError):
    """A transition topology or its declared instant is not unambiguous."""

    def __init__(self, message: str, *, instant: bool = False) -> None:
        super().__init__(message)
        self.code = 'APPEARANCE_INSTANT_REQUIRED' if instant else 'APPEARANCE_INPUT_REQUIRED'
        self.path = '/trigger_sides' if instant else '/triggers'


def _identity(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip()


def active_transition_states(
    transitions: Mapping[str, tuple[str, str]],
    sides: Mapping[str, str],
) -> frozenset[str]:
    """Return one active state per independent, directed, nonbranching chain.

    For A -> B -> C, the allowed side sequences are before/before (A),
    after/before (B), and after/after (C). Before/after is inconsistent.
    Untouched states are deliberately not returned; the caller retains them.
    Validation completes before a result is returned, and inputs are unchanged.
    """
    if not isinstance(transitions, Mapping) or not isinstance(sides, Mapping):
        raise StateTransitionError('Explicit transition and instant mappings required')
    if any(not _identity(key) for key in transitions) or any(not _identity(key) for key in sides):
        raise StateTransitionError('Transition identities must be exact nonempty strings')
    if set(sides) != set(transitions):
        raise StateTransitionError('Declare the side of every applicable transition exactly once', instant=True)
    if any(side not in ('before', 'after') for side in sides.values()):
        raise StateTransitionError('Each transition side must be before or after', instant=True)

    outgoing: dict[str, tuple[str, str]] = {}
    incoming: dict[str, str] = {}
    vertices: set[str] = set()
    for trigger_id, endpoints in transitions.items():
        if (not isinstance(endpoints, (tuple, list)) or len(endpoints) != 2
                or not all(_identity(value) for value in endpoints)):
            raise StateTransitionError('Each transition requires two exact state identities')
        before, after = endpoints
        if before == after:
            raise StateTransitionError('A transition must change its state identity')
        if before in outgoing or after in incoming:
            raise StateTransitionError('Branching, merging or repeated state transitions need explicit occurrence ordering')
        outgoing[before] = (after, trigger_id)
        incoming[after] = before
        vertices.update((before, after))

    visited: set[str] = set()
    active: set[str] = set()
    # Roots are independent. Sorting makes traversal deterministic without
    # inventing chronology between independent state chains.
    for root in sorted(vertices - incoming.keys()):
        current = selected = root
        seen_future = False
        visited.add(current)
        while current in outgoing:
            following, trigger_id = outgoing[current]
            side = sides[trigger_id]
            if side == 'before':
                seen_future = True
            elif seen_future:
                raise StateTransitionError('A later transition cannot be past while its predecessor is future', instant=True)
            else:
                selected = following
            if following in visited:
                raise StateTransitionError('Cyclic state transitions require explicit occurrence ordering')
            visited.add(following)
            current = following
        active.add(selected)
    if visited != vertices:
        raise StateTransitionError('Cyclic state transitions require explicit occurrence ordering')
    return frozenset(active)
