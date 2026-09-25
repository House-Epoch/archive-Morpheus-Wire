"""The desktop project remains available after its local service process dies."""

import json
import hashlib
import os
import sqlite3
import subprocess
import sys
import uuid
import zipfile
from contextlib import closing
from pathlib import Path


SERVICE = Path(__file__).resolve().parents[1] / "apps" / "morpheus-studio" / "desktop" / "local_service.py"


def command(process: subprocess.Popen, action: str, **fields):
    process.stdin.write(json.dumps({"id": action, "action": action, **fields}) + "\n")
    process.stdin.flush()
    response = json.loads(process.stdout.readline())
    assert response["id"] == action
    return response


def start(root: Path, default_project_root: Path | None = None) -> subprocess.Popen:
    executable = os.environ.get("MW_DESKTOP_SERVICE_EXE")
    command_line = ([executable, str(root)] if executable else
                    [sys.executable, "-u", str(SERVICE), str(root)])
    if default_project_root is not None:
        command_line.append(str(default_project_root))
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


def test_backup_restore_snapshots_wal_and_objects(tmp_path):
    parent = tmp_path / "stories"
    parent.mkdir()
    backup_parent = tmp_path / "archives"
    backup_parent.mkdir()
    restored_parent = tmp_path / "restored"
    restored_parent.mkdir()
    source = tmp_path / "source.bin"
    payload = b"source media" * 100_000
    source.write_bytes(payload)
    first = start(tmp_path / "account")
    try:
        project = command(first, "create", name="My Film", parent=str(parent))["result"]
        imported = command(first, "importAsset", projectId=project["id"],
                           importId=str(uuid.uuid4()), path=str(source))["result"]
        backup = command(first, "backup", projectId=project["id"], parent=str(backup_parent))
        assert backup["ok"] is True, backup
        assert backup["result"]["objectCount"] == 1
        archive = Path(backup["result"]["path"])
        assert archive.exists()
        with zipfile.ZipFile(archive) as bundle:
            manifest = json.loads(bundle.read("backup.json"))
            assert manifest["projectId"] == project["id"]
            assert {entry["path"] for entry in manifest["files"]} == {
                "project.json", "project.sqlite",
                f"objects/{imported['sha256'][:2]}/{imported['sha256']}"}
            assert bundle.read(f"objects/{imported['sha256'][:2]}/{imported['sha256']}") == payload
            with (tmp_path / "snapshot.sqlite").open("wb") as snapshot:
                snapshot.write(bundle.read("project.sqlite"))
        with closing(sqlite3.connect(tmp_path / "snapshot.sqlite")) as db:
            assert db.execute("SELECT COUNT(*) FROM asset_imports").fetchone()[0] == 1
    finally:
        first.kill()
        first.communicate(timeout=5)

    second = start(tmp_path / "new-account")
    try:
        restored = command(second, "restore", archive=str(archive), parent=str(restored_parent))
        assert restored["ok"] is True, restored
        assert restored["result"]["id"] == project["id"]
        restored_path = Path(restored["result"]["path"])
        assert restored_path.parent == restored_parent
        assert (restored_path / "objects" / imported["sha256"][:2] / imported["sha256"]).read_bytes() == payload
        assert command(second, "diagnostics", projectId=project["id"])["result"]["invalidObjects"] == []
        repeat = command(second, "restore", archive=str(archive), parent=str(restored_parent))
        assert repeat["ok"] is False
        assert "already registered" in repeat["error"]
        assert len(command(second, "list")["result"]) == 1
    finally:
        second.kill()
        second.communicate(timeout=5)


def test_backup_refuses_story_atom_store_and_corrupt_objects(tmp_path):
    parent = tmp_path / "stories"
    parent.mkdir()
    archive_parent = tmp_path / "archives"
    archive_parent.mkdir()
    service = start(tmp_path / "account")
    try:
        project = command(service, "create", name="Film", parent=str(parent))["result"]
        project_path = Path(project["path"])
        (project_path / "story_atom").mkdir()
        unsupported = command(service, "backup", projectId=project["id"], parent=str(archive_parent))
        assert unsupported["ok"] is False
        assert "Story Atom" in unsupported["error"]
        (project_path / "story_atom").rmdir()
        source = tmp_path / "source.bin"
        source.write_bytes(b"valid")
        imported = command(service, "importAsset", projectId=project["id"],
                           importId=str(uuid.uuid4()), path=str(source))["result"]
        (project_path / "objects" / imported["sha256"][:2] / imported["sha256"]).write_bytes(b"bad")
        corrupt = command(service, "backup", projectId=project["id"], parent=str(archive_parent))
        assert corrupt["ok"] is False
        assert "corrupt" in corrupt["error"]
        assert not list(archive_parent.glob("*.mwb"))
        assert list(archive_parent.glob(".morpheus-backup-*"))
    finally:
        service.kill()
        service.communicate(timeout=5)


def test_restore_rejects_traversal_and_hash_mismatch_without_registration(tmp_path):
    parent = tmp_path / "stories"
    parent.mkdir()
    archives = tmp_path / "archives"
    archives.mkdir()
    destination = tmp_path / "destination"
    destination.mkdir()
    first = start(tmp_path / "account")
    try:
        project = command(first, "create", name="Film", parent=str(parent))["result"]
        original = Path(command(first, "backup", projectId=project["id"],
                                parent=str(archives))["result"]["path"])
    finally:
        first.kill()
        first.communicate(timeout=5)
    with zipfile.ZipFile(original) as bundle:
        entries = {name: bundle.read(name) for name in bundle.namelist()}
    bad_hash = archives / "bad-hash.mwb"
    entries["project.json"] = b"changed manifest bytes"
    with zipfile.ZipFile(bad_hash, "w") as bundle:
        for name, data in entries.items():
            bundle.writestr(name, data)
    bad_path = archives / "bad-path.mwb"
    with zipfile.ZipFile(bad_path, "w") as bundle:
        for name, data in entries.items():
            bundle.writestr(name, data)
        bundle.writestr("../escape", b"bad")
    second = start(tmp_path / "new-account")
    try:
        for archive in (bad_hash, bad_path):
            result = command(second, "restore", archive=str(archive), parent=str(destination))
            assert result["ok"] is False
        invalid_zip = archives / "invalid.mwb"
        invalid_zip.write_bytes(b"not a ZIP archive")
        assert command(second, "restore", archive=str(invalid_zip), parent=str(destination))["ok"] is False
        assert command(second, "list")["ok"] is True
        assert command(second, "list")["result"] == []
        assert not (tmp_path / "escape").exists()
        assert len(list(destination.glob(".morpheus-restore-*"))) == 3
    finally:
        second.kill()
        second.communicate(timeout=5)


def test_backup_rejects_untracked_project_bytes_and_restore_rejects_identity_traversal(tmp_path):
    parent = tmp_path / "stories"
    parent.mkdir()
    archives = tmp_path / "archives"
    archives.mkdir()
    destination = tmp_path / "destination"
    destination.mkdir()
    service = start(tmp_path / "account")
    try:
        project = command(service, "create", name="Film", parent=str(parent))["result"]
        project_path = Path(project["path"])
        extra = project_path / "untracked.bin"
        extra.write_bytes(b"do not silently omit me")
        denied = command(service, "backup", projectId=project["id"], parent=str(archives))
        assert denied["ok"] is False
        assert "Unsupported project content" in denied["error"]
        extra.unlink()
        original = Path(command(service, "backup", projectId=project["id"],
                                parent=str(archives))["result"]["path"])
    finally:
        service.kill()
        service.communicate(timeout=5)

    with zipfile.ZipFile(original) as bundle:
        entries = {name: bundle.read(name) for name in bundle.namelist()}
    manifest = json.loads(entries["backup.json"])
    manifest["projectId"] = "../../escape"
    entries["backup.json"] = json.dumps(manifest).encode()
    evil = archives / "bad-project-id.mwb"
    with zipfile.ZipFile(evil, "w") as bundle:
        for name, data in entries.items():
            bundle.writestr(name, data)
    second = start(tmp_path / "new-account")
    try:
        denied = command(second, "restore", archive=str(evil), parent=str(destination))
        assert denied["ok"] is False
        assert "project ID is invalid" in denied["error"]
        assert command(second, "list")["result"] == []
        assert not (tmp_path / "escape").exists()
    finally:
        second.kill()
        second.communicate(timeout=5)


def test_story_atom_store_binding_survives_restart_and_missing_store_fails_closed(tmp_path):
    parent = tmp_path / "stories"
    parent.mkdir()
    account = tmp_path / "account"
    first = start(account)
    try:
        project = command(first, "create", name="Local Story", parent=str(parent))["result"]
        project_id = project["id"]
        assert command(first, "storyAtomStatus", projectId=project_id)["result"]["initialized"] is False
        initialized = command(first, "initializeStoryAtom", projectId=project_id)
        assert initialized["ok"] is True, initialized
        sandbox_id = initialized["result"]["sandboxId"]
        assert command(first, "initializeStoryAtom", projectId=project_id)["result"]["sandboxId"] == sandbox_id
        assert command(first, "storyAtomStatus", projectId=project_id)["result"]["sandboxId"] == sandbox_id
        archives = tmp_path / "archives"
        archives.mkdir()
        backup = command(first, "backup", projectId=project_id, parent=str(archives))
        assert backup["ok"] is False
        assert "Story Atom store backup is not implemented" in backup["error"]
        with closing(sqlite3.connect(Path(project["path"]) / "project.sqlite")) as db:
            assert db.execute("SELECT COUNT(*) FROM events WHERE kind='story_atom_initialized'").fetchone()[0] == 1
    finally:
        first.kill()
        first.communicate(timeout=5)

    store_path = Path(project["path"]) / "story_atom" / sandbox_id / "store.db"
    assert store_path.is_file()
    second = start(account)
    try:
        assert command(second, "storyAtomStatus", projectId=project_id)["result"]["initialized"] is True
        store_path.unlink()
        status = command(second, "storyAtomStatus", projectId=project_id)
        assert status["ok"] is False
        assert "store.db is missing" in status["error"]
        initialize = command(second, "initializeStoryAtom", projectId=project_id)
        assert initialize["ok"] is False
        assert not store_path.exists()
    finally:
        second.kill()
        second.communicate(timeout=5)


def test_default_work_folder_is_scanned_after_catalog_loss(tmp_path):
    # Keep the synthetic test root short enough for the real Windows MAX_PATH
    # guard while still exercising a nested, account-scoped work folder.
    work_root = tmp_path / "MW" / "Projects" / "account-scope"
    work_root.mkdir(parents=True)
    (work_root / "Notes").mkdir()
    broken = work_root / "morpheus-broken"
    broken.mkdir()
    (broken / "project.json").write_text("not json", encoding="utf-8")
    first = start(tmp_path / "account", work_root)
    try:
        project = command(first, "create", name="Folder Recovery", parent=str(work_root))["result"]
    finally:
        first.kill()
        first.communicate(timeout=5)

    # A clean account catalog rediscovers only valid project children from the
    # configured project root; unrelated folders are left alone.
    second = start(tmp_path / "new-catalog", work_root)
    try:
        listed = command(second, "list")
        assert listed["ok"] is True
        assert [(item["id"], item["path"]) for item in listed["result"] if not item.get("unavailable")] == [
            (project["id"], project["path"])]
        unavailable = next(item for item in listed["result"] if item.get("unavailable"))
        assert unavailable["path"] == str(broken)
        assert unavailable["error"]
        assert command(second, "open", projectId=project["id"])["result"]["storage"] == "local-sqlite"
    finally:
        second.kill()
        second.communicate(timeout=5)
