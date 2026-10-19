"""Where a run stops to be looked at — and what it shows when it does.

Contract §6. A gate is not a pause; a pause is free and useless. A gate is one
rendered view of where the graph disagrees with itself, put in front of a person
at the last moment before the expensive half of the run starts. Roughly twenty
calls sit above the 3.5 gate and hundreds to thousands sit below it, which is the
whole argument for stopping there.

**The gate calls for the report.** `contradiction_agent` is retired, so nothing
in v1.5 produces a cross-reading of the wave's output unless something asks for
one — and the thing that asks is this. `assistant.gate_report` is imported inside
`open_gate` rather than at module scope for two reasons: it is being written
beside this file, and a gate whose report is unavailable should still open with
its nodes, its dangling references and its unclaimed source rather than failing
to open at all. When the report cannot be produced the gate says so in
`report_error`, in the sentence a reader can act on.

**A gate that shows six registries and a good intention is not a gate.** So the
payload carries five things a person can read in one sitting: the wave's new
nodes as document-map pages, the report, every pointer with nothing at the other
end, every stretch of source no extent claims, and the deferred references — the
two wave-2 fields whose id space did not exist when they were written. Four of
those are queries that already exist; the other is the agent reading nobody else
does.

**The gate is where the deferred join is published**, because it is the first
place both halves of it are whole. `cast_agent` names where an extra stands and
`location_agent` names whose account a place rests on, and each of them writes
blind to the namespace the other is minting; `store.resolve_references` matches
those expressions to ids once wave 2 has closed. It resolves nothing in the
graph — the field still says what the agent said — so a reference that did not
join is a row here rather than a silent hole downstream.

Resuming is a file, not a flag in memory. A run that stopped at a gate is a run
somebody walks away from, and the thing that says "this gate was released" has to
survive the process that opened it.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from storyatom.store.db import Store
from storyatom.store.projection import project_node
from storyatom.store.query import Dangling, dangling, unclaimed_rows
from storyatom.store.refs import Reference, resolve_references

if TYPE_CHECKING:  # annotations only
    from storyatom.intake.grid import Grid
    from storyatom.policy import RunPolicy

__all__ = [
    "GATES_DIR",
    "GatePayload",
    "gate_path",
    "is_resumed",
    "open_gate",
    "resume",
    "sandbox_of",
    "write_gate",
]

# Contract §11: sandboxes/<project>/gates/<wave>.json
GATES_DIR = "gates"


@dataclass
class GatePayload:
    """Everything a person needs in front of them to release the next wave."""

    wave: str
    new_nodes: list[str]                    # rendered document-map pages
    report: Any                             # assistant.gate_report's GateReport
    dangling: list[Dangling]
    unclaimed: list[tuple[int, int]]
    # Additive to contract §6, and none of it optional in practice: a gate has to
    # say which project it belongs to, when it opened, and — when the report is
    # missing — why, in a sentence that names what to do about it.
    project: str = ""
    opened_at: str = ""
    report_error: str = ""
    node_cids: list[str] = field(default_factory=list)
    total_rows: int = 0
    # The deferred wave-2 references, joined. Defaulted rather than required
    # because a gate assembled by hand for one wave of a partial store should
    # still open; an empty list means the join found nothing to do, which before
    # wave 2 is the truth.
    references: list[Reference] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "wave": self.wave,
            "project": self.project,
            "opened_at": self.opened_at,
            "resumed": False,
            "new_nodes": list(self.new_nodes),
            "node_cids": list(self.node_cids),
            "report": _jsonable(self.report),
            "report_error": self.report_error,
            "dangling": [asdict(item) for item in self.dangling],
            "unclaimed": [[lo, hi] for lo, hi in self.unclaimed],
            "references": [asdict(item) for item in self.references],
            "total_rows": self.total_rows,
        }

    def render(self) -> str:
        """The gate as one page of markdown, in the order a reader needs it.

        Disagreements first. The rendered nodes are the largest part of the
        payload and the least urgent — a person opens a gate to find out what is
        wrong, and putting sixty document-map pages in front of that answer is
        how a gate becomes a thing people click through.
        """
        lines = [
            f"# GATE — wave {self.wave}",
            "",
            f"- project: {self.project or '(unnamed)'}",
            f"- opened: {self.opened_at}",
            f"- new nodes at this wave: {len(self.new_nodes)}",
            f"- dangling references: {len(self.dangling)}",
            f"- deferred references that did not join: "
            f"{sum(1 for ref in self.references if not ref.resolved)} of "
            f"{len(self.references)}",
            f"- unclaimed stretches of source: {len(self.unclaimed)}",
            "",
            "## The report",
        ]
        if self.report is not None:
            lines.append(_report_text(self.report))
        else:
            lines.append(
                self.report_error
                or "No report. Nothing else in v1.5 produces the cross-reading, so "
                "this gate is showing registries and a good intention."
            )
        lines += ["", "## Dangling references"]
        if self.dangling:
            lines.append("| id | written on | where | detail |")
            lines.append("|---|---|---|---|")
            for item in self.dangling:
                lines.append(
                    f"| {item.cid} | {item.source_cid} | {item.where} | {item.detail} |"
                )
        else:
            lines.append("Every pointer resolves.")

        lines += ["", "## Deferred references"]
        lines.append(
            "The wave-2 fields whose id space did not exist when they were "
            "written — an extra's or a crowd's `place`, a place's `account_of`, "
            "and a place's `object_of` where it is the inside of an object. The "
            "agent named what the source names and cited the coordinate; this is "
            "the join. Nothing below was written back into the graph."
        )
        if self.references:
            lines.append("")
            lines.append("| written on | field | as the source names it | at | joins to |")
            lines.append("|---|---|---|---|---|")
            for ref in self.references:
                lines.append(
                    f"| {ref.source_cid} | {ref.field} | {ref.expression or '—'} | "
                    f"{ref.coordinate or '—'} | "
                    f"{ref.cid + (' · ' + ref.why if ref.why else '') if ref.resolved else ref.why} |"
                )
        else:
            lines.append("")
            lines.append("Nothing in the store carries one.")

        lines += ["", "## Unclaimed source"]
        if self.unclaimed:
            covered = sum(hi - lo + 1 for lo, hi in self.unclaimed)
            lines.append(
                f"{covered} of {self.total_rows} rows are claimed by no extent:"
            )
            for lo, hi in self.unclaimed:
                lines.append(f"- r{lo:04d}-r{hi:04d}")
        elif self.total_rows:
            lines.append("Every row is claimed by something.")
        else:
            lines.append("No grid was supplied, so coverage was not read.")

        lines += ["", f"## The wave's new nodes ({len(self.new_nodes)})", ""]
        lines.extend(self.new_nodes)
        return "\n".join(lines)


def open_gate(
    store: Store,
    wave: str,
    *,
    policy: "RunPolicy",
    grid: "Grid | None" = None,
) -> GatePayload:
    """Assemble the gate for one wave. Reads; changes nothing.

    `grid` is additive to contract §6 and is not optional in spirit: coverage is
    the complement of what the extents claimed, and `assistant.gate_report` reads
    the source too. Without it the gate still opens — with its nodes, its
    dangling references and a report that says what it could not read — because a
    gate that refuses to open teaches people to turn gates off.
    """
    nodes = store.nodes(wave=wave)
    total_rows = len(grid.rows) if grid is not None else 0
    report, report_error = _report(store, grid, policy)
    return GatePayload(
        wave=wave,
        new_nodes=[project_node(node, store) for node in nodes],
        report=report,
        dangling=dangling(store),
        # Scoped the way every other read of a registry is: a scoped run reads
        # its own nodes and the scope-independent ones, and wave 2 writes
        # scope-independent, so this is the whole of both registries either way.
        references=resolve_references(store, scope=policy.scope.name),
        unclaimed=unclaimed_rows(store, total_rows) if total_rows else [],
        project=store.project,
        opened_at=_now(),
        report_error=report_error,
        node_cids=[node.cid for node in nodes],
        total_rows=total_rows,
    )


def write_gate(payload: GatePayload, *, sandbox: Path) -> Path:
    """Persist the gate to `<sandbox>/gates/<wave>.json`. Returns the path.

    The rendered markdown goes beside it, because the JSON is what a resume
    reads and the markdown is what a person reads, and asking somebody to review
    a wave through a JSON blob is asking them not to review it.
    """
    path = gate_path(sandbox, payload.wave)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    path.with_suffix(".md").write_text(payload.render(), encoding="utf-8")
    return path


def gate_path(sandbox: Path, wave: str) -> Path:
    return Path(sandbox) / GATES_DIR / f"{wave}.json"


def is_resumed(sandbox: Path, wave: str) -> bool:
    """Whether this gate has already been released.

    A gate nobody released stops the run every time it is reached, which is what
    makes `run()` idempotent: re-running after a stop reaches the same gate and
    stops again rather than sailing past it.
    """
    path = gate_path(sandbox, wave)
    if not path.is_file():
        return False
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        # A gate file nobody can read has not released anything. Reported by
        # being false: the run stops again, which is the safe direction.
        return False
    return bool(isinstance(stored, dict) and stored.get("resumed"))


def resume(store: Store, wave: str, *, sandbox: Path | None = None) -> None:
    """Release a gate: the next run walks through this wave instead of stopping.

    It records the release on the gate file rather than deleting it. The gate is
    the record of what a person was shown before they said go, and deleting it
    would leave the graph with no account of what was approved.
    """
    root = Path(sandbox) if sandbox is not None else sandbox_of(store)
    path = gate_path(root, wave)
    if not path.is_file():
        raise FileNotFoundError(
            f"no gate is open at wave {wave} for {store.project}: {path} does not "
            f"exist. Nothing is resumed, because nothing stopped."
        )
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["resumed"] = True
    stored["resumed_at"] = _now()
    path.write_text(
        json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def sandbox_of(store: Store) -> Path:
    """`sandboxes/<project>/`, read off the store's own path (contract §11).

    An in-memory store has no sandbox and says so rather than writing a gate to
    the working directory.
    """
    if str(store.path) == ":memory:":
        raise ValueError(
            f"{store.project} is an in-memory store, so it has no sandbox directory "
            f"to write a gate into. Pass sandbox= explicitly."
        )
    return store.path.parent


# --------------------------------------------------------------------------- #
# The report
# --------------------------------------------------------------------------- #

def _report(
    store: Store, grid: "Grid | None", policy: "RunPolicy"
) -> tuple[Any, str]:
    """`assistant.gate_report`, imported late and degraded honestly.

    Imported inside the function because `storyatom/assistant/` is being written
    beside this module, and a gate that cannot import it should still open. Every
    failure returns a sentence naming what is missing — an empty report and no
    explanation is how a gate silently becomes a registry dump.
    """
    if grid is None:
        return (
            None,
            "No report: `assistant.gate_report(store, grid, policy=...)` reads the "
            "source and no grid was passed to `open_gate`.",
        )
    try:
        from storyatom.assistant.gate_report import gate_report
    except ImportError as exc:
        return (
            None,
            "No report: `storyatom.assistant.gate_report` is not importable yet "
            f"({exc}). With contradiction_agent retired, nothing else produces the "
            "cross-reading — this gate is showing its registries and a good "
            "intention until that module lands.",
        )
    try:
        return (gate_report(store, grid, policy=policy), "")
    except Exception as exc:  # noqa: BLE001 - the gate must still open
        # Broad on purpose. The report is one agent's reading; the other three
        # sections are queries over the store and are worth showing on their own.
        # Losing the whole gate because the reading failed is the wrong trade.
        return (
            None,
            f"No report: `assistant.gate_report` raised {type(exc).__name__}: {exc}. "
            f"The nodes, dangling references and unclaimed source below are "
            f"unaffected — they are queries over the store, not a reading of it.",
        )


def _report_text(report: Any) -> str:
    """The report as markdown, however it prefers to render itself."""
    for name in ("render", "to_markdown", "markdown"):
        renderer = getattr(report, name, None)
        if callable(renderer):
            return str(renderer())
    return "```json\n" + json.dumps(_jsonable(report), ensure_ascii=False, indent=2) + "\n```"


def _jsonable(value: Any) -> Any:
    """Serialise whatever the report turned out to be, without demanding a shape."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return _jsonable(to_dict())
    return str(value)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
