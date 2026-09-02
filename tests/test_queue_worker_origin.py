from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import web.sidecar_app as server


def _stub_assert_project(_pid: str) -> Path:
    return Path(".")


def _with_stubbed_project(monkeypatch) -> None:
    monkeypatch.setattr(server, "_assert_project", _stub_assert_project)
    monkeypatch.setattr(
        server,
        "_worker_runtime",
        replace(server._worker_runtime, assert_project=_stub_assert_project),
    )


_HOSTED_MARKERS = (
    "RAILWAY_DEPLOYMENT_ID",
    "RAILWAY_SERVICE_ID",
    "RAILWAY_SERVICE_NAME",
    "RAILWAY_PROJECT_ID",
    "RAILWAY_ENVIRONMENT_ID",
    "RAILWAY_ENVIRONMENT_NAME",
    "RAILWAY_REPLICA_ID",
    "K_SERVICE",
    "FLY_APP_NAME",
    "RENDER_SERVICE_ID",
    "AWS_EXECUTION_ENV",
)


def test_a_bare_process_never_joins_the_production_lane_by_default(monkeypatch) -> None:
    # Live 2026-09-02: two laptop workers (revision "dev") claimed fifteen of
    # the last forty production jobs because the bare default was the prod lane.
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    for name in _HOSTED_MARKERS:
        monkeypatch.delenv(name, raising=False)

    assert server._resolve_worker_origin() == "local-dev"
    assert not server._queue_job_matches_current_worker_origin({"payload": {}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "railway-prod"}})
    assert server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "local-dev"}})


def test_untagged_queue_rows_match_the_prod_worker(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    for name in _HOSTED_MARKERS:
        monkeypatch.delenv(name, raising=False)
    # A hosted runtime (Railway stamps these on every container) is production.
    monkeypatch.setenv("RAILWAY_SERVICE_NAME", "worker")

    assert server._resolve_worker_origin() == "railway-prod"
    assert server._queue_job_matches_current_worker_origin({"payload": {}})
    assert server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "railway-prod"}})
    assert server._queue_job_matches_current_worker_origin({"payload": {"workerOrigin": "railway-prod"}})
    # Retired lane names are foreign now, so a stale fleet still answering to
    # one of them cannot reach production work.
    assert not server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "deploy"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "deploy-hermetic-v2"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"workerOrigin": "deploy-hermetic-v2"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "local-dev"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"workerOrigin": "local-dev"}})


def test_local_dev_queue_origin_stays_isolated(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_WORKER_ORIGIN", "local-dev")

    assert server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "local-dev"}})
    assert server._queue_job_matches_current_worker_origin({"payload": {"workerOrigin": "local-dev"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "deploy-hermetic-v2"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "railway-prod"}})

def test_project_worker_payload_filters_foreign_origin_rows(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    # the production gateway is a hosted runtime
    monkeypatch.setenv("RAILWAY_SERVICE_NAME", "web")
    monkeypatch.setattr(server, "_local_project_workers_payload", lambda: [])

    class FakePersistence:
        async def list_pipeline_jobs(self, project_id, *, include_terminal=True):
            assert project_id == "project_1"
            assert include_terminal is True
            return [
                {
                    "id": "deploy-row",
                    "project_id": project_id,
                    "job_key": "frame_generation",
                    "status": "running",
                    "target_phase": 5,
                    "active_phase": 5,
                    "progress": 50,
                    "payload": {"worker_origin": "railway-prod"},
                },
                {
                    "id": "local-row",
                    "project_id": project_id,
                    "job_key": "reference_build",
                    "status": "queued",
                    "target_phase": 4,
                    "active_phase": 4,
                    "progress": 25,
                    "payload": {"worker_origin": "local-dev"},
                },
            ]

        async def select_rows(self, table, *, filters, columns="*"):
            assert table in {server.MORPHEUSWIRE_PIPELINE_JOBS_TABLE, server.WORKER_HEALTH_TABLE}
            if table == server.WORKER_HEALTH_TABLE:
                return []
            if filters.get("status") == "eq.running":
                return [
                    {"id": "deploy-row", "created_at": "2026-05-06T00:00:00+00:00", "payload": {"worker_origin": "railway-prod"}},
                    {"id": "local-running-row", "created_at": "2026-05-06T00:00:01+00:00", "payload": {"worker_origin": "local-dev"}},
                ]
            return [
                {"id": "local-row", "created_at": "2026-05-06T00:00:01+00:00", "payload": {"worker_origin": "local-dev"}},
            ]

    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: FakePersistence())
    _with_stubbed_project(monkeypatch)

    workers = asyncio.run(server._project_workers_payload_async("project_1"))

    assert [worker["id"] for worker in workers] == ["frame_generation"]
    assert workers[0]["queuePosition"] is None


def test_queue_positions_respect_parallel_worker_capacity() -> None:
    running_rows = [
        {"id": "running-1", "payload": {"worker_origin": "railway-prod"}},
    ]
    queued_rows = [
        {"id": "queued-1", "payload": {"worker_origin": "railway-prod"}},
        {"id": "queued-2", "payload": {"worker_origin": "railway-prod"}},
        {"id": "queued-3", "payload": {"worker_origin": "railway-prod"}},
        {"id": "queued-4", "payload": {"worker_origin": "railway-prod"}},
    ]

    positions = server._compute_queue_positions(
        running_rows,
        queued_rows,
        worker_capacity=3,
    )

    assert positions == {
        "queued-1": 0,
        "queued-2": 0,
        "queued-3": 1,
        "queued-4": 2,
    }


def test_queued_worker_payload_uses_slot_available_copy() -> None:
    worker = server._supabase_job_to_worker_payload(
        {
            "id": "job-row-1",
            "project_id": "project_1",
            "job_key": "preproduction_build",
            "status": "queued",
            "target_phase": 2,
            "active_phase": 1,
            "progress": 75,
            "payload": {"worker_origin": "railway-prod", "subStage": {"label": "stale"}},
        },
        queue_position=0,
    )

    assert worker["status"] == "queued"
    assert worker["progress"] == 0
    assert worker["queuePosition"] == 0
    assert "worker slot is available" in worker["message"]
    assert worker["subStage"] is None


def test_project_worker_payload_marks_claimable_queued_rows(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    # the production gateway is a hosted runtime
    monkeypatch.setenv("RAILWAY_SERVICE_NAME", "web")
    monkeypatch.setenv("MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS", "4")
    monkeypatch.setattr(server, "_local_project_workers_payload", lambda: [])

    class FakePersistence:
        async def list_pipeline_jobs(self, project_id, *, include_terminal=True):
            return [
                {
                    "id": "target-queued-row",
                    "project_id": project_id,
                    "job_key": "frame_generation",
                    "status": "queued",
                    "target_phase": 5,
                    "active_phase": 5,
                    "progress": 25,
                    "payload": {"worker_origin": "railway-prod"},
                },
            ]

        async def select_rows(self, table, *, filters, columns="*"):
            assert table in {server.MORPHEUSWIRE_PIPELINE_JOBS_TABLE, server.WORKER_HEALTH_TABLE}
            if table == server.WORKER_HEALTH_TABLE:
                return []
            if filters.get("status") == "eq.running":
                return [
                    {"id": "running-row", "created_at": "2026-05-06T00:00:00+00:00", "payload": {"worker_origin": "railway-prod"}},
                ]
            return [
                {"id": "target-queued-row", "created_at": "2026-05-06T00:00:01+00:00", "payload": {"worker_origin": "railway-prod"}},
            ]

    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: FakePersistence())
    _with_stubbed_project(monkeypatch)

    workers = asyncio.run(server._project_workers_payload_async("project_1"))

    assert workers[0]["queuePosition"] == 0
    assert "worker slot is available" in workers[0]["message"]


def test_project_worker_payload_timeout_returns_local_workers(monkeypatch) -> None:
    local = [{"id": "attached", "status": "running"}]
    monkeypatch.setattr(server, "_PROJECT_WORKERS_READ_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(server, "_local_project_workers_payload", lambda: local)

    async def never_returns(*_args, **_kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(
        type(server._worker_runtime),
        "project_workers_payload_async",
        never_returns,
    )

    assert asyncio.run(server._project_workers_payload_async("project_1")) == local


def test_pipeline_catchup_timeout_does_not_block_control_read(monkeypatch) -> None:
    monkeypatch.setattr(server, "_PIPELINE_CATCHUP_READ_TIMEOUT_SECONDS", 0.01)

    async def never_returns(_project_id: str) -> None:
        await asyncio.Event().wait()

    async def no_repair(_project_id: str) -> bool:
        return False

    monkeypatch.setattr(server, "_ensure_pipeline_catchup", never_returns)
    monkeypatch.setattr(server, "_repair_approval_frontier_if_needed", no_repair)

    assert asyncio.run(server._ensure_pipeline_catchup_bounded("project_1")) is None
