"""The gate report — one rendered view of where the registries disagree.

A gate that shows six registries and a good intention is not a gate. A person
stopping to look at wave 3 is not served by the output; they are served by the
places two blind readings of the same source cannot both be acted on. So this
hunts exactly six things, and it is produced **on demand**: with
`contradiction_agent` retired, nothing generates it unless a gate asks, which is
why `waves/gates.py` calls for it rather than waiting for it to arrive.

**The named failure is pedantry, and the next person to touch this file will want
to fix it with a number.** Handed six registries this will find four hundred
trivial mismatches — a name spelled two ways, a coordinate off by a row, a prop
called *the ledger* in one registry and *Sett's ledger* in another. Every finding
correct; the aggregate unreadable. An unreadable gate is not a gate, because
nobody reads it and it stops being the thing consulted before the expensive half
of the pipeline.

The instinct at that point is to add `severity: int` and sort. Do not. A count is
not a quality signal, and a rank invites the reader to stop partway down a list
whose tail was never ordered by anything real. **The filter is the directive:**

> Report a disagreement when acting on one reading rather than the other would
> change what gets drawn. Everything else is noise.

That is a filter with a reason, and it is applied at the point each hunt decides
what a finding *is*, which is why every one of them has a shape rather than a
threshold:

- dangling references group by **the thing that is missing**, not by each pointer
  at it, so forty citations of an undeclared person are one finding naming forty
  sources rather than forty findings.
- a coordinate collision is reported only where **no** row of a claim is indexed.
  A boundary off by a row draws the same picture; a stretch nothing indexed draws
  nothing.
- an unclaimed range is reported only where its rows **carry text**. A run of
  blank rows claims nothing because there is nothing in it to draw. That is a
  reading of the grid, not a minimum length.
- a timeline disagreement is reported only **within one lane**. Across lanes,
  disagreeing with source order is what a flashback is.
- a hunt whose other half never ran is **not run**, and says so. Reporting every
  node as uncovered because chrono has not executed yet is not a disagreement, it
  is an empty registry wearing four hundred findings.

Nothing here is scored, ranked or thresholded, and no dataclass in this module
carries a number. Findings come back in the order the six hunts are listed in
`agent_prompts/notes/assistant_agent.md`; that order is the note's, not a
priority.

Nothing here repairs anything either. A `crd_` handed words is fixed by
`cast_agent` running again, never by editing the report away — the finding plus
`AssistantSDK.propose` is a repair loop, and the finding alone is a note.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from storyatom import canon
from storyatom.assistant.sdk import STOPWORDS, AssistantSDK
from storyatom.intake.grid import Grid
from storyatom.intake.span import Span, find_spans
from storyatom.store.db import Node, Store, iter_strings
from storyatom.store.query import (
    dangling,
    gated_namespace_rows,
    orphan_parents,
    state_applies_overlaps,
    arc_progression_bounds,
    arcs_missing_progression,
    choreography_problems,
    states_missing_applies,
    unclaimed_dialogue_ids,
    unclaimed_rows,
)

if TYPE_CHECKING:  # policy is a run's configuration, not a dependency of the hunt
    from storyatom.policy import RunPolicy

__all__ = [
    "COORDINATE_COLLISION",
    "DANGLING_REFERENCE",
    "Finding",
    "GATED",
    "GateReport",
    "HUNTS",
    "MIS_TIERED_CAST",
    "REGISTER_CONFLICT",
    "TIMELINE_DISAGREEMENT",
    "ARC_PROGRESSION_BOUNDS",
    "CHOREOGRAPHY_BROKEN",
    "TEMPORAL_UNGROUNDED",
    "ARC_PROGRESSION_MISSING",
    "STATE_APPLIES_MISSING",
    "STATE_APPLIES_OVERLAP",
    "UNCLAIMED_DIALOGUE",
    "UNCLAIMED_SOURCE",
    "gate_report",
]

DANGLING_REFERENCE = "dangling_reference"
COORDINATE_COLLISION = "coordinate_collision"
UNCLAIMED_SOURCE = "unclaimed_source"
UNCLAIMED_DIALOGUE = "unclaimed_dialogue"
TIMELINE_DISAGREEMENT = "timeline_disagreement"
MIS_TIERED_CAST = "mis_tiered_cast"
REGISTER_CONFLICT = "register_conflict"
STATE_APPLIES_MISSING = "state_applies_missing"
STATE_APPLIES_OVERLAP = "state_applies_overlap"
ARC_PROGRESSION_MISSING = "arc_progression_missing"
ARC_PROGRESSION_BOUNDS = "arc_progression_bounds"
CHOREOGRAPHY_BROKEN = "choreography_broken"
TEMPORAL_UNGROUNDED = "temporal_ungrounded"
# The seventh, and the only one that is not a cross-reading of two lenses. It is
# a fact about the machinery: a namespace the run's freedom tier gated shut has
# rows in it. Contract §9 names it, and `write_report` performs the same read on
# every run whether or not a gate is ever opened.
GATED = "gated"

# Order is the note's list, not a priority. `unclaimed_dialogue` is mode A only:
# spk_ missing from every chr_.dialogue[] — never invented by extent overlap.
HUNTS: tuple[str, ...] = (
    DANGLING_REFERENCE,
    COORDINATE_COLLISION,
    UNCLAIMED_SOURCE,
    UNCLAIMED_DIALOGUE,
    TIMELINE_DISAGREEMENT,
    MIS_TIERED_CAST,
    REGISTER_CONFLICT,
    STATE_APPLIES_MISSING,
    STATE_APPLIES_OVERLAP,
    ARC_PROGRESSION_MISSING,
    ARC_PROGRESSION_BOUNDS,
    CHOREOGRAPHY_BROKEN,
    TEMPORAL_UNGROUNDED,
    GATED,
)

# Why each kind of finding changes what gets drawn. This is the directive
# written out per hunt, and it is what a reader uses instead of a priority
# column: if the sentence is not true of a finding, the hunt should not have
# emitted it.
DIRECTIVES: dict[str, str] = {
    DANGLING_REFERENCE: (
        "a pointer with no declared target is a person, place or object that will "
        "be missing from the finished piece, and this is the only place it becomes "
        "visible"
    ),
    COORDINATE_COLLISION: (
        "a claim on rows the index never touched cannot be drawn — one lens says "
        "something happens here and the other indexed nothing to render it with"
    ),
    UNCLAIMED_SOURCE: (
        "source no extent-emitting lens claimed is source nothing downstream can "
        "ever draw"
    ),
    UNCLAIMED_DIALOGUE: (
        "a spoken line chrono never listed on any chr_.dialogue[] has no delivery "
        "path — beats cannot place it by extent overlap (mode A only)"
    ),
    STATE_APPLIES_MISSING: (
        "a state_ with no chr_ in applies (and none recoverable from cause) cannot "
        "be routed onto pictures — the lane walk has nothing to cover"
    ),
    ARC_PROGRESSION_MISSING: (
        "an arc_ with no progression says where the person moved and never who "
        "they were between the turns — every agent composing an event inside a "
        "phase then has a from and a to and no way to know which is true yet"
    ),
    CHOREOGRAPHY_BROKEN: (
        "story-space that cites the index it runs before, or a required bridge "
        "attested to a row the source never wrote — the first is the loop the "
        "wave order exists to make impossible, and the second is a false "
        "citation, which reads as evidence in a way an absent one never does"
    ),
    ARC_PROGRESSION_BOUNDS: (
        "a progression phase whose chr_ range cannot be read covers nothing a "
        "containment test can find, so the phase reaches no picture at all — and "
        "it fails silently, because an arc with unusable bounds looks written"
    ),
    STATE_APPLIES_OVERLAP: (
        "two states of the same person and layer claim the same chr_ — wardrobe "
        "continuity along that lane is ambiguous"
    ),
    TIMELINE_DISAGREEMENT: (
        "two orderings of the same events inside one lane cut into two different "
        "sequences, and only one of them can be built"
    ),
    MIS_TIERED_CAST: (
        "a crowd is a visual mass with no mouth, so words attributed to one are "
        "words nothing downstream can put in anybody's balloon"
    ),
    REGISTER_CONFLICT: (
        "the look refuses something the visual spec specifies, and every frame is "
        "composed inside both"
    ),
    TEMPORAL_UNGROUNDED: (
        "a fact whose truth depends on when it occurs has no declared chr_ "
        "coordinate, so nothing downstream can join it to the spine"
    ),
    GATED: (
        "a wave this run's freedom tier never called has written rows, so what is "
        "in the graph is not what the run was configured to produce"
    ),
}

# The interpretive lenses. Their coordinates are **evidence** — I read this from
# here — so they never claim source themselves, which is exactly why a claim of
# theirs that the index does not cover is worth reporting.
#
# `dlg_` is **not** here. Spoken lines bind by mode A agent claim on
# `chr_.dialogue[]` (`UNCLAIMED_DIALOGUE`), not by extent-overlap with the
# chrono index. Putting dlg_ in this list would reintroduce mode B as a hunt.
READING_PREFIXES: tuple[str, ...] = (
    "rel_", "nar_", "ke_", "cfl_", "thm_", "lore_", "arc_", "vw_",
)

# The tier that cannot hold words. `xtr_` used to be here and is not any more:
# an extra who speaks in passing is the expected shape, not a fault, and reading
# it as one buried the real finding — a source full of speaking bodies and an
# empty `xtr_` tier — under a page of noise about the ones that did get declared.
# A `crd_` is still a mass rather than a mouth. It may be the speaker of an
# `implied` line, where the source says a crowd answered and gives no words; it
# may never be handed words of its own.
NON_SPEAKING_PREFIXES: tuple[str, ...] = ("crd_",)

# The one mode a `crd_` may speak in. Everything else in the enum puts words on
# the page, and a mass has no mouth to put them in.
WORDLESS_MODE = "implied"

# Where a line names its speaker. The scan used to read every string on the node,
# which reported a `crd_` in `addressee[]` — a target `dialogue_agent` is
# explicitly told to write, because `relation_agent` draws address edges onto
# crowds from that field.
SPEAKER_FIELD = "speaker"

# Fields on a `vis_` node that describe what ends up on screen. `evidence` and
# `kind` say how the reading was reached rather than what it looks like, and the
# id repeats the handle.
_NOT_DRAWN = frozenset({"evidence", "kind", "vis_id", "id", "name"})

_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Finding:
    """One disagreement, with the reason it is worth a person's attention.

    No number anywhere on it, deliberately. `directive` is what a severity column
    would have been standing in for, and it says the thing the number could not:
    why acting on one reading rather than the other changes what gets drawn.
    """

    kind: str
    summary: str
    directive: str
    cids: tuple[str, ...]
    spans: tuple[Span, ...]
    detail: str


@dataclass(frozen=True)
class GateReport:
    """A rendered view, never stored nodes. The assistant mints nothing.

    `not_run` is not an afterthought. A report with no register conflicts because
    `visuals_agent` has not executed looks identical to a report with no register
    conflicts because there are none, and the difference is the whole value of
    opening the gate.
    """

    project: str
    scope: str
    freedom: str
    findings: tuple[Finding, ...]
    not_run: tuple[str, ...]

    def by_kind(self) -> dict[str, list[Finding]]:
        """Findings grouped by hunt, in the note's order. Empty hunts are omitted."""
        grouped: dict[str, list[Finding]] = {}
        for finding in self.findings:
            grouped.setdefault(finding.kind, []).append(finding)
        return {kind: grouped[kind] for kind in HUNTS if kind in grouped}

    def render(self) -> str:
        """The gate's one page."""
        lines = [
            f"# Gate report — {self.project}",
            "",
            f"Scope: {self.scope} · freedom: {self.freedom}",
            "",
        ]
        grouped = self.by_kind()
        if not grouped:
            lines.append("No disagreement worth acting on.")
        for kind, findings in grouped.items():
            lines += ["", f"## {kind.replace('_', ' ')}", "", f"_{DIRECTIVES[kind]}_", ""]
            for finding in findings:
                lines.append(f"- **{finding.summary}**")
                if finding.detail:
                    lines.append(f"  - {finding.detail}")
        if self.not_run:
            lines += ["", "## Not run", ""]
            lines.extend(f"- {reason}" for reason in self.not_run)
        return "\n".join(lines)


def gate_report(store: Store, grid: Grid, *, policy: "RunPolicy") -> GateReport:
    """Read the store against the grid and report where two lenses cannot both be right.

    Produced on demand. Nothing schedules it, nothing caches it, and nothing it
    returns is written back — the report is a view, and giving it a namespace
    would make the assistant a lens with no role prompt and no named failure
    modes.
    """
    sdk = AssistantSDK(store, grid=grid)
    findings: list[Finding] = []
    not_run: list[str] = []

    chrono = sdk.search(prefix="chr_")
    events = _events(chrono)

    findings.extend(_dangling(store))
    findings.extend(_collisions(sdk, events, not_run))
    findings.extend(_unclaimed(store, grid, not_run))
    findings.extend(_unclaimed_dialogue(store, events, not_run))
    findings.extend(_timeline(sdk, events, not_run))
    findings.extend(_mis_tiered(sdk, not_run))
    findings.extend(_register(sdk, not_run))
    findings.extend(_state_applies(store, not_run))
    findings.extend(_arc_progression(store))
    findings.extend(_choreography(store))
    findings.extend(_temporal_grounding(store))
    findings.extend(_gated(store, policy, not_run))

    order = {kind: index for index, kind in enumerate(HUNTS)}
    findings.sort(key=lambda f: (order[f.kind], f.cids, f.summary))
    return GateReport(
        project=store.project,
        scope=policy.scope.name,
        freedom=policy.freedom.tier,
        findings=tuple(findings),
        not_run=tuple(not_run),
    )


# --------------------------------------------------------------------------- #
# 1 · Dangling references
# --------------------------------------------------------------------------- #

def _dangling(store: Store) -> list[Finding]:
    """Pointers with nothing at the other end, grouped by the missing id.

    The grouping is the anti-pedantry move and it drops nothing: forty citations
    of an undeclared person become one finding that names all forty sources. Forty
    findings would be forty true statements about one omission.

    **Two kinds of pointer, one hunt.** `query.dangling` reads the pointers
    written *beside* a node — its edges, its fields, the ids in its prose.
    `query.orphan_parents` reads the one written *inside* an identity: an owned
    id spells its parent into itself, so `subloc_sunroot_shelf` names a
    `loc_sunroot` that appears in no edge, no field and no body and is invisible
    to a scan. They are the same finding — a pointer with no declared target —
    so they group together under the missing id rather than becoming an eighth
    hunt with the same directive.
    """
    grouped: dict[str, list[str]] = {}
    for hit in dangling(store):
        grouped.setdefault(hit.cid, []).append(f"{hit.source_cid} ({hit.where} {hit.detail})".strip())
    for orphan in orphan_parents(store):
        grouped.setdefault(orphan.owner_cid, []).append(
            f"{orphan.cid} (owner segment of its own id)"
        )

    findings: list[Finding] = []
    for missing, sources in sorted(grouped.items()):
        namespace = canon.namespace_for(missing)
        owner = namespace.agent if namespace is not None else "no agent in the roster"
        findings.append(
            Finding(
                kind=DANGLING_REFERENCE,
                summary=f"{missing} is pointed at and declared by no node",
                directive=DIRECTIVES[DANGLING_REFERENCE],
                cids=(missing, *sorted({s.split(" ")[0] for s in sources})),
                spans=(),
                detail=(
                    f"{owner} owns that prefix and never declared it. "
                    f"Pointed at by: " + "; ".join(sorted(sources))
                ),
            )
        )
    return findings


# --------------------------------------------------------------------------- #
# 2 · Coordinate collisions
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class _Event:
    """One `chr_` node reduced to what a cross-reading needs from it."""

    cid: str
    ordinal: int | None
    lane: str
    spans: tuple[Span, ...]


def _events(nodes: Sequence[Node]) -> list[_Event]:
    """The chrono index, read for order and extent.

    Coordinates are gathered from everywhere in the node rather than from a field
    called `extent`, the same way `query.unclaimed_rows` does it: a bullet written
    in the shorthand language carries its range inline, and depending on one key
    name would make the hunt silently blind to a node that spelled it differently.
    `lane` is read by name because a lane has nowhere else to live.
    """
    out: list[_Event] = []
    for node in nodes:
        parsed = canon.parse(node.cid)
        lane = node.fields.get("lane")
        out.append(
            _Event(
                cid=node.cid,
                ordinal=None if parsed is None else parsed.ordinal,
                lane=lane if isinstance(lane, str) else "",
                spans=tuple(_spans_of(node)),
            )
        )
    return out


def _collisions(sdk: AssistantSDK, events: Sequence[_Event], not_run: list[str]) -> list[Finding]:
    """Claims on rows the index never touched.

    The note's own example: `narrative_agent` treats r0456–r0470 as a turning
    point and `chrono_agent` indexed no event there at all. Reported only where
    **no** row of the claim is indexed — a claim overlapping an event by one row
    is the same moment described with different boundaries, and both readings draw
    the same picture.
    """
    if not events:
        not_run.append(
            "coordinate collisions — chrono_agent has written no chr_ nodes, so "
            "there is no second reading to disagree with"
        )
        return []

    indexed = _rows_of(event.spans for event in events)
    findings: list[Finding] = []
    for prefix in READING_PREFIXES:
        for node in sdk.search(prefix=prefix):
            spans = _spans_of(node)
            if not spans:
                continue
            rows = _rows_of([spans])
            if rows & indexed:
                continue
            findings.append(
                Finding(
                    kind=COORDINATE_COLLISION,
                    summary=(
                        f"{node.cid} claims rows chrono_agent indexed no event in"
                    ),
                    directive=DIRECTIVES[COORDINATE_COLLISION],
                    cids=(node.cid,),
                    spans=tuple(spans),
                    detail=(
                        f"{node.authored_by} claims "
                        + ", ".join(span.render() for span in spans)
                        + "; no chr_ extent covers any row of it."
                    ),
                )
            )
    return findings


# --------------------------------------------------------------------------- #
# 3b · Unclaimed dialogue (mode A)
# --------------------------------------------------------------------------- #

def _unclaimed_dialogue(
    store: Store, events: Sequence[_Event], not_run: list[str]
) -> list[Finding]:
    """Every `spk_` must appear on some `chr_.dialogue[]` — agent claim only.

    Does not invent bindings from extent overlap. Empty chrono means the hunt
    cannot run (no claim lists to disagree with).
    """
    if not events:
        not_run.append(
            "unclaimed dialogue — chrono_agent has written no chr_ nodes, so "
            "there is no dialogue[] claim list to check against"
        )
        return []
    missing = unclaimed_dialogue_ids(store)
    if not missing:
        return []
    # One finding naming every unclaimed line — not one finding per line —
    # so the gate stays readable (same grouping rule as dangling).
    preview = ", ".join(missing[:12])
    if len(missing) > 12:
        preview += f", … (+{len(missing) - 12} more)"
    return [
        Finding(
            kind=UNCLAIMED_DIALOGUE,
            summary=(
                f"{len(missing)} speech tag(s) never claimed on any "
                f"chr_.dialogue[]"
            ),
            directive=DIRECTIVES[UNCLAIMED_DIALOGUE],
            cids=tuple(missing),
            spans=(),
            detail=(
                f"Mode A only: chrono must list each performable speech tag on the "
                f"progress point that delivers it. Unclaimed: {preview}. Beats must "
                f"not invent bindings by extent overlap."
            ),
        )
    ]


# --------------------------------------------------------------------------- #
# 3c · State applies coverage (lane routing)
# --------------------------------------------------------------------------- #

def _state_applies(store: Store, not_run: list[str]) -> list[Finding]:
    """state_ must claim chr_ ranges; bases must not double-claim a chr_."""
    states = list(store.nodes(prefix="state_"))
    if not states:
        # Empty registry is not itself a hunt — cast body-only means states
        # discover from story; zero states can be honest for a short piece.
        return []

    findings: list[Finding] = []
    missing = states_missing_applies(store)
    if missing:
        preview = ", ".join(missing[:12])
        if len(missing) > 12:
            preview += f", … (+{len(missing) - 12} more)"
        findings.append(
            Finding(
                kind=STATE_APPLIES_MISSING,
                summary=(
                    f"{len(missing)} state_(s) have no chr_ in applies "
                    f"(and none in cause)"
                ),
                directive=DIRECTIVES[STATE_APPLIES_MISSING],
                cids=tuple(missing),
                spans=(),
                detail=(
                    f"Each state must list applies on one lane. Missing: {preview}."
                ),
            )
        )

    overlaps = state_applies_overlaps(store)
    if overlaps:
        # Group by cast so the gate stays scannable.
        detail_bits = [
            f"{cast} · {layer} · {chr_id}: {pair}"
            for cast, layer, chr_id, pair in overlaps[:20]
        ]
        if len(overlaps) > 20:
            detail_bits.append(f"… (+{len(overlaps) - 20} more)")
        all_cids: list[str] = []
        for _, _, _, pair in overlaps:
            all_cids.extend(pair.split("|"))
        findings.append(
            Finding(
                kind=STATE_APPLIES_OVERLAP,
                summary=(
                    f"{len(overlaps)} person/layer/chr collision(s) in state "
                    f"applies ranges"
                ),
                directive=DIRECTIVES[STATE_APPLIES_OVERLAP],
                cids=tuple(sorted(set(all_cids))),
                spans=(),
                detail="; ".join(detail_bits),
            )
        )
    return findings


# --------------------------------------------------------------------------- #
# 3e · Story-space, and the ordering that makes it an input
# --------------------------------------------------------------------------- #

def _choreography(store: Store) -> list[Finding]:
    """cho_ must not cite chr_, and a required bridge must carry no extent."""
    problems = choreography_problems(store)
    if not problems:
        return []
    detail_bits = [f"{cid}: {why}" for cid, why in problems[:20]]
    if len(problems) > 20:
        detail_bits.append(f"… (+{len(problems) - 20} more)")
    return [
        Finding(
            kind=CHOREOGRAPHY_BROKEN,
            summary=f"{len(problems)} cho_ entr(ies) break the story-space contract",
            directive=DIRECTIVES[CHOREOGRAPHY_BROKEN],
            cids=tuple(sorted({cid for cid, _ in problems})),
            spans=(),
            detail="; ".join(detail_bits),
        )
    ]


def _temporal_grounding(store: Store) -> list[Finding]:
    from storyatom.graph.chrono import temporal_grounding_problems

    problems = temporal_grounding_problems(store)
    if not problems:
        return []
    detail_bits = [f"{item.cid}: {item.reason}" for item in problems[:20]]
    if len(problems) > 20:
        detail_bits.append(f"… (+{len(problems) - 20} more)")
    return [
        Finding(
            kind=TEMPORAL_UNGROUNDED,
            summary=f"{len(problems)} time-dependent node(s) do not resolve onto chr_",
            directive=DIRECTIVES[TEMPORAL_UNGROUNDED],
            cids=tuple(item.cid for item in problems),
            spans=(),
            detail="; ".join(detail_bits),
        )
    ]


# --------------------------------------------------------------------------- #
# 3d · Arc progression coverage (character continuity over chr_)
# --------------------------------------------------------------------------- #

def _arc_progression(store: Store) -> list[Finding]:
    """arc_ must walk the person across the timeline, in ranges that can be read."""
    if not list(store.nodes(prefix="arc_")):
        # An empty registry is honest: a piece can legitimately have no arc, and
        # arc_agent declines a call rather than writing an empty node.
        return []

    findings: list[Finding] = []
    missing = arcs_missing_progression(store)
    if missing:
        preview = ", ".join(missing[:12])
        if len(missing) > 12:
            preview += f", … (+{len(missing) - 12} more)"
        findings.append(
            Finding(
                kind=ARC_PROGRESSION_MISSING,
                summary=f"{len(missing)} arc_(s) carry no progression phase",
                directive=DIRECTIVES[ARC_PROGRESSION_MISSING],
                cids=tuple(missing),
                spans=(),
                detail=(
                    f"Each arc walks its cast_ across the chr_ it appears in, in "
                    f"bounded phases. Missing: {preview}."
                ),
            )
        )

    bounds = arc_progression_bounds(store)
    if bounds:
        detail_bits = [
            f"{cid} phase {index}: {why}" for cid, index, why in bounds[:20]
        ]
        if len(bounds) > 20:
            detail_bits.append(f"… (+{len(bounds) - 20} more)")
        findings.append(
            Finding(
                kind=ARC_PROGRESSION_BOUNDS,
                summary=f"{len(bounds)} progression phase(s) with an unreadable chr_ range",
                directive=DIRECTIVES[ARC_PROGRESSION_BOUNDS],
                cids=tuple(sorted({cid for cid, _, _ in bounds})),
                spans=(),
                detail="; ".join(detail_bits),
            )
        )
    return findings


# --------------------------------------------------------------------------- #
# 3 · Unclaimed source
# --------------------------------------------------------------------------- #

def _unclaimed(store: Store, grid: Grid, not_run: list[str]) -> list[Finding]:
    """Stretches of grid no extent-emitting node claimed, that carry text.

    Coverage is read from extents rather than counted, and the filter is the grid
    itself: a run of blank rows claims nothing because there is nothing in it to
    draw, and a run that carries words is a region nothing downstream can ever
    render. That is a reading of the source, not a minimum gap length — a
    threshold would have to pick a number and every number here would be
    arbitrary.
    """
    if not grid.rows:
        not_run.append("unclaimed source — the grid holds no rows")
        return []

    findings: list[Finding] = []
    for lo, hi in unclaimed_rows(store, len(grid.rows)):
        for span in _text_bearing(grid, lo, hi):
            findings.append(
                Finding(
                    kind=UNCLAIMED_SOURCE,
                    summary=f"{span.render()} is claimed by no extent",
                    directive=DIRECTIVES[UNCLAIMED_SOURCE],
                    cids=(),
                    spans=(span,),
                    detail=(
                        "No dlg_, chr_ or mov_ node claims these rows, and they "
                        "carry text: " + _first_line(grid, span)
                    ),
                )
            )
    return findings


def _text_bearing(grid: Grid, lo: int, hi: int) -> list[Span]:
    """The runs inside an unclaimed range whose rows actually carry words."""
    runs: list[Span] = []
    start: int | None = None
    for r in range(lo, hi + 1):
        row = grid.row(r)
        has_text = row is not None and bool(row.text.strip())
        if has_text and start is None:
            start = r
        elif not has_text and start is not None:
            runs.append(Span(start, None, r - 1, None))
            start = None
    if start is not None:
        runs.append(Span(start, None, hi, None))
    return runs


def _first_line(grid: Grid, span: Span) -> str:
    row = grid.row(span.r_from)
    return "" if row is None else row.text.strip()


# --------------------------------------------------------------------------- #
# 4 · Timeline disagreements
# --------------------------------------------------------------------------- #

def _timeline(sdk: AssistantSDK, events: Sequence[_Event], not_run: list[str]) -> list[Finding]:
    """Where `narrative_agent` orders one lane's events against `chrono_agent`.

    They ran blind and in parallel, so a thread's `events[]` — coordinate ranges,
    in the order the thread runs — is an independent ordering of the same
    material the index numbered in source order.

    Only a disagreement **inside one lane** is reported. A thread that runs
    lane_2 before lane_1 is a flashback, which is the thing lanes exist to record;
    calling that a disagreement would report every non-linear story as broken.
    """
    threads = sdk.search(prefix="nar_")
    if not events or not threads:
        missing = "chrono_agent" if not events else "narrative_agent"
        not_run.append(
            f"timeline disagreements — {missing} has written nothing, and a "
            f"disagreement needs two readings"
        )
        return []

    findings: list[Finding] = []
    for thread in threads:
        ordering = _thread_order(thread, events)
        for (first, second) in zip(ordering, ordering[1:]):
            if first.lane != second.lane or not first.lane:
                continue
            if first.ordinal is None or second.ordinal is None:
                continue
            if second.ordinal >= first.ordinal:
                continue
            findings.append(
                Finding(
                    kind=TIMELINE_DISAGREEMENT,
                    summary=(
                        f"{thread.cid} runs {first.cid} before {second.cid}; "
                        f"chrono_agent indexed them the other way in {first.lane}"
                    ),
                    directive=DIRECTIVES[TIMELINE_DISAGREEMENT],
                    cids=(thread.cid, first.cid, second.cid),
                    spans=tuple(first.spans[:1]) + tuple(second.spans[:1]),
                    detail=(
                        f"Both sit in {first.lane}, so this is not a flashback: one "
                        f"of the two orderings is the cut that gets built."
                    ),
                )
            )
    return findings


def _thread_order(thread: Node, events: Sequence[_Event]) -> list[_Event]:
    """The thread's `events[]` resolved to chrono events, in the thread's order.

    `events[]` is coordinate ranges rather than `chr_` ids by design — narrative
    ran before it could have seen them — so the join is by overlap. An item that
    overlaps nothing is skipped here and reported by the collision hunt, which is
    where a claim on unindexed rows belongs.
    """
    raw = thread.fields.get("events")
    if not isinstance(raw, (list, tuple)):
        return []
    ordered: list[_Event] = []
    for item in raw:
        spans = [span for _, text in iter_strings(item) for span in find_spans(text)]
        if not spans:
            continue
        rows = _rows_of([spans])
        hit = next(
            (event for event in events if rows & _rows_of([event.spans])),
            None,
        )
        if hit is not None:
            ordered.append(hit)
    return ordered


# --------------------------------------------------------------------------- #
# 5 · Mis-tiered cast
# --------------------------------------------------------------------------- #

def _mis_tiered(sdk: AssistantSDK, not_run: list[str]) -> list[Finding]:
    """A `crd_` named as the speaker of a line that carries words.

    An `xtr_` with a line is no longer reported. The tier is a declaration of how
    much pipeline a person consumes, and a body who says one thing in passing
    consumes almost none — `cast_agent` is told to file exactly those bodies as
    extras and `dialogue_agent` is told to attribute to them, so a hunt that read
    every one as a fault would bury the finding that matters under the ones that
    do not.

    What survives is the case with no reading at all: a crowd handed words. A
    mass may be the speaker of an `implied` line, where the source says the room
    answered and never says what it said. It cannot be handed a quotation,
    because there is no mouth to put one in and nothing downstream can draw it.
    Reported, grouped by the crowd, and repaired by `cast_agent` running again —
    promoting one here would be this module authoring cast.
    """
    lines = sdk.search(prefix="dlg_")
    if not lines:
        not_run.append(
            "mis-tiered cast — dialogue_agent has written no dlg_ nodes, so no "
            "line has been attributed to anyone yet"
        )
        return []

    grouped: dict[str, list[str]] = {}
    for line in lines:
        if str(line.fields.get("mode", "")) == WORDLESS_MODE:
            continue
        for path, text in iter_strings(line.fields):
            if path != SPEAKER_FIELD and not path.startswith(SPEAKER_FIELD + "."):
                continue
            for _, _, cid in canon.find_cids(text):
                if cid.startswith(NON_SPEAKING_PREFIXES):
                    grouped.setdefault(cid, []).append(f"{line.cid}.{path}")

    findings: list[Finding] = []
    for person, where in sorted(grouped.items()):
        findings.append(
            Finding(
                kind=MIS_TIERED_CAST,
                summary=f"{person} was declared a crowd and dialogue_agent gave it words",
                directive=DIRECTIVES[MIS_TIERED_CAST],
                cids=(person, *sorted({w.split(".")[0].split(" ")[0] for w in where})),
                spans=(),
                detail=(
                    "Attributed at: " + "; ".join(sorted(set(where)))
                    + ". A crowd may be the speaker of an implied line and never "
                    "of a spoken one — a line that needed a single mouth belongs "
                    "to a body, cast_ or xtr_. This is a scoped re-run of "
                    "cast_agent, not an edit."
                ),
            )
        )
    return findings


# --------------------------------------------------------------------------- #
# 6 · Register conflicts
# --------------------------------------------------------------------------- #

def _register(sdk: AssistantSDK, not_run: list[str]) -> list[Finding]:
    """What the look refuses, specified by the visual spec.

    `aesthetic_agent` and `visuals_agent` also ran blind, and `restraint` is the
    field that says what the look explicitly refuses. A look that refuses
    saturation under a palette built on it is two instructions every frame is
    composed inside, and only one of them can be followed.

    This is the fuzziest of the six because it is the only one joined by words
    rather than by an id or a coordinate, so the finding **quotes both sides
    verbatim** and asserts nothing about which is right. The stemming is
    deliberately crude — enough that *saturation* and *saturated* meet, not
    enough to pretend it understands English.
    """
    looks = sdk.search(prefix="aes_")
    specs = sdk.search(prefix="vis_")
    if not looks or not specs:
        missing = "aesthetic_agent" if not looks else "visuals_agent"
        not_run.append(
            f"register conflicts — {missing} has written nothing, and a conflict "
            f"needs both readings"
        )
        return []

    findings: list[Finding] = []
    for look in looks:
        restraint = look.fields.get("restraint")
        if not isinstance(restraint, str) or not restraint.strip():
            continue
        refused = {_stem(word): word for word in _content(restraint)}
        if not refused:
            continue
        for spec in specs:
            for name, value in spec.fields.items():
                if str(name).lower() in _NOT_DRAWN:
                    continue
                for path, text in iter_strings(value, str(name)):
                    shared = sorted(
                        {refused[stem] for stem in map(_stem, _content(text)) if stem in refused}
                    )
                    if not shared:
                        continue
                    findings.append(
                        Finding(
                            kind=REGISTER_CONFLICT,
                            summary=(
                                f"{look.cid} refuses {', '.join(shared)}; "
                                f"{spec.cid}.{path} specifies it"
                            ),
                            directive=DIRECTIVES[REGISTER_CONFLICT],
                            cids=(look.cid, spec.cid),
                            spans=(),
                            detail=(
                                f"restraint: {restraint.strip()!r} · "
                                f"{spec.cid}.{path}: {text.strip()!r}"
                            ),
                        )
                    )
    return findings


def _content(text: str) -> list[str]:
    """Content words of a description. Query-side; nothing stored is filtered."""
    return [
        word for word in _WORD.findall(text.lower())
        if len(word) >= 4 and word not in STOPWORDS
    ]


def _stem(word: str) -> str:
    """Crude enough that *saturation* and *saturated* meet, and no cleverer.

    A real stemmer would be a dependency and a false promise: this hunt joins by
    words and the finding quotes both sides so a person decides, which is the
    only honest shape for a match this soft.
    """
    for suffix in ("ness", "ings", "ing", "ion", "ies", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


# --------------------------------------------------------------------------- #
# 7 · Gated namespaces
# --------------------------------------------------------------------------- #

def _gated(store: Store, policy: "RunPolicy", not_run: list[str]) -> list[Finding]:
    """Rows in a namespace this run's freedom tier never called an agent for.

    The odd one out of the seven, and deliberately: the other six read two lenses
    against each other, and this one reads the machinery against its own
    configuration. It is still not a judgment about content — nothing here opens
    a line. Under STRICT `agents_for("3.2", policy)` returns an empty list, so a
    `dlgx_` row is not a line the code disliked, it is proof that a wave which
    should never have run, ran.

    Above STRICT nothing is gated, and that is said out loud in `not_run` rather
    than reported as a clean result: "no gated rows because nothing is gated" and
    "no gated rows because the gate held" are different facts.
    """
    if policy.runs_freedom_gated():
        not_run.append(
            f"gated namespaces — freedom is {policy.freedom.tier} and no wave is "
            f"gated on this run, so there is no namespace that should be empty"
        )
        return []

    rows = gated_namespace_rows(store, policy)
    if not rows:
        return []

    grouped: dict[str, list[Node]] = {}
    for node in rows:
        namespace = canon.namespace_for(node.cid)
        grouped.setdefault(
            namespace.prefix if namespace is not None else node.type, []
        ).append(node)

    findings: list[Finding] = []
    for prefix, nodes in sorted(grouped.items()):
        namespace = canon.namespace_for(prefix)
        owner = namespace.agent if namespace is not None else "no agent in the roster"
        findings.append(
            Finding(
                kind=GATED,
                summary=(
                    f"{len(nodes)} node(s) in {prefix}, which {policy.freedom.tier} "
                    f"gated shut"
                ),
                directive=DIRECTIVES[GATED],
                cids=tuple(node.cid for node in nodes),
                spans=(),
                detail=(
                    f"{owner} is not dispatched at all on a {policy.freedom.tier} "
                    f"run, so no payload was built and no model was asked. These "
                    f"rows are reported and left exactly as they are — what to do "
                    f"about them is yours to decide. Written by: "
                    + "; ".join(sorted({node.authored_by for node in nodes}))
                ),
            )
        )
    return findings


# --------------------------------------------------------------------------- #
# Coordinates
# --------------------------------------------------------------------------- #

def _spans_of(node: Node) -> list[Span]:
    """Every coordinate written anywhere on a node, fields and body alike.

    Agents write coordinates inline in running prose as well as in a field, so a
    scan that read one named key would be blind to the bullet that carries its
    own range. Nothing is normalised: an inverted span is read for the rows
    between its endpoints and stored exactly as the agent wrote it.
    """
    spans: list[Span] = []
    for _, text in iter_strings(node.fields):
        spans.extend(find_spans(text))
    spans.extend(find_spans(node.body))
    return spans


def _rows_of(groups: Iterable[Sequence[Span]]) -> set[int]:
    rows: set[int] = set()
    for spans in groups:
        for span in spans:
            lo, hi = sorted((span.r_from, span.r_to))
            rows.update(range(max(1, lo), hi + 1))
    return rows
