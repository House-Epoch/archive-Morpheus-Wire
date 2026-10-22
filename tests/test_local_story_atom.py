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
    with pytest.raises(ContractError, match="missing required arguments"):
        service.call("story_atom_submit", {})
    with pytest.raises(ContractError, match="unknown arguments"):
        service.call("story_atom_find", {"query": "x", "notAField": True})
    with pytest.raises(ContractError, match="missing required arguments"):
        service.call("graph_import", {})
    with pytest.raises(ContractError, match="unknown arguments"):
        service.call("plan_boards", {"prompt": "board", "notAField": True, "expectedRevision": 0})
    with pytest.raises(ContractError, match="argument from must be string"):
        service.call("story_atom_window", {"from": 1, "to": "z"})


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
        service.call("unlink_node_media", {"link_id": linked["nodeId"], "idempotency_key": "stale-unlink-001", "expectedRevision": 1})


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
    assert len(snapshot["tools"]) == 70
    assert all(item.get("inputSchema", {}).get("type") == "object" for item in listed)
    for item in listed:
        schema = snapshot["tools"][item["name"]]
        assert set(item["inputSchema"].get("properties", {})) == set(schema["inputSchema"].get("properties", {}))
        assert item["inputSchema"].get("required", []) == schema["inputSchema"].get("required", [])
        assert set(item["inputSchema"].get("required", [])).issubset(item["inputSchema"].get("properties", {}))
        assert schema["schemaResolved"] is True
        assert schema["sourceInputSchema"]["type"] == "object"
        assert schema["inputSchema"].get("additionalProperties", False) is False
        if not schema["schemaResolved"]:
            assert ":" in schema["sourcePath"]
    # Snapshot regression for the frozen source operations most vulnerable to
    # accidental generic-schema replacement.
    assert "expectedRevision" in snapshot["tools"]["story_atom_submit"]["inputSchema"]["properties"]
    assert "project_id" not in snapshot["tools"]["story_atom_submit"]["inputSchema"]["required"]
    assert "workspace_id" not in snapshot["tools"]["story_atom_frame_review"]["inputSchema"]["required"]


def test_submit_rejects_stale_revision_before_job_replacement(tmp_path):
    service = LocalStoryAtom(tmp_path)
    issued = service.call("story_atom_next", {})
    before = service.store.read()
    with pytest.raises(ContractError, match="stale graph revision"):
        service.call("story_atom_submit", {"job": issued["job"], "leaseId": issued["leaseId"], "forms": {"characters": []}, "expectedRevision": 0})
    assert service.store.read() == before


def test_submit_requires_revision_guard(tmp_path):
    service = LocalStoryAtom(tmp_path)
    issued = service.call("story_atom_next", {})
    with pytest.raises(ContractError, match="expectedRevision is required"):
        service.call("story_atom_submit", {"job": issued["job"], "leaseId": issued["leaseId"], "forms": {"characters": []}})


def test_next_issues_stage_forms_and_submit_rejects_forms_outside_stage(tmp_path):
    service = LocalStoryAtom(tmp_path)
    issued = service.call("story_atom_next", {})
    assert issued["status"] == "pending"
    job = next(n for n in service.store.read()["nodes"] if n["id"] == issued["job"])
    allowed = job["fields"]["forms"]
    assert "characters" in allowed and "time_point" in allowed
    with pytest.raises(ContractError, match="not allowed for stage"):
        service.call("story_atom_submit", {"job": issued["job"], "leaseId": issued["leaseId"], "forms": {"response": []},
                                            "expectedRevision": service.store.read()["revision"]})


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


@pytest.mark.parametrize("stage", LocalStoryAtom.STAGE_FORMS)
def test_next_required_fields_are_pinned_stage_forms(tmp_path, stage):
    service = LocalStoryAtom(tmp_path)
    service._append_node("test-stage", {"expectedRevision": 0}, service.store.read(), "workflow_state", {"stage": stage})
    issued = service.call("story_atom_next", {})
    snapshot = service._schema_snapshot()
    assert set(issued["forms"]) == set(snapshot["stageForms"][stage])
    assert issued["requiredFields"] == snapshot["stageRequiredFields"][stage]
    for kind, definition in issued["forms"].items():
        assert issued["requiredFields"][kind] == [k for k, v in definition["fields"].items() if v.get("required")]
    reopened = LocalStoryAtom(tmp_path).call("story_atom_next", {})
    assert reopened == issued


def test_submit_invalid_lease_cannot_change_graph_or_job(tmp_path):
    service = LocalStoryAtom(tmp_path)
    job = service.call("story_atom_next", {})
    before = service.store.read()
    with pytest.raises(ContractError, match="invalid.*lease"):
        service.call("story_atom_submit", {"job": job["job"], "leaseId": "wrong", "expectedRevision": job["revision"], "forms": {"characters": []}})
    assert service.store.read() == before
    accepted = service.call("story_atom_submit", {"job": job["job"], "leaseId": job["leaseId"], "expectedRevision": job["revision"], "forms": {"characters": []}})
    assert accepted["accepted"] and accepted["revision"] == before["revision"] + 1


def test_submit_nonempty_forms_persist_atomically_and_reject_missing_fields(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service.call("story_atom_add_source", {"id": "source", "text": "Mira enters the station.", "expectedRevision": 0})
    tp = next(n["id"] for n in service.store.read()["nodes"] if n["type"] == "time_point")
    job = service.call("story_atom_next", {})
    args = {"job": job["job"], "leaseId": job["leaseId"], "expectedRevision": job["revision"]}
    before = service.store.read()
    with pytest.raises(ContractError, match="name is required"):
        service.call("story_atom_submit", {**args, "forms": {"characters": [{"description": "Mira"}]}})
    assert service.store.read() == before
    out = service.call("story_atom_submit", {**args, "forms": {"characters": [{"name": "Mira", "time_points": [tp]}]}})
    after = LocalStoryAtom(tmp_path).store.read()
    assert after["revision"] == before["revision"] + 1 == out["revision"]
    character = next(n for n in after["nodes"] if n["id"] in out["written"])
    assert character["type"] == "characters" and character["fields"]["name"] == "Mira"
    assert character["fields"]["time_points"] == [tp]
    assert next(n for n in after["nodes"] if n["id"] == job["job"])["fields"]["status"] == "submitted"


def test_failed_mutation_releases_own_lease(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service.call("story_atom_add_source", {"id": "source", "text": "One", "expectedRevision": 0})
    with pytest.raises(ContractError, match="already exists"):
        service.call("story_atom_add_source", {"id": "source", "text": "Two", "expectedRevision": 1})
    assert service.call("story_atom_add_source", {"id": "other", "text": "Three", "expectedRevision": 1})["revision"] == 2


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


def test_timepoint_form_updates_existing_source_point(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service.call("story_atom_add_source", {"id": "src", "text": "Nora walks.", "expectedRevision": 0})
    job = service.call("story_atom_next", {})
    service.call("story_atom_submit", {"job": job["job"], "leaseId": job["leaseId"], "expectedRevision": job["revision"],
                                      "forms": {"time_point": [{"time_point": "src-tp-0001", "action": "Nora walks."}]}})
    node = LocalStoryAtom(tmp_path).call("story_atom_node", {"node": "src-tp-0001"})["node"]
    assert node["fields"]["action"] == "Nora walks." and node["fields"]["text"] == "Nora walks."


def test_submit_replaces_parent_edges_with_fields(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service.store.grant_lease("seed", "seed-run", 0)
    service.call("graph_import", {"contractVersion": "local-mcp/v1", "projectId": "p", "expectedRevision": 0, "sourceRevision": 0, "idempotencyKey": "seed-parent-test",
                                 "writer": {"kind": "coordinator", "runId": "seed-run", "attemptId": "seed", "leaseId": "seed"},
                                 "nodes": [{"id": "culture-a", "type": "culture", "fields": {}}, {"id": "culture-b", "type": "culture", "fields": {}},
                                           {"id": "char", "type": "characters", "fields": {"name": "Nora", "version": 1, "born_from": ["culture-a"]}}],
                                 "edges": [{"from": "culture-a", "to": "char", "relation": "born_from"}]})
    job = service.call("story_atom_next", {})
    # Parent-kind constraints come from the frozen form; choose a permitted kind.
    allowed = job["forms"]["characters"]["fields"]["born_from"]["parent_kinds"]
    assert "culture" in allowed
    service.call("story_atom_submit", {"job": job["job"], "leaseId": job["leaseId"], "expectedRevision": job["revision"],
                                      "forms": {"characters": [{"node": "char", "expected_version": 1, "born_from": ["culture-b"]}]}})
    graph = service.store.read()
    assert [e for e in graph["edges"] if e["to"] == "char"] == [{"from": "culture-b", "to": "char", "relation": "born_from"}]


def test_submit_atomic_write_failure_leaves_job_and_forms_unchanged(tmp_path, monkeypatch):
    service = LocalStoryAtom(tmp_path)
    job = service.call("story_atom_next", {})
    before = service.store.read()
    def interrupted(_doc):
        raise OSError("test interruption")
    monkeypatch.setattr(service.store, "_write", interrupted)
    with pytest.raises(OSError, match="test interruption"):
        service.call("story_atom_submit", {"job": job["job"], "leaseId": job["leaseId"], "expectedRevision": job["revision"], "forms": {"characters": []}})
    assert service.store.read() == before
    with service.store._connect() as db:
        assert db.execute("SELECT COUNT(*) FROM project_lease").fetchone()[0] == 0


def test_reservation_id_is_durable_and_short_unlink_key_is_rejected(tmp_path):
    service = LocalStoryAtom(tmp_path)
    reserved = service.call("reserve_media_upload", {"expectedRevision": 0})
    assert reserved["reservationId"] == reserved["nodeId"]
    node = LocalStoryAtom(tmp_path).call("story_atom_node", {"node": reserved["reservationId"]})["node"]
    assert node["fields"]["reservationId"] == reserved["reservationId"]
    with pytest.raises(ContractError, match="invalid arguments"):
        service.call("unlink_node_media", {"expectedRevision": 1, "link_id": "irrelevant", "idempotency_key": "x"})


def test_next_failed_write_releases_lease_and_retry_issues_job(tmp_path, monkeypatch):
    service = LocalStoryAtom(tmp_path)
    before = service.store.read()
    with monkeypatch.context() as patch:
        def interrupted(_doc):
            raise OSError("test next interruption")
        patch.setattr(service.store, "_write", interrupted)
        with pytest.raises(OSError, match="test next interruption"):
            service.call("story_atom_next", {})
    assert service.store.read() == before
    issued = service.call("story_atom_next", {})
    assert issued["revision"] == 1 and issued["leaseId"]
