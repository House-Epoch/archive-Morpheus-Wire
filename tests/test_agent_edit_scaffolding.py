"""Unit tests for the reusable edit scaffolding: edited_project transaction
context manager and the append-only edit ledger + opt-in idempotency."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from pipeline.agent.operations.edit_ledger import (
    append_ledger_entry,
    find_entry_by_key,
    read_ledger,
)
from pipeline.agent.operations.transaction import edited_project


@pytest.fixture()
def project_dir():
    with tempfile.TemporaryDirectory() as td:
        yield Path(td)


def test_edited_project_restores_existing_file_on_failure(project_dir):
    target = project_dir / "project_manifest.json"
    target.write_text('{"v": 1}', encoding="utf-8")

    with pytest.raises(RuntimeError):
        with edited_project(project_dir, ["project_manifest.json"]):
            target.write_text('{"v": 999}', encoding="utf-8")
            raise RuntimeError("boom")

    assert target.read_text(encoding="utf-8") == '{"v": 1}'


def test_edited_project_removes_created_file_on_failure(project_dir):
    target = project_dir / "graph" / "narrative_graph.json"

    with pytest.raises(ValueError):
        with edited_project(project_dir, ["graph/narrative_graph.json"]):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("created", encoding="utf-8")
            raise ValueError("boom")

    assert not target.exists()


def test_edited_project_commits_on_success(project_dir):
    target = project_dir / "f.txt"
    target.write_text("old", encoding="utf-8")
    with edited_project(project_dir, ["f.txt"]):
        target.write_text("new", encoding="utf-8")
    assert target.read_text(encoding="utf-8") == "new"


def test_ledger_append_and_read_tail_and_filter(project_dir):
    append_ledger_entry(project_dir, tool="edit_frame", target_ids=["f_001"], result={"ok": True})
    append_ledger_entry(project_dir, tool="regenerate_frame", target_ids=["f_002"], result={"ok": True})
    append_ledger_entry(project_dir, tool="edit_frame", target_ids=["f_001", "f_003"], result={"ok": True})

    tail = read_ledger(project_dir, limit=2)
    assert len(tail) == 2
    assert tail[-1]["tool"] == "edit_frame"

    only_f001 = read_ledger(project_dir, frame_id="f_001")
    assert len(only_f001) == 2
    assert all("f_001" in e["target_ids"] for e in only_f001)

    # Ledger lines are valid JSON objects.
    lines = (project_dir / "logs" / "edit_ledger.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3
    assert all(isinstance(json.loads(line), dict) for line in lines)


def test_ledger_idempotency_lookup(project_dir):
    assert find_entry_by_key(project_dir, "key-1") is None
    append_ledger_entry(
        project_dir, tool="edit_frame", target_ids=["f_001"],
        result={"committed": True}, idempotency_key="key-1",
    )
    found = find_entry_by_key(project_dir, "key-1")
    assert found is not None
    assert found["result"] == {"committed": True}
    # Empty key never matches.
    assert find_entry_by_key(project_dir, "") is None
