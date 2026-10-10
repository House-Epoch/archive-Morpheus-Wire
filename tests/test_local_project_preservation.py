"""Identity-preserving initialization and the actual local workspace entrypoint."""
from __future__ import annotations
from argparse import Namespace
import json
from pathlib import Path
import sys
from types import ModuleType
import pytest
from core.local_project import LocalProject
from core.project_identity import inspect_project_directory

def tree(root: Path):
    return {str(p.relative_to(root)): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}

@pytest.mark.parametrize("existing", ["cloud", "local", "orphan"])
def test_initializer_rejects_nonempty_directory_before_any_write(tmp_path, existing):
    root = tmp_path / "existing"
    root.mkdir()
    if existing == "cloud":
        (root / "project_manifest.json").write_text('{"projectId":"sw_lg_existing"}')
    elif existing == "local":
        (root / "project.json").write_text('{"id":"keep-existing"}')
    (root / "retained-source.db").write_bytes(b"preserved source and recovery bytes")
    before = tree(root)
    with pytest.raises(ValueError, match="not empty"):
        LocalProject.initialize(root, name="Would overwrite existing data")
    assert tree(root) == before

@pytest.mark.parametrize("preexisting", [True, False])
def test_initializer_still_creates_new_or_empty_destinations(tmp_path, preexisting):
    root = tmp_path / "new-project"
    if preexisting:
        root.mkdir()
    project = LocalProject.initialize(root, name="New project", source_text="Original source")
    result = inspect_project_directory(root)
    assert result["outcome"] == "ok"
    assert result["identity"]["projectId"] == project.get_manifest().id
    assert result["onboarding"]["projectId"] == result["identity"]["projectId"]

def test_initializer_auto_uses_configured_projects_root_and_readable_ulid_suffix(tmp_path, monkeypatch):
    settings_file = tmp_path / "settings.json"
    configured_root = tmp_path / "configured-projects"
    settings_file.write_text(json.dumps({"workspace": {"defaultProjectsDir": str(configured_root)}}), encoding="utf-8")
    monkeypatch.setenv("MORPHEUS_SETTINGS_FILE", str(settings_file))

    project = LocalProject.initialize(name="A New Story")

    assert project.root.parent == configured_root.resolve()
    assert project.root.name.startswith("a_new_story_")
    assert len(project.root.name.rsplit("_", 1)[-1]) == 8
    assert project.manifest_path.is_file()

def test_initializer_rejects_file_destination(tmp_path):
    target = tmp_path / "retained.txt"
    target.write_bytes(b"keep")
    with pytest.raises(ValueError, match="not a directory"):
        LocalProject.initialize(target)
    assert target.read_bytes() == b"keep"

@pytest.mark.parametrize("wrong_snapshot_id", [False, True])
def test_workspace_entrypoint_uses_stored_id_instead_of_folder(tmp_path, monkeypatch, capsys, wrong_snapshot_id):
    from cli.morpheus_cli import cmd_workspace
    root = tmp_path / "different-folder-name"
    root.mkdir()
    (root / "project.json").write_text(json.dumps({"id": "stored-id", "name": "Stored display"}))
    before = tree(root)
    module = ModuleType("web.workspace_snapshot")
    calls = []
    def build(project_id, project_dir):
        calls.append((project_id, project_dir))
        return {"project": {"id": "wrong-id" if wrong_snapshot_id else project_id, "name": "Old source title"}}
    module.build_workspace_snapshot = build
    monkeypatch.setitem(sys.modules, "web.workspace_snapshot", module)
    outcome = cmd_workspace(Namespace(project_dir=str(root)))
    assert calls == [("stored-id", root)]
    if wrong_snapshot_id:
        assert outcome == 1
        assert capsys.readouterr().out == ""
    else:
        assert outcome == 0
        result = json.loads(capsys.readouterr().out)
        assert result["project"] == {"id": "stored-id", "name": "Stored display"}
    assert tree(root) == before

def test_workspace_read_path_helpers_do_not_create_directories(tmp_path):
    from web.workspace_state import workspace_state_path, ui_phase_report_path, load_workspace_state
    root = tmp_path / "project"
    root.mkdir()
    assert not workspace_state_path(root).exists()
    assert not ui_phase_report_path(root).exists()
    assert load_workspace_state(root)["approvals"] == {}
    assert list(root.iterdir()) == []


def test_identity_only_cli_preserves_ids_without_raw_source_payload(tmp_path, capsys):
    from core.project_identity import main
    root = tmp_path / "legacy-folder"
    root.mkdir()
    (root / "project.json").write_text(json.dumps({"id": "retained-id", "name": "Saved", "private_note": "retained source"}))
    before = tree(root)
    assert main(["--identity-only", str(root)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["outcome"] == "ok"
    assert result["identity"]["projectId"] == "retained-id"
    assert "manifest" not in result and "onboarding" not in result
    assert "retained source" not in json.dumps(result)
    assert tree(root) == before


def test_readers_leave_absent_event_and_override_paths_absent(tmp_path):
    from web.workspace_state import load_ui_events, load_timeline_overrides
    root = tmp_path / "existing"
    root.mkdir()
    assert load_ui_events(root) == []
    assert load_timeline_overrides(root)["frameOverrides"] == {}
    assert list(root.iterdir()) == []
