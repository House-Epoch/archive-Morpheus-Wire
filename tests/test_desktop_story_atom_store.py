"""The desktop graph binding uses the pinned vendor's real SQLite Store."""

import json
import sqlite3
import sys
import uuid
from pathlib import Path

import pytest

DESKTOP = Path(__file__).resolve().parents[1] / "apps" / "morpheus-studio" / "desktop"
sys.path.insert(0, str(DESKTOP))

from story_atom_store import (  # noqa: E402
    initialize_story_atom_store,
    read_story_atom_binding,
    reopen_story_atom_store,
)


def project(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "desktop-project"
    root.mkdir()
    project_id = str(uuid.uuid4())
    (root / "project.json").write_text(json.dumps({
        "format": "morpheus.desktop-project/v1", "id": project_id}), encoding="utf-8")
    with sqlite3.connect(root / "project.sqlite") as db:
        db.execute("CREATE TABLE project (id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO project VALUES (?)", (project_id,))
    return root, project_id


def test_initialize_and_reopen_real_vendor_store(tmp_path):
    root, project_id = project(tmp_path)
    binding = initialize_story_atom_store(root, project_id)
    assert binding.sandbox.parent == root / "story_atom"
    assert (binding.sandbox / "store.db").is_file()
    assert read_story_atom_binding(root, project_id) == binding
    with reopen_story_atom_store(root, project_id) as store:
        assert store.project == binding.sandbox_id
        assert store.nodes() == []
    with reopen_story_atom_store(root, project_id) as store:
        assert store.path == binding.sandbox / "store.db"
        assert store.nodes() == []
    assert initialize_story_atom_store(root, project_id) == binding


def test_missing_store_fails_closed_without_recreation(tmp_path):
    root, project_id = project(tmp_path)
    binding = initialize_story_atom_store(root, project_id)
    (binding.sandbox / "store.db").unlink()
    with pytest.raises(ValueError, match="store.db is missing"):
        with reopen_story_atom_store(root, project_id):
            pass
    with pytest.raises(ValueError, match="store.db is missing"):
        initialize_story_atom_store(root, project_id)
    assert not (binding.sandbox / "store.db").exists()


def test_binding_identity_conflict_fails_closed(tmp_path):
    root, project_id = project(tmp_path)
    initialize_story_atom_store(root, project_id)
    binding_path = root / "story_atom" / "binding.json"
    record = json.loads(binding_path.read_text(encoding="utf-8"))
    record["sandboxId"] = "sa_" + "0" * 20
    binding_path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="binding conflicts"):
        read_story_atom_binding(root, project_id)


def test_interrupted_unpublished_store_does_not_block_safe_initialization(tmp_path):
    root, project_id = project(tmp_path)
    abandoned = tmp_path / ".morpheus-story-init-interrupted"
    abandoned.mkdir()
    (abandoned / "incomplete").write_bytes(b"")
    binding = initialize_story_atom_store(root, project_id)
    assert (binding.sandbox / "store.db").is_file()
    assert read_story_atom_binding(root, project_id) == binding
    assert abandoned.is_dir()
