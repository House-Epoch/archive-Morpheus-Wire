"""Local-first shadow workflow ledger for pipeline execution.

The ledger is deliberately *not* a scheduler.  In ``shadow`` mode the existing
pipeline job row remains the only claim/lease authority; this module records
what that authoritative execution did.  A per-project SQLite database keeps
the live, queryable history while :mod:`observability.workflow_report` exports
portable JSON and Markdown snapshots for the Studio and incident bundles.

Ordinary shadow recording remains fail-open through the ``safe_*`` methods.
The fenced transaction adapter intentionally uses the lower-level lease/commit
methods as a Stage-2 success boundary; a missing authoritative commit must fail
that stage instead of being mistaken for observability-only success.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import re
import socket
import sqlite3
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from pipeline.contracts.models import StageDefinition
from pipeline.contracts.registry import STAGES_BY_PHASE
from pipeline.kernel.workflow_flags import workflow_ledger_mode

LOGGER = logging.getLogger("morpheuswire.workflow-ledger")

LEDGER_SCHEMA_VERSION = 4
LEDGER_REL_PATH = Path("observability/workflow_ledger.sqlite3")
REPORT_JSON_REL_PATH = Path("observability/workflow_report.json")
REPORT_MD_REL_PATH = Path("observability/workflow_report.md")
MAX_APPROVAL_IDEMPOTENCY_KEY_CHARS = 200

_APPROVAL_STAGE_BY_GATE = {
    "skeleton": 1,
    "entity": 3,
    "references": 4,
    # Script and timeline both approve stage-5 output at different
    # granularity: script approves the authored beats, timeline the composed
    # frame selections (mirrors the Story Atom status ladder's active phase).
    "script": 5,
    "timeline": 5,
    "video": 6,
}
_PRIOR_APPROVAL_GATES = {
    "skeleton": (),
    "entity": ("skeleton",),
    "references": ("skeleton", "entity"),
    "script": ("skeleton", "entity", "references"),
    "timeline": ("skeleton", "entity", "references", "script"),
    "video": ("skeleton", "entity", "references", "script", "timeline"),
}


STAGE_DEFINITIONS: dict[int, StageDefinition] = dict(STAGES_BY_PHASE)


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workflow_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    job_id TEXT,
    graph_revision TEXT,
    graph_content_hash TEXT,
    configured_mode TEXT NOT NULL,
    effective_mode TEXT NOT NULL,
    claim_authority TEXT NOT NULL DEFAULT 'jobs',
    status TEXT NOT NULL,
    dry_run INTEGER NOT NULL DEFAULT 0,
    start_phase INTEGER,
    end_phase INTEGER,
    only_phase INTEGER,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_seconds REAL,
    error_type TEXT,
    error_message TEXT,
    host_json TEXT NOT NULL DEFAULT '{}',
    config_json TEXT NOT NULL DEFAULT '{}',
    metadata_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_pipeline_runs_project_started
    ON pipeline_runs(project_id, started_at DESC);

CREATE TABLE IF NOT EXISTS stage_runs (
    stage_run_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
    stage_key TEXT NOT NULL,
    phase_number INTEGER NOT NULL,
    label TEXT NOT NULL,
    status TEXT NOT NULL,
    input_hash TEXT,
    input_artifact_count INTEGER NOT NULL DEFAULT 0,
    output_artifact_count INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_seconds REAL,
    skip_reason TEXT,
    error_type TEXT,
    error_message TEXT,
    issues_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(run_id, stage_key)
);
CREATE INDEX IF NOT EXISTS idx_stage_runs_run_phase
    ON stage_runs(run_id, phase_number);

CREATE TABLE IF NOT EXISTS work_items (
    work_item_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
    stage_run_id TEXT NOT NULL REFERENCES stage_runs(stage_run_id) ON DELETE CASCADE,
    stage_key TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    result_artifact_ids_json TEXT NOT NULL DEFAULT '[]',
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(run_id, stage_key, entity_key, input_hash)
);
CREATE INDEX IF NOT EXISTS idx_work_items_run_stage
    ON work_items(run_id, stage_key, status);

CREATE TABLE IF NOT EXISTS work_attempts (
    attempt_id TEXT PRIMARY KEY,
    work_item_id TEXT NOT NULL REFERENCES work_items(work_item_id) ON DELETE CASCADE,
    attempt_no INTEGER NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_seconds REAL,
    error_code TEXT,
    error_type TEXT,
    error_message TEXT,
    provider_request_id TEXT,
    diagnostics_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(work_item_id, attempt_no)
);

CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
    stage_run_id TEXT REFERENCES stage_runs(stage_run_id) ON DELETE SET NULL,
    work_item_id TEXT REFERENCES work_items(work_item_id) ON DELETE SET NULL,
    stage_key TEXT NOT NULL,
    role TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    artifact_kind TEXT NOT NULL,
    content_sha256 TEXT,
    hash_state TEXT NOT NULL DEFAULT 'full',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    modified_at TEXT,
    exists_now INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(run_id, stage_key, role, rel_path)
);
CREATE INDEX IF NOT EXISTS idx_artifacts_run_stage
    ON artifacts(run_id, stage_key, role);
CREATE INDEX IF NOT EXISTS idx_artifacts_rel_path
    ON artifacts(rel_path);

CREATE TABLE IF NOT EXISTS artifact_edges (
    edge_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
    parent_artifact_id TEXT NOT NULL REFERENCES artifacts(artifact_id) ON DELETE CASCADE,
    child_artifact_id TEXT NOT NULL REFERENCES artifacts(artifact_id) ON DELETE CASCADE,
    edge_role TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(run_id, parent_artifact_id, child_artifact_id, edge_role)
);

CREATE TABLE IF NOT EXISTS workflow_events (
    event_id TEXT PRIMARY KEY,
    run_id TEXT,
    stage_run_id TEXT,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    event_type TEXT NOT NULL,
    message TEXT,
    details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_workflow_events_run_timestamp
    ON workflow_events(run_id, timestamp DESC);

CREATE TABLE IF NOT EXISTS anomalies (
    anomaly_id TEXT PRIMARY KEY,
    run_id TEXT,
    stage_run_id TEXT,
    detected_at TEXT NOT NULL,
    severity TEXT NOT NULL,
    code TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(run_id, stage_run_id, code, message)
);
CREATE INDEX IF NOT EXISTS idx_anomalies_run_severity
    ON anomalies(run_id, severity, detected_at DESC);

CREATE TABLE IF NOT EXISTS stage_leases (
    run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
    stage_key TEXT NOT NULL,
    fence_version INTEGER NOT NULL,
    lease_token TEXT NOT NULL,
    owner TEXT NOT NULL,
    status TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    PRIMARY KEY(run_id, stage_key)
);

CREATE TABLE IF NOT EXISTS stage_commits (
    commit_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
    stage_run_id TEXT NOT NULL REFERENCES stage_runs(stage_run_id) ON DELETE CASCADE,
    stage_key TEXT NOT NULL,
    fence_version INTEGER NOT NULL,
    input_hash TEXT NOT NULL,
    contract_hash TEXT NOT NULL,
    manifest_path TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    manifest_json TEXT NOT NULL,
    committed_at TEXT NOT NULL,
    UNIQUE(run_id, stage_key, fence_version)
);
CREATE INDEX IF NOT EXISTS idx_stage_commits_run_stage
    ON stage_commits(run_id, stage_key, committed_at DESC);

CREATE TABLE IF NOT EXISTS outbox_events (
    outbox_event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
    stage_run_id TEXT REFERENCES stage_runs(stage_run_id) ON DELETE SET NULL,
    stage_key TEXT,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    published_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_outbox_events_unpublished
    ON outbox_events(created_at) WHERE published_at IS NULL;

CREATE TABLE IF NOT EXISTS graph_revisions (
    revision_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    run_id TEXT REFERENCES pipeline_runs(run_id) ON DELETE SET NULL,
    revision_number INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    graph_rel_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(project_id, revision_number),
    UNIQUE(project_id, content_hash)
);
CREATE INDEX IF NOT EXISTS idx_graph_revisions_project_created
    ON graph_revisions(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS approval_events (
    approval_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
    gate TEXT NOT NULL,
    decision TEXT NOT NULL,
    graph_content_hash TEXT,
    feedback TEXT,
    actor_id TEXT,
    idempotency_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(project_id, run_id, gate, idempotency_key)
);
CREATE INDEX IF NOT EXISTS idx_approval_events_run_created
    ON approval_events(run_id, created_at DESC);

CREATE TABLE IF NOT EXISTS timeline_selections (
    selection_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    run_id TEXT REFERENCES pipeline_runs(run_id) ON DELETE SET NULL,
    beat_id TEXT NOT NULL,
    frame_id TEXT NOT NULL,
    graph_content_hash TEXT,
    selected_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(project_id, beat_id)
);
CREATE INDEX IF NOT EXISTS idx_timeline_selections_run
    ON timeline_selections(run_id, selected_at DESC);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _safe_rel_path(project_dir: Path, path: Path) -> str | None:
    try:
        rel = path.resolve().relative_to(project_dir.resolve()).as_posix()
    except (OSError, ValueError):
        return None
    lowered = rel.lower()
    parts = {part.lower() for part in Path(rel).parts}
    name = path.name.lower()
    if parts.intersection({".cache", "__pycache__", ".git"}):
        return None
    if lowered.startswith("observability/") or lowered.startswith("logs/"):
        return None
    if name.startswith(".env") or name in {"credentials.json", "secrets.json"}:
        return None
    if path.suffix.lower() in {".pem", ".key", ".p12", ".sqlite", ".sqlite3", ".db"}:
        return None
    return rel


def _artifact_kind(rel_path: str) -> str:
    rel = rel_path.lower()
    suffix = Path(rel).suffix.lower()
    if "spatial/constructs/" in rel:
        return "location_construct"
    if "spatial/acts/" in rel and rel.endswith("act_frame.json"):
        return "act_frame"
    if "frames/grounding/" in rel:
        return "frame_grounding"
    if rel.startswith("frames/prompts/"):
        return "frame_prompt"
    if rel.startswith("frames/ref_packs/"):
        return "frame_reference_pack"
    if rel.startswith("frames/composed/"):
        return "frame_image"
    if rel.startswith("locations/"):
        return "location_asset"
    if rel.startswith("cast/"):
        return "cast_asset"
    if rel.startswith("props/"):
        return "prop_asset"
    if rel.startswith("video/clips/"):
        return "video_clip"
    if rel.startswith("video/export/"):
        return "video_export"
    if rel.startswith("video/prompts/"):
        return "video_prompt"
    if rel.startswith("graph/"):
        return "graph"
    if rel.startswith("creative_output/"):
        return "creative_output"
    if rel.startswith("reports/"):
        return "report"
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        return "image"
    if suffix in {".mp4", ".mov", ".webm"}:
        return "video"
    if suffix == ".json":
        return "json"
    return "project_file"


def _hash_file(path: Path, *, max_bytes: int) -> tuple[str | None, str]:
    try:
        size = path.stat().st_size
    except OSError:
        return None, "unavailable"
    if max_bytes > 0 and size > max_bytes:
        return None, "deferred_large_file"
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None, "unavailable"
    return digest.hexdigest(), "full"


def _discover(project_dir: Path, patterns: Sequence[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for pattern in patterns:
        candidates = project_dir.glob(pattern) if any(ch in pattern for ch in "*?[") else [project_dir / pattern]
        for path in candidates:
            if not path.is_file():
                continue
            rel = _safe_rel_path(project_dir, path)
            if rel is not None:
                found[rel] = path
    return [found[key] for key in sorted(found)]


def _graph_identity(project_dir: Path) -> tuple[str, str]:
    """(revision, content hash) of the project's durable Story Atom state.

    ``graph/production_state.json`` is the marker: it is written on every
    render stamp, it is the file the ledger's approval fences are compared
    against, and it exists for every project that can open.
    """
    graph_path = project_dir / "graph" / "production_state.json"
    if not graph_path.is_file():
        return "", ""
    try:
        payload = json.loads(graph_path.read_text(encoding="utf-8"))
    except Exception:
        payload = {}
    digest, _state = _hash_file(graph_path, max_bytes=0)
    revision = str(
        (payload.get("revision") if isinstance(payload, Mapping) else "")
        or (payload.get("graph_revision") if isinstance(payload, Mapping) else "")
        or ""
    )
    # Production state has no semantic content-hash contract. Hash the exact
    # committed file bytes instead of trusting an optional embedded value,
    # which may be stale while still looking like a valid SHA-256 digest.
    return revision, str(digest or "")


def _runtime_config() -> dict[str, Any]:
    """Return an allowlisted, value-safe runtime configuration snapshot."""
    keys = (
        "MORPHEUSWIRE_GRAPH_SCHEMA",
        "MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE",
        "MORPHEUSWIRE_SPATIAL_BACKEND",
        "MORPHEUSWIRE_LOCATION_GRID_MODE",
        "MORPHEUSWIRE_LOCATION_PREVIS",
        "MORPHEUSWIRE_LOCATION_PROMPT_DENSITY",
        "MORPHEUSWIRE_EXECUTION_MODE",
        "MORPHEUSWIRE_SERVICE_ROLE",
        "MORPHEUSWIRE_NATIVE3D_REQUIRED",
        "MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE",
    )
    return {key: os.getenv(key, "") for key in keys if os.getenv(key) is not None}


@dataclass(slots=True)
class StageHandle:
    stage_run_id: str
    work_item_id: str
    attempt_id: str
    attempt_no: int
    stage_key: str
    phase_number: int
    started_monotonic: float
    input_artifact_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StageLease:
    run_id: str
    stage_key: str
    fence_version: int
    lease_token: str
    owner: str
    expires_at: str


class StageLeaseBusyError(RuntimeError):
    """Another non-expired owner holds the stage lease."""


class StageFenceLostError(RuntimeError):
    """The caller's lease token/version is no longer authoritative."""


class LocalWorkflowLedger:
    """SQLite-backed lifecycle and artifact recorder for one project/run."""

    def __init__(
        self,
        project_dir: str | Path,
        *,
        run_id: str,
        project_id: str = "",
        configured_mode: str | None = None,
    ) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.run_id = str(run_id).strip()
        if not self.run_id:
            raise ValueError("LocalWorkflowLedger requires a run_id")
        self.project_id = str(project_id or self.project_dir.name)
        self.configured_mode = str(configured_mode or workflow_ledger_mode())
        # Claim cutover is not implemented in the local recorder.  Even if a
        # stale environment says primary, be explicit that jobs still own it.
        self.effective_mode = "shadow"
        self.claim_authority = "jobs"
        self.db_path = self.project_dir / LEDGER_REL_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.hash_max_bytes = max(
                0,
                int(os.getenv("MORPHEUSWIRE_WORKFLOW_LEDGER_HASH_MAX_BYTES", str(128 * 1024 * 1024))),
            )
        except ValueError:
            self.hash_max_bytes = 128 * 1024 * 1024
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.db_path), timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(_SCHEMA_SQL)
            version_row = connection.execute(
                "SELECT value FROM workflow_meta WHERE key='schema_version'"
            ).fetchone()
            try:
                prior_version = int(version_row["value"]) if version_row else LEDGER_SCHEMA_VERSION
            except (TypeError, ValueError):
                prior_version = 1
            if prior_version < 3:
                # v2 keyed commits by input+contract and overwrote evidence on
                # a later fence. v3 preserves one immutable commit per fenced
                # attempt while artifacts remain the latest-state read model.
                connection.executescript(
                    """
                    DROP INDEX IF EXISTS idx_stage_commits_run_stage;
                    ALTER TABLE stage_commits RENAME TO stage_commits_v2;
                    CREATE TABLE stage_commits (
                        commit_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id) ON DELETE CASCADE,
                        stage_run_id TEXT NOT NULL REFERENCES stage_runs(stage_run_id) ON DELETE CASCADE,
                        stage_key TEXT NOT NULL,
                        fence_version INTEGER NOT NULL,
                        input_hash TEXT NOT NULL,
                        contract_hash TEXT NOT NULL,
                        manifest_path TEXT NOT NULL,
                        manifest_sha256 TEXT NOT NULL,
                        manifest_json TEXT NOT NULL,
                        committed_at TEXT NOT NULL,
                        UNIQUE(run_id, stage_key, fence_version)
                    );
                    INSERT INTO stage_commits(
                        commit_id, run_id, stage_run_id, stage_key, fence_version,
                        input_hash, contract_hash, manifest_path, manifest_sha256,
                        manifest_json, committed_at
                    )
                    SELECT
                        commit_id, run_id, stage_run_id, stage_key, fence_version,
                        input_hash, contract_hash, manifest_path, manifest_sha256,
                        manifest_json, committed_at
                    FROM stage_commits_v2;
                    DROP TABLE stage_commits_v2;
                    CREATE INDEX idx_stage_commits_run_stage
                        ON stage_commits(run_id, stage_key, committed_at DESC);
                    """
                )
            connection.execute(
                "INSERT INTO workflow_meta(key, value) VALUES('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(LEDGER_SCHEMA_VERSION),),
            )

    def start_run(
        self,
        *,
        dry_run: bool = False,
        start_phase: int | None = None,
        end_phase: int | None = None,
        only_phase: int | None = None,
        job_id: str = "",
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        graph_revision, graph_hash = _graph_identity(self.project_dir)
        host = {
            "hostname": socket.gethostname(),
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "processId": os.getpid(),
            "revision": os.getenv("RAILWAY_GIT_COMMIT_SHA") or os.getenv("GIT_COMMIT_SHA") or "",
            "railwayEnvironment": os.getenv("RAILWAY_ENVIRONMENT_NAME") or "",
        }
        now = _utc_now()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO pipeline_runs(
                    run_id, project_id, job_id, graph_revision, graph_content_hash,
                    configured_mode, effective_mode, claim_authority, status,
                    dry_run, start_phase, end_phase, only_phase, started_at,
                    host_json, config_json, metadata_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    project_id=excluded.project_id,
                    job_id=excluded.job_id,
                    graph_revision=excluded.graph_revision,
                    graph_content_hash=excluded.graph_content_hash,
                    configured_mode=excluded.configured_mode,
                    effective_mode=excluded.effective_mode,
                    claim_authority=excluded.claim_authority,
                    status='running',
                    dry_run=excluded.dry_run,
                    start_phase=excluded.start_phase,
                    end_phase=excluded.end_phase,
                    only_phase=excluded.only_phase,
                    started_at=excluded.started_at,
                    finished_at=NULL,
                    duration_seconds=NULL,
                    error_type=NULL,
                    error_message=NULL,
                    host_json=excluded.host_json,
                    config_json=excluded.config_json,
                    metadata_json=excluded.metadata_json
                """,
                (
                    self.run_id,
                    self.project_id,
                    str(job_id or "") or None,
                    graph_revision or None,
                    graph_hash or None,
                    self.configured_mode,
                    self.effective_mode,
                    self.claim_authority,
                    int(bool(dry_run)),
                    start_phase,
                    end_phase,
                    only_phase,
                    now,
                    _json(host),
                    _json(_runtime_config()),
                    _json(dict(metadata or {})),
                ),
            )
        self.record_event("run_started", details={"startPhase": start_phase, "endPhase": end_phase})
        if self.configured_mode == "primary":
            self.record_event(
                "primary_mode_not_cut_over",
                level="WARNING",
                message="Configured primary mode is recording-only; pipeline jobs remain claim authority.",
            )

    def update_run_scope(
        self,
        *,
        start_phase: int | None,
        end_phase: int | None,
        only_phase: int | None,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE pipeline_runs
                SET start_phase=?, end_phase=?, only_phase=?
                WHERE run_id=?
                """,
                (start_phase, end_phase, only_phase, self.run_id),
            )

    def acquire_stage_lease(
        self,
        stage_key: str,
        *,
        owner: str,
        ttl_seconds: int = 120,
    ) -> StageLease:
        """Acquire a monotonically fenced lease under ``BEGIN IMMEDIATE``."""
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        expires_at = (now_dt + timedelta(seconds=max(15, ttl_seconds))).isoformat()
        token = uuid.uuid4().hex
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM stage_leases WHERE run_id=? AND stage_key=?",
                (self.run_id, stage_key),
            ).fetchone()
            prior_fence = int(current["fence_version"] or 0) if current else 0
            if current and str(current["status"]) == "held":
                try:
                    current_expiry = datetime.fromisoformat(str(current["expires_at"]))
                except ValueError:
                    current_expiry = now_dt - timedelta(seconds=1)
                if current_expiry > now_dt:
                    raise StageLeaseBusyError(
                        f"stage lease is held for {stage_key} by {current['owner']}"
                    )
            fence_version = prior_fence + 1
            connection.execute(
                """
                INSERT INTO stage_leases(
                    run_id, stage_key, fence_version, lease_token, owner, status,
                    acquired_at, heartbeat_at, expires_at
                ) VALUES(?, ?, ?, ?, ?, 'held', ?, ?, ?)
                ON CONFLICT(run_id, stage_key) DO UPDATE SET
                    fence_version=excluded.fence_version,
                    lease_token=excluded.lease_token,
                    owner=excluded.owner,
                    status='held',
                    acquired_at=excluded.acquired_at,
                    heartbeat_at=excluded.heartbeat_at,
                    expires_at=excluded.expires_at
                """,
                (
                    self.run_id,
                    stage_key,
                    fence_version,
                    token,
                    str(owner or "unknown")[:200],
                    now,
                    now,
                    expires_at,
                ),
            )
        return StageLease(
            run_id=self.run_id,
            stage_key=stage_key,
            fence_version=fence_version,
            lease_token=token,
            owner=str(owner or "unknown")[:200],
            expires_at=expires_at,
        )

    def assert_stage_lease(self, lease: StageLease) -> None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM stage_leases WHERE run_id=? AND stage_key=?",
                (lease.run_id, lease.stage_key),
            ).fetchone()
        now = datetime.now(timezone.utc)
        if (
            row is None
            or str(row["status"]) != "held"
            or str(row["lease_token"]) != lease.lease_token
            or int(row["fence_version"]) != lease.fence_version
        ):
            raise StageFenceLostError(f"stage fence lost for {lease.stage_key}")
        try:
            expires = datetime.fromisoformat(str(row["expires_at"]))
        except ValueError as exc:
            raise StageFenceLostError(f"stage lease expiry invalid for {lease.stage_key}") from exc
        if expires <= now:
            raise StageFenceLostError(f"stage lease expired for {lease.stage_key}")

    def release_stage_lease(self, lease: StageLease) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE stage_leases SET status='released', heartbeat_at=?
                WHERE run_id=? AND stage_key=? AND lease_token=? AND fence_version=?
                  AND status='held'
                """,
                (
                    _utc_now(),
                    lease.run_id,
                    lease.stage_key,
                    lease.lease_token,
                    lease.fence_version,
                ),
            )
        return cursor.rowcount == 1

    def commit_stage_transaction(
        self,
        handle: StageHandle,
        lease: StageLease,
        *,
        contract_hash: str,
        manifest_path: str,
        manifest_sha256: str,
        manifest: Mapping[str, Any],
        artifacts: Sequence[Mapping[str, Any]],
    ) -> str:
        """Atomically record artifacts, completion, attempt, and outbox.

        Filesystem bytes are immutable in the content-addressed object store
        before this call. This transaction is the authoritative commit point.
        """
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        duration = max(0.0, time.monotonic() - handle.started_monotonic)
        commit_id = "commit_" + _hash_text(
            f"{self.run_id}\0{handle.stage_key}\0{contract_hash}\0{manifest_sha256}"
        )[:32]
        artifact_ids: list[str] = []
        approval_revision = ""
        approval_hash = ""
        if handle.phase_number >= 3:
            approval_revision, approval_hash = _graph_identity(self.project_dir)
        if not approval_hash:
            fingerprints = [
                "\0".join(
                    (str(artifact["logical_path"]), str(artifact["sha256"]))
                )
                for artifact in sorted(
                    artifacts, key=lambda value: str(value["logical_path"])
                )
            ]
            if fingerprints:
                approval_hash = _hash_text("\n".join(fingerprints))
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM stage_leases WHERE run_id=? AND stage_key=?",
                (lease.run_id, lease.stage_key),
            ).fetchone()
            if (
                current is None
                or str(current["status"]) != "held"
                or str(current["lease_token"]) != lease.lease_token
                or int(current["fence_version"]) != lease.fence_version
            ):
                raise StageFenceLostError(f"stage fence lost for {lease.stage_key}")
            try:
                expiry = datetime.fromisoformat(str(current["expires_at"]))
            except ValueError as exc:
                raise StageFenceLostError(f"invalid lease expiry for {lease.stage_key}") from exc
            if expiry <= now_dt:
                raise StageFenceLostError(f"stage lease expired for {lease.stage_key}")

            stage_row = connection.execute(
                "SELECT input_hash FROM stage_runs WHERE stage_run_id=? AND run_id=?",
                (handle.stage_run_id, self.run_id),
            ).fetchone()
            if stage_row is None:
                raise RuntimeError("stage run does not exist for transactional commit")
            input_hash = str(stage_row["input_hash"] or "")
            manifest_json = _json(dict(manifest))
            existing_commit = connection.execute(
                """
                SELECT * FROM stage_commits
                WHERE run_id=? AND stage_key=? AND fence_version=?
                """,
                (self.run_id, handle.stage_key, lease.fence_version),
            ).fetchone()
            if existing_commit is not None:
                if (
                    str(existing_commit["input_hash"]) != input_hash
                    or str(existing_commit["contract_hash"]) != contract_hash
                    or str(existing_commit["manifest_sha256"]) != manifest_sha256
                    or str(existing_commit["manifest_json"]) != manifest_json
                ):
                    raise RuntimeError("stage fence already committed different evidence")
                commit_id = str(existing_commit["commit_id"])
            else:
                connection.execute(
                    """
                    INSERT INTO stage_commits(
                        commit_id, run_id, stage_run_id, stage_key, fence_version,
                        input_hash, contract_hash, manifest_path, manifest_sha256,
                        manifest_json, committed_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        commit_id,
                        self.run_id,
                        handle.stage_run_id,
                        handle.stage_key,
                        lease.fence_version,
                        input_hash,
                        contract_hash,
                        manifest_path,
                        manifest_sha256,
                        manifest_json,
                        now,
                    ),
                )
            for artifact in artifacts:
                rel_path = str(artifact["logical_path"])
                content_sha256 = str(artifact["sha256"])
                artifact_id = "art_" + _hash_text(
                    f"{self.run_id}\0{handle.stage_key}\0output\0{rel_path}"
                )[:32]
                artifact_ids.append(artifact_id)
                connection.execute(
                    """
                    INSERT INTO artifacts(
                        artifact_id, run_id, stage_run_id, work_item_id, stage_key,
                        role, rel_path, artifact_kind, content_sha256, hash_state,
                        size_bytes, modified_at, exists_now, created_at, metadata_json
                    ) VALUES(?, ?, ?, ?, ?, 'output', ?, ?, ?, 'full', ?, ?, 1, ?, ?)
                    ON CONFLICT(run_id, stage_key, role, rel_path) DO UPDATE SET
                        stage_run_id=excluded.stage_run_id,
                        work_item_id=excluded.work_item_id,
                        artifact_kind=excluded.artifact_kind,
                        content_sha256=excluded.content_sha256,
                        hash_state='full',
                        size_bytes=excluded.size_bytes,
                        modified_at=excluded.modified_at,
                        exists_now=1,
                        created_at=excluded.created_at,
                        metadata_json=excluded.metadata_json
                    """,
                    (
                        artifact_id,
                        self.run_id,
                        handle.stage_run_id,
                        handle.work_item_id,
                        handle.stage_key,
                        rel_path,
                        str(artifact.get("kind") or _artifact_kind(rel_path)),
                        content_sha256,
                        int(artifact.get("size_bytes") or 0),
                        now,
                        now,
                        _json(
                            {
                                "objectPath": artifact.get("object_path"),
                                "contractName": artifact.get("contract_name"),
                                "commitId": commit_id,
                            }
                        ),
                    ),
                )
            if approval_hash:
                connection.execute(
                    """
                    UPDATE pipeline_runs
                    SET graph_revision=?, graph_content_hash=?
                    WHERE run_id=? AND project_id=?
                    """,
                    (
                        approval_revision or None,
                        approval_hash,
                        self.run_id,
                        self.project_id,
                    ),
                )
            connection.execute(
                """
                UPDATE stage_runs SET status='completed', output_artifact_count=?,
                    finished_at=?, duration_seconds=?, error_type=NULL,
                    error_message=NULL, issues_json='[]'
                WHERE stage_run_id=?
                """,
                (len(artifact_ids), now, duration, handle.stage_run_id),
            )
            connection.execute(
                """
                UPDATE work_items SET status='succeeded',
                    result_artifact_ids_json=?, error_code=NULL,
                    error_message=NULL, updated_at=?
                WHERE work_item_id=?
                """,
                (_json(artifact_ids), now, handle.work_item_id),
            )
            connection.execute(
                """
                UPDATE work_attempts SET status='succeeded', finished_at=?,
                    duration_seconds=?, error_code=NULL, error_type=NULL,
                    error_message=NULL, diagnostics_json=?
                WHERE attempt_id=? AND work_item_id=?
                """,
                (
                    now,
                    duration,
                    _json({"commitId": commit_id, "fenceVersion": lease.fence_version}),
                    handle.attempt_id,
                    handle.work_item_id,
                ),
            )
            outbox_id = "outbox_" + _hash_text(f"{commit_id}\0stage.committed")[:32]
            connection.execute(
                """
                INSERT OR IGNORE INTO outbox_events(
                    outbox_event_id, run_id, stage_run_id, stage_key,
                    event_type, payload_json, created_at
                ) VALUES(?, ?, ?, ?, 'stage.committed', ?, ?)
                """,
                (
                    outbox_id,
                    self.run_id,
                    handle.stage_run_id,
                    handle.stage_key,
                    _json(
                        {
                            "commitId": commit_id,
                            "contractHash": contract_hash,
                            "fenceVersion": lease.fence_version,
                            "artifactCount": len(artifact_ids),
                        }
                    ),
                    now,
                ),
            )
            connection.execute(
                """
                UPDATE stage_leases SET status='committed', heartbeat_at=?
                WHERE run_id=? AND stage_key=? AND lease_token=? AND fence_version=?
                """,
                (
                    now,
                    lease.run_id,
                    lease.stage_key,
                    lease.lease_token,
                    lease.fence_version,
                ),
            )
        return commit_id

    def _record_artifact(
        self,
        *,
        stage_run_id: str,
        work_item_id: str | None,
        stage_key: str,
        role: str,
        path: Path,
    ) -> str | None:
        rel = _safe_rel_path(self.project_dir, path)
        if rel is None or not path.is_file():
            return None
        try:
            stat = path.stat()
        except OSError:
            return None
        sha256, hash_state = _hash_file(path, max_bytes=self.hash_max_bytes)
        # Identity is stable across an in-place rewrite. Content identity is
        # carried separately by ``content_sha256`` so artifact edges never
        # dangle merely because a retry replaced the bytes at the same path.
        artifact_id = "art_" + _hash_text(
            f"{self.run_id}\0{stage_key}\0{role}\0{rel}"
        )[:32]
        modified_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        now = _utc_now()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO artifacts(
                    artifact_id, run_id, stage_run_id, work_item_id, stage_key,
                    role, rel_path, artifact_kind, content_sha256, hash_state,
                    size_bytes, modified_at, exists_now, created_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(run_id, stage_key, role, rel_path) DO UPDATE SET
                    stage_run_id=excluded.stage_run_id,
                    work_item_id=excluded.work_item_id,
                    artifact_kind=excluded.artifact_kind,
                    content_sha256=excluded.content_sha256,
                    hash_state=excluded.hash_state,
                    size_bytes=excluded.size_bytes,
                    modified_at=excluded.modified_at,
                    exists_now=1,
                    created_at=excluded.created_at
                """,
                (
                    artifact_id,
                    self.run_id,
                    stage_run_id,
                    work_item_id,
                    stage_key,
                    role,
                    rel,
                    _artifact_kind(rel),
                    sha256,
                    hash_state,
                    int(stat.st_size),
                    modified_at,
                    now,
                ),
            )
        return artifact_id

    def begin_stage(
        self,
        phase_number: int,
        *,
        metadata: Mapping[str, Any] | None = None,
    ) -> StageHandle:
        definition = STAGE_DEFINITIONS[int(phase_number)]
        stage_run_id = uuid.uuid4().hex
        now = _utc_now()
        # Insert the stage first so input artifacts can reference it.
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO stage_runs(
                    stage_run_id, run_id, stage_key, phase_number, label,
                    status, started_at, metadata_json
                ) VALUES(?, ?, ?, ?, ?, 'running', ?, ?)
                ON CONFLICT(run_id, stage_key) DO UPDATE SET
                    phase_number=excluded.phase_number,
                    label=excluded.label,
                    status='running',
                    started_at=excluded.started_at,
                    finished_at=NULL,
                    duration_seconds=NULL,
                    skip_reason=NULL,
                    error_type=NULL,
                    error_message=NULL,
                    issues_json='[]',
                    metadata_json=excluded.metadata_json
                """,
                (
                    stage_run_id,
                    self.run_id,
                    definition.key,
                    definition.phase_number,
                    definition.label,
                    now,
                    _json(dict(metadata or {})),
                ),
            )

        # The existing row may have retained a different PK on conflict. Read
        # the authoritative value back before writing child rows.
        with self._connect() as connection:
            row = connection.execute(
                "SELECT stage_run_id FROM stage_runs WHERE run_id=? AND stage_key=?",
                (self.run_id, definition.key),
            ).fetchone()
        stage_run_id = str(row["stage_run_id"] if row else stage_run_id)

        input_ids: list[str] = []
        # Use a temporary work-item id, then create the item with the resulting
        # input hash and update artifact ownership to it.
        provisional_item_id = "pending_" + uuid.uuid4().hex
        for path in _discover(self.project_dir, definition.input_patterns):
            artifact_id = self._record_artifact(
                stage_run_id=stage_run_id,
                work_item_id=None,
                stage_key=definition.key,
                role="input",
                path=path,
            )
            if artifact_id:
                input_ids.append(artifact_id)
        # The old hash used artifact IDs, whose identity is intentionally path
        # stable. Rewriting an input in place therefore reused the same work
        # item and could make a stale success look idempotent. Fingerprint the
        # recorded bytes (or deferred-hash evidence) instead.
        input_fingerprints: list[str] = []
        if input_ids:
            placeholders = ",".join("?" for _ in input_ids)
            with self._connect() as connection:
                rows = connection.execute(
                    f"""
                    SELECT rel_path, content_sha256, hash_state, size_bytes, modified_at
                    FROM artifacts
                    WHERE artifact_id IN ({placeholders})
                    ORDER BY rel_path
                    """,
                    input_ids,
                ).fetchall()
            input_fingerprints = []
            for row in rows:
                hash_state = str(row["hash_state"] or "")
                content_proof = str(row["content_sha256"] or "")
                if not content_proof:
                    content_proof = "\0".join(
                        (
                            hash_state,
                            str(row["size_bytes"] or 0),
                            str(row["modified_at"] or ""),
                        )
                    )
                input_fingerprints.append(
                    "\0".join((str(row["rel_path"] or ""), content_proof))
                )
        input_hash = _hash_text("\n".join(input_fingerprints) or f"{definition.key}:no-input")

        with self._connect() as connection:
            existing = connection.execute(
                """
                SELECT work_item_id, attempt_count FROM work_items
                WHERE run_id=? AND stage_key=? AND entity_key='__stage__' AND input_hash=?
                """,
                (self.run_id, definition.key, input_hash),
            ).fetchone()
            work_item_id = str(existing["work_item_id"]) if existing else provisional_item_id
            prior_attempts = int(existing["attempt_count"] or 0) if existing else 0
            connection.execute(
                """
                INSERT INTO work_items(
                    work_item_id, run_id, stage_run_id, stage_key, entity_key,
                    input_hash, status, attempt_count, created_at, updated_at
                ) VALUES(?, ?, ?, ?, '__stage__', ?, 'running', ?, ?, ?)
                ON CONFLICT(run_id, stage_key, entity_key, input_hash) DO UPDATE SET
                    stage_run_id=excluded.stage_run_id,
                    status='running',
                    attempt_count=work_items.attempt_count + 1,
                    updated_at=excluded.updated_at,
                    error_code=NULL,
                    error_message=NULL
                """,
                (
                    work_item_id,
                    self.run_id,
                    stage_run_id,
                    definition.key,
                    input_hash,
                    prior_attempts + 1,
                    now,
                    now,
                ),
            )
            item = connection.execute(
                """
                SELECT work_item_id, attempt_count FROM work_items
                WHERE run_id=? AND stage_key=? AND entity_key='__stage__' AND input_hash=?
                """,
                (self.run_id, definition.key, input_hash),
            ).fetchone()
            work_item_id = str(item["work_item_id"])
            attempt_no = int(item["attempt_count"] or 1)
            connection.execute(
                "UPDATE artifacts SET work_item_id=? WHERE run_id=? AND stage_key=? AND role='input'",
                (work_item_id, self.run_id, definition.key),
            )
            connection.execute(
                "UPDATE stage_runs SET input_hash=?, input_artifact_count=? WHERE stage_run_id=?",
                (input_hash, len(input_ids), stage_run_id),
            )
            attempt_id = uuid.uuid4().hex
            connection.execute(
                """
                INSERT INTO work_attempts(
                    attempt_id, work_item_id, attempt_no, status, started_at
                ) VALUES(?, ?, ?, 'running', ?)
                ON CONFLICT(work_item_id, attempt_no) DO UPDATE SET
                    attempt_id=excluded.attempt_id,
                    status='running',
                    started_at=excluded.started_at,
                    finished_at=NULL,
                    duration_seconds=NULL,
                    error_code=NULL,
                    error_type=NULL,
                    error_message=NULL,
                    diagnostics_json='{}'
                """,
                (attempt_id, work_item_id, attempt_no, now),
            )
        self.record_event(
            "stage_started",
            stage_run_id=stage_run_id,
            details={"phaseNumber": phase_number, "stageKey": definition.key, "attempt": attempt_no},
        )
        return StageHandle(
            stage_run_id=stage_run_id,
            work_item_id=work_item_id,
            attempt_id=attempt_id,
            attempt_no=attempt_no,
            stage_key=definition.key,
            phase_number=phase_number,
            started_monotonic=time.monotonic(),
            input_artifact_ids=tuple(input_ids),
        )

    def refresh_stage_outputs(self, handle: StageHandle) -> list[str]:
        """Mid-stage checkpoint: record currently present stage outputs.

        Does not finish the stage. Call periodically or after major writes so
        long-running phases (e.g. phase-1 frame expansion) are visible in the
        shadow ledger before stage completion.
        """
        definition = STAGE_DEFINITIONS[handle.phase_number]
        output_ids: list[str] = []
        for path in _discover(self.project_dir, definition.output_patterns):
            artifact_id = self._record_artifact(
                stage_run_id=handle.stage_run_id,
                work_item_id=handle.work_item_id,
                stage_key=handle.stage_key,
                role="output",
                path=path,
            )
            if artifact_id:
                output_ids.append(artifact_id)
        with self._connect() as connection:
            connection.execute(
                "UPDATE stage_runs SET output_artifact_count=? WHERE stage_run_id=?",
                (len(output_ids), handle.stage_run_id),
            )
            connection.execute(
                """
                UPDATE work_items SET result_artifact_ids_json=?, updated_at=?
                WHERE work_item_id=?
                """,
                (_json(output_ids), _utc_now(), handle.work_item_id),
            )
        self.record_event(
            "stage_outputs_checkpoint",
            stage_run_id=handle.stage_run_id,
            details={
                "phaseNumber": handle.phase_number,
                "stageKey": handle.stage_key,
                "outputArtifactCount": len(output_ids),
            },
        )
        return output_ids

    def safe_refresh_stage_outputs(self, handle: StageHandle | None) -> list[str]:
        if handle is None:
            return []
        try:
            return self.refresh_stage_outputs(handle)
        except Exception as exc:  # noqa: BLE001 - observability never breaks the run
            LOGGER.debug("workflow_ledger_refresh_outputs_failed: %s", exc, exc_info=True)
            return []

    def _committed_stage_approval_identity(
        self,
        handle: StageHandle,
    ) -> tuple[str, str]:
        """Return the content identity produced by a committed stage.

        Stages 0-2 can complete before a graph exists (and can rerun while an
        older graph is still on disk), so their approval identity is derived
        from the output artifacts captured for this exact stage run. From
        Stage 3 onward the canonical graph is the approval surface; it is read
        only after stage completion so a graph created or revised during the
        stage replaces the run-start observation.
        """
        if handle.phase_number >= 3:
            graph_revision, graph_hash = _graph_identity(self.project_dir)
            if re.fullmatch(r"[a-f0-9]{64}", graph_hash):
                return graph_revision, graph_hash

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT rel_path, content_sha256, hash_state, size_bytes, modified_at
                FROM artifacts
                WHERE run_id=? AND stage_run_id=? AND role='output' AND exists_now=1
                ORDER BY rel_path
                """,
                (self.run_id, handle.stage_run_id),
            ).fetchall()
        fingerprints: list[str] = []
        for row in rows:
            content_proof = str(row["content_sha256"] or "")
            if not content_proof:
                content_proof = "\0".join(
                    (
                        str(row["hash_state"] or ""),
                        str(row["size_bytes"] or 0),
                        str(row["modified_at"] or ""),
                    )
                )
            fingerprints.append(
                "\0".join((str(row["rel_path"] or ""), content_proof))
            )
        if not fingerprints:
            return "", ""
        return "", _hash_text("\n".join(fingerprints))

    def finish_stage(
        self,
        handle: StageHandle,
        *,
        status: str,
        skip_reason: str = "",
        error: BaseException | None = None,
        issues: Sequence[str] | None = None,
        diagnostics: Mapping[str, Any] | None = None,
    ) -> list[str]:
        definition = STAGE_DEFINITIONS[handle.phase_number]
        normalized = str(status).strip().lower()
        if normalized in {"complete", "completed", "success", "succeeded"}:
            stage_status, item_status, attempt_status = "completed", "succeeded", "succeeded"
        elif normalized == "skipped":
            stage_status, item_status, attempt_status = "skipped", "succeeded", "succeeded"
        elif normalized == "cancelled":
            stage_status, item_status, attempt_status = "cancelled", "cancelled", "cancelled"
        else:
            stage_status, item_status, attempt_status = "failed", "failed", "failed"

        # Stop the execution clock before observer-side hashing/report work so
        # diagnostics never inflate the stage latency metric they analyze.
        duration = max(0.0, time.monotonic() - handle.started_monotonic)
        output_ids: list[str] = []
        for path in _discover(self.project_dir, definition.output_patterns):
            artifact_id = self._record_artifact(
                stage_run_id=handle.stage_run_id,
                work_item_id=handle.work_item_id,
                stage_key=handle.stage_key,
                role="output",
                path=path,
            )
            if artifact_id:
                output_ids.append(artifact_id)

        now = _utc_now()
        error_type = type(error).__name__ if error is not None else None
        error_message = str(error)[:2000] if error is not None else None
        issue_list = [str(item)[:1000] for item in (issues or []) if str(item).strip()]
        approval_revision = ""
        approval_hash = ""
        if stage_status in {"completed", "skipped"}:
            approval_revision, approval_hash = self._committed_stage_approval_identity(handle)
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE stage_runs SET
                    status=?, output_artifact_count=?, finished_at=?, duration_seconds=?,
                    skip_reason=?, error_type=?, error_message=?, issues_json=?
                WHERE stage_run_id=?
                """,
                (
                    stage_status,
                    len(output_ids),
                    now,
                    duration,
                    skip_reason or None,
                    error_type,
                    error_message,
                    _json(issue_list),
                    handle.stage_run_id,
                ),
            )
            if approval_hash:
                connection.execute(
                    """
                    UPDATE pipeline_runs
                    SET graph_revision=?, graph_content_hash=?
                    WHERE run_id=? AND project_id=?
                    """,
                    (
                        approval_revision or None,
                        approval_hash,
                        self.run_id,
                        self.project_id,
                    ),
                )
            connection.execute(
                """
                UPDATE work_items SET
                    status=?, result_artifact_ids_json=?, error_code=?, error_message=?, updated_at=?
                WHERE work_item_id=?
                """,
                (
                    item_status,
                    _json(output_ids),
                    error_type,
                    error_message,
                    now,
                    handle.work_item_id,
                ),
            )
            connection.execute(
                """
                UPDATE work_attempts SET
                    status=?, finished_at=?, duration_seconds=?, error_code=?,
                    error_type=?, error_message=?, diagnostics_json=?
                WHERE work_item_id=? AND attempt_no=?
                """,
                (
                    attempt_status,
                    now,
                    duration,
                    error_type,
                    error_type,
                    error_message,
                    _json(dict(diagnostics or {})),
                    handle.work_item_id,
                    handle.attempt_no,
                ),
            )
            for parent in handle.input_artifact_ids:
                for child in output_ids:
                    edge_id = "edge_" + _hash_text(
                        f"{self.run_id}\0{parent}\0{child}\0declared_input"
                    )[:32]
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO artifact_edges(
                            edge_id, run_id, parent_artifact_id, child_artifact_id,
                            edge_role, created_at
                        ) VALUES(?, ?, ?, ?, 'declared_input', ?)
                        """,
                        (edge_id, self.run_id, parent, child, now),
                    )
        level = "ERROR" if stage_status == "failed" else "INFO"
        self.record_event(
            f"stage_{stage_status}",
            stage_run_id=handle.stage_run_id,
            level=level,
            message=error_message or skip_reason,
            details={
                "phaseNumber": handle.phase_number,
                "stageKey": handle.stage_key,
                "durationSeconds": round(duration, 3),
                "outputArtifactCount": len(output_ids),
                "issues": issue_list,
            },
        )
        return output_ids

    def finish_run(
        self,
        *,
        status: str,
        duration_seconds: float | None = None,
        error: BaseException | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized = str(status).strip().lower()
        if normalized in {"complete", "completed", "success", "succeeded"}:
            run_status = "completed"
        elif normalized in {"noop", "no_op", "skipped"}:
            run_status = "skipped"
        elif normalized == "cancelled":
            run_status = "cancelled"
        else:
            run_status = "failed"
        error_type = type(error).__name__ if error is not None else None
        error_message = str(error)[:2000] if error is not None else None
        now = _utc_now()
        with self._connect() as connection:
            if duration_seconds is None:
                row = connection.execute(
                    "SELECT started_at FROM pipeline_runs WHERE run_id=?", (self.run_id,)
                ).fetchone()
                try:
                    started = datetime.fromisoformat(str(row["started_at"])) if row else None
                    duration_seconds = (datetime.now(timezone.utc) - started).total_seconds() if started else None
                except (TypeError, ValueError):
                    duration_seconds = None
            connection.execute(
                """
                UPDATE pipeline_runs SET
                    status=?, finished_at=?, duration_seconds=?, error_type=?,
                    error_message=?, metadata_json=CASE WHEN ?='{}' THEN metadata_json ELSE ? END
                WHERE run_id=?
                """,
                (
                    run_status,
                    now,
                    duration_seconds,
                    error_type,
                    error_message,
                    _json(dict(metadata or {})),
                    _json(dict(metadata or {})),
                    self.run_id,
                ),
            )
        self.record_event(
            f"run_{run_status}",
            level="ERROR" if run_status == "failed" else "INFO",
            message=error_message,
            details={"durationSeconds": duration_seconds},
        )

    def record_event(
        self,
        event_type: str,
        *,
        stage_run_id: str = "",
        level: str = "INFO",
        message: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO workflow_events(
                    event_id, run_id, stage_run_id, timestamp, level,
                    event_type, message, details_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex,
                    self.run_id,
                    stage_run_id or None,
                    _utc_now(),
                    str(level).upper(),
                    str(event_type),
                    (str(message)[:2000] if message else None),
                    _json(dict(details or {})),
                ),
            )

    def approval_by_idempotency(self, gate: str, idempotency_key: str) -> dict[str, Any] | None:
        normalized_key = str(idempotency_key).strip()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM approval_events
                WHERE project_id=? AND run_id=? AND gate=? AND idempotency_key=?
                """,
                (self.project_id, self.run_id, str(gate), normalized_key),
            ).fetchone()
        return dict(row) if row is not None else None

    def assert_graph_pin(self, graph_content_hash: str = "", *, gate: str = "") -> str:
        with self._connect() as connection:
            run = connection.execute(
                "SELECT graph_content_hash FROM pipeline_runs WHERE run_id=? AND project_id=?",
                (self.run_id, self.project_id),
            ).fetchone()
        if run is None:
            raise KeyError(f"workflow run not found: {self.run_id}")
        pinned_hash = str(run["graph_content_hash"] or "")
        supplied_hash = str(graph_content_hash or "")
        if not re.fullmatch(r"[a-f0-9]{64}", pinned_hash):
            raise ValueError(
                "workflow run does not have an authoritative 64-character graph content hash"
            )
        if not re.fullmatch(r"[a-f0-9]{64}", supplied_hash):
            raise ValueError(
                "graph content hash must be the committed lowercase 64-character SHA-256 pin"
            )
        if supplied_hash != pinned_hash:
            raise ValueError("graph content hash no longer matches the workflow run")
        normalized_gate = str(gate).strip().lower()
        phase_number = _APPROVAL_STAGE_BY_GATE.get(normalized_gate)
        if phase_number is not None and phase_number >= 3:
            _revision, current_graph_hash = _graph_identity(self.project_dir)
            if current_graph_hash != pinned_hash:
                raise ValueError(
                    "graph content hash no longer matches the committed stage output"
                )
        return pinned_hash

    def assert_approval_gate_ready(self, gate: str) -> None:
        """Fail closed unless this run completed the gate's producing stage.

        Transactional approvals are a strict ladder: a caller may not skip
        prior human approvals, and a stage's latest attempt must have reached
        ``completed`` before its output can be approved.
        """
        normalized_gate = str(gate).strip().lower()
        phase_number = _APPROVAL_STAGE_BY_GATE.get(normalized_gate)
        if phase_number is None:
            raise ValueError(f"unknown approval gate: {gate}")
        with self._connect() as connection:
            stage = connection.execute(
                """
                SELECT status FROM stage_runs
                WHERE run_id=? AND phase_number=?
                ORDER BY started_at DESC, rowid DESC LIMIT 1
                """,
                (self.run_id, phase_number),
            ).fetchone()
            decision_rows = connection.execute(
                """
                SELECT gate, decision FROM approval_events
                WHERE project_id=?
                ORDER BY created_at ASC, rowid ASC
                """,
                (self.project_id,),
            ).fetchall()
        if stage is None or str(stage["status"] or "").lower() not in {
            "completed",
            "skipped",
        }:
            raise ValueError(
                f"{normalized_gate} approval is not ready: phase {phase_number} is not completed"
            )
        latest_decisions: dict[str, str] = {}
        for row in decision_rows:
            latest_decisions[str(row["gate"] or "")] = str(row["decision"] or "")
        approved = {
            gate_name
            for gate_name, latest_decision in latest_decisions.items()
            if latest_decision == "approved"
        }
        missing = [
            prior for prior in _PRIOR_APPROVAL_GATES[normalized_gate] if prior not in approved
        ]
        if missing:
            raise ValueError(
                f"{normalized_gate} approval is not ready: prior gate(s) not approved: "
                + ", ".join(missing)
            )

    def record_approval(
        self,
        *,
        gate: str,
        decision: str,
        idempotency_key: str,
        graph_content_hash: str = "",
        feedback: str = "",
        actor_id: str = "",
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_gate = str(gate).strip().lower()
        normalized_decision = str(decision).strip().lower()
        if (
            normalized_gate not in _APPROVAL_STAGE_BY_GATE
            or normalized_decision not in {"approved", "changes_requested", "revoked"}
        ):
            raise ValueError("invalid approval gate or decision")
        normalized_idempotency_key = str(idempotency_key).strip()
        if not normalized_idempotency_key:
            raise ValueError("idempotency_key is required")
        if len(normalized_idempotency_key) > MAX_APPROVAL_IDEMPOTENCY_KEY_CHARS:
            raise ValueError(
                f"idempotency_key must be at most {MAX_APPROVAL_IDEMPOTENCY_KEY_CHARS} characters"
            )
        approval_id = "approval_" + _hash_text(
            f"{self.project_id}\0{self.run_id}\0{normalized_gate}\0{normalized_idempotency_key}"
        )[:32]
        now = _utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            run = connection.execute(
                "SELECT graph_content_hash FROM pipeline_runs WHERE run_id=? AND project_id=?",
                (self.run_id, self.project_id),
            ).fetchone()
            if run is None:
                raise KeyError(f"workflow run not found: {self.run_id}")
            pinned_hash = str(run["graph_content_hash"] or "")
            supplied_hash = str(graph_content_hash or "")
            if supplied_hash and pinned_hash and supplied_hash != pinned_hash:
                raise ValueError("graph content hash no longer matches the workflow run")
            if (
                normalized_decision == "approved"
                and _APPROVAL_STAGE_BY_GATE[normalized_gate] >= 3
            ):
                _revision, current_graph_hash = _graph_identity(self.project_dir)
                if (
                    not re.fullmatch(r"[a-f0-9]{64}", pinned_hash)
                    or current_graph_hash != pinned_hash
                ):
                    raise ValueError(
                        "graph content hash no longer matches the committed stage output"
                    )
            existing = connection.execute(
                """
                SELECT * FROM approval_events
                WHERE project_id=? AND run_id=? AND gate=? AND idempotency_key=?
                """,
                (
                    self.project_id,
                    self.run_id,
                    normalized_gate,
                    normalized_idempotency_key,
                ),
            ).fetchone()
            if existing is not None:
                if (
                    str(existing["decision"]) != normalized_decision
                    or str(existing["graph_content_hash"] or "") != (supplied_hash or pinned_hash)
                    or str(existing["feedback"] or "") != str(feedback or "")
                ):
                    raise ValueError("idempotency key was already used for different approval data")
                return dict(existing)
            connection.execute(
                """
                INSERT INTO approval_events(
                    approval_id, project_id, run_id, gate, decision,
                    graph_content_hash, feedback, actor_id, idempotency_key,
                    created_at, metadata_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval_id,
                    self.project_id,
                    self.run_id,
                    normalized_gate,
                    normalized_decision,
                    supplied_hash or pinned_hash or None,
                    str(feedback or "")[:8000] or None,
                    str(actor_id or "")[:200] or None,
                    normalized_idempotency_key,
                    now,
                    _json(dict(metadata or {})),
                ),
            )
            row = connection.execute(
                "SELECT * FROM approval_events WHERE approval_id=?", (approval_id,)
            ).fetchone()
        self.record_event(
            "approval_revoked" if normalized_decision == "revoked" else "approval_recorded",
            details={"gate": normalized_gate, "decision": normalized_decision, "approvalId": approval_id},
        )
        return dict(row) if row is not None else {"approval_id": approval_id}

    def record_timeline_selection(
        self,
        *,
        beat_id: str,
        frame_id: str,
        graph_content_hash: str = "",
        metadata: Mapping[str, Any] | None = None,
    ) -> str:
        if not str(beat_id).strip() or not str(frame_id).strip():
            raise ValueError("beat_id and frame_id are required")
        selection_id = "selection_" + _hash_text(f"{self.project_id}\0{beat_id}")[:32]
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO timeline_selections(
                    selection_id, project_id, run_id, beat_id, frame_id,
                    graph_content_hash, selected_at, metadata_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, beat_id) DO UPDATE SET
                    selection_id=excluded.selection_id,
                    run_id=excluded.run_id,
                    frame_id=excluded.frame_id,
                    graph_content_hash=excluded.graph_content_hash,
                    selected_at=excluded.selected_at,
                    metadata_json=excluded.metadata_json
                """,
                (
                    selection_id,
                    self.project_id,
                    self.run_id,
                    str(beat_id),
                    str(frame_id),
                    str(graph_content_hash or "") or None,
                    _utc_now(),
                    _json(dict(metadata or {})),
                ),
            )
        return selection_id

    def transaction_snapshot(self) -> dict[str, Any]:
        with self._connect() as connection:
            run = connection.execute(
                "SELECT * FROM pipeline_runs WHERE run_id=? AND project_id=?",
                (self.run_id, self.project_id),
            ).fetchone()
            if run is None:
                raise KeyError(f"workflow run not found: {self.run_id}")
            stages = connection.execute(
                "SELECT * FROM stage_runs WHERE run_id=? ORDER BY phase_number", (self.run_id,)
            ).fetchall()
            approvals = connection.execute(
                "SELECT * FROM approval_events WHERE run_id=? ORDER BY created_at", (self.run_id,)
            ).fetchall()
            selections = connection.execute(
                "SELECT * FROM timeline_selections WHERE run_id=? ORDER BY selected_at", (self.run_id,)
            ).fetchall()
        return {
            "run": dict(run),
            "stages": [dict(item) for item in stages],
            "approvals": [dict(item) for item in approvals],
            "timelineSelections": [dict(item) for item in selections],
        }

    def export_report(self) -> dict[str, Any]:
        from observability.workflow_report import refresh_workflow_report

        return refresh_workflow_report(self.project_dir, run_id=self.run_id)

    # Shadow diagnostics are fail-open by contract.  These wrappers give the
    # orchestrator concise call sites and one consistent warning shape.
    def safe_start_run(self, **kwargs: Any) -> bool:
        try:
            self.start_run(**kwargs)
            return True
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("workflow_ledger_start_run_failed run=%s error=%s", self.run_id, exc)
            return False

    def safe_update_run_scope(self, **kwargs: Any) -> None:
        try:
            self.update_run_scope(**kwargs)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("workflow_ledger_scope_update_failed run=%s error=%s", self.run_id, exc)

    def safe_begin_stage(self, phase_number: int, **kwargs: Any) -> StageHandle | None:
        try:
            return self.begin_stage(phase_number, **kwargs)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("workflow_ledger_begin_stage_failed phase=%s error=%s", phase_number, exc)
            return None

    def safe_finish_stage(self, handle: StageHandle | None, **kwargs: Any) -> list[str]:
        if handle is None:
            return []
        try:
            return self.finish_stage(handle, **kwargs)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("workflow_ledger_finish_stage_failed stage=%s error=%s", handle.stage_key, exc)
            return []

    def safe_finish_run(self, **kwargs: Any) -> None:
        try:
            self.finish_run(**kwargs)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("workflow_ledger_finish_run_failed run=%s error=%s", self.run_id, exc)

    def safe_export_report(self) -> dict[str, Any] | None:
        try:
            return self.export_report()
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("workflow_ledger_export_failed run=%s error=%s", self.run_id, exc)
            return None


def create_local_workflow_ledger(
    project_dir: str | Path,
    *,
    run_id: str,
    project_id: str = "",
) -> LocalWorkflowLedger | None:
    """Create the recorder when the exact ledger flag is shadow/primary."""
    mode = workflow_ledger_mode()
    if mode == "0":
        return None
    try:
        return LocalWorkflowLedger(
            project_dir,
            run_id=run_id,
            project_id=project_id,
            configured_mode=mode,
        )
    except Exception as exc:  # noqa: BLE001 - diagnostics must never stop work
        LOGGER.warning("workflow_ledger_open_failed project=%s error=%s", project_id, exc)
        return None


def ledger_database_path(project_dir: str | Path) -> Path:
    return Path(project_dir) / LEDGER_REL_PATH


def record_latest_timeline_selection(
    project_dir: str | Path,
    *,
    project_id: str,
    beat_id: str,
    frame_id: str,
    graph_content_hash: str = "",
) -> bool:
    """Best-effort bridge while the hosted selection RPC is rolling out."""
    db_path = ledger_database_path(project_dir)
    if not db_path.is_file():
        return False
    try:
        with sqlite3.connect(str(db_path), timeout=10.0) as connection:
            row = connection.execute(
                "SELECT run_id FROM pipeline_runs WHERE project_id=? ORDER BY started_at DESC LIMIT 1",
                (str(project_id),),
            ).fetchone()
        if row is None:
            return False
        LocalWorkflowLedger(
            project_dir, run_id=str(row[0]), project_id=project_id
        ).record_timeline_selection(
            beat_id=beat_id,
            frame_id=frame_id,
            graph_content_hash=graph_content_hash,
            metadata={"source": "studio_timeline"},
        )
        return True
    except Exception as exc:  # noqa: BLE001 - timeline state remains authoritative during rollout
        LOGGER.warning("timeline_selection_ledger_write_failed project=%s error=%s", project_id, exc)
        return False


def record_latest_approval_revocations(
    project_dir: str | Path,
    *,
    project_id: str,
    gates: Sequence[str],
    feedback: str = "",
    source_gate: str = "",
) -> bool:
    """Append revocation decisions to the latest project ledger run.

    These immutable events are the readiness authority across run boundaries;
    workspace approval timestamps are the UI projection updated afterward.
    """
    normalized_gates = tuple(
        dict.fromkeys(str(gate).strip().lower() for gate in gates if str(gate).strip())
    )
    if not normalized_gates:
        return False
    if any(gate not in _APPROVAL_STAGE_BY_GATE for gate in normalized_gates):
        raise ValueError("invalid approval gate in revocation batch")
    db_path = ledger_database_path(project_dir)
    if not db_path.is_file():
        return False
    batch_id = uuid.uuid4().hex
    now = _utc_now()
    metadata_json = _json(
        {
            "source": "checkpoint_change_request",
            "sourceGate": str(source_gate or "").strip().lower(),
            "revocationBatchId": batch_id,
        }
    )
    # The cascade is one local transaction: either every selected/downstream
    # rung is revoked, or none is. Once a ledger exists, failures propagate so
    # callers cannot silently continue with historical approvals still live.
    with sqlite3.connect(str(db_path), timeout=10.0) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("BEGIN IMMEDIATE")
        run = connection.execute(
            """
            SELECT run_id, graph_content_hash FROM pipeline_runs
            WHERE project_id=?
            ORDER BY started_at DESC, rowid DESC LIMIT 1
            """,
            (str(project_id),),
        ).fetchone()
        if run is None:
            raise KeyError(f"workflow run not found for project: {project_id}")
        run_id = str(run["run_id"])
        pinned_hash = str(run["graph_content_hash"] or "") or None
        for gate in normalized_gates:
            idempotency_key = f"revoke-{batch_id}-{gate}"
            approval_id = "approval_" + _hash_text(
                f"{project_id}\0{run_id}\0{gate}\0{idempotency_key}"
            )[:32]
            connection.execute(
                """
                INSERT INTO approval_events(
                    approval_id, project_id, run_id, gate, decision,
                    graph_content_hash, feedback, actor_id, idempotency_key,
                    created_at, metadata_json
                ) VALUES(?, ?, ?, ?, 'revoked', ?, ?, NULL, ?, ?, ?)
                """,
                (
                    approval_id,
                    str(project_id),
                    run_id,
                    gate,
                    pinned_hash,
                    str(feedback or "")[:8000] or None,
                    idempotency_key,
                    now,
                    metadata_json,
                ),
            )
    return True


__all__ = [
    "LEDGER_REL_PATH",
    "LEDGER_SCHEMA_VERSION",
    "REPORT_JSON_REL_PATH",
    "REPORT_MD_REL_PATH",
    "STAGE_DEFINITIONS",
    "LocalWorkflowLedger",
    "StageDefinition",
    "StageFenceLostError",
    "StageHandle",
    "StageLease",
    "StageLeaseBusyError",
    "create_local_workflow_ledger",
    "ledger_database_path",
    "record_latest_approval_revocations",
    "record_latest_timeline_selection",
]
