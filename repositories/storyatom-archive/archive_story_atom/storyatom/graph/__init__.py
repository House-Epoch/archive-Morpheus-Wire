"""Helpers that ORGANISE what the agents wrote into a graph a person can walk.

Four modules, one rule between them: **move, index, link and report — never
judge.** Nothing here rewrites an agent's field, mints a name, picks between two
readings or drops a node. Where a container has no title the fix is the prompt,
and the only thing this package will ever do about it is say so.

`resolve` is the scope-aware index every other module reads through. `spine`
returns the piece in delivery order as a tree and names everything that did not
attach. `derive` moves the pointers agents already wrote in their fields into the
table that indexes pointers — additively, idempotently, and never over an edge an
agent wrote. `report` says what is unnamed, misnamed or out of sequence and
repairs none of it. `navigate` walks from any node to what it touches, in both
directions.

The one thing worth stating twice: **`derive` is not inference.** It reads
`evt_id` off a frame — a pointer the agent declared, in a field the agent named —
and writes the row that makes it findable from the other end. It invents no
relationship. Where a declared pointer resolves to nothing it is reported, not
guessed at, which is the same line `query.dangling` sits on.
"""

from storyatom.graph.derive import (
    DERIVED,
    POINTERS,
    Declared,
    DeriveResult,
    Pointer,
    declared_edges,
    derived_by,
    is_derived,
    materialise,
)
from storyatom.graph.chrono import (
    AmbiguousChronoOrder,
    TemporalFault,
    coverage_matrix,
    ordered_chrono_events,
    temporal_grounding_problems,
)
from storyatom.graph.derive import pointers_for
from storyatom.graph.navigate import (
    IN,
    OUT,
    Link,
    Neighbourhood,
    Step,
    around,
    grouped,
    walk,
)
from storyatom.graph.report import (
    DUPLICATE_POSITION,
    DUPLICATE_TITLE,
    KINDS,
    ORDER_DISAGREES,
    SEQUENCE_GAP,
    SEQUENCE_START,
    TITLE_IS_A_LINE,
    UNATTACHED,
    UNTITLED,
    Finding,
    attachment,
    naming,
    ordering,
    review,
)
from storyatom.graph.resolve import NodeIndex, declared_ids, field_ids
from storyatom.graph.spine import (
    BY_CID,
    BY_DELIVERY_ORDER,
    BY_ID,
    CONTAINER_PREFIXES,
    Spine,
    Unattached,
    Unit,
    child_prefixes,
    floating_prefixes,
    scopes_with_containers,
    spine,
    tier_prefixes,
)

__all__ = [
    "BY_CID",
    "BY_DELIVERY_ORDER",
    "BY_ID",
    "CONTAINER_PREFIXES",
    "DERIVED",
    "AmbiguousChronoOrder",
    "TemporalFault",
    "DUPLICATE_POSITION",
    "DUPLICATE_TITLE",
    "IN",
    "KINDS",
    "ORDER_DISAGREES",
    "OUT",
    "POINTERS",
    "SEQUENCE_GAP",
    "SEQUENCE_START",
    "TITLE_IS_A_LINE",
    "UNATTACHED",
    "UNTITLED",
    "Declared",
    "DeriveResult",
    "Finding",
    "Link",
    "Neighbourhood",
    "NodeIndex",
    "Pointer",
    "Spine",
    "Step",
    "Unattached",
    "Unit",
    "around",
    "attachment",
    "child_prefixes",
    "coverage_matrix",
    "declared_edges",
    "declared_ids",
    "derived_by",
    "field_ids",
    "floating_prefixes",
    "grouped",
    "is_derived",
    "materialise",
    "naming",
    "ordered_chrono_events",
    "ordering",
    "pointers_for",
    "review",
    "temporal_grounding_problems",
    "scopes_with_containers",
    "spine",
    "tier_prefixes",
    "walk",
]
