from __future__ import annotations

import sqlite3

import pytest

from core.local_workspace_registry import (
    RegistryConflict, begin_outline_run, finish_outline_run, get_global_model_config,
    get_outline_run_state, list_roots, record_open, set_global_model_config,
)


def test_catalog_records_atomic_open_revisions_and_reopens(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    database = tmp_path / "local.sqlite3"

    first = record_open(database, root, "proj_stable")
    second = record_open(database, root, "proj_stable")

    assert first["openCount"] == first["revision"] == 1
    assert second["openCount"] == second["revision"] == 2
    assert second["firstOpenedAt"] == first["firstOpenedAt"]
    assert second["lastOpenedAt"] >= first["lastOpenedAt"]

    # A fresh connection models a process restart and must recover the same ID
    # and revision from SQLite.
    assert list_roots(database) == [second]
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 5


def test_catalog_rejects_a_different_identity_for_an_existing_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    database = tmp_path / "local.sqlite3"
    record_open(database, root, "proj_first")

    with pytest.raises(RegistryConflict):
        record_open(database, root, "proj_replaced")

    assert list_roots(database)[0]["projectId"] == "proj_first"


def test_catalog_listing_does_not_create_database_or_record_project(tmp_path):
    database = tmp_path / "not-created.sqlite3"

    assert list_roots(database) == []
    assert not database.exists()


def test_global_model_config_is_revisioned_frozen_and_survives_reopen(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    database = tmp_path / "local.sqlite3"
    record_open(database, root, "proj_stable")
    saved = set_global_model_config(database, "codex", "gpt-6.1-sol", "medium", 0)
    assert saved["configRevision"] == 1
    assert get_global_model_config(database) == saved
    frozen = begin_outline_run(database, root, "proj_stable", "run-1")
    assert frozen["modelId"] == "gpt-6.1-sol"
    live = get_outline_run_state(database, root)
    assert live["runId"] == "run-1" and live["state"] == "running"
    assert live["modelId"] == "gpt-6.1-sol"
    updated = set_global_model_config(database, "codex", "gpt-6.1-sol", "medium", 1)
    assert updated["configRevision"] == 2
    assert frozen["configRevision"] == 1
    with pytest.raises(RegistryConflict, match="already active"):
        begin_outline_run(database, root, "proj_stable", "run-2")
    finish_outline_run(database, "run-1", "failed", "test terminal state")
    assert get_outline_run_state(database, root)["state"] == "failed"


def test_global_model_config_rejects_unverified_provider_and_stale_revision(tmp_path):
    database = tmp_path / "local.sqlite3"
    with pytest.raises(ValueError, match="not currently verified"):
        set_global_model_config(database, "grok", "grok-4.7", "medium", 0)
    set_global_model_config(database, "codex", "gpt-6.1-sol", "medium", 0)
    with pytest.raises(RegistryConflict, match="selection changed"):
        set_global_model_config(database, "codex", "gpt-6.1-sol", "medium", 0)


def test_ephemeral_test_model_is_frozen_without_changing_global_configuration(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    database = tmp_path / "local.sqlite3"
    record_open(database, root, "proj_stable")
    configured = set_global_model_config(database, "codex", "gpt-6.1-sol", "medium", 0)
    frozen = begin_outline_run(database, root, "proj_stable", "run-luna-test", {
        "providerId": "codex", "modelId": "gpt-6-luna", "reasoningEffort": "low",
    })
    assert frozen["selectionSource"] == "ephemeral_test_override"
    assert frozen["modelId"] == "gpt-6-luna"
    assert frozen["configuredSelection"] == {
        "providerId": "codex", "modelId": "gpt-6.1-sol", "reasoningEffort": "medium",
    }
    assert get_global_model_config(database) == configured
    live = get_outline_run_state(database, root)
    assert live["modelId"] == "gpt-6-luna" and live["state"] == "running"
    assert live["configuredSelection"] == {
        "providerId": "codex", "modelId": "gpt-6.1-sol", "reasoningEffort": "medium",
    }
    finish_outline_run(database, "run-luna-test", "cancelled", "fixture cancellation")


def test_v2_project_choice_migrates_to_one_global_configuration(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    database = tmp_path / "v2.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript("""
            CREATE TABLE local_project_roots (
              project_path TEXT PRIMARY KEY, project_id TEXT NOT NULL,
              first_opened_at TEXT NOT NULL, last_opened_at TEXT NOT NULL,
              open_count INTEGER NOT NULL, revision INTEGER NOT NULL);
            CREATE TABLE local_project_model_selections (
              project_path TEXT PRIMARY KEY, project_id TEXT NOT NULL,
              provider_id TEXT NOT NULL, model_id TEXT NOT NULL,
              reasoning_effort TEXT NOT NULL, selection_revision INTEGER NOT NULL,
              selected_at TEXT NOT NULL);
            CREATE TABLE local_outline_runs (
              run_id TEXT PRIMARY KEY, project_path TEXT NOT NULL, project_id TEXT NOT NULL,
              provider_id TEXT NOT NULL, model_id TEXT NOT NULL, reasoning_effort TEXT NOT NULL,
              selection_revision INTEGER NOT NULL, state TEXT NOT NULL, started_at TEXT NOT NULL,
              finished_at TEXT, error TEXT);
            PRAGMA user_version=2;
        """)
        canonical = str(root.resolve()).lower()
        connection.execute("INSERT INTO local_project_roots VALUES (?, 'proj_stable', 't', 't', 1, 1)", (canonical,))
        connection.execute("INSERT INTO local_project_model_selections VALUES (?, 'proj_stable', 'codex', 'gpt-6.1-sol', 'medium', 1, 't')", (canonical,))

    assert get_global_model_config(database)["modelId"] == "gpt-6.1-sol"
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 5
        assert connection.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='local_project_model_selections'").fetchone()[0] == 0
