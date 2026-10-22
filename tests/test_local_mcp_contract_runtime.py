"""Executable R0 contract tests; all provider/media values here are fixtures."""
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import http.client
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import tempfile

import pytest

from contracts.local_mcp_runtime import (
    ApprovalLedger, ContractError, MediaJobLedger, ProjectStore, authorize_local, consume_approval, digest,
    new_local_token, transition_media, validate_pregraph,
)


def graph_request(**overrides):
    value = {
        "contractVersion": "local-mcp/v1", "projectId": "fixture-project",
        "expectedRevision": 0, "sourceRevision": 0, "idempotencyKey": "import-0001",
        "writer": {"kind": "coordinator", "runId": "run-1", "attemptId": "coord-1", "leaseId": "lease-1"},
        "nodes": [{"id": "n1", "type": "scene", "fields": {"label": "fixture"}}],
        "edges": [],
    }
    value.update(overrides)
    return value


def test_import_commits_once_replays_identically_and_recovers_sqlite(tmp_path):
    store = ProjectStore(tmp_path)
    store.grant_lease("lease-1", "run-1", 0)
    request = graph_request()
    assert store.import_graph(request) == {"revision": 1, "requestSha256": digest(request), "replayed": False}
    assert store.import_graph(request) == {"revision": 1, "requestSha256": digest(request), "replayed": True}
    changed = graph_request(nodes=[{"id": "n2", "type": "scene", "fields": {}}])
    with pytest.raises(ContractError, match="idempotency key reused"):
        store.import_graph(changed)
    with pytest.raises(ContractError, match="stale graph revision"):
        store.import_graph(graph_request(idempotencyKey="import-0002"))
    # Simulate a crash after canonical file commit but before derived SQLite refresh.
    with store._connect() as db:
        db.execute("DELETE FROM graph_index")
    recovered = ProjectStore(tmp_path)
    with recovered._connect() as db:
        assert db.execute("SELECT revision,node_count FROM graph_index").fetchone() == (1, 1)
    assert json.loads(recovered.graph_path.read_text())["revision"] == 1


def test_successful_import_releases_lease_for_next_coordinator_run(tmp_path):
    store = ProjectStore(tmp_path)
    store.grant_lease("lease-1", "run-1", 0)
    store.import_graph(graph_request())
    store.grant_lease("lease-2", "run-2", 1)
    with store._connect() as db:
        assert db.execute("SELECT lease_id,run_id,source_revision FROM project_lease WHERE slot=1").fetchone() == ("lease-2", "run-2", 1)
    store.release_lease("lease-2")
    with store._connect() as db:
        assert db.execute("SELECT count(*) FROM project_lease").fetchone()[0] == 0


def test_import_rejects_bad_writer_lease_and_source_binding(tmp_path):
    store = ProjectStore(tmp_path)
    store.grant_lease("lease-1", "run-1", 0)
    with pytest.raises(ContractError, match="only coordinator"):
        store.import_graph(graph_request(writer={"kind": "user", "runId": "run-1", "attemptId": "attempt-1", "leaseId": "lease-1"}))
    with pytest.raises(ContractError, match="lease"):
        store.import_graph(graph_request(writer={"kind": "coordinator", "runId": "other", "attemptId": "a", "leaseId": "lease-1"}))
    with pytest.raises(ContractError, match="single-writer"):
        store.grant_lease("lease-2", "run-2", 0)


def test_concurrent_imports_serialize_and_project_id_is_store_bound(tmp_path):
    store_a, store_b = ProjectStore(tmp_path), ProjectStore(tmp_path)
    store_a.grant_lease("lease-1", "run-1", 0)
    requests = [graph_request(idempotencyKey="parallel-0001"), graph_request(idempotencyKey="parallel-0002", nodes=[{"id": "n2", "type": "scene", "fields": {}}])]
    def write(pair):
        store, req = pair
        try:
            return store.import_graph(req)
        except ContractError as exc:
            return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(write, [(store_a, requests[0]), (store_b, requests[1])]))
    assert sum(isinstance(value, dict) for value in outcomes) == 1
    assert sum(value == "stale graph revision" for value in outcomes) == 1
    wrong_project = graph_request(expectedRevision=1, idempotencyKey="other-project-0001", projectId="different-project")
    with pytest.raises(ContractError, match="project ID"):
        store_a.import_graph(wrong_project)


def test_approval_binds_exact_payload_and_is_single_use():
    payload = {"projectId": "fixture-project", "operationId": "generate", "provider": "higgsfield", "modelId": "fixture-model", "inputSha256": "a" * 64}
    approval = {
        "contractVersion": "local-mcp/v1", "approvalId": "approval-1", **payload,
        "requestSha256": digest(payload), "approvedAt": "2026-10-22T00:00:00Z",
        "expiresAt": "2026-10-23T00:00:00Z", "singleUse": True,
        "maximumSpend": {"currency": "USD", "amount": "1.00"}, "approvedBy": "fixture-user",
    }
    used = set()
    now = datetime(2026, 10, 22, tzinfo=timezone.utc)
    assert consume_approval(approval, payload, used, now) == "approval-1"
    with pytest.raises(ContractError, match="already consumed"):
        consume_approval(approval, payload, used, now)
    altered = {**payload, "modelId": "different-model"}
    with pytest.raises(ContractError, match="provider/model mismatch"):
        consume_approval(approval, altered, set(), now)
    with pytest.raises(ContractError, match="payload differs"):
        consume_approval({**approval, "requestSha256": "b" * 64}, payload, set(), now)
    expired = {**approval, "expiresAt": "2026-10-21T23:59:59Z"}
    with pytest.raises(ContractError, match="approval expired"):
        consume_approval(expired, payload, set(), now)


def test_approval_single_use_survives_process_restart(tmp_path):
    payload = {"projectId": "fixture", "operationId": "op", "provider": "higgsfield", "modelId": "fixture-model", "inputSha256": "e" * 64}
    approval = {"contractVersion": "local-mcp/v1", "approvalId": "durable-1", **payload,
                "requestSha256": digest(payload), "approvedAt": "2026-10-22T00:00:00Z",
                "expiresAt": "2026-10-23T00:00:00Z", "singleUse": True,
                "maximumSpend": {"currency": "USD", "amount": "1.00"}, "approvedBy": "fixture-user"}
    now = datetime(2026, 10, 22, tzinfo=timezone.utc)
    ApprovalLedger(tmp_path / "approval.sqlite3").consume(approval, payload, now)
    with pytest.raises(ContractError, match="already consumed"):
        ApprovalLedger(tmp_path / "approval.sqlite3").consume(approval, payload, now)


def test_media_reconciliation_requires_remote_identity_artifact_and_terminal_immutability(tmp_path):
    job = {"contractVersion": "local-mcp/v1", "jobId": "fixture-job", "projectId": "fixture-project",
           "provider": "higgsfield", "modelId": "fixture-model", "approvalId": "fixture-approval",
           "requestSha256": "a" * 64, "inputSha256": "b" * 64, "status": "queued",
           "remoteJobId": None, "createdAt": "2026-10-22T00:00:00Z", "updatedAt": "2026-10-22T00:00:00Z"}
    submitted = transition_media(job, "submitted", remote_job_id="fixture-remote-id")
    project = tmp_path / "project"
    project.mkdir()
    media = project / "media" / "out.mp4"
    media.parent.mkdir()
    media.write_bytes(b"fixture bytes")
    artifact = {"sha256": hashlib.sha256(media.read_bytes()).hexdigest(), "relativePath": "media/out.mp4",
                "byteLength": media.stat().st_size, "_projectRoot": project}
    succeeded = transition_media(submitted, "succeeded", artifact=artifact)
    assert succeeded["status"] == "succeeded" and succeeded["remoteJobId"] == "fixture-remote-id"
    assert "_projectRoot" not in succeeded["artifact"]
    with pytest.raises(ContractError, match="project-root"):
        transition_media(submitted, "succeeded", artifact={"sha256": "c" * 64, "relativePath": "media/out.mp4", "byteLength": 13})
    with pytest.raises(ContractError, match="checksum/length"):
        transition_media(submitted, "succeeded", artifact={**artifact, "sha256": "c" * 64})
    with pytest.raises(ContractError, match="illegal media transition"):
        transition_media(succeeded, "running")
    with pytest.raises(ContractError, match="identity cannot change"):
        transition_media(submitted, "running", remote_job_id="different-remote-id")
    unknown = transition_media(submitted, "unknown")
    with pytest.raises(ContractError, match="illegal media transition"):
        transition_media(unknown, "submitted", remote_job_id="fixture-remote-id")


def test_pre_submission_cancel_needs_no_remote_job_id():
    job = {"contractVersion": "local-mcp/v1", "jobId": "fixture-cancel", "projectId": "fixture-project",
           "provider": "higgsfield", "modelId": "fixture-model", "approvalId": "fixture-approval",
           "requestSha256": "a" * 64, "inputSha256": "b" * 64, "status": "queued", "remoteJobId": None,
           "lastReconciledAt": None, "createdAt": "2026-10-22T00:00:00Z", "updatedAt": "2026-10-22T00:00:00Z"}
    cancelled = transition_media(job, "cancelled")
    assert cancelled["remoteJobId"] is None and cancelled["lastReconciledAt"] is None
    with pytest.raises(ContractError, match="illegal media transition"):
        transition_media(cancelled, "queued")


def test_offline_media_queue_persists_and_restart_exposes_reconciliation_candidate(tmp_path):
    path = tmp_path / "media-jobs.sqlite3"
    job = {"contractVersion": "local-mcp/v1", "jobId": "fixture-offline-job", "projectId": "fixture-project",
           "provider": "higgsfield", "modelId": "fixture-model", "approvalId": "fixture-approval",
           "requestSha256": "a" * 64, "inputSha256": "b" * 64, "status": "queued", "remoteJobId": None,
           "lastReconciledAt": None, "createdAt": "2026-10-22T00:00:00Z", "updatedAt": "2026-10-22T00:00:00Z"}
    ledger = MediaJobLedger(path)
    ledger.create(job)
    with pytest.raises(ContractError, match="offline media dispatch blocked"):
        ledger.record_transition(job["jobId"], "submitted", online=False, remote_job_id="fixture-remote")
    reopened = MediaJobLedger(path)
    assert reopened.read(job["jobId"])["status"] == "queued"
    assert reopened.reconciliation_candidates() == []
    # This is a labelled fixture receipt, not a provider job or paid operation.
    reopened.record_transition(job["jobId"], "submitted", online=True, remote_job_id="fixture-remote")
    restarted = MediaJobLedger(path)
    candidates = restarted.reconciliation_candidates()
    assert len(candidates) == 1 and candidates[0]["remoteJobId"] == "fixture-remote"


def test_pregraph_requires_attempt_cross_reference_retry_bound_and_store_receipt(tmp_path):
    store = ProjectStore(tmp_path)
    store.grant_lease("lease-1", "fixture-run", 0)
    import_result = store.import_graph(graph_request(writer={"kind": "coordinator", "runId": "fixture-run", "attemptId": "coord-1", "leaseId": "lease-1"}))
    run = {
        "contractVersion": "local-mcp/v1", "runId": "fixture-run", "projectId": "fixture-project",
        "sourceRevision": 0, "status": "satisfied", "createdAt": "2026-10-22T00:00:00Z", "updatedAt": "2026-10-22T00:00:00Z",
        "timepoints": [{"timepointId": "tp-1", "status": "succeeded", "successfulAttemptId": "a-1", "outputSha256": "d" * 64}],
        "attempts": [{"attemptId": "a-1", "timepointId": "tp-1", "provider": "codex", "modelId": "fixture-model", "effort": "medium", "status": "succeeded", "attemptNumber": 1, "startedAt": "2026-10-22T00:00:00Z", "outputSha256": "d" * 64, "finishedAt": "2026-10-22T00:00:00Z"}],
        "coordinatorImport": {"idempotencyKey": "import-0001", "requestSha256": import_result["requestSha256"], "expectedRevision": 0, "status": "committed", "resultRevision": import_result["revision"]},
    }
    validate_pregraph(run, store)
    with pytest.raises(ContractError, match="store-verified"):
        validate_pregraph({**run, "coordinatorImport": {**run["coordinatorImport"], "resultRevision": 999999}}, store)
    with pytest.raises(ContractError, match="store-verified"):
        validate_pregraph(run)
    with pytest.raises(ContractError, match="bound to a successful attempt"):
        validate_pregraph({**run, "timepoints": [{**run["timepoints"][0], "successfulAttemptId": "wrong"}]}, store)
    with pytest.raises(ContractError, match="pregraph-run.json invalid"):
        validate_pregraph({**run, "coordinatorImport": {"idempotencyKey": "import-0001", "requestSha256": "f" * 64, "expectedRevision": 0, "resultRevision": None, "status": "unknown"}}, store)
    excessive = {**run, "attempts": [{"attemptId": f"a{i}", "timepointId": "tp-1", "provider": "codex", "modelId": "fixture-model", "effort": "medium", "status": "failed", "attemptNumber": (i % 4) + 1, "startedAt": "2026-10-22T00:00:00Z"} for i in range(5)]}
    with pytest.raises(ContractError, match="retry limit"):
        validate_pregraph(excessive, store)


def test_project_root_and_loopback_auth_boundaries(tmp_path):
    assert "graph" in str(__import__("contracts.local_mcp_runtime", fromlist=["confined"]).confined(tmp_path, "graph"))
    with pytest.raises(ContractError, match="escapes"):
        __import__("contracts.local_mcp_runtime", fromlist=["confined"]).confined(tmp_path, "../outside")
    authorize_local("127.0.0.1", "localhost:4312", "fixture-token", "fixture-token")
    authorize_local("::1", "[::1]:4312", "fixture-token", "fixture-token")
    for args in [("192.0.2.4", "localhost", "t", "t"), ("127.0.0.1", "example.com", "t", "t"), ("127.0.0.1", "localhost", "wrong", "t")]:
        with pytest.raises(ContractError):
            authorize_local(*args)


def test_real_loopback_http_transport_enforces_host_and_bearer_auth():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            supplied_host = self.headers.get("Host", "")
            authorization = self.headers.get("Authorization", "")
            supplied_token = authorization.removeprefix("Bearer ")
            try:
                authorize_local(self.client_address[0], supplied_host, supplied_token, expected_token)
            except ContractError:
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_args):
            return

    expected_token = new_local_token()
    assert len(expected_token) >= 40
    server = HTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        host, port = server.server_address
        assert host == "127.0.0.1"

        def get(path="/health", *, auth=f"Bearer {expected_token}", host_header=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            headers = {"Authorization": auth}
            if host_header is not None:
                headers["Host"] = host_header
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            status = response.status
            response.read()
            conn.close()
            return status

        assert get() == 200
        assert get(auth="") == 403
        assert get(auth="Bearer wrong") == 403
        assert get(host_header="example.com") == 403
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)
