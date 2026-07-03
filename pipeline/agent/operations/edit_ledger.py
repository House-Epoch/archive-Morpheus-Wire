"""Append-only edit ledger + opt-in idempotency for Morpheus mutating tools.

Every mutating media/graph tool records a structured ledger entry so the agent
can answer "did this already happen?" and operators get a forensic trail of
what changed. The ledger lives at ``logs/edit_ledger.jsonl`` (one JSON object
per line).

Idempotency is *opt-in*: a caller that wants a retry to be safe passes an
``idempotency_key``; if a prior entry with that key exists, the tool returns the
recorded result instead of redoing the work. Without a key, calls are always
recorded but never short-circuited — so legitimate repeats (e.g. a deliberate
second re-roll of the same frame) still run.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("agent.operations.edit_ledger")

LEDGER_REL_PATH = "logs/edit_ledger.jsonl"


def ledger_path(project_dir: Path) -> Path:
    return Path(project_dir) / LEDGER_REL_PATH


def append_ledger_entry(
    project_dir: Path,
    *,
    tool: str,
    target_ids: list[str] | None = None,
    result: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    commit_id: str | None = None,
) -> dict[str, Any]:
    """Append one ledger entry and return it. Never raises on write failure."""
    entry: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "tool": str(tool),
        "target_ids": [str(t) for t in (target_ids or [])],
        "idempotency_key": idempotency_key,
        "commit_id": commit_id,
        "result": result if isinstance(result, dict) else {},
    }
    # Serialize defensively: a non-JSON-serializable value in result must not
    # raise and break the edit this is recording (default=str handles most;
    # a hard failure drops the result rather than propagating).
    try:
        line = json.dumps(entry, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        safe = {**entry, "result": {"_note": "result omitted: not JSON-serializable"}}
        line = json.dumps(safe, ensure_ascii=False, default=str)
    path = ledger_path(project_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        # The ledger is an audit aid, not a correctness gate — a write failure
        # must not break the edit it is recording.
        logger.warning("edit_ledger: could not append entry for tool=%s", tool)
    return entry


def _iter_entries(project_dir: Path) -> list[dict[str, Any]]:
    path = ledger_path(project_dir)
    if not path.exists():
        return []
    entries: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                entries.append(obj)
    except OSError:
        logger.warning("edit_ledger: could not read ledger")
    return entries


def find_entry_by_key(project_dir: Path, idempotency_key: str) -> dict[str, Any] | None:
    """Return the most recent ledger entry with this idempotency key, if any."""
    key = str(idempotency_key or "").strip()
    if not key:
        return None
    for entry in reversed(_iter_entries(project_dir)):
        if str(entry.get("idempotency_key") or "") == key:
            return entry
    return None


def read_ledger(
    project_dir: Path,
    *,
    limit: int = 20,
    frame_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return the most recent ledger entries (newest last), optionally filtered
    to entries whose target_ids include ``frame_id``."""
    entries = _iter_entries(project_dir)
    if frame_id:
        wanted = str(frame_id).strip()
        entries = [e for e in entries if wanted in [str(t) for t in (e.get("target_ids") or [])]]
    if limit and limit > 0:
        entries = entries[-int(limit):]
    return entries
