"""The desktop project remains available after its local service process dies."""

import json
import hashlib
import os
import sqlite3
import subprocess
import sys
import uuid
from contextlib import closing
from pathlib import Path


SERVICE = Path(__file__).resolve().parents[1] / "apps" / "morpheus-studio" / "desktop" / "local_service.py"


def command(process: subprocess.Popen, action: str, **fields):
    process.stdin.write(json.dumps({"id": action, "action": action, **fields}) + "\n")
    process.stdin.flush()
    response = json.loads(process.stdout.readline())
    assert response["id"] == action
    return response


def start(root: Path) -> subprocess.Popen:
    executable = os.environ.get("MW_DESKTOP_SERVICE_EXE")
    command_line = [executable, str(root)] if executable else [sys.executable, "-u", str(SERVICE), str(root)]
    process = subprocess.Popen(command_line,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
    assert json.loads(process.stdout.readline()) == {"kind": "ready", "version": 1}
    return process


def test_create_reopen_after_process_restart(tmp_path):
    account = tmp_path / "desktop-account"
    parent = tmp_path / "stories"
    parent.mkdir()
    first = start(account)
    try:
        created = command(first, "create", name="The Red Kite", parent=str(parent))
        assert created["ok"] is True
        project = created["result"]
        path = Path(project["path"])
        assert path.parent == parent
        assert (path / "project.json").exists()
        with closing(sqlite3.connect(path / "project.sqlite")) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 2
            assert db.execute("SELECT kind FROM events").fetchone()[0] == "project_created"
    finally:
        first.kill()
        first.communicate(timeout=5)

    second = start(account)
    try:
        listed = command(second, "list")
        assert listed["ok"] is True
        assert [item["id"] for item in listed["result"]] == [project["id"]]
        opened = command(second, "open", projectId=project["id"])
        assert opened["result"]["eventCount"] == 1
        assert opened["result"]["storage"] == "local-sqlite"
        diagnostics = command(second, "diagnostics", projectId=project["id"])
        assert diagnostics["result"]["databaseIntegrity"] == "ok"
        assert diagnostics["result"]["schemaVersion"] == 2
        assert diagnostics["result"]["recentEvents"][0]["kind"] == "project_created"
        invalid = command(second, "create", name=" ", parent=str(parent))
        assert invalid["ok"] is False
        assert len(command(second, "list")["result"]) == 1
    finally:
        second.kill()
        second.communicate(timeout=5)

    # A copied or orphaned project can be registered on a fresh installation.
    third = start(tmp_path / "new-desktop-account")
    try:
        registered = command(third, "register", path=str(path))
        assert registered["ok"] is True
        assert registered["result"]["id"] == project["id"]
        assert command(third, "open", projectId=project["id"])["result"]["eventCount"] == 1
    finally:
        third.kill()
        third.communicate(timeout=5)

    # A lost project database is reported, never replaced by an empty one.
    database = path / "project.sqlite"
    database.unlink()
    fourth = start(account)
    try:
        assert command(fourth, "list")["result"][0]["unavailable"] is True
        assert command(fourth, "open", projectId=project["id"])["ok"] is False
        assert not database.exists()
    finally:
        fourth.kill()
        fourth.communicate(timeout=5)


def test_imported_bytes_survive_restart_and_detect_corruption(tmp_path):
    parent = tmp_path / "stories"
    parent.mkdir()
    source = tmp_path / "frame.png"
    payload = b"real local asset bytes" * 100_000
    source.write_bytes(payload)
    import_id = str(uuid.uuid4())
    account = tmp_path / "account"
    first = start(account)
    try:
        project = command(first, "create", name="Film", parent=str(parent))["result"]
        imported = command(first, "importAsset", projectId=project["id"],
                           importId=import_id, path=str(source))["result"]
        digest = hashlib.sha256(payload).hexdigest()
        assert imported == {"importId": import_id, "sha256": digest,
                            "byteCount": len(payload), "alreadyImported": False}
        repeated = command(first, "importAsset", projectId=project["id"],
                           importId=import_id, path=str(source))["result"]
        assert repeated["alreadyImported"] is True
        with closing(sqlite3.connect(Path(project["path"]) / "project.sqlite")) as db:
            assert db.execute("SELECT COUNT(*) FROM asset_imports").fetchone()[0] == 1
    finally:
        first.kill()
        first.communicate(timeout=5)

    stored = Path(project["path"]) / "objects" / digest[:2] / digest
    assert stored.read_bytes() == payload
    source.unlink()
    second = start(account)
    try:
        diagnostics = command(second, "diagnostics", projectId=project["id"])["result"]
        assert diagnostics["checkedObjectCount"] == 1
        assert diagnostics["invalidObjects"] == []
        assert command(second, "importAsset", projectId=project["id"],
                       importId=import_id, path=str(source))["result"]["alreadyImported"] is True
        stored.write_bytes(b"corrupt")
        assert command(second, "diagnostics", projectId=project["id"])["result"]["invalidObjects"] == [digest]
        failed = command(second, "importAsset", projectId=project["id"],
                         importId=import_id, path=str(source))
        assert failed["ok"] is False
        assert "corrupt" in failed["error"]
    finally:
        second.kill()
        second.communicate(timeout=5)


def test_older_project_is_backed_up_before_storage_migration(tmp_path):
    parent = tmp_path / "stories"
    parent.mkdir()
    account = tmp_path / "account"
    first = start(account)
    try:
        project = command(first, "create", name="Older Film", parent=str(parent))["result"]
    finally:
        first.kill()
        first.communicate(timeout=5)
    path = Path(project["path"])
    with closing(sqlite3.connect(path / "project.sqlite")) as db:
        db.execute("DROP TABLE asset_imports")
        db.execute("DROP TABLE objects")
        db.execute("PRAGMA user_version=1")

    second = start(account)
    try:
        opened = command(second, "open", projectId=project["id"])
        assert opened["ok"] is True
        assert command(second, "diagnostics", projectId=project["id"])["result"]["schemaVersion"] == 2
    finally:
        second.kill()
        second.communicate(timeout=5)
    backup = path / "backups" / "project-v1-before-migration.sqlite"
    assert backup.exists()
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert db.execute("SELECT name FROM sqlite_master WHERE name='objects'").fetchone() is None


def test_windows_rejects_project_location_before_asset_path_overflows(tmp_path):
    if os.name != "nt":
        return
    parent = tmp_path / ("x" * max(1, 150 - len(str(tmp_path)) - 1))
    parent.mkdir()
    process = start(tmp_path / "account")
    try:
        result = command(process, "create", name="Too Deep", parent=str(parent))
        assert result["ok"] is False
        assert "shorter folder" in result["error"]
        assert list(parent.iterdir()) == []
    finally:
        process.kill()
        process.communicate(timeout=5)
