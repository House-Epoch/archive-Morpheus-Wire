"""Minimal executable R0 contract enforcement for the local MCP boundary.

Project JSON is authoritative; SQLite is a rebuildable index. No provider calls
or network listeners are started by this module.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


class ContractError(ValueError):
    pass


def digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _need(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def validate_contract(document: dict, schema_name: str) -> None:
    schema_path = Path(__file__).parent / "local-mcp" / "v1" / "schemas" / schema_name
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(document), key=lambda e: list(e.absolute_path))
    if errors:
        issue = errors[0]
        where = "/".join(str(part) for part in issue.absolute_path)
        raise ContractError(f"{schema_name} invalid at {where or '$'}: {issue.message}")


def confined(root: Path, relative: str) -> Path:
    base = root.resolve(strict=True)
    target = (base / relative).resolve()
    _need(target == base or base in target.parents, "path escapes project root")
    return target


def authorize_local(peer: str, host: str, supplied: str, expected: str) -> None:
    _need(peer in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}, "non-loopback peer")
    authority = host.strip().lower()
    hostname = authority[1:authority.index("]")] if authority.startswith("[") and "]" in authority else (authority.rsplit(":", 1)[0] if authority.count(":") == 1 else authority)
    _need(hostname in {"localhost", "127.0.0.1", "::1"}, "non-loopback host")
    _need(bool(expected) and hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")), "local MCP authentication failed")


def new_local_token() -> str:
    """Create an unlogged per-process bearer token for a local listener."""
    return secrets.token_urlsafe(32)


class ProjectStore:
    """Atomic file-first graph plus a SQLite index recoverable from canonical JSON."""
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.graph_path = confined(self.root, "graph/project_graph.json")
        self.graph_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = confined(self.root, "index.sqlite3")
        self._connect().close()
        with closing(sqlite3.connect(self.db_path, timeout=10, isolation_level="IMMEDIATE")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not self.graph_path.exists():
                self._write({"revision": 0, "nodes": [], "edges": [], "imports": {}, "leases": {}, "projectId": None})
        self.recover_index()

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=5)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS graph_index (revision INTEGER NOT NULL, node_count INTEGER NOT NULL, edge_count INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS project_lease (slot INTEGER PRIMARY KEY CHECK (slot = 1), lease_id TEXT UNIQUE NOT NULL, run_id TEXT NOT NULL, source_revision INTEGER NOT NULL)")
        return db

    def _write(self, doc: dict) -> None:
        self.graph_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".graph-", suffix=".tmp", dir=self.graph_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
                json.dump(doc, out, sort_keys=True, separators=(",", ":"))
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp_name, self.graph_path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    def read(self) -> dict:
        return json.loads(self.graph_path.read_text(encoding="utf-8"))

    def recover_index(self) -> None:
        doc = self.read()
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM graph_index")
            db.execute("INSERT INTO graph_index VALUES (?, ?, ?)", (doc["revision"], len(doc["nodes"]), len(doc["edges"])))

    def import_graph(self, request: dict) -> dict:
        validate_contract(request, "graph-import.json")
        _need(request.get("contractVersion") == "local-mcp/v1", "contract version mismatch")
        key = request.get("idempotencyKey", "")
        _need(8 <= len(key) <= 128, "invalid idempotency key")
        _need(isinstance(request.get("nodes"), list) and isinstance(request.get("edges"), list), "nodes and edges required")
        writer = request.get("writer", {})
        _need(writer.get("kind") == "coordinator", "only coordinator may import")
        request_hash = digest(request)
        # SQLite's immediate writer lock spans read/validate/file commit/index update.
        # The project JSON remains authoritative if a crash interrupts the transaction.
        with closing(sqlite3.connect(self.db_path, timeout=10, isolation_level="IMMEDIATE")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            doc = self.read()
            claim = db.execute("SELECT lease_id,run_id,source_revision FROM project_lease WHERE slot=1").fetchone()
            prior = doc["imports"].get(key)
            if prior:
                _need(prior["requestSha256"] == request_hash, "idempotency key reused with different payload")
                if claim and claim[0] == writer.get("leaseId") and claim[1] == writer.get("runId"):
                    db.execute("DELETE FROM project_lease WHERE slot=1 AND lease_id=?", (claim[0],))
                return {"revision": prior["resultRevision"], "requestSha256": prior["requestSha256"], "replayed": True}
            _need(request.get("expectedRevision") == doc["revision"], "stale graph revision")
            project_id = request.get("projectId")
            _need(doc.get("projectId") in (None, project_id), "project ID does not match this store")
            _need(isinstance(request.get("sourceRevision"), int) and request["sourceRevision"] >= 0, "invalid source revision")
            lease_id = writer.get("leaseId")
            lease = ({"runId": claim[1], "sourceRevision": claim[2]} if claim and claim[0] == lease_id else None)
            _need(lease is not None and lease["runId"] == writer.get("runId") and lease["sourceRevision"] == request["sourceRevision"], "missing or mismatched single-writer lease")
            node_ids = {n.get("id") for n in doc["nodes"]}
            incoming = [n.get("id") for n in request["nodes"]]
            _need(None not in incoming and len(incoming) == len(set(incoming)), "duplicate or missing node id")
            _need(not (node_ids & set(incoming)), "node already exists")
            all_ids = node_ids | set(incoming)
            _need(all(e.get("from") in all_ids and e.get("to") in all_ids for e in request["edges"]), "edge references unknown node")
            doc["projectId"] = project_id
            doc["nodes"].extend(request["nodes"])
            doc["edges"].extend(request["edges"])
            doc["revision"] += 1
            doc["imports"][key] = {"requestSha256": request_hash, "resultRevision": doc["revision"], "projectId": project_id, "runId": writer["runId"], "sourceRevision": request["sourceRevision"], "expectedRevision": request["expectedRevision"]}
            self._write(doc)
            db.execute("DELETE FROM graph_index")
            db.execute("INSERT INTO graph_index VALUES (?, ?, ?)", (doc["revision"], len(doc["nodes"]), len(doc["edges"])))
            db.execute("DELETE FROM project_lease WHERE slot=1 AND lease_id=?", (lease_id,))
            return {"revision": doc["revision"], "requestSha256": request_hash, "replayed": False}

    def replace_node(self, request: dict, node_id: str, replacement: dict) -> dict:
        """Revision and lease guarded atomic single-node replacement."""
        validate_contract(request, "graph-import.json")
        _need(request.get("contractVersion") == "local-mcp/v1", "contract version mismatch")
        key = request["idempotencyKey"]
        _need(8 <= len(key) <= 128, "invalid idempotency key")
        writer = request["writer"]
        _need(writer.get("kind") == "coordinator", "only coordinator may replace")
        request_hash = digest({**request, "replaceNodeId": node_id})
        with closing(sqlite3.connect(self.db_path, timeout=10, isolation_level="IMMEDIATE")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            doc = self.read()
            _need(request["expectedRevision"] == doc["revision"], "stale graph revision")
            _need(request["sourceRevision"] == doc["revision"], "source revision mismatch")
            _need(doc.get("projectId") in (None, request["projectId"]), "project ID does not match this store")
            claim = db.execute("SELECT lease_id,run_id,source_revision FROM project_lease WHERE slot=1").fetchone()
            _need(claim is not None and claim == (writer["leaseId"], writer["runId"], request["sourceRevision"]), "missing or mismatched single-writer lease")
            prior = doc["imports"].get(key)
            if prior:
                _need(prior["requestSha256"] == request_hash, "idempotency key reused with different payload")
                return {"revision": prior["resultRevision"], "requestSha256": request_hash, "replayed": True}
            found = False
            for index, node in enumerate(doc["nodes"]):
                if node["id"] == node_id:
                    _need(replacement["id"] == node_id, "replacement identity cannot change")
                    doc["nodes"][index] = replacement
                    found = True
                    break
            _need(found, "replacement target does not exist")
            doc["revision"] += 1
            doc["imports"][key] = {"requestSha256": request_hash, "resultRevision": doc["revision"], "projectId": request["projectId"], "runId": writer["runId"], "sourceRevision": request["sourceRevision"], "expectedRevision": request["expectedRevision"]}
            self._write(doc)
            db.execute("DELETE FROM graph_index")
            db.execute("INSERT INTO graph_index VALUES (?, ?, ?)", (doc["revision"], len(doc["nodes"]), len(doc["edges"])))
            db.execute("DELETE FROM project_lease WHERE slot=1 AND lease_id=?", (writer["leaseId"],))
            return {"revision": doc["revision"], "requestSha256": request_hash, "replayed": False}

    def commit_batch(self, request: dict, replace_ids: list[str]) -> dict:
        """Atomically apply a validated form batch and its workflow receipt.

        Existing identities must be explicitly named for replacement. This is
        separate from bulk import, whose no-overwrite contract stays unchanged.
        """
        validate_contract(request, "graph-import.json")
        writer, key = request["writer"], request["idempotencyKey"]
        request_hash = digest({**request, "replaceIds": sorted(replace_ids)})
        with closing(sqlite3.connect(self.db_path, timeout=10, isolation_level="IMMEDIATE")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            doc = self.read()
            prior = doc["imports"].get(key)
            if prior:
                _need(prior["requestSha256"] == request_hash, "idempotency key reused with different payload")
                return {"revision": prior["resultRevision"], "replayed": True}
            _need(request["expectedRevision"] == doc["revision"], "stale graph revision")
            _need(request["sourceRevision"] == doc["revision"], "source revision mismatch")
            _need(doc["projectId"] in (None, request["projectId"]), "project ID does not match this store")
            claim = db.execute("SELECT lease_id,run_id,source_revision FROM project_lease WHERE slot=1").fetchone()
            _need(claim == (writer["leaseId"], writer["runId"], request["sourceRevision"]), "missing or mismatched single-writer lease")
            existing = {node["id"]: node for node in doc["nodes"]}
            incoming = {node["id"]: node for node in request["nodes"]}
            replacements = set(replace_ids)
            _need(len(incoming) == len(request["nodes"]), "duplicate node id")
            _need(replacements <= existing.keys() and replacements <= incoming.keys(), "replacement target does not exist")
            _need(existing.keys() & incoming.keys() == replacements, "node already exists")
            combined = {**existing, **incoming}
            _need(all(edge["from"] in combined and edge["to"] in combined for edge in request["edges"]), "edge references unknown node")
            doc["nodes"] = list(combined.values())
            # A replaced node's parent set is authoritative, not append-only.
            parent_updates = {key for key in replacements if "born_from" in incoming[key].get("fields", {})}
            doc["edges"] = [edge for edge in doc["edges"] if not (edge["relation"] == "born_from" and edge["to"] in parent_updates)]
            doc["edges"].extend(edge for edge in request["edges"] if edge not in doc["edges"])
            doc["projectId"] = request["projectId"]
            doc["revision"] += 1
            doc["imports"][key] = {"requestSha256": request_hash, "resultRevision": doc["revision"], "projectId": request["projectId"], "runId": writer["runId"], "sourceRevision": request["sourceRevision"], "expectedRevision": request["expectedRevision"]}
            self._write(doc)
            db.execute("DELETE FROM graph_index")
            db.execute("INSERT INTO graph_index VALUES (?, ?, ?)", (doc["revision"], len(doc["nodes"]), len(doc["edges"])))
            db.execute("DELETE FROM project_lease WHERE slot=1 AND lease_id=?", (writer["leaseId"],))
            return {"revision": doc["revision"], "replayed": False}

    def grant_lease(self, lease_id: str, run_id: str, source_revision: int) -> None:
        try:
            with closing(sqlite3.connect(self.db_path, timeout=5, isolation_level="IMMEDIATE")) as db, db:
                db.execute("BEGIN IMMEDIATE")
                doc = self.read()
                _need(source_revision == doc["revision"], "cannot lease stale source revision")
                current = db.execute("SELECT lease_id,run_id,source_revision FROM project_lease WHERE slot=1").fetchone()
                if current:
                    _need(current == (lease_id, run_id, source_revision), "single-writer lease already held")
                    return
                db.execute("INSERT INTO project_lease VALUES (1, ?, ?, ?)", (lease_id, run_id, source_revision))
        except sqlite3.IntegrityError as exc:
            raise ContractError("single-writer lease already held") from exc

    def release_lease(self, lease_id: str) -> None:
        """Release only the named coordinator lease after its owner has stopped."""
        with closing(sqlite3.connect(self.db_path, timeout=5, isolation_level="IMMEDIATE")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT lease_id FROM project_lease WHERE slot=1").fetchone()
            _need(current is not None and current[0] == lease_id, "lease owner mismatch")
            db.execute("DELETE FROM project_lease WHERE slot=1 AND lease_id=?", (lease_id,))


def consume_approval(approval: dict, request: dict, used_ids: set[str], now: datetime | None = None) -> str:
    validate_contract(approval, "approval.json")
    now = now or datetime.now(timezone.utc)
    _need(approval.get("contractVersion") == "local-mcp/v1" and approval.get("singleUse") is True, "invalid approval contract")
    _need(approval.get("approvalId") not in used_ids, "approval already consumed")
    _need(approval.get("projectId") == request.get("projectId") and approval.get("operationId") == request.get("operationId"), "approval scope mismatch")
    _need(approval.get("provider") == request.get("provider") and approval.get("modelId") == request.get("modelId"), "approval provider/model mismatch")
    _need(approval.get("requestSha256") == digest(request), "approved payload differs")
    _need(approval.get("inputSha256") == request.get("inputSha256"), "approved input differs")
    expires = datetime.fromisoformat(approval["expiresAt"].replace("Z", "+00:00"))
    _need(expires > now, "approval expired")
    used_ids.add(approval["approvalId"])
    return approval["approvalId"]


class ApprovalLedger:
    """Durable single-use approval consumption using SQLite uniqueness."""
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS approval_uses (approval_id TEXT PRIMARY KEY, payload_sha256 TEXT NOT NULL, consumed_at TEXT NOT NULL)")

    def consume(self, approval: dict, request: dict, now: datetime | None = None) -> str:
        # Validate all bindings first; the DB transaction is the one-use boundary.
        consume_approval(approval, request, set(), now)
        try:
            with sqlite3.connect(self.path, timeout=5, isolation_level="IMMEDIATE") as db:
                db.execute("INSERT INTO approval_uses VALUES (?, ?, ?)", (approval["approvalId"], approval["requestSha256"], datetime.now(timezone.utc).isoformat()))
        except sqlite3.IntegrityError as exc:
            raise ContractError("approval already consumed") from exc
        return approval["approvalId"]


MEDIA_TRANSITIONS = {
    "pending_approval": {"queued", "cancelled"}, "queued": {"submitted", "cancelled", "failed"},
    "submitted": {"running", "succeeded", "failed", "cancelled", "unknown"},
    "running": {"succeeded", "failed", "cancelled", "unknown"}, "unknown": {"running", "succeeded", "failed", "cancelled", "dead_letter"},
    "succeeded": set(), "failed": set(), "cancelled": set(), "dead_letter": set(),
}


def transition_media(job: dict, status: str, *, remote_job_id: str | None = None, artifact: dict | None = None) -> dict:
    validate_contract(job, "media-job.json")
    old = job["status"]
    _need(status in MEDIA_TRANSITIONS.get(old, set()), f"illegal media transition {old}->{status}")
    _need(not (job.get("remoteJobId") and remote_job_id and job["remoteJobId"] != remote_job_id), "remote job identity cannot change")
    if status in {"submitted", "running", "succeeded", "failed"}:
        _need(remote_job_id or job.get("remoteJobId"), "reconciled provider state requires remote job id")
    if status == "cancelled" and (remote_job_id or job.get("remoteJobId")):
        _need(remote_job_id or job.get("remoteJobId"), "submitted cancellation requires remote job id")
    if status == "succeeded":
        _need(artifact is not None, "success requires checked artifact")
        root = artifact.get("_projectRoot")
        artifact = {k: v for k, v in artifact.items() if k != "_projectRoot"}
        _need(root is not None, "success requires project-root artifact verification")
        artifact_path = confined(Path(root), artifact["relativePath"])
        _need(artifact_path.is_file(), "artifact file is missing")
        payload = artifact_path.read_bytes()
        _need(hashlib.sha256(payload).hexdigest() == artifact.get("sha256") and len(payload) == artifact.get("byteLength"), "artifact checksum/length mismatch")
    reconciled = bool(remote_job_id or job.get("remoteJobId"))
    job = {**job, "status": status, "updatedAt": datetime.now(timezone.utc).isoformat(), "lastReconciledAt": datetime.now(timezone.utc).isoformat() if reconciled else None}
    if remote_job_id is not None: job["remoteJobId"] = remote_job_id
    if artifact is not None: job["artifact"] = artifact
    validate_contract(job, "media-job.json")
    return job


class MediaJobLedger:
    """Durable local job-state ledger; it never dispatches provider requests."""
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS media_jobs (job_id TEXT PRIMARY KEY, document TEXT NOT NULL)")

    def create(self, job: dict) -> None:
        validate_contract(job, "media-job.json")
        with sqlite3.connect(self.path, timeout=5, isolation_level="IMMEDIATE") as db:
            try:
                db.execute("INSERT INTO media_jobs VALUES (?, ?)", (job["jobId"], json.dumps(job, sort_keys=True)))
            except sqlite3.IntegrityError as exc:
                raise ContractError("media job already exists") from exc

    def read(self, job_id: str) -> dict:
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT document FROM media_jobs WHERE job_id=?", (job_id,)).fetchone()
        _need(row is not None, "media job not found")
        return json.loads(row[0])

    def record_transition(self, job_id: str, status: str, *, online: bool, remote_job_id: str | None = None, artifact: dict | None = None) -> dict:
        current = self.read(job_id)
        _need(not (status == "submitted" and not online), "offline media dispatch blocked")
        updated = transition_media(current, status, remote_job_id=remote_job_id, artifact=artifact)
        with sqlite3.connect(self.path, timeout=5, isolation_level="IMMEDIATE") as db:
            changed = db.execute("UPDATE media_jobs SET document=? WHERE job_id=? AND document=?",
                                 (json.dumps(updated, sort_keys=True), job_id, json.dumps(current, sort_keys=True))).rowcount
            _need(changed == 1, "concurrent media job update")
        return updated

    def reconciliation_candidates(self) -> list[dict]:
        with sqlite3.connect(self.path) as db:
            rows = db.execute("SELECT document FROM media_jobs ORDER BY job_id").fetchall()
        jobs = [json.loads(row[0]) for row in rows]
        return [job for job in jobs if job["status"] in {"submitted", "running", "unknown"} and job.get("remoteJobId")]


def validate_pregraph(run: dict, store: ProjectStore | None = None) -> None:
    validate_contract(run, "pregraph-run.json")
    _need(run.get("contractVersion") == "local-mcp/v1", "contract version mismatch")
    timepoints = run.get("timepoints", [])
    attempts = run.get("attempts", [])
    tids = [t.get("timepointId") for t in timepoints]
    _need(len(tids) > 0 and len(tids) == len(set(tids)), "timepoints must be nonempty and unique")
    by_id = {a.get("attemptId"): a for a in attempts}
    _need(len(by_id) == len(attempts) and all(a.get("timepointId") in tids for a in attempts), "attempt ID duplicate or unknown timepoint")
    for tp in timepoints:
        _need(sum(a["timepointId"] == tp["timepointId"] for a in attempts) <= 4, "PREGRAPH retry limit exceeded")
        successes = [a for a in attempts if a["timepointId"] == tp["timepointId"] and a["status"] == "succeeded"]
        if tp.get("status") == "succeeded":
            chosen = by_id.get(tp.get("successfulAttemptId"))
            _need(chosen in successes and chosen.get("outputSha256") == tp.get("outputSha256") and chosen.get("finishedAt"), "successful timepoint is not bound to a successful attempt")
    if run.get("status") == "satisfied":
        imported = run.get("coordinatorImport") or {}
        _need(all(t.get("status") == "succeeded" for t in timepoints), "satisfied run has unfinished timepoint")
        _need(imported.get("status") == "committed" and imported.get("resultRevision") is not None, "satisfied run lacks committed coordinator import")
        _need(store is not None, "satisfied run requires a store-verified coordinator import receipt")
        receipt = store.read()["imports"].get(imported.get("idempotencyKey"))
        _need(receipt is not None and receipt["requestSha256"] == imported.get("requestSha256"), "coordinator import receipt is missing or mismatched")
        _need(receipt["resultRevision"] == imported["resultRevision"] and receipt["expectedRevision"] == imported["expectedRevision"], "coordinator import revision is not store-verified")
        _need(receipt["projectId"] == run["projectId"] and receipt["runId"] == run["runId"] and receipt["sourceRevision"] == run["sourceRevision"], "coordinator import receipt is bound to another project/run/source")

