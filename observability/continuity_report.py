"""Mechanical (deterministic) contact-point report log for continuity debugging.

This is the observability spine for the directional/continuity integration: every
continuity *contact point* (camera_facing resolution, FrameCastVisible blocking,
cardinal-location selection, the directional-engine solve, REP sensitivity
submission, the 2D composition output) appends one structured JSON line here so a
localhost run can be debugged MECHANICALLY — no LLM, no guessing about what each
pass did.

ON BY DEFAULT for project runs: records land in ``<project>/logs/
continuity_contacts.jsonl`` via the per-call ``report_dir`` argument (passed by
call sites that know the project dir) or the process default set by
``set_default_report_dir`` (``GraphStore.__init__`` sets it to the project's
``logs/`` dir). ``MORPHEUSWIRE_CONTINUITY_REPORT_DIR`` remains the explicit
override (tests, harness runs) and takes precedence over both. Only when none
of the three is available does a call degrade to a no-op.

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

# Process-default report directory — the catch-all for call sites that don't
# know the project dir. Set by GraphStore.__init__ to ``<project>/logs`` so
# every pipeline phase that loads a graph gets default-on contact logging.
# Per-call ``report_dir`` should still be preferred where the project dir is
# in hand (a gateway process can touch several projects' GraphStores).
_DEFAULT_DIR: Path | None = None


def set_default_report_dir(directory: str | Path | None) -> None:
    """Set the process-default contact-log directory (a project's ``logs/``).

    ``MORPHEUSWIRE_CONTINUITY_REPORT_DIR`` still takes precedence when set.
    Never raises — observability must not break the run.
    """
    global _DEFAULT_DIR
    try:
        _DEFAULT_DIR = Path(directory) if directory else None
    except Exception:  # noqa: BLE001 - observability never breaks the run
        _DEFAULT_DIR = None

# Canonical contact-point tags (string constants so call sites and the report
# reader agree). Add new tags here as contact points are instrumented.
CP_CAMERA_FACING = "camera_facing"
CP_BLOCKING = "frame_cast_blocking"
CP_CARDINAL_LOCATION = "cardinal_location_ref"
CP_LOCATION_GRID_CUT = "location_grid_cut"
CP_DIRECTIONAL_SOLVE = "directional_solve"
CP_REP_SENSITIVITY = "rep_sensitivity"
CP_COMPOSITION_2D = "composition_2d"
# API-boundary image provenance: the exact reference images (sha256 + source
# paths, in send order) attached to one frame-generation request.
CP_FRAME_IMAGE_REFS = "frame_image_refs"

# Source of the value at this contact point — the key debug signal.
SRC_ENGINE = "engine"        # deterministic directional engine
SRC_LLM = "llm"              # authored by an LLM pass (the drift-prone path)
SRC_FALLBACK = "fallback"    # default/empty/grid fallback (the silent-degrade path)
SRC_MECHANICAL = "mechanical"  # deterministic non-engine code (e.g. PIL crop)


def _report_path(report_dir: str | Path | None = None) -> Path | None:
    """Resolve the contact-log path: env override > per-call dir > process default."""
    raw = os.getenv(_DIR_ENV, "").strip()
    candidate: Path | None = None
    if raw:
        candidate = Path(raw)
    elif report_dir:
        try:
            candidate = Path(report_dir)
        except Exception:  # noqa: BLE001
            candidate = None
    if candidate is None:
        candidate = _DEFAULT_DIR
    if candidate is None:
        return None
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate / _FILENAME
    except Exception:  # noqa: BLE001 - observability never breaks the run
        return None


def enabled(report_dir: str | Path | None = None) -> bool:
    return bool(
        os.getenv(_DIR_ENV, "").strip() or report_dir or _DEFAULT_DIR is not None
    )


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
    report_dir: str | Path | None = None,
    **payload: Any,
) -> None:
    """Append one mechanical contact-point record. Never raises.

    ``contact_point`` — one of the CP_* tags. ``source`` — one of the SRC_* tags
    (engine|llm|fallback|mechanical), the load-bearing debug signal: it tells you
    at a glance whether a contact point is driven by the deterministic engine or
    is silently degrading to an LLM/fallback value. ``payload`` — the concrete
    inputs/outputs at this contact point (e.g. camera_facing, position, depth,
    variant_path, selected, exists). ``report_dir`` — the project's ``logs/``
    dir when the call site knows it; the env override and process default are
    consulted otherwise (see :func:`_report_path`).
    """
    path = _report_path(report_dir)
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
    "set_default_report_dir",
    "CP_CAMERA_FACING",
    "CP_BLOCKING",
    "CP_CARDINAL_LOCATION",
    "CP_FRAME_IMAGE_REFS",
    "CP_LOCATION_GRID_CUT",
    "CP_DIRECTIONAL_SOLVE",
    "CP_REP_SENSITIVITY",
    "CP_COMPOSITION_2D",
    "SRC_ENGINE",
    "SRC_LLM",
    "SRC_FALLBACK",
    "SRC_MECHANICAL",
]
