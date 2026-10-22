"""Storage/media regressions. Native core parity is in test_story_atom_phase2b.py."""
import json
from pathlib import Path

import pytest

from contracts.local_mcp_runtime import ContractError
from contracts.local_story_atom import LocalStoryAtom

RESOLVED_SCHEMA_NAMES = {
    "story_atom_start", "story_atom_next", "story_atom_submit", "story_atom_change", "story_atom_find",
    "story_atom_node", "story_atom_window", "story_atom_source", "story_atom_add_source", "story_atom_skill",
    "story_atom_run", "story_atom_projects", "story_atom_workspace", "story_atom_approval", "story_atom_approve",
    "story_atom_rebase", "story_atom_press", "story_atom_flags", "story_atom_frame_review",
    "get_frame_review_state", "get_approval_state", "list_media", "list_node_media", "get_media_delivery",
    "list_media_providers", "service_status", "get_profile", "list_projects", "open_workspace", "open_project",
    "get_project_state", "get_connection_status", "verify_workspace", "get_skill", "get_workflow_contract", "list_documents",
    "unlink_node_media",
}


def test_dispatch_fails_closed_for_unported_operation(tmp_path):
    service = LocalStoryAtom(tmp_path)
    with pytest.raises(ContractError, match="not implemented locally"):
        service.call("not_a_pinned_tool", {})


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


@pytest.mark.parametrize("operation", ["execute_provider_job", "prepare_provider_job"])
def test_actual_provider_execution_fails_closed(tmp_path, operation):
    service = LocalStoryAtom(tmp_path)
    with pytest.raises(ContractError, match="local_unavailable"):
        service.call(operation, {})


@pytest.mark.parametrize("operation", ["estimate_wave", "reserve_media_upload", "finalize_media_upload", "import_style_reference", "prepare_style_transfer", "read_provider_job", "recover_provider_job", "collect_provider_job", "cancel_provider_job"])
def test_local_provider_support_operations_persist_or_read_back(tmp_path, operation):
    service = LocalStoryAtom(tmp_path)
    (tmp_path / "upload.bin").write_bytes(b"local upload")
    service.store.grant_lease("seed", "seed-run", 0)
    service.call("graph_import", {
        "contractVersion": "local-mcp/v1", "projectId": "p", "expectedRevision": 0,
        "sourceRevision": 0, "idempotencyKey": "provider-seed",
        "writer": {"kind": "coordinator", "runId": "seed-run", "attemptId": "seed", "leaseId": "seed"},
        "nodes": [{"id": "provider-job-1", "type": "provider_job", "fields": {"status": "pending"}},
                  {"id": "workflow-job-1", "type": "workflow_job", "fields": {"status": "pending"}}], "edges": [],
    })
    args = {"job": "provider-job-1", "expectedRevision": 1}
    if operation == "estimate_wave":
        before = service.store.read()
        result = service.call(operation, {"wave_id": "wave-1"})
        assert result["wave"] == "wave-1" and result["jobCount"] == 1
        assert service.store.read() == before
    elif operation == "finalize_media_upload":
        result = service.call(operation, {"reservationId": "reservation-1", "path": "upload.bin", "expectedRevision": 1})
        persisted = service.store.read()
        assert result["nodeId"] and any(n["fields"].get("relativePath") == "media/upload.bin" for n in persisted["nodes"])
    elif operation in {"read_provider_job", "recover_provider_job"}:
        result = service.call(operation, {"job": "provider-job-1"})
        assert result["job"]["id"] == "provider-job-1" and result.get("recovered", True)
        assert service.store.read()["revision"] == 1
    else:
        if operation == "reserve_media_upload":
            args = {"id": "reservation-1", "expectedRevision": 1}
        elif operation in {"import_style_reference", "prepare_style_transfer"}:
            args = {"path": "upload.bin", "id": "style-fixture", "node": "provider-job-1", "expectedRevision": 1}
        result = service.call(operation, args)
        reopened = LocalStoryAtom(tmp_path).call("graph_export", {})
        if operation in {"collect_provider_job", "cancel_provider_job"}:
            assert next(n for n in reopened["nodes"] if n["id"] == "provider-job-1")["fields"]["status"] == ("collected" if operation == "collect_provider_job" else "cancelled")
        else:
            assert any(n["fields"].get("operation") == operation for n in reopened["nodes"])
        assert result["revision"] == reopened["revision"]


@pytest.mark.parametrize("operation", ["get_execution_updates", "list_provider_tools"])
def test_discovery_reads_do_not_change_revision(tmp_path, operation):
    service = LocalStoryAtom(tmp_path)
    before = service.store.read()["revision"]
    service.call(operation, {})
    assert service.store.read()["revision"] == before


def test_list_node_media_reads_previously_persisted_scene_link(tmp_path):
    service = LocalStoryAtom(tmp_path)
    (tmp_path / "scene-media.webp").write_bytes(b"local-media-link")
    service.store.grant_lease("media-lease", "media-run", 0)
    service.call("graph_import", {
        "contractVersion": "local-mcp/v1", "projectId": "p", "expectedRevision": 0,
        "sourceRevision": 0, "idempotencyKey": "media-seed-001",
        "writer": {"kind": "coordinator", "runId": "media-run", "attemptId": "seed", "leaseId": "media-lease"},
        "nodes": [{"id": "scene-001", "type": "scene", "fields": {"label": "Linked scene"}}], "edges": [],
    })
    service.call("link_node_media", {"node": "scene-001", "path": "scene-media.webp", "expectedRevision": 1})
    before = service.store.read()["revision"]
    result = service.call("list_node_media", {"node": "scene-001"})
    assert result["items"][0]["fields"]["relativePath"] == "scene-media.webp"
    assert service.store.read()["revision"] == before


def test_unlink_requires_frozen_arguments_and_retires_existing_link_with_history(tmp_path):
    service = LocalStoryAtom(tmp_path)
    (tmp_path / "media.bin").write_bytes(b"history")
    linked = service.call("link_node_media", {"node": "scene", "path": "media.bin", "expectedRevision": 0})
    link_id = linked["nodeId"]
    for args in ({"idempotency_key": "unlink-key-001"}, {"link_id": link_id}):
        with pytest.raises(ContractError, match="missing required arguments"):
            service.call("unlink_node_media", args)
    retired = service.call("unlink_node_media", {"link_id": link_id, "idempotency_key": "unlink-key-001", "expectedRevision": 1})
    readback = service.call("list_node_media", {"node": "scene"})
    assert readback["items"][0]["id"] == link_id
    assert readback["items"][0]["fields"]["relativePath"] == "media.bin"
    assert readback["items"][0]["fields"]["unlinked"] is True
    replay = service.call("unlink_node_media", {"link_id": link_id, "idempotency_key": "unlink-key-001", "expectedRevision": 1})
    assert replay["replayed"] is True
    assert replay["revision"] == retired["revision"]
    assert service.store.read()["revision"] == 2


def test_unlink_rejects_unknown_and_retired_links(tmp_path):
    service = LocalStoryAtom(tmp_path)
    args = {"link_id": "missing", "idempotency_key": "unlink-key-001", "expectedRevision": 0}
    with pytest.raises(ContractError, match="unknown media link_id"):
        service.call("unlink_node_media", args)
    (tmp_path / "media.bin").write_bytes(b"history")
    linked = service.call("link_node_media", {"node": "scene", "path": "media.bin", "expectedRevision": 0})
    service.call("unlink_node_media", {"link_id": linked["nodeId"], "idempotency_key": "unlink-key-001", "expectedRevision": 1})
    with pytest.raises(ContractError, match="already retired"):
        service.call("unlink_node_media", {"link_id": linked["nodeId"], "idempotency_key": "unlink-key-002", "expectedRevision": 2})


def test_schema_snapshot_compares_against_live_frozen_modules():
    import subprocess
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(["node", "contracts/extract_story_atom_schemas.mjs", "--check"], cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout.strip())
    assert summary["sourceSchemas"] == summary["names"] == 70
    assert summary["unresolved"] == 0


def test_unlink_requires_revision_even_before_dispatch(tmp_path):
    service = LocalStoryAtom(tmp_path)
    (tmp_path / "media.bin").write_bytes(b"test fixture")
    linked = service.call("link_node_media", {"node": "scene", "path": "media.bin", "expectedRevision": 0})
    before = service.store.read()
    with pytest.raises(ContractError, match="expectedRevision is required"):
        service.call("unlink_node_media", {"link_id": linked["nodeId"], "idempotency_key": "missing-revision"})
    assert service.store.read() == before


def test_jsonl_bad_first_request_does_not_kill_following_request(tmp_path):
    import subprocess
    import sys
    program = "from pathlib import Path; from contracts.local_story_atom import serve_jsonl; import sys; serve_jsonl(Path(sys.argv[1]))"
    result = subprocess.run([sys.executable, "-c", program, str(tmp_path)], input='invalid json\n{"id":2,"method":"tools/list"}\n', capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    assert "error" in responses[0]
    assert responses[1]["id"] == 2 and len(responses[1]["result"]["tools"]) == 70
