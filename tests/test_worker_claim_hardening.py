from __future__ import annotations

import asyncio

import workers.supabase_pipeline_worker as worker
from supabase_persistence import SupabasePersistence, SupabaseSettings


def _clear_claim_env(monkeypatch) -> None:
    for name in worker._HOSTED_WORKER_ENV_MARKERS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("SCREENWIRE_LOCAL_DEV", raising=False)
    monkeypatch.delenv("SCREENWIRE_ALLOW_QUEUE_CLAIMS", raising=False)
    monkeypatch.delenv("SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS", raising=False)


def test_non_hosted_worker_claims_blocked_without_explicit_override(monkeypatch) -> None:
    _clear_claim_env(monkeypatch)

    assert worker._queue_claim_block_reason() == "non_hosted_runtime_requires_explicit_queue_claims"
    assert worker._local_queue_claims_blocked()


def test_hosted_worker_claims_allowed_without_local_override(monkeypatch) -> None:
    _clear_claim_env(monkeypatch)
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "deployment_1")

    assert worker._queue_claim_block_reason() is None
    assert not worker._local_queue_claims_blocked()


def test_explicit_queue_claim_override_allows_non_hosted_worker(monkeypatch) -> None:
    _clear_claim_env(monkeypatch)
    monkeypatch.setenv("SCREENWIRE_ALLOW_QUEUE_CLAIMS", "1")

    assert worker._queue_claim_block_reason() is None
    assert not worker._local_queue_claims_blocked()


def test_local_queue_claim_override_remains_supported(monkeypatch) -> None:
    _clear_claim_env(monkeypatch)
    monkeypatch.setenv("SCREENWIRE_LOCAL_DEV", "1")
    monkeypatch.setenv("SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS", "1")

    assert worker._queue_claim_block_reason() is None
    assert not worker._local_queue_claims_blocked()


def test_worker_revision_mismatch_is_detected(monkeypatch) -> None:
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "abc123def456")

    assert worker._job_matches_worker_revision({"payload": {"dispatch_revision": "abc123def456"}})
    assert not worker._job_matches_worker_revision({"payload": {"dispatch_revision": "fed654cba321"}})
    assert worker._job_matches_worker_revision({"payload": {}})
    assert worker._job_matches_worker_revision({"payload": {"dispatch_revision": "dev"}})


def test_claim_pipeline_job_passes_worker_revision() -> None:
    class FakePersistence(SupabasePersistence):
        def __init__(self) -> None:
            super().__init__(
                SupabaseSettings(
                    url="https://example.supabase.co",
                    service_role_key="service-role",
                    asset_bucket="project-assets",
                    export_bucket="project-exports",
                    signed_url_ttl_seconds=3600,
                ),
            )
            self.args = None

        async def rpc(self, function_name, args):  # type: ignore[override]
            self.args = args
            return []

    persistence = FakePersistence()
    asyncio.run(
        persistence.claim_pipeline_job(
            "worker-1",
            worker_origin="deploy-hermetic-v2",
            worker_revision="abcdef1234567890",
        )
    )

    assert persistence.args == {
        "target_worker": "worker-1",
        "p_worker_origin": "deploy-hermetic-v2",
        "p_worker_revision": "abcdef123456",
    }


def test_repeated_failure_alert_threshold(monkeypatch) -> None:
    monkeypatch.setattr(worker, "REPEATED_FAILURE_ALERT_MIN_COUNT", 2)

    assert not worker._should_alert_repeated_failure("", 9)
    assert not worker._should_alert_repeated_failure("sig", 1)
    assert worker._should_alert_repeated_failure("sig", 2)


def test_stale_revision_claim_release_requeues_without_running(monkeypatch) -> None:
    monkeypatch.setattr(worker, "WORKER_NAME", "worker-old")
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "old123")

    class FakePersistence:
        def __init__(self) -> None:
            self.updates = []

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

    persistence = FakePersistence()
    job = {
        "project_id": "project_1",
        "job_key": "frame_generation",
        "status": "running",
        "progress": 42,
        "active_phase": 5,
        "target_phase": 5,
        "payload": {"dispatch_revision": "new456", "worker_origin": "deploy-hermetic-v2"},
        "owner_user_id": "user_1",
        "owner_email": "tester@example.com",
    }

    asyncio.run(worker._release_stale_revision_claim(persistence, job))

    assert persistence.updates[0]["status"] == "queued"
    assert persistence.updates[0]["worker_name"] is None
    assert persistence.updates[0]["payload"]["stale_worker_revision"] == "old123"
    assert persistence.updates[0]["payload"]["required_worker_revision"] == "new456"
