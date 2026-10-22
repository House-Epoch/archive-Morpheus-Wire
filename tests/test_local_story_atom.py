import json
from pathlib import Path

import pytest

from contracts.local_mcp_runtime import ContractError
from contracts.local_story_atom import LocalStoryAtom


def test_stdio_dispatch_operations_import_export_readback(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service.store.grant_lease("lease-local", "run-local", 0)
    request = {
        "contractVersion": "local-mcp/v1", "projectId": "local-fixture",
        "expectedRevision": 0, "sourceRevision": 0, "idempotencyKey": "import-0001",
        "writer": {"kind": "coordinator", "runId": "run-local", "attemptId": "coordinator", "leaseId": "lease-local"},
        "nodes": [
            {"id": "tp-001", "type": "source", "fields": {"text": "First source slice"}},
            {"id": "scene-001", "type": "scene", "fields": {"label": "Arrival"}},
        ],
        "edges": [{"from": "tp-001", "to": "scene-001", "relation": "supports"}],
    }
    imported = service.call("graph_import", request)
    exported = service.call("graph_export", {})
    assert imported["revision"] == 1
    assert service.call("story_atom_projects", {"action": "open"})["nodeCount"] == 2
    assert service.call("story_atom_find", {"query": "arrival"})["nodes"][0]["id"] == "scene-001"
    assert service.call("story_atom_node", {"node": "scene-001"})["edges"][0]["from"] == "tp-001"
    assert service.call("story_atom_source", {"time_points": ["tp-001"]})["sources"][0]["fields"]["text"] == "First source slice"
    assert len(service.call("story_atom_window", {"from": "scene-001", "to": "tp-001"})["nodes"]) == 2
    assert json.loads((Path(tmp_path) / "graph" / "project_graph.json").read_text()) == exported
    reopened = LocalStoryAtom(tmp_path)
    assert reopened.call("graph_export", {}) == exported


def test_dispatch_fails_closed_for_unported_operation(tmp_path):
    service = LocalStoryAtom(tmp_path)
    with pytest.raises(ContractError, match="not implemented locally"):
        service.call("not_a_pinned_tool", {})


def test_dispatch_rejects_invalid_arguments(tmp_path):
    service = LocalStoryAtom(tmp_path)
    with pytest.raises(ContractError, match="from and to"):
        service.call("story_atom_window", {"from": 1})


def test_atomic_graph_replace_failure_preserves_previous_document(tmp_path, monkeypatch):
    service = LocalStoryAtom(tmp_path)
    original = service.store.read()

    def fail_replace(_source, _target):
        raise OSError("simulated interrupted atomic replace")

    monkeypatch.setattr("contracts.local_mcp_runtime.os.replace", fail_replace)
    with pytest.raises(OSError, match="simulated interrupted"):
        service.store._write({**original, "revision": 99})
    assert service.store.read() == original


def test_reopened_project_recovers_index_from_canonical_graph(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service.store.grant_lease("lease-recovery", "run-recovery", 0)
    request = {
        "contractVersion": "local-mcp/v1", "projectId": "recovery-project",
        "expectedRevision": 0, "sourceRevision": 0, "idempotencyKey": "recovery-001",
        "writer": {"kind": "coordinator", "runId": "run-recovery", "attemptId": "coordinator", "leaseId": "lease-recovery"},
        "nodes": [{"id": "n-recovery", "type": "scene", "fields": {"label": "Recovered"}}],
        "edges": [],
    }
    service.call("graph_import", request)
    with service.store._connect() as db:
        db.execute("DELETE FROM graph_index")
    reopened = LocalStoryAtom(tmp_path)
    with reopened.store._connect() as db:
        assert db.execute("SELECT revision,node_count,edge_count FROM graph_index").fetchone() == (1, 1, 0)


def test_bulk_import_rejects_stale_revision_root_and_lease(tmp_path):
    service = LocalStoryAtom(tmp_path)
    with pytest.raises(ContractError, match="lease"):
        service.call("graph_import", {
            "contractVersion": "local-mcp/v1", "projectId": "p", "expectedRevision": 0,
            "sourceRevision": 0, "idempotencyKey": "no-lease-001",
            "writer": {"kind": "coordinator", "runId": "r", "attemptId": "a", "leaseId": "missing"},
            "nodes": [], "edges": [],
        })


@pytest.mark.parametrize(("operation", "arguments", "read_type"), [
    ("story_atom_add_source", {"text": "Added source", "id": "source-new"}, "source"),
    ("story_atom_approval", {"node": "scene-a"}, "approval_state"),
    ("story_atom_approve", {"node": "scene-a"}, "approval_state"),
    ("story_atom_flags", {"action": "create", "reason": "check"}, "flag"),
    ("story_atom_frame_review", {"node": "scene-a", "status": "reviewed"}, "frame_review"),
    ("story_atom_start", {"text": "start source"}, "ingest_run"),
    ("story_atom_press", {"ticket": "ticket", "payload": {"action": "confirm"}}, "widget_press"),
    ("story_atom_rebase", {"sourceRevision": 0}, "rebase"),
    ("story_atom_workspace", {"name": "Local"}, "workspace"),
    ("set_master_audio", {"path": "audio.wav"}, "audio"),
    ("plan_boards", {"prompt": "board"}, "director_board"),
])
def test_pinned_mutation_persists_reads_back_and_rejects_stale_revision(tmp_path, operation, arguments, read_type):
    service = LocalStoryAtom(tmp_path)
    service.store.grant_lease("initial-lease", "initial-run", 0)
    service.call("graph_import", {
        "contractVersion": "local-mcp/v1", "projectId": "p", "expectedRevision": 0,
        "sourceRevision": 0, "idempotencyKey": "initial-001",
        "writer": {"kind": "coordinator", "runId": "initial-run", "attemptId": "initial", "leaseId": "initial-lease"},
        "nodes": [{"id": "scene-a", "type": "scene", "fields": {"label": "A"}}], "edges": [],
    })
    arguments = {**arguments, "expectedRevision": 1}
    result = service.call(operation, arguments)
    assert result["status"] == "semantic"
    graph = service.call("graph_export", {})
    assert any(n["type"] == read_type for n in graph["nodes"])
    if operation == "story_atom_add_source":
        assert any(e["from"] == "source-new" and e["relation"] == "contains" for e in graph["edges"])
    with pytest.raises(ContractError, match="stale graph revision"):
        service.call(operation, {**arguments, "expectedRevision": 0})


@pytest.mark.parametrize("operation", ["execute_provider_job", "prepare_provider_job", "read_provider_job", "estimate_wave", "reserve_media_upload", "finalize_media_upload", "import_style_reference", "prepare_style_transfer"])
def test_remote_provider_operations_fail_closed(tmp_path, operation):
    service = LocalStoryAtom(tmp_path)
    with pytest.raises(ContractError, match="local_unavailable"):
        service.call(operation, {})


def test_change_and_media_handlers_update_and_read_graph_with_revision_guard(tmp_path):
    service = LocalStoryAtom(tmp_path)
    (tmp_path / "media.bin").write_bytes(b"local-media")
    service.store.grant_lease("seed-lease", "seed-run", 0)
    service.call("graph_import", {
        "contractVersion": "local-mcp/v1", "projectId": "p", "expectedRevision": 0,
        "sourceRevision": 0, "idempotencyKey": "seed-001",
        "writer": {"kind": "coordinator", "runId": "seed-run", "attemptId": "seed", "leaseId": "seed-lease"},
        "nodes": [{"id": "scene", "type": "scene", "fields": {"label": "old"}}], "edges": [],
    })
    changed = service.call("story_atom_change", {"node": "scene", "expectedRevision": 1, "fields": {"label": "new"}})
    assert changed["node"]["fields"]["label"] == "new"
    linked = service.call("link_node_media", {"node": "scene", "path": "media.bin", "expectedRevision": 2})
    assert service.call("list_node_media", {"node": "scene"})["items"][0]["fields"]["relativePath"] == "media.bin"
    with pytest.raises(ContractError, match="stale graph revision"):
        service.call("unlink_node_media", {"node": "scene", "expectedRevision": 1})


@pytest.mark.parametrize("operation", ["get_execution_updates", "list_provider_tools"])
def test_discovery_reads_do_not_change_revision(tmp_path, operation):
    service = LocalStoryAtom(tmp_path)
    before = service.store.read()["revision"]
    service.call(operation, {})
    assert service.store.read()["revision"] == before


def test_tools_list_names_match_frozen_inventory_and_each_has_schema(tmp_path):
    service = LocalStoryAtom(tmp_path)
    listed = service.list_tools()
    snapshot = service._schema_snapshot()
    assert {item["name"] for item in listed} == set(snapshot["tools"])
    assert set(snapshot["tools"]).isdisjoint({item["name"] for item in snapshot["unresolved"]})
    assert all(item.get("inputSchema", {}).get("type") == "object" for item in listed)
    for item in listed:
        schema = snapshot["tools"][item["name"]]
        assert set(item["inputSchema"].get("properties", {})) == set(schema["inputSchema"].get("properties", {}))
        assert item["inputSchema"].get("required", []) == schema["inputSchema"].get("required", [])


def test_submit_rejects_stale_revision_before_job_replacement(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service._append_node("fixture", {"expectedRevision": 0}, service.store.read(), "workflow_job",
                         {"status": "pending", "requiredFields": ["response"]}, target_id=None)
    job = next(n for n in service.store.read()["nodes"] if n["type"] == "workflow_job")
    before = service.store.read()
    with pytest.raises(ContractError, match="stale graph revision"):
        service.call("story_atom_submit", {"job": job["id"], "forms": {"response": "ok"}, "expectedRevision": 0})
    assert service.store.read() == before


def test_submit_requires_revision_guard(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service._append_node("fixture", {"expectedRevision": 0}, service.store.read(), "workflow_job",
                         {"status": "pending", "requiredFields": ["response"]}, target_id=None)
    job = next(n for n in service.store.read()["nodes"] if n["type"] == "workflow_job")
    with pytest.raises(ContractError, match="expectedRevision is required"):
        service.call("story_atom_submit", {"job": job["id"], "forms": {"response": "ok"}})
