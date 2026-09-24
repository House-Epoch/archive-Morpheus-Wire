from __future__ import annotations


def test_pending_sdk_edit_makes_completed_script_recoverable(tmp_path, monkeypatch):
    from pipeline.storyatom import story_patch
    from web.routes.workers import _completed_script_has_unfinished_calls
    monkeypatch.setattr(story_patch, 'pending_project_asks', lambda _: [object()])
    assert _completed_script_has_unfinished_calls(tmp_path, {'job_key': 'script_generation', 'status': 'complete'})
    assert not _completed_script_has_unfinished_calls(tmp_path, {'job_key': 'script_generation', 'status': 'running'})
    assert not _completed_script_has_unfinished_calls(tmp_path, {'job_key': 'frame_generation', 'status': 'complete'})

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.workers import WorkerRouteDependencies, create_worker_router
from web.sidecar_pipeline_jobs import target_phase_is_user_stoppable
from web.sidecar_ui_jobs import running_cancellable_jobs
from web.sidecar_worker_payloads import WORKER_HEALTH_TABLE


def test_completed_script_recovery_requires_scoped_unfinished_picture_calls(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from pipeline.storyatom import graph_handle, adapter
    from web.routes.workers import _completed_script_has_unfinished_calls
    graph = SimpleNamespace(ready=True, graph={'unfinished_authoring_calls': []})
    monkeypatch.setattr(graph_handle, 'open_story_atom_graph', lambda _: graph)
    monkeypatch.setattr(adapter, 'project_scope', lambda _: 'feature-length')
    job = {'job_key':'script_generation','status':'complete'}
    assert not _completed_script_has_unfinished_calls(tmp_path,job)
    for wave, scope, expected in [('7','comic',False),('5','feature-length',False),('7','feature-length',True)]:
        graph.graph['unfinished_authoring_calls']=[{'wave':wave,'scope':scope,'status':'incomplete'}]
        assert _completed_script_has_unfinished_calls(tmp_path,job) is expected
    assert not _completed_script_has_unfinished_calls(tmp_path,dict(job,job_key='frame_generation'))
    graph.ready=False
    assert not _completed_script_has_unfinished_calls(tmp_path,job)


def test_completed_script_with_verified_gap_uses_existing_retry_dispatch(tmp_path, monkeypatch):
    from web.routes import workers
    monkeypatch.setattr(workers,'_completed_script_has_unfinished_calls',lambda *_: True)
    row={'job_key':'script_generation','status':'complete','target_phase':5,'payload':{}}
    calls=[]
    client=_client_for(tmp_path/'project',jobs_persistence=FakeJobsPersistence(row),calls=calls)
    response=client.post('/api/projects/project/workers/script_generation/retry')
    assert response.status_code==200, response.text
    assert len([c for c in calls if c[0]=='spawn'])==1
    assert next(c[1][:2] for c in calls if c[0]=='spawn')==('script_generation',5)
    assert row['status']=='complete'


def test_completed_outline_with_source_invalidation_uses_existing_retry_dispatch(tmp_path, monkeypatch):
    from web.routes import workers
    monkeypatch.setattr(workers, '_completed_outline_has_source_repair', lambda *_: True)
    row = {'job_key':'atom_outline', 'status':'complete', 'target_phase':1, 'payload':{}}
    calls = []
    client = _client_for(tmp_path/'project', jobs_persistence=FakeJobsPersistence(row), calls=calls)
    response = client.post('/api/projects/project/workers/atom_outline/retry')
    assert response.status_code == 200, response.text
    assert next(c[1][:2] for c in calls if c[0]=='spawn') == ('atom_outline', 1)
    assert row['status'] == 'complete'


class FakeEventsPersistence:
    def __init__(
        self,
        row: dict[str, Any] | None = None,
        job_row: dict[str, Any] | None = None,
        health_rows: list[dict[str, Any]] | None = None,
    ) -> None:
        self.row = row or {
            "id": "evt-1",
            "details": {"correlation_id": "corr-1", "trace_id": "trace-1"},
        }
        self.job_row = job_row
        self.health_rows = health_rows or []
        self.health_filters: dict[str, str] | None = None
        self.updated_payload: dict[str, Any] | None = None
        self.appended_events: list[dict[str, Any]] = []

    async def list_pipeline_events(self, project_id: str, **kwargs: Any) -> list[dict[str, Any]]:
        return [self.row | {"project_id": project_id, "query": kwargs}]

    async def select_rows(
        self,
        table: str,
        *,
        filters: dict[str, str],
        columns: str = "*",
    ) -> list[dict[str, Any]]:
        if table == WORKER_HEALTH_TABLE:
            self.health_filters = filters
            return list(self.health_rows)
        return [self.row | {"filters": filters}]

    async def get_pipeline_job(self, _project_id: str, _worker_id: str) -> dict[str, Any]:
        if self.job_row is not None:
            return self.job_row
        return {
            "status": "error",
            "payload": {"dead_lettered": True, "failure_cause": "timeout", "attempt_count": 3},
            "progress": 55,
            "active_phase": 2,
            "target_phase": 3,
            "result": {"error": "timeout"},
            "worker_name": "worker-a",
        }

    async def update_pipeline_job(self, **kwargs: Any) -> dict[str, Any]:
        self.updated_payload = kwargs
        return {"status": kwargs["status"]}

    async def append_pipeline_event(self, **kwargs: Any) -> None:
        self.appended_events.append(kwargs)


class FakeJobsPersistence:
    def __init__(self, row: dict[str, Any] | None = None) -> None:
        self.row = row

    async def find_pipeline_job_by_key(self, _worker_id: str) -> dict[str, Any] | None:
        return self.row

    async def get_pipeline_job(self, _project_id: str, _worker_id: str) -> dict[str, Any] | None:
        return self.row


def _client_for(
    project_dir: Path,
    *,
    queue_enabled: bool = True,
    events_persistence: Any = None,
    jobs_persistence: Any = None,
    active_jobs: list[dict[str, Any]] | None = None,
    ui_jobs: dict[str, dict[str, Any]] | None = None,
    failed_job: dict[str, Any] | None = None,
    completed_job_revision: str = "",
    heal_result: dict[str, Any] | None = None,
    catchup_last_run: dict[str, Any] | None = None,
    calls: list[tuple[str, Any]] | None = None,
    authorize_error: Exception | None = None,
) -> TestClient:
    def record(name: str, payload: Any = None) -> None:
        if calls is not None:
            calls.append((name, payload))

    async def project_workers_payload(project_id: str) -> list[dict[str, Any]]:
        record("workers", project_id)
        return [{"id": "worker-a", "status": "running"}]

    async def ensure_pipeline_catchup(project_id: str) -> None:
        record("catchup", project_id)

    async def active_queue_jobs(_project_id: str) -> list[dict[str, Any]] | None:
        return active_jobs

    def queue_job_stop_phase_and_approvals(job: dict[str, Any]) -> tuple[int, tuple[str, ...]] | None:
        return (int(job.get("target_phase") or job.get("targetPhase") or 0), ("timelineApprovedAt",)) if job.get("stoppable", True) else None

    async def cancel_queue_job(job: dict[str, Any], **_kwargs: Any) -> None:
        record("cancel_queue", job.get("job_key") or job.get("id"))

    async def cancel_ui_pipeline_job(job: dict[str, Any], **_kwargs: Any) -> None:
        record("cancel_ui", job.get("id"))

    async def maybe_heal_stale_rep_converge_block(*args: Any, **kwargs: Any) -> dict[str, Any] | None:
        record("heal", {"args": args, "kwargs": kwargs})
        return heal_result

    async def failed_queue_job_lookup(_project_id: str, _worker_id: str) -> dict[str, Any] | None:
        return failed_job

    async def spawn_pipeline_phase_job(job_name: str, target_phase: int, **kwargs: Any) -> dict[str, Any]:
        record("spawn", (job_name, target_phase, kwargs))
        return {"id": job_name, "targetPhase": target_phase, "status": "queued"}

    async def authorize_paid_stage_spend(
        _project_dir: Path,
        stage: str,
        only: tuple[str, ...] | None,
        expected_revision: str = "",
    ) -> None:
        record("authorize_spend", (stage, only))
        if authorize_error is not None:
            raise authorize_error

    async def completed_revision(_project_id: str) -> str:
        return completed_job_revision

    state = catchup_last_run if catchup_last_run is not None else {}
    app = FastAPI()
    app.include_router(
        create_worker_router(
            WorkerRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                ensure_pipeline_catchup=ensure_pipeline_catchup,
                project_workers_payload=project_workers_payload,
                get_pipeline_events_persistence=lambda: events_persistence,
                get_pipeline_jobs_persistence=lambda: jobs_persistence,
                get_economy_persistence=lambda: None,
                pipeline_events_table="events",
                log_exception=lambda *args, **kwargs: None,
                queue_execution_enabled=lambda: queue_enabled,
                active_queue_jobs=active_queue_jobs,
                queue_job_stop_phase_and_approvals=queue_job_stop_phase_and_approvals,
                cancel_queue_job=cancel_queue_job,
                # The real selector, so a route test cannot pass through a
                # filter the sidecar would actually apply.
                running_cancellable_jobs=lambda: running_cancellable_jobs(
                    ui_jobs or {},
                    job_is_user_stoppable=lambda job: target_phase_is_user_stoppable(
                        int(job.get("targetPhase") or 0), str(job.get("id") or "")
                    ),
                ),
                cancel_ui_pipeline_job=cancel_ui_pipeline_job,
                ui_pipeline_jobs=ui_jobs or {},
                load_json=lambda path, default: json.loads(path.read_text(encoding="utf-8")) if path.exists() else default,
                maybe_heal_stale_rep_converge_block=maybe_heal_stale_rep_converge_block,
                catchup_last_run=state,
                current_request_user_ctx=lambda: {"id": "user-1", "email": "u@example.com"},
                resolve_worker_origin=lambda: "local",
                failed_queue_job=failed_queue_job_lookup,
                spawn_pipeline_phase_job=spawn_pipeline_phase_job,
                pipeline_spawn_kwargs=lambda job_name, phase: {"display_name": f"{job_name}:{phase}"},
                authorize_paid_stage_spend=authorize_paid_stage_spend,
                authoring_revision_from_completed_jobs=(
                    completed_revision if completed_job_revision else None
                ),
            )
        )
    )
    return TestClient(app)


def test_workers_and_events_routes_return_payloads_with_promoted_trace_fields(tmp_path: Path) -> None:
    persistence = FakeEventsPersistence()
    calls: list[tuple[str, Any]] = []
    client = _client_for(tmp_path / "project-a", events_persistence=persistence, calls=calls)

    workers_response = client.get("/api/projects/project-a/workers")
    events_response = client.get("/api/projects/project-a/events?limit=999")
    detail_response = client.get("/api/projects/project-a/events/evt-1")

    assert workers_response.status_code == 200
    assert workers_response.json() == [{"id": "worker-a", "status": "running"}]
    assert events_response.status_code == 200
    assert events_response.json()["items"][0]["correlation_id"] == "corr-1"
    assert detail_response.status_code == 200
    assert detail_response.json()["trace_id"] == "trace-1"
    assert calls == [("catchup", "project-a"), ("workers", "project-a")]


def test_worker_cancel_routes_cover_queue_and_local_modes(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    queue_client = _client_for(
        tmp_path / "project-a",
        active_jobs=[
            # No resolved target phase — the one shape the route still skips
            # now that every real phase is stoppable.
            {"job_key": "keep", "target_phase": 0, "stoppable": False},
            {"job_key": "stop", "target_phase": 6},
        ],
        jobs_persistence=FakeJobsPersistence({"job_key": "single", "status": "running", "target_phase": 6}),
        calls=calls,
    )

    assert queue_client.post("/api/projects/project-a/workers/cancel").json() == {"cancelled": ["stop"]}
    assert queue_client.post("/api/workers/single/cancel").json() == {"cancelled": "single"}
    assert ("cancel_queue", "stop") in calls
    assert ("cancel_queue", "single") in calls

    local_calls: list[tuple[str, Any]] = []
    local_client = _client_for(
        tmp_path / "project-a",
        queue_enabled=False,
        ui_jobs={"local": {"id": "local", "status": "running", "targetPhase": 6}},
        calls=local_calls,
    )
    assert local_client.post("/api/workers/local/cancel").json() == {"cancelled": "local"}
    assert ("cancel_ui", "local") in local_calls


def test_heal_clear_failure_and_retry_queue_routes(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    manifest_path = project_dir / "project_manifest.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(json.dumps({"version": 4}), encoding="utf-8")
    events = FakeEventsPersistence()
    catchup = {"project-a": 123}
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        project_dir,
        events_persistence=events,
        jobs_persistence=FakeJobsPersistence({"job_key": "worker-a", "status": "error"}),
        failed_job={"job_key": "worker-a", "target_phase": 3},
        heal_result={
            "from_version": 4,
            "to_version": 5,
            "prior_cap": 2,
            "cleared_job_keys": ["worker-a"],
            "healed_at": "2026-05-13T00:00:00Z",
        },
        catchup_last_run=catchup,
        calls=calls,
    )

    heal_response = client.post("/api/projects/project-a/heal-rep-converge")
    clear_response = client.post("/api/projects/project-a/workers/worker-a/clear-failure")
    retry_response = client.post("/api/projects/project-a/workers/worker-a/retry")

    assert heal_response.status_code == 200
    assert heal_response.json()["healed"] is True
    assert "project-a" not in catchup
    assert clear_response.status_code == 200
    assert clear_response.json()["priorAttemptCount"] == 3
    assert events.updated_payload is not None
    assert events.updated_payload["attempt_count"] == 0
    assert events.updated_payload["payload"]["prior_failure_cause"] == "timeout"
    assert retry_response.status_code == 200
    assert retry_response.json() == {"id": "worker-a", "targetPhase": 3, "status": "queued"}
    assert (
        "spawn",
        (
            "worker-a",
            3,
            {"display_name": "worker-a:3", "pin_dispatch_revision": False},
        ),
    ) in calls


def test_clear_failure_unwedges_a_stuck_cancel_requested_row(tmp_path: Path) -> None:
    # A row cancelled before any worker claimed it used to 409 here (only
    # dead-lettered / error rows were accepted), leaving the job key unusable.
    events = FakeEventsPersistence(
        job_row={
            "status": "cancel_requested",
            "payload": {
                "cancelRequested": True,
                "cancel_finalized_reason": "unclaimed_queued_cancel",
                "worker_origin": "deploy",
            },
            "progress": 0,
            "active_phase": 6,
            "target_phase": 6,
            "result": {},
            "worker_name": "",
        }
    )
    client = _client_for(tmp_path / "project-a", events_persistence=events)

    response = client.post("/api/projects/project-a/workers/video_generation/clear-failure")

    assert response.status_code == 200
    assert response.json()["priorStatus"] == "cancel_requested"
    assert events.updated_payload is not None
    assert events.updated_payload["status"] == "error"
    assert events.updated_payload["cancel_requested"] is False
    assert "cancelRequested" not in events.updated_payload["payload"]
    assert "cancel_finalized_reason" not in events.updated_payload["payload"]
    assert events.updated_payload["payload"]["worker_origin"] == "deploy"


def test_clear_failure_strips_the_circuit_breaker_quarantine(tmp_path: Path) -> None:
    # A quarantined row was permanently unrecoverable through the UI. The
    # breaker survived clear-failure, persistence preserved it across the
    # requeue, and the worker re-read it at claim time and re-quarantined
    # before spawning the subprocess -- so clear-failure + retry appeared to
    # work and the job died again in under a second. Live on 2026-07-28:
    # interknotted frame_generation, "5 distinct failure signatures".
    events = FakeEventsPersistence(
        job_row={
            "status": "error",
            "payload": {
                "circuit_breaker": {
                    "signature": "52fee8ce711d1161",
                    "total_count": 5,
                    "distinct_signatures": 5,
                    "quarantine_reason": "5 distinct failure signatures",
                },
                "failure_cause": "unknown",
                "worker_origin": "railway-prod",
            },
            "progress": 100,
            "active_phase": 5,
            "target_phase": 5,
            "result": {},
            "worker_name": "",
        }
    )
    client = _client_for(tmp_path / "project-a", events_persistence=events)

    response = client.post("/api/projects/project-a/workers/frame_generation/clear-failure")

    assert response.status_code == 200
    payload = events.updated_payload["payload"]
    # The gate the worker reads at claim time must be gone...
    assert "circuit_breaker" not in payload
    # ...but the forensics are kept so the quarantine is still explainable.
    assert payload["prior_circuit_breaker"]["quarantine_reason"] == (
        "5 distinct failure signatures"
    )
    assert payload["prior_failure_cause"] == "unknown"
    assert payload["worker_origin"] == "railway-prod"


def test_retry_clears_the_circuit_breaker_before_authorizing_spend(tmp_path: Path) -> None:
    """/retry is an operator reset too, so it must clear the quarantine gate.

    The /clear-failure fix did not help in production because the Studio's
    button calls /retry. On 2026-07-28 interknotted frame_generation was retried
    on the deploy carrying that fix and still died 0.6s after being claimed --
    the worker re-read `circuit_breaker` from the preserved payload and
    re-quarantined before spawning the subprocess. Each such retry also placed a
    fresh 9-credit hold (16 holds / 226 credits on that project), so the clear
    has to happen BEFORE spend authorization.
    """
    updates: list[dict[str, Any]] = []

    class RecordingJobsPersistence(FakeJobsPersistence):
        async def update_pipeline_job(self, **kwargs: Any) -> dict[str, Any]:
            updates.append(kwargs)
            return {"status": kwargs.get("status")}

    calls: list[tuple[str, Any]] = []
    breaker = {
        "signature": "52fee8ce711d1161",
        "total_count": 5,
        "distinct_signatures": 5,
        "quarantine_reason": "5 distinct failure signatures",
    }
    client = _client_for(
        tmp_path / "project-a",
        jobs_persistence=RecordingJobsPersistence({"job_key": "frame_generation"}),
        failed_job={
            "job_key": "frame_generation",
            "target_phase": 5,
            "status": "error",
            "payload": {
                "circuit_breaker": breaker,
                "failure_cause": "unknown",
                "stderr_excerpt": "old failed attempt",
                "output_fingerprints": {"stderr_sha256": "abc"},
                "worker_origin": "railway-prod",
            },
        },
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/frame_generation/retry")

    assert response.status_code == 200
    assert len(updates) == 1, "retry must persist the cleared payload"
    payload = updates[0]["payload"]
    assert "circuit_breaker" not in payload
    assert payload["prior_circuit_breaker"]["quarantine_reason"] == (
        "5 distinct failure signatures"
    )
    assert payload["worker_origin"] == "railway-prod"
    assert payload["prior_failure_cause"] == "unknown"
    assert "failure_cause" not in payload
    assert "stderr_excerpt" not in payload
    assert "output_fingerprints" not in payload
    assert {
        "circuit_breaker",
        "failure_cause",
        "stderr_excerpt",
        "output_fingerprints",
    }.issubset(updates[0]["payload_drop_keys"])
    # The job still has to be spawned after the clear.
    assert any(name == "spawn" for name, _ in calls)


def test_retry_clears_stale_failure_diagnostics_without_a_breaker(tmp_path: Path) -> None:
    updates: list[dict[str, Any]] = []

    class RecordingJobsPersistence(FakeJobsPersistence):
        async def update_pipeline_job(self, **kwargs: Any) -> dict[str, Any]:
            updates.append(kwargs)
            return {"status": kwargs.get("status")}

    client = _client_for(
        tmp_path / "project-a",
        jobs_persistence=RecordingJobsPersistence({"job_key": "atom_outline"}),
        failed_job={
            "job_key": "atom_outline",
            "target_phase": 1,
            "status": "error",
            "payload": {
                "failure_cause": "project_path_too_long",
                "stderr_excerpt": "old traceback",
            },
        },
    )

    response = client.post("/api/projects/project-a/workers/atom_outline/retry")

    assert response.status_code == 200
    assert len(updates) == 1
    payload = updates[0]["payload"]
    assert payload["prior_failure_cause"] == "project_path_too_long"
    assert "failure_cause" not in payload
    assert "stderr_excerpt" not in payload


def test_retry_409s_while_cancel_row_is_still_draining(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job=None,
        jobs_persistence=FakeJobsPersistence(
            {
                "job_key": "video_generation",
                "status": "cancel_requested",
                "cancel_requested": True,
                "target_phase": 6,
                "progress": 12,
                "message": "Stopped by user",
                "updated_at": now.isoformat(),
                "project_fence_expires_at": (now + timedelta(hours=1)).isoformat(),
                "payload": {"cancelRequested": True},
                "worker_name": "worker:pod-a",
            }
        ),
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/video_generation/retry")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["error"] == "cancel_in_progress"
    assert "still stopping" in detail["message"]
    assert not any(name == "spawn" for name, _ in calls)


def test_retry_finalizes_stale_cancel_then_requeues(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    recovers: list[dict[str, Any]] = []
    updates: list[dict[str, Any]] = []

    class RecordingJobsPersistence(FakeJobsPersistence):
        async def recover_stale_pipeline_claim(self, **kwargs: Any) -> bool:
            recovers.append(kwargs)
            return True

        async def update_pipeline_job(self, **kwargs: Any) -> dict[str, Any]:
            updates.append(kwargs)
            return {"status": kwargs.get("status")}

    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job=None,
        jobs_persistence=RecordingJobsPersistence(
            {
                "job_key": "video_generation",
                "status": "cancel_requested",
                "cancel_requested": True,
                "target_phase": 6,
                "active_phase": 6,
                "progress": 12,
                "message": "Stopped by user",
                "updated_at": (now - timedelta(minutes=10)).isoformat(),
                "payload": {"cancelRequested": True},
                "result": {},
                "worker_name": "worker:pod-a",
            }
        ),
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/video_generation/retry")

    assert response.status_code == 200, response.json()
    assert not updates
    assert len(recovers) == 1
    recover = recovers[0]
    assert recover["status"] == "error"
    assert recover["cancel_requested"] is True
    payload = recover["payload"]
    assert payload["cancelRequested"] is True
    assert payload["cancel_finalized_by"] == "retry_worker"
    assert payload["cancel_finalized_reason"] == "cancel_requested_without_worker_heartbeat"
    assert payload["cancel_prior_worker_name"] == "worker:pod-a"
    assert "cancel_finalized_at" in payload
    assert any(name == "spawn" for name, _ in calls)


def test_retry_finalizes_held_unexpired_cancel_via_transition(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    transitions: list[dict[str, Any]] = []
    recovers: list[dict[str, Any]] = []

    class RecordingJobsPersistence(FakeJobsPersistence):
        async def transition_pipeline_job_if_owned(self, **kwargs: Any) -> bool:
            transitions.append(kwargs)
            return True

        async def recover_stale_pipeline_claim(self, **kwargs: Any) -> bool:
            recovers.append(kwargs)
            return True

    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job=None,
        jobs_persistence=RecordingJobsPersistence(
            {
                "job_key": "video_generation",
                "status": "cancel_requested",
                "cancel_requested": True,
                "target_phase": 6,
                "active_phase": 6,
                "progress": 12,
                "message": "Stopped by user",
                "updated_at": (now - timedelta(seconds=100)).isoformat(),
                "project_fence_expires_at": (now + timedelta(hours=1)).isoformat(),
                "project_fence_token": "fence-token-a",
                "project_fence_version": 3,
                "payload": {"cancelRequested": True},
                "result": {},
                "worker_name": "worker:pod-a",
            }
        ),
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/video_generation/retry")

    assert response.status_code == 200, response.json()
    assert not recovers
    assert len(transitions) == 1
    transition = transitions[0]
    assert transition["worker_name"] == "worker:pod-a"
    assert transition["project_fence_token"] == "fence-token-a"
    assert transition["project_fence_version"] == 3
    assert transition["status"] == "error"
    assert transition["cancel_requested"] is True
    assert any(name == "spawn" for name, _ in calls)


def test_retry_409s_when_fenced_finalize_declines(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    recovers: list[dict[str, Any]] = []

    class DecliningJobsPersistence(FakeJobsPersistence):
        async def recover_stale_pipeline_claim(self, **kwargs: Any) -> bool:
            recovers.append(kwargs)
            return False

    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job=None,
        jobs_persistence=DecliningJobsPersistence(
            {
                "job_key": "video_generation",
                "status": "cancel_requested",
                "cancel_requested": True,
                "target_phase": 6,
                "progress": 12,
                "message": "Stopped by user",
                "updated_at": (now - timedelta(minutes=10)).isoformat(),
                "payload": {"cancelRequested": True},
                "result": {},
                "worker_name": "worker:pod-a",
            }
        ),
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/video_generation/retry")

    assert response.status_code == 409
    assert response.status_code != 500
    assert recovers
    assert not any(name == "spawn" for name, _ in calls)


def test_clear_failure_refuses_while_the_owning_worker_is_heartbeating(tmp_path: Path) -> None:
    # The escape hatch is for cancels nobody is draining. A worker that is
    # still publishing heartbeats will write the terminal shape itself, so
    # clearing here would race it.
    events = FakeEventsPersistence(
        job_row={
            "status": "cancel_requested",
            "payload": {"cancelRequested": True, "worker_origin": "deploy"},
            "progress": 40,
            "active_phase": 6,
            "target_phase": 6,
            "result": {},
            "worker_name": "worker-live:1",
        },
        health_rows=[
            {"worker_name": "worker-live:1", "updated_at": datetime.now(timezone.utc).isoformat()}
        ],
    )
    client = _client_for(tmp_path / "project-a", events_persistence=events)

    response = client.post("/api/projects/project-a/workers/video_generation/clear-failure")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["error"] == "cancel_in_progress"
    assert detail["worker_name"] == "worker-live:1"
    assert events.health_filters is not None
    assert events.health_filters["worker_name"] == "eq.worker-live:1"
    assert events.updated_payload is None


def test_phase6_retry_forces_clip_regeneration(tmp_path: Path) -> None:
    queue_calls: list[tuple[str, Any]] = []
    queue_client = _client_for(
        tmp_path / "project-a",
        jobs_persistence=FakeJobsPersistence({"job_key": "video_generation", "status": "error"}),
        failed_job={"job_key": "video_generation", "target_phase": 6},
        calls=queue_calls,
    )

    queue_response = queue_client.post("/api/projects/project-a/workers/video_generation/retry")

    assert queue_response.status_code == 200
    assert (
        "spawn",
        (
            "video_generation",
            6,
            {
                "display_name": "video_generation:6",
                "force_phase6_regeneration": True,
                "pin_dispatch_revision": False,
            },
        ),
    ) in queue_calls

    local_calls: list[tuple[str, Any]] = []
    local_client = _client_for(
        tmp_path / "project-a",
        queue_enabled=False,
        ui_jobs={"video_generation": {"id": "video_generation", "status": "error", "targetPhase": 6}},
        calls=local_calls,
    )

    local_response = local_client.post("/api/projects/project-a/workers/video_generation/retry")

    assert local_response.status_code == 200
    assert (
        "spawn",
        (
            "video_generation",
            6,
            {
                "display_name": "video_generation:6",
                "force_phase6_regeneration": True,
                "pin_dispatch_revision": False,
            },
        ),
    ) in local_calls


def test_local_retry_recovers_persisted_failure_after_sidecar_restart(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        queue_enabled=False,
        jobs_persistence=FakeJobsPersistence(
            {
                "job_key": "preproduction_build",
                "status": "error",
                "target_phase": 3,
                "active_phase": 2,
            }
        ),
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/preproduction_build/retry")

    assert response.status_code == 200
    assert response.json()["targetPhase"] == 3
    assert (
        "spawn",
        (
            "preproduction_build",
            3,
            {"display_name": "preproduction_build:3", "pin_dispatch_revision": False},
        ),
    ) in calls


def test_local_retry_recovers_blocked_manifest_without_persistence(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "phases": {
                    "phase_2": {
                        "status": "blocked",
                        "blockedReason": "phase_2_node_rep_failed",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        project_dir,
        queue_enabled=False,
        jobs_persistence=None,
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/preproduction_build/retry")

    assert response.status_code == 200
    assert response.json()["targetPhase"] == 3
    assert (
        "spawn",
        (
            "preproduction_build",
            3,
            {"display_name": "preproduction_build:3", "pin_dispatch_revision": False},
        ),
    ) in calls


def test_retry_binds_the_worker_observed_revision_not_a_stale_web_scaffold(
    tmp_path: Path,
) -> None:
    """A fence failure already hashed the hydrated tree. Retry must reuse it.

    Live 2026-08-18: the web pod stamped expected=ed58… from a stale scaffold,
    the worker hashed current=2648… after hydrate, and /retry recomputed
    current from the same stale web tree and failed again immediately.
    """
    observed = "sha256:2648fdb685b425167098d099505799288327a5d7791ffe86708127d81e29e737"
    stale = "sha256:ed58237dbdf7a09e11438d521dcc8a72fc9646c8bbf2efc24614ceeebb81747b"
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "preproduction_build",
            "target_phase": 3,
            "expected_authoring_revision": stale,
            "payload": {
                "failure_cause": "authoring_revision_mismatch",
                "expected_authoring_revision": stale,
                "current_authoring_revision": observed,
                "replanRequired": True,
                "resolutionAction": "retry_current_revision",
            },
        },
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/preproduction_build/retry")

    assert response.status_code == 200, response.json()
    spawn_calls = [payload for name, payload in calls if name == "spawn"]
    assert spawn_calls
    _job_name, _phase, kwargs = spawn_calls[0]
    assert kwargs["expected_authoring_revision"] == observed
    assert response.json()["expectedAuthoringRevision"] == observed
    assert response.json()["revisionState"] == "replanned"


def test_retry_binds_completed_job_revision_over_web_pod_hash(
    tmp_path: Path,
) -> None:
    """Frame retry must use the worker-stamped completed authoring fingerprint.

    Live 2026-08-18: script completed at 2648…, /retry hashed the web pod at
    ed58…, and frame_generation died on authoring_revision_mismatch with no
    frames drawn.
    """
    inherited = "sha256:2648fdb685b425167098d099505799288327a5d7791ffe86708127d81e29e737"
    stale = "sha256:ed58237dbdf7a09e11438d521dcc8a72fc9646c8bbf2efc24614ceeebb81747b"
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "frame_generation",
            "target_phase": 5,
            "expected_authoring_revision": stale,
            "payload": {
                "failure_cause": "authoring_revision_mismatch",
                "expected_authoring_revision": stale,
                "current_authoring_revision": stale,
            },
        },
        completed_job_revision=inherited,
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/frame_generation/retry")

    assert response.status_code == 200, response.json()
    spawn_calls = [payload for name, payload in calls if name == "spawn"]
    assert spawn_calls
    _job_name, _phase, kwargs = spawn_calls[0]
    assert kwargs["expected_authoring_revision"] == inherited
    assert kwargs.get("pin_dispatch_revision") is False
    assert response.json()["expectedAuthoringRevision"] == inherited


def test_replan_required_prefers_worker_current_revision_over_completed_job(
    tmp_path: Path,
) -> None:
    inherited = "sha256:" + ("a" * 64)
    current = "sha256:" + ("b" * 64)
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "video_generation",
            "target_phase": 6,
            "expected_authoring_revision": inherited,
            "payload": {
                "failure_cause": "authoring_revision_replan_required",
                "expected_authoring_revision": inherited,
                "current_authoring_revision": current,
                "replanRequired": True,
            },
        },
        completed_job_revision=inherited,
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/video_generation/retry")

    assert response.status_code == 200, response.json()
    spawn = next(payload for name, payload in calls if name == "spawn")
    assert spawn[2]["expected_authoring_revision"] == current
    assert response.json()["expectedAuthoringRevision"] == current


def test_retry_of_a_paid_worker_records_spend_consent_before_spawning(tmp_path: Path) -> None:
    """Retry IS the spend yes for a paid stage, and it must be recorded server-side.

    It used to depend entirely on the Studio calling the media-spend endpoint
    first -- frontend-only, so a direct API caller bypassed it, and that endpoint
    wrote no rebindable voucher either. `frame_generation` then re-authored its
    frames, moved the plan hash off everything authorized, and died on
    SpendAuthorizationError. Live 2026-07-27: four attempts, zero frames.
    """
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "frame_generation",
            "target_phase": 5,
            "payload": {
                "failedItems": [
                    {"id": "frame-a"},
                    {"id": "frame-a"},
                ]
            },
        },
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/frame_generation/retry")

    assert response.status_code == 200
    ordered = [name for name, _ in calls if name in {"authorize_spend", "spawn"}]
    assert ordered == ["authorize_spend", "spawn"], ordered
    assert ("authorize_spend", ("frames", ("frame-a",))) in calls
    assert (
        "spawn",
        (
            "frame_generation",
            5,
            {
                "display_name": "frame_generation:5",
                "retry_targets": ("frame-a",),
                "pin_dispatch_revision": False,
            },
        ),
    ) in calls


def test_director_frame_retry_does_not_write_a_legacy_stage_grant(tmp_path: Path) -> None:
    """The director grant already funds the run. A newer gate:retry row hides it."""
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "frame_generation",
            "target_phase": 5,
            "payload": {
                "ms_director": {
                    "mode": "ms.director",
                    "run_id": "3e3a9396-590f-425e-9d83-2d23936376d2",
                    "operation": "frames",
                },
                "failedItems": [{"id": "frame-a"}],
            },
        },
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/frame_generation/retry")

    assert response.status_code == 200, response.text
    assert [name for name, _ in calls if name == "authorize_spend"] == []
    spawn = next(payload for name, payload in calls if name == 'spawn')
    assert 'retry_targets' not in spawn[2]


def test_director_video_retry_resumes_its_cloud_lane_without_storyatom_scope(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(tmp_path / 'project-a', failed_job={
        'job_key': 'video_generation', 'target_phase': 6,
        'payload': {'ms_director': {'mode': 'ms.director',
            'run_id': '3e3a9396-590f-425e-9d83-2d23936376d2', 'operation': 'clips'},
            'failedItems': [{'id': 'clip_scene_0001_0001'}]},
    }, calls=calls)
    response = client.post('/api/projects/project-a/workers/video_generation/retry')
    assert response.status_code == 200, response.text
    spawn = next(payload for name, payload in calls if name == 'spawn')
    assert 'retry_targets' not in spawn[2]
    assert [name for name, _ in calls if name == 'authorize_spend'] == []


def test_legacy_media_retry_derives_exact_targets_from_durable_recovery(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from pipeline.storyatom import recovery

    monkeypatch.setattr(
        recovery,
        "reconcile_storyatom_production",
        lambda _project_dir: {
            "frames": {"retryTargets": ["frame-missing", "frame-missing"]}
        },
    )
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={"job_key": "frame_generation", "target_phase": 5, "payload": {}},
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/frame_generation/retry")

    assert response.status_code == 200
    assert [
        payload for name, payload in calls if name == "authorize_spend"
    ] == [("frames", ("frame-missing",))]
    spawn = next(payload for name, payload in calls if name == "spawn")
    assert spawn[2]["retry_targets"] == ("frame-missing",)


def test_retry_prefers_fresh_failure_evidence_over_previous_retry_scope(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "frame_generation",
            "target_phase": 5,
            "payload": {
                "retryTargets": ["frame-already-retried"],
                "failedItems": [{"id": "frame-new-failure"}],
            },
        },
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/frame_generation/retry")

    assert response.status_code == 200
    assert [
        payload for name, payload in calls if name == "authorize_spend"
    ] == [("frames", ("frame-new-failure",))]
    spawn = next(payload for name, payload in calls if name == "spawn")
    assert spawn[2]["retry_targets"] == ("frame-new-failure",)


def test_retry_recovers_qa_failed_clip_scope_from_terminal_message(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "video_generation",
            "target_phase": 6,
            "message": (
                "Pipeline job failed: clip_scene_0006_0001 (clip): "
                "RuntimeError: dialogue_check_failed: see transcript audit"
            ),
            "payload": {"failedItems": []},
        },
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/video_generation/retry")

    assert response.status_code == 200, response.json()
    assert ("authorize_spend", ("clips", ("clip_scene_0006_0001",))) in calls
    spawn = next(payload for name, payload in calls if name == "spawn")
    assert spawn[2]["retry_targets"] == ("clip_scene_0006_0001",)


def test_retry_allows_unpaid_tail_after_provider_subprocess_success(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "video_generation",
            "target_phase": 6,
            "message": (
                "Pipeline job failed: FAIL: Phase 6 gate contract failed after "
                "subprocess success: deliverable_lanes"
            ),
            "payload": {"failedItems": []},
        },
        calls=calls,
        authorize_error=RuntimeError("clips plan has no payable items"),
    )

    response = client.post("/api/projects/project-a/workers/video_generation/retry")

    assert response.status_code == 200, response.json()
    assert ("authorize_spend", ("clips", None)) in calls
    assert any(name == "spawn" for name, _payload in calls)


def test_retry_of_an_unpaid_worker_records_no_spend(tmp_path: Path) -> None:
    """Only the stages that actually buy provider output take a spend record."""
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        failed_job={
            "job_key": "atom_outline",
            "target_phase": 1,
            "payload": {"failedItems": [{"id": "scene-a"}]},
        },
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/atom_outline/retry")

    assert response.status_code == 200
    assert [name for name, _ in calls if name == "authorize_spend"] == []
    spawn = next(payload for name, payload in calls if name == "spawn")
    assert "retry_targets" not in spawn[2]


# --- Stop has to stop what the button offered to stop ----------------------


def test_stop_cancels_the_entity_reference_render(tmp_path: Path) -> None:
    """Phase 4 is image generation, and Stop was offered for it all along.

    The route used to skip any job with no approval rollback — which is every
    phase-4 job — and answer 200 with an empty list. The button showed
    (`cancellable` is `status == running and target_phase >= 4`), reported
    success, and the reference images kept rendering to completion.
    """
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        active_jobs=[{"job_key": "reference_build", "target_phase": 4, "status": "running"}],
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/cancel")

    assert response.status_code == 200
    assert response.json() == {"cancelled": ["reference_build"]}
    assert ("cancel_queue", "reference_build") in calls


def test_stop_leaves_rows_with_no_resolved_target_phase(tmp_path: Path) -> None:
    """The only rows Stop still skips are the ones with no phase to stop.

    Every real phase is stoppable now (USER_STOPPABLE_MIN_TARGET_PHASE == 1),
    so the button and the route agree by covering everything. A row whose
    `target_phase` never resolved is not a phase the user can reason about;
    skipping it keeps the route from acting on a shape it cannot roll back or
    describe.
    """
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        active_jobs=[{"job_key": "unknown_phase", "target_phase": 0, "status": "running"}],
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/cancel")

    assert response.json() == {"cancelled": []}
    assert not any(name == "cancel_queue" for name, _ in calls)


def test_stop_covers_the_early_phases_it_used_to_hide(tmp_path: Path) -> None:
    """Phases 1-3 are stoppable — the floor used to be 4.

    With the old floor the Studio hid the Stop button entirely for the Story
    Atom outline and preproduction, which also made the bridge fallback
    unreachable for them: that fallback only fires from the button the gate had
    already hidden. A long outline that had gone wrong could only be waited out.
    """
    for phase, job_key in ((1, "atom_outline"), (2, "preproduction_build"), (3, "preproduction_build")):
        calls: list[tuple[str, Any]] = []
        client = _client_for(
            tmp_path / f"project-early-{job_key}-{phase}",
            active_jobs=[{"job_key": job_key, "target_phase": phase, "status": "running"}],
            calls=calls,
        )

        response = client.post("/api/projects/project-a/workers/cancel")

        assert response.json() == {"cancelled": [job_key]}, f"phase {phase} was not stoppable"
        assert ("cancel_queue", job_key) in calls


def test_stopping_one_reference_worker_is_not_a_409(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        jobs_persistence=FakeJobsPersistence(
            {"job_key": "reference_build", "target_phase": 4, "status": "running"}
        ),
        calls=calls,
    )

    response = client.post("/api/workers/reference_build/cancel")

    assert response.status_code == 200
    assert response.json() == {"cancelled": "reference_build"}


def test_the_button_and_the_route_agree_on_every_phase(tmp_path: Path) -> None:
    """The contradiction itself, pinned — through the route, not the predicate.

    `cancellable` in the worker payload and the cancel route's filter have to
    answer the same question. They did not: the payload offered Stop from phase
    4 up while the route acted only where an approval rollback existed, so the
    entity reference render showed a button that returned an empty list.

    Asserting the shared predicate against itself would prove nothing, so this
    drives the route with a real job row per phase.
    """
    for phase, job_key, stoppable in (
        # A row with no resolved target phase is the only skip left.
        (0, "unknown_phase", False),
        (1, "atom_outline", True),
        (2, "preproduction_build", True),
        (3, "preproduction_build", True),
        (4, "reference_build", True),
        (5, "frame_generation", True),
        (6, "video_generation", True),
        # Operation-specific: script authoring is stoppable whatever its phase.
        (2, "script_generation", True),
    ):
        client = _client_for(
            tmp_path / f"project-{job_key}-{phase}",
            active_jobs=[
                {
                    "job_key": job_key,
                    "target_phase": phase,
                    "status": "running",
                    "progress": 0,
                }
            ],
        )

        cancelled = client.post("/api/projects/project-a/workers/cancel").json()["cancelled"]

        assert bool(cancelled) is stoppable, (
            f"{job_key} (phase {phase}) was handled as stoppable={bool(cancelled)}"
        )


def test_a_local_script_generation_job_is_stoppable_below_phase_four(tmp_path: Path) -> None:
    """A local job carries its operation as `id`, and the shared rule reads it.

    Dropping that argument reported local script authoring uncancellable
    everywhere below phase 4, even though the rule allows it at any phase.
    """
    from web.sidecar_worker_payloads import local_project_workers_payload

    job = {
        "id": "script_generation",
        "name": "Script Authoring",
        "status": "running",
        "progress": 10,
        "message": "",
        "targetPhase": 2,
    }

    payload = local_project_workers_payload({"script_generation": job}, "project-a")
    assert payload[0]["cancellable"] is True

    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-local",
        queue_enabled=False,
        ui_jobs={"script_generation": job},
        calls=calls,
    )
    response = client.post("/api/workers/script_generation/cancel")

    assert response.status_code == 200
    assert ("cancel_ui", "script_generation") in calls


def test_local_bulk_stop_reaches_the_entity_reference_render(tmp_path: Path) -> None:
    """The local half of the same fix.

    Under MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION the Studio calls the
    project-wide route, which selects jobs through
    `sidecar_ui_jobs.running_cancellable_jobs`. That still asked "does stopping
    retract an approval", so phase 4 was skipped there long after the queued
    path was fixed — and the client's bridge fallback only writes queue rows,
    leaving the live local render subprocess running.
    """
    jobs = {
        "reference_build": {
            "id": "reference_build",
            "name": "Entity Reference Rendering",
            "status": "running",
            "progress": 40,
            "message": "",
            "targetPhase": 4,
        }
    }
    calls: list[tuple[str, Any]] = []
    client = _client_for(
        tmp_path / "project-local-bulk",
        queue_enabled=False,
        ui_jobs=jobs,
        calls=calls,
    )

    response = client.post("/api/projects/project-a/workers/cancel")

    assert response.json() == {"cancelled": ["reference_build"]}
    assert ("cancel_ui", "reference_build") in calls


def test_retry_targets_drop_package_level_pseudo_identities() -> None:
    """Live take 2, 2026-09-04: `only=("packages",)` rendered 0 of 48 frames."""
    from web.routes.workers import media_retry_target_ids

    assert media_retry_target_ids([{"id": "packages", "kind": "frame", "status": "failed"}]) == ()
    assert media_retry_target_ids(["packages", "stage", ""]) == ()
    assert media_retry_target_ids(
        [{"id": "packages"}, {"id": "frame_scene_0003_0007"}, "frame_scene_0001_0001", {"cid": "frame_scene_0001_0001"}]
    ) == ("frame_scene_0003_0007", "frame_scene_0001_0001")


def test_historical_script_fact_reconciliation_keeps_artifact_tail_retryable(tmp_path):
    from web.routes.workers import _completed_script_has_unfinished_calls
    job = {"job_key": "script_generation", "status": "complete", "payload": {
        "recoveredFromTerminalProducer": True,
        "recoveryReason": "durable_gate_fact_complete", "priorProducerStatus": "error"}, "result": {"recovered": True, "gate_fact": "beats_compiled"}}
    assert _completed_script_has_unfinished_calls(tmp_path, job)
    assert not _completed_script_has_unfinished_calls(tmp_path, dict(job, status="running"))
    assert not _completed_script_has_unfinished_calls(tmp_path, dict(job, job_key="frame_generation"))
    # A later producer success replaces the reconciliation result.
    from unittest.mock import patch
    with patch("pipeline.storyatom.graph_handle.open_story_atom_graph") as graph:
        graph.return_value.ready = False
        assert not _completed_script_has_unfinished_calls(tmp_path, dict(job, result={"complete": True}))
