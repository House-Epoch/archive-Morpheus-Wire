"""The wave loop: prime, open the parallelism, assert the prefix, gate.

Contract §6. Five behaviours, and they are the whole module.

**1 · Prime, then open the parallelism.** The first call of a fan-out runs alone
and the rest launch only after it returns. Fire forty scenes simultaneously and
all forty miss the cache, because the first write has not landed — the source
segment is then paid for forty times instead of once. One priming call costs one
call's latency and saves the fan-out's entire prefix. The same guard runs one
level up: the first call of a *wave* runs alone too, because segments 1..6 are
shared by every agent in it, so six lenses at wave 3 become one cache write and
five cheap reads rather than six full reads.

**2 · Assert the prefix.** Every call of one agent's fan-out reports the same
`prefix_hash`, or the run stops. A moving prefix is invisible in the output — the
answers still come back and they are still right; the only symptom is the bill,
forever, with nothing in any artifact to say what happened. So a mismatch raises
instead of warning: it is a bug in payload assembly, and there is no safe way to
carry on with it.

**3 · One call per target. The agent is the driver.** A fan-out divides the work
into units and every unit gets exactly one call — there is no second call for any
target, and the ask says so in the prompt.

**A fan-out opens in parallel unless the spec says one unit needs the one before
it.** Field ownership and data dependency are separate axes: disjoint fields stop
two calls landing on one value, and they say nothing whatsoever about one call
needing another call's answer first. `AgentSpec.chunk_handoff` is the second
axis, and where it names a predecessor's **answer** — `state_tracker_agent`'s
`exit_state` — this loop runs that agent's targets one after another in chunk
order, so chunk N+1 is assembled only once chunk N's patch is in the store. The
three lenses beside it are untouched and still fan out at full width; the wave
runs both schedules at once. Where the handoff names material an earlier wave
already wrote — `blocking_agent`'s boundary frame — nothing is serialised at all,
because there is nothing to wait for.

**And the ask says what this call owns.** A fan-out call cannot see its
siblings, so it has to be told which ids are its: *you are authoring for
scene_0002; mint frame_scene_0002_0001 upward and nothing else.* Left unsaid,
fourteen parallel `frame_agent` calls each counted `frame_0001` upward off its
own local counter and 142 of 212 frames were silently superseded, every call
reporting `problems: []`. The sentence is built from the canon table and this
call's own target, so an agent is never told to mint into a namespace the roster
gave somebody else. `MintLedger` is the other half of it: the ask says what is
yours, and the ledger refuses and reports a write that lands on somebody else's.

There was a continuation loop here: an agent that set `has_more` was sent the
same payload again with an ask naming what it had already covered, and an
authored container's loop stopped at the band ceiling by declining to ask for
more. The run artifacts are why it is gone. Exactly two agents used it, neither
was ever truncated — **every pass of both returned `finish_reason: stop`** — and
chrono spent three calls producing 8,006 output tokens against a ceiling of
131,072. So the loop was not compensating for size. It was licensing an early
stop, to an agent with no cursor and no idea how much source was left, and the
promise of more was not kept: chrono restarted mid-source and broke `lane_seq`
monotonicity, and dialogue never reached roughly 40% of the speech in the source
after seven passes whose entire purpose was completeness.

**`has_more` survives as a report, not a trigger.** An agent that returns it has
declared it did not finish its job, and that is recorded as a problem with its
name on it. The same payload is never sent again. Viewer truncation is
different: the unfinished *assignment* is split into smaller chr_ packets and
those new targets are called. That is not continuation of the chopped answer.

**The band still means something and it means it differently.** Only an authored
container has one; a lens has none, because a ceiling on an index is a licence to
drop and a truncated index looks exactly like a finished one. The loop used to
hold a ceiling by declining to ask for more. The prompt holds it now, and this
module only records a container that came back over it. **Nothing here trims,
truncates or drops a returned list to meet a band.**

**4 · Retry transport only.** Delegated to `llm.client`, which retries 408, 429,
5xx and a connection that never completed, and nothing else. An answer is never
re-asked for looking wrong; that judgment belongs to `assistant_agent`.

**5 · Gates.** After a wave the run config gates on, the run stops, emits a
`GatePayload`, writes it to `sandboxes/<project>/gates/<wave>.json`, and does not
start the next wave.

Everything else here is bookkeeping in service of those: bounded concurrency, a
prompt bundle and an output and a usage record per call under
`sandboxes/<project>/agents/wave_<w>/<agent>[/<scope>]/`, and progress events.

**The scope directory is there only when the run declared one and the wave is one
the medium branches at.** One project holds four cuts, waves 3..8 run once per
medium into it, and without that level all four write one `prefix.md` and only
the last survives — so the prompt on disk describes a medium other than the one
whose nodes are in the store, and nothing says so. `declared_scope` is the scope
the *invocation* named, not `policy.scope`: a policy always resolves to some
medium, including a default nobody asked for, and a directory named after a
default is a level that says nothing.

**6 · Diagnostics outlive the process that produced them.** Every problem this
loop or the call under it records is written to disk twice: beside the output it
came from, as `<target>.p<n>.problems.json`, and into `run_report.json` at the
sandbox root as a per-wave, per-agent view of the whole run. Both are written
**as the run goes**, and the run-level file is rewritten in a `finally` — so a
wave that raises leaves everything the waves before it recorded, rather than
taking ninety diagnostic sentences down with it. A diagnostic that only exists
if the run succeeds is a diagnostic for the case that does not need it.

**7 · Structurally unreadable authorship stops at the wave boundary.** A provider
may return HTTP 200 and still end halfway through a JSON field. The exact bytes
and usage are persisted like every other answer, and the other calls already in
that wave are allowed to finish. The next wave is not started: downstream agents
cannot author against an entity registry that never became structurally
readable, and packaging a partial graph would turn that failed call into silent
drops.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storyatom import canon
from storyatom.agents.runner import AgentResult, MintLedger, call_agent
from storyatom.waves.receipt import accepted_semantic_artifact, digest_text, effective_temperature, work_receipt_hash
from storyatom.config import DEFAULT_GATE_WAVES
from storyatom.context import assembly, working_set
from storyatom.context.assembly import Payload, Segment
from storyatom.context.working_set import ids_in as _ids_in
from storyatom.contracts import ContractError
from storyatom.intake.span import find_spans, format_row
from storyatom.llm.client import DEFAULT_RETRY
from storyatom.sandbox import paths as P
from storyatom.graph.chrono import ordered_chrono_events
from storyatom.store.query import registry
from storyatom.waves.gates import GatePayload, is_resumed, open_gate, sandbox_of, write_gate
from storyatom.waves.spec import (
    AGENTS,
    GLOBAL_SEMANTIC_AGENTS,
    FANOUT_NONE,
    FANOUT_PER_CHUNK,
    FANOUT_PER_ENTITY,
    FANOUT_ROSTER_THEN_EACH,
    HANDOFF_EXIT_STATE,
    HANDOFF_HOLDS,
    HANDOFF_NONE,
    PATCH_FIELDS,
    PATCH_TARGETS,
    PATCH_WAVE,
    ROSTER_PLAN,
    SCOPE_BRANCHING_WAVES,
    WAVE_ORDER,
    AgentSpec,
    agents_for,
    fanout_over_for,
    patch_targets_for,
    viewer_assigned_cids,
)

__all__ = [
    "RUN_REPORT_FORMAT",
    "AgentReport",
    "AuthoringWaveFailed",
    "CallRecord",
    "PrefixMismatch",
    "RunReport",
    "WaveReport",
    "WaveRunner",
    "WORKING_SET_WAVES",
    "call_artifact_key",
    "run_report_document",
]

#: Stamped into `run_report.json` so a reader knows what shape it is holding.
#: Versioned from the first write rather than after the first change, because a
#: diagnostic file with no version is one nobody can safely change.
RUN_REPORT_FORMAT = "storyatom.run_report/v1"

#: The field on a frame that names the unit it draws. `frame_agent`'s mandate
#: requires it on every frame it writes, and it carries an `evt_` under film, a
#: `panel_` under comic and the cut's shot under trailer — so the one field name
#: is the whole of the medium-independent join. It is also the *only* link from
#: a frame back to the chunk that composed it: a frame node names no scene, no
#: page and no cut, so a wave-7 lens that could not follow this field would have
#: no way to be handed its own subject.
FRAME_UNIT_FIELD = "evt_id"

#: The waves whose segment 9 carries a resolved working set beside the slice.
#:
#: A property of the wave, written as one. Waves 5, 6 and 7 fan out over a
#: **container** and compose inside it, so their subject is a record full of ids
#: that point at the objects the work is actually about — a `scene_` naming
#: `chr_`, `dlg_`, `mov_` and `cast_` ids, none of which the slice resolved.
#: Wave 9 (`clip_planner_agent`) fans out over each complete container and needs
#: frames + package leaves + `mov_` resolved beside the scene.
#: Waves 2 through 3.5 fan out over an entity that *is* the subject, and their
#: role prompts promise segment 9 exactly what it already holds: `arc_agent`'s
#: says "one `cast_` id", and that is what arrives.
#:
#: Listed rather than derived from `fanout`, because the distinction is what an
#: agent's unit *is* and not how many calls it takes. Deriving it would put
#: `location_agent`'s one place and `dlgx_agent`'s exchange roster in scope,
#: neither of which promised anything more than they were given.
WORKING_SET_WAVES: tuple[str, ...] = ("5", "6", "7", "9")



class PrefixMismatch(RuntimeError):
    """Two calls of one fan-out assembled different prefixes.

    Run-stopping on purpose. See behaviour 2 in the module docstring: the failure
    is silent everywhere except the invoice.
    """


class AuthoringWaveFailed(RuntimeError):
    """At least one call returned authorship that could not be parsed.

    Raised only after the whole wave has joined and every call artifact has been
    written. Retrying is therefore a new visible operation, never a hidden
    replacement of the provider's first answer.
    """


@dataclass
class CallRecord:
    """One call, as it will be read back after the run.

    There is no pass number on it, and its absence is the record of behaviour 3:
    a target is asked once, so a counter that could only ever read 1 would be a
    field describing a loop this module does not have.
    """

    agent: str
    wave: str
    target: str | None
    priming: bool
    prefix_hash: str
    # What the agent said about its own completeness. `True` is a fault that was
    # reported, never a call that was made.
    has_more: bool
    parsed: bool
    cid_writes: list[str] = field(default_factory=list)
    patch_writes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    blocking_problems: list[str] = field(default_factory=list)
    truncated: bool = False
    superseded: bool = False
    authoring_sequence: int | None = None


@dataclass
class AgentReport:
    agent: str
    wave: str
    #: The medium this agent's artifacts were filed under, "" where none was
    #: declared. Carried so `run_report.json` can point at the directory that was
    #: actually written rather than at the one the old layout would have used —
    #: a citation that opens the wrong medium's prompt is worse than none.
    scope: str = ""
    calls: list[CallRecord] = field(default_factory=list)
    # The hash the priming call reported, which every later call is held to.
    prefix_hash: str = ""
    problems: list[str] = field(default_factory=list)
    # Things that are not faults in the machine and are still worth reading
    # afterwards — an agent the roster did not dispatch, and a container that
    # came back over its band with every row of it kept. Apart from `problems`
    # so that a report full of notes still reads as a clean run.
    notes: list[str] = field(default_factory=list)
    failure: dict[str, Any] | None = None

    @property
    def cid_writes(self) -> list[str]:
        return [cid for call in self.calls for cid in call.cid_writes]

    @property
    def patch_writes(self) -> list[str]:
        return [name for call in self.calls for name in call.patch_writes]

    @property
    def usage(self) -> list[dict]:
        return [call.usage for call in self.calls]


@dataclass
class WaveReport:
    wave: str
    agents: list[AgentReport] = field(default_factory=list)
    gate: GatePayload | None = None
    gate_path: str = ""
    problems: list[str] = field(default_factory=list)

    @property
    def cid_writes(self) -> list[str]:
        return [cid for report in self.agents for cid in report.cid_writes]

    @property
    def all_problems(self) -> list[str]:
        found = list(self.problems)
        for report in self.agents:
            found.extend(report.problems)
        return found


@dataclass
class RunReport:
    waves: list[WaveReport] = field(default_factory=list)
    # The wave the run stopped at for a gate, or "" where it ran to the end.
    stopped_at: str = ""

    @property
    def all_problems(self) -> list[str]:
        return [problem for wave in self.waves for problem in wave.all_problems]


class _Primer:
    """The first call runs alone; everything else waits for it to land.

    Not a lock and not a semaphore: exactly one call is let through first, and
    once it has returned the barrier is open for good. A failed primer wakes
    waiting calls with the same failure, before they create an authoring record
    or submit a provider request.
    """

    def __init__(self) -> None:
        self._claimed = False
        self._done = asyncio.Event()
        self._failure: BaseException | None = None

    async def acquire(self) -> bool:
        """True for the priming call; the rest return False once it has landed."""
        if not self._claimed:
            self._claimed = True
            return True
        await self._done.wait()
        if self._failure is not None:
            raise self._failure
        return False

    def release(self, primed: bool, failure: BaseException | None = None) -> None:
        if primed:
            self._failure = failure
            self._done.set()


@dataclass
class _Context:
    """Everything one agent's calls share, gathered so it is passed once."""

    spec: AgentSpec
    client: Any
    report: AgentReport
    scope: str | None
    freedom: str | None
    ceiling: int | None
    container_prefix: str
    directory: Path | None


class WaveRunner:
    """Runs waves. Contract §6."""

    def __init__(
        self,
        *,
        store: Any,
        grid: Any,
        policy: Any,
        client_pool: Any,
        prompts: Any,
        on_event: Callable[[dict], None] | None = None,
        # Additive to contract §6, all derived when they are not given.
        sandbox: Path | None = None,
        gate_waves: Sequence[str] | None = None,
        max_concurrency: int | None = None,
        declared_scope: str | None = None,
        resume_incomplete: bool = False,
    ) -> None:
        self.store = store
        self.grid = grid
        self.policy = policy
        self.client_pool = client_pool
        self.prompts = prompts
        self.on_event = on_event
        self.resume_incomplete = resume_incomplete

        config = getattr(client_pool, "config", None)
        self.max_concurrency = int(
            max_concurrency
            if max_concurrency is not None
            else getattr(config, "max_concurrency", 16)
        )
        self.gate_waves: tuple[str, ...] = tuple(
            gate_waves
            if gate_waves is not None
            else getattr(config, "gate_waves", DEFAULT_GATE_WAVES)
        )
        self.sandbox = Path(sandbox) if sandbox is not None else _sandbox(store)
        # The medium the *invocation* asked for, and the only thing that puts a
        # scope in an artifact path. Deliberately not `policy.scope.name`: that
        # is always some medium — a project default, or the config's — and a run
        # nobody told which cut to make would otherwise grow a directory named
        # after an answer nobody gave. None means the artifacts stay exactly
        # where they have always been.
        self.declared_scope = (declared_scope or "").strip() or None
        self.run_id = getattr(policy, "run", "") or ""
        self._retry = getattr(client_pool, "retry", DEFAULT_RETRY)

        # Segment 7 and segment 8 are per-run constants, so they are read once.
        # Re-reading two files on every call of a fan-out is slow;
        # re-reading them while the prompt set is being edited under a running
        # job would also move the prefix mid-fan-out, which is the failure
        # behaviour 2 exists to catch.
        self._role: dict[str, str] = {}
        self._mandate: dict[str, str] = {}
        # Segments 3..6 for the same reason, and it is the stronger case: the
        # prompt set only moves if someone edits it mid-run, whereas the
        # registries move because the fan-out itself is writing into them.
        # `blocking_agent` patches `position,bearing` onto `frame_`/`panel_`
        # nodes that `the cut so far` prints, so reading them per call made its
        # own first call invalidate the prefix for its second.
        self._registries: dict[str, list[Segment]] = {}
        # Segment 9 for a fan-out unit that has no node — one rendered roster row
        # per target, keyed by (agent, label). Everything else in the system
        # reads its slice back out of the store; a plan roster is never stored,
        # so its rows have to be held somewhere between the roster call landing
        # and the calls behind it going out. Keyed by agent as well as label
        # because a label is a NUMBER in one agent's roster and not an id, so two
        # agents' `unit 1` are different things; each agent's entries are dropped
        # and rewritten when its roster lands, so a second run cannot be served a
        # first run's plan. Written before the fan-out opens, read-only after.
        self._plans: dict[tuple[str, str], str] = {}
        # Roster places that were declared and then refused at write because
        # the wrap bags were unpaid. Keyed by (agent, cid). The per-place
        # call is the request to author those interiors and exteriors; the
        # stash is the refused emit, not a wrap Morpheus invented.
        self._wrap_debt: dict[tuple[str, str], dict[str, Any]] = {}
        self._images: list[tuple[Path, str]] | None = None
        self._sem_obj: asyncio.Semaphore | None = None
        self._sem_loop: Any = None
        # How many LLM calls are inside the concurrency semaphore right now.
        # Emitted on call events so a person watching the terminal can see that
        # container fan-out is overlapping, not serialised by accident.
        self._in_flight = 0
        self._peak_in_flight = 0

        # Which call of this run minted which cid. Built once and never reset,
        # because the run is the scope of the question and this runner is the
        # run: a second `run()` re-issues the same call labels, so every write
        # supersedes its own earlier one exactly as it should, and the ledger
        # still catches two *different* calls landing on one id.
        self._ledger = MintLedger()

        # The live report — the same object `run()` hands back, populated as the
        # run goes rather than assembled from return values at the end. Return
        # values are exactly what a raise destroys: `_parallel` stops the run on
        # the first exception, and every sibling's finished `AgentReport` would
        # go with it. Registering each report here on the way *in* means the
        # journal already holds them, so the flush in `run_wave`'s `finally` has
        # something to write.
        self.report = RunReport()
        self._wave: WaveReport | None = None

    # ------------------------------------------------------------------ #
    # Entry points
    # ------------------------------------------------------------------ #

    async def run(self, waves: Sequence[str] | None = None) -> RunReport:
        """Run the waves in order and stop at the first gate that is due.

        The journal is reset here rather than carried, so two `run()` calls on
        one runner are two runs and not one growing one. What it returns is the
        journal itself: the caller and the on-disk report are then the same
        object read two ways, which is the only arrangement where a crash cannot
        make them disagree.
        """
        order = tuple(waves) if waves is not None else WAVE_ORDER
        self.report = RunReport()
        self._wave = None
        report = self.report
        self._emit("run.start", waves=list(order), project=self.store.project)
        try:
            for wave in order:
                try:
                    wave_report = await self.run_wave(wave)
                except BaseException:
                    report.stopped_at = wave
                    raise
                if wave_report.gate is not None:
                    report.stopped_at = wave
                    break
        finally:
            # Last write of the run, and the one that records `stopped_at`. The
            # per-wave flushes below have already put everything else down.
            self._write_run_report()
        self._emit("run.done", stopped_at=report.stopped_at)
        return report

    async def run_wave(self, wave: str) -> WaveReport:
        """Every agent this scope dispatches at this wave, then the gate.

        The agents run concurrently and share one primer, so the very first call
        in the wave runs alone: segments 1..6 are identical for all of them and
        that call is the one that writes them into the cache.
        """
        specs = agents_for(wave, self.policy)
        if self.resume_incomplete and wave == "3":
            specs = [spec for spec in specs if not self.store.completed_chrono_sibling_for_recovery(
                agent=spec.name, scope=self.policy.scope.name
            )]
        self._emit("wave.start", wave=wave, agents=[spec.name for spec in specs])
        report = WaveReport(wave=wave)
        # Opened before the first call rather than appended after the last: this
        # is the object each agent below appends its own report to, and a wave
        # that raises half way through must leave the half it finished behind.
        self.report.waves.append(report)
        self._wave = report
        try:
            if specs:
                primer = _Primer()
                # Chronology owns the structural speech frontier. Validate it
                # before buying sibling work around an incomplete chronology.
                chrono = next((spec for spec in specs if spec.name == "chrono_agent"), None)
                if chrono is not None:
                    await self.run_agent(chrono, primer=primer)
                    self._fail_on_unparsed_authorship(report)
                    self._fail_on_incomplete_authorship(report)
                    specs = [spec for spec in specs if spec is not chrono]
                if specs:
                    await self._parallel(
                        [self.run_agent(spec, primer=primer) for spec in specs]
                    )
            self._fail_on_unparsed_authorship(report)
            self._fail_on_incomplete_authorship(report)
            self._open_gate_if_due(report)
        finally:
            self._write_run_report()
            self._write_wave_score(wave)
            self._write_outline(wave)
            self._write_scripts(wave)
        self._emit(
            "wave.done",
            wave=wave,
            writes=len(report.cid_writes),
            problems=len(report.all_problems),
            gated=report.gate is not None,
        )
        return report

    @staticmethod
    def _fail_on_unparsed_authorship(report: WaveReport) -> None:
        failed = [
            call
            for agent in report.agents
            for call in agent.calls
            if not call.parsed
        ]
        if not failed:
            return
        labels = ", ".join(
            f"{call.agent}:{call.target or 'main'}" for call in failed
        )
        raise AuthoringWaveFailed(
            f"wave {report.wave} has {len(failed)} structurally unreadable "
            f"authoring call(s): {labels}; exact outputs are preserved under "
            f"agents/wave_{report.wave}, and downstream waves were not started"
        )

    @staticmethod
    def _fail_on_incomplete_authorship(report: WaveReport) -> None:
        failed = [
            call for agent in report.agents for call in agent.calls
            if (call.has_more or call.blocking_problems) and not call.superseded
        ]
        if failed:
            labels = ', '.join(f'{call.agent}:{call.target or "main"}' for call in failed)
            raise AuthoringWaveFailed(
                f'authoring_incomplete: wave {report.wave}: {labels}; Story Atom must '
                'complete these exact subjects before downstream authorship or production. '
                'Authored output is preserved; no automatic extra call was purchased.'
            )

    async def run_agent(self, spec: AgentSpec, *, primer: _Primer | None = None) -> AgentReport:
        """One agent: its priming call, then the rest of its fan-out.

        That is the whole of it. Every target is called once, so the number of
        calls this makes is the number of units the fan-out declared and nothing
        about the answers can change it.

        The spec is re-resolved against the scope on the way in. `agents_for`
        already does this, so a spec arriving from `run_wave` is unchanged; a spec
        handed straight from the table is not, because waves 6 and 7 fan out over
        a container only the medium names — one `scene_`, one `page_` or one
        `cut_`, the same chunk for both waves. Resolving here means this entry
        point works on its own rather than only as something `run_wave` calls.
        """
        spec = self._resolved(spec)
        if spec.name in GLOBAL_SEMANTIC_AGENTS:
            self._registries.pop(spec.name, None)
        primer = primer if primer is not None else _Primer()
        report = AgentReport(
            agent=spec.name, wave=spec.wave, scope=self.artifact_scope(spec.wave) or ""
        )
        self._open_agent(report)
        try:
            return await self._run_agent(spec, report, primer)
        except Exception as exc:
            cause = exc if isinstance(exc, ContractError) else exc.__cause__
            code = cause.code if isinstance(cause, ContractError) else type(exc).__name__
            if not any(call.blocking_problems or call.has_more or not call.parsed for call in report.calls):
                problem = str(exc)
                if problem not in report.problems:
                    report.problems.append(problem)
                report.failure = {
                    "failing_wave": spec.wave, "failing_agent": spec.name,
                    "failing_subject": "main", "blocking_problem_count": 1,
                    "representative_problem_codes": [code], "affected_ids": [],
                    "pointer": cause.pointer if isinstance(cause, ContractError) else "",
                    "stopped_at": spec.wave,
                    "repair_classification": ("outcome_reconciliation" if code == "SEMANTIC_OUTCOME_UNKNOWN"
                        else "repair_budget_exhausted" if code == "SEMANTIC_REPAIR_LIMIT" else "contract_repair"),
                    "recoverable_subject_identity": {"agent": spec.name, "scope": report.scope, "target": "main"},
                }
            raise
        finally:
            # This agent's problems are in the journal the moment it appends
            # them, so a sibling that raises and takes the wave down with it
            # still leaves this one's on disk.
            self._write_run_report()

    async def _run_agent(
        self, spec: AgentSpec, report: AgentReport, primer: _Primer
    ) -> AgentReport:
        """`run_agent`'s body, with the journal bookkeeping lifted off it."""
        # `agents_for` is the dispatch view and it is the authority on whether an
        # agent runs at all: it resolves the exclusive wave-4 branch, the wave the
        # trailer skips, and the wave a freedom tier gates outright. Asking it by
        # name rather than reproducing its rules here means a rule added to the
        # roster is honoured by this entry point without being written twice.
        if spec.name not in {other.name for other in agents_for(spec.wave, self.policy)}:
            report.notes.append(
                f"{spec.name} is not dispatched at wave {spec.wave} for scope "
                f"{self.policy.scope.name} at freedom {self.policy.freedom.tier}, so no "
                f"call was made. That is the roster's answer, not a failure — and where "
                f"a tier gates a wave, an agent that ran and emitted nothing would be "
                f"indistinguishable from one that ran and drifted."
            )
            return report
        ctx = _Context(
            spec=spec,
            client=self.client_pool.for_agent(spec),
            report=report,
            scope=self.policy.scope.name if spec.scope_sensitive else None,
            # Only a gated agent carries the tier. Its wave exists because the
            # tier permitted it, so the tag is a fact about the run rather than a
            # reading of the node — which is the only kind of tag code may stamp.
            freedom=self.policy.freedom.tier if spec.freedom_gated else None,
            ceiling=self._ceiling(spec),
            container_prefix=self._container_prefix(spec),
            directory=self._agent_dir(spec),
        )
        targets, problem = self._targets(spec)
        if problem:
            report.problems.append(problem)
        self._emit(
            "agent.start", wave=spec.wave, agent=spec.name, targets=len(targets),
            fanout=spec.fanout, model=spec.model, scope=report.scope,
        )
        if not targets:
            self._emit("agent.done", wave=spec.wave, agent=spec.name, calls=0, writes=0)
            return report

        # Check every independent target before buying the priming call. A
        # missing identity in a later scene must not cancel already-submitted
        # sibling calls. This only resolves current graph context; prompts are
        # still built immediately before their own submission below. Chained
        # calls require the preceding output and retain their per-call check.
        if spec.wave in WORKING_SET_WAVES and not spec.runs_chained:
            for target in targets:
                try:
                    self._slice(spec, target)
                except ContractError as exc:
                    self._context_failure(ctx, target, exc)

        # The priming call, alone. The fan-out opens only once it returns —
        # including for the roster shape, where the roster call is what declares
        # the entities the rest fan out over, so there is nothing to open until
        # it lands.
        primed = await self._run_target(ctx, targets[0], primer=primer, priming=True)

        rest = list(targets[1:])
        if spec.fanout == FANOUT_ROSTER_THEN_EACH:
            rest = self._roster_targets(spec, report, primed)
        if rest and spec.runs_chained:
            for target in rest:
                await self._run_target(ctx, target, primer=primer)
        elif rest:
            await self._parallel(
                [self._run_target(ctx, target, primer=primer) for target in rest]
            )

        if spec.name == "viewer_agent":
            self._assert_viewer_coverage(report)

        self._emit(
            "agent.done", wave=spec.wave, agent=spec.name,
            calls=len(report.calls), writes=len(report.cid_writes),
            problems=len(report.problems),
        )
        return report

    # ------------------------------------------------------------------ #
    # One target, one call
    # ------------------------------------------------------------------ #

    async def _run_target(
        self,
        ctx: _Context,
        target: str | None,
        *,
        primer: _Primer,
        priming: bool = False,
    ) -> AgentResult:
        """Ask about one subject, once, and record what came back about itself.

        There is no loop here and no second ask. What used to be a loop is now
        two reports taken off the one result: an agent that said it did not
        finish, and a container that came back over its band. Neither of them
        changes what was written or asks for anything more.

        Dialogue extraction consumes the complete normalized source in one call,
        each authored by the dialogue agent. This runner never extracts,
        repairs, or invents a line.

        The result is returned rather than only recorded, because a roster call
        whose roster is a plan writes no cids and leaves no trace in
        `AgentReport` — the plan lives on the result and nowhere else, and the
        caller is the fan-out that needs it.
        """
        result = await self._call(
            ctx, target, self._ask(ctx.spec, target), primer, priming
        )
        self._report_unfinished(ctx, target, result)
        self._note_band_overage(ctx, target, result)
        return result

    def _report_unfinished(
        self, ctx: _Context, target: str | None, result: AgentResult
    ) -> None:
        """`has_more` on the way back: a fault to surface, never a loop to run.

        The flag used to mean *ask me again*, and this is where the asking
        happened. With the asking gone it means the only thing an agent can mean
        by it: **I did not finish the job in my role prompt.** Nothing is
        re-asked and nothing is repaired — what it did not cover is not in the
        graph, no later call goes looking for it, and this sentence is the only
        thing standing between that and a namespace that reads complete.

        `agents.runner` has already reported a flag that is not a JSON boolean
        and read it as absent, so what arrives here is a boolean or a fault
        already on the record.
        """
        if not result.has_more:
            return
        subject = f"the call for {target}" if target else "its one call"
        why = (
            "the provider stopped it at the output token ceiling, so the answer "
            "breaks off rather than ending"
            if result.truncated
            else "the answer stopped short of the job in its role prompt"
        )
        ctx.report.problems.append(
            f"{ctx.spec.name}: {subject} did not finish — {why}. No second call was "
            f"made, because there is no second call: one call per target, and the ask "
            f"said so. Whatever it left out is not in the graph and nothing will go "
            f"back for it."
        )

    def _note_band_overage(
        self, ctx: _Context, target: str | None, result: AgentResult
    ) -> None:
        """An authored container that came back over its band, said out loud.

        Recorded and nothing else. **Nothing here trims.** A trimmed container is
        one nobody authored and nobody can debug, and it looks exactly like a
        container that came back the right size — so the over-long answer ships
        as written and this note is what says it did.

        Only an authored container has a ceiling: `_ceiling` returns None for
        every lens, so an index is counted against nothing. That is the same rule
        that used to keep the lens loop uncapped, arrived at from the other side.

        The count is per target, which is what makes it mean what the band says.
        `beat_agent` fans out per scene and its band is beats *in one scene*;
        `scene_agent` runs once and its band is scenes *for the whole piece*.
        """
        if ctx.ceiling is None or not ctx.container_prefix:
            return
        written = [
            cid for cid in result.cid_writes if cid.startswith(ctx.container_prefix)
        ]
        if len(written) <= ctx.ceiling:
            return
        ctx.report.notes.append(
            f"{ctx.spec.name}: wrote {len(written)} {ctx.container_prefix} against a "
            f"band ceiling of {ctx.ceiling}"
            + (f" for {target}" if target else "")
            + ". All of them are in the store — nothing was trimmed and nothing was "
            "dropped. The band is stated in the prompt and held there; this is the "
            "record that the answer went past it."
        )

    def _context_failure(self, ctx: _Context, target: str | None, exc: ContractError) -> None:
        if exc.code not in {'INCOMPLETE_CONTEXT', 'CONTEXT_OVERFLOW'}:
            raise exc
        problem = 'context_preflight: provider_submitted=false; ' + str(exc)
        self.store.record_authoring_preflight_failure(
            run=self.run_id, agent=ctx.spec.name, wave=ctx.spec.wave,
            scope=ctx.scope, target=target, problem=problem,
        )
        ctx.report.problems.append(problem)
        self._emit('call.blocked', wave=ctx.spec.wave, agent=ctx.spec.name,
                   target=target, code=exc.code, provider_submitted=False)
        raise AuthoringWaveFailed(
            f'authoring_incomplete: {ctx.spec.name}:{target or "main"}: {problem}'
        ) from exc

    async def _call(
        self,
        ctx: _Context,
        target: str | None,
        ask: str,
        primer: _Primer,
        priming: bool,
    ) -> AgentResult:
        """One call, assembled and sent inside the concurrency bound.

        The payload is built here rather than by the caller so that a fan-out of
        forty scenes holds `max_concurrency` copies of the source in memory
        rather than forty. Every call assembles its own — reusing
        one object across the fan-out would make the prefix assertion a tautology
        and hide the exact bug it exists to catch.
        """
        primed = await primer.acquire()
        self._emit(
            "call.start", wave=ctx.spec.wave, agent=ctx.spec.name, target=target,
            priming=primed, max_concurrency=self.max_concurrency,
        )
        payload = None
        result = None
        failure = None
        authoring_call = None
        try:
            async with self._sem():
                self._in_flight += 1
                self._peak_in_flight = max(self._peak_in_flight, self._in_flight)
                self._emit(
                    "call.active",
                    wave=ctx.spec.wave,
                    agent=ctx.spec.name,
                    target=target,
                    in_flight=self._in_flight,
                    peak_in_flight=self._peak_in_flight,
                    max_concurrency=self.max_concurrency,
                )
                try:
                    try:
                        payload = self._payload(ctx.spec, target, ask)
                    except ContractError as exc:
                        self._context_failure(ctx, target, exc)
                    temperature = effective_temperature()
                    receipt_hash = work_receipt_hash(
                        spec=ctx.spec,
                        payload=payload,
                        scope=ctx.scope,
                        target=target,
                        temperature=temperature,
                    )
                    reused = self._reuse_complete_receipt(
                        ctx, target, receipt_hash, payload.prefix_hash
                    )
                    if reused is not None:
                        result = reused
                        authoring_call = reused.usage.get('accepted_sequence')
                    else:
                        if ctx.spec.name == "chrono_agent":
                            from storyatom.config import load_config
                            from storyatom.waves.chrono_contract import previous_chrono_response, estimate_chrono_output
                            estimate = estimate_chrono_output(
                                len(registry(self.store, "spk_", scope=ctx.scope)),
                                load_config().openai_max_output_tokens,
                                previous_chrono_response(self.store, ctx.scope),
                            )
                            self._emit("call.output_feasibility", agent=ctx.spec.name, **estimate)
                            if not estimate["fits"]:
                                raise ContractError("CHRONO_OUTPUT_CAPACITY", "/agents/chrono_agent",
                                    "Output contract requires repair before purchase: " + json.dumps(estimate, sort_keys=True))
                        if (ctx.spec.name == 'viewer_agent' and ctx.directory is not None
                                and not self.store._conn.execute("SELECT 1 FROM authoring_calls WHERE project=? AND agent=? AND scope=? AND status='started'",
                                    (self.store.project,ctx.spec.name,ctx.scope or '')).fetchone()):
                            from storyatom.waves.viewer_capacity import estimate_viewer_output
                            from storyatom.config import load_config
                            estimate = estimate_viewer_output(ctx.directory,
                                len(self.store.nodes(scope=ctx.scope, prefix='chr_')),
                                load_config().xai_max_output_tokens)
                            self._emit('call.output_feasibility', agent=ctx.spec.name, **estimate)
                            if estimate['fits_observed_rates'] is False:
                                raise ContractError('VIEWER_OUTPUT_CAPACITY', '/agents/viewer_agent',
                                    'Measured output capacity requires review before purchase: '+json.dumps(estimate,sort_keys=True))
                        from storyatom.llm.submissions import legacy_reconciliation
                        replacement_grant = await legacy_reconciliation(self.store, {
                            'agent':ctx.spec.name, 'scope':ctx.scope or '', 'target':target or '',
                            'receipt_hash':receipt_hash, 'prefix_hash':payload.prefix_hash,
                            'shared_prefix_hash':payload.shared_prefix_hash,
                            'source_revision':digest_text(self.grid.render()) if ctx.spec.name in GLOBAL_SEMANTIC_AGENTS else '',
                        })
                        if replacement_grant is not None:
                            from storyatom.waves.viewer_capacity import reviewed_compact_capacity
                            from storyatom.config import load_config
                            try:
                                estimate = reviewed_compact_capacity(replacement_grant.get('capacity'),
                                    expected_events=len(self.store.nodes(scope=ctx.scope, prefix='chr_')),
                                    ceiling=load_config().xai_max_output_tokens, receipt_hash=receipt_hash,
                                    shared_prefix_hash=payload.shared_prefix_hash)
                            except (ValueError, TypeError) as exc:
                                raise ContractError('VIEWER_OUTPUT_CAPACITY', '/agents/viewer_agent', str(exc)) from exc
                            self._emit('call.output_feasibility', agent=ctx.spec.name, **estimate)
                        authoring_call = self.store.begin_authoring_call(
                            run=self.run_id, agent=ctx.spec.name, wave=ctx.spec.wave,
                            scope=ctx.scope, target=target,
                            receipt_hash=receipt_hash, prefix_hash=payload.prefix_hash,
                            source_revision=digest_text(self.grid.render())
                            if ctx.spec.name in GLOBAL_SEMANTIC_AGENTS else '',
                            **({'replacement_grant':replacement_grant} if replacement_grant is not None else {}),
                        )
                        result = await call_agent(
                            spec=ctx.spec,
                            payload=payload,
                            client=ctx.client,
                            store=self.store,
                            run=self.run_id,
                            scope=ctx.scope,
                            freedom=ctx.freedom,
                            temperature=temperature,
                            retry=self._retry,
                            ledger=self._ledger,
                            call=_call_label(ctx.spec, target),
                            subject=target,
                            client_pool=self.client_pool,
                            authoring_sequence=authoring_call,
                        )
                        self.store.finish_authoring_call(
                            authoring_call, parsed=result.parsed, has_more=result.has_more,
                            blocking_problems=result.blocking_problems,
                            accepted_artifact=accepted_semantic_artifact(self.store, ctx.spec, ctx.scope)
                            if ctx.spec.name in GLOBAL_SEMANTIC_AGENTS else '',
                            usage=result.usage,
                            response_text=result.text,
                        )
                        from storyatom.llm.submissions import complete_submission
                        await complete_submission(self.store, authoring_call)
                finally:
                    self._in_flight = max(0, self._in_flight - 1)
        except BaseException as exc:
            failure = exc
            raise
        finally:
            # Wake waiters on failure without letting them submit new paid work.
            primer.release(primed, failure)

        assert result is not None and payload is not None
        self._assert_prefix(ctx, result, target)
        record = CallRecord(
            agent=ctx.spec.name, wave=ctx.spec.wave, target=target,
            priming=priming or primed, prefix_hash=result.prefix_hash,
            has_more=result.has_more, parsed=result.parsed,
            cid_writes=list(result.cid_writes), patch_writes=list(result.patch_writes),
            problems=list(result.problems), usage=dict(result.usage),
            notes=list(getattr(result, "notes", []) or []),
            blocking_problems=list(result.blocking_problems),
            truncated=bool(result.truncated),
            authoring_sequence=authoring_call,
        )
        ctx.report.calls.append(record)
        ctx.report.problems.extend(result.problems)
        ctx.report.notes.extend(
            f"{ctx.spec.name}:{target or 'main'} — {note}" for note in record.notes
        )
        self._write_artifacts(ctx, payload, result, record)
        self._emit(
            "call.done", wave=ctx.spec.wave, agent=ctx.spec.name, target=target,
            writes=len(record.cid_writes) + len(record.patch_writes),
            has_more=result.has_more, parsed=result.parsed,
            problems=len(result.problems),
            blocking_problems=len(result.blocking_problems),
            in_flight=self._in_flight,
            peak_in_flight=self._peak_in_flight,
            max_concurrency=self.max_concurrency,
        )
        return result

    def _assert_prefix(
        self, ctx: _Context, result: AgentResult, target: str | None
    ) -> None:
        """Behaviour 2. The first hash is the reference; a second one stops the run."""
        if not ctx.report.prefix_hash:
            ctx.report.prefix_hash = result.prefix_hash
            return
        if result.prefix_hash == ctx.report.prefix_hash:
            return
        raise PrefixMismatch(
            f"{ctx.spec.name}: the call for {target or 'the whole source'} "
            f"assembled prefix {result.prefix_hash[:12]}, and this "
            f"fan-out's priming call assembled {ctx.report.prefix_hash[:12]}. Segments "
            f"1..8 must be byte-identical for every call of one fan-out; only 9 and 10 "
            f"may vary. This is a bug in payload assembly and the run stops on it — a "
            f"moving prefix changes nothing about the answers and multiplies the cost "
            f"of every call behind it, with nothing in any artifact to say so."
        )

    # ------------------------------------------------------------------ #
    # Targets
    # ------------------------------------------------------------------ #

    def _resolved(self, spec: AgentSpec) -> AgentSpec:
        """The spec with its scope-dependent fan-out container filled in.

        Resolution, not decision: the scope supplied both containers and
        `fanout_over_for` is the roster's own answer to the question.
        """
        over = fanout_over_for(spec, self.policy)
        if over == spec.fanout_over:
            return spec
        return dataclasses.replace(spec, fanout_over=over)

    def _targets(self, spec: AgentSpec) -> tuple[list[str | None], str]:
        """What this agent is asked about, one entry per fan-out call.

        `None` means the call is about the whole payload rather than one item —
        every shape that is not a fan-out, plus the roster call that precedes one.
        """
        if spec.name in GLOBAL_SEMANTIC_AGENTS and spec.fanout != FANOUT_NONE:
            raise ContractError('INVALID_SEMANTIC_TOPOLOGY', f'/agents/{spec.name}/fanout',
                'Global semantic agents must receive the complete subject once')
        if spec.fanout == FANOUT_NONE:
            return ([None], "")
        if spec.fanout not in (FANOUT_PER_ENTITY, FANOUT_PER_CHUNK):
            raise ContractError('INVALID_FANOUT', f'/agents/{spec.name}/fanout',
                f'Unsupported fanout shape {spec.fanout!r}')
        prefix = spec.fanout_over
        if prefix and prefix not in {'scene_', 'page_', 'beat_', 'frame_', 'panel_', 'clip_', 'cut_'}:
            raise ContractError('INVALID_FANOUT', f'/agents/{spec.name}/fanout_over',
                'Fanout requires an authored production container')
        if not prefix:
            return (
                [],
                f"{spec.name} fans out {spec.fanout} and no container was resolved for "
                f"it. `agents_for` fills this in from the scope for waves 6 and 7; a "
                f"spec that reached here without one cannot be dispatched.",
            )
        nodes = registry(self.store, prefix, scope=self.policy.scope.name)
        if not nodes:
            return (
                [],
                f"{spec.name} fans out one call per {prefix} and nothing is declared in "
                f"{prefix}. No calls were made. Nothing here invents a container to run "
                f"over — the empty namespace is the finding.",
            )
        return ([node.cid for node in nodes], "")

    def _roster_targets(
        self, spec: AgentSpec, report: AgentReport, primed: AgentResult
    ) -> list[str]:
        """What the roster call just declared, and where to read it back from.

        There are two rosters in this system and they are different artifacts, so
        the spec says which an agent has rather than this layer inferring it from
        a name. `location_agent`'s roster **mints**: every row is a `loc_` node,
        and reading them back out of the store rather than out of the response
        keeps this honest about what was actually written. `dlgx_agent`'s roster
        **plans**: its rows are exchanges, nothing in the graph points at one,
        nothing was minted and nothing was stored — so the plan on the result is
        the only place it exists, and it is where the fan-out is read from.
        """
        if spec.roster_emits == ROSTER_PLAN:
            return self._plan_targets(spec, report, primed)

        prefix = spec.fanout_over
        if not prefix:
            report.problems.append(
                f"{spec.name}'s roster declares nodes and no container was resolved to "
                f"read them back out of, so there is nothing to fan out over. That is a "
                f"gap in the roster table, not an answer from the agent."
            )
            return []
        stored = [node.cid for node in registry(self.store, prefix, scope=self.policy.scope.name)]
        declared = self._stash_wrap_debt(spec, primed, prefix)
        cids: list[str] = []
        seen: set[str] = set()
        for cid in stored + declared:
            if cid in seen:
                continue
            seen.add(cid)
            cids.append(cid)
        if not cids:
            report.problems.append(
                f"{spec.name}: the roster call declared nothing in {prefix}, so there "
                f"is nothing to describe. No further calls were made."
            )
        elif not stored and declared:
            report.problems.append(
                f"{spec.name}: the roster call declared {len(declared)} {prefix} "
                f"place(s) that were refused at write because wrap bags were unpaid. "
                f"Those exact ids are now being asked to author the owed interiors "
                f"and exteriors. Nothing here invents a place or a wrap."
            )
        return cids

    def _plan_targets(
        self, spec: AgentSpec, report: AgentReport, primed: AgentResult
    ) -> list[str]:
        """One target per unit the plan declared, labelled in the agent's numbers.

        The rows are rendered into segment 9 here and stashed, because they are
        the one fan-out subject with no node to read back: `_slice` looks a
        normal target up in the store, and there is nothing in the store to look
        an exchange up in. Rendering happens after the roster call has returned
        and before the fan-out opens, so nothing reads a half-written plan.

        This agent's previous plan is dropped first. A runner may be asked to run
        twice, and `exchange 3` is a number in a roster rather than an id — the
        second run's third exchange is a different stretch of source with the
        same label, and a plan left over from the first would silently be sent
        instead of it.
        """
        unit = spec.roster_unit or "unit"
        rows = [row for row in primed.roster if isinstance(row, dict)]
        for key in [key for key in self._plans if key[0] == spec.name]:
            del self._plans[key]
        if not rows:
            report.problems.append(
                f"{spec.name}: the roster call declared no {unit}s, so there is nothing "
                f"to write. No further calls were made. A plan roster is never stored, "
                f"so this report is the only record that it came back empty."
            )
            return []

        targets: list[str] = []
        for index, row in enumerate(rows, start=1):
            label = _plan_label(unit, row, index)
            if (spec.name, label) in self._plans:
                report.problems.append(
                    f"{spec.name}: two roster rows both number themselves {label!r}. "
                    f"The second is not renumbered — nothing here renames an agent's "
                    f"unit — so it was not given a call of its own."
                )
                continue
            self._plans[(spec.name, label)] = _render_plan(unit, rows, row, label)
            targets.append(label)
        return targets

    def _stash_wrap_debt(
        self, spec: AgentSpec, primed: AgentResult, prefix: str
    ) -> list[str]:
        """Keep the roster's declared place ids even when wrap refuse dropped them.

        The per-place call is the request to author the owed interior and
        exterior. The stash is the refused emit. Nothing here writes a wrap.
        """
        for key in [key for key in self._wrap_debt if key[0] == spec.name]:
            del self._wrap_debt[key]
        raw = primed.raw if isinstance(primed.raw, dict) else {}
        nodes = raw.get("nodes")
        if not isinstance(nodes, list):
            return []
        reasons = _wrap_refuse_reasons(primed.problems)
        cids: list[str] = []
        seen: set[str] = set()
        for item in nodes:
            if not isinstance(item, dict):
                continue
            cid = str(item.get("cid") or "").strip()
            if not cid.startswith(prefix) or cid in seen:
                continue
            seen.add(cid)
            reason = reasons.get(cid, "")
            if not reason:
                for problem in primed.problems:
                    if cid in problem and "node refused" in problem:
                        reason = problem
                        break
            self._wrap_debt[(spec.name, cid)] = {"node": item, "reason": reason}
            cids.append(cid)
        return cids

    def _wrap_debt_slice(self, target: str, debt: dict[str, Any]) -> str:
        """Segment 9 for a place the roster declared and the write layer refused."""
        reason = str(debt.get("reason") or "").strip() or (
            "wrap bags required by the declared interior/exterior flags were unpaid"
        )
        node = debt.get("node")
        body = (
            json.dumps(node, ensure_ascii=False, indent=2)
            if isinstance(node, dict)
            else "{}"
        )
        return "\n".join(
            [
                f"## WRAP DEBT — {target}",
                "The roster declared this exact place. The write layer refused the "
                "node because the wrap bags were unpaid. This call is the request to "
                "author the missing interior and exterior. Do not invent a new cid. "
                "Do not drop the flags you already declared. Pay every bag the scale "
                "row and those flags require.",
                "",
                f"Unpaid: {reason}",
                "",
                "Declared node (as the roster emitted it):",
                body,
            ]
        )

    # ------------------------------------------------------------------ #
    # The payload
    # ------------------------------------------------------------------ #

    def _payload(self, spec: AgentSpec, target: str | None, ask: str) -> Payload:
        expansion_run = self.run_id
        if self.policy.runs_expand_prompt() and spec.name != "expand_prompt_agent":
            from storyatom.waves.spec import AGENTS
            expansion = AGENTS["expand_prompt_agent"]
            prior_payload = self._payload(expansion, None, self._ask(expansion, None))
            receipt = self.store.complete_authoring_receipt(agent=expansion.name, scope=None, target=None,
                receipt_hash=work_receipt_hash(spec=expansion, payload=prior_payload, scope=None, target=None))
            if receipt and receipt.get("accepted_artifact") == accepted_semantic_artifact(self.store, expansion, None):
                expansion_run = receipt["run"]
        # Reusing expansion never edits its graph owner/run. Only a matching
        # current-policy receipt permits later agents to read the accepted prose.
        self._expansion_run = expansion_run
        return assembly.build(
            store=self.store,
            grid=self.grid,
            agent=spec,
            policy=self.policy,
            slice_text=self._slice(spec, target),
            ask=ask,
            images=self._image_parts() if spec.reads_images else None,
            role_prompt=self._role_prompt(spec),
            output_mandate=self._output_mandate(spec),
            registries=self._registry_segments(spec),
            expansion_run=expansion_run,
        )

    def _registry_segments(self, spec: AgentSpec) -> list[Segment]:
        """Segments 3..6, assembled once and shared by the whole fan-out.

        Read per call, these move under any agent that writes into a namespace
        its own registries print — and 1..8 is the shared prefix this runner
        stops the run over. `blocking_agent` is exactly that agent: it fans out
        per chunk while patching `position,bearing` onto the `frame_`/`panel_`
        nodes that `the cut so far` serializes, so its first call changed the
        prefix its second call assembled and `_assert_prefix` fired on a comic
        that had authored every page it owed.

        Cached per agent, not per wave: a later agent in the same wave *should*
        see what an earlier one wrote. Only within one fan-out is the prefix
        required to stand still.
        """
        cached = self._registries.get(spec.name)
        if cached is None:
            if spec.name in GLOBAL_SEMANTIC_AGENTS:
                lines = ["# DECLARED SEMANTIC DEPENDENCIES"]
                for prefix in spec.load_bearing:
                    if prefix in {"source", "scope"}:
                        continue
                    if prefix == "exp_" and not self.policy.runs_expand_prompt():
                        continue
                    lines.append(f"## {prefix}")
                    for node in registry(self.store, prefix, scope=self.policy.scope.name):
                        if prefix == "exp_" and (node.stale or (node.run and node.run != getattr(self, "_expansion_run", self.run_id))):
                            continue
                        lines.extend(self._source_body_lines(node))
                cached = [Segment(3, "declared semantic dependencies", "\n".join(lines), "agent")]
            else:
                cached = assembly.registry_segments(
                    self.store, str(spec.wave).strip(), policy=self.policy
                )
            self._registries[spec.name] = cached
        return cached

    def _role_prompt(self, spec: AgentSpec) -> str:
        """Segment 7, once per agent.

        Called with the contract's two arguments and nothing else. The row count
        used to be threaded through here so the resolved run policy could apply
        its source-size lift on a band floor; the policy block is segment 2.5
        now, and `assembly.build` reads the row count off the grid it already
        holds.
        """
        cached = self._role.get(spec.name)
        if cached is None:
            cached = self.prompts.role_prompt(spec.name, self.policy)
            self._role[spec.name] = cached
        return cached

    def _output_mandate(self, spec: AgentSpec) -> str:
        cached = self._mandate.get(spec.name)
        if cached is None:
            cached = self.prompts.output_mandate(spec.name)
            self._mandate[spec.name] = cached
        return cached

    def _slice(self, spec: AgentSpec, target: str | None) -> str:
        """Segment 9 — the one item this call is about, as the store holds it.

        No source rows: segment 2 already carries the whole grid at full width, so
        an agent that wants the coordinates this node claims can read them there.
        Cutting a source excerpt in here would be slicing that ranks, and the
        cheaper of the two options is also the one that judges nothing.

        A plan target is the exception and it is the reason the lookup below is
        not the only one: an exchange has no node, because nothing in the graph
        points at one. Its row was rendered when the plan was read.

        At wave 7 the item is a chunk and the chunk's **frames** come with it.
        See `_chunk_frame_lines`: they are per-call data and they belong here,
        at 9, which is the whole of why segments 1..8 can be byte-identical. Where
        the spec declares a handoff, the **chunk before this one** comes with it
        as well — see `_handoff_lines`.

        And from wave 5 on the item's **ids are resolved beside it**. See
        `_working_set_lines`. Everything that adds here is per-call, so the
        property the paragraph above states is unchanged: nothing this method
        returns reaches segments 1..8.

        The wave-5 fan-out also carries neutral whole-piece frame-guide
        orientation here, ahead of the working set. It is not an authored scene
        allocation, quota, or cap.
        """
        if not target:
            if spec.name == "dialogue_agent":
                return self._identity_working_set()
            if spec.name == "viewer_agent":
                return self._viewer_working_set()
            if spec.name == "states_agent":
                return "\n\n".join(self._states_working_set(node.cid)
                    for node in registry(self.store, "cast_", scope=self.policy.scope.name))
            if spec.name == "faction_agent":
                return self._identity_working_set()
            if spec.name == "presence_agent":
                return self._presence_working_set()
            if spec.name == "chrono_agent":
                return self._chrono_working_set()
            if spec.name == "movement_action_agent":
                return self._movement_working_set()
            return ""
        planned = self._plans.get((spec.name, target))
        if planned is not None:
            return planned
        # By this run's scope, always. The target came out of `registry(...,
        # scope=...)` a moment ago, so reading it back without saying which
        # medium is how a comic call ends up printing a feature's scene into
        # segment 9 — identity is (project, cid, scope) and every medium mints
        # `scene_0001`.
        node = self.store.node(target, scope=self.policy.scope.name)
        if node is None:
            debt = self._wrap_debt.get((spec.name, target))
            if debt:
                return self._wrap_debt_slice(target, debt)
            raise ContractError('INCOMPLETE_CONTEXT', '/target_id',
                f'required subject {target} is not declared in the requested scope')
        lines = self._node_lines(node)
        roots = [node]
        handoff: list[str] = []
        if spec.wave == PATCH_WAVE:
            frames = self._chunk_frames(node)
            lines.append("")
            lines.extend(self._chunk_frame_lines(frames))
            handoff = self._handoff_lines(spec, node)
            # The frames are part of this call's subject, so the ids they carry
            # are part of this call's working set: a `state_tracker_agent` that
            # was handed the frames and not the `state_` entries their subjects
            # name is being asked to pin an appearance it cannot see.
            #
            # The boundary frame is not. It is context for one seam, it belongs
            # to the chunk before this one, and resolving its ids would pull a
            # neighbouring chunk's working set in behind it.
            roots.extend(frames)
        allowance = self._beat_allowance_lines(spec)
        if allowance:
            lines.append("")
            lines.extend(allowance)
        if spec.name == "beat_agent":
            lines.append("")
            lines.extend(self._beat_identity_ledger(roots))
        lines.extend(self._working_set_lines(spec, roots))
        if handoff:
            # Last inside segment 9, which is where the role prompts say it is:
            # the cut into this chunk sits closest to the anchor and the ask.
            lines.append("")
            lines.extend(handoff)
        return "\n".join(lines)

    def _viewer_working_set(self) -> str:
        """One complete authored chronology for the global audience lens."""
        lines = ["## COMPLETE VIEWER EVENT SET",
                 "Cover every authored event exactly once in story order. Begin with empty audience knowledge."]
        for node in self._chrono_events():
            lines.extend(self._node_lines(node))
        return "\n".join(lines)

    def _assert_viewer_coverage(self, report: AgentReport) -> None:
        """Fail closed if the union of accepted vw_ nodes misses authored events."""
        scope = self.policy.scope.name
        events = {node.cid for node in self._chrono_events()}
        covered: set[str] = set()
        for node in registry(self.store, "vw_", scope=scope):
            event = (getattr(node, "fields", None) or {}).get("chr_id")
            if isinstance(event, str) and event:
                covered.add(event)
        missing = sorted(events - covered)
        if missing:
            problem = "viewer_agent: union omits assigned events: " + ", ".join(missing)
            report.problems.append(problem)
            if report.calls:
                report.calls[-1].problems.append(problem)
                report.calls[-1].blocking_problems.append(problem)

    def _chrono_events(self):
        return ordered_chrono_events(self.store, scope=self.policy.scope.name)

    def _reuse_complete_receipt(
        self, ctx: _Context, target: str | None, receipt_hash: str, prefix_hash: str
    ) -> AgentResult | None:
        if ctx.spec.name not in GLOBAL_SEMANTIC_AGENTS:
            return None
        found = self.store.complete_authoring_receipt(
            agent=ctx.spec.name, scope=ctx.scope, target=target, receipt_hash=receipt_hash
        )
        if found is None:
            return None
        if found.get('accepted_artifact') != accepted_semantic_artifact(self.store, ctx.spec, ctx.scope):
            return None
        return AgentResult(
            [],
            {},
            {
                "agent": ctx.spec.name,
                "wave": ctx.spec.wave,
                "tier": ctx.spec.model,
                "finish_reason": "receipt_reuse",
                "accepted_sequence": found['sequence'],
                "prefix_hash": prefix_hash,
            },
            prefix_hash,
            False,
            "",
            True,
            [],
            0,
            [],
            [],
            False,
            ["receipt_reuse"],
            [],
        )

    def _identity_working_set(self) -> str:
        """Keep the complete canonical body roster beside identity-bearing asks."""
        lines = [
            "## EXACT BODY IDENTITIES",
            "Copy these stored IDs byte-for-byte in speaker, addressee and member "
            "references. cast_, xtr_ and crd_ are distinct identities, not "
            "interchangeable prefixes. Never promote or re-slug a reference.",
        ]
        for prefix in ("cast_", "xtr_", "crd_"):
            for node in registry(self.store, prefix, scope=self.policy.scope.name):
                lines.extend(self._source_body_lines(node))
        return "\n".join(lines)

    def _presence_working_set(self) -> str:
        """Repeat the exact roster and scoped index next to presence's ask.

        Presence is a whole-scope patch call, so it has no ordinary fan-out target and
        historically received no segment-9 slice. The canonical roster and chrono index
        existed in the shared registries, but hundreds of thousands of characters away
        from the ask; a live call returned an empty patch list for a non-empty roster.

        Source body fields are repeated unchanged. Presence's own downstream
        assignment fields are outputs, not inputs to this whole-scope call.
        """
        scope = self.policy.scope.name
        roster = [
            node
            for prefix in ("xtr_", "crd_")
            for node in registry(self.store, prefix, scope=scope)
        ]
        events = self._chrono_events()
        lines = [
            "## EXACT PRESENCE WORKING SET",
            "",
            f"Canonical roster ({len(roster)}):",
        ]
        if roster:
            for node in roster:
                lines.extend(self._source_body_lines(node))
                lines.append("")
        else:
            lines.append("(empty)")
            lines.append("")
        lines.append(f"Scoped chrono index ({len(events)}):")
        for node in events:
            lines.extend(self._node_lines(node))
            lines.append("")
        return "\n".join(lines).rstrip()

    def _chrono_working_set(self) -> str:
        """Repeat exact identity and speech-tag registries beside Chrono's ask.

        Source fields and IDs are unchanged. Later Presence assignments are not
        source identity inputs to Chrono.
        """
        from storyatom.package.speech_tags import speech_tags_for_dialogue

        scope = self.policy.scope.name
        expanded = None
        if self.policy.runs_expand_prompt():
            candidate = self.store.node("exp_main")
            run = getattr(self, "_expansion_run", self.run_id) or ""
            if candidate is not None and (
                not run or not candidate.run or candidate.run == run
            ):
                expanded = candidate
        identities = [
            node
            for prefix in (
                "cast_", "xtr_", "crd_", "loc_", "subloc_", "prop_", "mode_",
            )
            for node in registry(self.store, prefix, scope=scope)
        ]
        spaces = registry(self.store, "cho_", scope=scope)
        speech_tags = registry(self.store, "spk_", scope=scope)
        if not speech_tags:
            # Tests and legacy graphs may call chrono before mechanical chunking.
            speech_tags = [
                tag
                for parent in registry(self.store, "dlg_", scope=scope)
                for tag_id in speech_tags_for_dialogue(self.store, parent.cid)
                if (tag := self.store.node(tag_id, scope=scope) or self.store.node(tag_id))
                is not None
            ]
        lines = [
            "## EXACT CHRONO HANDOFF",
            "Stored ids and fields below are immutable authored vocabulary. Copy ids "
            "exactly; never re-prefix, promote, merge, rename, or repair them.",
            "",
        ]
        if expanded is not None and ((expanded.body or "").strip() or expanded.fields):
            lines.append("Expanded story (exp_main):")
            lines.extend(self._node_lines(expanded))
            lines.append("")
        lines.append(f"Spatial snapshots — cho_ is place/path authority ({len(spaces)}):")
        if spaces:
            for node in spaces:
                lines.extend(self._node_lines(node))
                lines.append("")
        else:
            lines.extend(["(empty)", ""])
        lines.append(f"Canonical entity identities ({len(identities)}):")
        if identities:
            for node in identities:
                lines.extend(self._source_body_lines(node))
                lines.append("")
        else:
            lines.extend(["(empty)", ""])
        lines.append(f"Complete speech-tag registry ({len(speech_tags)}):")
        if speech_tags:
            for node in speech_tags:
                lines.extend(self._node_lines(node))
                lines.append("")
        else:
            lines.append("(empty)")
        lines.extend(
            [
                "",
                "Required speech-tag claim checklist (copy each id exactly once):",
                *[
                    f"  {node.cid} parent={node.fields.get('parent')} "
                    f"chunk={node.fields.get('chunk_index')}/{node.fields.get('chunk_count')}"
                    for node in speech_tags
                ],
                "",
                "Closure obligation: every spk_ id printed above must occur exactly "
                "once across the chrono index's dialogue[] fields. Give each spk_ "
                "its own dedicated chr_ whose line describes the parallel "
                "happening while those words are spoken. Distinct spk_ records remain "
                "distinct claims even when their parent dlg_ extents overlap; never "
                "place two spk_ on one chr_, and never place a parent dlg_ id.",
            ]
        )
        return "\n".join(lines).rstrip()

    def _movement_working_set(self) -> str:
        """Repeat cho_ spatial snapshots beside Movement's ask.

        Movement already receives chr_ in the shared registries. This is
        mechanical proximity for the place/path authority those happenings
        must not silently overwrite.
        """
        scope = self.policy.scope.name
        spaces = registry(self.store, "cho_", scope=scope)
        lines = [
            "## EXACT MOVEMENT HANDOFF",
            "cho_ is spatial authority for place and path. Copy ids exactly.",
            "",
            f"Spatial snapshots ({len(spaces)}):",
        ]
        if spaces:
            for node in spaces:
                lines.extend(self._node_lines(node))
                lines.append("")
        else:
            lines.append("(empty)")
        return "\n".join(lines).rstrip()

    def _beat_identity_ledger(self, roots: list[Any]) -> list[str]:
        """Exact authored production identities beside each beat call.

        Beat authors composite pointers but owns none of their component
        namespaces. This repeats every eligible stored identity without ranking
        or filtering fields, so the agent copies rather than reconstructs ids.
        """
        scope = self.policy.scope.name
        nodes = [
            node
            for prefix in (
                "cast_", "age_", "state_", "xtr_", "crd_", "loc_", "subloc_",
                "prop_", "mode_",
            )
            for node in registry(self.store, prefix, scope=scope)
        ]
        events: list[Any] = []
        event_ids = {
            value
            for root in roots
            for value in (
                (getattr(root, "fields", {}) or {}).get("showcase_chr_ids")
                or (getattr(root, "fields", {}) or {}).get("events", [])
            )
            if isinstance(value, str) and value.startswith("chr_")
        }
        for cid in sorted(event_ids):
            node = self.store.node(cid, scope=scope) or self.store.node(cid)
            if node is not None:
                events.append(node)
        state_nodes = [node for node in nodes if node.cid.startswith("state_")]
        lines = [
            f"## EXACT AUTHORED IDENTITY LEDGER — {len(nodes)} nodes",
            "Copy only ids printed below. An absent state, prop, mode, location, age, "
            "extra, or crowd remains absent; never mint a plausible production binding.",
            "Every stored field is repeated unchanged. In particular, state event/age "
            "bindings and prop-mode ownership are authored truth, not suggestions.",
            "",
        ]
        lines.append("Exact applicable wardrobe states for this scene:")
        for event in events:
            cast_ids = [
                value
                for value in (event.fields.get("participants") or [])
                if isinstance(value, str) and value.startswith("cast_")
            ]
            for cast_id in cast_ids:
                matches = [
                    state.cid
                    for state in state_nodes
                    if state.fields.get("cast_id") == cast_id
                    and event.cid in (state.fields.get("applies") or [])
                ]
                lines.append(
                    f"  {event.cid} + {cast_id} -> "
                    + (", ".join(matches) if matches else "(none authored; expose gap)")
                )
        lines.append("")
        if not nodes:
            lines.append("(empty)")
            return lines
        for node in nodes:
            lines.extend(self._node_lines(node))
            lines.append("")
        return lines

    def _frame_view_ledger(self, scene_id: str) -> str:
        """Repeat exact authored location view cells for one frame call.

        This is a mechanical join from scene -> beat -> evt -> location. It
        ranks and selects nothing; the frame agent receives the complete set of
        authored view ids and remains responsible for choosing one exact cell.
        """
        scope = self.policy.scope.name
        beats = [
            node for node in registry(self.store, "beat_", scope=scope)
            if node.fields.get("scene_id") == scene_id
        ]
        event_ids = [
            event_id for beat in beats for event_id in (beat.fields.get("events") or [])
            if isinstance(event_id, str) and event_id.startswith("evt_")
        ]
        lines = ["## EXACT EVENT LOCATION VIEW LEDGER"]
        for event_id in event_ids:
            event = self.store.node(event_id, scope=scope) or self.store.node(event_id)
            location_id = str(event.fields.get("location") or "") if event else ""
            location = (
                self.store.node(location_id, scope=scope) or self.store.node(location_id)
                if location_id else None
            )
            authored: list[str] = []
            if location is not None:
                for family, prefix in (("orbital", "orb"), ("radial", "rad")):
                    wrap = location.fields.get(family)
                    if isinstance(wrap, dict):
                        authored.extend(f"{prefix}_{key}" for key in wrap)
            lines.append(
                f"  {event_id} -> {location_id or '(missing location)'} -> "
                + (", ".join(authored) if authored else "(no authored view cells)")
            )
        return "\n".join(lines)

    def _states_working_set(self, cast_id: str) -> str:
        """One cast's exact age and appearance events beside its state ask."""
        scope = self.policy.scope.name
        cast_node = self.store.node(cast_id, scope=scope) or self.store.node(cast_id)
        age_ids = set()
        if cast_node is not None:
            age_ids = {
                value
                for value in cast_node.fields.get("ages") or []
                if isinstance(value, str) and value.startswith("age_")
            }
        identities = [cast_node] if cast_node is not None else []
        identities.extend(
            node
            for node in registry(self.store, "age_", scope=scope)
            if node.cid in age_ids
        )
        events = [
            node
            for node in registry(self.store, "chr_", scope=scope)
            if cast_id in (node.fields.get("participants") or [])
        ]
        lines = [
            "## EXACT STATE COVERAGE WORKING SET",
            "Copy identity and event ids exactly. Author wardrobe/state semantics; do "
            "not rename ids, and do not leave a cast/event appearance for downstream "
            "code to infer.",
            "",
            f"Exact subject: {cast_id}",
            f"Cast and authored ages ({len(identities)}):",
        ]
        for node in identities:
            lines.extend(self._node_lines(node))
            lines.append("")
        lines.append(f"Scoped chrono events ({len(events)}):")
        for node in events:
            lines.extend(self._node_lines(node))
            lines.append("")
        lines.append("Required featured cast/event wardrobe pairs:")
        for event in events:
            lines.append(f"  {event.cid} + {cast_id}")
        lines.append("Exact declared props for carried[]; copy IDs, never invent an undeclared prop reference:")
        for node in registry(self.store, "prop_", scope=scope):
            lines.extend(self._node_lines(node))
        return "\n".join(lines).rstrip()

    def _beat_allowance_lines(self, spec: AgentSpec) -> list[str]:
        """Empty: frame budget seats only on ``scene_agent``.

        Kept as a hook so wave-5 assembly still has one place to refuse restating
        the whole-piece guide. Beat calls read ``showcase_chr_ids[]`` instead.
        """
        del spec
        return []

    def _wave4_container_count(self) -> int:
        """How many containers wave 4 actually made, read back out of the store."""
        container = getattr(self.policy.scope, "wave4_container", "")
        if not container:
            return 0
        return len(
            registry(self.store, f"{container}_", scope=self.policy.scope.name)
        )

    def _working_set_lines(self, spec: AgentSpec, roots: list[Any]) -> list[str]:
        """The ids the slice names, resolved — segment 9, and only segment 9.

        The gap this closes was verified rather than suspected.
        `frame_agent`'s role prompt tells the agent segment 9 holds "its events
        in order, and for each one its beat, its `mov_`, its `spk_`
        ids"; the segment held the `scene_` record and its id lists, and the
        objects behind those ids sat a hundred and forty thousand characters
        earlier, in segments 5 and 6. The agent could reach them. It had to
        retrieve them from the far end of its own context first, on every call,
        while composing.

        Restricted to the waves whose fan-out unit is a container the agent
        composes *inside* — 5, 6 and 7. That is a property of the wave and it is
        written as one: waves 2 through 3.5 fan out over an entity that IS the
        subject, and their prompts promise segment 9 exactly what it already
        holds, so a working set there would be payload nobody asked for.

        `AgentSpec.load_bearing` is the bound, which is what finally makes it
        operative: it is Context Assembly §2 transcribed, and until this it was
        advisory — `assembly.build` supplies registries by wave and nothing
        consulted the column.
        """
        if spec.wave not in WORKING_SET_WAVES:
            return []
        # Wave 7 withholds sibling patch fields from the join. Wave 9 needs
        # living-world/sound context on frames (atmosphere + sfx already landed).
        exclude = patch_targets_for(self.policy)
        withhold: tuple[str, ...] = PATCH_FIELDS
        prefixes = working_set.prefixes_for(
            spec.load_bearing, exclude=exclude
        )
        if not prefixes:
            return []
        found = working_set.resolve(
            self.store,
            roots,
            prefixes=prefixes,
            scope=self.policy.scope.name,
            # The same fields `_node_lines` withholds from a wave-7 frame. A join
            # that read them would seed itself from whichever sibling lens had
            # landed, and this call is told it cannot see its siblings.
            withhold=withhold,
            # Presence is resolved from `applies[]` by the call that composes the
            # picture, and inherited from `subjects[]` by every call after it.
            # A wave-7 lens or a wave-9 clip planner that walked the relation
            # again would be restaging a scene wave 6 already staged, and would
            # disagree with it exactly where the composition made a decision.
            applicable_hop=spec.composes_pictures,
        )
        if found.unresolved:
            raise ContractError('INCOMPLETE_CONTEXT', '/unresolved_required_ids',
                'required IDs are not loaded in the requested scope: '+', '.join(found.unresolved))
        if not found.nodes:
            return []
        lines = [
            "",
            f"## YOUR WORKING SET — {len(found.nodes)} nodes, resolved from the ids above",
            "The same objects the registries above carry, joined on the ids this "
            "slice names. Nothing here was ranked, shortened or chosen for "
            "relevance; nothing here is new. Read them here rather than finding "
            "them again.",
        ]
        lines.append("")
        for node in found.nodes:
            lines.extend(self._node_lines(node))
            lines.append("")
        return lines

    def _source_body_lines(self, node: Any) -> list[str]:
        """Pre-presence authors read body identity, never later assignments.

        Wave 3.5's Presence patches must not invalidate earlier requests or its
        concurrent siblings. The fields remain in the Store and in downstream
        production context; genuine changes to body identity still invalidate.
        """
        held = ('applies', 'applies_by_scope') if node.cid.startswith(AGENTS['presence_agent'].patch_targets) else ()
        return self._node_lines(node, withhold=held)

    def _node_lines(self, node: Any, *, withhold: Sequence[str] = ()) -> list[str]:
        """One node, as the store holds it: its id, its fields, its edges.

        `withhold` drops named fields from the rendering, and it is used for one
        thing: a wave-7 slice shows a frame **as wave 6 composed it**. Three
        sibling lenses are patching those same nodes right now, so whether any of
        their writes has landed by the time this call is assembled is a fact
        about the scheduler rather than about the graph. Carrying them would hand
        an agent that is told it is blind to its siblings a partial,
        unreproducible view of precisely their output — and would make one
        chunk's slice depend on which other chunk happened to answer first.

        Nothing is deleted and nothing is judged. The store holds every one of
        those fields; this call is not shown them.

        **An audit field is withheld on every call, without being named.**
        `canon.is_audit_field` is the declaration and `context/registries.py`
        applies the same rule to segments 3..6, so a `chr_` node reads the same
        way wherever a payload renders it — the alternative is one surface
        forwarding `grain_check` and the other not, which is a difference nobody
        would find until a lens started composing against a number about a sweep.
        It is not passed through `withhold` because `withhold` is a caller's
        per-call decision about a specific scheduling hazard, and this is a
        protocol fact about what the field *is*. The names are printed once per
        namespace in segment 5, which every wave that renders a working set also
        carries, so nothing here is silent that the payload does not already say.
        """
        lines: list[str] = [node.cid]
        held = set(withhold)
        for key, value in node.fields.items():
            name = str(key)
            if name in held or canon.is_audit_field(name):
                continue
            lines.extend(_field_lines(name, value))
        if node.body:
            lines.extend(_field_lines("body", node.body))
        for edge in self.store.edges_from(node.cid):
            span = "" if edge.span is None else f" (r{edge.span[0]:04d}-r{edge.span[1]:04d})"
            lines.append(f"  {edge.type}: {edge.to_cid}{span}")
        return lines

    def _chunk_frames(self, chunk: Any) -> list[Any]:
        """This chunk's pictures (frames or panels), in delivery order.

        Film/trailer: `frame_` joined via `evt_id` (unit the frame draws).
        Comic no-frame: `panel_` owned by the page chunk (`page_id` / owner id).

        One lookup for both patch subjects and working-set seeds.
        """
        targets = patch_targets_for(self.policy)
        scope = self.policy.scope.name

        # Comic: panels are the pictures; each names its page.
        if targets == ("panel_",):
            pictures: list[Any] = []
            for node in registry(self.store, "panel_", scope=scope):
                page_id = str(node.fields.get("page_id") or "")
                if page_id == chunk.cid or chunk.cid in _ids_in(node):
                    pictures.append(node)
            return sorted(pictures, key=_authored_picture_order)

        units = _ids_in(chunk)
        held = self.policy.scope.wave5_container
        if held:
            for node in registry(self.store, f"{held}_", scope=scope):
                if chunk.cid in _ids_in(node):
                    units |= _ids_in(node)

        pictures = [
            node
            for prefix in targets
            for node in registry(self.store, prefix, scope=scope)
            if str(node.fields.get(FRAME_UNIT_FIELD, "")) in units
        ]
        return sorted(pictures, key=_authored_picture_order)

    def _chunk_frame_lines(self, frames: list[Any]) -> list[str]:
        """The chunk's frames, in delivery order — segment 9, and only segment 9.

        Context Assembly §2 makes *the chunk's frames* the load-bearing input of
        all four wave-7 lenses, and every one of their role prompts promises them
        at segment 9. Nothing was carrying them. `frame_` is deliberately absent
        from the registries at segments 3..6 — it is the largest namespace in the
        system and it is per-chunk data — so a lens was reaching the wire having
        been told to patch frames and handed only the `scene_` it fans out over.
        The live run shows what that costs: `sfx_agent` patched `scene_0001`,
        `scene_` rides in segment 6, and the next chunk's call hashed a prefix
        that had moved under it. The frames go here, where a per-call slice
        belongs, and segments 1..8 stop depending on what the fan-out has written
        so far.
        """
        targets = patch_targets_for(self.policy)
        kind = "panels" if targets == ("panel_",) else "frames"
        author = "panel_agent" if kind == "panels" else "frame_agent"
        if not frames:
            # Said out loud for the same reason an empty registry is: a lens told
            # to patch pictures and shown nothing needs to know that the picture
            # wave wrote none for this chunk, not conclude that its subject is
            # the chunk.
            return [
                f"## THIS CHUNK'S {kind.upper()} — none",
                f"  (no {' or '.join(targets)} node for this chunk. "
                f"{author} composed none, or none match this container. Patch nothing.)",
            ]
        lines = [
            f"## THIS CHUNK'S {kind.upper()} — {len(frames)}, in delivery order",
            "These are what you patch, and the only nodes you may patch.",
            f"  (Each one as {author} composed it. Every field the wave-7 lenses write — "
            f"{', '.join(PATCH_FIELDS)} — is withheld: sibling lenses are "
            f"writing them right now, so which of their writes had landed when this call "
            f"was assembled would be an accident of scheduling rather than a fact "
            f"about the piece. You are blind to your siblings here as everywhere.)",
            "",
        ]
        lines.extend(self._shot_tour_lines(frames))
        for frame in frames:
            lines.extend(self._node_lines(frame, withhold=PATCH_FIELDS))
            lines.append("")
        return lines

    def _shot_tour_lines(self, frames: list[Any]) -> list[str]:
        """Compact camera path — the index a solver reads before the full frames.

        Wave-7 blocking is told the shot list is a path, not a caption list.
        Dumping fourteen full frames first buries `view` / `shot` / `motion_phase`
        inside paragraphs. One line per picture puts the tour where the lens
        starts. Atmosphere and sfx get the same index for free; it is the same
        frames they already hold, not new data.
        """
        lines = [
            "## SHOT TOUR — camera path, read this first",
            "  order  id  place  view  shot  angle  motion_phase  | who the rectangle names",
            "  A change of view is a camera move. A change of shot is a crop. "
            "Bodies stay unless a mov_ or the source moved them. "
            "The wrap line under each shot is what that view actually faces — "
            "ground the visible story in that slice, do not invent a generic room.",
        ]
        for index, frame in enumerate(frames, start=1):
            fields = getattr(frame, "fields", None) or {}
            subjects = fields.get("subjects") or []
            if isinstance(subjects, str):
                who = subjects
            else:
                who = ", ".join(str(item) for item in subjects) or "—"
            place = str(fields.get("location") or "—")
            view = str(fields.get("view") or "—")
            lines.append(
                "  "
                + "  ".join(
                    [
                        str(index),
                        str(getattr(frame, "cid", "") or "—"),
                        place,
                        view,
                        str(fields.get("shot") or "—"),
                        str(fields.get("angle") or "—"),
                        str(fields.get("motion_phase") or "—"),
                        "|",
                        who,
                    ]
                )
            )
            wrap_line = self._wrap_slice_for_view(place, view)
            if wrap_line:
                lines.append(f"     wrap: {wrap_line}")
        lines.append("")
        return lines

    def _wrap_slice_for_view(self, place: str, view: str) -> str:
        """The wrap prose this view faces — the environment in front of the lens.

        Blocking has to *see* the whole room so what it writes about this crop
        is that room, not a generic interior. The tour carries the facing slice
        next to the shot so the agent does not have to hunt the working set.
        Missing place, missing wrap, or a token the place does not declare
        returns empty — nothing is invented to fill the line.
        """
        token = (view or "").strip().lower()
        if token.startswith("orb_"):
            family, degrees = "orbital", token[4:]
        elif token.startswith("rad_"):
            family, degrees = "radial", token[4:]
        else:
            return ""
        cid = (place or "").strip()
        if not cid or cid == "—":
            return ""
        scope = getattr(getattr(self, "policy", None), "scope", None)
        scope_name = getattr(scope, "name", None)
        node = None
        if scope_name:
            node = self.store.node(cid, scope=scope_name)
        if node is None:
            node = self.store.node(cid)
        if node is None:
            return ""
        wrap = (getattr(node, "fields", None) or {}).get(family)
        if isinstance(wrap, str):
            try:
                wrap = json.loads(wrap)
            except json.JSONDecodeError:
                return ""
        if not isinstance(wrap, dict):
            return ""
        prose = wrap.get(degrees) or wrap.get(degrees.zfill(3))
        if not prose:
            return ""
        return f"{family} {degrees} — {prose}"

    def _handoff_lines(self, spec: AgentSpec, chunk: Any) -> list[str]:
        """What the chunk before this one hands this call — segment 9, per spec.

        The second axis, rendered. Field ownership said three lenses may write at
        once; it never said anything about one of them needing another chunk's
        answer, and three role prompts were promising material the slice builder
        did not carry. `AgentSpec.chunk_handoff` is what each lens actually gets:

        - `none` — nothing, and the role prompt says nothing arrives. That is the
          honest shape for `sfx_agent` and `atmosphere_agent`, and it is why
          `continuity_from` is gone rather than left as a field to guess at.
        - `boundary_frame` — the previous chunk's last frame as **wave 6**
          composed it. A chunk boundary is a cut, and the frame either side of it
          is the one pair a per-chunk lens cannot check. This costs no ordering:
          every frame existed before wave 7 opened.
        - `exit_state` — the same frame, **plus this lens's own field on it**,
          which is the closing state the predecessor call wrote. That one is a
          call's answer rather than an earlier wave's material, so the fan-out is
          chained to make it true.

        The previous chunk is the one before this one in the registry, which is
        delivery order: a chunk's cid is its ordinal, zero-padded, so cid order is
        the order the viewer meets them in. The first chunk has no predecessor and
        is told so — an opening with nothing before it is a fact, not a gap.
        """
        if spec.chunk_handoff == HANDOFF_NONE:
            return []
        previous = self._previous_chunk(spec, chunk)
        if previous is None:
            return [
                "## THE CHUNK BEFORE YOURS — none",
                "  (yours is the first chunk of the piece. Nothing precedes it, so "
                "nothing is inherited and nothing was lost. Open from the "
                "registries.)",
            ]
        frames = self._chunk_frames(previous)
        if not frames:
            return [
                f"## THE CHUNK BEFORE YOURS — {previous.cid}, and it has no frames",
                "  (wave 6 composed none for it. There is no boundary frame to "
                "read the cut into your chunk against, and nothing was inherited. "
                "Say so rather than assuming continuity across it.)",
            ]
        boundary = frames[-1]
        # Everything the three lenses write is withheld, except — for a chained
        # lens — its own field, which is the whole of the declared handoff. The
        # siblings' writes are withheld here for the same reason they are on this
        # chunk's own frames: they are being written now, by calls this one is
        # told it cannot see.
        keep = spec.patch_fields if spec.chunk_handoff == HANDOFF_EXIT_STATE else ()
        withhold = tuple(name for name in PATCH_FIELDS if name not in keep)
        lines = [
            f"## THE CHUNK BEFORE YOURS — {previous.cid}, its last frame",
            "This is the cut into your chunk. You do not patch it and it is not "
            "yours; it is here so the boundary is checkable from inside one call.",
        ]
        if spec.chunk_handoff == HANDOFF_EXIT_STATE:
            lines.append(
                f"  Its `{'`, `'.join(spec.patch_fields)}` is the closing state you "
                f"inherit — written by the call for {previous.cid}, which has already "
                f"returned. Your calls run in chunk order, one after another, so this "
                f"is the real handoff and not a placeholder."
            )
        lines.append(
            f"  Everything else the wave-7 lenses write ({', '.join(withhold)}) is "
            f"withheld: those calls are in flight beside you."
        )
        lines.append("")
        lines.extend(self._node_lines(boundary, withhold=withhold))
        return lines

    def _previous_chunk(self, spec: AgentSpec, chunk: Any) -> Any | None:
        """The chunk immediately before this one, or None where it is the first.

        Read out of the registry rather than tracked across the fan-out, so a
        `run_agent` call made on its own answers the same as one inside a wave.
        The registry's order is the fan-out's order — `_targets` reads the same
        list — which is what makes "the one before it" mean the same thing here
        and in the schedule.
        """
        prefix = spec.fanout_over
        if not prefix:
            return None
        nodes = registry(self.store, prefix, scope=self.policy.scope.name)
        previous = None
        for node in nodes:
            if node.cid == chunk.cid:
                return previous
            previous = node
        return None

    def _ask(self, spec: AgentSpec, target: str | None) -> str:
        """Segment 10 — one line, and it is the only ask this target will get.

        Every branch below is written for a single call, because that is what
        every branch gets. The one that says so out loud is the last: an agent
        with no fan-out has the whole source as its subject, and it is the shape
        that used to be told it would be asked again.

        A fan-out ask also states the **id space this call owns**, because an
        agent blind to its siblings cannot work out for itself which ids are its
        and the run that skipped this sentence lost 142 of 212 frames to it. See
        `_id_space`.
        """
        if spec.name == "viewer_agent":
            return (
                "This is your only call for the complete authored chronology. Use the "
                "chr_ events and supplied narrative, speech and lore registries, not raw "
                "source. Cover every chr_ exactly once in story order with its exact "
                "chr_id and matching vw_ ordinal. Begin with empty audience knowledge "
                "and carry holds through the whole trace. Return one JSON object with "
                "nodes and edges. Partial coverage fails."
            )
        if spec.name == "dialogue_agent":
            source_rows = len(self.grid.rows)
            return (
                "Extract all source-reported speech from the whole coordinate-normalized "
                "source in this single call. Emit dlg_ records in source order with canonical "
                "speaker identities, or explicitly "
                "unresolved speakers. Do not invent or rewrite dialogue, decide chronology, "
                "or author performance. Do not split lines for timing: mechanical spk_ "
                "segmentation follows extraction. For every record, emit source_quote as a "
                "nonempty, unique, contiguous verbatim excerpt from SOURCE that contains all "
                "source material for the delivery and enough surrounding context to locate it "
                "within one file. If attribution interrupts a quoted line, include that "
                "attribution in its original position; every word of `line` must remain verbatim "
                "and in source order within the quote. Preserve "
                "every word, case and punctuation in source_quote; only line-wrap whitespace "
                "may differ. Do not emit extent or source_anchor_receipt: runtime derives both "
                "from the immutable request grid. If a quote repeats, expand its context until "
                "unique. The runtime still checks line words, their order, and speaker identity. "
                f"The original source grid has exactly {source_rows} rows; coordinates are "
                "runtime-owned. This request uses storyatom.source_anchor/v1; follow this "
                "versioned contract."
            )
        ask_prefix = ""
        freedom_tier = getattr(getattr(self.policy, "freedom", None), "tier", "")
        if freedom_tier == "creative":
            if spec.name == "chrono_agent":
                ask_prefix = (
                    "CREATIVE STORY AUTHORSHIP IS YOUR PRIMARY TASK FOR THIS CALL. "
                    "The source is the seed, not the finished event list. Design a "
                    "complete larger story this scope can carry — people wanting "
                    "things under pressure, choosing, paying for it — then write that "
                    "story as the event list. Covering every source row is the floor, "
                    "not the piece. Most of a short seed's index should be "
                    "graph-authored hours the seed never narrated "
                    "(warrant + authored_from). Do not split one seed sentence into "
                    "two source-backed events to look bigger. Never fake a source coordinate or a "
                    "dialogue id. If a commissioned size is in this payload, write "
                    "toward that many distinct happenings.\n\n"
                )
            elif spec.name == "dlgx_agent":
                if target:
                    ask_prefix = (
                        "CREATIVE SCRIPT AUTHORSHIP IS YOUR PRIMARY TASK FOR THIS CALL. "
                        "Write the complete playable dialogue this exchange needs — the "
                        "bargain, the refusal, the turn, the cost. Source dlg_ lines are "
                        "protected evidence, not a ceiling. Stay on the supplied people, "
                        "relationships, and voice. Do not invent a new event or entity, "
                        "and never fake source evidence.\n\n"
                    )
                else:
                    ask_prefix = (
                        "CREATIVE SCRIPT AUTHORSHIP IS YOUR PRIMARY TASK FOR THIS CALL. "
                        "Plan the spoken script across the whole authored story, not only "
                        "the moments that already have source lines. Roster every exchange "
                        "that needs refining, filling, or invention so the piece can be "
                        "performed at this scope. How many lines the source quoted is not "
                        "a quota or a ceiling.\n\n"
                    )
        elif freedom_tier == "balanced":
            if spec.name == "chrono_agent":
                ask_prefix = (
                    "BALANCED FAITHFUL FULFILLMENT IS YOUR PRIMARY TASK FOR THIS CALL. "
                    "Preserve the source's identity, central causality, established "
                    "characters, and major outcomes while completing what that same "
                    "story implies or skips: connective choices, preparation, pressure, "
                    "relationship development, aftermath, consequences, and earned "
                    "payoffs. Source coverage is the floor, not the whole outline, but "
                    "do not replace the story with a more novel one. Source-backed "
                    "events keep honest source ranges and exact dlg_ claims; graph-authored "
                    "fulfillment events carry honest upstream graph "
                    "provenance.\n\n"
                )
            elif spec.name == "dlgx_agent":
                if target:
                    ask_prefix = (
                        "BALANCED FAITHFUL FULFILLMENT IS YOUR PRIMARY TASK FOR THIS "
                        "CALL. Complete this exact canonical exchange wherever the "
                        "source summarized, implied, or skipped words needed to perform "
                        "its existing dramatic action. Preserve protected dlg_ lines, "
                        "story identity, established intent, and outcome; deepen rather "
                        "than replace them, and never fabricate source evidence.\n\n"
                    )
                else:
                    ask_prefix = (
                        "BALANCED FAITHFUL FULFILLMENT IS YOUR PRIMARY TASK FOR THIS "
                        "CALL. Roster the canonical exchanges whose existing story action "
                        "needs faithful completion, not only exchanges already containing "
                        "source dlg_. Fill implied or summarized verbal action without "
                        "changing which story is being told.\n\n"
                    )

        if spec.name == "states_agent":
            return (
                "Author the complete transient appearance registry for all cast now. Enumerate every "
                "(chr_, cast_) pair in the EXACT STATE COVERAGE WORKING SET and make "
                "each resolve to exactly one wardrobe-base state for the exact authored "
                "age; reuse a state's applies[] across unchanged events, author changes "
                "semantically, and leave no pair for later code to infer. State content "
                "is transient dress/surface only: never repeat or rewrite face, build, "
                "physiology, species, permanent hair, permanent marks, or permanent "
                "coloring from prose. `condition` is only an event-caused temporary "
                "change; when none exists, omit it or leave it empty rather than filling "
                "it with baseline body, posture, gait, face, skin, eyes, or build. "
                "Garment fit never licenses body description. Mint nothing outside "
                "state_/state_trigger_. This "
                "is the only call for the whole cast. Every emitted state must name "
                "its exact canonical cast owner."
            )
        if spec.name == "chrono_agent" and target is None:
            speech_count = len(registry(self.store, "spk_", scope=self.policy.scope.name))
            source_rows = len(self.grid.rows)
            return ask_prefix + (
                "Author the complete chronological event index and then reconcile it "
                "against the Required speech-tag claim checklist beside this ask. Every "
                "listed spk_ speech tag must occur exactly once across "
                "chr_.dialogue[] at its source-time event; emit no duplicate, unknown, "
                f"or omitted claim. The dialogue[] arrays must contain exactly "
                f"{speech_count} total spk_ entries because the mechanical speech-tag "
                "registry contains that many distinct ids. Overlapping parent extents do "
                "not merge records: preserve every distinct spk_ id and give each its own "
                "dedicated chr_ with a parallel-happening line. Use every entity id with its exact "
                "declared prefix and spelling. This is your only call; there is no "
                "second one, and no code repairs the answer. "
                f"The source grid has exactly {source_rows} rows; source-backed extents "
                f"must cite original rows from 1 through {source_rows}. Worked example "
                "coordinates are illustrative; do not invent, shift, or clamp a range."
            )
        if spec.name == "scene_agent" and target is None:
            if self.policy.frame_budget > 0:
                if freedom_tier == "creative":
                    showcase = (
                        f"The submitted whole-piece guide is {self.policy.frame_budget} "
                        "frames. Chrono should already have written a larger story. "
                        "Ground the selection to the budget when you select the chr_ "
                        "into scene.events[] containers: disperse only "
                        f"{self.policy.frame_budget} chr_ in total among the scenes. "
                        "Set showcase_chr_ids[] to an exact copy of each scene's "
                        "events[]. Do not invent chr_ ids. Photographing a thin "
                        "extract from several angles is not a film."
                    )
                else:
                    showcase = (
                        f"The submitted whole-piece guide is {self.policy.frame_budget} "
                        "frames. Skim. Disperse only "
                        f"{self.policy.frame_budget} chr_ in total among the scenes "
                        "and leave connective leftovers unwrapped. Set "
                        "showcase_chr_ids[] to an exact copy of each scene's "
                        "events[]. The number is editorial guidance, not an exact quota."
                    )
            else:
                showcase = (
                    "No frame guide was submitted (auto). Wrap every authored chr_ "
                    "into some scene's events[]. Author showcase_chr_ids[] on each "
                    "scene as an exact copy of that scene's complete events[] list, "
                    "in the same order, so every authored chr_ proceeds to visual planning."
                )
            return (
                "Find the natural story seams and bag the freedom-correct set of "
                "chr_ into scene.events[]; omit, duplicate, rename, and invent none. "
                + showcase
                + " This is your only call; there is no second one, and no code selects "
                "or repairs the answer."
            )
        if target and spec.roster_emits == ROSTER_PLAN:
            # A plan target is not an entity, so it is not asked for as one. The
            # whole roster is in the slice above it because the unit next door is
            # what says where this one ends.
            return ask_prefix + (
                f"Your subject for this call is {target}, in the slice above. Write it "
                f"as one unit and answer for nothing else. The rest of the roster is "
                f"there so this one sits beside it — every other one of them is being "
                f"written right now by a call you cannot see, so do not reference it, "
                f"assume it, or write toward it."
                + _id_space(spec, target)
            )
        if target:
            debt = self._wrap_debt.get((spec.name, target))
            if (
                spec.name == "location_agent"
                and debt
                and self.store.node(target, scope=self.policy.scope.name) is None
            ):
                return (
                    f"Your subject is {target}. The roster declared this exact place "
                    "and the write layer refused it because the wrap bags were unpaid. "
                    "Author the complete node now, including every interior and "
                    "exterior the scale row and the flags require. Do not mint a "
                    "different cid. Do not invent a new place. `has_exterior: true` "
                    "requires `facing` plus six-bearing `orbital{}`. `has_interior: "
                    "true` and `entered: true` requires `entrance` plus six-bearing "
                    "`radial{}`, or entered rooms minted here that carry that wrap. "
                    "A flag without the bag is a failed emit."
                    + _id_space(spec, target)
                )
            if spec.name == "beat_agent":
                return (
                    f"Your subject is {target}. Open every chr_ named in the scene's "
                    "showcase_chr_ids[] and no unselected chr_ into beats/events, without "
                    "inventing or renaming any production identity: every cast/age/state, "
                    "prop/mode, location, extra, and crowd id must be copied exactly from "
                    "the EXACT AUTHORED IDENTITY LEDGER and must be applicable to the "
                    "source chr_. If no applicable authored binding exists, expose the "
                    "gap rather than manufacturing an id. Emit cast_age_state[] and "
                    "prop_state[] only as the structured object arrays mandated by the "
                    "role—never as prose. Before submitting, reconcile ownership in both "
                    "directions: every id in every beat.events[] has exactly one top-level "
                    "evt_ peer, every top-level evt_ is named by exactly one beat, and "
                    "every evt_ carries an explicit belongs_to edge to that exact beat. "
                    "Omitting those edges is an unfinished answer; no code adds them."
                    + _id_space(spec, target)
                )
            if spec.name == "frame_agent":
                return (
                    f"Your subject is {target}. Draw every assigned evt_ at least once "
                    "and name no event outside this chunk. Copy cast_age_state[] and "
                    "prop_state[] only as exact structured rows from the assigned event; "
                    "never rewrite them as prose or substitute another binding. Every "
                    "location and view must be copied from one authored wrap cell on that "
                    "exact location: orb_NNN means the location has a non-null orbital "
                    "map containing key NNN, and rad_NNN means it has a non-null radial "
                    "map containing key NNN. Never use rad_ for an orbital-only exterior "
                    "or orb_ for a radial-only room. Before submitting, reconcile every "
                    "frame against its event binding and exact location wrap; no code "
                    "infers or repairs either. Copy this call's exact assigned container "
                    f"id `{target}` into container_id on every frame and use a consecutive "
                    "one-based delivery_order; never derive ownership from a frame id."
                    + "\n\n"
                    + self._frame_view_ledger(target)
                    + _id_space(spec, target)
                )
            return ask_prefix + (
                f"Your subject for this call is {target}, in the slice above. Answer "
                f"for it and for nothing else. The rest of the registry is context you "
                f"read so this one fits beside it."
                + _id_space(spec, target)
            )
        if spec.fanout == FANOUT_ROSTER_THEN_EACH:
            if spec.roster_emits == ROSTER_PLAN:
                unit = spec.roster_unit or "unit"
                source = (
                    "the complete canonical chr_ story"
                    if ask_prefix and spec.name == "dlgx_agent"
                    else "the source"
                )
                return ask_prefix + (
                    f"This is the roster call, and it is the only one. Declare every "
                    f"{unit} in {source}, with the whole of it in view, and return "
                    f"them under `roster` — a {unit} is a fan-out unit and not a node, "
                    f"so `nodes` is empty here and you mint nothing. Each {unit} you "
                    f"declare will be asked for on its own call after this; each one "
                    f"you leave out will not."
                )
            over = spec.fanout_over or "your namespace"
            return (
                f"This is the roster call, and it is the only one. Declare every {over} "
                f"the source contains, with the whole set in view, before any single "
                f"one of them is written out in full. Identifying a place is not the "
                f"job; describing its interior and exterior is. If this emit sets "
                f"`has_exterior` or `has_interior` + `entered`, the matching wrap bags "
                f"are mandatory on this same emit. A flag without the bag refuses the "
                f"node, and that exact id is then asked to author the owed wraps. Each "
                f"one you declare will be asked for on its own call after this; each "
                f"one you leave out will not."
            )
        source_bounds = ""
        if spec.name == "choreography_agent":
            source_rows = len(self.grid.rows)
            source_bounds = (
                f" The supplied source grid has exactly {source_rows} rows. "
                f"Its original rows run from 1 through {source_rows}. "
                "For stated or implied nodes emit source_quote: a nonempty, unique, "
                "contiguous verbatim excerpt from SOURCE, sufficient to locate the claim "
                "within one file. Preserve every word, case and punctuation; only source "
                "line-wrap whitespace may differ. Do not emit extent or source_anchor_receipt: "
                "the runtime derives coordinates from the exact request grid. Required or "
                "authored nodes have no source_quote or extent and cite graph provenance. "
                "Worked examples are illustrative JSON shapes, never source evidence."
            )
        return (
            "This is your only call and there is no second one. Read the whole source "
            "and answer for all of it — nothing continues you, nothing asks you again, "
            "and no later call goes back for what you leave out. Do not budget the "
            "answer and do not stop early meaning to carry on. Return the complete "
            "answer; partial coverage is rejected." + source_bounds
        )

    def _image_parts(self) -> list[tuple[Path, str]]:
        """Source images, for waves 1 and 2 only.

        Resolved against the sandbox where the manifest wrote a relative path.
        Nothing is filtered by existence: a dropped image is a source file that
        silently never got read, and the qipao failure is exactly what happens
        when a picture goes missing and the prose alone answers.
        """
        if self._images is None:
            parts: list[tuple[Path, str]] = []
            for asset in getattr(self.grid, "assets", []):
                if not str(asset.mime).startswith("image/"):
                    continue
                path = Path(asset.path)
                if not path.is_absolute() and self.sandbox is not None:
                    path = self.sandbox / path
                parts.append((path, asset.mime))
            self._images = parts
        return self._images

    # ------------------------------------------------------------------ #
    # Bands
    # ------------------------------------------------------------------ #

    def _container(self, spec: AgentSpec) -> str | None:
        """The authored container this agent writes, or None where it is a lens.

        Only the wave-4 and wave-5 branch agents author a banded container. Every
        other agent in the system produces a reading — an index, an extract, a
        registry of what the source contains — and a reading has no ceiling.
        """
        scope = self.policy.scope
        if spec.name == scope.wave4_agent:
            return scope.wave4_container
        if spec.name == scope.wave5_agent:
            return scope.wave5_container
        return None

    def _ceiling(self, spec: AgentSpec) -> int | None:
        """The band ceiling on this agent's container, where the scope declares one.

        Read for one purpose: deciding whether an answer that went past it is
        worth a note. It caps nothing, stops nothing and trims nothing — see
        `_note_band_overage`.

        `None` means there is no number to compare against, and it means that for
        two different reasons that are both correct. A lens has none because a
        ceiling on an index is a licence to drop, and a lens counted against a
        band would be a lens with a number to write toward. A container the scope
        deliberately does not band has none either — the comic bands panels and
        not pages, because an issue is as long as what it has to say, and a page
        count taken from the format was found to pad a short story and truncate a
        long one.

        Note what this number is *not*. Wave 6 is where coverage is chosen — an
        `evt_` is the unit of happening and a `frame_` is the unit of rendering,
        so one of them buys more than one picture where a moment earns it. How
        many is not restated here, and deliberately: on a budgeted run the frame
        band is superseded and the payload's budget section is the only statement
        of it, on an unbudgeted run the scope's own frame band is. Whichever it
        is, it is per event and it is held by the prompt, which is where every
        ceiling in this system is held now that nothing here declines to ask
        again.
        """
        container = self._container(spec)
        if container is None:
            return None
        # A band a frame budget superseded is not a contract this agent was
        # given, so an answer cannot have gone past it. Noting it anyway would
        # print a number the payload deliberately deleted, which is the two
        # answers to one quantity that supersession exists to prevent — and the
        # budget's own miss is reported by `diagnose.landing` instead.
        if container in set(getattr(self.policy, "superseded_bands", tuple)()):
            return None
        try:
            return self.policy.band(container, source_rows=len(self.grid.rows)).ceiling
        except ValueError:
            return None

    def _container_prefix(self, spec: AgentSpec) -> str:
        container = self._container(spec)
        return f"{container}_" if container else ""

    # ------------------------------------------------------------------ #
    # Gates
    # ------------------------------------------------------------------ #

    def _open_gate_if_due(self, report: WaveReport) -> None:
        wave = report.wave
        if wave not in self.gate_waves:
            return
        if self.sandbox is not None and is_resumed(self.sandbox, wave):
            # Released by a person already. Reaching it again is a re-run, and a
            # gate that stops twice for one approval is a gate people turn off.
            return
        payload = open_gate(self.store, wave, policy=self.policy, grid=self.grid)
        report.gate = payload
        if self.sandbox is None:
            report.problems.append(
                f"the wave-{wave} gate is open and there is no sandbox directory to "
                f"write it to, so it exists only in this report. Pass sandbox= to the "
                f"runner to persist it."
            )
        else:
            report.gate_path = str(write_gate(payload, sandbox=self.sandbox))
        self._emit(
            "gate.open", wave=wave, path=report.gate_path,
            nodes=len(payload.new_nodes), dangling=len(payload.dangling),
            unclaimed=len(payload.unclaimed),
        )

    # ------------------------------------------------------------------ #
    # The journal — behaviour 6
    # ------------------------------------------------------------------ #

    def _open_agent(self, report: AgentReport) -> None:
        """Attach a live `AgentReport` to the wave it belongs to.

        `run_wave` has already opened that wave. A direct `run_agent` call has
        not, so one is opened here — this entry point is a supported way to run
        an agent and its diagnostics should reach disk the same way.
        """
        wave = self._wave
        if wave is None or wave.wave != report.wave:
            wave = WaveReport(wave=report.wave)
            self.report.waves.append(wave)
            self._wave = wave
        wave.agents.append(report)

    def _write_run_report(self) -> None:
        """`sandboxes/<project>/run_report.json`, rewritten wherever it changes.

        Rewritten whole rather than appended to, because it is a view over
        objects that are still growing — an agent adds to its own list long
        after the line above it was written. Written through a temporary file
        and renamed, so a process that dies mid-write leaves the previous
        complete copy rather than half of a newer one.

        An `OSError` here is swallowed into an event and never raised. This
        function exists to make a failing run diagnosable; a diagnostic that can
        itself end the run would be the defect it was written to fix.
        """
        if self.sandbox is None:
            return
        path = Path(self.sandbox) / P.RUN_REPORT
        document = run_report_document(
            self.report, project=getattr(self.store, "project", ""), run=self.run_id
        )
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(
                json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(path)
        except OSError as exc:
            self._emit("run_report.error", path=str(path), reason=str(exc))

    def _write_wave_score(self, wave: str) -> None:
        """Protocol-accuracy scorecard for the wave that just finished.

        Recording only: a finding here does not stop the next wave. The
        test suite and `storyatom eval --assert` are what fail. An error
        inside the scorer is itself recorded and never raised — a
        diagnostic that can end the run is the defect it was written to
        find.
        """
        if self.sandbox is None:
            return
        try:
            from storyatom.eval.wave import save_wave, score_artifacts

            known: set[str] = set()
            try:
                known = set(self.store.known_handles())
            except Exception:  # noqa: BLE001 - score without ids rather than raise
                known = set()
            rows = len(getattr(self.grid, "rows", ()) or ())
            scores = score_artifacts(
                self.sandbox, known=known, total_rows=rows
            )
            score = scores.get(wave)
            if score is None:
                return
            path = save_wave(score, self.sandbox)
        except Exception as exc:  # noqa: BLE001 - never a gate
            self._emit(
                "wave.score_failed",
                wave=wave,
                error=f"{type(exc).__name__}: {exc}",
            )
            return
        self._emit(
            "wave.scored",
            wave=wave,
            accuracy=score.accuracy,
            findings=score.findings,
            first_causes=score.first_causes,
            path=str(path),
        )

    def _write_outline(self, wave: str) -> None:
        """Per-`chr_` string packet once wave 3.5 has authored `dlgx_`.

        Recording only. A compile error here does not stop the next wave.
        `dlgx_` overwrites the `dlg_` it names in `rewords`; the store is
        not mutated.
        """
        if wave != "3.5" or self.sandbox is None:
            return
        try:
            from storyatom.package.outline import write_outline

            path = write_outline(self.store, self.sandbox)
        except Exception as exc:  # noqa: BLE001 - never a gate
            self._emit(
                "outline.failed",
                wave=wave,
                error=f"{type(exc).__name__}: {exc}",
            )
            return
        self._emit("outline.written", wave=wave, path=str(path))

    def _write_scripts(self, wave: str) -> None:
        """Scene-then-frame packet once wave 7 has patched the pictures.

        Recording only. A compile error here does not stop the next wave.
        Beats and events are not script units. The store is not mutated.
        """
        if wave != "7" or self.sandbox is None:
            return
        try:
            from storyatom.package.scripts import write_scripts

            path = write_scripts(self.store, self.sandbox)
        except Exception as exc:  # noqa: BLE001 - never a gate
            self._emit(
                "scripts.failed",
                wave=wave,
                error=f"{type(exc).__name__}: {exc}",
            )
            return
        self._emit("scripts.written", wave=wave, path=str(path))

    # ------------------------------------------------------------------ #
    # Artifacts
    # ------------------------------------------------------------------ #

    def artifact_scope(self, wave: str) -> str | None:
        """The scope this wave's artifacts are filed under, or None.

        Two conditions, both necessary. The invocation has to have named a
        medium — a defaulted scope is not an answer and must not become a
        directory. And the wave has to be one the medium branches at: waves 1, 2
        and 2.5 make **one** call whatever cut is being built, and a scope
        directory over them would claim four calls happened where one did and
        would split the shared spine four ways in the reading.
        """
        if self.declared_scope is None or wave not in SCOPE_BRANCHING_WAVES:
            return None
        return self.declared_scope

    def _agent_dir(self, spec: AgentSpec) -> Path | None:
        if self.sandbox is None:
            return None
        return self.sandbox / P.agent_dir(
            spec.wave, spec.name, self.artifact_scope(spec.wave)
        )

    def _write_artifacts(
        self, ctx: _Context, payload: Payload, result: AgentResult, record: CallRecord
    ) -> None:
        """The prompt, the answer and the usage for one call, on disk.

        Segments 1..8 are written **once per agent**, to `prefix.md`, and each
        call's own file carries segments 9 and 10 plus the hash that ties it back.
        That is not a truncation: behaviour 2 has just asserted the prefix is
        byte-identical across the fan-out, so one copy is the whole of it. Writing
        it per call would mean one copy of the manuscript per chunk on disk to
        record a fact the assertion already proves.

        The fourth file is what the *runner* said about the call, beside what the
        agent returned. `output.json` holds the agent's bytes and nothing else,
        so without this the only account of the ninety-one things wrong with a
        run was console output on a process that then crashed.
        """
        if result.usage.get('finish_reason') == 'receipt_reuse':
            # Keep the preserved paid response and usage exactly as accepted.
            # Reuse is in the run report; it is not another response artifact.
            return
        directory = ctx.directory
        if directory is None:
            return
        directory.mkdir(parents=True, exist_ok=True)

        prefix_file = directory / "prefix.md"
        if not prefix_file.exists():
            prefix_file.write_text(_render_prefix(ctx.spec, payload), encoding="utf-8")

        slug = _call_slug(record)
        (directory / f"{slug}.prompt.md").write_text(
            _render_call(ctx.spec, payload, record), encoding="utf-8"
        )
        # Verbatim, byte for byte, including a response that did not parse. This
        # file is the only place the agent's own bytes survive.
        (directory / f"{slug}.output.json").write_text(result.text, encoding="utf-8")
        (directory / f"{slug}.usage.json").write_text(
            json.dumps(
                {
                    **result.usage,
                    "target": record.target,
                    "priming": record.priming,
                    "has_more": record.has_more,
                    "parsed": record.parsed,
                    "writes": record.cid_writes + record.patch_writes,
                    "problems": record.problems,
                    "blocking_problems": record.blocking_problems,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        # Written for a clean call too, with an empty list. An absent file would
        # otherwise mean either "nothing went wrong" or "the run died before it
        # could say", and those are the two cases a reader most needs to tell
        # apart.
        (directory / f"{slug}{P.CALL_PROBLEMS_SUFFIX}").write_text(
            json.dumps(_call_problems(slug, record), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ------------------------------------------------------------------ #
    # Plumbing
    # ------------------------------------------------------------------ #

    async def _parallel(self, coros: list) -> list:
        """Run these together, and stop everything the moment one of them raises.

        `asyncio.gather` leaves the siblings of a failed call running: the
        exception surfaces immediately but every other chunk keeps going and
        keeps being billed, and their own exceptions are then reported as never
        retrieved. A prefix mismatch is a run-stopping bug, so stopping the run
        has to mean stopping the calls.
        """
        tasks = [asyncio.ensure_future(coro) for coro in coros]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
        failure = next(
            (
                task.exception()
                for task in done
                if not task.cancelled() and task.exception() is not None
            ),
            None,
        )
        if failure is None:
            return [task.result() for task in tasks]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            # Retrieved so that a second failure in the same batch is not
            # reported by the loop as an exception nobody looked at.
            if not task.cancelled():
                task.exception()
        raise failure

    def _sem(self) -> asyncio.Semaphore:
        """One semaphore per event loop, built on first use inside it.

        Built lazily because an `asyncio.Semaphore` binds to the loop that first
        awaits it, and a runner constructed outside a loop — or reused across two
        `asyncio.run` calls — would otherwise carry a semaphore bound to a loop
        that has closed.
        """
        loop = asyncio.get_running_loop()
        if self._sem_obj is None or self._sem_loop is not loop:
            self._sem_obj = asyncio.Semaphore(max(1, self.max_concurrency))
            self._sem_loop = loop
        return self._sem_obj

    def _emit(self, event: str, **data: Any) -> None:
        if self.on_event is None:
            return
        self.on_event({"event": event, **data})


# --------------------------------------------------------------------------- #
# Diagnostics — behaviour 6
# --------------------------------------------------------------------------- #

def run_report_document(
    report: RunReport, *, project: str = "", run: str = ""
) -> dict[str, Any]:
    """`run_report.json`'s content: every problem the run recorded, in place.

    Nested by wave and by agent rather than flattened, because "which agent
    produced these ninety-one sentences" is the first question anybody asks of
    them and a flat list makes it a grep. `problem_count` is the same number
    `status.json` carries, computed from the same lists, so the two cannot drift
    apart into a count nobody can reconcile against a detail nobody can total.

    A call appears under `by_call` only when it recorded something. The whole set
    of calls, clean ones included, is on disk beside their outputs under `dir`;
    repeating four hundred empty lists here would bury the sixteen that are not.
    """
    waves: list[dict[str, Any]] = []
    for wave in report.waves:
        agents: list[dict[str, Any]] = []
        for agent in wave.agents:
            agents.append(
                {
                    "agent": agent.agent,
                    "wave": agent.wave,
                    # Where this agent's calls actually landed, scope included.
                    # `dir` is a citation a reader follows, so it has to name the
                    # medium's own directory: under a per-scope run four agents
                    # by this name wrote four directories, and a path that
                    # resolved to whichever ran last would send every reader to
                    # the same wrong one.
                    "scope": agent.scope,
                    "dir": P.agent_dir(agent.wave, agent.agent, agent.scope or None),
                    "calls": len(agent.calls),
                    "prefix_hash": agent.prefix_hash,
                    # The agent's whole list, which is a superset of its calls':
                    # an agent that said it did not finish, or a fan-out
                    # container that resolved to nothing, belongs to the agent
                    # and to no single call.
                    "problems": list(agent.problems),
                    "notes": list(agent.notes),
                    "by_call": [
                        {
                            "target": call.target,
                            "output": f"{_call_slug(call)}.output.json",
                            "problems_file": f"{_call_slug(call)}"
                            f"{P.CALL_PROBLEMS_SUFFIX}",
                            "problems": list(call.problems),
                            "blocking_problems": list(call.blocking_problems) +
                                (["authoring_incomplete"] if call.has_more else []) +
                                (["delivery_incomplete: response was not fully parsed"] if not call.parsed or call.truncated else []),
                        }
                        for call in agent.calls
                        if call.problems or call.blocking_problems or call.has_more or not call.parsed
                    ],
                }
            )
        waves.append(
            {
                "wave": wave.wave,
                "gate_path": wave.gate_path,
                "problems": list(wave.problems),
                "agents": agents,
            }
        )
    failures = []
    for wave in report.waves:
        for agent in wave.agents:
            if agent.failure:
                failures.append(dict(agent.failure))
            for call in agent.calls:
                if call.superseded or not (call.blocking_problems or call.has_more or not call.parsed or call.truncated):
                    continue
                problems = list(call.blocking_problems)
                codes = []
                if call.has_more:
                    problems.append("authoring_incomplete")
                    codes.append("AUTHORING_INCOMPLETE")
                if not call.parsed or call.truncated:
                    codes.append("DELIVERY_INCOMPLETE" if call.truncated else "UNPARSED_OUTPUT")
                if any("placed on no happening" in problem for problem in problems):
                    codes.append("SPEECH_UNCLAIMED")
                if any("exactly once" in problem for problem in problems):
                    codes.append("SPEECH_MULTIPLE_OWNERS")
                if not codes:
                    codes.append("STRUCTURAL_CONTRACT_INVALID")
                failures.append({
                    "failing_wave": wave.wave, "failing_agent": agent.agent,
                    "failing_subject": call.target or "main",
                    "blocking_problem_count": len(problems) or 1,
                    "representative_problem_codes": codes,
                    "affected_ids": sorted(set(re.findall(r"\b(?:spk|chr|dlg|cast|vw)_[A-Za-z0-9_]+", " ".join(problems)))),
                    "stopped_at": report.stopped_at or wave.wave,
                    "repair_classification": "contract_repair",
                    "recoverable_subject_identity": {"agent": agent.agent,
                        "scope": agent.scope, "target": call.target or "main",
                        "authoring_sequence": call.authoring_sequence},
                })
    return {
        "format": RUN_REPORT_FORMAT,
        "project": project,
        "run": run,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "stopped_at": report.stopped_at or (failures[0]["failing_wave"] if failures else ""),
        "failures": failures,
        "problem_count": len(report.all_problems),
        "note_count": sum(
            len(agent.notes) for wave in report.waves for agent in wave.agents
        ),
        "call_count": sum(
            sum(call.usage.get("finish_reason") != "receipt_reuse" for call in agent.calls)
            for wave in report.waves for agent in wave.agents
        ),
        "waves": waves,
    }


def _call_problems(slug: str, record: CallRecord) -> dict[str, Any]:
    """One call's diagnostics, with enough of the call to place them.

    The identifying fields are repeated from `usage.json` on purpose: a person
    grepping `*.problems.json` for a sentence should not then have to open a
    second file to find out which target produced it.
    """
    return {
        "agent": record.agent,
        "wave": record.wave,
        "target": record.target,
        "priming": record.priming,
        "parsed": record.parsed,
        "has_more": record.has_more,
        "prefix_hash": record.prefix_hash,
        "output": f"{slug}.output.json",
        "writes": record.cid_writes + record.patch_writes,
        "problems": list(record.problems),
        "notes": list(record.notes),
        "blocking_problems": list(record.blocking_problems),
    }


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #

def _render_prefix(spec: AgentSpec, payload: Payload) -> str:
    lines = [
        f"# {spec.name} — wave {spec.wave} — segments 1..8",
        "",
        f"- model tier: {spec.model}",
        f"- fan-out: {spec.fanout}" + (f" over {spec.fanout_over}" if spec.fanout_over else ""),
        f"- prefix_hash: `{payload.prefix_hash}`",
        f"- shared_prefix_hash (segments 1..6): `{payload.shared_prefix_hash}`",
        "",
        "Every call of this agent's fan-out asserted the same `prefix_hash`, so this "
        "is the whole of segments 1..8 for all of them. Each call's own file carries "
        "only what varied: segments 9 and 10.",
        "",
    ]
    for segment in payload.segments:
        if segment.index > assembly.PREFIX_THROUGH:
            continue
        lines.append(f"## segment {segment.index:g} — {segment.name} (varies by {segment.varies_by})")
        lines.append("")
        lines.append(segment.text)
        lines.append("")
    return "\n".join(lines)


def _render_call(spec: AgentSpec, payload: Payload, record: CallRecord) -> str:
    lines = [
        f"# {spec.name} — {record.target or 'the whole source'}",
        "",
        f"- prefix_hash: `{record.prefix_hash}` (segments 1..8 are in `prefix.md`)",
        f"- priming call: {record.priming}",
        f"- images: {len(payload.images)}",
        "",
    ]
    for segment in payload.segments:
        if segment.index <= assembly.PREFIX_THROUGH:
            continue
        lines.append(f"## segment {segment.index:g} — {segment.name}")
        lines.append("")
        lines.append(segment.text)
        lines.append("")
    return "\n".join(lines)


_WRAP_REFUSE_RE = re.compile(
    r":\s*((?:loc_|subloc_)\S+)\s+[—-]\s+(.+?);\s*node refused"
)


def _wrap_refuse_reasons(problems: Sequence[str]) -> dict[str, str]:
    """Parse write-layer wrap refuses into {cid: reason}."""
    found: dict[str, str] = {}
    for problem in problems:
        match = _WRAP_REFUSE_RE.search(problem)
        if match:
            found[match.group(1)] = match.group(2).strip()
    return found


# --------------------------------------------------------------------------- #
# A plan roster: the fan-out unit nothing in the graph points at
# --------------------------------------------------------------------------- #

def _plan_label(unit: str, row: dict, index: int) -> str:
    """`exchange 3` — this unit, in the agent's own number, with a space in it.

    The space is the point. `exchange_03` reads naturally and is a trap: it has
    the exact `<prefix>_<NNNN>` shape of an ordinal id, so a rehydrator sweeping
    text for ids and a dangling check looking for their nodes would both go
    hunting for a node that must never exist. A label carrying a space cannot be
    mistaken for one, because an id is `[a-z0-9_]` and nothing else.

    The number is whatever the agent wrote — a value that is not an integer has
    already been reported by `agents.runner._read_roster` and is carried here as
    written, because renumbering an agent's unit is correcting its output. Only a
    row that numbered itself not at all falls back to its position, and the label
    says so rather than passing the position off as the agent's own count.
    """
    value = row.get(unit)
    if value is None:
        return f"{unit} at roster position {index}"
    return f"{unit} {value}"


def _render_plan(unit: str, rows: Sequence[dict], row: dict, label: str) -> str:
    """Segment 9 for one plan target: the whole roster, then this one unit.

    The whole roster and not just the row, because a unit is bounded by the ones
    either side of it — where this exchange ends is the same question as where
    the next one starts, and a call that cannot see its neighbours will write
    over them.
    """
    lines = [f"# the {unit} roster, as this fan-out read it", ""]
    for index, other in enumerate(rows, start=1):
        mark = "→" if other is row else " "
        lines.append(f"{mark} {_plan_label(unit, other, index)}")
    lines.extend(["", f"# your {unit}: {label}", ""])
    for key, value in row.items():
        lines.extend(_field_lines(str(key), value))
    return "\n".join(lines)


def _field_lines(key: str, value: Any) -> list[str]:
    """One field of a slice: strings bare, prose as a block, everything else JSON."""
    if isinstance(value, str):
        if "\n" in value:
            block = [f"  {key}: |-"]
            block.extend("    " + line for line in value.split("\n"))
            return block
        return [f"  {key}: {value}"]
    return [f"  {key}: {json.dumps(value, ensure_ascii=False, sort_keys=False, default=str)}"]


# --------------------------------------------------------------------------- #
# What one call owns — behaviour 3
# --------------------------------------------------------------------------- #

def _call_label(spec: AgentSpec, target: str | None) -> str:
    """This call's name in the run's mint ledger, and in the sentence about it.

    Agent plus target, because a fan-out asks each target exactly once: two calls
    of one fan-out differ here, and a re-run of one call does not. That is
    precisely the distinction `MintLedger` turns on — a same-label write is a
    version and a different-label write is a collision — so the label is derived
    from the two facts that decide it and from nothing else.
    """
    return f"{spec.name} for {target}" if target else f"{spec.name}'s one call"


def _id_space(spec: AgentSpec, target: str | None) -> str:
    """The ids this call may mint, spelled out, or "" where there are none to spell.

    An agent that cannot see its siblings has to be **told what is its**. Every
    namespace in the canon table that is an owned sequence hangs off the unit its
    minting call was handed, so the example is computable: take this call's
    target, and where a namespace hangs off something this same agent mints in
    the same call — `evt_` off the `beat_` beside it — hang it off that instead.

    A namespace whose owner is neither the target nor a sibling mint is named
    rather than exampled. `dlgx_` is the case: its owner is the `chr_` each line
    is spoken inside, and the fan-out unit is an exchange that covers several of
    them, so what the call owns is a shape rather than one id.
    """
    if not target:
        return ""
    lines: list[str] = []
    minted: dict[str, str] = {}
    for prefix in spec.namespaces:
        ns = canon.NAMESPACES.get(prefix)
        if ns is None or not ns.owned_sequence:
            continue
        owner = None
        if ns.owner_prefix is None or target.startswith(ns.owner_prefix):
            owner = target
        elif ns.owner_prefix in minted:
            owner = minted[ns.owner_prefix]
        if owner is None:
            # The owner is per-node rather than per-call. Say the shape.
            lines.append(
                f"every {prefix} id you mint hangs off the {ns.owner_prefix} it belongs "
                f"to and counts from 0001 inside it — "
                f"{prefix}{ns.owner_prefix or ''}0031_0001, then _0002"
            )
            continue
        try:
            first = canon.mint_owned_ordinal(prefix, owner, 1)
        except ValueError:
            # The target does not read as an id this namespace can hang off.
            # Reported by saying nothing rather than by asserting a shape that
            # would be wrong; `_targets` has already put the target on record.
            continue
        minted[prefix] = first
        lines.append(f"mint {first} upward")
    if not lines:
        return ""
    ordered = sorted(
        {
            ns.order_field
            for prefix in spec.namespaces
            if (ns := canon.NAMESPACES.get(prefix)) is not None and ns.order_field
        }
    )
    # Only where this agent mints something the cut delivers. A source-ordered
    # sequence has no second answer to give: `mov_chr_0114_0002` already sorts
    # into source order, and asking for a delivery position at wave 3.5 would be
    # asking about a cut that does not exist yet.
    tail = (
        f" Where a node has a place in the delivered piece, state it in "
        f"`{ordered[0]}`: the id says which object this is, the field says where it "
        f"lands."
        if ordered
        else ""
    )
    return (
        " Your id space for this call: "
        + "; ".join(lines)
        + ". Nothing else. Every other call of this fan-out is minting inside its own "
        "unit right now, so a bare number would be a number all of you arrive at and "
        "the last write would win." + tail
    )


_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")
_SOURCE_ROWS_CALL = re.compile(
    r"^source_rows_(\d{4})_(\d{4})_dlg_(\d{4})_(\d{4})$"
)


def _target_slug(target: str | None) -> str:
    """Return the deterministic on-disk name for one call target.

    Dialogue source slices are deliberately verbose in prompts and reports,
    where the labels explain the row and id allocation. Repeating that entire
    label in each of four artifact filenames crosses Windows ``MAX_PATH`` for
    an ordinary owner-scoped Morpheus project. Compact only the filename; the
    call record, prompt text, graph ids, and ledger identity remain exact.
    """
    body = target or "main"
    source_rows = _SOURCE_ROWS_CALL.fullmatch(body)
    if source_rows:
        row_lo, row_hi, dialogue_lo, dialogue_hi = source_rows.groups()
        return f"sr_{row_lo}_{row_hi}_d_{dialogue_lo}_{dialogue_hi}"
    return _UNSAFE.sub("_", body)


def _call_slug(record: CallRecord) -> str:
    """A filename per call that cannot collide with another call's.

    The target is enough on its own, because a target is called once: the fan-out
    refuses two units under one label, and the single call that has no target is
    the only `main` an agent can have. v1 wrote one filename per phase and every
    pass overwrote the one before it, which is why this is derived per call at
    all.

    Derived from the record alone, so that `run_report.json` can name a call's
    files without holding the spec that produced them. Two answers to what a call
    is called would be two names for one file on disk.
    """
    return _target_slug(record.target)


def call_artifact_key(
    wave: str, agent: str, scope: str | None, target: str | None
) -> str:
    """`agents/wave_<w>/<agent>[/<scope>]/<slug>` — one call's identity on disk.

    The same directory-plus-slug `_write_artifacts` derives from a `CallRecord`
    via `_agent_dir`/`_call_slug`, rebuilt here from primitives alone so a caller
    that only has the fields a usage ledger entry carries — wave, agent, scope,
    target, none of them a `CallRecord` — can name the exact
    `<slug>.usage.json` that call wrote, without importing the runner's private
    context. That is the ledger's own dedup key: a wave retried after a failed
    attempt reruns every agent in it, and the calls that already landed on disk
    the first time must be recognised as the same calls, not counted twice.
    """
    slug = _target_slug(target)
    return f"{P.agent_dir(wave, agent, scope)}/{slug}"


def _sandbox(store: Any) -> Path | None:
    """`sandboxes/<project>/`, or None for an in-memory store.

    None disables artifact writing rather than raising: a store held in memory is
    a test or an inspection, and neither of them has anywhere to put four hundred
    prompt bundles.
    """
    try:
        return sandbox_of(store)
    except (AttributeError, ValueError):
        return None


def _authored_picture_order(node: Any) -> tuple[bool, int, str]:
    """Stable display key; gates reject missing/duplicate authored order."""
    raw = (node.fields or {}).get("delivery_order")
    value = raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else None
    return (value is None, value or 0, node.cid)
