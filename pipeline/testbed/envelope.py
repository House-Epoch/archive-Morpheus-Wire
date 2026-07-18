"""SQLite control envelope for local-only terminal pipeline operations.

This module is intentionally a control plane, not a pipeline implementation.
It records terminal jobs and events and provides one fenced writer lease per
project while the canonical graph-v5 runner continues to own project files.
"""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping


SCHEMA_VERSION = 1
ENVELOPE_REL_PATH = Path("observability/terminal_envelope.sqlite3")
LOCAL_ACTOR_DEFAULT = "terminal-team-member"
_REMOTE_ENV_KEYS = (
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "MORPHEUSWIRE_SUPABASE_URL",
    "MORPHEUSWIRE_SUPABASE_ANON_KEY",
    "MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY",
    "DATABASE_URL",
    "REDIS_URL",
    "VALKEY_URL",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
    "R2_ENDPOINT_URL",
)
_LOCAL_ENV = {
    "MORPHEUSWIRE_GRAPH_SOURCE": "local",
    "MORPHEUSWIRE_TERMINAL_ENVELOPE": "1",
    "MORPHEUSWIRE_LOCAL_ONLY": "1",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EnvelopeBusyError(RuntimeError):
    """Raised when another terminal process owns the project writer lease."""


@dataclass(frozen=True, slots=True)
class WriterLease:
    token: str
    fence_version: int
    owner: str
    expires_at: str


_SCHEMA = """
CREATE TABLE IF NOT EXISTS envelope_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS terminal_jobs (
    job_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL UNIQUE,
    project_dir TEXT NOT NULL,
    mode TEXT NOT NULL,
    operation TEXT NOT NULL,
    actor TEXT NOT NULL,
    status TEXT NOT NULL,
    requested_json TEXT NOT NULL,
    result_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    error_type TEXT,
    error_sha256 TEXT
);
CREATE INDEX IF NOT EXISTS idx_terminal_jobs_created ON terminal_jobs(created_at DESC);
CREATE TABLE IF NOT EXISTS terminal_events (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    job_id TEXT,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES terminal_jobs(job_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_terminal_events_job_seq ON terminal_events(job_id, sequence);
CREATE TABLE IF NOT EXISTS writer_leases (
    lease_key TEXT PRIMARY KEY,
    token TEXT NOT NULL,
    fence_version INTEGER NOT NULL,
    owner TEXT NOT NULL,
    pid INTEGER NOT NULL,
    host TEXT NOT NULL,
    status TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    released_at TEXT
);
CREATE TABLE IF NOT EXISTS gate_actions (
    action_id TEXT PRIMARY KEY,
    gate_name TEXT NOT NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    graph_hash TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(gate_name, action, actor, graph_hash)
);
"""


class LocalEnvelope:
    def __init__(self, project_dir: Path | str) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.path = self.project_dir / ENVELOPE_REL_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(_SCHEMA)
            connection.execute(
                "INSERT OR REPLACE INTO envelope_meta(key, value) VALUES('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            connection.execute(
                "INSERT OR REPLACE INTO envelope_meta(key, value) VALUES('remote_persistence', 'disabled')"
            )

    def create_job(
        self,
        *,
        run_id: str,
        mode: str,
        actor: str,
        requested: Mapping[str, Any],
        operation: str = "pipeline_testbed",
    ) -> str:
        job_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"morpheuswire-local:{self.project_dir}:{run_id}"))
        now = utc_now()
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO terminal_jobs(
                       job_id, run_id, project_dir, mode, operation, actor, status,
                       requested_json, created_at, started_at
                   ) VALUES(?, ?, ?, ?, ?, ?, 'running', ?, ?, ?)""",
                (
                    job_id,
                    run_id,
                    str(self.project_dir),
                    mode,
                    operation,
                    actor.strip() or LOCAL_ACTOR_DEFAULT,
                    json.dumps(dict(requested), sort_keys=True),
                    now,
                    now,
                ),
            )
        return job_id

    def finish_job(self, job_id: str, *, status: str, result: Mapping[str, Any]) -> None:
        error = result.get("error") if isinstance(result.get("error"), Mapping) else {}
        with self._connect() as connection:
            connection.execute(
                """UPDATE terminal_jobs SET status=?, result_json=?, finished_at=?,
                       error_type=?, error_sha256=? WHERE job_id=?""",
                (
                    status,
                    json.dumps(dict(result), sort_keys=True),
                    utc_now(),
                    str(error.get("type") or "") or None,
                    str(error.get("messageSha256") or "") or None,
                    job_id,
                ),
            )

    def record_event(self, job_id: str | None, payload: Mapping[str, Any]) -> None:
        clean = dict(payload)
        event_type = str(clean.get("event") or "terminal_event")
        clean.pop("event", None)
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO terminal_events(event_id, job_id, timestamp, event_type, payload_json) VALUES(?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), job_id, utc_now(), event_type, json.dumps(clean, sort_keys=True)),
            )

    def acquire_writer(self, *, owner: str, ttl_seconds: int = 90) -> WriterLease:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=max(30, ttl_seconds))
        token = str(uuid.uuid4())
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM writer_leases WHERE lease_key='project_writer'"
            ).fetchone()
            fence = 1
            if row is not None:
                fence = int(row["fence_version"]) + 1
                active = row["status"] == "active" and datetime.fromisoformat(row["expires_at"]) > now
                if active:
                    raise EnvelopeBusyError(
                        f"project writer is busy (owner={row['owner']}, pid={row['pid']}, expires={row['expires_at']})"
                    )
            connection.execute(
                """INSERT OR REPLACE INTO writer_leases(
                       lease_key, token, fence_version, owner, pid, host, status,
                       acquired_at, heartbeat_at, expires_at, released_at
                   ) VALUES('project_writer', ?, ?, ?, ?, ?, 'active', ?, ?, ?, NULL)""",
                (token, fence, owner, os.getpid(), socket.gethostname(), now.isoformat(), now.isoformat(), expires.isoformat()),
            )
        return WriterLease(token, fence, owner, expires.isoformat())

    def heartbeat(self, lease: WriterLease, *, ttl_seconds: int = 90) -> bool:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=max(30, ttl_seconds))
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE writer_leases SET heartbeat_at=?, expires_at=?
                   WHERE lease_key='project_writer' AND token=? AND fence_version=? AND status='active'""",
                (now.isoformat(), expires.isoformat(), lease.token, lease.fence_version),
            )
        return cursor.rowcount == 1

    def release_writer(self, lease: WriterLease, *, status: str = "released") -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE writer_leases SET status=?, released_at=?, expires_at=?
                   WHERE lease_key='project_writer' AND token=? AND fence_version=? AND status='active'""",
                (status, utc_now(), utc_now(), lease.token, lease.fence_version),
            )
        return cursor.rowcount == 1

    def status(self, *, limit: int = 10) -> dict[str, Any]:
        with self._connect() as connection:
            jobs = [dict(row) for row in connection.execute(
                """SELECT job_id, run_id, mode, operation, actor, status, created_at,
                          started_at, finished_at, error_type, error_sha256
                   FROM terminal_jobs ORDER BY created_at DESC LIMIT ?""",
                (max(1, min(limit, 100)),),
            )]
            lease_row = connection.execute(
                "SELECT * FROM writer_leases WHERE lease_key='project_writer'"
            ).fetchone()
        lease = dict(lease_row) if lease_row is not None else None
        if lease is not None:
            lease.pop("token", None)
            lease["activeNow"] = bool(
                lease.get("status") == "active"
                and datetime.fromisoformat(str(lease["expires_at"])) > datetime.now(timezone.utc)
            )
        return {
            "schemaVersion": SCHEMA_VERSION,
            "projectDir": str(self.project_dir),
            "database": str(self.path),
            "remotePersistence": "disabled",
            "writerLease": lease,
            "jobs": jobs,
        }

    def record_gate_action(self, *, gate: str, actor: str, graph_hash: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT OR IGNORE INTO gate_actions(
                       action_id, gate_name, action, actor, graph_hash, created_at
                   ) VALUES(?, ?, 'approve', ?, ?, ?)""",
                (str(uuid.uuid4()), gate, actor, graph_hash, utc_now()),
            )


class LeaseHeartbeat:
    """Event-driven lease keeper; it never polls pipeline or remote state."""

    def __init__(self, envelope: LocalEnvelope, lease: WriterLease, *, interval: float = 20.0) -> None:
        self.envelope = envelope
        self.lease = lease
        self.interval = max(5.0, interval)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.lost = False

    def __enter__(self) -> "LeaseHeartbeat":
        def keep_alive() -> None:
            while not self._stop.wait(self.interval):
                if not self.envelope.heartbeat(self.lease):
                    self.lost = True
                    return

        self._thread = threading.Thread(target=keep_alive, name="terminal-envelope-lease", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


@contextmanager
def local_only_environment() -> Iterator[None]:
    """Project root .env into a provider-capable but remote-store-free lane."""

    missing = object()
    keys = (*_REMOTE_ENV_KEYS, *_LOCAL_ENV.keys())
    saved: dict[str, object] = {key: os.environ.get(key, missing) for key in keys}
    for key in _REMOTE_ENV_KEYS:
        os.environ.pop(key, None)
    os.environ.update(_LOCAL_ENV)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is missing:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)


def remote_key_presence() -> dict[str, bool]:
    """Return key-name-only diagnostics; values are never exposed."""

    return {key: bool(os.getenv(key)) for key in _REMOTE_ENV_KEYS}


__all__ = [
    "ENVELOPE_REL_PATH",
    "EnvelopeBusyError",
    "LeaseHeartbeat",
    "LocalEnvelope",
    "WriterLease",
    "local_only_environment",
    "remote_key_presence",
]
