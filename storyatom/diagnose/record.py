"""The findings store: what an agent wrote, kept where it outlives the terminal.

`checks` computes the deviations. This module is what makes them worth computing:
it walks a finished sandbox, runs the checks over what is actually on disk, marks
each finding FIRST CAUSE or CONSEQUENCE, and writes the result to a file that is
never overwritten. Ninety-one findings were computed and lost this week when the
run that produced them crashed, and console output that dies with the terminal is
the same as no output at all.

**Storing the results is the product.** Four entry points, and the fourth is the
reason for the other three:

    observe(sandbox) -> Record       run the checks over a completed run
    save(record, path)               persist it, never over something older
    history(project) -> [Record]     every observation ever taken of this project
    compare(before, after) -> Delta  what an edit to a role prompt actually did

**Compare is the tuning loop.** The loop this layer serves is *run → read the
record → edit a role prompt → run again → compare*, and `compare` answers the
only question that matters at the end of it: did it help? Findings gone, findings
new, findings unchanged, counts moved — `instance_collision 142 → 0` is the
headline this tool exists to print. Where the prompt set moved between the two,
the delta names the agents whose prompts changed, so an improvement can be
attributed rather than assumed. Two observations taken across an unacknowledged
prompt edit are not like for like, and a comparison that pretended otherwise
would be a measurement that quietly lies.

**Every observation records what it was observing.** The run id, the scope, the
freedom tier, the commit of the code doing the observing, and a hash of the
prompt set — overall and per agent. Without the last one a comparison cannot tell
a better prompt from a different one.

**It is not a gate.** Nothing here raises on a finding, returns a status, or
reports a verdict. It observes, it records, and it hands a person something to
read. It writes under `diagnose/` and nowhere else: never the store, never the
artifacts, never the prompts. The store is opened to read the ids an earlier run
already left there and closed again; the graph is not touched.

**First cause versus consequence is what makes this diagnostic.** A record that
lists a wave-2 fault and the wave-6 fault it caused as peers wastes the reader,
who then fixes the symptom. The link is DERIVED and not guessed: `canon` names
the sole minting agent of every namespace and the wave it mints at, so a finding
naming `state_0031` names `states_agent` at wave 3.5, and if `states_agent`
already has a finding of its own then this one is downstream of it. If it does
not, this one is where the trouble starts. Nothing here reads a sentence and
forms an opinion about it; see `checks` for the governing rule.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storyatom import canon
from storyatom.agents.roles import CID_KEY
from storyatom.diagnose.checks import (
    AgentRun,
    Call,
    Finding,
    Prompts,
    Run,
    default_prompts,
    run_checks,
)
from storyatom.sandbox import paths as P
from storyatom.sandbox.artifacts import walk_agent_dirs
from storyatom.waves.spec import AGENTS, WAVE_ORDER

__all__ = [
    "CAUSE_CONSEQUENCE",
    "CAUSE_FIRST",
    "DIAGNOSE_DIR",
    "FORMAT",
    "LATEST",
    "Change",
    "Delta",
    "Observed",
    "Record",
    "Recorded",
    "Seen",
    "compare",
    "finding_key",
    "history",
    "latest",
    "load",
    "observe",
    "prompt_hashes",
    "save",
]


#: The document's own name and version, written into every file. A record that
#: outlives the code that wrote it has to say which shape it is in, or the reader
#: three versions later is guessing.
FORMAT = "storyatom.diagnose/v1"

#: `sandboxes/<project>/diagnose/` — the one directory this module writes under.
DIAGNOSE_DIR = "diagnose"

#: The rolled-up copy of the newest observation, for the common read. It is a
#: full copy rather than a pointer: a symlink or an index is one more thing that
#: can be stale, and the whole point of this layer is that what it wrote down
#: stays true.
LATEST = "latest.json"

CAUSE_FIRST = "first_cause"
CAUSE_CONSEQUENCE = "consequence"


# --------------------------------------------------------------------------- #
# Identifying a finding across two runs
# --------------------------------------------------------------------------- #

# Numbers are what a fix moves, so they cannot be part of what identifies the
# thing being fixed. `what` reads "142 of 212 `frame_` ids collide" before the
# edit and "3 of 212" after, and a key that included the digits would report one
# finding gone and one finding new where a reader needs to see one number fall.
_DIGITS = re.compile(r"\d+")

# `checks` aggregates one finding per (agent, check, class of offender) and the
# class does not survive onto the `Finding` — but the sentence it produced does,
# and the sentence names the class: `unreferenced:evt_` says "`evt_` ids" and
# `unreferenced:chr_` says "`chr_` ids". Normalising the numbers out of it is
# what turns the sentence back into the group key it came from.
def finding_key(finding: Finding) -> str:
    """A name for this finding that survives its count changing.

    Readable on purpose — it is written into `because` on every consequence and
    into every row of a `Delta`, and a key a person cannot read is a key they
    cannot follow back to the finding it names.
    """
    shape = _DIGITS.sub("#", finding.what).strip()
    digest = hashlib.sha1(shape.encode("utf-8")).hexdigest()[:8]
    return f"{finding.agent}/{finding.check}/{finding.fix_class}#{digest}"


# --------------------------------------------------------------------------- #
# What was observed
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Observed:
    """What this observation was looking at, recorded beside what it found.

    Findings without this are unattributable. `prompt_hash` in particular is what
    makes tuning measurable: two observations either were or were not made
    against the same instructions, and only the record can say which.
    """

    project: str = ""
    run: str = ""
    scope: str = ""
    freedom: str = ""
    waves: tuple[str, ...] = ()
    # The commit of the code that took the observation, not of the code that took
    # the run — those can differ, and only the first is knowable here. Read out of
    # `.git` by hand rather than by shelling out, so an observation still records
    # it where git is not installed.
    commit: str = ""
    sandbox: str = ""
    prompts_root: str = ""
    prompt_hash: str = ""
    role_hashes: dict[str, str] = field(default_factory=dict)
    example_hashes: dict[str, str] = field(default_factory=dict)
    total_rows: int = 0
    known_ids: int = 0
    # Why a source could not be read, in a sentence, or "" where it was. A check
    # that stays silent for want of input and a check that stays silent because
    # there was nothing to report look identical from the outside, and this is
    # the difference written down.
    store_note: str = ""
    grid_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        document = asdict(self)
        document["waves"] = list(self.waves)
        return document

    @classmethod
    def from_dict(cls, document: dict[str, Any]) -> "Observed":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        data = {k: v for k, v in document.items() if k in known}
        data["waves"] = tuple(data.get("waves") or ())
        data["role_hashes"] = dict(data.get("role_hashes") or {})
        data["example_hashes"] = dict(data.get("example_hashes") or {})
        return cls(**data)


@dataclass(frozen=True)
class Seen:
    """One agent's artifacts, counted. Description, never judgement.

    This is the 212-and-70 line. `emitted` is how many rows the agent's own bytes
    carried; `accepted` is how many ids the runner recorded writing. The gap is
    not a finding — the checks say *why* rows were rejected and this only says
    how many — but a record that did not carry it would leave the single most
    quotable number about a run computable only by hand.
    """

    agent: str
    wave: str = ""
    #: The medium these artifacts were made for, "" where the run declared none.
    #: One agent appears once per scope it ran under, because that is how many
    #: sets of artifacts it left.
    scope: str = ""
    calls: int = 0
    parsed: int = 0
    unparsed: int = 0
    truncated: int = 0
    emitted: int = 0
    accepted: int = 0
    problems: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, document: dict[str, Any]) -> "Seen":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in document.items() if k in known})


@dataclass(frozen=True)
class Recorded:
    """A finding, plus where it sits in the causal order of the run."""

    finding: Finding
    cause: str = CAUSE_FIRST
    #: Keys of the earlier findings that account for this one. Empty on a first
    #: cause, which is the definition rather than a coincidence.
    because: tuple[str, ...] = ()
    #: The namespaces this finding named that somebody upstream owns. Kept so a
    #: reader can see WHY the link was drawn and disagree with it if it is wrong.
    upstream: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return finding_key(self.finding)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "cause": self.cause,
            "because": list(self.because),
            "upstream": list(self.upstream),
            **asdict(self.finding),
        }

    @classmethod
    def from_dict(cls, document: dict[str, Any]) -> "Recorded":
        known = {f.name for f in Finding.__dataclass_fields__.values()}
        finding = Finding(**{k: v for k, v in document.items() if k in known})
        return cls(
            finding=finding,
            cause=document.get("cause", CAUSE_FIRST),
            because=tuple(document.get("because") or ()),
            upstream=tuple(document.get("upstream") or ()),
        )


@dataclass(frozen=True)
class Record:
    """One observation of one run, entire and self-contained.

    Self-contained on purpose. Everything a reader needs to act on a finding —
    what happened, where the file is, which prompt to open, which prompt set was
    in force when it happened — is in this one document, so it stays readable
    after the sandbox is deleted and after the prompts have moved on.
    """

    observed: Observed = field(default_factory=Observed)
    findings: tuple[Recorded, ...] = ()
    seen: tuple[Seen, ...] = ()
    observed_at: str = ""
    notes: tuple[str, ...] = ()
    format: str = FORMAT

    # ---- reading it -------------------------------------------------------

    def first_causes(self) -> tuple[Recorded, ...]:
        return tuple(r for r in self.findings if r.cause == CAUSE_FIRST)

    def consequences(self) -> tuple[Recorded, ...]:
        return tuple(r for r in self.findings if r.cause == CAUSE_CONSEQUENCE)

    def by_key(self) -> dict[str, Recorded]:
        return {r.key: r for r in self.findings}

    def counts(self, attribute: str) -> dict[str, dict[str, int]]:
        """`{value: {findings, instances}}` rolled up on one field of the finding.

        Two numbers rather than one because they answer different questions: how
        many separate things to fix, and how big the damage was. A run with one
        finding at a count of two hundred and a run with two hundred findings are
        not the same run, and a single total cannot tell them apart.
        """
        out: dict[str, dict[str, int]] = {}
        for row in self.findings:
            value = str(getattr(row.finding, attribute))
            bucket = out.setdefault(value, {"findings": 0, "instances": 0})
            bucket["findings"] += 1
            bucket["instances"] += row.finding.count
        return out

    def totals(self) -> dict[str, int]:
        return {
            "findings": len(self.findings),
            "instances": sum(r.finding.count for r in self.findings),
            "first_cause": len(self.first_causes()),
            "consequence": len(self.consequences()),
            "agents": len(self.seen),
            "calls": sum(s.calls for s in self.seen),
            "emitted": sum(s.emitted for s in self.seen),
            "accepted": sum(s.accepted for s in self.seen),
        }

    def lines(self) -> list[str]:
        """The record as a page. The JSON is the product; this is the read.

        First causes first and consequences after, because the order a person
        reads them in is the order they should fix them in.
        """
        head = self.observed
        out = [
            f"{head.project} · run {head.run or '?'} · {head.scope or '?'} · "
            f"freedom {head.freedom or '?'}",
            f"observed {self.observed_at} · commit {head.commit[:12] or '?'} · "
            f"prompts {head.prompt_hash[:12] or '?'}",
            "",
        ]
        totals = self.totals()
        out.append(
            f"{totals['findings']} findings over {totals['instances']} instances — "
            f"{totals['first_cause']} first cause, {totals['consequence']} consequence"
        )
        out.append(
            f"{totals['calls']} calls · {totals['emitted']} rows emitted · "
            f"{totals['accepted']} ids accepted"
        )
        for note in self.notes:
            out.append(f"note   {note}")
        for label, rows in (
            ("FIRST CAUSE", self.first_causes()),
            ("CONSEQUENCE", self.consequences()),
        ):
            if not rows:
                continue
            out.extend(["", f"--- {label} " + "-" * 40])
            for row in rows:
                out.append("")
                out.append(f"wave {row.finding.wave} · {row.key}")
                out.append(row.finding.line())
                if row.because:
                    out.append(f"    after  {', '.join(row.because)}")
        return out

    # ---- persisting it ----------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "observed_at": self.observed_at,
            "observed": self.observed.to_dict(),
            "totals": self.totals(),
            "by_check": self.counts("check"),
            "by_agent": self.counts("agent"),
            "by_wave": self.counts("wave"),
            "by_fix_class": self.counts("fix_class"),
            "seen": [s.to_dict() for s in self.seen],
            "findings": [r.to_dict() for r in self.findings],
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, document: dict[str, Any]) -> "Record":
        """Rehydrate. The rolled-up counts are recomputed, never read back.

        Two answers to *how many collisions were there* is one answer too many,
        and the findings are the one that cannot go stale.
        """
        return cls(
            observed=Observed.from_dict(document.get("observed") or {}),
            findings=tuple(
                Recorded.from_dict(row) for row in document.get("findings") or ()
            ),
            seen=tuple(Seen.from_dict(row) for row in document.get("seen") or ()),
            observed_at=str(document.get("observed_at") or ""),
            notes=tuple(document.get("notes") or ()),
            format=str(document.get("format") or FORMAT),
        )


# --------------------------------------------------------------------------- #
# Reading a sandbox off disk
# --------------------------------------------------------------------------- #

_OUTPUT_SUFFIX = ".output.json"
_USAGE_SUFFIX = ".usage.json"

# `<target>.p<n>.output.json` in the runs on disk, `<target>.output.json` in the
# runner as it stands. The loader reads both rather than tracking which: an
# observation that could only read artifacts written by today's runner could not
# read the run that made the case for writing this module.
_PASS = re.compile(r"\.p(\d+)$")


def _call_of(path: Path, sandbox: Path) -> Call:
    """One `*.output.json`, parsed if it parses, kept verbatim either way.

    `Call.path` is stored relative to the sandbox, which is what every finding's
    `where` then quotes. The absolute path would be right on the machine that
    took the observation and wrong on the one reading it, and a record whose
    citations do not open is a record nobody checks.
    """
    slug = path.name[: -len(_OUTPUT_SUFFIX)]
    body = _PASS.sub("", slug)

    text, raw, parse_error = "", None, ""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        parse_error = f"unreadable: {exc}"
    else:
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            # Not a reason to skip the file. A response that did not parse is the
            # loudest thing an agent can do and `check_envelope` reports it; a
            # loader that dropped it here would drop the finding with it.
            parse_error = f"json: {exc}"

    usage = _read_json(path.with_name(slug + _USAGE_SUFFIX))
    finish, label = "", "" if body == "main" else body
    if isinstance(usage, dict):
        finish = str(usage.get("finish_reason") or "")
        if "target" in usage:
            # The runner's own word about which fan-out unit this call was, which
            # beats re-deriving it from a filename that had its unsafe characters
            # replaced on the way out.
            target = usage.get("target")
            label = str(target) if target else ""

    try:
        where = path.relative_to(sandbox).as_posix()
    except ValueError:
        where = path.name

    return Call(
        path=where,
        label=label,
        raw=raw,
        text=text,
        parse_error=parse_error,
        finish_reason=finish,
    )


def _sort_key(path: Path) -> tuple[str, int]:
    slug = path.name[: -len(_OUTPUT_SUFFIX)]
    number = _PASS.search(slug)
    return (_PASS.sub("", slug), int(number.group(1)) if number else 0)


def _agent_runs(sandbox: Path) -> tuple[tuple[AgentRun, ...], tuple[Seen, ...]]:
    """Every agent directory under `agents/`, walked in wave order.

    Wave order and not directory order, because a fault at wave 2 explains a
    fault at wave 6 and the reader wants them in that sequence before anything
    has even been attributed. A wave directory the roster does not know is read
    last rather than skipped: an artifact nobody can place is still an artifact.

    `walk_agent_dirs` owns the two layouts — the unscoped directory every run
    wrote before scopes reached the path and still writes when no medium was
    declared, and the per-scope directory a per-medium run writes at a wave the
    medium branches at. One agent that ran under four scopes is **four**
    `AgentRun`s here and not one merged one: the whole reason those directories
    exist is that the four are different work, and a record that concatenated
    their calls would report a comic's coverage over a feature's index.
    """
    runs: list[AgentRun] = []
    seen: list[Seen] = []
    for found in walk_agent_dirs(sandbox):
        outputs = sorted(found.outputs(), key=_sort_key)
        if not outputs:
            continue
        calls = tuple(_call_of(path, sandbox) for path in outputs)
        runs.append(AgentRun(agent=found.agent, scope=found.scope, calls=calls))
        seen.append(_seen_of(found.agent, found.wave, found.scope, found.path, calls))
    return tuple(runs), tuple(seen)


def _seen_of(
    agent: str, wave: str, scope: str, directory: Path, calls: tuple[Call, ...]
) -> Seen:
    emitted = 0
    for call in calls:
        if not call.parsed:
            continue
        for key in ("nodes", "patches"):
            rows = call.raw.get(key)
            if isinstance(rows, list):
                emitted += sum(1 for row in rows if isinstance(row, dict))

    accepted: set[str] = set()
    problems = 0
    for path in sorted(directory.glob("*" + _USAGE_SUFFIX)):
        usage = _read_json(path)
        if not isinstance(usage, dict):
            continue
        writes = usage.get("writes")
        if isinstance(writes, list):
            accepted.update(str(w) for w in writes)
        trouble = usage.get("problems")
        if isinstance(trouble, list):
            problems += len(trouble)

    spec = AGENTS.get(agent)
    return Seen(
        agent=agent,
        wave=spec.wave if spec is not None else wave,
        scope=scope,
        calls=len(calls),
        parsed=sum(1 for c in calls if c.parsed),
        unparsed=sum(1 for c in calls if not c.parsed),
        truncated=sum(1 for c in calls if c.truncated),
        emitted=emitted,
        accepted=len(accepted),
        problems=problems,
    )


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _total_rows(sandbox: Path) -> tuple[int, str]:
    """The normalized source's row count, or nought and the reason why not.

    Nought is not "no rows", it is "nobody told us" — `check_coverage` stays
    silent on it — so the reason is recorded beside it rather than lost.
    """
    path = sandbox / P.SOURCE_GRID_JSON
    if not path.is_file():
        return 0, "no source/grid.json: coverage is not reported"
    grid = _read_json(path)
    if not isinstance(grid, dict):
        return 0, "source/grid.json did not parse: coverage is not reported"
    count = grid.get("row_count")
    if not isinstance(count, int):
        rows = grid.get("rows")
        count = len(rows) if isinstance(rows, list) else 0
    return int(count), ""


def _known_ids(sandbox: Path) -> tuple[frozenset[str], str]:
    """Every handle the store holds, so a pointer at an earlier run's id resolves.

    Opened to read and closed again; nothing here writes to the graph. Guarded on
    the file already existing, because `Store` creates what it opens and a
    diagnostic that conjured an empty database beside a run it could not find
    would be reporting on its own handiwork.

    Every handle rather than every current cid: a node that has been renamed
    still answers to what it was called, and a pointer written before the rename
    is not dangling.
    """
    path = sandbox / P.STORE_DB
    if not path.is_file():
        return frozenset(), (
            "no store.db: pointers are only checked against what these "
            "artifacts declare"
        )
    try:
        from storyatom.store.db import Store

        store = Store(path, sandbox.name)
    except Exception as exc:  # noqa: BLE001 - a diagnostic never raises
        return frozenset(), f"store.db could not be opened: {exc}"
    try:
        found: set[str] = set()
        for node in store.nodes():
            found.update(node.handles)
        return frozenset(found), ""
    except Exception as exc:  # noqa: BLE001
        return frozenset(), f"store.db could not be read: {exc}"
    finally:
        # Windows keeps the file locked on an open handle, and a record layer
        # that left one behind would stop the sandbox it just read being moved.
        store.close()


def _status(sandbox: Path) -> dict[str, Any]:
    status = _read_json(sandbox / P.STATUS)
    return status if isinstance(status, dict) else {}


# --------------------------------------------------------------------------- #
# What the run was made with
# --------------------------------------------------------------------------- #

def _digest(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def prompt_hashes(root: Path) -> tuple[str, dict[str, str], dict[str, str]]:
    """`(whole set, per-agent roles, per-agent examples)`.

    The whole set covers every file under `agent_prompts/` — the scope overlays
    and the freedom tiers as much as the role files — because all of them end up
    in the payload and any of them can be what changed. The per-agent halves are
    what let a `Delta` say *which* agent's instructions moved, which is the
    difference between "it got better" and "this edit made it better".
    """
    roles: dict[str, str] = {}
    examples: dict[str, str] = {}
    if not root.is_dir():
        return "", roles, examples

    whole = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        digest = _digest(path)
        whole.update(relative.encode("utf-8"))
        whole.update(b"\0")
        whole.update(digest.encode("ascii"))
        whole.update(b"\n")
        if relative.startswith("agents/") and path.name == "1_role.md":
            roles[path.parent.name] = digest
        elif relative.startswith("agents/") and path.name == "2_emit.md":
            examples[path.parent.name] = digest
    return whole.hexdigest(), roles, examples


def _git_commit(start: Path) -> str:
    """HEAD, read out of `.git` by hand.

    By hand rather than by subprocess: an observation is taken wherever the
    artifacts are, and requiring git on the path would mean the one fact that
    ties a record to the code that produced it is the fact most likely to be
    missing. Returns "" where there is nothing to read, which is a fine answer.
    """
    for base in [start, *start.parents]:
        git = base / ".git"
        if git.is_file():                       # a worktree points elsewhere
            try:
                pointer = git.read_text(encoding="utf-8").strip()
            except OSError:
                return ""
            if not pointer.startswith("gitdir:"):
                return ""
            git = Path(pointer.split(":", 1)[1].strip())
        if not git.is_dir():
            continue
        try:
            head = (git / "HEAD").read_text(encoding="utf-8").strip()
        except OSError:
            return ""
        if not head.startswith("ref:"):
            return head
        ref = head.split(":", 1)[1].strip()
        loose = git / ref
        if loose.is_file():
            try:
                return loose.read_text(encoding="utf-8").strip()
            except OSError:
                return ""
        packed = git / "packed-refs"
        if packed.is_file():
            try:
                lines = packed.read_text(encoding="utf-8").splitlines()
            except OSError:
                return ""
            for line in lines:
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0]
        return ""
    return ""


# --------------------------------------------------------------------------- #
# First cause, and consequence
# --------------------------------------------------------------------------- #

# Every lowercase word that could be an id or a bare namespace. The checks write
# ids bare and namespaces in backticks — "the node points at `state_0031` and no
# node in this run declares it; `state_` belongs to states_agent" — so both forms
# fall out of one scan.
_TOKEN = re.compile(r"[a-z][a-z0-9_]*")


def _prefixes_named(text: str) -> set[str]:
    """The namespaces this sentence mentions, agent names excluded.

    Agent names are excluded because `states_agent` starts with `state_` and a
    finding that merely *names* the owner of a namespace is not thereby about it.
    Without this every finding that politely says which agent owns a prefix would
    link itself to that agent.
    """
    found: set[str] = set()
    for token in _TOKEN.findall(text):
        if token in AGENTS:
            continue
        namespace = canon.namespace_for(token)
        if namespace is not None:
            found.add(namespace.prefix)
    return found


def _wave_index(wave: str) -> int:
    return WAVE_ORDER.index(wave) if wave in WAVE_ORDER else len(WAVE_ORDER)


def _subject(finding: Finding) -> str:
    """The text a finding is ABOUT: the value it quoted and the sentence about it.

    `where` is left out on purpose. It carries the call's filename, and a fan-out
    call is named after the id it was handed — so scanning it would attribute
    every one of `location_agent`'s ten calls to whoever minted its target.
    """
    return f"{finding.offending} {finding.what}"


def _own_ground(finding: Finding) -> set[str]:
    """The namespaces this finding cannot be blaming anybody else for.

    An agent's own namespaces, always. Plus — and only where the finding is sited
    on a node's own `cid` — the parent namespace of each, because an owned
    sequence spells its parent into its own id: `mov_` reads
    `mov_<chr_…>_<NNNN>`, so *every* malformed `mov_` id mentions `chr_`. Without
    this, an agent that got its own id grammar wrong would be recorded as a
    consequence of whoever owns the parent, and the one finding that is
    unambiguously its own fault is the one that would be demoted.
    """
    spec = AGENTS.get(finding.agent)
    if spec is None:
        return set()
    mine = set(spec.namespaces)
    if not finding.where.endswith(f".{CID_KEY}"):
        return mine
    for prefix in spec.namespaces:
        namespace = canon.NAMESPACES.get(prefix)
        if namespace is not None and namespace.owner_prefix:
            mine.add(namespace.owner_prefix)
    return mine


def _attribute(findings: Sequence[Finding]) -> tuple[Recorded, ...]:
    """Mark each finding FIRST CAUSE or CONSEQUENCE, in wave order.

    The rule, and it is derived rather than authored. A finding by agent A names
    a namespace `P` that A does not mint. `canon` says `P` has exactly one
    minting owner B and exactly one wave it is minted at. If B ran earlier than
    A and B has a finding **about `P` itself**, then what A is complaining about
    is downstream of what B already got wrong, and A's finding is a CONSEQUENCE
    of B's. Otherwise A is where the trouble starts, and it is a FIRST CAUSE.

    That is exactly the distinction the brief turns on: a frame citing a `state_`
    that does not exist is a consequence where `states_agent` already failed to
    write it, and a first cause where it did not.

    **About `P` itself**, not merely by `P`'s owner. An agent with a bad tag
    namespace on its nodes has a finding, and that finding does not explain an id
    of its it never wrote — linking on ownership alone would make every agent
    downstream of every earlier agent that got anything at all wrong, which is
    one long chain and no diagnosis. So it links narrowly, and `upstream` records
    the namespace that drew each link, so a reader can see the reasoning and
    disagree with it rather than having to take it on faith.
    """
    ordered = sorted(
        range(len(findings)),
        key=lambda i: (_wave_index(findings[i].wave), findings[i].agent),
    )
    by_agent: dict[str, list[Finding]] = {}
    for finding in findings:
        by_agent.setdefault(finding.agent, []).append(finding)

    out: dict[int, Recorded] = {}
    for index in ordered:
        finding = findings[index]
        mine = _own_ground(finding)
        here = _wave_index(finding.wave)

        because: list[str] = []
        upstream: list[str] = []
        for prefix in sorted(_prefixes_named(_subject(finding))):
            if prefix in mine:
                continue
            namespace = canon.NAMESPACES.get(prefix)
            if namespace is None or namespace.agent == finding.agent:
                continue
            if _wave_index(namespace.wave) >= here:
                continue
            about = [
                other
                for other in by_agent.get(namespace.agent, ())
                if _wave_index(other.wave) < here
                and prefix in _prefixes_named(_subject(other))
            ]
            if not about:
                continue
            upstream.append(prefix)
            because.extend(finding_key(other) for other in about)

        keys = list(dict.fromkeys(because))
        out[index] = Recorded(
            finding=finding,
            cause=CAUSE_CONSEQUENCE if keys else CAUSE_FIRST,
            because=tuple(keys),
            upstream=tuple(dict.fromkeys(upstream)),
        )

    return tuple(out[index] for index in ordered)


# --------------------------------------------------------------------------- #
# observe
# --------------------------------------------------------------------------- #

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def observe(
    sandbox: Path | str,
    *,
    prompts: Prompts | None = None,
    run: str = "",
    at: str = "",
) -> Record:
    """Run the checks over a completed sandbox and record what they found.

    `sandbox` is `sandboxes/<project>/` — the directory holding `agents/`, the
    store and the source grid. Everything else is derived from it: the run id,
    the scope and the freedom tier off `status.json`, the row count off the
    normalized grid, the ids an earlier run left behind out of the store.

    `prompts` defaults to the repo's own `agent_prompts/`. `checks` refuses to
    reach for it implicitly and is right to — a finding routed against a prompt
    set the run was not made with is worse than no routing at all — but the
    routing is worth having, so the record does the honest thing instead of the
    cautious one: it uses the repo's set and writes down which set it used and
    what it hashed to. A reader can then see for themselves whether the prompts
    moved under the run.

    Nothing here raises on anything it finds, and nothing raises on anything it
    cannot read. A source it could not open becomes a note on the record, because
    a check that stayed silent for want of input and a check that stayed silent
    because all was well look identical from the outside.
    """
    root = Path(sandbox).resolve()
    prompts = prompts if prompts is not None else default_prompts()

    status = _status(root)
    agents, seen = _agent_runs(root)
    known, store_note = _known_ids(root)
    total_rows, grid_note = _total_rows(root)
    prompt_hash, roles, examples = prompt_hashes(prompts.root)

    findings = run_checks(
        Run(
            agents=agents,
            known=known,
            total_rows=total_rows,
            prompts=prompts,
        )
    )

    notes = [note for note in (store_note, grid_note) if note]
    if not agents:
        notes.append(
            f"no agent artifacts under {root / P.AGENTS_DIR}: nothing was checked"
        )

    return Record(
        observed=Observed(
            project=str(status.get("project_id") or root.name),
            run=run or str(status.get("run") or ""),
            scope=str(status.get("scope") or ""),
            freedom=str(status.get("creative_freedom") or ""),
            waves=tuple(str(w) for w in (status.get("waves") or ())),
            commit=_git_commit(Path(__file__).resolve()),
            sandbox=str(root),
            prompts_root=str(prompts.root),
            prompt_hash=prompt_hash,
            role_hashes=roles,
            example_hashes=examples,
            total_rows=total_rows,
            known_ids=len(known),
            store_note=store_note,
            grid_note=grid_note,
        ),
        findings=_attribute(findings),
        seen=seen,
        observed_at=at or _now(),
        notes=tuple(notes),
    )


# --------------------------------------------------------------------------- #
# save, load, history
# --------------------------------------------------------------------------- #

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def _stamp(observed_at: str) -> str:
    """`20260808T201500Z` from an ISO timestamp — sortable, and a filename."""
    try:
        moment = datetime.fromisoformat(observed_at)
    except ValueError:
        moment = datetime.now(timezone.utc)
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y%m%dT%H%M%SZ")


def _observation_path(directory: Path, record: Record) -> Path:
    """`<timestamp>-<run>.json`, uniquified rather than overwritten.

    Never overwritten is the whole requirement. Two observations taken inside one
    second are two observations, and the second one silently replacing the first
    would lose exactly the comparison somebody was about to make.
    """
    run = _UNSAFE.sub("_", record.observed.run) or "norun"
    base = f"{_stamp(record.observed_at)}-{run}"
    path = directory / f"{base}.json"
    n = 2
    while path.exists():
        path = directory / f"{base}-{n}.json"
        n += 1
    return path


def save(record: Record, path: Path | str) -> Path:
    """Persist an observation. Returns the file it was written to.

    `path` is either the sandbox — in which case the record lands at
    `<sandbox>/diagnose/<timestamp>-<run>.json` and `latest.json` is rolled up
    beside it — or a `.json` file, written exactly there and nothing else
    touched. The first form is the one to use; the second exists because a person
    comparing two runs wants to put a copy somewhere they chose.

    This is the only thing in `diagnose/` that writes, and it writes under
    `diagnose/` only. It does not go near the store, the artifacts or the
    prompts, and it never removes or rewrites an observation already taken.
    """
    target = Path(path)
    if target.suffix == ".json":
        target.parent.mkdir(parents=True, exist_ok=True)
        _write(target, record)
        return target

    directory = target / DIAGNOSE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    written = _observation_path(directory, record)
    _write(written, record)
    # The rolled-up copy for the common read. Written after the durable one, so a
    # crash between the two leaves the observation on disk without a `latest`
    # rather than a `latest` with nothing behind it.
    _write(directory / LATEST, record)
    return written


def _write(path: Path, record: Record) -> None:
    """Through a temporary file, so a death mid-write leaves the older copy."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(record.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def load(path: Path | str) -> Record:
    """One observation back off disk."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    return Record.from_dict(document)


def _diagnose_dir(project: Path | str) -> Path:
    """Accept the sandbox or the `diagnose/` directory itself.

    Both because a caller holding a project has the first and a caller who has
    already been reading records has the second, and refusing one of them buys
    nothing but a class of mistake.

    The descent does not depend on the directory already existing. If it did, a
    project with no observations yet would resolve to the sandbox itself, and
    `history` would go looking for records among `status.json` and `usage.json`.
    """
    directory = Path(project)
    return directory if directory.name == DIAGNOSE_DIR else directory / DIAGNOSE_DIR


def history(project: Path | str) -> list[Record]:
    """Every observation ever taken of this project, oldest first.

    Oldest first because the loop reads forward: this is the sequence of prompt
    edits, and a person wants to see the number falling. `latest.json` is skipped
    — it is a copy of one of these, and counting it twice would report a run that
    never happened.

    A file that does not parse — or that parses into something that is not one of
    these — is skipped rather than raised over. One corrupt observation is not a
    reason to lose the other forty, and a stray JSON file somebody dropped in the
    directory is not an observation of anything.
    """
    directory = _diagnose_dir(project)
    if not directory.is_dir():
        return []
    out: list[Record] = []
    for path in sorted(directory.glob("*.json")):
        if path.name == LATEST:
            continue
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(document, dict) or "findings" not in document:
            continue
        try:
            out.append(Record.from_dict(document))
        except (TypeError, ValueError):
            continue
    out.sort(key=lambda r: (r.observed_at, r.observed.run))
    return out


def latest(project: Path | str) -> Record | None:
    """The rolled-up newest observation, or the newest on file where there is none."""
    directory = _diagnose_dir(project)
    path = directory / LATEST
    if path.is_file():
        try:
            return load(path)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
    taken = history(directory)
    return taken[-1] if taken else None


# --------------------------------------------------------------------------- #
# compare — the tuning loop
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Change:
    """One finding's fate between two observations."""

    key: str
    agent: str
    check: str
    wave: str
    fix_class: str
    what: str
    before: int = 0            # instances before; 0 where the finding is new
    after: int = 0             # instances after; 0 where it is gone
    cause: str = CAUSE_FIRST   # from the later record where it survives

    @property
    def moved(self) -> int:
        return self.after - self.before

    def line(self) -> str:
        if self.before and not self.after:
            arrow = f"{self.before} → gone"
        elif self.after and not self.before:
            arrow = f"new → {self.after}"
        else:
            arrow = f"{self.before} → {self.after}"
        return f"{self.agent} · {self.check} · {arrow}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, document: dict[str, Any]) -> "Change":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in document.items() if k in known})


@dataclass(frozen=True)
class Delta:
    """What changed between two observations, and whether it can be believed.

    `comparable` is first because it decides how to read everything under it. Two
    observations of different projects, different scopes or different freedom
    tiers are not a before and an after; `reasons` says which, and the counts are
    still computed because a person who knows what they are looking at can still
    use them.
    """

    before: Observed = field(default_factory=Observed)
    after: Observed = field(default_factory=Observed)
    gone: tuple[Change, ...] = ()
    new: tuple[Change, ...] = ()
    unchanged: tuple[Change, ...] = ()
    moved: tuple[Change, ...] = ()
    #: Agents whose role prompt or worked example changed between the two. This
    #: is what makes an improvement attributable rather than assumed.
    prompts_changed: tuple[str, ...] = ()
    prompt_set_changed: bool = False
    commit_changed: bool = False
    comparable: bool = True
    reasons: tuple[str, ...] = ()

    @property
    def identical(self) -> bool:
        """No finding gained, lost or moved. Says nothing about whether it is good."""
        return not (self.gone or self.new or self.moved)

    def by_check(self) -> dict[str, dict[str, int]]:
        return self._roll("check")

    def by_agent(self) -> dict[str, dict[str, int]]:
        return self._roll("agent")

    def _roll(self, attribute: str) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for changes in (self.gone, self.new, self.unchanged, self.moved):
            for change in changes:
                bucket = out.setdefault(
                    str(getattr(change, attribute)),
                    {"before": 0, "after": 0, "gone": 0, "new": 0, "moved": 0},
                )
                bucket["before"] += change.before
                bucket["after"] += change.after
        for change in self.gone:
            out[str(getattr(change, attribute))]["gone"] += 1
        for change in self.new:
            out[str(getattr(change, attribute))]["new"] += 1
        for change in self.moved:
            out[str(getattr(change, attribute))]["moved"] += 1
        return out

    def headlines(self, limit: int = 5) -> list[str]:
        """The biggest movements, largest fall first. `142 → 0` is the point.

        Per check rather than per finding, because that is the unit a prompt edit
        moves: somebody rewrote one section and every collision it caused went
        away together.
        """
        rows = [
            (name, counts["before"], counts["after"])
            for name, counts in self.by_check().items()
            if counts["before"] != counts["after"]
        ]
        rows.sort(key=lambda row: (row[2] - row[1], row[0]))
        return [f"{name} {before} → {after}" for name, before, after in rows[:limit]]

    def lines(self) -> list[str]:
        out = [
            f"{self.before.run or '?'} → {self.after.run or '?'}",
            f"prompts {self.before.prompt_hash[:12] or '?'} → "
            f"{self.after.prompt_hash[:12] or '?'}"
            + ("  (CHANGED)" if self.prompt_set_changed else "  (same)"),
        ]
        if self.prompts_changed:
            out.append(f"changed prompts: {', '.join(self.prompts_changed)}")
        if not self.comparable:
            out.append("NOT LIKE FOR LIKE: " + "; ".join(self.reasons))
        out.append("")
        if self.identical:
            out.append("no change: the same findings at the same counts")
            return out
        for headline in self.headlines():
            out.append(f"  {headline}")
        out.append("")
        for label, rows in (
            ("gone", self.gone),
            ("moved", self.moved),
            ("new", self.new),
        ):
            if not rows:
                continue
            out.append(f"--- {label} ({len(rows)})")
            out.extend(f"    {row.line()}" for row in rows)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "comparable": self.comparable,
            "reasons": list(self.reasons),
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "prompt_set_changed": self.prompt_set_changed,
            "prompts_changed": list(self.prompts_changed),
            "commit_changed": self.commit_changed,
            "identical": self.identical,
            "headlines": self.headlines(),
            "by_check": self.by_check(),
            "by_agent": self.by_agent(),
            "gone": [c.to_dict() for c in self.gone],
            "new": [c.to_dict() for c in self.new],
            "moved": [c.to_dict() for c in self.moved],
            "unchanged": [c.to_dict() for c in self.unchanged],
        }


def _changed_prompts(before: Observed, after: Observed) -> tuple[str, ...]:
    """Agents whose role prompt or worked example is not the same file it was.

    Both halves, because they are the same edit at two addresses — `checks`
    routes a finding to `missing_example` precisely when the prompt says a thing
    the example never shows, and a person acting on that changes the example.
    """
    names = (
        set(before.role_hashes)
        | set(after.role_hashes)
        | set(before.example_hashes)
        | set(after.example_hashes)
    )
    return tuple(
        sorted(
            name
            for name in names
            if before.role_hashes.get(name) != after.role_hashes.get(name)
            or before.example_hashes.get(name) != after.example_hashes.get(name)
        )
    )


def _change(key: str, before: Recorded | None, after: Recorded | None) -> Change:
    live = after or before
    assert live is not None
    return Change(
        key=key,
        agent=live.finding.agent,
        check=live.finding.check,
        wave=live.finding.wave,
        fix_class=live.finding.fix_class,
        what=live.finding.what,
        before=before.finding.count if before else 0,
        after=after.finding.count if after else 0,
        cause=live.cause,
    )


def compare(before: Record, after: Record) -> Delta:
    """What an edit to a role prompt actually did.

    Findings gone, findings new, findings unchanged, and counts moved — per check
    and per agent — plus the two facts that decide whether any of it means
    anything: whether the prompt set changed between the two, and which agents'
    prompts it was. An improvement across an unacknowledged prompt edit is not an
    improvement anybody can repeat.

    Rows are ordered by wave, for the same reason `run_checks` is: the earliest
    wave that moved is the one every later wave was composed on top of.
    """
    reasons: list[str] = []
    if before.observed.project and after.observed.project:
        if before.observed.project != after.observed.project:
            reasons.append(
                f"different projects: {before.observed.project} → "
                f"{after.observed.project}"
            )
    if before.observed.scope != after.observed.scope:
        reasons.append(
            f"different scope: {before.observed.scope or '?'} → "
            f"{after.observed.scope or '?'}"
        )
    if before.observed.freedom != after.observed.freedom:
        reasons.append(
            f"different freedom tier: {before.observed.freedom or '?'} → "
            f"{after.observed.freedom or '?'}"
        )

    left, right = before.by_key(), after.by_key()
    gone: list[Change] = []
    new: list[Change] = []
    same: list[Change] = []
    moved: list[Change] = []
    for key in sorted(set(left) | set(right)):
        a, b = left.get(key), right.get(key)
        change = _change(key, a, b)
        if a is None:
            new.append(change)
        elif b is None:
            gone.append(change)
        elif a.finding.count == b.finding.count:
            same.append(change)
        else:
            moved.append(change)

    def order(rows: list[Change]) -> tuple[Change, ...]:
        return tuple(sorted(rows, key=lambda c: (_wave_index(c.wave), c.agent, c.check)))

    changed = _changed_prompts(before.observed, after.observed)
    return Delta(
        before=before.observed,
        after=after.observed,
        gone=order(gone),
        new=order(new),
        unchanged=order(same),
        moved=order(moved),
        prompts_changed=changed,
        prompt_set_changed=(
            before.observed.prompt_hash != after.observed.prompt_hash
        ),
        commit_changed=before.observed.commit != after.observed.commit,
        comparable=not reasons,
        reasons=tuple(reasons),
    )
