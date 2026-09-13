"""What each agent actually wrote, and how it deviated from its own contract.

A run's artifacts are on disk under
`sandboxes/<project>/agents/wave_<w>/<agent>[/<scope>]/` and nobody was reading
them. This module reads them and turns each deviation into
a **tuning instruction**: not "invalid cid", which sends somebody hunting, but
"Historical example (retired Viewer): `roles/viewer_agent.md`, `## What you emit` names the id field `vw_id` where the
envelope needs `cid` — fix_class: prompt_wording", which is a work item.

**It is not a gate.** Nothing here stops a run, fails a build or blocks a wave.
Nothing here repairs an artifact, rewrites a response or touches the store. It
observes, it records, and it hands a person something to read.

**The governing rule: observe SHAPE, never judge CONTENT.** Id grammar, namespace
ownership, pointer targets, tag vocabulary, envelope keys, collisions, coordinate
mode, disjoint wave-7 fields — protocol facts, every one of them checkable
without an opinion about whether a character is well drawn. The moment a check
would need to read a sentence and decide whether it is any good, the check does
not belong here.

**The contract is derived, never restated.** Everything a check tests, it reads
from the thing that already says it:

  `waves.spec`          namespaces, emits, fanout, kind, wave, patch fields
  `canon`               id grammar, NAMESPACES, TAG_VOCABULARY, validate, find_cids
  `agents.roles`        the envelope keys — `cid`, `nodes`, `patches`, `roster`
  `store.query`         EXTENT_PREFIXES: which namespaces can claim source at all
  `agent_prompts/agents` the coordinate mode, and the section a finding points at
  `agent_prompts/agents/<agent>/2_emit.md` whether the declared shape is demonstrated

A harness that hardcoded what `cast_agent` emits would be a second source of
truth, and it would drift the first time somebody edited the roster. Where a fact
exists only in a comment — canon's open-valued tag namespaces — it is transcribed
here with the comment saying so, and that is the whole of the duplication.

**`prompt` and `fix_class` are the point of the exercise.** `prompt` is derived:
the agent's own role file always, and the section by matching the check to the
part of the contract it tests. All thirty role prompts carry the same seven `##`
headings, which is what makes the section mechanical rather than a guess.
`fix_class` routes the work:

  `prompt_wording`   an edit to the named section
  `missing_example`  `agent_prompts/agents/<agent>/2_emit.md` does not demonstrate
                     the case — checked by reading the file, never assumed
  `schema_gap`       the contract itself does not say; the prompt and the
                     machine-readable half disagree
  `engine_bug`       no prompt change will help. This is how the frame collision
                     should have been classified: no wording could have let a
                     blind fan-out call know its siblings' counters.

**Noise is the failure mode.** A check that always fires stops the record being
read, so findings AGGREGATE — one finding per (agent, check, class of offender)
carrying a `count` and a sample, never one per node. A check with nothing
trustworthy to compare against stays silent rather than reporting everything: the
pointer checks do nothing when no ids were loaded, and the coordinate-mode check
does nothing when the role prompts were not supplied.

The input is plain parsed JSON — `Call`, `AgentRun`, `Run` below — so nothing
here reads a database, opens a socket or needs a run to be in progress. Reading
`sandboxes/` off disk into a `Run` is a loader's job and deliberately not this
module's; a check that could find its own input could also find the wrong input.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from storyatom import canon
from storyatom.agents.roles import (
    CID_KEY,
    EDGES_KEY,
    HAS_MORE_KEY,
    NODES_KEY,
    PATCHES_KEY,
    ROSTER_KEY,
    TAGS_KEY,
)
from storyatom.intake.span import find_spans, parse_spans
from storyatom.store.query import EXTENT_PREFIXES
from storyatom.waves.spec import (
    AGENTS,
    FANOUT_NONE,
    PATCH_TARGETS,
    PATCH_WAVE,
    PATCHES,
    ROSTER_PLAN,
    WAVE_ORDER,
    AgentSpec,
)

__all__ = [
    "FIX_CLASSES",
    "FIX_ENGINE_BUG",
    "FIX_MISSING_EXAMPLE",
    "FIX_PROMPT_WORDING",
    "FIX_SCHEMA_GAP",
    "ROLE_SECTIONS",
    "SECTION_CANON",
    "SECTION_COORDINATES",
    "SECTION_EMIT",
    "SECTION_FAILURE",
    "SECTION_JOB",
    "SECTION_MUST_NOT",
    "SECTION_READING",
    "CHECKS",
    "AgentRun",
    "Call",
    "Finding",
    "Prompts",
    "Run",
    "check_coordinates",
    "check_coverage",
    "check_envelope",
    "check_identity",
    "check_instance_collision",
    "check_patches",
    "check_pointers",
    "check_tags",
    "default_prompts",
    "run_checks",
]


# --------------------------------------------------------------------------- #
# What a finding is
# --------------------------------------------------------------------------- #

# The four routes the work can take. A finding that does not say which one it is
# sends a reader to read a prompt that was never the problem.
FIX_PROMPT_WORDING = "prompt_wording"
FIX_MISSING_EXAMPLE = "missing_example"
FIX_SCHEMA_GAP = "schema_gap"
FIX_ENGINE_BUG = "engine_bug"

FIX_CLASSES: tuple[str, ...] = (
    FIX_PROMPT_WORDING,
    FIX_MISSING_EXAMPLE,
    FIX_SCHEMA_GAP,
    FIX_ENGINE_BUG,
)

# The seven `##` headings every agent pack in `agent_prompts/agents/` carries.
# All thirty files have exactly these, which is the property that makes `prompt`
# derivable rather than authored: a check knows which part of the contract it
# tests, and the section is a lookup from that. A role file that renames one of
# these does not break a check — the finding simply names a heading that is no
# longer there, which is itself visible on sight.
SECTION_JOB = "Your job"
SECTION_READING = "What you are reading"
SECTION_EMIT = "What you emit"
SECTION_CANON = "Canon — the ids you mint"
SECTION_FAILURE = "How you will go wrong"
SECTION_MUST_NOT = "You must not"
SECTION_COORDINATES = "Coordinates"

ROLE_SECTIONS: tuple[str, ...] = (
    SECTION_JOB,
    SECTION_READING,
    SECTION_EMIT,
    SECTION_CANON,
    SECTION_FAILURE,
    SECTION_MUST_NOT,
    SECTION_COORDINATES,
)


@dataclass(frozen=True)
class Finding:
    """One tuning instruction. Not an error message.

    The difference is `prompt` and `fix_class`. Everything above them says what
    happened precisely enough to believe it; those two say what to go and do
    about it, and they are why this record is worth reading at all.
    """

    agent: str
    check: str          # stable name, greppable across runs
    wave: str
    what: str           # one sentence: what the agent did
    offending: str      # the actual value, quoted — the id, the key, the tag
    where: str          # artifact file + json path, so it can be opened
    count: int          # how many times it happened in this run
    costs: str          # one sentence: what it costs downstream if left
    prompt: str         # WHICH role prompt and WHICH section should change
    fix_class: str      # one of FIX_CLASSES

    def line(self) -> str:
        """One grep-able line. The report layer renders; this is the fallback."""
        return (
            f"{self.agent} · {self.check} · x{self.count} · {self.fix_class}\n"
            f"    what   {self.what}\n"
            f"    value  {self.offending}\n"
            f"    where  {self.where}\n"
            f"    costs  {self.costs}\n"
            f"    fix    {self.prompt}"
        )


# --------------------------------------------------------------------------- #
# What a check reads
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Call:
    """One call's artifact, as it sits on disk. Parsed, never repaired.

    `raw` is `json.loads` of the agent's own bytes, or None where they did not
    parse — which is a finding rather than a reason to skip the file. `text` is
    kept beside it because a response that did not parse still has to be
    inspectable, exactly as `agents.runner` keeps both.

    `label` is the call's own name in the fan-out — the target cid it was handed,
    or "" for an agent whose fan-out is `none`. It is what makes the instance
    collision check possible: two ids are only a collision when two DIFFERENT
    calls minted them.
    """

    path: str
    label: str = ""
    raw: Any = None
    text: str = ""
    parse_error: str = ""
    # The provider's own word about why it stopped. `"length"` means it hit the
    # output ceiling we set, which is a fact about the machinery and not about
    # the agent — it routes a parse failure to engine_bug instead of sending
    # somebody to rewrite a prompt that was never read to the end.
    finish_reason: str = ""

    @property
    def parsed(self) -> bool:
        return isinstance(self.raw, dict)

    @property
    def truncated(self) -> bool:
        return self.finish_reason == "length"


@dataclass(frozen=True)
class AgentRun:
    """Every call one agent made in this run, in the order the fan-out made them.

    One agent that ran under four media is four of these, one per scope, because
    they are four sets of calls over four different indexes. `agent` is the
    roster name in every one of them, so `spec` still resolves; `scope` is how a
    reader tells which cut's artifacts a finding came out of, and it is "" for a
    run that declared no medium.
    """

    agent: str
    # After `calls` rather than beside `agent`, so that the two-positional form
    # callers already use keeps meaning what it always meant.
    calls: tuple[Call, ...] = ()
    scope: str = ""

    @property
    def spec(self) -> AgentSpec | None:
        """The roster row, or None for a name the roster does not carry.

        None rather than a raise: `assistant_agent` is deliberately outside the
        wave model, and an artifact directory holding one is a thing to skip
        rather than a reason to stop reading the run.
        """
        return AGENTS.get(self.agent)


@dataclass(frozen=True)
class Run:
    """One run's artifacts, and the two facts that live above any single agent.

    `known` is every cid the store already held before this run — ids from an
    earlier run that a pointer may legitimately resolve to. It is separate from
    what these artifacts declare so that a pointer check reading a partial set of
    artifacts does not report the whole graph as dangling.

    `total_rows` is the normalized source's row count, and coverage is silent
    without it. Nought is not "no rows"; it is "nobody told us", and a coverage
    report against an unknown denominator is a number that reads as a fact.
    """

    agents: tuple[AgentRun, ...] = ()
    known: frozenset[str] = frozenset()
    total_rows: int = 0
    # The prompts this run was made with. Optional, and the checks that need it
    # stay silent without it rather than guessing — the coordinate mode is stated
    # per agent in its own role file and nowhere else, so a guess would be a
    # second contract.
    prompts: "Prompts | None" = None

    def by_name(self) -> dict[str, AgentRun]:
        return {agent.agent: agent for agent in self.agents}

    def declared(self) -> frozenset[str]:
        """Every cid any agent in this run wrote on a node. Derived, not passed.

        Passing it in would be a second answer to *what did this run declare*,
        and the first place the two would disagree is the pointer check, which is
        the one that most needs to be believed.
        """
        found: set[str] = set()
        for agent in self.agents:
            for call in agent.calls:
                for _, node in _nodes(call):
                    cid = node.get(CID_KEY)
                    if isinstance(cid, str) and cid.strip():
                        found.add(cid.strip())
        return frozenset(found)

    def resolvable(self) -> frozenset[str]:
        """Every id a pointer in this run may legitimately land on."""
        return self.declared() | self.known

    def owner_slugs(self) -> dict[str, frozenset[str]]:
        """`{owner prefix: the slugs declared under it}` — where an owned id splits.

        The registry `canon.parse` takes `owner_slugs` for. Without it the split
        is at the first underscore, which is right for `state_ren_oilskin` and
        wrong for every multi-token parent the canon's own disambiguation rule
        produces: `state_ren_smith_oilskin` reads as owner `ren`, and
        `subloc_high_forest_sunroot_shelf` as owner `high`. Read against the
        first-underscore split, this run's 56 owned names yielded 41 orphaned
        parents; read against the declared slugs it yields 11, and the drop is
        not the check getting quieter — the 30 it stopped reporting were never
        orphans.

        Built from `resolvable`, which is what the checks compare a pointer
        against: the ids these artifacts declare plus the ids the store already
        held. A parent declared in an earlier run is a real parent, and a child
        split against it is split correctly.
        """
        return _owner_slugs_of(self.resolvable())


@dataclass(frozen=True)
class Prompts:
    """`agent_prompts/`, read only to ROUTE a finding — never to make one.

    Two questions are asked of it and both are about routing rather than about
    the agent's output: does the worked example actually demonstrate this case
    (which separates `missing_example` from `prompt_wording`), and what does this
    agent's own `## Coordinates` section say its mode is. Nothing here decides
    whether an agent is wrong; it decides which document to send a person to.
    """

    root: Path
    _cache: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def role_path(self, agent: str) -> Path:
        return self.root / "agents" / agent / "1_role.md"

    def emit_path(self, agent: str) -> Path:
        return self.root / "agents" / agent / "2_emit.md"

    def thinking_path(self, agent: str) -> Path:
        return self.root / "agents" / agent / "3_thinking.md"

    def example_path(self, agent: str) -> Path:
        return self.emit_path(agent)

    def role(self, agent: str) -> str:
        """The agent's authored files, or "" where there is no ``1_role.md``.

        Segment 7 is ``1_role`` + ``3_thinking``. Segment 8 is ``2_emit``.
        Findings scan the whole folder so a section that lives in the emit
        contract is still addressable.

        "" rather than a raise. A missing role file is `roles.MissingRolePrompt`
        at call time and the run already stopped over it; a diagnostic that
        raised over the same thing would be a diagnostic that cannot report on
        the run that most needs reporting on.
        """
        key = f"role:{agent}"
        if key not in self._cache:
            from storyatom.agents.roles import PromptSet

            prompts = PromptSet(prompts_dir=self.root)
            self._cache[key] = prompts.authored_pack(agent)
        return self._cache[key]

    def example(self, agent: str) -> Any:
        """The worked example parsed, or None where there is no file or no JSON."""
        key = f"example:{agent}"
        if key not in self._cache:
            from storyatom.agents.roles import MalformedExample, PromptSet

            value: Any = None
            try:
                raw = PromptSet(prompts_dir=self.root).example_document(agent)
            except MalformedExample:
                # `roles.example_document` raises over this before the wave
                # runs. Here it means only that this file cannot answer a
                # routing question, so it does not.
                raw = None
            if raw is not None:
                try:
                    value = json.loads(raw)
                except json.JSONDecodeError:
                    value = None
            self._cache[key] = value
        return self._cache[key]


def default_prompts() -> Prompts:
    """The repo's own `agent_prompts/`.

    Never reached for implicitly. A check that found its own input could find the
    wrong input — a finding routed against a prompt set the run was not made with
    is worse than no routing at all — so a caller passes this in on `Run` or gets
    the conservative behaviour instead.
    """
    from storyatom.agents.roles import default_prompts as _prompt_set

    return Prompts(root=_prompt_set().prompts_dir)


# --------------------------------------------------------------------------- #
# Deriving the routing
# --------------------------------------------------------------------------- #

_SECTION_FILE = {
    SECTION_JOB: "1_role.md",
    SECTION_READING: "3_thinking.md",
    SECTION_EMIT: "2_emit.md",
    SECTION_CANON: "2_emit.md",
    SECTION_FAILURE: "2_emit.md",
    SECTION_MUST_NOT: "2_emit.md",
    SECTION_COORDINATES: "2_emit.md",
}


def _prompt_at(agent: str, section: str) -> str:
    """`prompt` — the file and the heading, in a form that opens."""
    name = _SECTION_FILE.get(section, "1_role.md")
    return f"agent_prompts/agents/{agent}/{name} — '## {section}'"


def _example_ref(agent: str) -> str:
    return f"agent_prompts/agents/{agent}/2_emit.md"


def _example_cids(prompts: Prompts | None, agent: str) -> frozenset[str]:
    """Every cid the agent's worked example declares on a node or patches.

    This is what separates `missing_example` from `prompt_wording`: a shape the
    example never shows is a shape the prompt asked for in prose only, and prose
    is what a strong model infers and a cheap model approximates.
    """
    if prompts is None:
        return frozenset()
    document = prompts.example(agent)
    if not isinstance(document, dict):
        return frozenset()
    found: set[str] = set()
    for key in (NODES_KEY, PATCHES_KEY):
        rows = document.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict):
                cid = row.get(CID_KEY)
                if isinstance(cid, str) and cid.strip():
                    found.add(cid.strip())
    return frozenset(found)


def _example_demonstrates(
    prompts: Prompts | None, agent: str, prefix: str
) -> bool | None:
    """Does the example show a well-formed id in this namespace?

    None where there is nothing to read, which is the only honest third answer:
    routing a finding to `missing_example` without having opened the example
    would send somebody to add a case that is already there.
    """
    if prompts is None or prompts.example(agent) is None:
        return None
    return any(
        cid.startswith(prefix) and not canon.validate(cid)
        for cid in _example_cids(prompts, agent)
    )


def _shape_fix_class(
    prompts: Prompts | None, agent: str, prefix: str
) -> str:
    """`missing_example` where the example does not show this namespace's form.

    The two classes are the same edit at different addresses. An id form the
    prompt states and the example demonstrates is a wording problem in the
    prompt; a form the prompt states and the example never shows is a gap in the
    example, and adding a sentence to the prompt will not close it.
    """
    shown = _example_demonstrates(prompts, agent, prefix)
    if shown is False:
        return FIX_MISSING_EXAMPLE
    return FIX_PROMPT_WORDING


def _owner_segment_fix_class(
    prompts: Prompts | None, agent: str, prefix: str
) -> str:
    """`missing_example` where every owned id shown hangs off a ONE-TOKEN parent.

    The distinction an orphaned parent turns on, and the reason
    `_shape_fix_class` is the wrong question here. `loc_harbour` plus *the
    harbour office* gives `subloc_harbour_office` — and slugifying the child's
    own name gives the same string, so an example built entirely on one-token
    parents demonstrates the rule and a wrong procedure at once. The wrong
    procedure is the one that generalises. It only comes apart at a two-token
    parent: under `loc_lyra_village`, *Lyra's home* slugified from the child is
    `subloc_lyra_home`, which claims a `loc_lyra` nobody declared, is
    structurally well-formed, and is caught by no validator.

    So the question is whether the example SHOWS a multi-token owner segment,
    not whether it shows the namespace at all. Where it does not, no sentence in
    the role prompt is going to out-argue the last document the model reads
    before the ask.

    The owner has to be declared in the same example, because an example whose
    child names a parent it never declares is teaching the defect rather than
    the rule.

    Owned SEQUENCES are not asked this. `frame_scene_0002_0001` carries its
    parent whole, prefix and all, so there is no segment to shorten and no
    ambiguity to demonstrate; those route through `_shape_fix_class` as before.
    """
    if prompts is None or not prefix:
        return FIX_PROMPT_WORDING
    namespace = canon.NAMESPACES.get(prefix)
    if namespace is not None and namespace.owned_sequence:
        return _shape_fix_class(prompts, agent, prefix)
    cids = _example_cids(prompts, agent)
    if not cids:
        return FIX_MISSING_EXAMPLE
    slugs = _owner_slugs_of(cids)
    for cid in sorted(cids):
        if not cid.startswith(prefix):
            continue
        parsed = _parse(cid, slugs)
        if parsed is None or not parsed.owner_slug or not parsed.owner_cid:
            continue
        if "_" in parsed.owner_slug and parsed.owner_cid in cids:
            return FIX_PROMPT_WORDING
    return FIX_MISSING_EXAMPLE


# --------------------------------------------------------------------------- #
# Reading a call
# --------------------------------------------------------------------------- #

def _nodes(call: Call) -> list[tuple[int, dict]]:
    """`nodes[]`, with the index each one sits at, non-objects skipped.

    The index is kept rather than re-derived so that `where` names the position
    in the file the reader is about to open, including where a non-object row
    shifted everything after it.
    """
    if not call.parsed:
        return []
    rows = call.raw.get(NODES_KEY)
    if not isinstance(rows, list):
        return []
    return [(i, row) for i, row in enumerate(rows) if isinstance(row, dict)]


def _patches(call: Call) -> list[tuple[int, dict]]:
    if not call.parsed:
        return []
    rows = call.raw.get(PATCHES_KEY)
    if not isinstance(rows, list):
        return []
    return [(i, row) for i, row in enumerate(rows) if isinstance(row, dict)]


def _walk(value: Any, path: str) -> Iterator[tuple[str, Any]]:
    """Every leaf in a JSON value, with the json path that reaches it.

    Depth-first and order-preserving, because the order an agent wrote its keys
    in is part of what a reader is looking at.
    """
    if isinstance(value, dict):
        for key, sub in value.items():
            yield from _walk(sub, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, sub in enumerate(value):
            yield from _walk(sub, f"{path}[{index}]")
    else:
        yield (path, value)


def _strings(value: Any, path: str) -> Iterator[tuple[str, str]]:
    for where, leaf in _walk(value, path):
        if isinstance(leaf, str) and leaf:
            yield (where, leaf)


def _owner_slugs_of(cids: Iterable[str]) -> dict[str, frozenset[str]]:
    """`{namespace prefix: the slugs declared in it}`, off a set of ids.

    Per namespace rather than one flat set, so a `state_` is never split at a
    `loc_` slug that happens to be the front of a person's name.
    """
    found: dict[str, set[str]] = {}
    for cid in cids:
        namespace = canon.namespace_for(cid)
        if namespace is None:
            continue
        slug = cid[len(namespace.prefix):]
        if slug:
            found.setdefault(namespace.prefix, set()).add(slug)
    return {prefix: frozenset(slugs) for prefix, slugs in found.items()}


def _parse(cid: str, slugs: dict[str, frozenset[str]]) -> canon.ParsedCid | None:
    """`canon.parse`, split against the parents this run actually declared.

    The registry is per owner namespace rather than one flat set, so a `state_`
    is never split at a `loc_` slug that happens to be a prefix of a person's
    name. An owned sequence carries its parent whole and is read structurally,
    which is why an empty set for its namespace costs it nothing.
    """
    namespace = canon.namespace_for(cid)
    if namespace is None:
        return canon.parse(cid)
    return canon.parse(cid, owner_slugs=slugs.get(namespace.owner_prefix or "", ()))


def _node_path(call: Call, index: int, tail: str = "") -> str:
    """`where` — the artifact file plus the json path inside it."""
    inside = f"{NODES_KEY}[{index}]" + (f".{tail}" if tail else "")
    return f"{call.path} · {inside}"


def _patch_path(call: Call, index: int, tail: str = "") -> str:
    inside = f"{PATCHES_KEY}[{index}]" + (f".{tail}" if tail else "")
    return f"{call.path} · {inside}"


# --------------------------------------------------------------------------- #
# Aggregation — the thing that keeps the record readable
# --------------------------------------------------------------------------- #

_SAMPLE_LIMIT = 3


class _Tally:
    """Findings, grouped so that 142 identical instructions are one instruction.

    A check that emits one finding per node produces a document nobody finishes,
    and a document nobody finishes is the same as no document. So a finding is
    per (agent, check, class of offender): the first site becomes `where`, the
    distinct offending values become a sample, and everything else becomes
    `count`.
    """

    def __init__(self) -> None:
        self._rows: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._order: list[tuple[str, str, str]] = []

    def add(
        self,
        *,
        agent: str,
        check: str,
        wave: str,
        what: str,
        offending: str,
        where: str,
        costs: str,
        prompt: str,
        fix_class: str,
        group: str | None = None,
        count: int = 1,
    ) -> None:
        key = (agent, check, group if group is not None else offending)
        row = self._rows.get(key)
        if row is None:
            row = self._rows[key] = {
                "agent": agent, "check": check, "wave": wave, "what": what,
                "where": where, "costs": costs, "prompt": prompt,
                "fix_class": fix_class, "count": 0,
                "samples": [], "seen": set(),
            }
            self._order.append(key)
        row["count"] += count
        # `seen` holds every DISTINCT value, not every add. Counting repeats into
        # "+N more" would report 210 writes of fifteen ids as a hundred and
        # sixty-eight further ids, and a number a reader cannot reconcile is a
        # number that makes them stop trusting the rest of the line.
        if offending and offending not in row["seen"]:
            row["seen"].add(offending)
            if len(row["samples"]) < _SAMPLE_LIMIT:
                row["samples"].append(offending)

    def findings(self) -> list[Finding]:
        out: list[Finding] = []
        for key in self._order:
            row = self._rows[key]
            offending = ", ".join(row["samples"])
            extra = len(row["seen"]) - len(row["samples"])
            if extra:
                offending += f" (+{extra} more)"
            out.append(
                Finding(
                    agent=row["agent"], check=row["check"], wave=row["wave"],
                    what=row["what"], offending=offending, where=row["where"],
                    count=row["count"], costs=row["costs"], prompt=row["prompt"],
                    fix_class=row["fix_class"],
                )
            )
        return out


# --------------------------------------------------------------------------- #
# Envelope
# --------------------------------------------------------------------------- #

ENVELOPE_PARSE = "envelope_parse"
ENVELOPE_NOT_OBJECT = "envelope_not_object"
ENVELOPE_MISSING_KEY = "envelope_missing_key"
ENVELOPE_UNEXPECTED_ROSTER = "envelope_unexpected_roster"
ENVELOPE_ROSTER_ROW_IS_NODE = "envelope_roster_row_is_node"
ENVELOPE_ROW_NOT_OBJECT = "envelope_row_not_object"
ENVELOPE_CID_KEY = "envelope_cid_key"
ENVELOPE_CID_MISSING = "envelope_cid_missing"
ENVELOPE_HAS_MORE_TYPE = "envelope_has_more_type"
ENVELOPE_HAS_MORE_TRUE = "envelope_has_more_true"
ENVELOPE_NESTED_NODE = "envelope_nested_node"

# The id key an agent reaches for instead of `cid`, in the exact spellings the
# output mandate already refuses by name. Derived per agent from its own
# namespaces — `roles._node_mandate` composes the same list — plus the two
# generic ones no namespace produces.
_GENERIC_ID_KEYS = ("id", "node_id", "name")


def _wrong_id_keys(spec: AgentSpec) -> tuple[str, ...]:
    return tuple(f"{prefix}id" for prefix in spec.namespaces) + _GENERIC_ID_KEYS


def _id_shaped_key(spec: AgentSpec, node: dict) -> tuple[str, str] | None:
    """The key this node put its id under, where it is not `cid`.

    Found by looking at VALUES rather than by matching a list of names: a string
    that resolves to one of this agent's own namespaces, sitting under a key that
    is not `cid`, is that node's id under the wrong name whatever the name is.
    Historical example: that caught `vw_id`, which cost an agent all thirty-nine of its nodes, and
    it catches the next spelling too without anybody adding it to a list.
    """
    for key, value in node.items():
        if key == CID_KEY or not isinstance(value, str):
            continue
        namespace = canon.namespace_for(value.strip())
        if namespace is not None and namespace.prefix in spec.namespaces:
            return (key, value.strip())
    # Nothing resolved. Fall back to the spellings the mandate names, so a node
    # whose id is malformed in the value AND misplaced in the key still reports
    # the key rather than reporting nothing.
    for key in _wrong_id_keys(spec):
        if key in node:
            value = node[key]
            return (key, value if isinstance(value, str) else repr(value))
    return None


def _self_identifying(value: dict) -> str | None:
    """The namespace this object claims for itself, under `<prefix>_id`.

    An object is a node in disguise when it carries its own id AND carries
    something else — `{"evt_id": "evt_0001", "description": ...}` is a node, and
    a lone `{"evt_id": "evt_0001"}` is a pointer somebody wrapped in an object.
    Only the first is a node that was never emitted, and reporting the second
    would be a check firing on something nobody would fix.

    The value has to resolve to the SAME namespace the key names. A key called
    `evt_id` holding `chr_0001` is a pointer at a different namespace under a
    misleading name, which is a different fault and is not this one.
    """
    if len(value) < 2:
        return None
    for key, inner in value.items():
        if not key.endswith("_id") or not isinstance(inner, str):
            continue
        stem = key[: -len("id")]          # `evt_id` -> `evt_`
        if stem not in canon.NAMESPACES:
            continue
        namespace = canon.namespace_for(inner.strip())
        if namespace is not None and namespace.prefix == stem:
            return stem
    return None


# The two shapes a node can be written inside another one, kept apart because
# only one of them is a fault whatever namespace it is in.
FORM_POINTER_FIELD = "pointer_field"
FORM_BURIED_PEER = "buried_peer"


def _nested_node_keys(node: dict) -> Iterator[tuple[str, str, int, str]]:
    """Peer nodes written INSIDE the node instead of beside it.

    The shape that turned 291 events into zero nodes: the events were written
    *inside* the beats that own them, so the JSON carried every one of them and
    the graph carried none. Nothing is rejected, because nothing was ever
    offered — the fault is invisible in a problem count and invisible in the
    store, and the only place it is visible is here.

    It arrives two ways and both are read, because the first draft of this check
    read only one of them and missed all 291:

      `pointer_field`  a `<prefix>_id` field holding an object — `"evt_id":
                       {...}`. The pointer is unusable whoever owns the
                       namespace, so this one is always a fault.
      `buried_peer`    a container of objects that each carry their own id —
                       `"events": [{"evt_id": "evt_0001", ...}, ...]`, which is
                       what `beat_agent` wrote where the worked example writes a
                       list of id STRINGS.

    The caller decides what to do with `buried_peer`, and the answer turns on
    ownership. `arc_agent`'s worked example nests `{"chr_id": ..., "what": ...,
    "why": ...}` under `turns` — an annotated CITATION of somebody else's node,
    which is a shape the repo itself teaches. Only a namespace the agent OWNS is
    a node that should have been emitted and was not.

    Grouped by the container key rather than by the index inside it, so 291
    buried events are one instruction and not two hundred and ninety-one.

    Yields `(key, prefix, how many objects, form)`.
    """
    counts: dict[tuple[str, str, str], int] = {}
    order: list[tuple[str, str, str]] = []

    def note(key: str, prefix: str, many: int, form: str) -> None:
        seen = (key, prefix, form)
        if seen not in counts:
            counts[seen] = 0
            order.append(seen)
        counts[seen] += many

    def visit(value: Any, key: str) -> None:
        # Only ever called on the node's VALUES, so everything it sees is
        # already inside the node. `key` stays the top-level container the walk
        # entered through, which is the address a reader opens the file at.
        if isinstance(value, dict):
            prefix = _self_identifying(value)
            if prefix is not None:
                note(key, prefix, 1, FORM_BURIED_PEER)
                # A buried node's own children are not a second finding: emit
                # the parent and the children come with it.
                return
            for sub in value.values():
                visit(sub, key)
        elif isinstance(value, list):
            for sub in value:
                visit(sub, key)

    for key, value in node.items():
        # `<prefix>_id` holding an object, checked before the walk so the
        # finding names the pointer field rather than the key inside it.
        if key.endswith("_id"):
            stem = key[: -len("id")]
            if stem in canon.NAMESPACES:
                if isinstance(value, dict):
                    note(key, stem, 1, FORM_POINTER_FIELD)
                    continue
                if isinstance(value, list):
                    buried = sum(1 for item in value if isinstance(item, dict))
                    if buried:
                        note(key, stem, buried, FORM_POINTER_FIELD)
                        continue
        visit(value, key)

    for (key, prefix, form) in order:
        yield (key, prefix, counts[(key, prefix, form)], form)


def check_envelope(run: Run) -> list[Finding]:
    """Does the answer arrive in the shape the output mandate asked for?

    The response parses; `nodes`/`patches`/`roster` are present per the spec's
    `emits`; every node carries `cid` spelled exactly; `has_more` is a boolean;
    and no node buries another node inside a pointer field.

    Historical examples: an agent that wrote `vw_id` lost all
    thirty-nine of its nodes with `problems: []` on every call, because a node
    with no `cid` is not written and nothing mints one on an agent's behalf.
    """
    tally = _Tally()
    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None:
            continue
        wave = spec.wave
        agent = spec.name

        for call in agent_run.calls:
            _envelope_of_call(tally, run, spec, call)

        # `has_more: true` is worth recording in its own right. It is a report
        # and nothing acts on it: no second call is made, so whatever the agent
        # left out is not in the graph and the namespace reads complete.
        unfinished = [c for c in agent_run.calls if _has_more_true(c)]
        if unfinished:
            truncated = [c for c in unfinished if c.truncated]
            tally.add(
                agent=agent, check=ENVELOPE_HAS_MORE_TRUE, wave=wave,
                what=(
                    "the agent set `has_more: true`, which is its own statement "
                    "that it did not finish the job in its role prompt"
                    if not truncated
                    else "the provider stopped the call at the output token "
                         "ceiling, so the answer breaks off rather than ending"
                ),
                offending=f"{HAS_MORE_KEY}: true",
                where=f"{unfinished[0].path} · {HAS_MORE_KEY}",
                count=len(unfinished),
                costs=(
                    "nothing re-asks it and no later call goes back for the rest, "
                    "so what it left out is absent from the graph and every wave "
                    "downstream reads the namespace as complete"
                ),
                prompt=(
                    _prompt_at(agent, SECTION_JOB)
                    if not truncated
                    else "raise the output ceiling for this agent's model tier "
                         "in storyatom/config.py — no prompt edit reaches this"
                ),
                fix_class=FIX_ENGINE_BUG if truncated else FIX_PROMPT_WORDING,
                group=HAS_MORE_KEY,
            )
    return tally.findings()


def _has_more_true(call: Call) -> bool:
    if call.truncated:
        return True
    return call.parsed and call.raw.get(HAS_MORE_KEY) is True


def _envelope_of_call(tally: _Tally, run: Run, spec: AgentSpec, call: Call) -> None:
    agent, wave = spec.name, spec.wave

    if call.raw is None and not call.parsed:
        tally.add(
            agent=agent, check=ENVELOPE_PARSE, wave=wave,
            what=(
                "the response is not JSON, so nothing in it was written"
                if not call.truncated
                else "the provider stopped at the output token ceiling, so the "
                     "text breaks off mid-value rather than being malformed"
            ),
            offending=(call.parse_error or call.text[:80] or "<empty>"),
            where=f"{call.path} · <whole file>",
            costs=(
                "the whole call is lost — nothing is repaired, nothing is "
                "re-asked, and the wave reports done with the namespace empty"
            ),
            prompt=(
                _prompt_at(agent, SECTION_EMIT)
                if not call.truncated
                else "raise the output ceiling for this agent's model tier in "
                     "storyatom/config.py — no prompt edit reaches this"
            ),
            fix_class=FIX_ENGINE_BUG if call.truncated else FIX_PROMPT_WORDING,
            group="parse",
        )
        return
    if not call.parsed:
        tally.add(
            agent=agent, check=ENVELOPE_NOT_OBJECT, wave=wave,
            what=(
                f"the top-level JSON is a {type(call.raw).__name__} and the "
                f"output mandate asks for one object"
            ),
            offending=type(call.raw).__name__,
            where=f"{call.path} · <whole file>",
            costs="nothing was written from it and no key could be read",
            prompt=_prompt_at(agent, SECTION_EMIT),
            fix_class=FIX_PROMPT_WORDING,
            group="not_object",
        )
        return

    raw = call.raw
    plan_roster = spec.roster_emits == ROSTER_PLAN
    roster_present = plan_roster and isinstance(raw.get(ROSTER_KEY), list)

    # The key the spec says this agent answers in. `nodes` is optional on exactly
    # one call in the system — the roster call of an agent whose roster is a plan
    # — and the runner reads it the same way, so the exemption is derived from
    # `roster_emits` rather than from the agent's name.
    wanted = PATCHES_KEY if spec.emits == PATCHES else NODES_KEY
    if wanted not in raw and not (wanted == NODES_KEY and roster_present):
        tally.add(
            agent=agent, check=ENVELOPE_MISSING_KEY, wave=wave,
            what=(
                f"the response has no `{wanted}` key, so nothing was written; "
                f"the keys it does have are {sorted(raw)}"
            ),
            offending=wanted,
            where=f"{call.path} · <top level>",
            count=1,
            costs=(
                "every row in the answer is unreachable — the call returns, the "
                "wave reports done, and the namespace is empty"
            ),
            prompt=_prompt_at(agent, SECTION_EMIT),
            fix_class=_missing_key_class(run, agent, wanted),
            group=wanted,
        )
    if ROSTER_KEY in raw and not plan_roster:
        tally.add(
            agent=agent, check=ENVELOPE_UNEXPECTED_ROSTER, wave=wave,
            what=(
                f"the response carries a `{ROSTER_KEY}` key, and this agent's "
                f"roster declares nodes rather than a plan "
                f"(roster_emits={spec.roster_emits!r})"
            ),
            offending=ROSTER_KEY,
            where=f"{call.path} · {ROSTER_KEY}",
            costs="nothing is written from it and the rows go nowhere",
            prompt=_prompt_at(agent, SECTION_EMIT),
            fix_class=FIX_PROMPT_WORDING,
            group=ROSTER_KEY,
        )
    if roster_present:
        for index, row in enumerate(raw[ROSTER_KEY]):
            if isinstance(row, dict) and CID_KEY in row:
                tally.add(
                    agent=agent, check=ENVELOPE_ROSTER_ROW_IS_NODE, wave=wave,
                    what=(
                        f"a roster row carries a `{CID_KEY}`, and a "
                        f"{spec.roster_unit or 'unit'} is a fan-out unit rather "
                        f"than a node — nothing in the graph points at one"
                    ),
                    offending=str(row[CID_KEY]),
                    where=f"{call.path} · {ROSTER_KEY}[{index}].{CID_KEY}",
                    costs=(
                        "an id-shaped value with no node behind it sends the "
                        "rehydrator's longest-match sweep and the dangling check "
                        "after something that must never exist"
                    ),
                    prompt=_prompt_at(agent, SECTION_EMIT),
                    fix_class=FIX_PROMPT_WORDING,
                    group="roster_cid",
                )

    rows = raw.get(NODES_KEY if spec.emits != PATCHES else PATCHES_KEY)
    if isinstance(rows, list):
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                tally.add(
                    agent=agent, check=ENVELOPE_ROW_NOT_OBJECT, wave=wave,
                    what=(
                        f"a row is a {type(row).__name__} rather than an object, "
                        f"so there is nothing in it to store"
                    ),
                    offending=type(row).__name__,
                    where=f"{call.path} · {wanted}[{index}]",
                    costs="the row is kept in the recorded output and never written",
                    prompt=_prompt_at(agent, SECTION_EMIT),
                    fix_class=FIX_PROMPT_WORDING,
                    group="row_not_object",
                )

    if spec.emits == PATCHES:
        return  # a patch has no `cid` grammar of its own; `check_patches` reads it

    for index, node in _nodes(call):
        cid = node.get(CID_KEY)
        # Read on EVERY node, whether or not the parent's own id landed. A beat
        # keyed `beat_id` was lost, and the events buried inside it were lost a
        # second, separate way — reading them only under a well-keyed parent
        # reported 258 of the 291 that are on disk, and a count a reader cannot
        # reconcile against the file is a count that costs the record its
        # credit.
        for key, prefix, buried, form in _nested_node_keys(node):
            owned = prefix in spec.namespaces
            if form == FORM_BURIED_PEER and not owned:
                # An annotated citation of somebody else's node — `{"chr_id":
                # ..., "what": ..., "why": ...}` — and `arc_agent`'s own worked
                # example writes exactly that. Nothing was lost: the node it
                # names exists, and a check that fires on the shape the repo
                # teaches is a check nobody will read past.
                continue
            tally.add(
                agent=agent, check=ENVELOPE_NESTED_NODE, wave=wave,
                what=(
                    f"`{key}` holds an object rather than an id — the "
                    f"{prefix} "
                    + (
                        "nodes this agent owns are nested inside their "
                        "parents instead of being emitted beside them"
                        if owned
                        else "node it points at is written out inline "
                             "instead of being cited"
                    )
                ),
                offending=key,
                where=_node_path(call, index, key),
                count=buried,
                costs=(
                    "every nested object is a node that was never offered to "
                    "the store: it is in the JSON, it is in no namespace, and "
                    "nothing is reported because nothing was rejected"
                    if owned
                    else "the pointer resolves to nothing and the inline copy "
                         "goes stale the moment the real node changes"
                ),
                prompt=_prompt_at(agent, SECTION_EMIT),
                fix_class=_shape_fix_class(run.prompts, agent, prefix)
                if owned else FIX_PROMPT_WORDING,
                group=f"nested:{key}",
            )

        if isinstance(cid, str) and cid.strip():
            continue

        found = _id_shaped_key(spec, node)
        if found is not None:
            key, value = found
            tally.add(
                agent=agent, check=ENVELOPE_CID_KEY, wave=wave,
                what=(
                    f"the node's id is under `{key}`; the key the envelope reads "
                    f"is `{CID_KEY}`, spelled exactly that"
                ),
                offending=key,
                where=_node_path(call, index, key),
                costs=(
                    "a node with no `cid` has no id to be stored under and is "
                    "never written — nothing mints one on an agent's behalf, "
                    "nothing re-asks, and the waves downstream compose around a "
                    "hole nobody can see until the piece is finished"
                ),
                prompt=_prompt_at(agent, SECTION_EMIT),
                fix_class=_cid_key_class(run.prompts, agent, key),
                group=f"cid_key:{key}",
            )
        else:
            tally.add(
                agent=agent, check=ENVELOPE_CID_MISSING, wave=wave,
                what=f"the node carries no `{CID_KEY}` and no id-shaped key at all",
                offending=", ".join(sorted(node)[:4]) or "<empty object>",
                where=_node_path(call, index),
                costs=(
                    "there is no id to store it under, so it is kept in the "
                    "recorded output and never reaches the graph"
                ),
                prompt=_prompt_at(agent, SECTION_EMIT),
                fix_class=FIX_PROMPT_WORDING,
                group="cid_missing",
            )

    if HAS_MORE_KEY in raw and not isinstance(raw[HAS_MORE_KEY], bool):
        tally.add(
            agent=agent, check=ENVELOPE_HAS_MORE_TYPE, wave=wave,
            what=(
                f"`{HAS_MORE_KEY}` is {raw[HAS_MORE_KEY]!r} and the mandate asks "
                f"for a JSON boolean"
            ),
            offending=repr(raw[HAS_MORE_KEY]),
            where=f"{call.path} · {HAS_MORE_KEY}",
            costs=(
                "it is read as absent, so a call that did not finish is "
                "indistinguishable from one that did — `bool(\"false\")` is True "
                "and a string here says the opposite of what it reads as"
            ),
            prompt=_prompt_at(agent, SECTION_EMIT),
            fix_class=FIX_PROMPT_WORDING,
            group="has_more_type",
        )


def _missing_key_class(run: Run, agent: str, wanted: str) -> str:
    """A missing envelope key is a `missing_example` where no example shows it.

    Segment 8 states the envelope in prose and the example is what shows it, and
    the two cheap-model waves are by a long way the largest generation in the
    system: a `beat_agent` that returns `{"beats": [...]}` because the mandate
    said the word "beats" produces a well-formed document with no `nodes` key,
    once per scene, in parallel, with nothing able to correct it.
    """
    if run.prompts is None:
        return FIX_PROMPT_WORDING
    document = run.prompts.example(agent)
    if document is None:
        return FIX_MISSING_EXAMPLE
    if isinstance(document, dict) and wanted in document:
        return FIX_PROMPT_WORDING
    return FIX_MISSING_EXAMPLE


def _cid_key_class(prompts: Prompts | None, agent: str, key: str) -> str:
    """Read the WORKED EXAMPLE, because it is the half that cannot equivocate.

    Historical example: `viewer_agent` keyed all thirty-nine of its nodes `vw_id`. The first version
    of this asked whether the role prompt mentions `vw_id` anywhere, and routed
    it to `schema_gap` because the prompt does — in the sentence that exists to
    forbid it: "The design note calls this the `vw_id`; the key you write is
    `cid`." A prose scan cannot tell a contract that says two things from a
    contract that names the other spelling in order to refuse it, and routing on
    one sends a reader to reconcile a contract that is already reconciled.

    So the question is put to `agent_prompts/agents/<agent>/2_emit.md`, which states
    the shape rather than describing it:

      the example keys a node under the wrong spelling   `schema_gap` — the two
                                                         halves genuinely disagree
      the example keys its nodes `cid`                   `prompt_wording` — the
                                                         shape is stated and shown,
                                                         and the prompt still let
                                                         this through
      no example, or no node in it carries `cid`         `missing_example`
    """
    if prompts is None:
        return FIX_PROMPT_WORDING
    document = prompts.example(agent)
    if not isinstance(document, dict):
        return FIX_MISSING_EXAMPLE
    rows = document.get(NODES_KEY)
    if not isinstance(rows, list):
        return FIX_MISSING_EXAMPLE
    nodes = [row for row in rows if isinstance(row, dict)]
    if any(key in row and CID_KEY not in row for row in nodes):
        return FIX_SCHEMA_GAP
    if any(CID_KEY in row for row in nodes):
        return FIX_PROMPT_WORDING
    return FIX_MISSING_EXAMPLE


# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #

IDENTITY_GRAMMAR = "identity_grammar"
IDENTITY_FOREIGN_NAMESPACE = "identity_foreign_namespace"
IDENTITY_ORPHAN_PARENT = "identity_orphan_parent"
IDENTITY_DUPLICATE_IN_CALL = "identity_duplicate_in_call"
IDENTITY_INSTANCE_COLLISION = "identity_instance_collision"


def check_identity(run: Run) -> list[Finding]:
    """Every cid passes `canon.validate`, sits in a namespace this agent owns,
    and — where it is owned — names a parent that exists.

    The grammar is not restated here. `canon.validate` is the grammar, and its
    sentences are already written for a person: what the id cannot do rather than
    what it looks like.
    """
    tally = _Tally()
    resolvable = run.resolvable()
    # Read once for the whole check, because it is the same registry for every
    # agent and rebuilding it per node would walk every artifact per id.
    slugs = run.owner_slugs()
    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None or spec.emits == PATCHES:
            continue
        agent, wave = spec.name, spec.wave

        for call in agent_run.calls:
            seen_here: dict[str, int] = {}
            for index, node in _nodes(call):
                cid = node.get(CID_KEY)
                if not isinstance(cid, str) or not cid.strip():
                    continue                    # `check_envelope` holds this one
                cid = cid.strip()

                problems = canon.validate(cid)
                namespace = canon.namespace_for(cid)
                if problems:
                    prefix = namespace.prefix if namespace else ""
                    tally.add(
                        agent=agent, check=IDENTITY_GRAMMAR, wave=wave,
                        what=problems[0],
                        offending=cid,
                        where=_node_path(call, index, CID_KEY),
                        costs=(
                            "the id is stored exactly as written and nothing "
                            "renames it, so every pointer aimed at the id the "
                            "canon would have produced dangles instead"
                        ),
                        prompt=_prompt_at(agent, SECTION_CANON),
                        fix_class=_shape_fix_class(run.prompts, agent, prefix)
                        if prefix else FIX_PROMPT_WORDING,
                        group=f"grammar:{prefix or '?'}",
                    )

                if namespace is not None and namespace.prefix not in spec.namespaces:
                    owner = namespace.agent
                    tally.add(
                        agent=agent, check=IDENTITY_FOREIGN_NAMESPACE, wave=wave,
                        what=(
                            f"the node is minted in `{namespace.prefix}`, which "
                            f"the roster gives to {owner}; this agent mints in "
                            f"{', '.join(spec.namespaces) or 'nothing'}"
                        ),
                        offending=cid,
                        where=_node_path(call, index, CID_KEY),
                        costs=(
                            f"the row lands in a namespace this agent does not "
                            f"own, where {owner}'s own writes will read as later "
                            f"versions of it — one lens per namespace is what "
                            f"makes a parallel wave safe, and this breaks it"
                        ),
                        prompt=_prompt_at(agent, SECTION_CANON),
                        fix_class=FIX_PROMPT_WORDING,
                        group=f"foreign:{namespace.prefix}",
                    )

                # An owned id names its parent in the id itself, which is the
                # whole safety property of owner-scoping: the owner is obvious in
                # the string. An owner nothing declared makes it obvious and wrong.
                #
                # Split against the parents this run declared, never at the first
                # underscore. `cast_ren_smith` is the normal output of the
                # canon's own disambiguate-by-meaning rule, and a bare split
                # reads `state_ren_smith_oilskin` as owner `ren` — so on the run
                # that made the case for this, 41 of 56 owned names were reported
                # as orphans and 30 of those were correct ids read wrongly. A
                # check that fires four times out of five is a check nobody
                # finishes reading.
                parsed = _parse(cid, slugs)
                if (
                    resolvable
                    and parsed is not None
                    and parsed.owner_cid
                    and parsed.owner_cid not in resolvable
                ):
                    tally.add(
                        agent=agent, check=IDENTITY_ORPHAN_PARENT, wave=wave,
                        what=(
                            f"the id names `{parsed.owner_cid}` as its owner and "
                            f"no node in this run declares it"
                        ),
                        offending=cid,
                        where=_node_path(call, index, CID_KEY),
                        costs=(
                            "the node hangs off a parent that is not there, so "
                            "every walk from the parent down misses it and every "
                            "walk from it up dangles"
                        ),
                        prompt=_prompt_at(agent, SECTION_CANON),
                        fix_class=_owner_segment_fix_class(
                            run.prompts,
                            agent,
                            namespace.prefix if namespace else "",
                        ),
                        group="orphan",
                    )

                first = seen_here.get(cid)
                if first is not None:
                    tally.add(
                        agent=agent, check=IDENTITY_DUPLICATE_IN_CALL, wave=wave,
                        what=(
                            f"one call emitted `{cid}` twice, at "
                            f"{NODES_KEY}[{first}] and {NODES_KEY}[{index}]"
                        ),
                        offending=cid,
                        where=_node_path(call, index, CID_KEY),
                        costs=(
                            "the store reads the second write as a new version of "
                            "the first, so the earlier node is superseded by its "
                            "own call and only one of the two survives"
                        ),
                        prompt=_prompt_at(agent, SECTION_CANON),
                        fix_class=FIX_PROMPT_WORDING,
                        group="duplicate",
                    )
                else:
                    seen_here[cid] = index
    return tally.findings()


def _entitled_to(cid: str, label: str) -> bool:
    """Was this call allowed to write this id, whoever else wrote it?

    Three answers, and every one of them is read off the roster's own shape
    rather than off an agent's name.

    **A call with no label** is a call with no fan-out unit — an agent whose
    `fanout` is `none`, or the roster call of one that has a roster. Its subject
    is the whole piece, so there is no sibling it could be colliding with, and a
    second call under the same empty label is a re-run.

    **The cid it was handed.** `location_agent`'s per-place call writes the
    `loc_` its roster just declared.

    **Anything that cid owns.** The same arrangement one level down: the roster
    declares the rooms, the per-place call details them. `canon.is_owned_by`
    reads the parent out of the id against this call's own unit, so a two-word
    place's rooms are recognised as that place's.

    False for an id whose owner segment is missing — `subloc_sunroot_shelf`
    names a `loc_sunroot` no call was handed — which is not a gap: nothing can
    know that id was meant to be this call's, and `IDENTITY_ORPHAN_PARENT` is
    the finding that names what actually went wrong.
    """
    if not label:
        return True
    return cid == label or canon.is_owned_by(cid, label)


def check_instance_collision(run: Run) -> list[Finding]:
    """Within one agent's fan-out, no two CALLS emit the same cid.

    This is the check that catches 142 frames overwriting each other, and it is
    the one that has to compare ACROSS calls: fourteen `frame_agent` calls each
    minted `frame_0001, frame_0002…` off its own local counter, because none of
    them could see its siblings. `store.write_node` correctly read each re-used
    cid as a NEW VERSION of that node, so every call's frames superseded the last
    call's. 212 nodes emitted, 70 survived, `frame_0001` written eleven times,
    and every one of those calls reported `problems: []`.

    It is `engine_bug` wherever the fan-out is real, and that classification is
    the reason `fix_class` exists at all: **no wording could have let a blind call
    know its siblings' counters.** The fix was owner-scoped ids in `canon`, not a
    sentence in a prompt.

    A call writing out the cid it was **handed** is entitled to it, and so is a
    call writing anything that cid OWNS. That is `location_agent`'s whole shape
    — the roster call declares every `loc_` and its rooms, and each call behind
    it writes one place and its rooms in full — and reading only the first half
    reported five sub-locations per run as collisions for doing exactly what the
    design asks. `agents.runner._may_supersede` makes the same exemption against
    `subject`; it is derived from the call's own label here, and from the owner
    relationship in `canon` rather than from an agent's name, for the same
    reason. See `_entitled_to`.

    An entitled writer is **kept and marked**, not dropped. A call reaching into
    a unit it was never handed is still a collision with the call that owns that
    unit, and dropping the owner first would leave one label standing and report
    nothing.
    """
    tally = _Tally()
    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None or spec.emits == PATCHES:
            continue
        agent, wave = spec.name, spec.wave

        # cid -> the (call, index, entitled) sites that minted it, in fan-out
        # order. Entitled sites are kept rather than dropped, because a write
        # that had no entitlement is a collision with whoever else wrote the id
        # — and dropping the entitled writer first would leave one label
        # standing and report nothing.
        writers: dict[str, list[tuple[Call, int, bool]]] = {}
        for call in agent_run.calls:
            for index, node in _nodes(call):
                cid = node.get(CID_KEY)
                if not isinstance(cid, str) or not cid.strip():
                    continue
                cid = cid.strip()
                writers.setdefault(cid, []).append(
                    (call, index, _entitled_to(cid, call.label))
                )

        for cid, sites in writers.items():
            labels = {call.label for call, _, _ in sites}
            if len(labels) < 2:
                continue
            offenders = [site for site in sites if not site[2]]
            if not offenders:
                # Every call that wrote it was entitled to: the roster declaring
                # its own fan-out, and each per-item call detailing its own unit
                # and that unit's children. This is the design's shape.
                continue
            namespace = canon.namespace_for(cid)
            prefix = namespace.prefix if namespace else "?"
            fanned = spec.fanout != FANOUT_NONE
            ordered = sorted(labels)
            second_call, second_index, _ = offenders[-1]
            tally.add(
                agent=agent, check=IDENTITY_INSTANCE_COLLISION, wave=wave,
                what=(
                    f"{len(labels)} calls of this fan-out each minted `{cid}` — "
                    f"{', '.join(ordered[:2])} and {len(labels) - 2} more"
                    if len(labels) > 2
                    else f"{len(labels)} calls of this fan-out each minted "
                         f"`{cid}` — {' and '.join(ordered)}"
                ),
                offending=cid,
                # The LAST unentitled site, deliberately. The first write is the
                # one that survived; the reader needs the call whose work was
                # superseded, and it is never a call that was entitled to the id.
                where=_node_path(second_call, second_index, CID_KEY),
                count=len(sites) - 1,
                costs=(
                    "the store reads a re-used cid as a NEW VERSION of that node, "
                    "so each call's nodes supersede the last call's and only the "
                    "final write survives — silently, with every call reporting "
                    "`problems: []`"
                ),
                prompt=(
                    f"none — `{prefix}` has to be owner-scoped in "
                    f"storyatom/canon.py so a blind call can mint inside the unit "
                    f"it was handed; see `mint_owned_ordinal`"
                    if fanned
                    else _prompt_at(agent, SECTION_CANON)
                ),
                fix_class=FIX_ENGINE_BUG if fanned else FIX_PROMPT_WORDING,
                group=f"collision:{prefix}",
            )
    return tally.findings()


# --------------------------------------------------------------------------- #
# Pointers
# --------------------------------------------------------------------------- #

POINTER_DANGLING_FIELD = "pointer_dangling_field"
POINTER_DANGLING_PROSE = "pointer_dangling_prose"
POINTER_DANGLING_EDGE = "pointer_dangling_edge"


def _pointers_in(node: dict, base: str) -> Iterator[tuple[str, str, str]]:
    """Every id this node points at, as `(json path, cid, how it was written)`.

    Three ways, and they are separated because they fail differently. A **field**
    pointer is a value that *is* an id — the peer node either exists or the
    pointer names nothing. A **prose** pointer is an id written inline in running
    text, which is how the canon says ids are written in prose and is the one a
    reader will never notice is broken. An **edge** pointer is `to`/`from`, and
    an edge at an undeclared id is the most informative row in the graph: it is
    one lens naming something an earlier wave left out.
    """
    for path, text in _strings(node, base):
        if path.endswith(f".{CID_KEY}") and path.count(".") == base.count(".") + 1:
            continue                            # the node's own id
        found = canon.find_cids(text)
        if not found:
            continue
        stripped = text.strip()
        edge = f".{EDGES_KEY}[" in path and (
            path.endswith(".to") or path.endswith(".from")
        )
        for _, _, cid in found:
            if edge:
                yield (path, cid, "edge")
            elif cid == stripped:
                yield (path, cid, "field")
            else:
                yield (path, cid, "prose")


def check_pointers(run: Run) -> list[Finding]:
    """Every referenced id resolves, or is recorded dangling.

    Ids written inline in prose are read with `canon.find_cids`, longest match
    at each position — `cast_ren` is a prefix of `cast_ren_smith`, and a scanner
    that stopped at the first plausible id would report the wrong thing in every
    document the system renders.

    **Silent where there is nothing to compare against.** With no ids loaded,
    every pointer in the run resolves to nothing and this check would report the
    whole graph. That is not a finding, it is a misconfigured read, and a check
    that always fires is what stops the record being read.
    """
    tally = _Tally()
    resolvable = run.resolvable()
    if not resolvable:
        return []

    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None:
            continue
        agent, wave = spec.name, spec.wave
        for call in agent_run.calls:
            for index, node in _nodes(call):
                own = node.get(CID_KEY)
                if not isinstance(own, str) or not own.strip():
                    # A node with no `cid` is never written, so neither is
                    # anything it points at. `check_envelope` already has this
                    # one, and reporting its pointers too turns thirty-nine
                    # misspelled keys into seventy-eight instructions — the
                    # second set of which says the agent failed to declare ids it
                    # declared under the wrong name.
                    continue
                own = own.strip()
                base = f"{NODES_KEY}[{index}]"
                for path, cid, how in _pointers_in(node, base):
                    if cid in resolvable or cid == own:
                        continue
                    namespace = canon.namespace_for(cid)
                    prefix = namespace.prefix if namespace else "?"
                    owner = namespace.agent if namespace else "nobody"
                    check = {
                        "field": POINTER_DANGLING_FIELD,
                        "prose": POINTER_DANGLING_PROSE,
                        "edge": POINTER_DANGLING_EDGE,
                    }[how]
                    tally.add(
                        agent=agent, check=check, wave=wave,
                        what=(
                            f"the node points at `{cid}` and no node in this run "
                            f"declares it; `{prefix}` belongs to {owner}"
                            + (
                                ", and it is written inline in prose where "
                                "nobody will see it break"
                                if how == "prose" else ""
                            )
                        ),
                        offending=cid,
                        where=f"{call.path} · {path}",
                        costs=(
                            "the pointer resolves to nothing: rehydration leaves "
                            "the raw handle in the rendered text, and whatever "
                            f"{owner} was supposed to declare is missing from the "
                            "finished piece with nothing to say so"
                        ),
                        prompt=_prompt_at(agent, SECTION_READING),
                        fix_class=FIX_PROMPT_WORDING,
                        group=f"{how}:{prefix}",
                    )
    return tally.findings()


# --------------------------------------------------------------------------- #
# Coordinates
# --------------------------------------------------------------------------- #

COORDINATES_MODE_NONE = "coordinates_mode_none"
COORDINATES_EXTENT_ABSENT = "coordinates_extent_absent"
COORDINATES_EXTENT_FROM_EVIDENCE = "coordinates_extent_from_evidence"
COORDINATES_UNPARSEABLE = "coordinates_unparseable"
COORDINATES_MULTI_RANGE_LOST = "coordinates_multi_range_lost"

MODE_EXTENT = "extent"
MODE_EVIDENCE = "evidence"
MODE_NONE = "none"

# The keys whose VALUE is a coordinate claim rather than prose that mentions one.
# `span` is named in the envelope itself, in the edge shape the output mandate
# prints. The other four are named in the role prompts' own `## Coordinates`
# sections as the field the claim goes in: `extent` for dialogue, `source` for
# movement ("put it in `source` and mean it"), `first_seen` for the four
# first-use lenses and `first_shown` for states.
#
# A key here holding something that is not a range is not automatically a fault —
# `movement_action_agent` is told to say there is no extent where `attested` is
# `required` — which is what `_looks_like_an_attempt` is for.
_COORDINATE_KEYS = ("extent", "span", "source", "first_seen", "first_shown")

# The bold claim every role prompt's `## Coordinates` section opens with, e.g.
# `You emit **extent**.` / `You emit **evidence**, never extent.`
_BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)


def _coordinate_mode(prompts: Prompts | None, agent: str) -> frozenset[str] | None:
    """What this agent's own role prompt says its coordinate mode is.

    Read from the prompt rather than derived from `kind`, because `kind` does not
    answer it: `relation_agent` is an extract and emits evidence, `narrative_agent`
    and `states_agent` are composes and emit extent, and `thematic_agent` is the
    one lens that emits both and says so. A rule fitted to the common case would
    fire wrongly on five agents, and a check that fires wrongly is noise.

    None where there is nothing to read. The mode is stated in exactly one place
    and inventing a second one would be the drift this whole module exists to
    stop.
    """
    if prompts is None:
        return None
    role = prompts.role(agent)
    if not role:
        return None
    start = role.find(f"## {SECTION_COORDINATES}")
    if start < 0:
        return None
    body = role[start + len(SECTION_COORDINATES) + 3:]
    # The opening paragraph only. What comes after it qualifies the claim; the
    # claim itself is the first thing said.
    paragraph = body.strip().split("\n\n", 1)[0].lower()
    claim = " ".join(_BOLD.findall(paragraph))
    if not claim:
        return None
    if "none" in claim or "neither" in claim:
        return frozenset({MODE_NONE})
    if "both" in claim:
        return frozenset({MODE_EXTENT, MODE_EVIDENCE})
    modes: set[str] = set()
    if "evidence" in claim or "first-use pointer" in claim:
        # "first-use pointers, not extents" — a citation of where a name first
        # appears is a claim resting on the source, not a claim that the entity
        # occupies it.
        modes.add(MODE_EVIDENCE)
    if "extent" in claim and not ("never extent" in claim or "not extent" in claim):
        modes.add(MODE_EXTENT)
    return frozenset(modes) or None


def _coordinate_claims(node: dict, base: str) -> list[tuple[str, Any]]:
    """Every value in this node that is a coordinate claim, with its path.

    Two forms are in use and both are legal. A `[r_from, r_to]` integer pair
    under a coordinate key, which is what the worked examples write and what
    `agents.runner._span` reads; and a coordinate token written into prose, which
    is what `intake.span.find_spans` picks out of running text.

    The value is taken WHOLE and never descended into. `[421, 424]` is one claim
    made of two numbers, and walking inside it would report 421 and 424 as two
    coordinates that each read as nothing — which is a check firing on the exact
    shape the contract asks for.
    """
    out: list[tuple[str, Any]] = []

    def visit(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, sub in value.items():
                inner = f"{path}.{key}" if path else str(key)
                if key in _COORDINATE_KEYS:
                    out.append((inner, sub))
                else:
                    visit(sub, inner)
        elif isinstance(value, list):
            for index, sub in enumerate(value):
                visit(sub, f"{path}[{index}]")

    visit(node, base)
    return out


def _reads_as_span(value: Any) -> bool:
    """Is this a coordinate claim that survives being read?

    A two-integer pair is one — that is the shape the store's `span` column takes
    and the shape every worked example writes. A string is one where
    `parse_spans` returns anything at all; it deliberately returns `[]` for a
    token with any unreadable part, because a partial coordinate silently
    accepted is a claim quietly moved. A list of strings that each read is one
    too: Context Assembly §7 lets a single claim carry several ranges, and
    several ranges written as several strings is the unambiguous way to do it.
    """
    if isinstance(value, (list, tuple)):
        if len(value) == 2 and all(
            isinstance(v, int) and not isinstance(v, bool) for v in value
        ):
            return True
        return bool(value) and all(
            isinstance(v, str) and parse_spans(v) for v in value
        )
    if isinstance(value, str):
        return bool(parse_spans(value))
    return False


def _has_any_coordinate(node: dict, base: str) -> bool:
    if any(_reads_as_span(v) for _, v in _coordinate_claims(node, base)):
        return True
    return any(find_spans(text) for _, text in _strings(node, base))


def check_coordinates(run: Run) -> list[Finding]:
    """The coordinate mode matches what the agent's own role prompt declares,
    spans parse, and a multi-range claim keeps every range.

    Context Assembly §7 splits every coordinate into two kinds. An **extent** says
    the thing is here and the range IS the item; **evidence** says I read this
    from here. Only extents can claim source, which is why `query.EXTENT_PREFIXES`
    is the list coverage reads — and why a render lens emitting a coordinate is
    making a second, weaker claim on source the pipeline has already covered.

    The mode checks are silent without `Run.prompts`, because the mode is stated
    in the role prompt and nowhere else.
    """
    tally = _Tally()
    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None:
            continue
        agent, wave = spec.name, spec.wave
        mode = _coordinate_mode(run.prompts, agent)

        claimed_anywhere = False
        node_count = 0
        first_site: tuple[Call, int] | None = None

        for call in agent_run.calls:
            rows = _patches(call) if spec.emits == PATCHES else _nodes(call)
            container = PATCHES_KEY if spec.emits == PATCHES else NODES_KEY
            for index, node in rows:
                base = f"{container}[{index}]"
                node_count += 1
                if first_site is None:
                    first_site = (call, index)

                for path, value in _coordinate_claims(node, base):
                    if _reads_as_span(value):
                        continue
                    if not _looks_like_an_attempt(value):
                        continue
                    tally.add(
                        agent=agent, check=COORDINATES_UNPARSEABLE, wave=wave,
                        what=(
                            f"`{path.rsplit('.', 1)[-1]}` is {value!r}, which "
                            f"reads as no range at all"
                        ),
                        offending=repr(value),
                        where=f"{call.path} · {path}",
                        costs=(
                            "the claim is stored with no coordinate behind it, so "
                            "the rows it meant to point at read as unclaimed and "
                            "nothing can join it back to the source"
                        ),
                        prompt=_prompt_at(agent, SECTION_COORDINATES),
                        fix_class=_shape_fix_class(
                            run.prompts, agent, _prefix_of(node)
                        ),
                        group="unparseable",
                    )
                    if isinstance(value, str) and "," in value:
                        parts = len([p for p in value.split(",") if p.strip()])
                        tally.add(
                            agent=agent, check=COORDINATES_MULTI_RANGE_LOST,
                            wave=wave,
                            what=(
                                f"a {parts}-range claim was written as one token "
                                f"and no part of it reads — a token with any "
                                f"unreadable part is dropped whole rather than "
                                f"kept in the parts that happened to scan"
                            ),
                            offending=repr(value),
                            where=f"{call.path} · {path}",
                            count=parts,
                            costs=(
                                "every range in the claim is lost, and folding "
                                "them into one would have claimed the rows "
                                "between them that nobody claimed"
                            ),
                            prompt=_prompt_at(agent, SECTION_COORDINATES),
                            fix_class=FIX_MISSING_EXAMPLE,
                            group="multi_range",
                        )

                has = _has_any_coordinate(node, base)
                claimed_anywhere = claimed_anywhere or has

                if mode == frozenset({MODE_NONE}) and has:
                    tally.add(
                        agent=agent, check=COORDINATES_MODE_NONE, wave=wave,
                        what=(
                            "this agent's `## Coordinates` section says it emits "
                            "**none** — its join key is the id, not the row — and "
                            "the node carries a coordinate range"
                        ),
                        offending=_first_coordinate_text(node, base),
                        where=f"{call.path} · {base}",
                        costs=(
                            "a second, weaker claim on source the pipeline has "
                            "already covered: the rows read as claimed by a lens "
                            "that was never reading them"
                        ),
                        prompt=_prompt_at(agent, SECTION_COORDINATES),
                        fix_class=FIX_PROMPT_WORDING,
                        group="mode_none",
                    )

                if (
                    mode is not None
                    and MODE_EXTENT not in mode
                    and any(
                        path.rsplit(".", 1)[-1] == "extent"
                        for path, _ in _coordinate_claims(node, base)
                    )
                ):
                    tally.add(
                        agent=agent, check=COORDINATES_EXTENT_FROM_EVIDENCE,
                        wave=wave,
                        what=(
                            "the node carries a field named `extent`, and this "
                            "agent's `## Coordinates` section says it emits "
                            "evidence — it reads a claim from the source rather "
                            "than saying the thing is there"
                        ),
                        offending="extent",
                        where=f"{call.path} · {base}.extent",
                        costs=(
                            "an evidence range read as an extent claims source "
                            "rows for a thing that does not occupy them, and "
                            "coverage then reads a stretch nobody indexed as "
                            "covered"
                        ),
                        prompt=_prompt_at(agent, SECTION_COORDINATES),
                        fix_class=FIX_PROMPT_WORDING,
                        group="extent_from_evidence",
                    )

        # An extent lens that claimed nothing at all, anywhere. Reported per agent
        # rather than per node because a single node without a coordinate is
        # often correct — `movement_action_agent` has no extent to give where
        # `attested` is `required`, and `states_agent` has none for a garment the
        # page never described. A namespace that claims NOTHING is not that.
        if (
            mode is not None
            and MODE_EXTENT in mode
            and node_count
            and not claimed_anywhere
            and first_site is not None
        ):
            call, index = first_site
            tally.add(
                agent=agent, check=COORDINATES_EXTENT_ABSENT, wave=wave,
                what=(
                    f"this agent's `## Coordinates` section says it emits "
                    f"**extent**, and not one of its {node_count} nodes carries a "
                    f"coordinate range"
                ),
                offending="<no extent on any node>",
                where=_node_path(call, index),
                count=node_count,
                costs=(
                    "the range IS the item for an extent lens, so every row it "
                    "read reads as unclaimed and nothing downstream can resolve "
                    "its nodes back onto the source"
                    + (
                        " — and this namespace is one of the three coverage is "
                        "measured against"
                        if any(p in EXTENT_PREFIXES for p in spec.namespaces)
                        else ""
                    )
                ),
                prompt=_prompt_at(agent, SECTION_COORDINATES),
                fix_class=_shape_fix_class(
                    run.prompts, agent, spec.namespaces[0] if spec.namespaces else ""
                ),
                group="extent_absent",
            )
    return tally.findings()


# A row or column marker with its number attached, and a token made of nothing
# but coordinate furniture. Either one was reaching for a range; anything else
# was not, and reporting it would be this module reading content.
_COORDINATE_TOKEN = re.compile(r"[rRcC]\d")
_COORDINATE_ONLY = re.compile(r"[\s\d,()rRcC\-–—]+")


def _looks_like_an_attempt(value: Any) -> bool:
    """Was this value trying to be a coordinate?

    Three things share these key names and only one of them is a range. A key
    named `extent` holding the word "unstated" is an agent saying there is no
    range, which is what `movement_action_agent` is told to do where `attested`
    is `required`. A key named `source` holding `mov_chr_0031_0001` is
    `sfx_agent` naming what makes the sound — an id is a pointer, never a
    coordinate, and the namespace table is what says so.
    """
    if isinstance(value, (list, tuple)):
        if all(isinstance(v, int) and not isinstance(v, bool) for v in value):
            return bool(value)
        return any(_looks_like_an_attempt(v) for v in value)
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text or canon.namespace_for(text) is not None:
        return False
    return bool(_COORDINATE_TOKEN.search(text) or _COORDINATE_ONLY.fullmatch(text))


def _first_coordinate_text(node: dict, base: str) -> str:
    for path, value in _coordinate_claims(node, base):
        if _reads_as_span(value):
            return f"{path.rsplit('.', 1)[-1]}: {value!r}"
    for _, text in _strings(node, base):
        spans = find_spans(text)
        if spans:
            return spans[0].render()
    return "<a coordinate>"


def _prefix_of(node: dict) -> str:
    cid = node.get(CID_KEY)
    if isinstance(cid, str):
        namespace = canon.namespace_for(cid)
        if namespace is not None:
            return namespace.prefix
    return ""


# --------------------------------------------------------------------------- #
# Tags
# --------------------------------------------------------------------------- #

TAGS_UNKNOWN_NAMESPACE = "tags_unknown_namespace"
TAGS_ILLEGAL_VALUE = "tags_illegal_value"
TAGS_NOT_AN_OBJECT = "tags_not_an_object"
TAGS_PAIR_IN_KEY = "tags_pair_in_key"
TAGS_PROVENANCE_REEMITTED = "tags_provenance_reemitted"
TAGS_PROVENANCE_CONTRADICTS = "tags_provenance_contradicts"

# Transcribed from the comment beside `TAG_VOCABULARY` in `canon.py`: "open-valued:
# grain/, lane/, authored_by/, locked/". It is the one fact in this module that is
# copied rather than derived, because canon states it in a comment and exports no
# constant for it — and a tag namespace missing from both lists would otherwise be
# reported as invented when the canon allows it.
_OPEN_TAG_NAMESPACES: tuple[str, ...] = ("grain", "lane", "authored_by", "locked")

# What `agents.runner._tags` stamps on every write before the agent's own tags go
# over the top. An agent re-emitting them is writing something it was never asked
# for; an agent CONTRADICTING them is claiming to be at a wave or doing a kind of
# work the roster does not give it. Four of the five are keys in TAG_VOCABULARY;
# `authored_by` is the open-valued one canon names only in a comment.
_PROVENANCE_TAGS: tuple[str, ...] = ("wave", "kind", "scope", "freedom", "authored_by")


def _runtime_value(spec: AgentSpec, key: str) -> str | None:
    """What the runtime would stamp for this tag, where it is a fact about the call.

    `scope` and `freedom` are facts about the RUN rather than about the agent, so
    there is no expected value to compare against and none is invented — those
    two are only ever reported as re-emitted, never as contradicting.
    """
    return {"wave": spec.wave, "kind": spec.kind, "authored_by": spec.name}.get(key)


def check_tags(run: Run) -> list[Finding]:
    """Tag namespaces are in `TAG_VOCABULARY` with legal values, and the agent is
    not re-emitting the provenance tags the runtime writes itself.

    A tag records how a claim was reached, and nothing in this codebase may score,
    rank, threshold or drop on one — so a tag outside the vocabulary is not a bad
    tag, it is a tag no query can find.
    """
    tally = _Tally()
    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None or spec.emits == PATCHES:
            continue
        agent, wave = spec.name, spec.wave
        role = run.prompts.role(agent) if run.prompts is not None else ""

        for call in agent_run.calls:
            for index, node in _nodes(call):
                tags = node.get(TAGS_KEY)
                if tags is None:
                    continue
                if not isinstance(tags, dict):
                    tally.add(
                        agent=agent, check=TAGS_NOT_AN_OBJECT, wave=wave,
                        what=(
                            f"`{TAGS_KEY}` is a {type(tags).__name__} and the "
                            f"envelope asks for a {{namespace: value}} object"
                        ),
                        offending=type(tags).__name__,
                        where=_node_path(call, index, TAGS_KEY),
                        costs=(
                            "the value is serialised whole under whatever key it "
                            "lands on, so no tag namespace is indexable"
                        ),
                        prompt=_prompt_at(agent, SECTION_CANON),
                        fix_class=FIX_PROMPT_WORDING,
                        group="tags_shape",
                    )
                    continue

                for key, value in tags.items():
                    name = str(key)
                    pair = _pair_in_key(name)
                    if pair is not None:
                        # ONE finding per agent, not one per spelling. Three of
                        # four wave-1 agents wrote every tag this way, and read
                        # namespace by namespace it looked like fifty-six
                        # invented namespaces instead of what it is: one agent
                        # putting the pair in the key, in every tag it wrote.
                        # Fifty-six instructions for one edit is the pedantry
                        # that stops a record being read.
                        tally.add(
                            agent=agent, check=TAGS_PAIR_IN_KEY, wave=wave,
                            what=(
                                f"the tag is written `\"{name}\": {value!r}` — "
                                f"the namespace and the value are mashed into "
                                f"the KEY, and the envelope asks for "
                                f"`{{\"{pair[0]}\": \"{pair[1]}\"}}`"
                            ),
                            offending=name,
                            where=_node_path(call, index, f"{TAGS_KEY}.{name}"),
                            costs=(
                                "not one tag on the node is indexable: the "
                                "vocabulary is keyed by namespace, so every "
                                "query over `wave/`, `kind/`, `attested/` and "
                                "the rest misses this node entirely"
                            ),
                            prompt=_prompt_at(agent, SECTION_CANON),
                            fix_class=_tag_shape_class(run.prompts, agent),
                            group="pair_in_key",
                        )
                        continue
                    if name in canon.TAG_VOCABULARY:
                        allowed = canon.TAG_VOCABULARY[name]
                        if isinstance(value, str) and value and value not in allowed:
                            tally.add(
                                agent=agent, check=TAGS_ILLEGAL_VALUE, wave=wave,
                                what=(
                                    f"`{name}/{value}` is not one of "
                                    f"{', '.join(allowed)}"
                                ),
                                offending=f"{name}/{value}",
                                where=_node_path(call, index, f"{TAGS_KEY}.{name}"),
                                costs=(
                                    f"`{name}` is a closed vocabulary, so a value "
                                    f"outside it is a tag every query over that "
                                    f"namespace silently misses"
                                ),
                                prompt=_prompt_at(agent, SECTION_CANON),
                                fix_class=FIX_PROMPT_WORDING,
                                group=f"value:{name}",
                            )
                    elif name not in _OPEN_TAG_NAMESPACES:
                        # A namespace the role prompt names and the vocabulary does
                        # not is the contract saying two things, which is exactly
                        # what `schema_gap` is for. One the prompt never mentioned
                        # is the agent inventing one, which is an edit.
                        declared = bool(role) and f"{name}/" in role
                        tally.add(
                            agent=agent, check=TAGS_UNKNOWN_NAMESPACE, wave=wave,
                            what=(
                                f"`{name}/` is not a namespace in "
                                f"`canon.TAG_VOCABULARY` and is not one of the "
                                f"open-valued ones"
                                + (
                                    ", though this agent's role prompt names it"
                                    if declared else ""
                                )
                            ),
                            offending=f"{name}/{value}",
                            where=_node_path(call, index, f"{TAGS_KEY}.{name}"),
                            costs=(
                                "the tag is stored and no query knows to ask for "
                                "it, so whatever it records is unfindable"
                            ),
                            prompt=(
                                "storyatom/canon.py — `TAG_VOCABULARY`"
                                if declared
                                else _prompt_at(agent, SECTION_CANON)
                            ),
                            fix_class=FIX_SCHEMA_GAP if declared
                            else FIX_PROMPT_WORDING,
                            group=f"unknown:{name}",
                        )

                    if name not in _PROVENANCE_TAGS:
                        continue
                    expected = _runtime_value(spec, name)
                    if expected is not None and value != expected:
                        tally.add(
                            agent=agent, check=TAGS_PROVENANCE_CONTRADICTS,
                            wave=wave,
                            what=(
                                f"the node tags itself `{name}/{value}` and the "
                                f"roster puts this agent at `{name}/{expected}`"
                            ),
                            offending=f"{name}/{value}",
                            where=_node_path(call, index, f"{TAGS_KEY}.{name}"),
                            costs=(
                                "the agent's own tags are applied OVER the "
                                "runtime's, so the graph holds the disagreement "
                                "and every query filtered on this namespace reads "
                                "the node as belonging somewhere it does not"
                            ),
                            prompt=_prompt_at(agent, SECTION_CANON),
                            fix_class=FIX_PROMPT_WORDING,
                            group=f"contradicts:{name}",
                        )
                    else:
                        # Grouped across ALL the provenance tags rather than one
                        # finding per tag namespace. Every worked example in the
                        # repo writes all four, so a per-tag finding would be four
                        # identical instructions per agent and the record would be
                        # a hundred lines of the same edit.
                        tally.add(
                            agent=agent, check=TAGS_PROVENANCE_REEMITTED,
                            wave=wave,
                            what=(
                                "the node re-emits the provenance tags the runtime "
                                "stamps on every write for itself — they are facts "
                                "about the call, not readings of the source"
                            ),
                            offending=f"{name}/",
                            where=_node_path(call, index, f"{TAGS_KEY}.{name}"),
                            costs=(
                                "output tokens spent on a value the runtime "
                                "already holds, and a second place for it to be "
                                "wrong from"
                            ),
                            prompt=(
                                f"{_example_ref(agent)} — the worked example "
                                f"writes these on its own nodes, so the shape is "
                                f"being taught rather than merely allowed"
                                if _example_reemits(run.prompts, agent, name)
                                else _prompt_at(agent, SECTION_CANON)
                            ),
                            fix_class=FIX_MISSING_EXAMPLE
                            if _example_reemits(run.prompts, agent, name)
                            else FIX_PROMPT_WORDING,
                            group="reemitted",
                        )
    return tally.findings()


def _pair_in_key(name: str) -> tuple[str, str] | None:
    """`"wave/1": true` — the namespace and its value written as one key.

    Recognised by asking canon, never by matching a list of spellings: the part
    before the first `/` has to be a namespace canon already knows, either in
    `TAG_VOCABULARY` or one of the open-valued ones. `"wave/1"` is that; a key
    called `"notes/scratch"` is not, and stays an invented namespace rather than
    being quietly re-read as a well-formed tag with a value.

    Returns `(namespace, value)` as the tag should have been written.
    """
    if "/" not in name:
        return None
    head, _, tail = name.partition("/")
    if head in canon.TAG_VOCABULARY or head in _OPEN_TAG_NAMESPACES:
        return (head, tail)
    return None


def _tag_shape_class(prompts: Prompts | None, agent: str) -> str:
    """Does the worked example show `tags` as `{namespace: value}` at all?

    Shown and still written the other way is a wording problem in the prompt.
    Never shown is a gap in the example, and a sentence in the prompt will not
    out-argue the last document the model reads before the ask.
    """
    if prompts is None:
        return FIX_PROMPT_WORDING
    document = prompts.example(agent)
    if not isinstance(document, dict):
        return FIX_MISSING_EXAMPLE
    rows = document.get(NODES_KEY)
    if not isinstance(rows, list):
        return FIX_MISSING_EXAMPLE
    shown = any(
        isinstance(row, dict)
        and isinstance(row.get(TAGS_KEY), dict)
        and any(_pair_in_key(str(k)) is None for k in row[TAGS_KEY])
        for row in rows
    )
    return FIX_PROMPT_WORDING if shown else FIX_MISSING_EXAMPLE


def _example_reemits(prompts: Prompts | None, agent: str, name: str) -> bool:
    """Does the agent's worked example write this provenance tag on a node?

    If it does, the agent is copying the shape it was shown and no wording in the
    role prompt will out-argue the last document the model reads before the ask.
    """
    if prompts is None:
        return False
    document = prompts.example(agent)
    if not isinstance(document, dict):
        return False
    rows = document.get(NODES_KEY)
    if not isinstance(rows, list):
        return False
    return any(
        isinstance(row, dict)
        and isinstance(row.get(TAGS_KEY), dict)
        and name in row[TAGS_KEY]
        for row in rows
    )


# --------------------------------------------------------------------------- #
# Wave 7
# --------------------------------------------------------------------------- #

PATCH_MISSING_KEY = "patch_missing_key"
PATCH_FOREIGN_FIELD = "patch_foreign_field"
PATCH_WRONG_NAMESPACE = "patch_wrong_namespace"
PATCH_TARGET_MISSING = "patch_target_missing"


def check_patches(run: Run) -> list[Finding]:
    """Wave 7: patches target existing `frame_` nodes, and each lens writes only
    its own field.

    Four lenses pass over the same nodes in parallel with no merge step, and the
    ONLY thing making that safe is that `position`, `light`/`weather`, `sound` and
    `state` are disjoint. A lens writing a sibling's field is overwriting
    something it cannot see.

    The target namespace matters for a different reason. Context Assembly §1
    carries waves 1 through 5 in segments 3..6 and carries `frame_` nowhere, so a
    patch onto a frame changes nothing any call is assembled from — and a patch
    onto anything else rewrites a registry every sibling chunk still in flight is
    about to hash. The live wave-7 run stopped on exactly that, a lens patching
    `scene_0001` because nothing had handed it a frame.
    """
    tally = _Tally()
    resolvable = run.resolvable()
    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None or spec.emits != PATCHES:
            continue
        agent, wave = spec.name, spec.wave
        owned = spec.patch_fields

        for call in agent_run.calls:
            for index, patch in _patches(call):
                cid = patch.get(CID_KEY)
                name = patch.get("field")
                missing = [
                    key
                    for key, ok in (
                        (CID_KEY, isinstance(cid, str) and bool(cid)),
                        ("field", isinstance(name, str) and bool(name)),
                        ("value", "value" in patch),
                    )
                    if not ok
                ]
                if missing:
                    tally.add(
                        agent=agent, check=PATCH_MISSING_KEY, wave=wave,
                        what=(
                            f"the patch is missing {', '.join(missing)}; it "
                            f"carries {sorted(patch)}"
                        ),
                        offending=", ".join(missing),
                        where=_patch_path(call, index),
                        costs=(
                            "nothing is patched and the field it aimed at still "
                            "holds whatever it held before — an absent value is "
                            "not an empty one"
                        ),
                        prompt=_prompt_at(agent, SECTION_EMIT),
                        fix_class=FIX_PROMPT_WORDING,
                        group=f"missing:{','.join(missing)}",
                    )
                    continue

                if owned and name not in owned:
                    inside = isinstance(patch.get("value"), dict) and name in patch["value"]
                    tally.add(
                        agent=agent, check=PATCH_FOREIGN_FIELD, wave=wave,
                        what=(
                            f"the patch writes `{name}` and this lens owns "
                            f"{', '.join(owned)}"
                            + (
                                f" — `{name}` is a key INSIDE `value`, not the "
                                f"name of the field on the node"
                                if inside else ""
                            )
                        ),
                        offending=name,
                        where=_patch_path(call, index, "field"),
                        costs=(
                            "the write is refused; had it landed it would have "
                            "overwritten a sibling lens running over these same "
                            "nodes right now, which disjoint fields are the only "
                            "reason four parallel passes need no merge step"
                        ),
                        prompt=_prompt_at(agent, SECTION_EMIT),
                        fix_class=FIX_PROMPT_WORDING,
                        group=f"field:{name}",
                    )
                    continue

                # Frame/panel ownership is a wave-7 fact. Presence patches
                # `xtr_`/`crd_`, the video layers patch `video_` leaves; applying
                # this rule to them is a check that fires on every correct
                # answer and then cannot catch a real drift.
                if (
                    spec.wave == PATCH_WAVE
                    and PATCH_TARGETS
                    and not cid.startswith(PATCH_TARGETS)
                ):
                    tally.add(
                        agent=agent, check=PATCH_WRONG_NAMESPACE, wave=wave,
                        what=(
                            f"the patch targets `{cid}`, and a wave-7 lens patches "
                            f"{', '.join(PATCH_TARGETS)} nodes only"
                        ),
                        offending=cid,
                        where=_patch_path(call, index, CID_KEY),
                        costs=(
                            "everything above the frames is read into the shared "
                            "prefix every sibling chunk is assembled from, so a "
                            "write there moves segments 1..8 under calls already "
                            "in flight and stops the run"
                        ),
                        prompt=_prompt_at(agent, SECTION_EMIT),
                        fix_class=FIX_PROMPT_WORDING,
                        group="wrong_namespace",
                    )
                    continue

                if resolvable and cid not in resolvable:
                    tally.add(
                        agent=agent, check=PATCH_TARGET_MISSING, wave=wave,
                        what=(
                            f"the patch targets `{cid}` and no node in this run "
                            f"declares it"
                        ),
                        offending=cid,
                        where=_patch_path(call, index, CID_KEY),
                        costs=(
                            "the patch is reported and not created — the lens's "
                            "whole reading of that frame is lost, and the frame "
                            "ships with the field wave 6 left on it"
                        ),
                        prompt=_prompt_at(agent, SECTION_READING),
                        fix_class=FIX_PROMPT_WORDING,
                        group="target_missing",
                    )
    return tally.findings()


# --------------------------------------------------------------------------- #
# Coverage
# --------------------------------------------------------------------------- #

COVERAGE_UNCLAIMED_ROWS = "coverage_unclaimed_rows"
COVERAGE_UNREFERENCED = "coverage_unreferenced"


def check_coverage(run: Run) -> list[Finding]:
    """Per wave: source rows no extent-emitting node claimed, and declared ids
    nothing downstream ever referenced.

    Only extents can claim source — `query.EXTENT_PREFIXES` is the same list
    `unclaimed_rows` and the working set read — so a theme resting on r0412 does
    not make r0412 covered.

    The second half is gated on the namespace being **load-bearing for an agent
    that actually ran**, which is read straight off the roster. A namespace
    nothing downstream was ever going to reference is not under-referenced, and
    reporting it would be the noise that stops the record being read.
    """
    return _unclaimed_rows(run) + _unreferenced(run)


def _unclaimed_rows(run: Run) -> list[Finding]:
    if run.total_rows <= 0:
        # Nought is not "no rows", it is "nobody told us", and a coverage report
        # against an unknown denominator is a number that reads as a fact.
        return []
    local = _Tally()
    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None:
            continue
        extents = [p for p in spec.namespaces if p in EXTENT_PREFIXES]
        if not extents:
            continue

        claimed = bytearray(run.total_rows + 1)
        nodes = 0
        first_site: tuple[Call, int] | None = None
        for call in agent_run.calls:
            for index, node in _nodes(call):
                nodes += 1
                if first_site is None:
                    first_site = (call, index)
                base = f"{NODES_KEY}[{index}]"
                for _, value in _coordinate_claims(node, base):
                    if (
                        isinstance(value, (list, tuple))
                        and len(value) == 2
                        and all(isinstance(v, int) and not isinstance(v, bool)
                                for v in value)
                    ):
                        _claim(claimed, int(value[0]), int(value[1]))
                for _, text in _strings(node, base):
                    for span in find_spans(text):
                        _claim(claimed, span.r_from, span.r_to)
        if not nodes or first_site is None:
            continue

        gaps = _gaps(claimed, run.total_rows)
        if not gaps:
            continue
        missing = sum(hi - lo + 1 for lo, hi in gaps)
        sample = ", ".join(f"r{lo:04d}-r{hi:04d}" for lo, hi in gaps[:_SAMPLE_LIMIT])
        call, index = first_site
        local.add(
            agent=spec.name, check=COVERAGE_UNCLAIMED_ROWS, wave=spec.wave,
            what=(
                f"{missing} of {run.total_rows} source rows are inside no "
                f"{', '.join(extents)} extent, across {len(gaps)} stretches"
            ),
            offending=sample + (f" (+{len(gaps) - _SAMPLE_LIMIT} more)"
                                if len(gaps) > _SAMPLE_LIMIT else ""),
            where=_node_path(call, index),
            count=missing,
            costs=(
                "an unclaimed range is a stretch of story nobody indexed, and a "
                "short index looks exactly like a finished one to every wave "
                "after it"
            ),
            prompt=_prompt_at(spec.name, SECTION_JOB),
            fix_class=FIX_PROMPT_WORDING,
            group="unclaimed",
        )
    return local.findings()


def _claim(claimed: bytearray, a: int, b: int) -> None:
    """Mark the rows between the endpoints, in either order.

    A range written backwards still claims the rows between its endpoints, and
    reading it that way is not the same as rewriting the span — which stays
    exactly as the agent wrote it.
    """
    lo, hi = sorted((a, b))
    lo = max(1, lo)
    hi = min(len(claimed) - 1, hi)
    for row in range(lo, hi + 1):
        claimed[row] = 1


def _gaps(claimed: bytearray, total: int) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    start: int | None = None
    for row in range(1, total + 1):
        if not claimed[row]:
            if start is None:
                start = row
        elif start is not None:
            out.append((start, row - 1))
            start = None
    if start is not None:
        out.append((start, total))
    return out


def _unreferenced(run: Run) -> list[Finding]:
    tally = _Tally()
    present = run.by_name()
    if not present:
        return []

    # Which prefixes anything downstream that RAN actually names as load-bearing.
    # Read off the roster: `load_bearing` is the column the working set joins on,
    # so a prefix nobody names is a prefix nobody was ever going to point at.
    wanted_by: dict[str, list[str]] = {}
    for name, agent_run in present.items():
        spec = agent_run.spec
        if spec is None:
            continue
        for prefix in spec.load_bearing:
            wanted_by.setdefault(prefix, []).append(name)

    # Every id anything else in this run pointed at, however it wrote it.
    #
    # A node's own `cid` is a declaration and is excluded; a PATCH's `cid` is a
    # reference — it names a frame somebody else declared — so it is not. Getting
    # that backwards would report every frame wave 7 patched as unreferenced,
    # which is the one namespace wave 7 exists to point at.
    referenced: dict[str, set[str]] = {}
    for agent_run in run.agents:
        for call in agent_run.calls:
            for index, node in _nodes(call):
                own = node.get(CID_KEY)
                for _, text in _strings(node, f"{NODES_KEY}[{index}]"):
                    for _, _, cid in canon.find_cids(text):
                        if cid != own:
                            referenced.setdefault(cid, set()).add(agent_run.agent)
            for index, patch in _patches(call):
                for _, text in _strings(patch, f"{PATCHES_KEY}[{index}]"):
                    for _, _, cid in canon.find_cids(text):
                        referenced.setdefault(cid, set()).add(agent_run.agent)

    for agent_run in run.agents:
        spec = agent_run.spec
        if spec is None or spec.emits == PATCHES:
            continue
        here = WAVE_ORDER.index(spec.wave) if spec.wave in WAVE_ORDER else -1

        by_prefix: dict[str, list[tuple[Call, int, str]]] = {}
        for call in agent_run.calls:
            for index, node in _nodes(call):
                cid = node.get(CID_KEY)
                if not isinstance(cid, str) or not cid.strip():
                    continue
                namespace = canon.namespace_for(cid.strip())
                prefix = namespace.prefix if namespace else "?"
                by_prefix.setdefault(prefix, []).append((call, index, cid.strip()))

        for prefix, declared in by_prefix.items():
            readers = [
                name
                for name in wanted_by.get(prefix, ())
                if name != spec.name
                and (present[name].spec is not None)
                and present[name].spec.wave in WAVE_ORDER
                and WAVE_ORDER.index(present[name].spec.wave) > here
            ]
            if not readers:
                continue
            orphans = [
                (call, index, cid)
                for call, index, cid in declared
                if not (referenced.get(cid, set()) - {spec.name})
            ]
            if not orphans:
                continue
            call, index, _ = orphans[0]
            tally.add(
                agent=spec.name, check=COVERAGE_UNREFERENCED, wave=spec.wave,
                what=(
                    f"{len(orphans)} of {len(declared)} `{prefix}` ids are named "
                    f"by nothing downstream, and {', '.join(sorted(readers)[:3])} "
                    f"{'reads' if len(readers) == 1 else 'read'} this namespace as "
                    f"load-bearing"
                ),
                offending=", ".join(cid for _, _, cid in orphans[:_SAMPLE_LIMIT]),
                where=_node_path(call, index, CID_KEY),
                count=len(orphans),
                costs=(
                    "the nodes are in the graph and nothing joins to them, so the "
                    "work is paid for and reaches the finished piece nowhere"
                ),
                prompt=_prompt_at(sorted(readers)[0], SECTION_READING),
                fix_class=FIX_PROMPT_WORDING,
                group=f"unreferenced:{prefix}",
            )
    return tally.findings()


# --------------------------------------------------------------------------- #
# Speech placement — wave 3
# --------------------------------------------------------------------------- #

SPEECH_TAG_UNPLACED = "speech_tag_unplaced"
SPEECH_TAG_DUPLICATED = "speech_tag_duplicated"
SPEECH_TAGS_SHARE_HAPPENING = "speech_tags_share_happening"
SPEECH_BARE_DLG = "speech_bare_dlg"


def check_speech_placement(run: Run) -> list[Finding]:
    """Every `spk_` the store holds sits on exactly one `chr_`, alone, as a `spk_`.

    The chrono contract says it and the ask repeats it, and the live cost of
    nobody reading it back was a short film whose one quoted line was never
    spoken: Chrono put the parent `dlg_` on a happening no scene cited, and
    every layer downstream faithfully carried nothing. A speech tag that is
    placed nowhere, placed twice, or placed beside a second tag is a line the
    package cannot time, and `problems.json` said `[]`.

    **Silent without a store.** `run.known` is where the `spk_` registry comes
    from; with no store there is nothing to reconcile against, and a check that
    reported every tag missing would be reporting its own blindness.
    """
    tally = _Tally()
    expected = sorted(cid for cid in run.known if cid.startswith("spk_"))
    if not expected:
        return []
    chrono = [a for a in run.agents if a.agent == "chrono_agent"]
    if not chrono:
        return []
    placed: dict[str, list[str]] = {}
    for agent_run in chrono:
        wave = agent_run.spec.wave if agent_run.spec else "3"
        for call in agent_run.calls:
            for index, node in _nodes(call):
                cid = node.get(CID_KEY)
                label = cid if isinstance(cid, str) and cid else f"{NODES_KEY}[{index}]"
                dialogue = node.get("dialogue")
                if not isinstance(dialogue, list):
                    continue
                tags = [t for t in dialogue if isinstance(t, str) and t.strip()]
                for tag in tags:
                    if tag.startswith("dlg_"):
                        tally.add(
                            agent="chrono_agent", check=SPEECH_BARE_DLG, wave=wave,
                            what=(
                                f"`{label}` holds the parent `{tag}` on dialogue[]; a "
                                "happening holds spk_ speech tags, never the dlg_"
                            ),
                            offending=tag,
                            where=f"{call.path} · {NODES_KEY}[{index}].dialogue",
                            costs=(
                                "no clip, panel or acting ledger resolves a dlg_ on a "
                                "happening: the line is recorded as extracted and is "
                                "never spoken"
                            ),
                            prompt=_prompt_at("chrono_agent", SECTION_EMIT),
                            fix_class=FIX_PROMPT_WORDING,
                        )
                speech = [t for t in tags if t.startswith("spk_")]
                if len(speech) > 1:
                    tally.add(
                        agent="chrono_agent", check=SPEECH_TAGS_SHARE_HAPPENING, wave=wave,
                        what=f"`{label}` holds {len(speech)} speech tags; each spk_ is its own happening",
                        offending=", ".join(speech),
                        where=f"{call.path} · {NODES_KEY}[{index}].dialogue",
                        costs=(
                            "two bounded speech units share one temporal slot, so acting "
                            "timing and clip duration cannot separate them"
                        ),
                        prompt=_prompt_at("chrono_agent", SECTION_EMIT),
                        fix_class=FIX_PROMPT_WORDING,
                        group="shared",
                    )
                for tag in speech:
                    placed.setdefault(tag, []).append(f"{call.path} · {NODES_KEY}[{index}]")
    wave = chrono[0].spec.wave if chrono[0].spec else "3"
    for tag in expected:
        holders = placed.get(tag, [])
        if not holders:
            tally.add(
                agent="chrono_agent", check=SPEECH_TAG_UNPLACED, wave=wave,
                what=f"`{tag}` is in the speech-tag registry and on no happening's dialogue[]",
                offending=tag,
                where=chrono[0].calls[0].path if chrono[0].calls else "(no chrono artifact)",
                costs="the line exists in the store and is never spoken in the finished piece",
                prompt=_prompt_at("chrono_agent", SECTION_EMIT),
                fix_class=FIX_PROMPT_WORDING,
                group="unplaced",
            )
        elif len(holders) > 1:
            tally.add(
                agent="chrono_agent", check=SPEECH_TAG_DUPLICATED, wave=wave,
                what=f"`{tag}` is placed on {len(holders)} happenings; it must occur exactly once",
                offending=tag,
                where="; ".join(holders),
                costs="the acting ledger sees the line twice and refuses both placements",
                prompt=_prompt_at("chrono_agent", SECTION_EMIT),
                fix_class=FIX_PROMPT_WORDING,
                group="duplicated",
            )
    return tally.findings()


# --------------------------------------------------------------------------- #
# Everything, in one pass
# --------------------------------------------------------------------------- #

CHECKS: tuple[Any, ...] = (
    check_envelope,
    check_identity,
    check_instance_collision,
    check_pointers,
    check_coordinates,
    check_tags,
    check_patches,
    check_coverage,
    check_speech_placement,
)


def run_checks(
    run: Run, *, only: Iterable[Any] | None = None
) -> list[Finding]:
    """Every check, in wave order, ready to be read top to bottom.

    Ordered by wave rather than by severity, because the loop this record serves
    is *edit a role prompt, run again, compare*, and the earliest wave with a
    finding is the one whose output every later wave was composed on top of.
    Sorting by how bad a thing looks would put a wave-7 patch above the wave-2
    namespace it was patching around.

    Nothing here raises. A diagnostic that can itself fail is the defect it was
    written to find.
    """
    findings: list[Finding] = []
    for check in (CHECKS if only is None else tuple(only)):
        findings.extend(check(run))

    def key(finding: Finding) -> tuple[int, str, str]:
        wave = (
            WAVE_ORDER.index(finding.wave)
            if finding.wave in WAVE_ORDER
            else len(WAVE_ORDER)
        )
        return (wave, finding.agent, finding.check)

    return sorted(findings, key=key)
