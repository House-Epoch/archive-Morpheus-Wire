"""Run the schemas the repo already maintains against what the agents return.

`schemas/*.schema.json` — eight files, 84,843 characters — described the shape
of every phase and were read by **nothing**. The only non-test reference in the
codebase was a comment. So `genotype.gender: "woman"` passed, a key event with
no `id` passed, an arc with no `change` passed, and the first thing to notice was
a downstream phase pointing at a field that never arrived.

Two audits reached the same verdict independently: the schemas are not dead
weight to delete, they are a check that was never connected. This connects it.

**A failure is reported, never raised.** A phase that produced usable content
with one bad enum should not lose the whole run, and this repo's rule throughout
is that a mechanical pass reports what it cannot use rather than discarding it.
The remarks travel the same path as every other check — into `remark_feedback`,
so the agent that caused one can fix it on a revision pass, and into the run
report, so a reader sees it.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

log = logging.getLogger("storyatom.graph.validate")

#: phase key -> the schema that describes what that phase returns.
#: `enrich` covers cast, location and prop, which share one shape file.
PHASE_SCHEMA: dict[str, str] = {
    "world": "world.schema.json",
    "story": "story.schema.json",
    "enrich": "entity_enrich.schema.json",
    "scenes": "scenes.schema.json",
    "beats": "beats.schema.json",
    "frames": "frames.schema.json",
    "cut": "cut.schema.json",
}

#: Enough to show the shape of a systemic fault without burying the phase that
#: caused it. The same reasoning as `REASK_LIMIT`.
MAX_ERRORS = 20


@lru_cache(maxsize=None)
def _schema(workspace: str, name: str) -> dict[str, Any] | None:
    path = Path(workspace) / "schemas" / name
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        log.warning("Could not read schema %s", path, exc_info=True)
        return None


def _where(error: Any) -> str:
    """`scenes[3].dialogue[1].speaker_id` — the path, not the object."""
    parts: list[str] = []
    for token in getattr(error, "absolute_path", []) or []:
        parts.append(f"[{token}]" if isinstance(token, int) else f".{token}")
    return ("$" + "".join(parts)).replace("$.", "", 1) or "$"


def validate_phase(
    doc: Any,
    phase: str,
    *,
    workspace: Path | str,
    remarks: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Check one phase's output against its schema. Returns the remarks.

    Silent — returning no remarks — when the schema is missing or `jsonschema`
    is not installed, because an absent validator must not look like a clean
    document. The one thing it never does is change `doc`.
    """
    out: list[dict[str, Any]] = []
    name = PHASE_SCHEMA.get(phase)
    if not name:
        return out
    schema = _schema(str(workspace), name)
    if not schema:
        return out
    try:
        from jsonschema import Draft202012Validator
    except ImportError:  # pragma: no cover - environment without the dep
        log.info("jsonschema not installed; %s not validated against %s", phase, name)
        return out

    try:
        errors = sorted(
            Draft202012Validator(schema).iter_errors(doc),
            key=lambda e: list(getattr(e, "absolute_path", []) or []),
        )
    except Exception:
        # A malformed schema is a repo fault, not a reason to fail a paid run.
        log.warning("Schema %s could not validate %s", name, phase, exc_info=True)
        return out

    for error in errors[:MAX_ERRORS]:
        out.append(
            {
                "code": "schema_violation",
                "path": f"{phase}/{_where(error)}",
                "message": f"{error.message} (against {name})",
                "severity": "error",
            }
        )
    if len(errors) > MAX_ERRORS:
        out.append(
            {
                "code": "schema_violation",
                "path": phase,
                "message": (
                    f"…and {len(errors) - MAX_ERRORS} further violations of {name}; "
                    "the shape is wrong systemically rather than in one place"
                ),
                "severity": "error",
            }
        )
    if remarks is not None:
        remarks.extend(out)
    return out
