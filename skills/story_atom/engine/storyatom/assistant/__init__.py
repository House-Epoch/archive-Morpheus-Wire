"""The assistant — contract §9. Outside the wave model, and it authors nothing.

Every other agent in v1.5 reads a payload and writes nodes that did not exist.
This one finds the node a person meant, works out what else that node touches,
and writes `{node, field, before, after}`. That framing is why it is the most
tractable part of the system despite being the only part users touch: the hard
problem is **resolution**, and the store is typed, so resolution is mostly
lookup.

`sdk` is the four tools plus the propose/apply pair. `gate_report` is the
on-demand cross-reading of the blind parallel lenses, which the gate calls for
rather than waiting to receive.

Three refusals hold across both modules, and they are the same refusal three
times: it mints no id in any namespace, it never applies a reading it resolved
ambiguously, and it never corrects, coerces or tidies an agent's stored output.
Where something must exist that does not, the answer is a scoped re-run of the
lens that owns the prefix.
"""

from storyatom.assistant.gate_report import (
    COORDINATE_COLLISION,
    DANGLING_REFERENCE,
    HUNTS,
    MIS_TIERED_CAST,
    REGISTER_CONFLICT,
    TIMELINE_DISAGREEMENT,
    UNCLAIMED_SOURCE,
    Finding,
    GateReport,
    gate_report,
)
from storyatom.assistant.sdk import (
    ABSENT,
    ASSISTANT_AUTHOR,
    UNRESOLVED,
    AssistantSDK,
    GrepHit,
    PatchSet,
    ProposedPatch,
)

__all__ = [
    "ABSENT",
    "ASSISTANT_AUTHOR",
    "COORDINATE_COLLISION",
    "DANGLING_REFERENCE",
    "HUNTS",
    "MIS_TIERED_CAST",
    "REGISTER_CONFLICT",
    "TIMELINE_DISAGREEMENT",
    "UNCLAIMED_SOURCE",
    "UNRESOLVED",
    "AssistantSDK",
    "Finding",
    "GateReport",
    "GrepHit",
    "PatchSet",
    "ProposedPatch",
    "gate_report",
]
