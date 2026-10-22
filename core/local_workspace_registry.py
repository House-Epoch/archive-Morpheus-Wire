"""SQLite catalog for local project roots opened by the desktop app.

The folder remains authoritative for project identity, metadata, authored
Story Atom content and media. This database owns only the local root catalog
and its open timestamps/count; it is never a second story or project model.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 5
DEFAULT_DATABASE = Path.home() / ".morpheuswire" / "local_workspace.sqlite3"

_LEGACY_OUTLINE_SELECTIONS = {
    ("codex", "gpt-6.1-sol", "medium"),
    ("codex", "gpt-6.1-sol", "xhigh"),
    ("codex", "gpt-6.1-sol", "xhigh"),
    ("codex", "gpt-6-luna", "low"),
    ("codex", "gpt-6-luna", "medium"),
    ("grok", "", "high"),
    ("agy", "gemini-3.8-flash", "high"),
    ("agy", "gemini-3.8-flash", "medium"),
    ("agy", "gemini-3.8-flash", "low"),
    ("agy", "flash", "medium"),
    ("agy", "flash", "high"),
    ("agy", "flash", "low"),
    ("agy", "pro", "high"),
    ("agy", "pro", "medium"),
    ("agy", "flash_lite", "low"),
}

# Explicit combinations currently permitted by the local model registry. Chat
# catalog entries are candidates; catalog presence alone does not verify access.
_VERIFIED_CHAT_SELECTIONS = {
    ("claude", "claude-opus-5-5", "high"),
    ("codex", "gpt-6.1-sol", "medium"),
    ("codex", "gpt-6.1-sol", "xhigh"),
    ("codex", "gpt-6-luna", "low"),
    ("codex", "gpt-6-luna", "medium"),
}


class _ChatModelSelections:
    """One model for everything, restricted to explicitly permitted combinations."""

    def _combos(self) -> set[tuple[str, str, str]]:
        from pipeline.llm.director_chat import PROVIDERS

        catalog = {
            (provider_id, model_id, effort)
            for provider_id, provider in PROVIDERS.items()
            for model_id, _label in provider.models
            for effort in provider.efforts or ("",)
        }
        return _VERIFIED_CHAT_SELECTIONS & catalog

    def __contains__(self, selection: object) -> bool:
        return selection in self._combos()

    def __iter__(self):
        return iter(sorted(self._combos()))


SUPPORTED_OUTLINE_SELECTIONS = _ChatModelSelections()


class RegistryConflict(ValueError):
    """A previously registered path now presents a different project ID."""


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def canonical_project_path(value: str | Path) -> str:
    path = Path(value).resolve(strict=True)
    if not path.is_dir():
        raise ValueError("project path must be an existing directory")
    return os.path.normcase(str(path))


def _connect(database: Path, *, create: bool) -> sqlite3.Connection | None:
    if not database.exists() and not create:
        return None
    if create:
        database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database), timeout=5.0, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA synchronous=FULL")
    version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if version not in (0, 1, 2, 3, 4, SCHEMA_VERSION):
        connection.close()
        raise RuntimeError(f"unsupported local workspace database schema: {version}")
    if version == 0:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS local_project_roots (
                    project_path TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    first_opened_at TEXT NOT NULL,
                    last_opened_at TEXT NOT NULL,
                    open_count INTEGER NOT NULL CHECK(open_count > 0),
                    revision INTEGER NOT NULL CHECK(revision > 0)
                )
            """)
            version = 1
    if version == 1:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS local_project_model_selections (
                    project_path TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    reasoning_effort TEXT NOT NULL,
                    selection_revision INTEGER NOT NULL CHECK(selection_revision > 0),
                    selected_at TEXT NOT NULL,
                    FOREIGN KEY(project_path) REFERENCES local_project_roots(project_path)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS local_outline_runs (
                    run_id TEXT PRIMARY KEY,
                    project_path TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    reasoning_effort TEXT NOT NULL,
                    selection_revision INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('running','succeeded','failed','cancelled','timed_out','outcome_unknown')),
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    error TEXT,
                    FOREIGN KEY(project_path) REFERENCES local_project_roots(project_path)
                )
            """)
            connection.execute("CREATE INDEX IF NOT EXISTS local_outline_runs_project_started ON local_outline_runs(project_path, started_at DESC)")
            connection.execute("PRAGMA user_version=2")
            version = 2
    if version == 2:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS local_model_configuration (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    provider_id TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    reasoning_effort TEXT NOT NULL,
                    config_revision INTEGER NOT NULL CHECK(config_revision > 0),
                    configured_at TEXT NOT NULL
                )
            """)
            legacy = connection.execute(
                "SELECT provider_id, model_id, reasoning_effort, selection_revision, selected_at "
                "FROM local_project_model_selections ORDER BY selected_at DESC"
            ).fetchall()
            if legacy:
                distinct = {(str(item["provider_id"]), str(item["model_id"]), str(item["reasoning_effort"])) for item in legacy}
                if len(distinct) > 1:
                    raise RuntimeError("multiple legacy project model choices conflict with the new global configuration; resolve before migration")
                row = legacy[0]
                if (str(row["provider_id"]), str(row["model_id"]), str(row["reasoning_effort"])) not in SUPPORTED_OUTLINE_SELECTIONS:
                    raise RuntimeError("legacy local model selection is not a supported global configuration")
                connection.execute(
                    "INSERT OR IGNORE INTO local_model_configuration "
                    "(singleton, provider_id, model_id, reasoning_effort, config_revision, configured_at) "
                    "VALUES (1, ?, ?, ?, ?, ?)",
                    (row["provider_id"], row["model_id"], row["reasoning_effort"], int(row["selection_revision"]), row["selected_at"]),
                )
            connection.execute("DROP TABLE local_project_model_selections")
            connection.execute("PRAGMA user_version=3")
            version = 3
    if version == 3:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            connection.execute("ALTER TABLE local_model_configuration ADD COLUMN sandbox_policy TEXT NOT NULL DEFAULT 'danger-full-access'")
            connection.execute("ALTER TABLE local_model_configuration ADD COLUMN approval_policy TEXT NOT NULL DEFAULT 'never'")
            connection.execute("ALTER TABLE local_outline_runs ADD COLUMN sandbox_policy TEXT NOT NULL DEFAULT 'danger-full-access'")
            connection.execute("ALTER TABLE local_outline_runs ADD COLUMN approval_policy TEXT NOT NULL DEFAULT 'never'")
            connection.execute("PRAGMA user_version=4")
        version = 4
    if version == 4:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            connection.execute("ALTER TABLE local_outline_runs ADD COLUMN selection_source TEXT NOT NULL DEFAULT 'global_config'")
            connection.execute("ALTER TABLE local_outline_runs ADD COLUMN configured_provider_id TEXT")
            connection.execute("ALTER TABLE local_outline_runs ADD COLUMN configured_model_id TEXT")
            connection.execute("ALTER TABLE local_outline_runs ADD COLUMN configured_reasoning_effort TEXT")
            connection.execute("UPDATE local_outline_runs SET configured_provider_id=provider_id, configured_model_id=model_id, configured_reasoning_effort=reasoning_effort")
            connection.execute("PRAGMA user_version=5")
    return connection


def record_open(database: Path, project_path: str | Path, project_id: str) -> dict[str, Any]:
    root = canonical_project_path(project_path)
    if not isinstance(project_id, str) or not project_id.strip() or any(ord(char) < 32 for char in project_id):
        raise ValueError("project identity must be a non-empty stable ID")
    connection = _connect(database, create=True)
    assert connection is not None
    now = _timestamp()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT project_id, first_opened_at, open_count, revision "
            "FROM local_project_roots WHERE project_path=?", (root,),
        ).fetchone()
        if existing is not None and existing["project_id"] != project_id:
            raise RegistryConflict("the registered folder now has a different project identity")
        if existing is None:
            connection.execute(
                "INSERT INTO local_project_roots "
                "(project_path, project_id, first_opened_at, last_opened_at, open_count, revision) "
                "VALUES (?, ?, ?, ?, 1, 1)", (root, project_id, now, now),
            )
            first_opened, count, revision = now, 1, 1
        else:
            count = int(existing["open_count"]) + 1
            revision = int(existing["revision"]) + 1
            first_opened = str(existing["first_opened_at"])
            connection.execute(
                "UPDATE local_project_roots SET last_opened_at=?, open_count=?, revision=? "
                "WHERE project_path=? AND project_id=? AND revision=?",
                (now, count, revision, root, project_id, int(existing["revision"])),
            )
            if connection.execute("SELECT changes()").fetchone()[0] != 1:
                raise RuntimeError("local project catalog changed during open")
        connection.execute("COMMIT")
        return {
            "projectPath": root,
            "projectId": project_id,
            "firstOpenedAt": first_opened,
            "lastOpenedAt": now,
            "openCount": count,
            "revision": revision,
        }
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def list_roots(database: Path) -> list[dict[str, Any]]:
    connection = _connect(database, create=False)
    if connection is None:
        return []
    try:
        rows = connection.execute(
            "SELECT project_path, project_id, first_opened_at, last_opened_at, open_count, revision "
            "FROM local_project_roots ORDER BY last_opened_at DESC, project_path"
        ).fetchall()
        return [{
            "projectPath": str(row["project_path"]),
            "projectId": str(row["project_id"]),
            "firstOpenedAt": str(row["first_opened_at"]),
            "lastOpenedAt": str(row["last_opened_at"]),
            "openCount": int(row["open_count"]),
            "revision": int(row["revision"]),
        } for row in rows]
    finally:
        connection.close()


def get_global_model_config(database: Path) -> dict[str, Any] | None:
    connection = _connect(database, create=False)
    if connection is None:
        return None
    try:
        row = connection.execute(
            "SELECT provider_id, model_id, reasoning_effort, config_revision, configured_at, sandbox_policy, approval_policy "
            "FROM local_model_configuration WHERE singleton=1"
        ).fetchone()
        if row is None:
            now = _timestamp()
            connection.execute(
                "INSERT OR IGNORE INTO local_model_configuration "
                "(singleton, provider_id, model_id, reasoning_effort, config_revision, configured_at, sandbox_policy, approval_policy) "
                "VALUES (1, 'agy', 'gemini-3.8-flash', 'high', 1, ?, 'danger-full-access', 'never')",
                (now,),
            )
            row = connection.execute(
                "SELECT provider_id, model_id, reasoning_effort, config_revision, configured_at, sandbox_policy, approval_policy "
                "FROM local_model_configuration WHERE singleton=1"
            ).fetchone()
        if row is None:
            return None
        return {
            "providerId": str(row["provider_id"]),
            "modelId": str(row["model_id"]),
            "reasoningEffort": str(row["reasoning_effort"]),
            "configRevision": int(row["config_revision"]),
            "configuredAt": str(row["configured_at"]),
            "sandboxPolicy": str(row["sandbox_policy"]),
            "approvalPolicy": str(row["approval_policy"]),
        }
    finally:
        connection.close()


def _sync_local_settings_files(provider_id: str, model_id: str, reasoning_effort: str) -> None:
    """Keep ~/.morpheuswire/adapters_config.json and settings.json aligned with the top-bar model."""
    home_dir = DEFAULT_DATABASE.parent
    try:
        adapters_file = home_dir / "adapters_config.json"
        adapters_data: dict[str, Any] = {}
        if adapters_file.is_file():
            try:
                loaded = json.loads(adapters_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    adapters_data = loaded
            except Exception:
                adapters_data = {}
        llm_block = adapters_data.get("llm")
        if not isinstance(llm_block, dict):
            llm_block = {}
            adapters_data["llm"] = llm_block
        llm_block["preferred_engine"] = provider_id
        llm_block["model_id"] = model_id
        llm_block["reasoning_effort"] = reasoning_effort
        adapters_file.parent.mkdir(parents=True, exist_ok=True)
        adapters_file.write_text(json.dumps(adapters_data, indent=2), encoding="utf-8")
    except Exception:
        pass
    try:
        settings_file = home_dir / "settings.json"
        if settings_file.is_file():
            loaded = json.loads(settings_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                llm_settings = loaded.get("llm")
                if not isinstance(llm_settings, dict):
                    llm_settings = {}
                    loaded["llm"] = llm_settings
                llm_settings["providerId"] = provider_id
                llm_settings["modelId"] = model_id
                llm_settings["reasoningEffort"] = reasoning_effort
                settings_file.write_text(json.dumps(loaded, indent=2), encoding="utf-8")
    except Exception:
        pass


def set_global_model_config(
    database: Path,
    provider_id: str,
    model_id: str,
    reasoning_effort: str,
    expected_revision: int,
) -> dict[str, Any]:
    selection_key = (provider_id, model_id, reasoning_effort)
    if selection_key not in SUPPORTED_OUTLINE_SELECTIONS:
        raise ValueError("This provider/model/effort combination is not currently verified for Story Atom outlining.")
    connection = _connect(database, create=True)
    assert connection is not None
    now = _timestamp()
    try:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute(
            "SELECT config_revision FROM local_model_configuration WHERE singleton=1"
        ).fetchone()
        actual_revision = int(current["config_revision"]) if current else 0
        if actual_revision != int(expected_revision):
            raise RegistryConflict(f"model selection changed (expected revision {expected_revision}, found {actual_revision})")
        revision = actual_revision + 1
        connection.execute(
            "INSERT INTO local_model_configuration "
            "(singleton, provider_id, model_id, reasoning_effort, config_revision, configured_at, sandbox_policy, approval_policy) "
            "VALUES (1, ?, ?, ?, ?, ?, 'danger-full-access', 'never') ON CONFLICT(singleton) DO UPDATE SET "
            "provider_id=excluded.provider_id, model_id=excluded.model_id, "
            "reasoning_effort=excluded.reasoning_effort, config_revision=excluded.config_revision, "
            "configured_at=excluded.configured_at, sandbox_policy=excluded.sandbox_policy, approval_policy=excluded.approval_policy",
            (provider_id, model_id, reasoning_effort, revision, now),
        )
        connection.execute("COMMIT")
        try:
            if Path(database).resolve() == DEFAULT_DATABASE.resolve():
                _sync_local_settings_files(provider_id, model_id, reasoning_effort)
        except Exception:
            pass
        return {
            "providerId": provider_id,
            "modelId": model_id,
            "reasoningEffort": reasoning_effort,
            "configRevision": revision,
            "configuredAt": now,
            "sandboxPolicy": "danger-full-access",
            "approvalPolicy": "never",
        }
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def begin_outline_run(
    database: Path,
    project_path: str | Path,
    project_id: str,
    run_id: str,
    selection_override: dict[str, str] | None = None,
) -> dict[str, Any]:
    root = canonical_project_path(project_path)
    if not run_id or len(run_id) > 128 or any(ord(char) < 32 for char in run_id):
        raise ValueError("outline run ID is invalid")
    connection = _connect(database, create=False)
    if connection is None:
        raise RegistryConflict("choose a verified local model before starting Story Atom")
    now = _timestamp()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT provider_id, model_id, reasoning_effort, config_revision, sandbox_policy, approval_policy "
            "FROM local_model_configuration WHERE singleton=1"
        ).fetchone()
        if row is None:
            now_seed = _timestamp()
            connection.execute(
                "INSERT OR IGNORE INTO local_model_configuration "
                "(singleton, provider_id, model_id, reasoning_effort, config_revision, configured_at, sandbox_policy, approval_policy) "
                "VALUES (1, 'agy', 'gemini-3.8-flash', 'high', 1, ?, 'danger-full-access', 'never')",
                (now_seed,),
            )
            row = connection.execute(
                "SELECT provider_id, model_id, reasoning_effort, config_revision, sandbox_policy, approval_policy "
                "FROM local_model_configuration WHERE singleton=1"
            ).fetchone()
        if row is None:
            raise RegistryConflict("configure a verified local Story Atom model in Settings before starting the outline")
        configured = {
            "providerId": str(row["provider_id"]),
            "modelId": str(row["model_id"]),
            "reasoningEffort": str(row["reasoning_effort"]),
        }
        effective = dict(selection_override or configured)
        if (effective.get("providerId"), effective.get("modelId"), effective.get("reasoningEffort")) not in SUPPORTED_OUTLINE_SELECTIONS:
            raise ValueError("This test override is not a verified Story Atom provider/model/effort combination.")
        selection_source = "ephemeral_test_override" if selection_override else "global_config"
        active = connection.execute(
            "SELECT run_id FROM local_outline_runs WHERE project_path=? AND state='running'", (root,),
        ).fetchone()
        if active:
            raise RegistryConflict("a Story Atom outline run is already active for this project")
        existing_root = connection.execute(
            "SELECT project_id FROM local_project_roots WHERE project_path=?", (root,)
        ).fetchone()
        if existing_root is None:
            connection.execute(
                "INSERT INTO local_project_roots (project_path, project_id, first_opened_at, last_opened_at, open_count, revision) "
                "VALUES (?, ?, ?, ?, 1, 1)",
                (root, project_id, now, now),
            )
        connection.execute(
            "INSERT INTO local_outline_runs "
            "(run_id, project_path, project_id, provider_id, model_id, reasoning_effort, selection_revision, state, started_at, sandbox_policy, approval_policy, selection_source, configured_provider_id, configured_model_id, configured_reasoning_effort) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?)",
            (run_id, root, project_id, effective["providerId"], effective["modelId"], effective["reasoningEffort"], int(row["config_revision"]), now, row["sandbox_policy"], row["approval_policy"], selection_source, configured["providerId"], configured["modelId"], configured["reasoningEffort"]),
        )
        connection.execute("COMMIT")
        return {
            "runId": run_id,
            "projectPath": root,
            "projectId": project_id,
            "providerId": effective["providerId"],
            "modelId": effective["modelId"],
            "reasoningEffort": effective["reasoningEffort"],
            "selectionSource": selection_source,
            "configuredSelection": configured,
            "configRevision": int(row["config_revision"]),
            "sandboxPolicy": str(row["sandbox_policy"]),
            "approvalPolicy": str(row["approval_policy"]),
            "state": "running",
            "startedAt": now,
        }
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def finish_outline_run(database: Path, run_id: str, state: str, error: str = "") -> dict[str, Any]:
    if state not in {"succeeded", "failed", "cancelled", "timed_out", "outcome_unknown"}:
        raise ValueError("outline run terminal state is invalid")
    connection = _connect(database, create=False)
    if connection is None:
        raise RegistryConflict("outline run catalog is unavailable")
    now = _timestamp()
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "UPDATE local_outline_runs SET state=?, finished_at=?, error=? WHERE run_id=? AND state='running'",
            (state, now, (error or "")[-2000:], run_id),
        )
        if connection.execute("SELECT changes()").fetchone()[0] != 1:
            existing = connection.execute(
                "SELECT state FROM local_outline_runs WHERE run_id=?", (run_id,),
            ).fetchone()
            if existing is None or existing["state"] != state:
                raise RegistryConflict("outline run is already terminal or no longer current")
        connection.execute("COMMIT")
        return {"runId": run_id, "state": state, "finishedAt": now, "error": (error or "")[-2000:]}
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def get_outline_run_state(database: Path, project_path: str | Path) -> dict[str, Any] | None:
    """Read the latest local run selection and lifecycle for one verified folder."""
    root = canonical_project_path(project_path)
    connection = _connect(database, create=False)
    if connection is None:
        return None
    try:
        row = connection.execute(
            "SELECT run_id, project_id, provider_id, model_id, reasoning_effort, state, "
            "started_at, finished_at, error, selection_source, configured_provider_id, "
            "configured_model_id, configured_reasoning_effort "
            "FROM local_outline_runs WHERE project_path=? ORDER BY started_at DESC LIMIT 1",
            (root,),
        ).fetchone()
        if row is None:
            return None
        return {
            "runId": str(row["run_id"]), "projectId": str(row["project_id"]),
            "providerId": str(row["provider_id"]), "modelId": str(row["model_id"]),
            "reasoningEffort": str(row["reasoning_effort"]), "state": str(row["state"]),
            "startedAt": str(row["started_at"]), "finishedAt": row["finished_at"],
            "error": str(row["error"] or ""),
            "selectionSource": str(row["selection_source"]),
            "configuredSelection": {
                "providerId": str(row["configured_provider_id"]),
                "modelId": str(row["configured_model_id"]),
                "reasoningEffort": str(row["configured_reasoning_effort"]),
            },
        }
    finally:
        connection.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path(os.environ.get("MORPHEUS_LOCAL_WORKSPACE_DB", DEFAULT_DATABASE)))
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("list")
    record = subparsers.add_parser("record-open")
    record.add_argument("--project-path", required=True)
    record.add_argument("--project-id", required=True)
    subparsers.add_parser("get-global-model-config")
    save_selection = subparsers.add_parser("set-global-model-config")
    save_selection.add_argument("--provider-id", required=True)
    save_selection.add_argument("--model-id", required=True)
    save_selection.add_argument("--reasoning-effort", required=True)
    save_selection.add_argument("--expected-revision", type=int, required=True)
    begin_run = subparsers.add_parser("begin-outline-run")
    begin_run.add_argument("--project-path", required=True)
    begin_run.add_argument("--project-id", required=True)
    begin_run.add_argument("--run-id", required=True)
    finish_run = subparsers.add_parser("finish-outline-run")
    finish_run.add_argument("--run-id", required=True)
    finish_run.add_argument("--state", required=True)
    finish_run.add_argument("--error", default="")
    run_state = subparsers.add_parser("get-outline-run-state")
    run_state.add_argument("--project-path", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            result = list_roots(args.database)
        elif args.command == "record-open":
            result = record_open(args.database, args.project_path, args.project_id)
        elif args.command == "get-global-model-config":
            # The studio offers exactly the selections Story Atom can run.
            result = {**(get_global_model_config(args.database) or {}), "options": [
                {"providerId": p, "modelId": m, "reasoningEffort": e} for p, m, e in sorted(SUPPORTED_OUTLINE_SELECTIONS)]}
        elif args.command == "set-global-model-config":
            result = set_global_model_config(args.database, args.provider_id, args.model_id, args.reasoning_effort, args.expected_revision)
        elif args.command == "begin-outline-run":
            result = begin_outline_run(args.database, args.project_path, args.project_id, args.run_id)
        elif args.command == "get-outline-run-state":
            result = get_outline_run_state(args.database, args.project_path)
        else:
            result = finish_outline_run(args.database, args.run_id, args.state, args.error)
    except Exception as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
