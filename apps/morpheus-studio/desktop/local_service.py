"""Desktop project catalog over stdio. No cloud project authority is consulted."""

from __future__ import annotations

import json
import hashlib
import os
import sqlite3
import sys
import uuid
import zipfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from story_atom_store import initialize_story_atom_store


FORMAT = "morpheus.desktop-project/v1"
SCHEMA_VERSION = 2
BACKUP_FORMAT = "morpheus.desktop-backup/v1"
MIGRATION_BACKUP = "backups/project-v1-before-migration.sqlite"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect(path: Path, *, create: bool = False) -> Iterator[sqlite3.Connection]:
    # Existing project databases must never be silently recreated after loss.
    uri = path.as_uri() + ("?mode=rwc" if create else "?mode=rw")
    db = sqlite3.connect(uri, uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("PRAGMA journal_mode=WAL")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


class LocalProjects:
    def __init__(self, data_dir: Path, default_project_root: Path | None = None):
        self.data_dir = data_dir.resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.default_project_root = (default_project_root or self.data_dir / "projects").resolve()
        self.default_project_root.mkdir(parents=True, exist_ok=True)
        self.catalog = self.data_dir / "catalog.sqlite"
        with connect(self.catalog, create=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL, created_at TEXT NOT NULL,
                last_opened_at TEXT NOT NULL
            )""")

    def _project(self, path: Path) -> dict:
        self._require_supported_path(path)
        manifest = json.loads((path / "project.json").read_text(encoding="utf-8"))
        if manifest.get("format") != FORMAT or not isinstance(manifest.get("id"), str):
            raise ValueError("Unsupported desktop project format")
        with connect(path / "project.sqlite") as db:
            self._migrate(path, db)
            row = db.execute("SELECT id, name, created_at FROM project LIMIT 1").fetchone()
        if row is None or row["id"] != manifest["id"]:
            raise ValueError("Project manifest and SQL identity differ")
        return {"id": row["id"], "name": row["name"], "createdAt": row["created_at"],
                "path": str(path)}

    @staticmethod
    def _require_supported_path(path: Path) -> None:
        # The Windows packaged runtime does not opt into Win32 extended paths.
        # Reserve enough room for the longest immutable object name up front.
        if os.name == "nt" and len(str(path / "objects" / "aa" / ("f" * 64))) >= 260:
            raise ValueError("Project folder path is too long for Windows media files. Choose a shorter folder.")

    def _migrate(self, path: Path, db: sqlite3.Connection) -> None:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise ValueError("This project needs a newer Morpheus Studio")
        if version < 1:
            raise ValueError("Unsupported desktop project database")
        if version == 1:
            backup = path / "backups" / "project-v1-before-migration.sqlite"
            backup.parent.mkdir(exist_ok=True)
            if not backup.exists():
                with closing(sqlite3.connect(backup)) as destination:
                    db.backup(destination)
            with closing(sqlite3.connect(backup)) as check:
                if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Project migration backup is invalid")
            db.execute("""CREATE TABLE objects (
                sha256 TEXT PRIMARY KEY, byte_count INTEGER NOT NULL CHECK(byte_count >= 0),
                created_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE asset_imports (
                import_id TEXT PRIMARY KEY, object_sha256 TEXT NOT NULL REFERENCES objects(sha256),
                source_name TEXT NOT NULL, imported_at TEXT NOT NULL
            )""")
            db.execute("PRAGMA user_version=2")

    def create(self, name: str, parent: str) -> dict:
        name = name.strip()
        if not name or len(name) > 120 or any(ord(char) < 32 for char in name):
            raise ValueError("Project name must contain 1-120 printable characters")
        root = Path(parent).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Choose a project folder")
        project_id = str(uuid.uuid4())
        path = root / f"morpheus-{project_id}"
        self._require_supported_path(path)
        staging = root / f".morpheus-create-{project_id}"
        staging.mkdir()  # Exclusive: an existing folder is never overwritten.
        created = now()
        try:
            (staging / "objects").mkdir()
            with connect(staging / "project.sqlite", create=True) as db:
                db.execute("""CREATE TABLE project (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
                )""")
                db.execute("""CREATE TABLE events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    occurred_at TEXT NOT NULL, kind TEXT NOT NULL,
                    correlation_id TEXT NOT NULL, detail_json TEXT NOT NULL
                )""")
                db.execute("""CREATE TABLE objects (
                    sha256 TEXT PRIMARY KEY, byte_count INTEGER NOT NULL CHECK(byte_count >= 0),
                    created_at TEXT NOT NULL
                )""")
                db.execute("""CREATE TABLE asset_imports (
                    import_id TEXT PRIMARY KEY, object_sha256 TEXT NOT NULL REFERENCES objects(sha256),
                    source_name TEXT NOT NULL, imported_at TEXT NOT NULL
                )""")
                db.execute("INSERT INTO project VALUES (?, ?, ?)", (project_id, name, created))
                db.execute("INSERT INTO events (occurred_at, kind, correlation_id, detail_json) VALUES (?, ?, ?, ?)",
                           (created, "project_created", project_id, "{}"))
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            manifest = {"format": FORMAT, "id": project_id, "createdAt": created}
            temporary = staging / "project.json.tmp"
            temporary.write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
            temporary.replace(staging / "project.json")
            staging.rename(path)
            with connect(self.catalog) as db:
                db.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?)",
                           (project_id, str(path), name, created, created))
        except Exception:
            # Leave a partially created folder intact for diagnosis/recovery.
            raise
        return self._project(path)

    def list(self) -> list[dict]:
        discovered_errors = []
        for path in sorted(self.default_project_root.iterdir(), key=lambda item: item.name.casefold()):
            if (not path.is_dir() or path.is_symlink() or not path.name.startswith("morpheus-") or
                    not (path / "project.json").is_file()):
                continue
            try:
                self.register(str(path))
            except (OSError, ValueError, sqlite3.DatabaseError, json.JSONDecodeError) as error:
                discovered_errors.append({
                    "id": f"unavailable-{hashlib.sha256(str(path).encode('utf-8')).hexdigest()[:16]}",
                    "name": path.name, "path": str(path), "unavailable": True,
                    "error": str(error),
                })
        with connect(self.catalog) as db:
            rows = db.execute("SELECT id, path FROM projects ORDER BY last_opened_at DESC").fetchall()
        projects = []
        for row in rows:
            try:
                project = self._project(Path(row["path"]))
            except (OSError, ValueError, sqlite3.DatabaseError, json.JSONDecodeError) as error:
                projects.append({"id": row["id"], "path": row["path"],
                                 "name": "Unavailable project", "unavailable": True,
                                 "error": str(error)})
            else:
                projects.append(project)
        return projects + discovered_errors

    def register(self, folder: str) -> dict:
        path = Path(folder).resolve(strict=True)
        project = self._project(path)
        with connect(self.catalog) as db:
            row = db.execute("SELECT path FROM projects WHERE id=?", (project["id"],)).fetchone()
            if row is not None and Path(row["path"]) != path:
                if Path(row["path"]).exists():
                    raise ValueError("This project is already registered at another folder")
                db.execute("UPDATE projects SET path=?, name=?, last_opened_at=? WHERE id=?",
                           (str(path), project["name"], now(), project["id"]))
            elif row is None:
                db.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?)",
                           (project["id"], str(path), project["name"], project["createdAt"], now()))
        return project

    def open(self, project_id: str) -> dict:
        with connect(self.catalog) as db:
            row = db.execute("SELECT path FROM projects WHERE id=?", (project_id,)).fetchone()
            if row is None:
                raise ValueError("Project is not registered on this device")
            project = self._project(Path(row["path"]))
            db.execute("UPDATE projects SET last_opened_at=? WHERE id=?", (now(), project_id))
        with connect(Path(project["path"]) / "project.sqlite") as db:
            count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        return {**project, "eventCount": count, "storage": "local-sqlite"}

    def diagnostics(self, project_id: str) -> dict:
        with connect(self.catalog) as db:
            row = db.execute("SELECT path FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise ValueError("Project is not registered on this device")
        path = Path(row["path"])
        project = self._project(path)
        with connect(path / "project.sqlite") as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            schema = db.execute("PRAGMA user_version").fetchone()[0]
            objects = db.execute("SELECT sha256, byte_count FROM objects ORDER BY sha256").fetchall()
            events = [dict(entry) for entry in db.execute(
                "SELECT sequence, occurred_at, kind, correlation_id FROM events ORDER BY sequence DESC LIMIT 20"
            ).fetchall()]
        invalid_objects = [entry["sha256"] for entry in objects if not self._matches_object(
            path / "objects" / entry["sha256"][:2] / entry["sha256"],
            entry["sha256"], entry["byte_count"])]
        return {"projectId": project["id"], "databaseIntegrity": integrity,
                "schemaVersion": schema, "recentEvents": events,
                "manifestValid": True, "checkedObjectCount": len(objects),
                "invalidObjects": invalid_objects}

    def story_atom_status(self, project_id: str) -> dict:
        project = self.open(project_id)
        path = Path(project["path"])
        if not (path / "story_atom").exists():
            return {"projectId": project_id, "initialized": False}
        # If the process died after atomic store publication but before the SQL
        # event commit, this idempotently records the verified binding.
        return self.initialize_story_atom(project_id)

    def initialize_story_atom(self, project_id: str) -> dict:
        project = self.open(project_id)
        path = Path(project["path"])
        binding = initialize_story_atom_store(path, project_id)
        detail = {"sandboxId": binding.sandbox_id, "vendorRef": binding.vendor_ref}
        with connect(path / "project.sqlite") as db:
            prior = db.execute("""SELECT detail_json FROM events
                WHERE kind='story_atom_initialized' AND correlation_id=? LIMIT 1""",
                (project_id,)).fetchone()
            if prior is not None and json.loads(prior["detail_json"]) != detail:
                raise ValueError("Project SQL and Story Atom binding conflict")
            if prior is None:
                db.execute("INSERT INTO events (occurred_at, kind, correlation_id, detail_json) VALUES (?, ?, ?, ?)",
                           (now(), "story_atom_initialized", project_id, json.dumps(detail)))
        return {"projectId": project_id, "initialized": True, **detail}

    def import_asset(self, project_id: str, import_id: str, source: str) -> dict:
        """Copy user bytes into immutable local storage before committing its SQL receipt."""
        uuid.UUID(import_id)
        project = self.open(project_id)
        project_path = Path(project["path"])
        database = project_path / "project.sqlite"
        with connect(database) as db:
            prior = db.execute("""SELECT i.import_id, i.object_sha256, o.byte_count
                FROM asset_imports i JOIN objects o ON o.sha256=i.object_sha256
                WHERE i.import_id=?""", (import_id,)).fetchone()
        if prior is not None:
            object_path = project_path / "objects" / prior["object_sha256"][:2] / prior["object_sha256"]
            if not self._matches_object(object_path, prior["object_sha256"], prior["byte_count"]):
                raise ValueError("Imported asset bytes are missing or corrupt")
            return {"importId": import_id, "sha256": prior["object_sha256"],
                    "byteCount": prior["byte_count"], "alreadyImported": True}

        source_path = Path(source).resolve(strict=True)
        if not source_path.is_file():
            raise ValueError("Choose a file to import")

        staging = project_path / "objects" / f".incoming-{uuid.uuid4()}"
        digest = hashlib.sha256()
        byte_count = 0
        try:
            with source_path.open("rb") as incoming, staging.open("xb") as outgoing:
                for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                    outgoing.write(chunk)
                    digest.update(chunk)
                    byte_count += len(chunk)
                outgoing.flush()
                os.fsync(outgoing.fileno())
            sha256 = digest.hexdigest()
            object_dir = project_path / "objects" / sha256[:2]
            object_dir.mkdir(exist_ok=True)
            object_path = object_dir / sha256
            if object_path.exists():
                if not self._matches_object(object_path, sha256, byte_count):
                    raise ValueError("Stored asset bytes are corrupt")
            else:
                staging.replace(object_path)
            if not self._matches_object(object_path, sha256, byte_count):
                raise ValueError("Imported asset verification failed")
            imported_at = now()
            with connect(database) as db:
                db.execute("INSERT OR IGNORE INTO objects VALUES (?, ?, ?)",
                           (sha256, byte_count, imported_at))
                recorded = db.execute("SELECT byte_count FROM objects WHERE sha256=?", (sha256,)).fetchone()
                if recorded["byte_count"] != byte_count:
                    raise ValueError("Stored asset receipt conflicts with imported bytes")
                db.execute("INSERT INTO asset_imports VALUES (?, ?, ?, ?)",
                           (import_id, sha256, source_path.name, imported_at))
                db.execute("INSERT INTO events (occurred_at, kind, correlation_id, detail_json) VALUES (?, ?, ?, ?)",
                           (imported_at, "asset_imported", import_id,
                            json.dumps({"sha256": sha256, "byteCount": byte_count})))
            return {"importId": import_id, "sha256": sha256,
                    "byteCount": byte_count, "alreadyImported": False}
        finally:
            staging.unlink(missing_ok=True)

    @staticmethod
    def _file_receipt(path: Path) -> dict:
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
        return {"sha256": digest.hexdigest(), "byteCount": size}

    @staticmethod
    def _backup_members(manifest: dict) -> dict[str, dict]:
        if not isinstance(manifest, dict):
            raise ValueError("Desktop backup manifest is invalid")
        if manifest.get("format") != BACKUP_FORMAT or not isinstance(manifest.get("projectId"), str):
            raise ValueError("Unsupported desktop backup format")
        try:
            project_id = uuid.UUID(manifest["projectId"])
        except ValueError as error:
            raise ValueError("Desktop backup project ID is invalid") from error
        if str(project_id) != manifest["projectId"]:
            raise ValueError("Desktop backup project ID is invalid")
        files = manifest.get("files")
        if not isinstance(files, list) or not 2 <= len(files) <= 100_000:
            raise ValueError("Desktop backup file list is invalid")
        members = {}
        for entry in files:
            if not isinstance(entry, dict):
                raise ValueError("Desktop backup file receipt is invalid")
            name = entry.get("path")
            digest = entry.get("sha256")
            size = entry.get("byteCount")
            if (not isinstance(name, str) or name in members or
                    name not in ("project.json", "project.sqlite", MIGRATION_BACKUP) and not (
                        name.startswith("objects/") and len(name.split("/")) == 3 and
                        len(name.split("/")[1]) == 2 and len(name.split("/")[2]) == 64 and
                        name.split("/")[1] == name.split("/")[2][:2] and
                        all(c in "0123456789abcdef" for c in name.split("/")[2])) or
                    not isinstance(digest, str) or len(digest) != 64 or
                    any(c not in "0123456789abcdef" for c in digest) or
                    type(size) is not int or size < 0):
                raise ValueError("Desktop backup file receipt is invalid")
            members[name] = entry
        if "project.json" not in members or "project.sqlite" not in members:
            raise ValueError("Desktop backup is missing required project files")
        return members

    def backup(self, project_id: str, parent: str) -> dict:
        root = Path(parent).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Choose a backup folder")
        with connect(self.catalog) as db:
            row = db.execute("SELECT path FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise ValueError("Project is not registered on this device")
        project_path = Path(row["path"])
        project = self._project(project_path)
        if project["id"] != project_id:
            raise ValueError("Catalog and project identity differ")
        # The Story Atom vendor store is another SQL authority. This archive cannot
        # honestly claim to restore it until the store has its own snapshot contract.
        if (project_path / "story_atom").exists():
            raise ValueError("Unsupported project content: Story Atom store backup is not implemented")
        for file in project_path.rglob("*"):
            if not file.is_file() and not file.is_symlink():
                continue
            relative = file.relative_to(project_path).as_posix()
            if relative in {"project.json", "project.sqlite", "project.sqlite-wal", "project.sqlite-shm", MIGRATION_BACKUP}:
                continue
            if relative.startswith("objects/"):
                continue
            raise ValueError(f"Unsupported project content cannot be backed up: {relative}")
        staging = root / f".morpheus-backup-{uuid.uuid4()}"
        staging.mkdir()
        archive = staging / "project.mwb"
        try:
            snapshot = staging / "project.sqlite"
            with connect(project_path / "project.sqlite") as source:
                with closing(sqlite3.connect(snapshot)) as destination:
                    source.backup(destination)
            with closing(sqlite3.connect(snapshot)) as db:
                db.row_factory = sqlite3.Row
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Project SQL snapshot failed integrity check")
                identity = db.execute("SELECT id FROM project LIMIT 1").fetchone()
                if identity is None or identity[0] != project_id:
                    raise ValueError("Project SQL snapshot identity differs")
                objects = db.execute("SELECT sha256, byte_count FROM objects ORDER BY sha256").fetchall()
            sources = {"project.json": project_path / "project.json", "project.sqlite": snapshot}
            migration_backup = project_path / MIGRATION_BACKUP
            if migration_backup.exists():
                sources[MIGRATION_BACKUP] = migration_backup
            expected_objects = {}
            for obj in objects:
                digest = obj["sha256"]
                if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                    raise ValueError("Project SQL contains an invalid object hash")
                object_path = project_path / "objects" / digest[:2] / digest
                if not self._matches_object(object_path, digest, obj["byte_count"]):
                    raise ValueError(f"Project object is missing or corrupt: {digest}")
                sources[f"objects/{digest[:2]}/{digest}"] = object_path
                expected_objects[digest] = obj["byte_count"]
            expected_object_paths = {name for name in sources if name.startswith("objects/")}
            actual_object_paths = {
                file.relative_to(project_path).as_posix()
                for file in (project_path / "objects").rglob("*") if file.is_file() or file.is_symlink()
            }
            if actual_object_paths != expected_object_paths:
                raise ValueError("Project object files do not match SQL receipts; backup stopped")
            receipts = []
            with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_STORED, allowZip64=True) as bundle:
                for name, source in sources.items():
                    before = self._file_receipt(source)
                    bundle.write(source, name)
                    after = self._file_receipt(source)
                    if before != after or (name.startswith("objects/") and
                                           (after["sha256"] != name.rsplit("/", 1)[1] or
                                            after["byteCount"] != expected_objects[name.rsplit("/", 1)[1]])):
                        raise ValueError(f"Project file changed during backup: {name}")
                    receipts.append({"path": name, **after})
                bundle.writestr("backup.json", json.dumps({"format": BACKUP_FORMAT,
                    "projectId": project_id, "createdAt": now(), "files": receipts}, separators=(",", ":")))
            with zipfile.ZipFile(archive) as bundle:
                written = json.loads(bundle.read("backup.json"))
                for name, receipt in self._backup_members(written).items():
                    digest = hashlib.sha256()
                    size = 0
                    with bundle.open(name) as handle:
                        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                            digest.update(chunk)
                            size += len(chunk)
                    if size != receipt["byteCount"] or digest.hexdigest() != receipt["sha256"]:
                        raise ValueError(f"Project file changed while writing backup: {name}")
                archived_project = json.loads(bundle.read("project.json"))
                if archived_project.get("id") != project_id or archived_project.get("format") != FORMAT:
                    raise ValueError("Project identity changed during backup")
            target = root / f"morpheus-{project_id}-{uuid.uuid4()}.mwb"
            # Exclusive hard-link publication prevents replacing an existing archive.
            with archive.open("rb+") as archived:
                os.fsync(archived.fileno())
            os.link(archive, target)
            archive.unlink()
            snapshot.unlink()
            staging.rmdir()
            return {"projectId": project_id, "path": str(target),
                    "objectCount": len(objects), "format": BACKUP_FORMAT}
        except Exception:
            # Preserve the staging directory and snapshot for diagnosis.
            raise

    def restore(self, archive: str, parent: str) -> dict:
        source = Path(archive).resolve(strict=True)
        root = Path(parent).resolve(strict=True)
        if not source.is_file() or not root.is_dir():
            raise ValueError("Choose an archive and project folder")
        staging = root / f".morpheus-restore-{uuid.uuid4()}"
        staging.mkdir()
        try:
            with zipfile.ZipFile(source) as bundle:
                manifest_info = bundle.getinfo("backup.json")
                if manifest_info.file_size > 16 * 1024 * 1024:
                    raise ValueError("Desktop backup manifest is too large")
                manifest = json.loads(bundle.read(manifest_info))
                members = self._backup_members(manifest)
                names = bundle.namelist()
                if len(names) != len(set(names)) or set(names) != set(members) | {"backup.json"}:
                    raise ValueError("Desktop backup contains unexpected or duplicate paths")
                for info in bundle.infolist():
                    if info.filename == "backup.json":
                        continue
                    receipt = members[info.filename]
                    if info.is_dir() or info.file_size != receipt["byteCount"] or (
                            ((info.external_attr >> 16) & 0o170000) == 0o120000):
                        raise ValueError("Desktop backup has an invalid file entry")
                    target = staging / info.filename
                    target.parent.mkdir(parents=True, exist_ok=True)
                    digest = hashlib.sha256()
                    size = 0
                    with bundle.open(info) as incoming, target.open("xb") as outgoing:
                        for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                            size += len(chunk)
                            if size > receipt["byteCount"]:
                                raise ValueError("Desktop backup file exceeds its receipt")
                            digest.update(chunk)
                            outgoing.write(chunk)
                    if size != receipt["byteCount"] or digest.hexdigest() != receipt["sha256"]:
                        raise ValueError(f"Desktop backup hash mismatch: {info.filename}")
            project = self._project(staging)
            if project["id"] != manifest["projectId"]:
                raise ValueError("Desktop backup project identity differs")
            with connect(staging / "project.sqlite") as db:
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Restored project SQL failed integrity check")
                objects = db.execute("SELECT sha256, byte_count FROM objects").fetchall()
            expected_objects = {f"objects/{row['sha256'][:2]}/{row['sha256']}" for row in objects}
            if set(members) - {"project.json", "project.sqlite", MIGRATION_BACKUP} != expected_objects:
                raise ValueError("Desktop backup objects do not match project SQL")
            for row in objects:
                digest = row["sha256"]
                if not self._matches_object(staging / "objects" / digest[:2] / digest,
                                            digest, row["byte_count"]):
                    raise ValueError(f"Restored project object is invalid: {digest}")
            with connect(self.catalog) as db:
                existing = db.execute("SELECT path FROM projects WHERE id=?", (project["id"],)).fetchone()
            if existing is not None and Path(existing["path"]).exists():
                raise ValueError("This project is already registered at another folder")
            path = root / f"morpheus-{project['id']}"
            self._require_supported_path(path)
            if path.exists():
                raise ValueError("Restore destination already exists")
            staging.rename(path)
            try:
                registered = self.register(str(path))
            except Exception:
                path.rename(staging)
                raise
            return registered
        except Exception:
            # An invalid restore stays in a named staging folder, never cataloged.
            raise

    @staticmethod
    def _matches_object(path: Path, expected_hash: str, expected_size: int) -> bool:
        try:
            digest = hashlib.sha256()
            size = 0
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
                    size += len(chunk)
            return size == expected_size and digest.hexdigest() == expected_hash
        except OSError:
            return False


def serve(data_dir: Path, default_project_root: Path | None = None) -> None:
    projects = LocalProjects(data_dir, default_project_root)
    print(json.dumps({"kind": "ready", "version": 1}), flush=True)
    for line in sys.stdin:
        request = None
        try:
            request = json.loads(line)
            action = request["action"]
            if action == "list":
                result = projects.list()
            elif action == "create":
                result = projects.create(request["name"], request["parent"])
            elif action == "open":
                result = projects.open(request["projectId"])
            elif action == "register":
                result = projects.register(request["path"])
            elif action == "diagnostics":
                result = projects.diagnostics(request["projectId"])
            elif action == "importAsset":
                result = projects.import_asset(request["projectId"], request["importId"], request["path"])
            elif action == "storyAtomStatus":
                result = projects.story_atom_status(request["projectId"])
            elif action == "initializeStoryAtom":
                result = projects.initialize_story_atom(request["projectId"])
            elif action == "backup":
                result = projects.backup(request["projectId"], request["parent"])
            elif action == "restore":
                result = projects.restore(request["archive"], request["parent"])
            else:
                raise ValueError("Unknown desktop command")
            response = {"id": request.get("id"), "ok": True, "result": result}
        except (KeyError, TypeError, ValueError, OSError, sqlite3.DatabaseError,
                json.JSONDecodeError, UnicodeError, zipfile.BadZipFile) as error:
            response = {"id": request.get("id") if isinstance(request, dict) else None,
                        "ok": False, "error": str(error)}
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
