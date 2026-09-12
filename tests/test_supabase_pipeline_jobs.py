import asyncio
import pytest

from persistence.pipeline_jobs import PipelineJobs, _current_service_build_revision
from persistence import SupabasePersistence, SupabaseSettings


def _client_with_captured_upserts():
    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )
    captured = []

    async def fake_upsert(table, row, on_conflict=None):
        captured.append(row)
        return [row]

    async def fake_owner(project_id):
        return {}

    async def fake_select(*args, **kwargs):
        return []

    client.upsert_rows = fake_upsert
    client.select_rows = fake_select
    client._project_owner_fallback = fake_owner
    return client, captured


def test_running_job_update_does_not_clear_existing_cancel_request():
    client, captured = _client_with_captured_upserts()
    assert isinstance(client, PipelineJobs)

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="preproduction_build",
            status="running",
            progress=31,
            message="Building narrative graph...",
            active_phase=3,
            target_phase=3,
            worker_name="worker",
        )
    )

    assert "cancel_requested" not in captured[0]
    assert "payload" not in captured[0]


def test_terminal_job_update_writes_explicit_cancel_state():
    client, captured = _client_with_captured_upserts()

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="preproduction_build",
            status="error",
            progress=100,
            message="Stopped by user",
            active_phase=3,
            target_phase=3,
            cancel_requested=True,
            worker_name="worker",
        )
    )

    assert captured[0]["cancel_requested"] is True


def test_queued_job_does_not_implicitly_clear_cancel_requested():
    """Stuck-watchdog requeues used to stamp cancel_requested=False and
    force-resume a job the user had just paused."""
    client, captured = _client_with_captured_upserts()

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="video_generation",
            status="queued",
            progress=40,
            message="Recovered stalled job",
            active_phase=6,
            target_phase=6,
        )
    )

    assert "cancel_requested" not in captured[0]


def test_queued_write_over_user_pause_stays_paused():
    client, captured = _client_with_captured_upserts()

    async def fake_select(*args, **kwargs):
        return [
            {
                "status": "cancel_requested",
                "cancel_requested": True,
                "payload": {"cancelRequested": True},
            }
        ]

    client.select_rows = fake_select

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="video_generation",
            status="queued",
            progress=40,
            message="Recovered stalled job",
            active_phase=6,
            target_phase=6,
            payload={"stuck_requeue_reason": "semantic_progress_heartbeat_stale"},
        )
    )

    row = captured[0]
    assert row["status"] == "error"
    assert row["cancel_requested"] is True
    assert row["payload"]["cancelRequested"] is True
    assert row["completed_at"] is not None
    assert row.get("attempt_count") != 0 or "attempt_count" not in row


def test_explicit_resume_still_clears_cancel_requested():
    client, captured = _client_with_captured_upserts()

    async def fake_select(*args, **kwargs):
        return [
            {
                "status": "error",
                "cancel_requested": True,
                "payload": {"cancelRequested": True},
            }
        ]

    client.select_rows = fake_select

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="video_generation",
            status="queued",
            progress=0,
            message="Resumed by user",
            active_phase=6,
            target_phase=6,
            cancel_requested=False,
            payload={"cancelRequested": False},
        )
    )

    row = captured[0]
    assert row["status"] == "queued"
    assert row["cancel_requested"] is False


def test_queued_job_stamps_current_dispatch_revision(monkeypatch):
    client, captured = _client_with_captured_upserts()
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "abcdef1234567890")

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="frame_generation",
            status="queued",
            progress=0,
            message="Queued",
            active_phase=5,
            target_phase=5,
        )
    )

    assert captured[0]["payload"]["dispatch_revision"] == "abcdef123456"


def test_service_build_revision_ignores_railway_deployment_id(monkeypatch):
    # Deployment IDs differ per Railway service and must not be used as the
    # shared web/worker dispatch pin (claim→stale-release thrash).
    for name in (
        "MORPHEUSWIRE_BUILD_REVISION",
        "RAILWAY_GIT_COMMIT_SHA",
        "GIT_COMMIT_SHA",
        "SOURCE_COMMIT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "deployment-abcdef123456")

    assert _current_service_build_revision() == "dev"


def test_queued_job_preserves_explicit_dispatch_revision(monkeypatch):
    client, captured = _client_with_captured_upserts()
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "abcdef1234567890")

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="frame_generation",
            status="queued",
            progress=0,
            message="Queued",
            active_phase=5,
            target_phase=5,
            payload={"dispatch_revision": "customrev0000"},
        )
    )

    assert captured[0]["payload"]["dispatch_revision"] == "customrev0000"


def test_queued_job_clear_revision_marker_drops_pin(monkeypatch):
    """Shutdown requeue must not leave the dying worker's pin on the row."""
    client, captured = _client_with_captured_upserts()
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "abcdef1234567890")

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="preproduction_build",
            status="queued",
            progress=0,
            message="Interrupted by shutdown",
            active_phase=3,
            target_phase=3,
            payload={
                "dispatch_revision": "oldrevdead00",
                "required_worker_revision": "oldrevdead00",
                "_clear_dispatch_revision_metadata": True,
                "worker_origin": "deploy-hermetic-v2",
            },
        )
    )

    payload = captured[0]["payload"]
    assert payload["dispatch_revision"] == "oldrevdead00"
    assert payload["dispatch_revision_pin_released"] is True
    assert "required_worker_revision" not in payload
    assert "_clear_dispatch_revision_metadata" not in payload
    assert payload.get("worker_origin") == "deploy-hermetic-v2"


def test_running_job_payload_preserves_dispatch_metadata():
    client, captured = _client_with_captured_upserts()

    async def fake_select(*args, **kwargs):
        return [
            {
                "payload": {
                    "correlation_id": "cid-123",
                    "dispatch_revision": "abcdef123456",
                    "target_frames": ["f_008", "f_009", "f_010"],
                    "worker_origin": "deploy-hermetic-v2",
                    "operator_patch": "orchids_manifest_first_lin_downstairs_f008_f010",
                    "rebuild_source": "creative_output/manifest.md",
                    "forcePhase6Regeneration": True,
                    "target_media_style": "new_digital_anime",
                    "media_style_mutation_state": "committed",
                    "media_style_mutation_committed": True,
                    "committed_media_style": "new_digital_anime",
                    "media_style_mutation_production_revision": 12,
                }
            }
        ]

    client.select_rows = fake_select

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="frame_generation",
            status="running",
            progress=42,
            message="Generating final frames",
            active_phase=5,
            target_phase=5,
            payload={
                "subStage": "generate f_010",
                "workerOrigin": "deploy-hermetic-v2",
            },
            worker_name="worker",
        )
    )

    payload = captured[0]["payload"]
    assert payload["subStage"] == "generate f_010"
    assert payload["workerOrigin"] == "deploy-hermetic-v2"
    assert payload["dispatch_revision"] == "abcdef123456"
    assert payload["target_frames"] == ["f_008", "f_009", "f_010"]
    assert payload["operator_patch"] == "orchids_manifest_first_lin_downstairs_f008_f010"
    assert payload["target_media_style"] == "new_digital_anime"
    assert payload["media_style_mutation_state"] == "committed"
    assert payload["media_style_mutation_committed"] is True
    assert payload["committed_media_style"] == "new_digital_anime"
    assert payload["media_style_mutation_production_revision"] == 12
    assert payload["rebuild_source"] == "creative_output/manifest.md"
    assert payload["forcePhase6Regeneration"] is True


def test_fresh_media_style_payload_overrides_historical_recovery_journal():
    client, captured = _client_with_captured_upserts()

    async def fake_select(*args, **kwargs):
        return [
            {
                "payload": {
                    "target_media_style": "claymation",
                    "media_style_mutation_id": "00000000-0000-0000-0000-000000000111",
                    "media_style_mutation_journal": "old/journal.json",
                    "source_media_style": "classic",
                    "media_style_mutation_mode": "restore",
                    "media_style_mutation_rollback": "complete",
                }
            }
        ]

    client.select_rows = fake_select
    new_id = "00000000-0000-0000-0000-000000000222"
    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="media_restyle",
            status="queued",
            progress=0,
            message="Queued a fresh media-style mutation",
            active_phase=6,
            target_phase=6,
            payload={
                "target_media_style": "new_digital_anime",
                "media_style_mutation_id": new_id,
                "media_style_mutation_journal": None,
                "source_media_style": None,
                "media_style_mutation_mode": None,
                "media_style_mutation_rollback": None,
            },
        )
    )

    payload = captured[0]["payload"]
    assert payload["target_media_style"] == "new_digital_anime"
    assert payload["media_style_mutation_id"] == new_id
    assert payload["media_style_mutation_journal"] is None
    assert payload["source_media_style"] is None
    assert payload["media_style_mutation_mode"] is None
    assert payload["media_style_mutation_rollback"] is None


def test_running_job_payload_can_explicitly_clear_dispatch_metadata():
    client, captured = _client_with_captured_upserts()

    async def fake_select(*args, **kwargs):
        return [
            {
                "payload": {
                    "correlation_id": "cid-123",
                    "dispatch_revision": "deadbeef1234",
                    "required_worker_revision": "deadbeef1234",
                    "worker_origin": "deploy-hermetic-v2",
                }
            }
        ]

    client.select_rows = fake_select

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="reference_build",
            status="running",
            progress=43,
            message="Generating references",
            active_phase=4,
            target_phase=4,
            payload={
                "_clear_dispatch_revision_metadata": True,
                "rescue_claim_at": "2026-05-24T02:20:00+00:00",
                "worker_origin": "deploy-hermetic-v2",
            },
            worker_name="worker",
        )
    )

    payload = captured[0]["payload"]
    assert "_clear_dispatch_revision_metadata" not in payload
    assert payload["dispatch_revision"] == "deadbeef1234"
    assert payload["dispatch_revision_pin_released"] is True
    assert "required_worker_revision" not in payload
    assert payload["correlation_id"] == "cid-123"
    assert payload["worker_origin"] == "deploy-hermetic-v2"


@pytest.mark.parametrize('incoming_build', [None, '', 'stale-payload-build'])
def test_running_heartbeat_preserves_reclaim_policy_payload_keys(incoming_build):
    """W5 regression: the 2s heartbeat payload replacement must not wipe
    last_claim_at / circuit_breaker / attempt bookkeeping, or the worker's
    exponential reclaim backoff (_is_backoff_elapsed) fails open."""
    client, captured = _client_with_captured_upserts()

    async def fake_select(*args, **kwargs):
        return [
            {
                "payload": {
                    "attempt_count": 3,
                    "last_claim_at": "2026-06-10T01:02:03+00:00",
                    "last_worker_host": "pod-a",
                    "last_worker_name": "worker:pod-a",
                    "worker_build_revision": "a609b101a3f8",
                    "web_build_revision": "063534037e13",
                    "circuit_breaker": {"same_count": 2, "signature": "sig"},
                    "failure_cause": "worker_exception",
                    "prior_failure_cause": "phase_failed",
                }
            }
        ]

    client.select_rows = fake_select

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="frame_generation",
            status="running",
            progress=42,
            message="Generating final frames",
            active_phase=5,
            target_phase=5,
            payload={"subStage": "generate f_010", "worker_build_revision": incoming_build,
                     "web_build_revision": ""},
            worker_name="worker",
        )
    )

    payload = captured[0]["payload"]
    assert payload["attempt_count"] == 3
    assert payload["last_claim_at"] == "2026-06-10T01:02:03+00:00"
    assert payload["last_worker_host"] == "pod-a"
    assert payload["last_worker_name"] == "worker:pod-a"
    assert payload["worker_build_revision"] == "a609b101a3f8"
    assert payload["web_build_revision"] == "063534037e13"
    assert payload["circuit_breaker"] == {"same_count": 2, "signature": "sig"}
    assert payload["failure_cause"] == "worker_exception"
    assert payload["prior_failure_cause"] == "phase_failed"


def test_queued_reset_still_clears_dead_letter_keys():
    """The status='queued' reset path must keep clearing dead-letter context
    even though those keys are now in the heartbeat-preservation set."""
    client, captured = _client_with_captured_upserts()

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="frame_generation",
            status="queued",
            progress=0,
            message="Queued",
            active_phase=5,
            target_phase=5,
            payload={
                "dead_lettered": True,
                "dead_lettered_at": "2026-06-09T00:00:00+00:00",
                "dead_lettered_by": "worker:pod-a",
                "prior_failure_cause": "phase_failed",
            },
        )
    )

    payload = captured[0]["payload"]
    assert "dead_lettered" not in payload
    assert "dead_lettered_at" not in payload
    assert "dead_lettered_by" not in payload
    assert "prior_failure_cause" not in payload


def _client_with_existing_payload(existing_payload):
    client, captured = _client_with_captured_upserts()

    async def fake_select(*args, **kwargs):
        return [{"payload": dict(existing_payload)}]

    client.select_rows = fake_select
    return client, captured


def test_queued_requeue_preserves_payload_metadata():
    """A requeue used to REPLACE the payload wholesale, so every stall
    recovery reset attempt/circuit-breaker/stuck-recovery bookkeeping and the
    correlation history — the next failure then looked like a first failure."""
    client, captured = _client_with_existing_payload(
        {
            "correlation_id": "cid-123",
            "attempt_count": 3,
            "last_claim_at": "2026-06-10T01:02:03+00:00",
            "last_worker_name": "worker:pod-a",
            "circuit_breaker": {"same_count": 2, "signature": "sig"},
            "stuckRecoveryCount": 2,
            "stuckRecoveryLimit": 3,
            "worker_origin": "railway-dev",
            "target_frames": ["f_008"],
        }
    )

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="frame_generation",
            status="queued",
            progress=0,
            message="Recovered stale worker claim",
            active_phase=5,
            target_phase=5,
            payload={"stuck_requeue_reason": "no_progress"},
        )
    )

    payload = captured[0]["payload"]
    assert payload["stuck_requeue_reason"] == "no_progress"
    assert payload["correlation_id"] == "cid-123"
    assert payload["attempt_count"] == 3
    assert payload["last_claim_at"] == "2026-06-10T01:02:03+00:00"
    assert payload["last_worker_name"] == "worker:pod-a"
    assert payload["circuit_breaker"] == {"same_count": 2, "signature": "sig"}
    assert payload["stuckRecoveryCount"] == 2
    assert payload["stuckRecoveryLimit"] == 3
    assert payload["worker_origin"] == "railway-dev"
    assert payload["target_frames"] == ["f_008"]
    # The column-level reset is the authoritative attempt counter and must
    # still fire so a requeue is a genuine fresh claim.
    assert captured[0]["attempt_count"] == 0
    assert captured[0]["next_eligible_at"] is None
    assert captured[0]["started_at"] is None
    assert captured[0]["completed_at"] is None


def test_queued_requeue_still_clears_dead_letter_context_from_existing_row():
    """Preservation must not resurrect dead-letter state off the stored row —
    a requeue is exactly the operator action that clears it."""
    client, captured = _client_with_existing_payload(
        {
            "dead_lettered": True,
            "dead_lettered_at": "2026-06-09T00:00:00+00:00",
            "dead_lettered_by": "worker:pod-a",
            "prior_failure_cause": "phase_failed",
            "correlation_id": "cid-123",
        }
    )

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="frame_generation",
            status="queued",
            progress=0,
            message="Queued",
            active_phase=5,
            target_phase=5,
            payload={},
        )
    )

    payload = captured[0]["payload"]
    assert "dead_lettered" not in payload
    assert "dead_lettered_at" not in payload
    assert "dead_lettered_by" not in payload
    assert "prior_failure_cause" not in payload
    assert payload["correlation_id"] == "cid-123"


def test_queued_requeue_does_not_resurrect_stripped_dispatch_revision(monkeypatch):
    """Recovery paths call _clear_dispatch_revision_metadata to drop a dead
    deploy's build pin. Preserving that key off the stored row would put the
    pin straight back and leave the row permanently unclaimable."""
    client, captured = _client_with_existing_payload(
        {
            "dispatch_revision": "oldrevdead00",
            "required_worker_revision": "oldrevdead00",
            "correlation_id": "cid-123",
        }
    )
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "abcdef1234567890")

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="frame_generation",
            status="queued",
            progress=0,
            message="Recovered stale worker claim",
            active_phase=5,
            target_phase=5,
            payload={"stale_requeue_reason": "running_without_worker_heartbeat"},
        )
    )

    payload = captured[0]["payload"]
    assert payload["dispatch_revision"] == "abcdef123456"
    assert "required_worker_revision" not in payload
    assert payload["correlation_id"] == "cid-123"


def _client_with_captured_patches(*, patch_result):
    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )
    captured = []

    async def fake_update_rows(table, *args, payload=None, filters=None):
        if args and payload is None:
            payload = args[0]
        if payload is None or filters is None:
            raise TypeError("payload and filters required")
        captured.append({"table": table, "payload": payload, "filters": filters})
        return list(patch_result)

    async def fake_select(*args, **kwargs):
        return []

    client.update_rows = fake_update_rows
    client.select_rows = fake_select
    return client, captured


def test_update_pipeline_job_if_owned_patches_with_ownership_filters():
    """W1 regression: the running heartbeat must be a filtered PATCH on
    worker_name + status='running', not a blind upsert."""
    client, captured = _client_with_captured_patches(patch_result=[{"job_key": "frame_generation"}])

    owned = asyncio.run(
        client.update_pipeline_job_if_owned(
            project_id="project_1",
            job_key="frame_generation",
            worker_name="worker:pod-a",
            status="running",
            progress=42,
            message="Generating final frames",
            active_phase=5,
            target_phase=5,
            payload={"subStage": "generate f_010"},
        )
    )

    assert owned is True
    patch = captured[0]
    assert patch["filters"]["project_id"] == "eq.project_1"
    assert patch["filters"]["job_key"] == "eq.frame_generation"
    assert patch["filters"]["status"] == "eq.running"
    assert patch["filters"]["worker_name"] == "eq.worker:pod-a"
    assert patch["payload"]["progress"] == 42
    assert patch["payload"]["payload"]["subStage"] == "generate f_010"
    # A conditional update must never insert/transition the row.
    assert "status" not in patch["payload"]
    assert "worker_name" not in patch["payload"]


def test_update_pipeline_job_if_owned_reports_ownership_loss():
    """0 rows matched == ownership lost; the caller must stop the local run."""
    client, captured = _client_with_captured_patches(patch_result=[])

    owned = asyncio.run(
        client.update_pipeline_job_if_owned(
            project_id="project_1",
            job_key="frame_generation",
            worker_name="worker:pod-a",
            status="running",
            progress=42,
            message="Generating final frames",
        )
    )

    assert owned is False
    assert captured  # the PATCH was attempted, but matched nothing


def test_update_pipeline_job_if_owned_unclaimed_uses_null_filter():
    """W4 regression: the post-requeue recovery heartbeat only writes while
    the row is still queued AND unclaimed (worker_name IS NULL)."""
    client, captured = _client_with_captured_patches(patch_result=[])

    owned = asyncio.run(
        client.update_pipeline_job_if_owned(
            project_id="project_1",
            job_key="frame_generation",
            worker_name=None,
            status="queued",
            progress=41,
            message="Saving checkpoint after stalled-job recovery",
        )
    )

    assert owned is False
    assert captured[0]["filters"]["worker_name"] == "is.null"
    assert captured[0]["filters"]["status"] == "eq.queued"


def test_prelaunch_terminal_publication_uses_token_version_rpc():
    client, _captured = _client_with_captured_upserts()
    calls: list[tuple[str, dict]] = []

    async def fake_rpc(name, payload):
        calls.append((name, payload))
        return True

    client.rpc = fake_rpc
    transitioned = asyncio.run(
        client.transition_project_prelaunch_if_owned(
            "project_1",
            "frame_generation",
            lease_token="00000000-0000-0000-0000-000000000111",
            fence_version=9,
            status="queued",
            progress=30,
            message="Queued after review updates",
            active_phase=5,
            target_phase=5,
            cancel_requested=False,
            payload={"prelaunchPending": False},
            attempt_count=0,
            next_eligible_at=None,
            expected_authoring_revision="rev-b",
            retry_scope_revision=None,
        )
    )

    assert transitioned is True
    name, payload = calls[0]
    assert name == "transition_morpheuswire_project_prelaunch"
    assert payload["p_lease_token"] == "00000000-0000-0000-0000-000000000111"
    assert payload["p_fence_version"] == 9
    assert payload["p_expected_authoring_revision"] == "rev-b"
