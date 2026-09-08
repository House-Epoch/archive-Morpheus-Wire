"""Story edits as Story Atom patch sets (ADR-010).

Morpheus's graph tools used to write straight into ``graph/project_graph.json``.
That file is Story Atom's *projection*: the runner authors from ``store.db``
and re-exports the JSON after every stage, so an edit made in chat before the
next stage ran was overwritten by that stage.

This module keeps the projection edit for immediate display and adds the part
that was missing: the same change as a **patch set** in the vendor's own shape,
written to ``story_atom/<sandbox>/asks/ask_NNNN.json``, so that

* ``python -m storyatom apply --patchset ask_NNNN`` writes it into the store,
  locks the field (a re-run of the owning wave keeps it) and marks the
  dependents stale;
* :func:`drain_pending_asks` applies every pending ask **before a wave runs**,
  which is what makes an outline edit survive Script.

The vendor is never imported (see ``pipeline/storyatom/__init__``): the ask is
plain JSON and the apply is a subprocess through the engine.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pipeline.storyatom.agent_edit import (
    EditImpact,
    GraphEditError,
    edit_impact,
    find_nodes,
)
from pipeline.storyatom.graph_edit import GraphEdit, set_node_fields
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.v15_graph import find_sandbox_dir

if TYPE_CHECKING:  # pragma: no cover - typing only
    from pipeline.storyatom.adapter import StoryAtomEngine, StoryAtomRunResult

LOGGER = logging.getLogger("morpheuswire.story_patch")

#: The vendor's own location for proposals (``storyatom.sandbox.paths.ASKS_DIR``).
ASKS_DIR = "asks"

STATUS_PENDING = "pending"
STATUS_APPLIED = "applied"

# Fields that identify a node rather than describe it; the vendor refuses them
# too, but refusing here keeps a bad proposal out of the asks directory.
_PROTECTED_FIELDS = frozenset({"cid", "id", "guid", "type", "wave", "edges", "cid_history"})


class StoryPatchError(GraphEditError):
    """A story edit could not be proposed or applied."""


@dataclass(frozen=True, slots=True)
class FieldPatch:
    """One ``{node, field, before, after}`` in the vendor's patch shape."""

    cid: str
    field: str
    after: Any
    before: Any = None
    before_absent: bool = False
    why: str = ""
    scope: str | None = None

    def to_vendor(self) -> dict[str, Any]:
        out: dict[str, Any] = {"cid": self.cid, "field": self.field, "why": self.why, "scope": self.scope}
        if self.before_absent:
            out["before_absent"] = True
        else:
            out["before"] = self.before
        out["after"] = self.after
        return out

    @classmethod
    def from_vendor(cls, row: dict[str, Any]) -> "FieldPatch":
        return cls(
            cid=str(row.get("cid") or ""),
            field=str(row.get("field") or ""),
            after=row.get("after"),
            before=row.get("before"),
            before_absent=bool(row.get("before_absent")),
            why=str(row.get("why") or ""),
            scope=row.get("scope"),
        )


@dataclass(slots=True)
class StoryAsk:
    """A proposed story edit on disk, in the vendor's ``asks/`` shape."""

    ask_id: str
    path: Path
    request: str
    patches: list[FieldPatch] = field(default_factory=list)
    status: str = STATUS_PENDING
    actor: str = ""
    created_at: str = ""
    applied_at: str = ""
    last_error: str = ""
    impact: dict[str, Any] = field(default_factory=dict)

    @property
    def cids(self) -> list[str]:
        return list(dict.fromkeys(patch.cid for patch in self.patches))

    def updates_for(self, cid: str) -> dict[str, Any]:
        return {patch.field: patch.after for patch in self.patches if patch.cid == cid}

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.ask_id,
            "request": self.request,
            "patches": [patch.to_vendor() for patch in self.patches],
            "alternatives": [],
            "blast_radius": [],
            "recommendation": (
                f"Apply: {len(self.patches)} field(s) the user asked for, then the "
                "dependents are marked stale."
            ),
            # Morpheus's own bookkeeping; the vendor reads only the keys above.
            "status": self.status,
            "actor": self.actor,
            "created_at": self.created_at,
            "applied_at": self.applied_at,
            "last_error": self.last_error,
            "morpheus": {"impact": self.impact},
        }

    @classmethod
    def from_dict(cls, path: Path, payload: dict[str, Any]) -> "StoryAsk":
        morpheus = payload.get("morpheus") if isinstance(payload.get("morpheus"), dict) else {}
        return cls(
            ask_id=str(payload.get("id") or path.stem),
            path=path,
            request=str(payload.get("request") or ""),
            patches=[
                FieldPatch.from_vendor(row)
                for row in payload.get("patches") or []
                if isinstance(row, dict)
            ],
            status=str(payload.get("status") or STATUS_PENDING),
            actor=str(payload.get("actor") or ""),
            created_at=str(payload.get("created_at") or ""),
            applied_at=str(payload.get("applied_at") or ""),
            last_error=str(payload.get("last_error") or ""),
            impact=dict(morpheus.get("impact") or {}),
        )

    def save(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
        return self.path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def asks_dir(sandbox_dir: Path | str) -> Path:
    return Path(sandbox_dir) / ASKS_DIR


def _next_ask_id(sandbox_dir: Path) -> str:
    directory = asks_dir(sandbox_dir)
    directory.mkdir(parents=True, exist_ok=True)
    n = 1
    while (directory / f"ask_{n:04d}.json").exists():
        n += 1
    return f"ask_{n:04d}"


def load_ask(path: Path | str) -> StoryAsk:
    target = Path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError) as exc:
        raise StoryPatchError(f"{target} is not a readable patch set: {exc}") from exc
    if not isinstance(payload, dict):
        raise StoryPatchError(f"{target} does not hold a patch set object")
    return StoryAsk.from_dict(target, payload)


def list_asks(sandbox_dir: Path | str) -> list[StoryAsk]:
    directory = asks_dir(sandbox_dir)
    if not directory.is_dir():
        return []
    out: list[StoryAsk] = []
    for path in sorted(directory.glob("ask_*.json")):
        try:
            out.append(load_ask(path))
        except StoryPatchError:
            LOGGER.warning("story_ask_unreadable path=%s", path, exc_info=True)
    return out


def pending_asks(sandbox_dir: Path | str) -> list[StoryAsk]:
    return [ask for ask in list_asks(sandbox_dir) if ask.status == STATUS_PENDING]


def pending_project_asks(project_dir: Path | str) -> list[StoryAsk]:
    """Pending edits in the current cloud-hydrated project scaffold."""
    sandbox = find_sandbox_dir(Path(project_dir))
    return pending_asks(sandbox) if sandbox is not None else []


def _projection_node(project_dir: Path, cid: str) -> tuple[str, dict[str, Any]]:
    """The node as the projection shows it, with its raw fields and scope."""
    sa = open_story_atom_graph(project_dir)
    node = sa.node(cid)
    if node is None:
        found = find_nodes(sa, cid, limit=1)
        node = sa.node(found[0].cid) if found else None
    if node is None:
        raise StoryPatchError(f"no node {cid} in the graph")
    resolved = str(node.get("cid") or cid)
    return resolved, node


def _raw_fields_and_scope(project_dir: Path, cid: str) -> tuple[dict[str, Any], str | None]:
    """Authored ``fields`` and ``scope`` straight from the projection file.

    ``StoryAtomGraph.node`` hoists fields onto the row; the vendor's ``before``
    must be the authored value and the vendor's ``scope`` must name the medium
    the node belongs to, so both are read from the raw document.
    """
    from pipeline.storyatom.graph_edit import resolve_project_graph_path

    path = resolve_project_graph_path(project_dir)
    if path is None:
        return {}, None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return {}, None
    for node in payload.get("nodes") or []:
        if isinstance(node, dict) and str(node.get("cid") or "") == cid:
            fields = node.get("fields")
            scope = node.get("scope")
            return (dict(fields) if isinstance(fields, dict) else {}), (str(scope) if scope else None)
    return {}, None


def propose_story_edit(
    project_dir: Path | str,
    *,
    cid: str,
    updates: dict[str, Any],
    request: str = "",
    actor: str = "morpheus",
) -> StoryAsk:
    """Write one patch set for ``updates`` on ``cid``. Applies nothing.

    ``request`` is the user's sentence; it is kept on the ask because the
    patch rows the vendor writes carry it as the reason.
    """
    root = Path(project_dir)
    if not isinstance(updates, dict) or not updates:
        raise StoryPatchError(f"no fields given to change on {cid}")
    blocked = sorted(set(updates) & _PROTECTED_FIELDS)
    if blocked:
        raise StoryPatchError(
            f"{', '.join(blocked)} identify the node rather than describe it and cannot be edited"
        )
    sandbox_dir = find_sandbox_dir(root)
    if sandbox_dir is None:
        raise StoryPatchError(f"no Story Atom sandbox under {root}")
    resolved, node = _projection_node(root, str(cid).strip())
    raw_fields, scope = _raw_fields_and_scope(root, resolved)
    why = request.strip() or f"user edit to {resolved}"
    patches: list[FieldPatch] = []
    for key, value in updates.items():
        if key in raw_fields:
            patches.append(FieldPatch(cid=resolved, field=str(key), after=value, before=raw_fields.get(key), why=why, scope=scope))
        elif key in node:
            patches.append(FieldPatch(cid=resolved, field=str(key), after=value, before=node.get(key), why=why, scope=scope))
        else:
            patches.append(FieldPatch(cid=resolved, field=str(key), after=value, before_absent=True, why=why, scope=scope))
    impact: EditImpact = edit_impact(open_story_atom_graph(root), resolved)
    ask_id = _next_ask_id(sandbox_dir)
    ask = StoryAsk(
        ask_id=ask_id,
        path=asks_dir(sandbox_dir) / f"{ask_id}.json",
        request=why,
        patches=patches,
        status=STATUS_PENDING,
        actor=str(actor or "morpheus"),
        created_at=_now(),
        impact=impact.to_dict(),
    )
    ask.save()
    LOGGER.info(
        "story_ask_written ask=%s cid=%s fields=%s actor=%s",
        ask_id,
        resolved,
        ",".join(sorted(updates)),
        ask.actor,
    )
    return ask


def apply_ask_to_projection(project_dir: Path | str, ask: StoryAsk, *, actor: str = "morpheus") -> list[GraphEdit]:
    """Land the ask on the projection now, so the Studio shows it at once.

    The store write happens when the worker drains the ask; until then the
    projection carries the value and the ask carries ``status: pending``.
    """
    edits: list[GraphEdit] = []
    for cid in ask.cids:
        edits.append(
            set_node_fields(
                project_dir,
                cid,
                ask.updates_for(cid),
                reason=f"{ask.ask_id}: {ask.request}",
                actor=actor,
            )
        )
    return edits


def mark_ask(ask: StoryAsk, *, status: str, error: str = "") -> StoryAsk:
    ask.status = status
    ask.last_error = str(error or "")
    if status == STATUS_APPLIED:
        ask.applied_at = _now()
    ask.save()
    return ask


def apply_ask_to_store(
    engine: "StoryAtomEngine",
    *,
    sandbox_root: Path,
    project_id: str,
    ask: StoryAsk,
    approved_by: str,
) -> "StoryAtomRunResult":
    """Write one ask into ``store.db`` through the vendor, and record the outcome."""
    result = engine.apply_patchset(
        sandbox_root=sandbox_root,
        project_id=project_id,
        ask_id=ask.ask_id,
        approved_by=approved_by,
    )
    if result.ok:
        mark_ask(ask, status=STATUS_APPLIED)
        LOGGER.info("story_ask_applied ask=%s project=%s by=%s", ask.ask_id, project_id, approved_by)
    else:
        detail = (result.stderr_tail or result.stdout_tail or f"returncode={result.returncode}").strip()
        ask.last_error = detail[-500:]
        ask.save()
        LOGGER.warning("story_ask_apply_failed ask=%s project=%s detail=%s", ask.ask_id, project_id, detail[-300:])
    return result


def drain_pending_asks(
    engine: "StoryAtomEngine",
    *,
    sandbox_root: Path | str,
    project_id: str,
    approved_by: str = "",
) -> list[dict[str, Any]]:
    """Apply every pending ask before a wave runs. Fail-open, never silent.

    A failed apply keeps the ask pending with ``last_error`` so the next
    drain retries it and a reader can report it; the wave still runs, because
    a stuck proposal must not park production.
    """
    sandbox_dir = Path(sandbox_root) / project_id
    outcomes: list[dict[str, Any]] = []
    for ask in pending_asks(sandbox_dir):
        by = str(approved_by or ask.actor or "morpheus").strip() or "morpheus"
        result = apply_ask_to_store(
            engine,
            sandbox_root=Path(sandbox_root),
            project_id=project_id,
            ask=ask,
            approved_by=by,
        )
        outcomes.append({"ask_id": ask.ask_id, "ok": bool(result.ok), "cids": ask.cids, "error": ask.last_error})
    if outcomes:
        LOGGER.info(
            "story_asks_drained project=%s applied=%d failed=%d",
            project_id,
            sum(1 for row in outcomes if row["ok"]),
            sum(1 for row in outcomes if not row["ok"]),
        )
    return outcomes


__all__ = [
    "ASKS_DIR",
    "STATUS_APPLIED",
    "STATUS_PENDING",
    "FieldPatch",
    "StoryAsk",
    "StoryPatchError",
    "apply_ask_to_projection",
    "apply_ask_to_store",
    "asks_dir",
    "drain_pending_asks",
    "list_asks",
    "load_ask",
    "mark_ask",
    "pending_asks",
    "propose_story_edit",
]
