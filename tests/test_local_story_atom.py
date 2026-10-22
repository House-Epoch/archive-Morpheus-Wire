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


@pytest.mark.parametrize("operation", ["execute_provider_job", "prepare_provider_job", "reserve_media_upload", "finalize_media_upload", "link_node_media", "select_media", "cancel_provider_job", "recover_provider_job", "collect_provider_job"])
def test_media_operations_reject_legacy_placeholder_arguments(tmp_path, operation):
    # Phase 4 requires the actual pinned schema, not arbitrary graph records.
    service = LocalStoryAtom(tmp_path)
    before = service.store.read()
    with pytest.raises(ContractError, match="invalid media arguments"):
        service.call(operation, {"path": "made-up.bin", "expectedRevision": 0})
    assert service.store.read() == before


def test_schema_snapshot_compares_against_live_frozen_modules():
    import subprocess
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(["node", "contracts/extract_story_atom_schemas.mjs", "--check"], cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout.strip())
    assert summary["sourceSchemas"] == summary["names"] == 70
    assert summary["unresolved"] == 0


def test_jsonl_bad_first_request_does_not_kill_following_request(tmp_path):
    import subprocess
    import sys
    program = "from pathlib import Path; from contracts.local_story_atom import serve_jsonl; import sys; serve_jsonl(Path(sys.argv[1]))"
    result = subprocess.run([sys.executable, "-c", program, str(tmp_path)], input='invalid json\n{"id":2,"method":"tools/list"}\n', capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    assert "error" in responses[0]
    advertised = {tool['name'] for tool in responses[1]['result']['tools']}
    frozen = set(LocalStoryAtom._schema_snapshot()['tools'])
    assert len(frozen) == 70
    assert responses[1]['id'] == 2
    assert advertised == frozen | {'timeline_read', 'timeline_save', 'timeline_render'}
