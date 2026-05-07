from __future__ import annotations

import asyncio

import server


def test_untagged_queue_rows_match_deploy_hermetic_worker(monkeypatch) -> None:
    monkeypatch.delenv("SCREENWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.delenv("SCREENWIRE_LOCAL_DEV", raising=False)

    assert server._resolve_worker_origin() == "deploy-hermetic-v2"
    assert server._queue_job_matches_current_worker_origin({"payload": {}})
    assert server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "deploy"}})
    assert server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "deploy-hermetic-v2"}})
    assert server._queue_job_matches_current_worker_origin({"payload": {"workerOrigin": "deploy-hermetic-v2"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "local-dev"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"workerOrigin": "local-dev"}})


def test_local_dev_queue_origin_stays_isolated(monkeypatch) -> None:
    monkeypatch.setenv("SCREENWIRE_WORKER_ORIGIN", "local-dev")

    assert server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "local-dev"}})
    assert server._queue_job_matches_current_worker_origin({"payload": {"workerOrigin": "local-dev"}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {}})
    assert not server._queue_job_matches_current_worker_origin({"payload": {"worker_origin": "deploy-hermetic-v2"}})


def test_project_worker_payload_filters_foreign_origin_rows(monkeypatch) -> None:
    monkeypatch.delenv("SCREENWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.delenv("SCREENWIRE_LOCAL_DEV", raising=False)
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
                    "payload": {"worker_origin": "deploy-hermetic-v2"},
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

        async def select_rows(self, table, *, filters):
            assert table == server.SCREENWIRE_PIPELINE_JOBS_TABLE
            if filters.get("status") == "eq.running":
                return [
                    {"id": "deploy-row", "created_at": "2026-05-06T00:00:00+00:00", "payload": {"worker_origin": "deploy-hermetic-v2"}},
                    {"id": "local-running-row", "created_at": "2026-05-06T00:00:01+00:00", "payload": {"worker_origin": "local-dev"}},
                ]
            return [
                {"id": "local-row", "created_at": "2026-05-06T00:00:01+00:00", "payload": {"worker_origin": "local-dev"}},
            ]

    monkeypatch.setattr(server, "get_supabase_persistence", lambda _client: FakePersistence())

    workers = asyncio.run(server._project_workers_payload_async("project_1"))

    assert [worker["id"] for worker in workers] == ["frame_generation"]
    assert workers[0]["queuePosition"] is None
