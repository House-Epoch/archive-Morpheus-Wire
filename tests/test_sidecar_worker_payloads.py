from __future__ import annotations

from web.sidecar_worker_payloads import (
    configured_worker_queue_capacity,
    filter_superseded_pipeline_error_rows,
    queue_job_matches_worker_origin,
    resolve_worker_origin,
    service_build_revision,
    supabase_job_to_worker_payload,
)


def test_service_build_revision_prefers_explicit_and_truncates(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "1234567890abcdef")
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "railway")

    assert service_build_revision() == "1234567890ab"


def test_service_build_revision_defaults_to_dev(monkeypatch) -> None:
    for name in (
        "MORPHEUSWIRE_BUILD_REVISION",
        "RAILWAY_GIT_COMMIT_SHA",
        "GIT_COMMIT_SHA",
        "SOURCE_COMMIT",
    ):
        monkeypatch.delenv(name, raising=False)

    assert service_build_revision() == "dev"


def test_resolve_worker_origin_prefers_explicit(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_WORKER_ORIGIN", "custom-origin")
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")

    assert resolve_worker_origin() == "custom-origin"


def test_resolve_worker_origin_defaults_by_environment(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_ORIGIN", raising=False)
    for name in (
        "RAILWAY_DEPLOYMENT_ID",
        "RAILWAY_SERVICE_ID",
        "RAILWAY_SERVICE_NAME",
        "RAILWAY_PROJECT_ID",
        "K_SERVICE",
        "FLY_APP_NAME",
        "RENDER_SERVICE_ID",
        "AWS_EXECUTION_ENV",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "true")

    assert resolve_worker_origin() == "local-dev"

    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    # Not hosted and not told otherwise: stay off the production lane.
    assert resolve_worker_origin() == "local-dev"
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "dep_1")
    assert resolve_worker_origin() == "railway-prod"


def test_configured_worker_queue_capacity_prefers_visible_slots(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_QUEUE_VISIBLE_WORKER_SLOTS", "6")
    monkeypatch.setenv("MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS", "5")

    assert configured_worker_queue_capacity() == 6


def test_configured_worker_queue_capacity_uses_worker_max_fallback(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_QUEUE_VISIBLE_WORKER_SLOTS", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS", raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS", "3")

    assert configured_worker_queue_capacity() == 3


def test_the_retired_deploy_aliases_no_longer_reach_production() -> None:
    """A container claims prod work only if it was configured for prod.

    While `deploy` and `deploy-hermetic-v2` aliased into the lane, origin did
    not identify a lane, and a stable-checkpoint worker five weeks stale claimed
    live jobs under the old name (2026-08-23).
    """
    for retired in ("deploy", "deploy-hermetic-v2"):
        assert not queue_job_matches_worker_origin(
            {"payload": {"worker_origin": "railway-prod"}}, retired
        )
        assert not queue_job_matches_worker_origin(
            {"payload": {"worker_origin": retired}}, "railway-prod"
        )

    assert queue_job_matches_worker_origin(
        {"payload": {"worker_origin": "railway-prod"}}, "railway-prod"
    )
    # An untagged row is production: that is what web stamps with no explicit
    # origin, so the default must not strand it.
    assert queue_job_matches_worker_origin({"payload": {}}, "railway-prod")
    assert not queue_job_matches_worker_origin(
        {"payload": {"worker_origin": "local-dev"}}, "railway-prod"
    )


def test_style_maintenance_completion_does_not_hide_generation_failure() -> None:
    frame_error = {
        "id": "frame-error",
        "job_key": "frame_generation",
        "status": "error",
        "target_phase": 5,
        "updated_at": "2026-08-17T10:00:00Z",
    }
    style_complete = {
        "id": "style-complete",
        "job_key": "media_style_change",
        "status": "complete",
        "target_phase": 6,
        "updated_at": "2026-08-17T11:00:00Z",
    }

    assert filter_superseded_pipeline_error_rows(
        [frame_error, style_complete]
    ) == [frame_error, style_complete]

    real_video_complete = {
        **style_complete,
        "id": "video-complete",
        "job_key": "video_generation",
    }
    assert filter_superseded_pipeline_error_rows(
        [frame_error, real_video_complete]
    ) == [real_video_complete]


def test_worker_payload_projects_only_sanitized_style_target() -> None:
    def project(row):
        return supabase_job_to_worker_payload(
            row,
            default_job_name=lambda name, _phase: name,
            pipeline_job_status_from_row=lambda _row: None,
            job_sub_progress=lambda *_args, **_kwargs: None,
        )

    worker = project(
        {
            "id": "job-1",
            "job_key": "media_restyle",
            "status": "queued",
            "target_phase": 6,
            "payload": {
                "target_media_style": "new_digital_anime",
                "media_style_mutation_id": "secret-control-id",
                "project_fence_token": "secret-token",
            },
        }
    )
    assert worker["targetMediaStyle"] == "new_digital_anime"
    assert "mediaStyleMutationId" not in worker
    assert "projectFenceToken" not in worker

    unsafe = project(
        {
            "id": "job-2",
            "job_key": "media_style_change",
            "status": "queued",
            "target_phase": 6,
            "payload": {"targetMediaStyle": "<script>"},
        }
    )
    assert unsafe["targetMediaStyle"] is None


def test_failed_job_surfaces_the_excerpt_written_for_humans() -> None:
    """An ``unknown`` failure must be readable without a service-role query.

    The worker persists ``stderr_excerpt`` on exactly one condition: the
    classifier returned ``unknown``, so no marker matched and a person has to
    read the text. Nothing served it, so the one artifact written for humans
    lived only in ``morpheuswire_pipeline_jobs``. The live Sinatra film showed
    "This step stopped before it finished." for three retries while the row
    already said which clips were missing.
    """

    def project(row):
        return supabase_job_to_worker_payload(
            row,
            default_job_name=lambda name, _phase: name,
            pipeline_job_status_from_row=lambda _row: None,
            job_sub_progress=lambda *_args, **_kwargs: None,
        )

    excerpt = '"error": "missing complete clips: clip_scene_0001_0001"'
    failed = project(
        {
            "id": "job-3",
            "job_key": "export",
            "status": "error",
            "target_phase": 7,
            "message": "This step stopped before it finished.",
            "payload": {"failure_cause": "unknown", "stderr_excerpt": excerpt},
        }
    )
    assert failed["failureExcerpt"] == excerpt
    assert failed["failureCause"] == "unknown"
    # The typed copy stays the member-facing message; the excerpt sits beside it.
    assert failed["message"] == "This step stopped before it finished."

    # A job that has not failed must not carry diagnostics, even if a stale
    # excerpt from an earlier attempt is still sitting in the payload.
    running = project(
        {
            "id": "job-4",
            "job_key": "export",
            "status": "running",
            "target_phase": 7,
            "payload": {"failure_cause": "unknown", "stderr_excerpt": excerpt},
        }
    )
    assert running["failureExcerpt"] is None
    assert running["failureCause"] is None

    # Classified failures need no excerpt; absence must read as None, not "".
    classified = project(
        {
            "id": "job-5",
            "job_key": "export",
            "status": "error",
            "target_phase": 7,
            "payload": {"failure_cause": "insufficient_credits"},
        }
    )
    assert classified["failureCause"] == "insufficient_credits"
    assert classified["failureExcerpt"] is None
