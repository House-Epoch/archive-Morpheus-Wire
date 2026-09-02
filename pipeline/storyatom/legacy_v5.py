"""Legacy narrative-v5 is a stored, read-only snapshot.

A project that has ``graph/narrative_graph.v5.json`` but no Story Atom
package is ``legacy_v5``. The file stays on disk for the shell to read.
Nothing may rewrite it after it is sealed. Story Atom takeover jobs
(``atom_outline`` / ``script_generation`` / ``sa_takeover``) populate a
real SA sandbox and must not debit the user wallet.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

V5_RELATIVE = "graph/narrative_graph.v5.json"
LEGACY_MIRROR_RELATIVE = "graph/narrative_graph.json"
ARCHIVE_RELATIVE = "graph/legacy_v5.snapshot.json"
STORY_SOURCE_RELATIVE = "graph/story_source.json"

SOURCE_STORY_ATOM = "story_atom"
SOURCE_LEGACY_V5 = "legacy_v5"
SOURCE_EMPTY = "empty"

TAKEOVER_JOBS = frozenset({"atom_outline", "script_generation", "sa_takeover"})


class LegacyV5ReadOnlyError(RuntimeError):
    """Raised when a caller tries to mutate a sealed or superseded v5 file."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_text(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _sha256_payload(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return _sha256_text(raw)


def v5_path(project_dir: Path | str) -> Path:
    return Path(project_dir) / V5_RELATIVE


def story_source_path(project_dir: Path | str) -> Path:
    return Path(project_dir) / STORY_SOURCE_RELATIVE


def is_story_atom_ready(project_dir: Path | str) -> bool:
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir, load_project_graph

        sandbox = find_sandbox_dir(project_dir)
        if sandbox is None:
            return False
        graph = load_project_graph(sandbox)
        return bool(isinstance(graph, dict) and (graph.get("nodes") or []))
    except Exception:  # noqa: BLE001 - unreadable SA is not ready
        return False


def has_v5_file(project_dir: Path | str) -> bool:
    """True when any stored legacy graph is present.

    Live 2026-08-12: older titles (Miles, 1948, …) keep story in
    ``graph/narrative_graph.json`` (schema 3), not ``narrative_graph.v5.json``.
    Both are sealed read-only sources.
    """
    root = Path(project_dir)
    for relative in (V5_RELATIVE, LEGACY_MIRROR_RELATIVE, ARCHIVE_RELATIVE):
        path = root / relative
        if path.is_file() and path.stat().st_size > 0:
            return True
    return False


def classify_story_source(project_dir: Path | str) -> str:
    if is_story_atom_ready(project_dir):
        return SOURCE_STORY_ATOM
    if has_v5_file(project_dir):
        return SOURCE_LEGACY_V5
    record = load_story_source_record(project_dir)
    if str(record.get("source") or "") == SOURCE_LEGACY_V5:
        return SOURCE_LEGACY_V5
    return SOURCE_EMPTY


def story_atom_owns_project(project_dir: Path | str) -> bool:
    """True when NarrativeGraphV5 must not be written or used as live authority.

    Story Atom is ready as soon as the sandbox has nodes. A hollow sandbox is
    still an authored-graph project — the worker already fail-closes that case
    — so leftover ``narrative_graph.v5.json`` must not become a second source
    of truth. New onboarding also defaults to ``storyEngine=storyatom``; those
    projects must not grow a phase-0 v5 scaffold before the vendor runs.

    A stored v5-only leftover with no Story Atom sandbox stays a compatibility
    graph, even if onboarding omitted an explicit ``storyEngine`` key.
    """
    if is_story_atom_ready(project_dir):
        return True
    try:
        from pipeline.project_runtime_config import (
            STORY_ENGINE_ENSEMBLE,
            read_onboarding_config,
            story_engine_from_config,
        )

        config = read_onboarding_config(Path(project_dir))
        engine = story_engine_from_config(config)
    except Exception:  # noqa: BLE001 - missing onboarding is not an ensemble opt-out
        config = {}
        engine = ""
    if engine == STORY_ENGINE_ENSEMBLE:
        return False
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        if find_sandbox_dir(Path(project_dir)) is not None:
            return True
    except Exception:  # noqa: BLE001 - unreadable SA still may be configured
        pass
    if not config:
        return False
    stored = str(config.get("storyEngine") or config.get("story_engine") or "").strip().lower()
    env_raw = str(os.getenv("MORPHEUSWIRE_STORY_ENGINE") or "").strip().lower()
    if stored == "storyatom" or env_raw == "storyatom":
        return True
    return classify_story_source(project_dir) != SOURCE_LEGACY_V5


def load_story_source_record(project_dir: Path | str) -> dict[str, Any]:
    path = story_source_path(project_dir)
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def load_legacy_v5(project_dir: Path | str) -> dict[str, Any] | None:
    for relative in (ARCHIVE_RELATIVE, V5_RELATIVE, LEGACY_MIRROR_RELATIVE):
        path = Path(project_dir) / relative
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(payload, dict) and payload:
            return payload
    return None


def ensure_legacy_v5_frozen(project_dir: Path | str) -> dict[str, Any] | None:
    """Seal a v5-only project: archive the file and mark it read-only.

    Idempotent. Does nothing when Story Atom is already ready or there is
    no v5 file to freeze.
    """
    root = Path(project_dir)
    existing = load_story_source_record(root)
    if existing.get("source") == SOURCE_STORY_ATOM and existing.get("writable") is False:
        # Already sealed. This used to rewrite the record with a fresh
        # updated_at on every graph open, so each directory read or status
        # poll touched every project's tree and re-parsed its graph to decide
        # to write the same sentence again.
        return existing
    if is_story_atom_ready(root) or story_atom_owns_project(root):
        record = {
            "source": SOURCE_STORY_ATOM,
            "writable": False,
            "updated_at": _now(),
        }
        _write_json(story_source_path(root), record)
        return record
    try:
        from pipeline.project_runtime_config import (
            STORY_ENGINE_ENSEMBLE,
            read_onboarding_config,
            story_engine_from_config,
        )

        config = read_onboarding_config(root)
        if story_engine_from_config(config) == STORY_ENGINE_ENSEMBLE:
            return None
    except Exception:  # noqa: BLE001 - missing onboarding keeps the freeze path
        pass
    if not has_v5_file(root):
        return None

    source_file = next(
        (
            root / relative
            for relative in (V5_RELATIVE, LEGACY_MIRROR_RELATIVE, ARCHIVE_RELATIVE)
            if (root / relative).is_file() and (root / relative).stat().st_size > 0
        ),
        None,
    )
    if source_file is None:
        return None
    raw = source_file.read_text(encoding="utf-8")
    checksum = _sha256_text(raw)
    archive = root / ARCHIVE_RELATIVE
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.is_file():
        archive.write_text(raw, encoding="utf-8")
    record = {
        "source": SOURCE_LEGACY_V5,
        "writable": False,
        "checksum": checksum,
        "archive": ARCHIVE_RELATIVE,
        "sealed_at": load_story_source_record(root).get("sealed_at") or _now(),
        "updated_at": _now(),
    }
    _write_json(story_source_path(root), record)
    return record


def is_legacy_takeover_job(project_dir: Path | str, job_name: str) -> bool:
    """Authoring jobs on a sealed v5-only project populate SA at $0 charge."""
    name = str(job_name or "").strip().lower()
    if name not in TAKEOVER_JOBS:
        return False
    return classify_story_source(project_dir) == SOURCE_LEGACY_V5


def assert_v5_writable(project_dir: Path | str, payload: dict[str, Any] | None = None) -> None:
    """Raise if the caller would mutate a sealed or superseded v5 graph."""
    if story_atom_owns_project(project_dir):
        raise LegacyV5ReadOnlyError(
            "Story Atom owns this project; narrative_graph.v5.json is read-only debris"
        )
    record = load_story_source_record(project_dir)
    if record.get("writable") is False:
        if payload is None:
            raise LegacyV5ReadOnlyError("legacy v5 snapshot is sealed read-only")
        sealed = str(record.get("checksum") or "")
        incoming = _sha256_payload(payload)
        # Restore of the exact sealed bytes is allowed (hydrate). A different
        # payload is a mutation and is not.
        archived = Path(project_dir) / ARCHIVE_RELATIVE
        if archived.is_file():
            exact = _sha256_text(archived.read_text(encoding="utf-8"))
            raw_incoming = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
            if _sha256_text(raw_incoming) == exact or incoming == sealed:
                return
        if sealed and incoming == sealed:
            return
        raise LegacyV5ReadOnlyError("legacy v5 snapshot is sealed read-only")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


__all__ = [
    "ARCHIVE_RELATIVE",
    "LegacyV5ReadOnlyError",
    "SOURCE_EMPTY",
    "SOURCE_LEGACY_V5",
    "SOURCE_STORY_ATOM",
    "STORY_SOURCE_RELATIVE",
    "TAKEOVER_JOBS",
    "V5_RELATIVE",
    "assert_v5_writable",
    "classify_story_source",
    "ensure_legacy_v5_frozen",
    "has_v5_file",
    "is_legacy_takeover_job",
    "is_story_atom_ready",
    "load_legacy_v5",
    "load_story_source_record",
    "story_atom_owns_project",
    "story_source_path",
    "v5_path",
]
