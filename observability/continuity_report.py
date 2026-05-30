"""Mechanical (deterministic) contact-point report log for continuity debugging.

This is the observability spine for the directional/continuity integration: every
continuity *contact point* (camera_facing resolution, FrameCastVisible blocking,
cardinal-location selection, the directional-engine solve, REP sensitivity
submission, the 2D composition output) appends one structured JSON line here so a
localhost run can be debugged MECHANICALLY — no LLM, no guessing about what each
pass did.

Gated by ``MORPHEUSWIRE_CONTINUITY_REPORT_DIR``. When unset every call is a no-op
and this module is invisible (one extra function call per contact point). When
set, records are appended to ``<dir>/continuity_contacts.jsonl``.

Modeled on ``pipeline/llm/_prompt_trace.py``. Fail-safe by contract: observability
must NEVER raise into a pipeline run, so every path swallows its own errors.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_DIR_ENV = "MORPHEUSWIRE_CONTINUITY_REPORT_DIR"
_FILENAME = "continuity_contacts.jsonl"

# Canonical contact-point tags (string constants so call sites and the report
# reader agree). Add new tags here as contact points are instrumented.
CP_CAMERA_FACING = "camera_facing"
CP_BLOCKING = "frame_cast_blocking"
CP_CARDINAL_LOCATION = "cardinal_location_ref"
CP_LOCATION_GRID_CUT = "location_grid_cut"
CP_DIRECTIONAL_SOLVE = "directional_solve"
CP_REP_SENSITIVITY = "rep_sensitivity"
CP_COMPOSITION_2D = "composition_2d"

# Source of the value at this contact point — the key debug signal.
SRC_ENGINE = "engine"        # deterministic directional engine
SRC_LLM = "llm"              # authored by an LLM pass (the drift-prone path)
SRC_FALLBACK = "fallback"    # default/empty/grid fallback (the silent-degrade path)
SRC_MECHANICAL = "mechanical"  # deterministic non-engine code (e.g. PIL crop)


def _report_path() -> Path | None:
    raw = os.getenv(_DIR_ENV, "").strip()
    if not raw:
        return None
    try:
        root = Path(raw)
        root.mkdir(parents=True, exist_ok=True)
        return root / _FILENAME
    except Exception:  # noqa: BLE001 - observability never breaks the run
        return None


def enabled() -> bool:
    return bool(os.getenv(_DIR_ENV, "").strip())


def _jsonable(value: Any) -> Any:
    try:
        json.dumps(value)
        return value
    except Exception:  # noqa: BLE001
        return str(value)


def record_contact(
    contact_point: str,
    *,
    frame_id: str = "",
    source: str = "",
    project_id: str = "",
    **payload: Any,
) -> None:
    """Append one mechanical contact-point record. No-op when unset; never raises.

    ``contact_point`` — one of the CP_* tags. ``source`` — one of the SRC_* tags
    (engine|llm|fallback|mechanical), the load-bearing debug signal: it tells you
    at a glance whether a contact point is driven by the deterministic engine or
    is silently degrading to an LLM/fallback value. ``payload`` — the concrete
    inputs/outputs at this contact point (e.g. camera_facing, position, depth,
    variant_path, selected, exists).
    """
    path = _report_path()
    if path is None:
        return
    try:
        row = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "contact_point": contact_point,
            "frame_id": frame_id,
            "project_id": project_id,
            "source": source,
            "payload": {k: _jsonable(v) for k, v in payload.items()},
        }
        line = json.dumps(row, default=str)
        with _LOCK:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except Exception:  # noqa: BLE001 - observability never breaks the run
        return


def read_records(report_dir: str | Path) -> list[dict[str, Any]]:
    """Read back all contact-point records for mechanical debugging/assertions."""
    path = Path(report_dir) / _FILENAME
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    except Exception:  # noqa: BLE001
        return rows
    return rows


def summarize(report_dir: str | Path) -> dict[str, Any]:
    """Mechanical summary for the localhost fast-debug loop.

    Returns per-contact-point counts bucketed by source so you can see at a
    glance how many frames are engine-driven vs LLM vs silently falling back.
    """
    rows = read_records(report_dir)
    by_cp: dict[str, dict[str, int]] = {}
    for r in rows:
        cp = str(r.get("contact_point", "?"))
        src = str(r.get("source", "?")) or "?"
        by_cp.setdefault(cp, {})
        by_cp[cp][src] = by_cp[cp].get(src, 0) + 1
    return {"total_records": len(rows), "by_contact_point": by_cp}


__all__ = [
    "record_contact",
    "read_records",
    "summarize",
    "enabled",
    "CP_CAMERA_FACING",
    "CP_BLOCKING",
    "CP_CARDINAL_LOCATION",
    "CP_LOCATION_GRID_CUT",
    "CP_DIRECTIONAL_SOLVE",
    "CP_REP_SENSITIVITY",
    "CP_COMPOSITION_2D",
    "SRC_ENGINE",
    "SRC_LLM",
    "SRC_FALLBACK",
    "SRC_MECHANICAL",
]
