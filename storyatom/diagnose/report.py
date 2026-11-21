"""The reading surface: a `Record` rendered for somebody about to tune prompts.

`checks` produces findings and `record` collects them into an observation. This
turns one into a page, and the ordering is the whole design. A log is ordered by
when things happened, which is the order least useful to a person holding a role
prompt open in the next window. This is ordered the way the work is done:

  1. **The headline** — first cause, one sentence. The earliest wave with a
     finding is the one every later wave composed on top of, so it goes first
     whatever it looks like beside a louder wave-7 fault.
  2. **The work list** — grouped by `fix_class`, then by the `prompt` pointer
     inside it. All the `prompt_wording` edits together, all the
     `missing_example` ones together, because that is how somebody actually
     works: open one file, make every edit it needs, close it.
  3. **The per-agent table** — and the column that matters is GAP. `212 emitted
     and 70 landed` is the sentence that says everything, and it says it without
     a single finding being read.
  4. **Coverage** per wave.
  5. **What is clean** — named, and kept separate from what was never observed.
     A record that lists only faults gives no way to tell a healthy agent from an
     agent nobody looked at, and those two want opposite responses.

**Nothing here is a verdict.** No section returns a status, nothing is scored,
and no caller is given a number to threshold. The `check` command that prints
this always exits zero, and the reason is written at `cli.cmd_check`.

**It renders a record; it never computes one.** Every number on the page comes
off the observation — the report cannot go and look, because a report that could
find its own input could disagree with the record it claims to be rendering.

**It reads a record loosely and on purpose.** A `Record` arrives as the object
`record.observe` built or as the document `record.to_dict` wrote, and `render`
has to draw the same page from either — a person diffing two saved observations
by hand is doing the thing this layer exists for. So the record is read through
`_get`, which takes an attribute or a key; the surface it reads is named in
`Reading` below and nowhere else.

**The causal order comes from the record, not from here.** `record` already
separates a first cause from a consequence and says which earlier finding
accounts for which, so the headline picks among the first causes rather than
re-deriving the chain. Two answers to *what went wrong first* is one too many,
and the one with the artifacts in front of it wins.

Severity is this module's own reading and is not part of the contract. `Finding`
carries no severity because a check has no opinion — but a table with a column
for "how many findings" and no sense of what they cost is a table that sorts a
lost namespace beside a re-emitted tag. `_SEVERITY` classifies by **what
happened to the node**, which is a protocol fact and not a judgement: it is gone,
or it is there and something that should join to it does not, or it is there and
joins and the cost is findability. The table is keyed on the check-name constants
imported from `checks`, so a renamed check is an ImportError here rather than a
row that silently drops to the default.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from storyatom.diagnose.checks import (
    COORDINATES_EXTENT_ABSENT,
    COORDINATES_EXTENT_FROM_EVIDENCE,
    COORDINATES_MODE_NONE,
    COORDINATES_MULTI_RANGE_LOST,
    COORDINATES_UNPARSEABLE,
    COVERAGE_UNCLAIMED_ROWS,
    COVERAGE_UNREFERENCED,
    SPEECH_BARE_DLG,
    SPEECH_TAG_DUPLICATED,
    SPEECH_TAG_UNPLACED,
    SPEECH_TAGS_SHARE_HAPPENING,
    ENVELOPE_CID_KEY,
    ENVELOPE_CID_MISSING,
    ENVELOPE_HAS_MORE_TRUE,
    ENVELOPE_HAS_MORE_TYPE,
    ENVELOPE_MISSING_KEY,
    ENVELOPE_NESTED_NODE,
    ENVELOPE_NOT_OBJECT,
    ENVELOPE_PARSE,
    ENVELOPE_ROSTER_ROW_IS_NODE,
    ENVELOPE_ROW_NOT_OBJECT,
    ENVELOPE_UNEXPECTED_ROSTER,
    FIX_CLASSES,
    IDENTITY_DUPLICATE_IN_CALL,
    IDENTITY_FOREIGN_NAMESPACE,
    IDENTITY_GRAMMAR,
    IDENTITY_INSTANCE_COLLISION,
    IDENTITY_ORPHAN_PARENT,
    PATCH_FOREIGN_FIELD,
    PATCH_MISSING_KEY,
    PATCH_TARGET_MISSING,
    PATCH_WRONG_NAMESPACE,
    POINTER_DANGLING_EDGE,
    POINTER_DANGLING_FIELD,
    POINTER_DANGLING_PROSE,
    TAGS_ILLEGAL_VALUE,
    TAGS_PAIR_IN_KEY,
    TAGS_NOT_AN_OBJECT,
    TAGS_PROVENANCE_CONTRADICTS,
    TAGS_PROVENANCE_REEMITTED,
    TAGS_UNKNOWN_NAMESPACE,
    Finding,
)
from storyatom.diagnose.record import CAUSE_FIRST, finding_key
from storyatom.store.query import EXTENT_PREFIXES
from storyatom.waves.spec import AGENTS, WAVE_ORDER

__all__ = [
    "SEVERITIES",
    "SEVERITY_BROKEN",
    "SEVERITY_LOST",
    "SEVERITY_NOTED",
    "AgentRow",
    "Item",
    "Reading",
    "agent_table",
    "clean_section",
    "coverage_section",
    "derived_coverage",
    "dumps",
    "headline",
    "render",
    "render_delta",
    "render_history",
    "severity_of",
    "to_json",
    "work_list",
]


# --------------------------------------------------------------------------- #
# Severity — what happened to the node, which is a fact and not an opinion
# --------------------------------------------------------------------------- #

#: The node is not in the graph. Nothing downstream can point at it, and no
#: problem count anywhere says so, because nothing was rejected — in most of
#: these the node was never offered.
SEVERITY_LOST = "lost"
#: The node is in the graph, and something that should join to it does not: a
#: pointer that lands nowhere, an id in the wrong namespace, an extent that reads
#: as no range, a stretch of source no lens claimed.
SEVERITY_BROKEN = "broken"
#: The node is in the graph and joins. What it costs is findability, or tokens,
#: or a second place for a fact to be wrong from.
SEVERITY_NOTED = "noted"

SEVERITIES: tuple[str, ...] = (SEVERITY_LOST, SEVERITY_BROKEN, SEVERITY_NOTED)

_SEVERITY: dict[str, str] = {
    # Lost: the row never reached the store.
    ENVELOPE_PARSE: SEVERITY_LOST,
    ENVELOPE_NOT_OBJECT: SEVERITY_LOST,
    ENVELOPE_MISSING_KEY: SEVERITY_LOST,
    ENVELOPE_ROW_NOT_OBJECT: SEVERITY_LOST,
    ENVELOPE_CID_KEY: SEVERITY_LOST,
    ENVELOPE_CID_MISSING: SEVERITY_LOST,
    ENVELOPE_NESTED_NODE: SEVERITY_LOST,
    ENVELOPE_UNEXPECTED_ROSTER: SEVERITY_LOST,
    # A re-used cid is read as a new version, so the earlier write is gone. This
    # is the one that cost 142 frames while every call reported `problems: []`.
    IDENTITY_INSTANCE_COLLISION: SEVERITY_LOST,
    IDENTITY_DUPLICATE_IN_CALL: SEVERITY_LOST,
    PATCH_MISSING_KEY: SEVERITY_LOST,
    PATCH_FOREIGN_FIELD: SEVERITY_LOST,
    PATCH_WRONG_NAMESPACE: SEVERITY_LOST,
    PATCH_TARGET_MISSING: SEVERITY_LOST,
    # `has_more: true` is the agent saying it did not finish, and nothing re-asks:
    # what it left out is not in the graph and the namespace reads complete.
    ENVELOPE_HAS_MORE_TRUE: SEVERITY_LOST,

    # Broken: written, and the join is wrong.
    IDENTITY_GRAMMAR: SEVERITY_BROKEN,
    IDENTITY_FOREIGN_NAMESPACE: SEVERITY_BROKEN,
    IDENTITY_ORPHAN_PARENT: SEVERITY_BROKEN,
    POINTER_DANGLING_FIELD: SEVERITY_BROKEN,
    POINTER_DANGLING_EDGE: SEVERITY_BROKEN,
    POINTER_DANGLING_PROSE: SEVERITY_BROKEN,
    COORDINATES_UNPARSEABLE: SEVERITY_BROKEN,
    COORDINATES_MULTI_RANGE_LOST: SEVERITY_BROKEN,
    COORDINATES_EXTENT_ABSENT: SEVERITY_BROKEN,
    COORDINATES_EXTENT_FROM_EVIDENCE: SEVERITY_BROKEN,
    COORDINATES_MODE_NONE: SEVERITY_BROKEN,
    COVERAGE_UNCLAIMED_ROWS: SEVERITY_BROKEN,
    ENVELOPE_ROSTER_ROW_IS_NODE: SEVERITY_BROKEN,
    ENVELOPE_HAS_MORE_TYPE: SEVERITY_BROKEN,

    # Noted: written, joins, and costs findability or tokens.
    TAGS_UNKNOWN_NAMESPACE: SEVERITY_NOTED,
    TAGS_ILLEGAL_VALUE: SEVERITY_NOTED,
    TAGS_NOT_AN_OBJECT: SEVERITY_NOTED,
    TAGS_PAIR_IN_KEY: SEVERITY_NOTED,
    TAGS_PROVENANCE_REEMITTED: SEVERITY_NOTED,
    TAGS_PROVENANCE_CONTRADICTS: SEVERITY_NOTED,
    COVERAGE_UNREFERENCED: SEVERITY_NOTED,
    # A speech tag placed nowhere, twice, or beside a second tag is a line the
    # package cannot time; a bare dlg_ on a happening is a line nothing speaks.
    SPEECH_TAG_UNPLACED: SEVERITY_LOST,
    SPEECH_BARE_DLG: SEVERITY_LOST,
    SPEECH_TAG_DUPLICATED: SEVERITY_BROKEN,
    SPEECH_TAGS_SHARE_HAPPENING: SEVERITY_BROKEN,
}


def severity_of(finding: Any) -> str:
    """What this finding cost the node, for ordering the page.

    A record that already carries a severity wins, because the record is the
    thing being rendered. A check this table has never heard of falls to
    `broken` rather than being dropped: a new check whose findings did not print
    would be the exact failure this whole layer exists to stop.
    """
    stated = _get(finding, "severity")
    if isinstance(stated, str) and stated in SEVERITIES:
        return stated
    return _SEVERITY.get(_get(finding, "check", default="") or "", SEVERITY_BROKEN)


def _severity_rank(name: str) -> int:
    return SEVERITIES.index(name) if name in SEVERITIES else len(SEVERITIES)


# --------------------------------------------------------------------------- #
# Reading a record — attribute or key, live object or the JSON it was saved as
# --------------------------------------------------------------------------- #

_MISSING = object()


def _get(source: Any, *names: str, default: Any = None) -> Any:
    """The first of these names the record answers to, as attribute or as key.

    `--history` reads observations back off disk as plain JSON and `render` draws
    the same page from those as from a live `Record`, so every read of the record
    goes through here. Several names per field because a saved document and the
    object it came from are allowed to spell one thing two ways — `total_rows`
    and `rows`, `observed_at` and `at` — and neither spelling should decide
    whether a number appears on the page.
    """
    for name in names:
        if isinstance(source, Mapping):
            if name in source:
                return source[name]
            continue
        value = getattr(source, name, _MISSING)
        if value is not _MISSING:
            return value
    return default


def _int(value: Any) -> int | None:
    """An integer, or None where nobody said.

    None rather than nought, for the reason `checks.Run.total_rows` gives: nought
    is a count and "nobody told us" is not, and a report that prints one as the
    other prints a number that reads as a fact.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _as_finding(row: Any) -> Finding:
    """A `Finding`, whether it arrived as one or as the JSON it was saved as."""
    if isinstance(row, Finding):
        return row
    return Finding(
        agent=str(_get(row, "agent", default="") or ""),
        check=str(_get(row, "check", default="") or ""),
        wave=str(_get(row, "wave", default="") or ""),
        what=str(_get(row, "what", default="") or ""),
        offending=str(_get(row, "offending", default="") or ""),
        where=str(_get(row, "where", default="") or ""),
        count=_int(_get(row, "count")) or 1,
        costs=str(_get(row, "costs", default="") or ""),
        prompt=str(_get(row, "prompt", default="") or ""),
        fix_class=str(_get(row, "fix_class", default="") or ""),
    )


@dataclass(frozen=True)
class Item:
    """One `Recorded` — a finding and where it sits in the run's causal order.

    The delegating properties are what let every section below read a finding
    without knowing whether it came wrapped. They are the ten fields of `Finding`
    and nothing else; `cause`, `because` and `upstream` are read by name where
    they matter, which is the headline and the work list.
    """

    finding: Finding
    cause: str = CAUSE_FIRST
    because: tuple[str, ...] = ()
    upstream: tuple[str, ...] = ()
    key: str = ""

    @classmethod
    def of(cls, row: Any) -> "Item":
        # A `Recorded` carries its finding under `finding`; the saved document
        # flattens the two together. Both are read, because the saved form is
        # what `--history` has and the object is what `observe` just returned.
        inner = _get(row, "finding", default=None)
        finding = _as_finding(inner if inner is not None else row)
        return cls(
            finding=finding,
            cause=str(_get(row, "cause", default=CAUSE_FIRST) or CAUSE_FIRST),
            because=tuple(_iter(_get(row, "because", default=()))),
            upstream=tuple(_iter(_get(row, "upstream", default=()))),
            # `record.finding_key` and nothing local, so a key printed here is the
            # same string `record.compare` matched on. Two spellings of a
            # finding's identity would make the two views disagree about whether
            # an edit fixed anything.
            key=str(_get(row, "key", default="") or "") or finding_key(finding),
        )

    @property
    def agent(self) -> str:
        return self.finding.agent

    @property
    def check(self) -> str:
        return self.finding.check

    @property
    def wave(self) -> str:
        return self.finding.wave

    @property
    def what(self) -> str:
        return self.finding.what

    @property
    def offending(self) -> str:
        return self.finding.offending

    @property
    def where(self) -> str:
        return self.finding.where

    @property
    def count(self) -> int:
        return self.finding.count

    @property
    def costs(self) -> str:
        return self.finding.costs

    @property
    def prompt(self) -> str:
        return self.finding.prompt

    @property
    def fix_class(self) -> str:
        return self.finding.fix_class

    @property
    def first_cause(self) -> bool:
        return self.cause == CAUSE_FIRST


@dataclass(frozen=True)
class AgentRow:
    """One agent's row in the per-agent table.

    `landed` is the record's `accepted` — the count of ids the runner recorded
    writing — under the name the table gives it. `emitted` and `landed` are
    `int | None` for the same reason `total_rows` is guarded: an agent whose rows
    nobody counted and an agent that emitted nothing are different runs, and only
    one of them is a fault.
    """

    agent: str
    wave: str
    calls: int | None = None
    emitted: int | None = None
    landed: int | None = None
    #: The medium these calls were made for, "" where none was declared. One
    #: project holds four cuts, so at a branching wave one agent has four rows;
    #: without this they read as one agent listed four times for no reason.
    scope: str = ""

    @property
    def label(self) -> str:
        """The name for the table. `agent` stays bare — findings key on it."""
        return f"{self.agent} · {self.scope}" if self.scope else self.agent

    @property
    def gap(self) -> int | None:
        """ACCEPTED minus EMITTED — the most revealing number in the tool.

        None where either half is unknown. A gap computed against a missing
        count would read as a perfect run, which is the worst shape a missing
        input can take.
        """
        if self.emitted is None or self.landed is None:
            return None
        return self.landed - self.emitted


@dataclass(frozen=True)
class Reading:
    """The whole of the record surface this module reads.

    Named in one place so that `record.py` has one list to satisfy and so that a
    field it does not carry degrades to a stated absence rather than to a
    traceback. Nothing here is computed from artifacts; it is the observation as
    it was recorded.
    """

    project: str = ""
    run: str = ""
    observed_at: str = ""
    sandbox: str = ""
    prompt_hash: str = ""
    commit: str = ""
    agents: tuple[AgentRow, ...] = ()
    findings: tuple[Item, ...] = ()
    #: Per wave, where the record carries a coverage block of its own. Empty on a
    #: `Record`, which carries coverage as findings and a row count rather than as
    #: a table — `coverage_section` reads those instead. The three numbers this
    #: module knows how to name are pulled out and anything else is printed
    #: verbatim, because a coverage field this report has not been taught is still
    #: a fact somebody recorded on purpose.
    coverage: tuple[tuple[str, Mapping[str, Any]], ...] = ()
    total_rows: int | None = None
    #: What the observation could not read, in sentences. Printed, because a check
    #: that stayed silent for want of input and a check that stayed silent because
    #: there was nothing to report look identical on the page otherwise.
    notes: tuple[str, ...] = ()
    #: Every agent the UNNARROWED record observed. Carried through `--agent` and
    #: `--wave` so that "what is clean" and "what nobody looked at" stay answers
    #: about the run rather than about the filter — a page narrowed to one agent
    #: that then called the other twenty-nine unobserved would be a filter
    #: reporting itself as a fault.
    all_observed: frozenset[str] = frozenset()
    narrowed: bool = False

    @classmethod
    def of(cls, record: Any) -> "Reading":
        if isinstance(record, Reading):
            return record
        # `Record.observed` holds who and what was being looked at; the saved
        # document nests it under the same name. Read from there first and from
        # the top level second, so a bare dict of counts still renders.
        head = _get(record, "observed", default=None)
        # `Record.notes` already carries the store and grid notes on an
        # observation that took them; a record assembled by hand may carry them
        # only on `Observed`. Both are read and the result is de-duplicated,
        # because a page that says the same thing twice reads as a page nobody
        # proof-read.
        notes: list[str] = []
        for note in [str(n) for n in _iter(_get(record, "notes", default=())) if n] + [
            str(_get(head, name, default="") or "")
            for name in ("store_note", "grid_note")
        ]:
            if note and note not in notes:
                notes.append(note)
        return cls(
            project=str(_get(head, "project", default="")
                        or _get(record, "project", "project_id", default="") or ""),
            run=str(_get(head, "run", default="")
                    or _get(record, "run", "run_id", default="") or ""),
            observed_at=str(_get(record, "observed_at", "at", "when", default="") or ""),
            sandbox=str(_get(head, "sandbox", default="")
                        or _get(record, "sandbox", "root", "path", default="") or ""),
            prompt_hash=str(_get(head, "prompt_hash", default="") or ""),
            commit=str(_get(head, "commit", default="") or ""),
            agents=_agent_rows(record),
            findings=tuple(
                Item.of(row) for row in _iter(_get(record, "findings", default=()))
            ),
            coverage=_coverage_rows(_get(record, "coverage", default=())),
            total_rows=_int(
                _get(head, "total_rows", default=None) if head is not None else None
            ) or _int(_get(record, "total_rows", "rows", "row_count")),
            notes=tuple(notes),
        )

    # -- the two derived views every section wants ------------------------- #

    def by_agent(self) -> dict[str, list[Item]]:
        out: dict[str, list[Item]] = {row.agent: [] for row in self.agents}
        for finding in self.findings:
            out.setdefault(finding.agent, []).append(finding)
        return out

    def rows(self) -> tuple[AgentRow, ...]:
        """The table's rows, in wave order.

        An agent that has findings but no row — a record that collected findings
        without per-agent counts — still gets a row, with its counts unknown.
        Leaving it out would hide the agent the reader most wants to see.
        """
        known = {row.agent for row in self.agents}
        extra = [
            AgentRow(agent=name, wave=_wave_of(name))
            for name in sorted({f.agent for f in self.findings} - known)
        ]
        return tuple(sorted([*self.agents, *extra], key=_row_key))

    def observed(self) -> frozenset[str]:
        return frozenset(row.agent for row in self.rows())

    def any_accepted(self) -> bool:
        """Did anything at all land in this run?

        A record where nothing did is a record that cannot tell total rejection
        from a usage file with no write list in it, and the sentences that would
        assert the first are held back until this is true.
        """
        return any((row.landed or 0) > 0 for row in self.rows())


def _iter(value: Any) -> Sequence[Any]:
    if value is None:
        return ()
    if isinstance(value, Mapping):
        return tuple(value.values())
    if isinstance(value, (str, bytes)):
        return ()
    if isinstance(value, Sequence):
        return value
    if isinstance(value, Iterable):
        return tuple(value)
    return ()


def _agent_rows(record: Any) -> tuple[AgentRow, ...]:
    """The per-agent counts, from a list of rows or a {agent: counts} mapping.

    `seen` is what a `Record` calls it, and `accepted` is what it calls LANDED —
    the count of ids the runner recorded writing, against `emitted`, the count of
    rows the agent's own bytes carried. Those two names are the whole of the
    212-and-70 line, so they are read first and by their own spelling.
    """
    raw = _get(record, "seen", "agents", "by_agent", default=())
    rows: list[AgentRow] = []
    pairs: list[tuple[str, Any]]
    if isinstance(raw, Mapping):
        pairs = [(str(name), value) for name, value in raw.items()]
    else:
        pairs = [
            (str(_get(value, "agent", "name", default="") or ""), value)
            for value in _iter(raw)
        ]
    for name, value in pairs:
        if not name:
            continue
        rows.append(
            AgentRow(
                agent=name,
                wave=str(_get(value, "wave", default="") or "") or _wave_of(name),
                calls=_int(_get(value, "calls", "call_count")),
                emitted=_int(_get(value, "emitted", "nodes_emitted")),
                landed=_int(_get(value, "accepted", "landed", "written", "writes")),
                scope=str(_get(value, "scope", default="") or ""),
            )
        )
    return tuple(rows)


def _coverage_rows(raw: Any) -> tuple[tuple[str, Mapping[str, Any]], ...]:
    out: list[tuple[str, Mapping[str, Any]]] = []
    if isinstance(raw, Mapping):
        for wave, value in raw.items():
            out.append((str(wave), value if isinstance(value, Mapping) else {"value": value}))
    else:
        for value in _iter(raw):
            wave = str(_get(value, "wave", default="") or "")
            if wave:
                out.append((wave, value if isinstance(value, Mapping) else _fields_of(value)))
    return tuple(sorted(out, key=lambda row: _wave_index(row[0])))


def _fields_of(value: Any) -> Mapping[str, Any]:
    """A non-mapping coverage row read as a mapping, so nothing recorded is lost."""
    return {
        name: getattr(value, name)
        for name in dir(value)
        if not name.startswith("_") and not callable(getattr(value, name, None))
    }


def _wave_of(agent: str) -> str:
    """The roster's wave for this agent. Derived, so a report cannot invent one."""
    spec = AGENTS.get(agent)
    return spec.wave if spec is not None else ""


def _wave_index(wave: str) -> int:
    return WAVE_ORDER.index(wave) if wave in WAVE_ORDER else len(WAVE_ORDER)


def _row_key(row: AgentRow) -> tuple[int, str]:
    return (_wave_index(row.wave), row.agent)


def _order(finding: Item) -> tuple[int, int, int, str, str]:
    """Earliest wave first, then what it cost, then how much of it there was."""
    return (
        _wave_index(finding.wave),
        _severity_rank(severity_of(finding)),
        -finding.count,
        finding.agent,
        finding.check,
    )


# --------------------------------------------------------------------------- #
# 1. The headline
# --------------------------------------------------------------------------- #

def headline(reading: Reading) -> list[str]:
    """First cause, one sentence: which agent, which check, what it cost below.

    Chosen from the record's own first causes — the findings nothing earlier
    accounts for — and among those, the earliest wave wins over the worst-looking
    fault. Wave 2's namespace is what waves 3 through 7 were composed on top of,
    so a wave-7 lens patching around a hole is a symptom, and printing it first
    sends somebody to edit the prompt that was reacting rather than the one that
    was wrong.

    Earliest wave first, but only among the findings that COST something. A
    `noted` is by definition a thing the graph survived — a re-emitted tag, a
    namespace nothing joined to — and a run that lost 328 rows headlined by a
    wasted tag key reads as a tool with no sense of proportion, which is the one
    thing that stops it being opened a second time. `noted` still headlines a run
    where nothing worse happened, because then it is the news.
    """
    if not reading.findings:
        count = len(reading.rows())
        return [
            "HEADLINE",
            f"  No finding in any of the {_count(count, 'agent')} observed."
            if count
            else "  No finding, and no agent observed — there is nothing on disk to read.",
        ]

    causes = [f for f in reading.findings if f.first_cause] or list(reading.findings)
    costly = [f for f in causes if severity_of(f) != SEVERITY_NOTED]
    first = min(costly or causes, key=_order)
    row = next((r for r in reading.rows() if r.agent == first.agent), None)

    lines = [
        "HEADLINE",
        f"  wave {first.wave or '?'} · {first.agent} · {first.check} "
        f"· x{first.count:,} · {severity_of(first)}",
        f"  {_wrap(first.what, indent=2)}",
    ]
    if row is not None and row.gap is not None and row.gap < 0 and reading.any_accepted():
        lines.append(
            f"  {row.emitted:,} rows emitted, {row.landed:,} ids accepted — "
            f"{-row.gap:,} did not survive the write."
        )
    lines.append(f"  {_wrap(first.costs, indent=2)}")

    # What it cost the waves below it, in two readings that do not overlap: the
    # findings the record itself attributes to this one, and the agents whose
    # roster row says they read the namespace it damaged.
    explained = [f for f in reading.findings if first.key and first.key in f.because]
    if explained:
        agents = sorted({f.agent for f in explained})
        lines.append(
            f"  Below it: {_count(len(explained), 'finding')} in "
            f"{', '.join(agents[:4])}"
            + (f" and {len(agents) - 4} more" if len(agents) > 4 else "")
            + " follow from this one."
        )
    downstream = _downstream_readers(first.agent, reading.all_observed or reading.observed())
    if downstream:
        named = ", ".join(downstream[:4])
        more = f" and {len(downstream) - 4} more" if len(downstream) > 4 else ""
        lines.append(
            f"  {named}{more} read this agent's namespaces as load-bearing, "
            f"and ran anyway."
        )
    lines.append(f"  Fix: {first.prompt}")
    return lines


def _downstream_readers(agent: str, observed: frozenset[str]) -> list[str]:
    """Agents at a later wave whose roster row names this agent's namespaces.

    Read straight off `waves.spec.load_bearing`, which is the column the working
    set joins on — so this is what the pipeline itself thinks depends on the
    faulting agent, not a guess about what looks related. Restricted to agents
    that actually ran, because a lens that was never dispatched was not damaged
    by this.
    """
    spec = AGENTS.get(agent)
    if spec is None or not spec.namespaces:
        return []
    here = _wave_index(spec.wave)
    mine = set(spec.namespaces)
    return sorted(
        name
        for name in observed
        if name != agent
        and (other := AGENTS.get(name)) is not None
        and _wave_index(other.wave) > here
        and mine.intersection(other.load_bearing)
    )


# --------------------------------------------------------------------------- #
# 2. The work list
# --------------------------------------------------------------------------- #

def work_list(reading: Reading) -> list[str]:
    """Findings grouped by `fix_class`, then by the file the edit lands in.

    `fix_class` first because the four routes are four different kinds of work —
    a wording edit, a worked example, a disagreement between two documents, and a
    change no prompt can reach. Then `prompt` inside it, because that string is a
    file and a heading, and the way somebody works is to open one file and make
    every edit it needs before closing it.
    """
    if not reading.findings:
        return ["WORK LIST", "  nothing to do"]

    out = ["WORK LIST"]
    ordered = sorted(reading.findings, key=_order)
    # FIX_CLASSES order, then anything a check invented, so nothing is dropped.
    classes = list(FIX_CLASSES) + sorted(
        {f.fix_class for f in ordered} - set(FIX_CLASSES) - {""}
    )
    for fix_class in classes:
        group = [f for f in ordered if f.fix_class == fix_class]
        if not group:
            continue
        total = sum(f.count for f in group)
        out.append("")
        out.append(
            f"  {fix_class.upper()}  ·  {_count(len(group), 'finding')}, "
            f"{total:,} instances"
        )
        for prompt, items in _by_prompt(group):
            out.append(f"    → {prompt}")
            for finding in items:
                # A consequence is marked rather than filed separately. It stays
                # in the work list because the reader may still want it, and it
                # says so because fixing what it follows from may delete it.
                trailer = "" if finding.first_cause else "  (follows from an earlier finding)"
                out.append(
                    f"        {finding.agent} · {finding.check} · x{finding.count:,} "
                    f"· {severity_of(finding)}{trailer}"
                )
                out.append(f"          what   {_wrap(finding.what, indent=17)}")
                out.append(f"          e.g.   {_clip(finding.offending)}")
                out.append(f"          where  {_clip(finding.where, 96)}")
                if finding.because:
                    out.append(f"          after  {_clip(', '.join(finding.because), 96)}")
    return out


def _by_prompt(group: list[Item]) -> list[tuple[str, list[Item]]]:
    """The group's findings under the pointer that opens the file to edit."""
    order: list[str] = []
    buckets: dict[str, list[Item]] = {}
    for finding in group:
        prompt = finding.prompt or "(no pointer recorded)"
        if prompt not in buckets:
            buckets[prompt] = []
            order.append(prompt)
        buckets[prompt].append(finding)
    return [(prompt, buckets[prompt]) for prompt in order]


# --------------------------------------------------------------------------- #
# 3. The per-agent table
# --------------------------------------------------------------------------- #

_TABLE_HEAD = (
    f"  {'WAVE':<5} {'AGENT':<24} {'CALLS':>5} {'EMITTED':>8} {'ACCEPTED':>9} "
    f"{'GAP':>7}  {'LOST':>5} {'BROKEN':>6} {'NOTED':>5}"
)


def agent_table(reading: Reading) -> list[str]:
    """Wave, agent, calls, emitted, landed, and findings by what they cost.

    GAP is `landed - emitted` and it is the reason this table exists. Nothing
    else in the system reports it: a run where 212 frames were emitted and 70
    landed produced `problems: []` on every one of those calls, and the only
    place the loss was visible was the difference between two numbers nobody was
    putting side by side.
    """
    rows = reading.rows()
    if not rows:
        return ["PER AGENT", "  no agent counts in this record"]

    by_agent = reading.by_agent()
    out = ["PER AGENT", _TABLE_HEAD]
    worst: list[tuple[int, AgentRow]] = []
    totals = {"calls": 0, "emitted": 0, "landed": 0}
    seen = {"calls": False, "emitted": False, "landed": False}

    for row in rows:
        counts = _severity_counts(by_agent.get(row.agent, []))
        gap = row.gap
        if gap is not None and gap < 0:
            worst.append((gap, row))
        for name, value in (
            ("calls", row.calls), ("emitted", row.emitted), ("landed", row.landed)
        ):
            if value is not None:
                totals[name] += value
                seen[name] = True
        out.append(
            f"  {row.wave or '?':<5} {row.label[:24]:<24} "
            f"{_num(row.calls):>5} {_num(row.emitted):>8} {_num(row.landed):>9} "
            f"{_gap(gap):>7}  "
            f"{_tick(counts[SEVERITY_LOST]):>5} "
            f"{_tick(counts[SEVERITY_BROKEN]):>6} "
            f"{_tick(counts[SEVERITY_NOTED]):>5}"
        )

    out.append(
        f"  {'':<5} {'— all agents —':<24} "
        f"{_num(totals['calls'] if seen['calls'] else None):>5} "
        f"{_num(totals['emitted'] if seen['emitted'] else None):>8} "
        f"{_num(totals['landed'] if seen['landed'] else None):>9} "
        f"{_gap(totals['landed'] - totals['emitted'] if seen['emitted'] and seen['landed'] else None):>7}"
    )

    # Nobody accepted anything, anywhere. That is either a run whose every write
    # was refused or artifacts whose usage files carry no write list at all, and
    # the record cannot tell those apart — so neither does this. Saying it once
    # is worth more than repeating a per-agent sentence that might be wrong
    # thirty times.
    if totals["emitted"] and seen["landed"] and not totals["landed"]:
        out.append(
            "    " + _wrap(
                "Not one accepted id anywhere. Either every write in this run was "
                "refused, or these artifacts were written without the runner's "
                "write list — the record cannot tell the two apart, so the GAP "
                "column above is a floor rather than a measurement.",
                indent=4,
            )
        )
        return out

    # Said in words as well as in a column, because the column is easy to read
    # past and this is the number the whole tool was built to surface.
    for gap, row in sorted(worst)[:3]:
        out.append(
            f"    {row.agent}: {row.landed:,} of {row.emitted:,} rows survived "
            f"the write — {-gap:,} lost with nothing reporting it."
        )
    return out


def _severity_counts(findings: list[Item]) -> dict[str, int]:
    counts = dict.fromkeys(SEVERITIES, 0)
    for finding in findings:
        counts[severity_of(finding)] += 1
    return counts


def _num(value: int | None) -> str:
    """A count, or `?` where nobody counted. Never nought standing in for both."""
    return "?" if value is None else f"{value:,}"


def _gap(value: int | None) -> str:
    if value is None:
        return "?"
    return "0" if value == 0 else f"{value:+,}"


def _tick(count: int) -> str:
    """A dot for nought, so a clean cell reads as clean instead of as a number."""
    return "·" if not count else str(count)


# --------------------------------------------------------------------------- #
# 4. Coverage
# --------------------------------------------------------------------------- #

# The three numbers this module knows how to name. Everything else the record
# carries per wave is printed after them, verbatim: a coverage field the report
# has not been taught is still a fact somebody recorded on purpose, and dropping
# it would make the page quietly narrower than the record.
_COVERAGE_NAMED = (
    ("claimed", ("claimed", "claimed_rows", "covered")),
    ("of", ("total", "total_rows", "rows")),
    ("unclaimed stretches", ("gaps", "stretches", "unclaimed")),
)


_COVERAGE_HEAD = (
    f"  {'WAVE':<5} {'AGENTS':>6} {'CALLS':>6} {'EMITTED':>8} {'ACCEPTED':>9} "
    f"{'FINDINGS':>8}  SOURCE"
)


def coverage_section(reading: Reading) -> list[str]:
    """Per wave: how much work landed there, and how much source went unclaimed.

    A `Record` carries no coverage table, and one is not invented here. What it
    carries is a row count and `coverage_unclaimed_rows` findings that each say
    how many rows a lens left inside no extent, so that is what this reads —
    which keeps the SOURCE column a quotation of a finding rather than a second
    coverage calculation sitting beside `store.query`'s.

    Silent about source where the record has no row count. Nought is not "no
    rows", it is "nobody told us", and a coverage figure against an unknown
    denominator is a number that reads as a fact.
    """
    if reading.coverage:
        return _recorded_coverage(reading)

    rows = derived_coverage(reading)
    if not rows:
        return ["COVERAGE", "  nothing observed, so there is no coverage to read."]

    out = ["COVERAGE", _COVERAGE_HEAD]
    for row in rows:
        if row["unclaimed_rows"] is not None:
            source = (
                f"{row['unclaimed_rows']:,} rows in no extent "
                f"({', '.join(row['unclaimed_by'])})"
            )
        elif not row["extent_lenses"]:
            # No lens at this wave mints in a namespace that may claim source, so
            # there is nothing to be short of. Saying "fully covered" here would
            # be a wave taking credit for coverage it was never asked to provide.
            source = "no extent lens at this wave"
        elif reading.total_rows:
            source = f"every one of {reading.total_rows:,} rows inside an extent"
        else:
            source = "not measured — the record carries no row count"
        out.append(
            f"  {row['wave'] or '?':<5} {row['agents']:>6} "
            f"{_num(row['calls']):>6} {_num(row['emitted']):>8} "
            f"{_num(row['accepted']):>9} {row['findings']:>8}  {source}"
        )
    return out


def derived_coverage(reading: Reading) -> list[dict[str, Any]]:
    """The per-wave rows `coverage_section` prints, as data.

    One function so the page and `--json` cannot disagree about what a wave
    covered. `unclaimed_rows` is None where no lens at that wave reported a gap,
    which is not the same as nought and is not printed as nought.
    """
    rows = reading.rows()
    if not rows:
        return []
    by_agent = reading.by_agent()
    unclaimed: dict[str, list[Item]] = {}
    for finding in reading.findings:
        if finding.check == COVERAGE_UNCLAIMED_ROWS:
            unclaimed.setdefault(finding.wave, []).append(finding)

    out: list[dict[str, Any]] = []
    for wave in sorted({r.wave or _wave_of(r.agent) for r in rows}, key=_wave_index):
        here = [r for r in rows if (r.wave or _wave_of(r.agent)) == wave]
        gaps = unclaimed.get(wave, [])
        out.append(
            {
                "wave": wave,
                "agents": len(here),
                "calls": _total(here, "calls"),
                "emitted": _total(here, "emitted"),
                "accepted": _total(here, "landed"),
                "findings": sum(len(by_agent.get(r.agent, [])) for r in here),
                # The largest single claim, not the sum: two lenses at one wave
                # both leaving r0400-r0480 unclaimed is one stretch of source
                # nobody indexed, and adding them would report it twice.
                "unclaimed_rows": max((f.count for f in gaps), default=None),
                "unclaimed_by": sorted({f.agent for f in gaps}),
                # Which lenses here may claim source at all. Read off the roster
                # against `query.EXTENT_PREFIXES` — the same list `unclaimed_rows`
                # and the working set read — because only an extent claims source,
                # and a wave with no extent lens has no coverage to report.
                "extent_lenses": sorted(
                    r.agent for r in here if _claims_source(r.agent)
                ),
                "total_rows": reading.total_rows,
            }
        )
    return out


def _claims_source(agent: str) -> bool:
    spec = AGENTS.get(agent)
    return spec is not None and any(p in EXTENT_PREFIXES for p in spec.namespaces)


def _recorded_coverage(reading: Reading) -> list[str]:
    """A record that carries its own per-wave coverage block, printed as it is."""
    out = ["COVERAGE"]
    if reading.total_rows:
        out.append(f"  {reading.total_rows:,} source rows")
    for wave, row in reading.coverage:
        named: list[str] = []
        used: set[str] = set()
        for label, keys in _COVERAGE_NAMED:
            for key in keys:
                if key in row:
                    named.append(f"{label} {_scalar(row[key])}")
                    used.add(key)
                    break
        rest = [
            f"{key} {_scalar(value)}"
            for key, value in row.items()
            if key not in used and key != "wave"
        ]
        out.append(f"  wave {wave:<5} {'  '.join(named + rest) or '(nothing recorded)'}")
    return out


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:.1f}"
    if isinstance(value, (list, tuple)):
        return f"{len(value)}"
    return _clip(str(value), 48)


# --------------------------------------------------------------------------- #
# 5. What is clean
# --------------------------------------------------------------------------- #

def clean_section(reading: Reading) -> list[str]:
    """Agents with no finding, named — and, separately, agents nobody observed.

    Those two want opposite responses and a record that prints only faults gives
    no way to tell them apart. A healthy agent is evidence that a prompt is
    working and is the thing you copy from; an unobserved one is a hole in the
    reading, and reading it as healthy is how a wave that never dispatched gets
    signed off.
    """
    rows = reading.rows()
    by_agent = reading.by_agent()
    clean = [row for row in rows if not by_agent.get(row.agent)]
    observed = reading.all_observed or reading.observed()
    unobserved = sorted(
        set(AGENTS) - observed, key=lambda n: (_wave_index(_wave_of(n)), n)
    )

    out = ["CLEAN"]
    if clean:
        out.append(f"  {_count(len(clean), 'agent')} with no finding:")
        for row in clean:
            out.append(
                f"    wave {row.wave or '?':<5} {row.label[:24]:<24} "
                f"{_count(row.calls, 'call') if row.calls is not None else '? calls'}"
                f" · {_count(row.landed, 'id') if row.landed is not None else '?'}"
                f" accepted"
            )
    elif rows:
        out.append("  none — every agent on this page has at least one finding.")
    else:
        out.append("  nothing observed, so nothing is clean.")

    if unobserved:
        out.append("")
        out.append(
            f"  {_count(len(unobserved), 'agent')} on the roster left no artifacts "
            f"in this sandbox. Not clean — unread:"
        )
        out.append(f"    {_wrap(', '.join(unobserved), indent=4)}")
    return out


# --------------------------------------------------------------------------- #
# The page
# --------------------------------------------------------------------------- #

def render(record: Any, *, agent: str | None = None, wave: str | None = None) -> str:
    """The whole record as a page, optionally narrowed to one agent or one wave.

    Narrowing filters the rows and the findings and says so in the header. It
    does not re-derive anything: the numbers under `--agent frame_agent` are the
    same numbers the full page prints for that row, because a filter that
    recomputed would be a second answer to what the run did.
    """
    reading = _filtered(Reading.of(record), agent=agent, wave=wave)
    blocks = [
        _header(reading, agent=agent, wave=wave),
        headline(reading),
        work_list(reading),
        agent_table(reading),
        coverage_section(reading),
        clean_section(reading),
    ]
    return "\n\n".join("\n".join(block) for block in blocks if block).rstrip() + "\n"


def _filtered(reading: Reading, *, agent: str | None, wave: str | None) -> Reading:
    if not agent and not wave:
        return Reading(
            project=reading.project, run=reading.run,
            observed_at=reading.observed_at, sandbox=reading.sandbox,
            prompt_hash=reading.prompt_hash, commit=reading.commit,
            agents=reading.rows(), findings=reading.findings,
            coverage=reading.coverage, total_rows=reading.total_rows,
            notes=reading.notes, all_observed=reading.observed(),
        )

    def keep_agent(name: str, row_wave: str) -> bool:
        if agent and name != agent:
            return False
        if wave and (row_wave or _wave_of(name)) != wave:
            return False
        return True

    rows = tuple(r for r in reading.rows() if keep_agent(r.agent, r.wave))
    # Coverage is per wave, so `--agent` narrows it to that agent's wave. A page
    # about one agent that carried every other wave's coverage would be the one
    # section on it that was not about what was asked for.
    waves = {wave} if wave else {row.wave or _wave_of(row.agent) for row in rows}
    return Reading(
        project=reading.project,
        run=reading.run,
        observed_at=reading.observed_at,
        sandbox=reading.sandbox,
        prompt_hash=reading.prompt_hash,
        commit=reading.commit,
        agents=rows,
        findings=tuple(
            f for f in reading.findings if keep_agent(f.agent, f.wave)
        ),
        coverage=tuple(row for row in reading.coverage if row[0] in waves),
        total_rows=reading.total_rows,
        notes=reading.notes,
        all_observed=reading.observed(),
        narrowed=True,
    )


def _header(reading: Reading, *, agent: str | None, wave: str | None) -> list[str]:
    bits = [f"project {reading.project or '?'}"]
    if reading.run:
        bits.append(f"run {reading.run}")
    if reading.observed_at:
        bits.append(reading.observed_at)
    # The prompt set gets its own line because it is what makes a comparison mean
    # anything: two observations either were or were not made against the same
    # instructions, and only this says which.
    against = [
        label
        for label in (
            f"prompts {reading.prompt_hash[:12]}" if reading.prompt_hash else "",
            f"commit {reading.commit[:12]}" if reading.commit else "",
        )
        if label
    ]
    narrowed = [b for b in (f"agent {agent}" if agent else "",
                            f"wave {wave}" if wave else "") if b]
    counts = _severity_counts(list(reading.findings))
    line = (
        f"{_count(len(reading.findings), 'finding')} "
        f"({counts[SEVERITY_LOST]} lost, {counts[SEVERITY_BROKEN]} broken, "
        f"{counts[SEVERITY_NOTED]} noted) over "
        f"{_count(len(reading.rows()), 'agent')}"
    )
    out = [
        "=" * 78,
        "  what the agents wrote, and how it deviated from their own contracts",
        f"  {'  ·  '.join(bits)}",
    ]
    if against:
        out.append(f"  read against {'  ·  '.join(against)}")
    out.append(f"  {line}")
    if narrowed:
        out.append(f"  narrowed to {' · '.join(narrowed)}")
    out.append("=" * 78)
    for note in reading.notes:
        out.append(f"  note  {_wrap(note, indent=8)}")
    return out


# --------------------------------------------------------------------------- #
# History and comparison
# --------------------------------------------------------------------------- #

def render_history(records: Iterable[Any]) -> str:
    """Every observation, one line each — the loop, seen end to end.

    The point of the record is *run → read it → edit a prompt → run again →
    compare*, and this is the only view where the whole loop is visible at once.
    One line per observation, so a prompt edit that moved a number shows up as a
    number that moved.
    """
    readings = [Reading.of(record) for record in records]
    if not readings:
        return "No observations recorded for this project yet.\n"

    out = [
        f"  {'WHEN':<20} {'RUN':<14} {'PROMPTS':<9} {'AGENTS':>6} {'EMITTED':>8} "
        f"{'ACCEPTED':>9} {'FINDINGS':>8}  BY COST"
    ]
    for reading in readings:
        rows = reading.rows()
        counts = _severity_counts(list(reading.findings))
        out.append(
            # Through the second and no further. The fraction is how two
            # observations taken in one second are told apart on disk, and it is
            # not what a person scanning a column of dates is reading for.
            f"  {(reading.observed_at or '?')[:19]:<20} "
            f"{(reading.run or '?')[:14]:<14} "
            # The prompt hash, on every line, because the whole use of this view
            # is reading a number falling and knowing whether an edit caused it.
            f"{(reading.prompt_hash or '?')[:8]:<9} "
            f"{len(rows):>6} {_num(_total(rows, 'emitted')):>8} "
            f"{_num(_total(rows, 'landed')):>9} "
            f"{len(reading.findings):>8}  "
            f"{counts[SEVERITY_LOST]} lost · {counts[SEVERITY_BROKEN]} broken · "
            f"{counts[SEVERITY_NOTED]} noted"
        )
    return "\n".join(out) + "\n"


def _total(rows: Sequence[AgentRow], name: str) -> int | None:
    values = [getattr(row, name) for row in rows]
    known = [v for v in values if v is not None]
    return sum(known) if known else None


def render_delta(delta: Any, *, before: Any = None, after: Any = None) -> str:
    """A `record.Delta` as a page: what moved, and whether it can be believed.

    The comparison itself is `record.compare`'s and is not redone here. What this
    adds is the order — whether the two are like for like FIRST, because that
    decides how to read everything under it, then the biggest falls, then the
    rows. An improvement measured across an unacknowledged prompt edit is not an
    improvement anybody can repeat, and a page that buried that at the bottom
    would let somebody act on it before they read it.

    `before` and `after` are the two records, passed so the emitted-to-accepted
    pair can be shown moving beside the findings. A delta on its own carries the
    findings and not the counts, and the counts are where the 212-and-70 lives.
    """
    old = Reading.of(_get(delta, "before", default={}))
    new = Reading.of(_get(delta, "after", default={}))
    comparable = bool(_get(delta, "comparable", default=True))
    reasons = [str(r) for r in _iter(_get(delta, "reasons", default=()))]
    changed = [str(a) for a in _iter(_get(delta, "prompts_changed", default=()))]

    out = [
        "=" * 78,
        f"  {old.run or 'the previous observation'}  →  {new.run or 'this one'}",
        "=" * 78,
    ]
    if not comparable:
        out.append("  NOT LIKE FOR LIKE — read the rows below knowing this:")
        for reason in reasons:
            out.append(f"    {_wrap(reason, indent=4)}")
    if _get(delta, "prompt_set_changed", default=False):
        out.append(
            f"  The prompt set changed between these two"
            + (f": {', '.join(changed)}" if changed else ".")
        )
    else:
        out.append(
            "  Same prompt set — anything that moved, moved for another reason."
        )
    if _get(delta, "commit_changed", default=False):
        out.append("  The code changed between these two as well.")

    out.append("")
    if _get(delta, "identical", default=False):
        out.append("WHAT MOVED")
        out.append("  nothing — the same findings at the same counts.")
    else:
        out.append("WHAT MOVED")
        # A method on a `Delta`, a list on the document it was saved as.
        stated = _get(delta, "headlines", default=())
        for line in (stated() if callable(stated) else _iter(stated)):
            out.append(f"  {line}")
        for label, key in (
            ("GONE", "gone"), ("MOVED", "moved"), ("NEW", "new")
        ):
            rows = list(_iter(_get(delta, key, default=())))
            if not rows:
                continue
            out += ["", f"{label} ({len(rows)})"]
            for row in rows:
                out.append(
                    f"  wave {_get(row, 'wave', default='?') or '?':<5} "
                    f"{_line_of(row)}"
                )
                if key == "new":
                    out.append(f"      {_wrap(str(_get(row, 'what', default='')), indent=6)}")

    out += ["", "EMITTED → ACCEPTED"]
    old = Reading.of(before) if before is not None else old
    new = Reading.of(after) if after is not None else new
    rows = _paired_rows(old, new)
    if rows:
        for name, was, now in rows:
            out.append(f"  {name:<24} {_pair(was)}  →  {_pair(now)}")
    elif old.rows() or new.rows():
        # Not the same sentence as "nobody counted". An unmoved gap after a
        # prompt edit is the most useful negative result the loop produces.
        out.append("  nothing moved — every agent emitted and landed what it did before.")
    else:
        out.append("  no per-agent counts to compare.")
    return "\n".join(out).rstrip() + "\n"


def _line_of(change: Any) -> str:
    """A `Change`'s own sentence, or one built from its fields for the saved form."""
    line = _get(change, "line", default=None)
    if callable(line):
        return str(line())
    was = _int(_get(change, "before")) or 0
    now = _int(_get(change, "after")) or 0
    if was and not now:
        arrow = f"{was:,} → gone"
    elif now and not was:
        arrow = f"new → {now:,}"
    else:
        arrow = f"{was:,} → {now:,}"
    return f"{_get(change, 'agent', default='?')} · {_get(change, 'check', default='?')} · {arrow}"


def _paired_rows(
    old: Reading, new: Reading
) -> list[tuple[str, AgentRow | None, AgentRow | None]]:
    """Agents whose emitted/landed pair moved, in wave order. Only the movers."""
    before = {row.agent: row for row in old.rows()}
    after = {row.agent: row for row in new.rows()}
    names = sorted(set(before) | set(after), key=lambda n: (_wave_index(_wave_of(n)), n))
    out = []
    for name in names:
        was, now = before.get(name), after.get(name)
        if was is None or now is None or (was.emitted, was.landed) != (now.emitted, now.landed):
            out.append((name, was, now))
    return out


def _pair(row: AgentRow | None) -> str:
    """`(emitted → accepted)`. Bracketed so the pair does not read as a movement:
    the arrow between two brackets is the change over time and the arrow inside
    one is the write, and unbracketed they are three arrows in a row."""
    if row is None:
        return "(not observed)"
    return f"({_num(row.emitted)} → {_num(row.landed)})"


# --------------------------------------------------------------------------- #
# JSON
# --------------------------------------------------------------------------- #

def to_json(record: Any, *, agent: str | None = None, wave: str | None = None) -> dict:
    """The same data the page renders, as a document.

    The same data deliberately: a JSON view that carried more than the page would
    make the page the lossy one, and the page is what gets read. Severity is on
    every finding here because it is on every finding there, and it is named as
    this module's reading rather than as a field of the contract.
    """
    reading = _filtered(Reading.of(record), agent=agent, wave=wave)
    by_agent = reading.by_agent()
    return {
        "format": "storyatom.diagnose.report/v1",
        "project": reading.project,
        "run": reading.run,
        "observed_at": reading.observed_at,
        "sandbox": reading.sandbox,
        "prompt_hash": reading.prompt_hash,
        "commit": reading.commit,
        "total_rows": reading.total_rows,
        "notes": list(reading.notes),
        # The rendered sentences, unwrapped. The wrapping is a property of a
        # terminal and a document that carried it would make somebody strip it
        # back out before they could use the text.
        "headline": [" ".join(line.split()) for line in headline(reading)[1:]],
        "findings": [
            {
                "key": f.key, "agent": f.agent, "check": f.check, "wave": f.wave,
                "severity": severity_of(f), "fix_class": f.fix_class,
                "cause": f.cause, "because": list(f.because),
                "count": f.count, "what": f.what, "offending": f.offending,
                "where": f.where, "costs": f.costs, "prompt": f.prompt,
            }
            for f in sorted(reading.findings, key=_order)
        ],
        "agents": [
            {
                "agent": row.agent, "wave": row.wave, "scope": row.scope,
                "calls": row.calls,
                "emitted": row.emitted, "landed": row.landed, "gap": row.gap,
                "findings": _severity_counts(by_agent.get(row.agent, [])),
            }
            for row in reading.rows()
        ],
        "coverage": [
            {"wave": wave_name, **dict(row)} for wave_name, row in reading.coverage
        ] or derived_coverage(reading),
        "clean": [
            row.agent for row in reading.rows() if not by_agent.get(row.agent)
        ],
        "unobserved": sorted(set(AGENTS) - reading.observed()),
    }


def dumps(record: Any, *, agent: str | None = None, wave: str | None = None) -> str:
    return json.dumps(to_json(record, agent=agent, wave=wave), ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #

def _count(n: int, noun: str) -> str:
    """`1 finding` / `4 findings`. A page that says "1 findings" is a page that
    reads as machine output, and this one is meant to be read."""
    return f"{n:,} {noun}" if n == 1 else f"{n:,} {noun}s"


def _clip(text: str, limit: int = 64) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _wrap(text: str, *, indent: int = 0, width: int = 78) -> str:
    """One sentence over as many lines as it needs, continued under itself.

    Every `what` and `costs` in `checks` is a written sentence rather than an
    error code, and a sentence truncated at the terminal width is a sentence
    whose second clause — which is usually the consequence — is the part that
    goes missing.
    """
    words = str(text).split()
    if not words:
        return ""
    lines: list[str] = []
    current = words[0]
    room = max(20, width - indent)
    for word in words[1:]:
        if len(current) + 1 + len(word) <= room:
            current = f"{current} {word}"
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return ("\n" + " " * indent).join(lines)
