"""Exact local binding for the pinned Story Atom SQLite graph authority.

The binding identifies one vendor sandbox; projected graph JSON is never used
to reconstruct a missing store. No authored story content is created here.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import re
import sqlite3
import sys
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

if not getattr(sys, "frozen", False):
    # Source service starts from apps/morpheus-studio; the repository core is
    # outside that script directory. A frozen build collects core separately.
    repository_root = Path(__file__).resolve().parents[3]
    if str(repository_root) not in sys.path:
        sys.path.insert(0, str(repository_root))

from core.vendor_pins import STORY_ATOM_PINNED_REF, story_vendor_status, vendors_root


BINDING_FORMAT = "morpheus.story-atom-binding/v1"
PROJECT_FORMAT = "morpheus.desktop-project/v1"


@dataclass(frozen=True)
class StoryAtomBinding:
    project_id: str
    sandbox_id: str
    vendor_ref: str
    sandbox: Path


def _vendor_store_class():
    status = story_vendor_status()
    if not status["packagePresent"] or status["pinMatches"] is not True:
        raise RuntimeError("Pinned Story Atom vendor is unavailable or mismatched")
    vendor = vendors_root() / "story_atom"
    if str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    return importlib.import_module("storyatom.store.db").Store


def _project_identity(project_dir: Path, project_id: str) -> None:
    try:
        canonical = str(uuid.UUID(project_id))
        manifest = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
        if (canonical != project_id or not isinstance(manifest, dict) or
                manifest.get("format") != PROJECT_FORMAT or manifest.get("id") != project_id):
            raise ValueError("Desktop project identity is invalid")
        database = project_dir / "project.sqlite"
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT id FROM project LIMIT 1").fetchone()
            if row is None or row[0] != project_id:
                raise ValueError("Desktop project SQL identity differs")
    except (OSError, sqlite3.DatabaseError, json.JSONDecodeError) as exc:
        raise ValueError("Desktop project identity is unavailable") from exc


def _read_binding(project_dir: Path, project_id: str) -> StoryAtomBinding:
    binding_path = project_dir / "story_atom" / "binding.json"
    try:
        record = json.loads(binding_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Story Atom binding is missing or invalid; restore the project backup") from exc
    if not isinstance(record, dict):
        raise ValueError("Story Atom binding is missing or invalid; restore the project backup")
    sandbox_id = record.get("sandboxId")
    if (record.get("format") != BINDING_FORMAT or record.get("projectId") != project_id or
            record.get("vendorRef") != STORY_ATOM_PINNED_REF or
            not isinstance(sandbox_id, str) or not re.fullmatch(r"sa_[0-9a-f]{20}", sandbox_id) or
            sandbox_id != "sa_" + hashlib.sha256(project_id.encode("ascii")).hexdigest()[:20]):
        raise ValueError("Story Atom binding conflicts with the desktop project or vendor pin")
    sandbox = project_dir / "story_atom" / sandbox_id
    if (project_dir / "story_atom").is_symlink() or sandbox.is_symlink():
        raise ValueError("Story Atom binding cannot follow a linked sandbox")
    return StoryAtomBinding(project_id, sandbox_id, STORY_ATOM_PINNED_REF, sandbox)


def _require_store(binding: StoryAtomBinding) -> None:
    path = binding.sandbox / "store.db"
    if path.is_symlink():
        raise ValueError("Story Atom store.db cannot be a linked file")
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("Story Atom store.db is missing; restore the project backup")
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Story Atom store.db failed integrity check")
            if db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='nodes'").fetchone() is None:
                raise ValueError("Story Atom store.db has no vendor graph schema")
            for table in ("nodes", "edges", "patches", "tags", "authoring_calls", "authoring_publications"):
                if db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                    foreign = db.execute(f"SELECT 1 FROM {table} WHERE project <> ? LIMIT 1",
                                         (binding.sandbox_id,)).fetchone()
                    if foreign:
                        raise ValueError("Story Atom store contains a different sandbox identity")
    except sqlite3.DatabaseError as exc:
        raise ValueError("Story Atom store.db is unreadable") from exc


def initialize_story_atom_store(project_dir: Path | str, project_id: str) -> StoryAtomBinding:
    """Create an empty vendor graph store and publish its exact sandbox binding."""
    root = Path(project_dir).resolve(strict=True)
    _project_identity(root, project_id)
    story_root = root / "story_atom"
    if story_root.exists():
        return read_story_atom_binding(root, project_id)
    Store = _vendor_store_class()
    # The unbound store lives outside the project until it is complete. A
    # crash before publication leaves only disposable scratch beside it; a
    # restart may safely create a fresh empty store without graph data loss.
    staging = root.parent / f".morpheus-story-init-{uuid.uuid4()}"
    staging.mkdir()
    sandbox_id = "sa_" + hashlib.sha256(project_id.encode("ascii")).hexdigest()[:20]
    sandbox = staging / sandbox_id
    sandbox.mkdir()
    try:
        with Store.open(sandbox, sandbox_id):
            pass
        binding = StoryAtomBinding(project_id, sandbox_id, STORY_ATOM_PINNED_REF, sandbox)
        _require_store(binding)
        temporary = staging / "binding.json.tmp"
        temporary.write_text(json.dumps({"format": BINDING_FORMAT, "projectId": project_id,
            "sandboxId": sandbox_id, "vendorRef": STORY_ATOM_PINNED_REF}, separators=(",", ":")),
            encoding="utf-8")
        temporary.replace(staging / "binding.json")
        staging.rename(story_root)
        return read_story_atom_binding(root, project_id)
    except Exception:
        # A failed initialization is deliberately unbound and cannot reopen.
        raise


def read_story_atom_binding(project_dir: Path | str, project_id: str) -> StoryAtomBinding:
    root = Path(project_dir).resolve(strict=True)
    _project_identity(root, project_id)
    binding = _read_binding(root, project_id)
    _require_store(binding)
    return binding


@contextmanager
def reopen_story_atom_store(project_dir: Path | str, project_id: str) -> Iterator[object]:
    """Open only the bound existing vendor Store, never an empty replacement."""
    binding = read_story_atom_binding(project_dir, project_id)
    Store = _vendor_store_class()
    with Store.open(binding.sandbox, binding.sandbox_id) as store:
        yield store
