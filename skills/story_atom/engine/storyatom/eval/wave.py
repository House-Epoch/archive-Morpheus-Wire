"""Score one wave's artifacts, and say whether the next run drifted.

The unit tests prove the modules work. Diagnose records how a finished run
deviated from its contracts. Neither of those answers *did this wave hold*,
which is the question a prompt edit or a model bump actually asks. This
module does: it runs the same shape checks diagnose already owns, slices
them to one wave, and turns the result into a number that can move.

**It does not judge content.** A character that is poorly drawn and a
character that is well drawn produce the same score if they both parse,
mint into the right namespace, and point at ids that exist. Grain slope
is the one extra measurement, and it is arithmetic over extents — the
same arithmetic the InterKnotted chrono run made visible by hand.

**It does not stop a run.** The runner writes a scorecard after each wave
and continues. The test suite is what fails. `storyatom eval --assert`
is the opt-in live surface that may exit non-zero; without that flag
this is a recording instrument, same as `check`.

The contract is derived: checks come from `diagnose.checks`, wave
membership from `waves.spec`, extent namespaces from `store.query`.
Nothing here restates what an agent emits.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from storyatom.agents.roles import CID_KEY, NODES_KEY, PATCHES_KEY
from storyatom.diagnose.checks import (
    AgentRun,
    Finding,
    Run,
    check_coordinates,
    check_envelope,
    check_identity,
    check_instance_collision,
    check_patches,
    run_checks,
)
from storyatom.diagnose.record import (
    CAUSE_FIRST,
    Record,
    Recorded,
    observe,
    prompt_hashes,
)
from storyatom.intake.span import parse_spans
from storyatom.sandbox import paths as P
from storyatom.store.query import EXTENT_PREFIXES
from storyatom.waves.spec import AGENTS, WAVE_ORDER, agents_at

__all__ = [
    "CONTRACT_CHECKS",
    "Drift",
    "GrainProfile",
    "LATEST",
    "WaveScore",
    "compare_scores",
    "grain_of",
    "load_scores",
    "render_drift",
    "render_scores",
    "save_scores",
    "save_wave",
    "load_run",
    "score_artifacts",
    "score_run",
    "score_sandbox",
    "score_wave",
    "scores_from_record",
]

#: Envelope, identity, collisions, coordinates, patches — the checks a
#: worked example is required to pass. Tags and coverage stay off this
#: list because an example is not a run: examples write provenance on
#: purpose, and they cannot cover a source they were never given.
CONTRACT_CHECKS: tuple[Any, ...] = (
    check_envelope,
    check_identity,
    check_instance_collision,
    check_coordinates,
    check_patches,
)

LATEST = "latest.json"

#: A rows-per-event slope this many larger than the previous run is
#: coarsening — the InterKnotted failure mode, measured rather than read.
GRAIN_SLOPE_DELTA = 1.0


# --------------------------------------------------------------------------- #
# What a wave scored
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class GrainProfile:
    """Rows-per-event across one extent-emitting namespace, in source order.

    `start` is the first node's rows/event (always its own span). `end` is
    the running average after the last node. `slope` is `end - start`.
    A positive slope is the index coarsening as it walks the source — the
    thing `grain_check` used to claim and could not prove, because it was
    prose the agent wrote about its own arithmetic.
    """

    prefix: str
    nodes: int
    rows_covered: int
    rows_per_event: tuple[float, ...]
    start: float
    end: float
    slope: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, document: dict[str, Any]) -> "GrainProfile":
        return cls(
            prefix=str(document.get("prefix") or ""),
            nodes=int(document.get("nodes") or 0),
            rows_covered=int(document.get("rows_covered") or 0),
            rows_per_event=tuple(
                float(x) for x in (document.get("rows_per_event") or ())
            ),
            start=float(document.get("start") or 0),
            end=float(document.get("end") or 0),
            slope=float(document.get("slope") or 0),
        )


@dataclass(frozen=True)
class WaveScore:
    """Protocol accuracy for one wave of one run.

    `accuracy` is `None` when the wave was not dispatched and left no
    artifacts — a skipped wave is not a perfect wave. Otherwise it is
    parse-rate times clean-rate, and clean-rate is first-cause instances
    over emitted rows. A finding that is a consequence of an earlier
    wave does not pull this number down: that drift was already scored
    where it started.
    """

    wave: str
    agents: tuple[str, ...] = ()
    calls: int = 0
    parsed: int = 0
    unparsed: int = 0
    emitted: int = 0
    findings: int = 0
    first_causes: int = 0
    first_cause_instances: int = 0
    by_check: dict[str, int] = field(default_factory=dict)
    finding_keys: tuple[str, ...] = ()
    first_cause_keys: tuple[str, ...] = ()
    accuracy: float | None = None
    grain: GrainProfile | None = None
    prompt_hash: str = ""
    notes: tuple[str, ...] = ()

    @property
    def skipped(self) -> bool:
        return self.accuracy is None and self.calls == 0

    def to_dict(self) -> dict[str, Any]:
        document = asdict(self)
        if self.grain is not None:
            document["grain"] = self.grain.to_dict()
        return document

    @classmethod
    def from_dict(cls, document: dict[str, Any]) -> "WaveScore":
        grain_raw = document.get("grain")
        return cls(
            wave=str(document.get("wave") or ""),
            agents=tuple(document.get("agents") or ()),
            calls=int(document.get("calls") or 0),
            parsed=int(document.get("parsed") or 0),
            unparsed=int(document.get("unparsed") or 0),
            emitted=int(document.get("emitted") or 0),
            findings=int(document.get("findings") or 0),
            first_causes=int(document.get("first_causes") or 0),
            first_cause_instances=int(document.get("first_cause_instances") or 0),
            by_check={
                str(k): int(v) for k, v in (document.get("by_check") or {}).items()
            },
            finding_keys=tuple(document.get("finding_keys") or ()),
            first_cause_keys=tuple(document.get("first_cause_keys") or ()),
            accuracy=(
                None
                if document.get("accuracy") is None
                else float(document["accuracy"])
            ),
            grain=(
                GrainProfile.from_dict(grain_raw)
                if isinstance(grain_raw, dict)
                else None
            ),
            prompt_hash=str(document.get("prompt_hash") or ""),
            notes=tuple(document.get("notes") or ()),
        )


@dataclass(frozen=True)
class Drift:
    """What moved between two scores of the same wave.

    `drifted` is the test's load-bearing bit: new first-cause keys, a
    drop in accuracy, a coarsening grain, or more unparsed calls. A
    prompt-hash change is recorded and is not itself drift — it means
    the two scores are not like for like, which a comparison has to say
    rather than quietly treat as a regression.
    """

    wave: str
    like_for_like: bool
    new_keys: tuple[str, ...]
    gone_keys: tuple[str, ...]
    accuracy_before: float | None
    accuracy_after: float | None
    accuracy_delta: float | None
    grain_slope_before: float | None
    grain_slope_after: float | None
    unparsed_delta: int
    drifted: bool
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #

def score_wave(
    run: Run,
    wave: str,
    *,
    checks: Iterable[Any] | None = CONTRACT_CHECKS,
    prompt_hash: str = "",
    attributed: Sequence[Recorded] | None = None,
) -> WaveScore:
    """Score one wave of an in-memory `Run`.

    `checks` defaults to the contract set a worked example must pass. Pass
    `None` to run every diagnose check, which is what a live sandbox wants.
    """
    if wave not in WAVE_ORDER:
        raise ValueError(f"{wave!r} is not a wave; pipeline: {' '.join(WAVE_ORDER)}")
    roster = tuple(spec.name for spec in agents_at(wave))
    agents = tuple(a for a in run.agents if a.spec is not None and a.spec.wave == wave)
    only = None if checks is None else tuple(checks)
    findings = (
        list(attributed)
        if attributed is not None
        else [
            _as_recorded(f)
            for f in run_checks(run, only=only)
            if f.wave == wave
        ]
    )
    wave_rows = [row for row in findings if row.finding.wave == wave]
    return _score(wave, roster, agents, wave_rows, prompt_hash=prompt_hash)


def score_run(
    run: Run,
    *,
    checks: Iterable[Any] | None = CONTRACT_CHECKS,
    prompt_hash: str = "",
) -> dict[str, WaveScore]:
    """Every pipeline wave, including ones this run never dispatched."""
    only = None if checks is None else tuple(checks)
    findings = [_as_recorded(f) for f in run_checks(run, only=only)]
    hashes = _hashes_for(run, prompt_hash)
    return {
        wave: score_wave(
            run,
            wave,
            checks=only,
            prompt_hash=hashes.get(wave, prompt_hash),
            attributed=findings,
        )
        for wave in WAVE_ORDER
    }


def load_run(
    sandbox: Path | str,
    *,
    known: Iterable[str] = (),
    total_rows: int = 0,
    prompts: Prompts | None = None,
) -> Run:
    """Walk `agents/` into a `Run` without opening the store.

    The runner already has the store open; a second connection on Windows
    is how a diagnostic ends the run it was meant to record. Known ids
    and the row count are passed in from that open handle.
    """
    from storyatom.diagnose.record import _agent_runs

    agents, _ = _agent_runs(Path(sandbox))
    return Run(
        agents=agents,
        known=frozenset(known),
        total_rows=total_rows,
        prompts=prompts,
    )


def score_artifacts(
    sandbox: Path | str,
    *,
    known: Iterable[str] = (),
    total_rows: int = 0,
    prompts: Prompts | None = None,
) -> dict[str, WaveScore]:
    """Score every wave from artifacts on disk, no store, no diagnose record."""
    return score_run(
        load_run(sandbox, known=known, total_rows=total_rows, prompts=prompts),
        checks=None,
    )


def score_sandbox(sandbox: Path | str) -> dict[str, WaveScore]:
    """Observe a finished sandbox (store + artifacts) and score every wave."""
    record = observe(Path(sandbox))
    return scores_from_record(record)


def scores_from_record(record: Record, run: Run | None = None) -> dict[str, WaveScore]:
    """Slice a diagnose record into one scorecard per wave.

    `run` is optional and only used for grain: extents live on the
    artifacts, and a record carries findings and counts but not the
    nodes themselves. When it is omitted, grain is computed from a
    fresh walk of the sandbox the record observed.
    """
    if run is None and record.observed.sandbox:
        from storyatom.diagnose.record import _agent_runs

        agents, _ = _agent_runs(Path(record.observed.sandbox))
        run = Run(agents=agents)
    by_wave: dict[str, list[AgentRun]] = {wave: [] for wave in WAVE_ORDER}
    if run is not None:
        for agent in run.agents:
            if agent.spec is None:
                continue
            by_wave.setdefault(agent.spec.wave, []).append(agent)
    hashes = record.observed.role_hashes
    out: dict[str, WaveScore] = {}
    for wave in WAVE_ORDER:
        roster = tuple(spec.name for spec in agents_at(wave))
        agents = tuple(by_wave.get(wave, ()))
        rows = [row for row in record.findings if row.finding.wave == wave]
        notes = tuple(
            note for note in record.notes if wave in note or not record.seen
        )[:1]
        out[wave] = _score(
            wave,
            roster,
            agents,
            rows,
            prompt_hash=_wave_hash(hashes, roster),
            notes=notes,
        )
    return out


def _score(
    wave: str,
    roster: tuple[str, ...],
    agents: tuple[AgentRun, ...],
    rows: list[Recorded],
    *,
    prompt_hash: str = "",
    notes: tuple[str, ...] = (),
) -> WaveScore:
    calls = sum(len(agent.calls) for agent in agents)
    parsed = sum(1 for agent in agents for call in agent.calls if call.parsed)
    unparsed = calls - parsed
    emitted = sum(_emitted(agent) for agent in agents)
    first = [row for row in rows if row.cause == CAUSE_FIRST]
    first_instances = sum(row.finding.count for row in first)
    by_check: dict[str, int] = {}
    for row in rows:
        by_check[row.finding.check] = by_check.get(row.finding.check, 0) + row.finding.count
    extra: list[str] = list(notes)
    if not agents:
        extra.append("no artifacts for this wave")
    grain = _grain_for(agents)
    return WaveScore(
        wave=wave,
        agents=roster,
        calls=calls,
        parsed=parsed,
        unparsed=unparsed,
        emitted=emitted,
        findings=len(rows),
        first_causes=len(first),
        first_cause_instances=first_instances,
        by_check=by_check,
        finding_keys=tuple(row.key for row in rows),
        first_cause_keys=tuple(row.key for row in first),
        accuracy=_accuracy(parsed, calls, first_instances, emitted),
        grain=grain,
        prompt_hash=prompt_hash,
        notes=tuple(extra),
    )


def _accuracy(
    parsed: int, calls: int, first_cause_instances: int, emitted: int
) -> float | None:
    if calls == 0:
        return None
    parse_rate = parsed / calls
    denom = max(emitted, parsed, 1)
    clean_rate = 1.0 - min(1.0, first_cause_instances / denom)
    return round(parse_rate * clean_rate, 4)


def _emitted(agent: AgentRun) -> int:
    total = 0
    for call in agent.calls:
        if not call.parsed:
            continue
        for key in (NODES_KEY, PATCHES_KEY):
            rows = call.raw.get(key)
            if isinstance(rows, list):
                total += sum(1 for row in rows if isinstance(row, dict))
    return total


def _as_recorded(finding: Finding) -> Recorded:
    return Recorded(finding=finding, cause=CAUSE_FIRST)


def _hashes_for(run: Run, fallback: str) -> dict[str, str]:
    if run.prompts is None:
        return {wave: fallback for wave in WAVE_ORDER}
    _, roles, _ = prompt_hashes(run.prompts.root)
    return {
        wave: _wave_hash(roles, tuple(spec.name for spec in agents_at(wave)))
        for wave in WAVE_ORDER
    }


def _wave_hash(role_hashes: dict[str, str], agents: tuple[str, ...]) -> str:
    import hashlib

    parts = [f"{name}:{role_hashes.get(name, '')}" for name in sorted(agents)]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------- #
# Grain
# --------------------------------------------------------------------------- #

def grain_of(agent: AgentRun, prefix: str) -> GrainProfile | None:
    """Rows-per-event for one extent-emitting prefix on one agent's calls."""
    events: list[tuple[int, int, str]] = []
    for call in agent.calls:
        if not call.parsed:
            continue
        rows = call.raw.get(NODES_KEY)
        if not isinstance(rows, list):
            continue
        for node in rows:
            if not isinstance(node, dict):
                continue
            cid = node.get(CID_KEY)
            if not isinstance(cid, str) or not cid.startswith(prefix):
                continue
            extent = node.get("extent")
            spans = parse_spans(extent) if isinstance(extent, str) else []
            if not spans:
                continue
            lo = min(min(span.r_from, span.r_to) for span in spans)
            hi = max(max(span.r_from, span.r_to) for span in spans)
            events.append((lo, hi, cid))
    if not events:
        return None
    events.sort(key=lambda item: (item[0], item[1], item[2]))
    covered: set[int] = set()
    running: list[float] = []
    for index, (lo, hi, _cid) in enumerate(events, start=1):
        covered.update(range(lo, hi + 1))
        running.append(len(covered) / index)
    return GrainProfile(
        prefix=prefix,
        nodes=len(events),
        rows_covered=len(covered),
        rows_per_event=tuple(round(value, 3) for value in running),
        start=round(running[0], 3),
        end=round(running[-1], 3),
        slope=round(running[-1] - running[0], 3),
    )


def _grain_for(agents: tuple[AgentRun, ...]) -> GrainProfile | None:
    """The coarsest extent profile this wave wrote, if it wrote any.

    Chrono is the usual subject; dialogue and movement also emit extents.
    When a wave wrote more than one, the one with the largest absolute
    slope is the one a comparison should watch — that is the drift.
    """
    profiles: list[GrainProfile] = []
    for agent in agents:
        spec = agent.spec or AGENTS.get(agent.agent)
        if spec is None:
            continue
        for prefix in spec.namespaces:
            if prefix not in EXTENT_PREFIXES:
                continue
            profile = grain_of(agent, prefix)
            if profile is not None:
                profiles.append(profile)
    if not profiles:
        return None
    return max(profiles, key=lambda item: abs(item.slope))


# --------------------------------------------------------------------------- #
# Drift
# --------------------------------------------------------------------------- #

def compare_scores(before: WaveScore, after: WaveScore) -> Drift:
    """Whether the later score of one wave is a regression."""
    reasons: list[str] = []
    like = bool(before.prompt_hash) and before.prompt_hash == after.prompt_hash
    if before.prompt_hash and after.prompt_hash and not like:
        reasons.append("prompt set moved; not like for like")

    new_keys = tuple(k for k in after.first_cause_keys if k not in before.first_cause_keys)
    gone_keys = tuple(k for k in before.first_cause_keys if k not in after.first_cause_keys)
    if new_keys:
        reasons.append(f"{len(new_keys)} new first-cause finding(s)")

    acc_delta: float | None = None
    if before.accuracy is not None and after.accuracy is not None:
        acc_delta = round(after.accuracy - before.accuracy, 4)
        if acc_delta < 0:
            reasons.append(f"accuracy {before.accuracy} → {after.accuracy}")

    grain_before = before.grain.slope if before.grain else None
    grain_after = after.grain.slope if after.grain else None
    if (
        grain_before is not None
        and grain_after is not None
        and grain_after > grain_before + GRAIN_SLOPE_DELTA
    ):
        reasons.append(f"grain slope {grain_before} → {grain_after}")

    unparsed_delta = after.unparsed - before.unparsed
    if unparsed_delta > 0:
        reasons.append(f"unparsed calls {before.unparsed} → {after.unparsed}")

    drifted = bool(new_keys) or (
        acc_delta is not None and acc_delta < 0
    ) or (
        grain_before is not None
        and grain_after is not None
        and grain_after > grain_before + GRAIN_SLOPE_DELTA
    ) or unparsed_delta > 0

    return Drift(
        wave=after.wave,
        like_for_like=like or not (before.prompt_hash and after.prompt_hash),
        new_keys=new_keys,
        gone_keys=gone_keys,
        accuracy_before=before.accuracy,
        accuracy_after=after.accuracy,
        accuracy_delta=acc_delta,
        grain_slope_before=grain_before,
        grain_slope_after=grain_after,
        unparsed_delta=unparsed_delta,
        drifted=drifted,
        reasons=tuple(reasons),
    )


# --------------------------------------------------------------------------- #
# Persist / render
# --------------------------------------------------------------------------- #

def save_wave(score: WaveScore, sandbox: Path | str) -> Path:
    """Write this run's `eval/wave_<w>.json`. Does not touch `latest.json`.

    The rollup is the baseline a later `--compare` reads. The runner
    rewriting it after every wave would make the next compare a no-op.
    """
    root = Path(sandbox) / P.EVAL_DIR
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"wave_{score.wave}.json"
    path.write_text(
        json.dumps(score.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path


def save_scores(scores: dict[str, WaveScore], sandbox: Path | str) -> Path:
    """Write every wave file and the rollup."""
    root = Path(sandbox) / P.EVAL_DIR
    root.mkdir(parents=True, exist_ok=True)
    for score in scores.values():
        (root / f"wave_{score.wave}.json").write_text(
            json.dumps(score.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return _write_latest(root, scores)


def load_scores(sandbox: Path | str) -> dict[str, WaveScore]:
    """The last rollup, or the per-wave files if the rollup is missing."""
    root = Path(sandbox) / P.EVAL_DIR
    latest = root / LATEST
    if latest.is_file():
        raw = _read_json(latest)
        if isinstance(raw, dict) and isinstance(raw.get("waves"), dict):
            return {
                wave: WaveScore.from_dict(row)
                for wave, row in raw["waves"].items()
                if isinstance(row, dict)
            }
    scores: dict[str, WaveScore] = {}
    for wave in WAVE_ORDER:
        path = root / f"wave_{wave}.json"
        if not path.is_file():
            continue
        raw = _read_json(path)
        if isinstance(raw, dict):
            scores[wave] = WaveScore.from_dict(raw)
    return scores


def _write_latest(root: Path, scores: dict[str, WaveScore]) -> Path:
    path = root / LATEST
    document = {
        "format": "storyatom.eval/v1",
        "waves": {wave: scores[wave].to_dict() for wave in WAVE_ORDER if wave in scores},
    }
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def render_scores(scores: dict[str, WaveScore]) -> str:
    """One table, wave order, readable without opening a file."""
    lines = [
        f"  {'wave':<6}{'agents':>8}{'calls':>8}{'emit':>8}"
        f"{'find':>8}{'1st':>6}{'acc':>8}{'grain':>10}",
    ]
    for wave in WAVE_ORDER:
        score = scores.get(wave)
        if score is None:
            continue
        ran = len(score.agents) if score.calls else 0
        acc = "  skip" if score.accuracy is None else f"{score.accuracy:8.3f}"
        grain = ""
        if score.grain is not None:
            grain = f"{score.grain.slope:+.2f}"
        lines.append(
            f"  {wave:<6}{ran:>8}{score.calls:>8}{score.emitted:>8}"
            f"{score.findings:>8}{score.first_causes:>6}{acc:>8}{grain:>10}"
        )
    return "\n".join(lines) + "\n"


def render_drift(rows: Iterable[Drift]) -> str:
    lines = []
    for drift in rows:
        mark = "DRIFT" if drift.drifted else "held"
        acc = (
            f"{drift.accuracy_before} → {drift.accuracy_after}"
            if drift.accuracy_delta is not None
            else "n/a"
        )
        why = "; ".join(drift.reasons) if drift.reasons else "no movement"
        lines.append(f"  {drift.wave:<6}{mark:<7}{acc:<24}{why}")
    return "\n".join(lines) + ("\n" if lines else "")
