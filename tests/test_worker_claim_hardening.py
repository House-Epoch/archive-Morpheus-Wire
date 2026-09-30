from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

import pytest

import workers.supabase_pipeline_worker as worker
from persistence import SupabasePersistence, SupabaseSettings
from web.workspace_api import (
    clear_pipeline_invalidations,
    dirty_pipeline_phases,
    mark_pipeline_invalidation,
    save_workspace_state,
)


def _clear_claim_env(monkeypatch) -> None:
    for name in worker._HOSTED_WORKER_ENV_MARKERS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_ALLOW_QUEUE_CLAIMS", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_DENY_QUEUE_CLAIMS", raising=False)


def test_non_hosted_worker_claims_jobs_for_its_origin(monkeypatch) -> None:
    _clear_claim_env(monkeypatch)

    assert worker._queue_claim_block_reason() is None
    assert not worker._local_queue_claims_blocked()


def test_hosted_worker_claims_allowed_without_local_override(monkeypatch) -> None:
    _clear_claim_env(monkeypatch)
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "deployment_1")

    assert worker._queue_claim_block_reason() is None
    assert not worker._local_queue_claims_blocked()


def test_explicit_deny_queue_claims_blocks_any_placement(monkeypatch) -> None:
    _clear_claim_env(monkeypatch)
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "deployment_1")
    monkeypatch.setenv("MORPHEUSWIRE_DENY_QUEUE_CLAIMS", "1")

    assert worker._queue_claim_block_reason() == "queue_claims_explicitly_denied"
    assert worker._local_queue_claims_blocked()


def test_legacy_allow_queue_claim_env_is_not_required(monkeypatch) -> None:
    _clear_claim_env(monkeypatch)
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS", raising=False)

    assert worker._queue_claim_block_reason() is None
    assert not worker._local_queue_claims_blocked()


def test_worker_revision_mismatch_is_detected(monkeypatch) -> None:
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "abc123def456")

    assert worker._job_matches_worker_revision({"payload": {"dispatch_revision": "abc123def456"}})
    assert not worker._job_matches_worker_revision({"payload": {"dispatch_revision": "fed654cba321"}})
    assert worker._job_matches_worker_revision({"payload": {}})
    assert worker._job_matches_worker_revision({"payload": {"dispatch_revision": "dev"}})


def test_claim_records_executing_build_separately_from_dispatch(monkeypatch) -> None:
    from unittest.mock import AsyncMock

    heartbeat = AsyncMock(return_value=True)
    monkeypatch.setattr(worker, "_heartbeat_claimed_job", heartbeat)
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "a609b101a3f8")
    job = {"id": "job", "project_id": "project", "job_key": "production_prepare",
           "payload": {"dispatch_revision": "063534037e13", "worker_build_revision": "old-build"}}
    claimed = asyncio.run(worker._enforce_reclaim_policy_on_claim(object(), job))
    assert claimed["payload"]["worker_build_revision"] == "a609b101a3f8"
    assert claimed["payload"]["dispatch_revision"] == "063534037e13"
    assert heartbeat.await_args.kwargs["payload"]["worker_build_revision"] == "a609b101a3f8"


def test_queued_revision_rescue_claim_is_detected(monkeypatch) -> None:
    monkeypatch.setattr(worker, "WORKER_BUILD_REVISION", "new123")

    job = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "payload": {
            "dispatch_revision": "old123",
            "queued_revision_rescue_claimed_at": "2026-05-24 02:18:10.282237",
        },
    }

    assert worker._is_rescue_claim(job)
    assert not worker._job_matches_worker_revision(job)


def test_storyatom_worker_uses_only_a_persisted_fenced_launch_intent() -> None:
    class FakePersistence:
        def __init__(self, row):
            self.row = row
            self.claim_args = None

        async def claim_storyatom_launch_intent(self, **kwargs):
            self.claim_args = kwargs
            return self.row

    revision = "a" * 64
    row = {
        "id": "intent-id",
        "project_id": "project_123",
        "job_key": "atom_outline",
        "owner_user_id": "owner-id",
        "contract_version": "morpheus.storyatom_launch/v1",
        "input_revision": revision,
        "launch_inputs": {
            "jobKey": "atom_outline", "operation": "atom_outline",
            "targetPhase": 1, "skeletonOnly": True,
        },
    }
    persistence = FakePersistence(row)
    job = {
        "id": "job-id", "worker_name": "worker-a",
        "project_fence_token": "fence-token", "project_fence_version": 3,
        # Mutable queue operation hints deliberately disagree with the durable
        # launch contract; the launch itself comes only from the persisted row.
        "payload": {"storyatom_launch_intent_id": "intent-id", "targetPhase": 6,
                    "skeletonOnly": False},
    }
    claimed = asyncio.run(worker._claim_durable_storyatom_launch_intent(
        persistence, job, project_id="project_123", job_key="atom_outline",
        owner_user_id="owner-id",
    ))
    assert claimed is row
    assert persistence.claim_args == {
        "intent_id": "intent-id", "project_id": "project_123", "job_id": "job-id",
        "worker_name": "worker-a", "fence_token": "fence-token", "fence_version": 3,
    }


def test_storyatom_worker_fails_closed_without_durable_intent_or_fence() -> None:
    class FakePersistence:
        async def claim_storyatom_launch_intent(self, **_kwargs):
            raise AssertionError("no database claim should happen without an intent pointer")

    with pytest.raises(RuntimeError, match="storyatom_launch_intent_missing"):
        asyncio.run(worker._claim_durable_storyatom_launch_intent(
            FakePersistence(), {"payload": {}}, project_id="project_123",
            job_key="atom_outline", owner_user_id="owner-id",
        ))


def test_storyatom_worker_rejects_mutated_durable_launch_shape() -> None:
    class FakePersistence:
        async def claim_storyatom_launch_intent(self, **_kwargs):
            return {
                "id": "intent-id", "project_id": "project_123", "job_key": "atom_outline",
                "owner_user_id": "owner-id", "contract_version": "morpheus.storyatom_launch/v1",
                "input_revision": "a" * 64,
                "launch_inputs": {"operation": "frame_generation", "jobKey": "atom_outline",
                                  "targetPhase": 1, "skeletonOnly": True},
            }

    job = {"id": "job-id", "worker_name": "worker-a", "project_fence_token": "fence-token",
           "project_fence_version": 3, "payload": {"storyatom_launch_intent_id": "intent-id"}}
    with pytest.raises(RuntimeError, match="storyatom_launch_contract_invalid"):
        asyncio.run(worker._claim_durable_storyatom_launch_intent(
            FakePersistence(), job, project_id="project_123", job_key="atom_outline",
            owner_user_id="owner-id",
        ))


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


def test_transient_supabase_5xx_detection() -> None:
    assert worker._is_transient_supabase_error(
        RuntimeError(
            "Supabase request failed after 3 attempts: "
            "POST /rest/v1/morpheuswire_pipeline_jobs -> 521 Cloudflare"
        )
    )
    assert worker._has_transient_supabase_5xx_text(
        "RuntimeError: Supabase request failed: /rpc/claim_morpheuswire_pipeline_job -> 503"
    )
    assert not worker._is_transient_supabase_error(RuntimeError("Replicate prediction failed with 500"))
    assert not worker._has_transient_supabase_5xx_text("Pipeline job failed with exit 1")


def test_recovered_claim_archives_and_clears_active_failure_state() -> None:
    payload = {
        "failure_cause": "provider_transport_timeout",
        "failure_detail": "read timed out",
        "resolutionAction": "automatic_checkpoint_retry",
        "provider_transport_timeout_retry_count": 1,
        "recovery": {
            "strategy": "checkpoint_retry",
            "reason": "provider_transport_timeout",
            "checkpointPreserved": True,
        },
        "recoveryPolicy": {
            "strategy": "checkpoint_retry",
            "automaticAttemptsUsed": 1,
            "automaticAttemptLimit": 2,
        },
        "circuit_breaker": {"same_count": 1},
    }

    recovered = worker._payload_for_recovered_claim(
        payload,
        recovered_at="2026-08-29T09:00:00+00:00",
        worker_name="worker:new",
    )

    assert "failure_cause" not in recovered
    assert "failure_detail" not in recovered
    assert "resolutionAction" not in recovered
    assert "recovery" not in recovered
    assert "recoveryPolicy" not in recovered
    assert recovered["provider_transport_timeout_retry_count"] == 1
    assert recovered["circuit_breaker"] == {"same_count": 1}
    assert recovered["last_recovery"]["failureCause"] == "provider_transport_timeout"
    assert recovered["last_recovery"]["recovery"]["checkpointPreserved"] is True
    assert recovered["recovery_history"] == [recovered["last_recovery"]]


def test_recovery_history_is_bounded_and_clean_claim_is_unchanged() -> None:
    clean = {"correlation_id": "cid-1"}
    assert worker._payload_for_recovered_claim(
        clean,
        recovered_at="2026-08-29T09:00:00+00:00",
        worker_name="worker:new",
    ) == clean

    payload = {
        "failure_cause": "supabase_timeout",
        "recovery_history": [
            {"failureCause": f"old-{index}"}
            for index in range(worker._RECOVERY_HISTORY_LIMIT + 3)
        ],
    }
    recovered = worker._payload_for_recovered_claim(
        payload,
        recovered_at="2026-08-29T09:01:00+00:00",
        worker_name="worker:new",
    )

    assert len(recovered["recovery_history"]) == worker._RECOVERY_HISTORY_LIMIT
    assert recovered["recovery_history"][-1]["failureCause"] == "supabase_timeout"


def test_transient_supabase_retry_eventually_succeeds(monkeypatch) -> None:
    attempts = {"count": 0}
    monkeypatch.setattr(worker, "WORKER_SUPABASE_TRANSIENT_RETRIES", 3)
    monkeypatch.setattr(worker, "WORKER_SUPABASE_TRANSIENT_BASE_DELAY_SECONDS", 0)
    monkeypatch.setattr(worker, "WORKER_SUPABASE_TRANSIENT_MAX_DELAY_SECONDS", 0)

    async def flaky_call():
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError(
                "Supabase request failed: POST /rpc/claim_morpheuswire_pipeline_job -> 521"
            )
        return {"ok": True}

    result = asyncio.run(
        worker._with_transient_supabase_retry(
            flaky_call,
            operation_name="claim_pipeline_job",
        )
    )

    assert result == {"ok": True}
    assert attempts["count"] == 3


def test_transient_supabase_requeue_updates_job(monkeypatch) -> None:
    monkeypatch.setattr(worker, "WORKER_SUPABASE_TRANSIENT_RETRIES", 1)

    class FakePersistence:
        def __init__(self) -> None:
            self.updates = []
            self.events = []

        async def update_pipeline_job(self, **kwargs):
            self.updates.append(kwargs)
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            self.events.append(kwargs)

    persistence = FakePersistence()
    job = {
        "project_id": "project_1",
        "job_key": "video_generation",
        "target_phase": 6,
        "owner_user_id": "user_1",
        "owner_email": "tester@example.com",
    }

    requeued = asyncio.run(
        worker._requeue_transient_supabase_job(
            persistence,
            job,
            project_id="project_1",
            job_key="video_generation",
            target_phase=6,
            active_phase=6,
            progress=42,
            payload={"dispatch_revision": "oldrev"},
            reason="phase_6_worker_transient_supabase_5xx",
            error_summary="Supabase request failed -> 521 Cloudflare",
        )
    )

    assert requeued
    assert persistence.updates[0]["status"] == "queued"
    assert persistence.updates[0]["progress"] == 42
    assert persistence.updates[0]["worker_name"] is None
    assert persistence.updates[0]["payload"]["dispatch_revision"] == "oldrev"
    assert persistence.updates[0]["payload"]["dispatch_revision_pin_released"] is True
    assert persistence.updates[0]["payload"]["transient_supabase_retry"] is True
    assert persistence.updates[0]["payload"]["recovery"]["strategy"] == "checkpoint_retry"
    assert persistence.events[0]["event"] == "worker_transient_supabase_requeued"

    provider_persistence = FakePersistence()
    provider_requeued = asyncio.run(
        worker._requeue_transient_supabase_job(
            provider_persistence,
            job,
            project_id="project_1",
            job_key="video_generation",
            target_phase=6,
            active_phase=6,
            progress=42,
            payload={},
            reason="provider_transport_timeout",
            error_summary="provider read timeout",
        )
    )

    assert provider_requeued
    provider_payload = provider_persistence.updates[0]["payload"]
    assert "transient_supabase_retry" not in provider_payload
    assert provider_payload["recovery"]["reason"] == "provider_transport_timeout"
    assert provider_persistence.events[0]["event"] == "worker_checkpoint_recovery_requeued"


def test_checkpoint_requeue_persists_storyatom_retry_marker_before_release(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(worker, "WORKER_SUPABASE_TRANSIENT_RETRIES", 1)

    class FakePersistence:
        def __init__(self) -> None:
            self.actions = []

        async def ensure_asset_synced(self, project_dir, rel_path, **kwargs):
            self.actions.append(("sync", rel_path, kwargs["local_path"].read_text()))
            return {"logical_path": rel_path}

        async def update_pipeline_job(self, **kwargs):
            self.actions.append(("transition", kwargs["status"]))
            return kwargs

        async def append_pipeline_event(self, **kwargs):
            self.actions.append(("event", kwargs["event"]))

    marker = (
        tmp_path
        / "story_atom"
        / "sandbox"
        / ".morpheuswire_retry_checkpoint.json"
    )
    marker.parent.mkdir(parents=True)
    marker.write_text('{"remainingWaves":["3"]}', encoding="utf-8")
    persistence = FakePersistence()
    job = {
        "project_id": "project_1",
        "job_key": "atom_outline",
        "target_phase": 1,
        "owner_user_id": "user_1",
        "owner_email": "tester@example.com",
    }

    requeued = asyncio.run(
        worker._requeue_transient_supabase_job(
            persistence,
            job,
            project_id="project_1",
            job_key="atom_outline",
            target_phase=1,
            active_phase=1,
            payload={"storyatom_timeout_retry_count": 1},
            reason="storyatom_timeout",
            error_summary="deadline",
            project_dir=tmp_path,
        )
    )

    assert requeued
    assert persistence.actions[0][:2] == (
        "sync",
        "story_atom/sandbox/.morpheuswire_retry_checkpoint.json",
    )
    assert persistence.actions[1] == ("transition", "queued")


def test_checkpoint_requeue_fails_closed_when_marker_cannot_persist(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(worker, "WORKER_SUPABASE_TRANSIENT_RETRIES", 1)

    class FakePersistence:
        def __init__(self) -> None:
            self.transitioned = False

        async def ensure_asset_synced(self, *_args, **_kwargs):
            raise RuntimeError("storage unavailable")

        async def update_pipeline_job(self, **_kwargs):
            self.transitioned = True

    marker = tmp_path / ".morpheuswire_retry_checkpoint.json"
    marker.write_text('{"remainingWaves":["3"]}', encoding="utf-8")
    persistence = FakePersistence()

    requeued = asyncio.run(
        worker._requeue_transient_supabase_job(
            persistence,
            {"project_id": "project_1", "job_key": "atom_outline"},
            project_id="project_1",
            job_key="atom_outline",
            target_phase=1,
            reason="storyatom_timeout",
            error_summary="deadline",
            project_dir=tmp_path,
        )
    )

    assert not requeued
    assert not persistence.transitioned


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
    # Pin is cleared so any current worker can re-claim (not re-pinned to
    # the unreachable web deploy revision that triggered the thrash).
    assert "required_worker_revision" not in persistence.updates[0]["payload"]
    assert persistence.updates[0]["payload"]["dispatch_revision"] == "new456"
    assert persistence.updates[0]["payload"]["dispatch_revision_pin_released"] is True
    assert persistence.updates[0]["payload"]["cleared_dispatch_revision"] == "new456"
    assert persistence.updates[0]["payload"]["wait_reason"] == "stale_revision_cleared"


def test_clear_pipeline_invalidations_at_job_start(tmp_path: Path) -> None:
    """Dirty phases <= target_phase must be cleared when a job starts so
    `pipeline_runtime_progress` reports the target phase instead of snapping
    back to the earliest dirty phase (Orchids Gambit bug, 2026-05-08)."""
    project_dir = tmp_path / "orchids_test"
    project_dir.mkdir()
    logs_dir = project_dir / "logs"
    logs_dir.mkdir()

    # Seed workspace state with dirty phases 4, 5, 6 (simulating the Orchids state)
    save_workspace_state(
        project_dir,
        {
            "approvals": {},
            "changeRequests": [],
            "reviewEntityChanges": [],
            "pipelineInvalidations": {
                "phase_4": {
                    "phase": 4,
                    "dirtyAt": datetime.now(timezone.utc).isoformat(),
                    "reason": "creative_output_updated",
                    "source": "morpheus_manifest_edit",
                    "subjectType": "file",
                    "subjectId": "creative_output/manifest.md",
                },
                "phase_5": {
                    "phase": 5,
                    "dirtyAt": datetime.now(timezone.utc).isoformat(),
                    "reason": "stopped_by_user",
                    "source": "frame_generation",
                    "subjectType": "workflow",
                    "subjectId": "frame_generation",
                },
                "phase_6": {
                    "phase": 6,
                    "dirtyAt": datetime.now(timezone.utc).isoformat(),
                    "reason": "stopped_by_user",
                    "source": "frame_generation",
                    "subjectType": "workflow",
                    "subjectId": "frame_generation",
                },
            },
        },
    )

    assert dirty_pipeline_phases(project_dir) == [4, 5, 6]

    # Simulate the start-of-job clear for a phase-6 video_generation job
    clear_pipeline_invalidations(project_dir, *range(1, 7))

    # Phases 1-6 should be cleared; phase 7 was never dirty
    assert dirty_pipeline_phases(project_dir) == []
