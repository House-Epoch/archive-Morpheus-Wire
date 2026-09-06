from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from web.sidecar_queue_jobs import (
    active_queue_jobs,
    any_paused_queue_job,
    build_media_restyle_spend_plans,
    cancel_queue_job,
    clear_queue_invalidations_covered_by_completion,
    combined_spend_plan_ceiling_usd,
    completed_queue_job_covers_dirty_state,
    failed_queue_job,
    is_authoring_only_deferred_claim,
    job_allows_deferred_authoring_spend,
    job_has_user_stop,
    paused_queue_job,
    queue_job_is_unclaimed,
    queue_job_is_user_paused,
    queue_job_stop_phase_and_approvals,
    release_unattached_spawn_hold,
    stage_allows_deferred_authoring_spend,
)


def test_deferred_authoring_claim_waits_for_exact_plan_before_media_hold() -> None:
    assert is_authoring_only_deferred_claim(
        "video_generation", deferred_authoring_spend_binding=True
    )
    assert is_authoring_only_deferred_claim(
        "frame_generation", deferred_authoring_spend_binding=True
    )
    assert not is_authoring_only_deferred_claim(
        "video_generation", deferred_authoring_spend_binding=False
    )
    assert not is_authoring_only_deferred_claim(
        "reference_build", deferred_authoring_spend_binding=True
    )


class FakePipelineJobsPersistence:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.row_by_key: dict[str, dict[str, Any] | None] = {}
        self.list_calls: list[tuple[str, bool]] = []
        self.updates: list[dict[str, Any]] = []

    async def list_pipeline_jobs(self, project_id: str, *, include_terminal: bool = True) -> list[dict[str, Any]]:
        self.list_calls.append((project_id, include_terminal))
        return self.rows

    async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
        return self.row_by_key.get(f"{project_id}:{job_key}")

    async def update_pipeline_job(self, **kwargs: Any) -> dict[str, Any]:
        self.updates.append(kwargs)
        return kwargs


class FakeAssetsPersistence:
    def __init__(self) -> None:
        self.synced: list[tuple[Path, str]] = []

    async def ensure_asset_synced(self, project_dir: Path, rel_path: str) -> None:
        self.synced.append((project_dir, rel_path))


def test_deferred_authoring_spend_requires_package_family_absence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pipeline.ensemble.spend as spend
    import pipeline.media.items as media_items

    sources = {"frames": "storyatom.graph"}

    class Verdict:
        def __init__(self, source: str) -> None:
            self.source = source

        def raise_if_unpriceable(self, _stage: str) -> None:
            return None

    monkeypatch.setattr(
        media_items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (("frames", None),),
    )
    monkeypatch.setattr(
        spend,
        "classify_stage_spend",
        lambda _graph, stage, **_kwargs: Verdict(sources[stage]),
    )

    assert job_allows_deferred_authoring_spend(tmp_path, "frame_generation")

    # A census-backed family remains authoritative even when all its rows are
    # settled and the classifier says SKIP. This is a rerun, not a first run.
    sources["frames"] = "storyatom.packages"
    assert not job_allows_deferred_authoring_spend(tmp_path, "frame_generation")


def test_clips_defer_until_video_packages_are_provider_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pipeline.ensemble.spend as spend
    import pipeline.media.items as media_items
    import pipeline.storyatom.adapter as adapter

    class Verdict:
        source = "storyatom.packages"

        def raise_if_unpriceable(self, _stage: str) -> None:
            return None

    monkeypatch.setattr(
        spend,
        "classify_stage_spend",
        lambda *_args, **_kwargs: Verdict(),
    )
    monkeypatch.setattr(
        media_items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (("clips", None),),
    )
    monkeypatch.setattr(adapter, "stage_video_complete", lambda _project_dir: False)
    assert stage_allows_deferred_authoring_spend(tmp_path, "clips")
    assert job_allows_deferred_authoring_spend(tmp_path, "video_generation")
    monkeypatch.setattr(adapter, "stage_video_complete", lambda _project_dir: True)
    assert stage_allows_deferred_authoring_spend(tmp_path, "clips") is False


def test_deferred_authoring_spend_classifier_failure_is_not_absence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pipeline.ensemble.spend as spend
    import pipeline.media.items as media_items

    monkeypatch.setattr(
        media_items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (("frames", None),),
    )

    def fail_classification(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("package authority unreadable")

    monkeypatch.setattr(spend, "classify_stage_spend", fail_classification)

    assert job_allows_deferred_authoring_spend(tmp_path, "frame_generation") is False


@pytest.mark.asyncio
async def test_duplicate_enqueue_hold_release_is_exact_and_revision_bound() -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []

    async def release_hold(
        hold_id: str,
        pipeline_job_id: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        calls.append((hold_id, pipeline_job_id, kwargs))
        return {"hold_id": hold_id}

    assert await release_unattached_spawn_hold(
        "hold-race",
        project_id="project-a",
        job_name="frame_generation",
        expected_authoring_revision="revision-a",
        release_hold=release_hold,
    )
    assert calls == [
        (
            "hold-race",
            "project-a:frame_generation",
            {"expected_authoring_revision": "revision-a"},
        )
    ]


@pytest.mark.asyncio
async def test_duplicate_enqueue_without_a_hold_needs_no_compensation() -> None:
    async def unexpected(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("release must not run without a newly created hold")

    assert await release_unattached_spawn_hold(
        None,
        project_id="project-a",
        job_name="frame_generation",
        release_hold=unexpected,
    )


def test_media_restyle_plans_cover_restyle_and_dependent_clips(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pipeline.ensemble.spend as spend
    import pipeline.media.restyle as restyle
    import pipeline.storyatom.graph_handle as graph_handle

    restyle_plan = SimpleNamespace(
        stage="restyle",
        authoring_revision="revision-a",
        estimated_max_usd=1.25,
    )
    clip_plan = SimpleNamespace(
        stage="clips",
        authoring_revision="revision-a",
        estimated_max_usd=2.5,
    )
    monkeypatch.setattr(
        restyle,
        "build_restyle_spend_plan",
        lambda *_args, **_kwargs: restyle_plan,
    )
    monkeypatch.setattr(
        spend,
        "stage_spend_required",
        lambda *_args, **_kwargs: True,
    )
    monkeypatch.setattr(
        spend,
        "build_spend_plan",
        lambda *_args, **_kwargs: clip_plan,
    )
    monkeypatch.setattr(
        graph_handle,
        "open_story_atom_graph",
        lambda _project_dir: SimpleNamespace(
            ready=True,
            production={
                "artifacts": {
                    "video_1": {"video_artifact_id": "video/clips/1.mp4"}
                }
            },
        ),
    )

    plans = build_media_restyle_spend_plans(
        tmp_path,
        expected_authoring_revision="revision-a",
    )

    assert plans == (restyle_plan, clip_plan)
    assert combined_spend_plan_ceiling_usd(plans) == 3.75


def test_media_restyle_refuses_old_clips_that_were_not_invalidated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pipeline.ensemble.spend import SpendAuthorizationError
    import pipeline.ensemble.spend as spend
    import pipeline.media.restyle as restyle
    import pipeline.storyatom.graph_handle as graph_handle

    monkeypatch.setattr(
        restyle,
        "build_restyle_spend_plan",
        lambda *_args, **_kwargs: SimpleNamespace(
            stage="restyle",
            authoring_revision="revision-a",
            estimated_max_usd=1.25,
        ),
    )
    monkeypatch.setattr(
        spend,
        "stage_spend_required",
        lambda *_args, **_kwargs: False,
    )
    monkeypatch.setattr(
        graph_handle,
        "open_story_atom_graph",
        lambda _project_dir: SimpleNamespace(
            ready=True,
            production={
                "artifacts": {
                    "video_1": {"video_artifact_id": "video/clips/1.mp4"}
                }
            },
        ),
    )

    with pytest.raises(SpendAuthorizationError, match="not invalidated"):
        build_media_restyle_spend_plans(
            tmp_path,
            expected_authoring_revision="revision-a",
        )


@pytest.mark.asyncio
async def test_active_queue_jobs_filters_current_worker_origin() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.rows = [
        {"job_key": "frame_generation", "payload": {"worker_origin": "deploy"}},
        {"job_key": "video_generation", "payload": {"worker_origin": "local"}},
    ]

    rows = await active_queue_jobs(
        "project_1",
        persistence=persistence,
        queue_job_matches_current_worker_origin=lambda row: row["payload"]["worker_origin"] == "deploy",
        log_exception=lambda *args, **kwargs: None,
    )

    assert persistence.list_calls == [("project_1", False)]
    assert rows == [persistence.rows[0]]


@pytest.mark.asyncio
async def test_failed_queue_job_returns_only_error_rows() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.row_by_key = {
        "project_1:frame_generation": {"job_key": "frame_generation", "status": "complete"},
        "project_1:video_generation": {"job_key": "video_generation", "status": "error"},
    }

    assert await failed_queue_job(
        "project_1",
        "frame_generation",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    ) is None
    assert await failed_queue_job(
        "project_1",
        "video_generation",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    ) == {"job_key": "video_generation", "status": "error"}


@pytest.mark.asyncio
async def test_completed_queue_job_covers_dirty_state_returns_current_completion() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.row_by_key = {
        "project_1:frame_generation": {
            "job_key": "frame_generation",
            "status": "complete",
            "target_phase": 5,
            "updated_at": "2026-05-14T12:00:00+00:00",
        }
    }

    row = await completed_queue_job_covers_dirty_state(
        "project_1",
        "frame_generation",
        target_phase=5,
        invalidations={"phase_5": {"dirtyAt": "2026-05-14T11:59:00+00:00"}},
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    )

    assert row == persistence.row_by_key["project_1:frame_generation"]

    stale = await completed_queue_job_covers_dirty_state(
        "project_1",
        "frame_generation",
        target_phase=5,
        invalidations={"phase_5": {"dirtyAt": "2026-05-14T12:01:00+00:00"}},
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    )
    assert stale is None


@pytest.mark.asyncio
async def test_clear_queue_invalidations_syncs_workspace_state(tmp_path: Path) -> None:
    assets = FakeAssetsPersistence()
    cleared: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    await clear_queue_invalidations_covered_by_completion(
        "project_1",
        {"updated_at": "2026-05-14T12:00:00+00:00"},
        target_phase=3,
        project_dir=tmp_path,
        assets_persistence=assets,
        clear_pipeline_invalidations=lambda *args, **kwargs: cleared.append((args, kwargs)),
        log_exception=lambda *args, **kwargs: None,
    )

    assert cleared == [
        (
            (tmp_path, 1, 2, 3),
            {"not_after": datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc)},
        )
    ]
    assert assets.synced == [(tmp_path, "logs/ui_workspace_state.json")]


@pytest.mark.asyncio
async def test_cancel_queue_job_marks_cancel_requested_and_invalidates(tmp_path: Path) -> None:
    persistence = FakePipelineJobsPersistence()
    invalidations: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    job = {
        "project_id": "project_1",
        "job_key": "video_generation",
        "status": "running",
        "progress": 42,
        "active_phase": 6,
        "target_phase": 6,
        "payload": {"worker_origin": "deploy"},
        "result": {"clip_count": 2},
        "claimed_by": "worker-1",
    }

    await cancel_queue_job(
        job,
        project_id="project_1",
        project_dir=tmp_path,
        persistence=persistence,
        requester={"id": "user_1", "email": "user@example.com"},
        mark_pipeline_invalidation=lambda *args, **kwargs: invalidations.append((args, kwargs)),
        log=lambda *args, **kwargs: logs.append((args, kwargs)),
        reason="Stopped in test",
    )

    assert invalidations[0] == (
        (tmp_path, 6, "stopped_by_user"),
        {
            "source": "video_generation",
            "subject_type": "workflow",
            "subject_id": "video_generation",
            "clear_approvals": ("videoApprovedAt",),
        },
    )
    assert persistence.updates == [
        {
            "project_id": "project_1",
            "job_key": "video_generation",
            "status": "cancel_requested",
            "progress": 42,
            "message": "Stopped in test",
            "active_phase": 6,
            "target_phase": 6,
            "cancel_requested": True,
            "payload": {"worker_origin": "deploy"},
            "result": {"clip_count": 2},
            "worker_name": "worker-1",
            "owner_user_id": "user_1",
            "owner_email": "user@example.com",
        }
    ]
    assert logs[0][0][:2] == ("Queue", "Cancellation requested for pipeline job")


@pytest.mark.asyncio
async def test_cancel_queue_job_finalizes_unclaimed_queued_row(tmp_path: Path) -> None:
    # An unclaimed queued row has no worker that will ever observe the cancel
    # flag, so parking it in `cancel_requested` wedges the job key forever.
    persistence = FakePipelineJobsPersistence()
    job = {
        "project_id": "project_1",
        "job_key": "video_generation",
        "status": "queued",
        "progress": 0,
        "active_phase": 0,
        "target_phase": 6,
        "payload": {"worker_origin": "deploy"},
        "result": {},
        "worker_name": None,
        "claimed_by": None,
    }

    await cancel_queue_job(
        job,
        project_id="project_1",
        project_dir=tmp_path,
        persistence=persistence,
        requester={"id": "user_1", "email": "user@example.com"},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        log=lambda *args, **kwargs: None,
    )

    update = persistence.updates[0]
    assert update["status"] == "error"
    assert update["cancel_requested"] is True
    assert update["message"] == "Stopped by user"
    assert update["payload"]["cancel_finalized_reason"] == "unclaimed_queued_cancel"
    assert update["payload"]["cancelled_by"] == "user@example.com"
    assert update["payload"]["worker_origin"] == "deploy"


@pytest.mark.asyncio
async def test_cancel_queue_job_finalizes_queued_row_with_stale_worker_name(tmp_path: Path) -> None:
    # A requeue can leave the prior claimant stamped on a `queued` row. There
    # is still no live subprocess, so it must finalize rather than park in
    # `cancel_requested` with nobody to drain it.
    persistence = FakePipelineJobsPersistence()
    job = {
        "project_id": "project_1",
        "job_key": "frame_generation",
        "status": "queued",
        "progress": 0,
        "target_phase": 5,
        "payload": {"worker_origin": "deploy"},
        "result": {},
        "worker_name": "worker-1",
        "claimed_by": "worker-1",
    }

    await cancel_queue_job(
        job,
        project_id="project_1",
        project_dir=tmp_path,
        persistence=persistence,
        requester={"id": "user_1", "email": "user@example.com"},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        log=lambda *args, **kwargs: None,
    )

    update = persistence.updates[0]
    assert update["status"] == "error"
    assert update["cancel_requested"] is True
    assert update["payload"]["cancel_finalized_reason"] == "unclaimed_queued_cancel"


def test_queue_job_is_unclaimed_for_every_queued_row() -> None:
    assert queue_job_is_unclaimed({"status": "queued"}) is True
    assert queue_job_is_unclaimed({"status": "queued", "worker_name": ""}) is True
    # A stale worker_name left behind by a requeue does not mean a live
    # subprocess: `queued` is only reachable with the claim released.
    assert queue_job_is_unclaimed({"status": "queued", "worker_name": "worker-1"}) is True
    assert queue_job_is_unclaimed({"status": "queued", "claimed_by": "worker-1"}) is True
    assert queue_job_is_unclaimed({"status": "running"}) is False
    assert queue_job_is_unclaimed({"status": "cancel_requested"}) is False


def test_queue_job_is_user_paused_recognises_both_cancel_shapes() -> None:
    """The in-flight shape is the one every scheduler guard used to miss.

    `status='cancel_requested'` is what `cancel_queue_job` writes for a claimed
    row, and it is neither `queued`/`running` (so `active_queue_jobs` cannot see
    it) nor `error` (so `failed_queue_job` returns None). Catch-up therefore
    read the project as idle-and-behind and re-queued the phase being cancelled.
    """
    # Shape 1: in flight, worker has not drained it yet.
    assert queue_job_is_user_paused({"status": "cancel_requested"}) is True
    # Shape 2: finalized, in each of the flavours the writers produce.
    assert queue_job_is_user_paused({"status": "error", "cancel_requested": True}) is True
    assert queue_job_is_user_paused(
        {"status": "error", "payload": {"cancelRequested": True}}
    ) is True
    assert queue_job_is_user_paused(
        {"status": "error", "payload": {"cancel_requested": True}}
    ) is True

    # A plain failure is not a pause — it keeps the red Retry treatment.
    assert queue_job_is_user_paused({"status": "error"}) is False
    assert queue_job_is_user_paused({"status": "error", "payload": {}}) is False
    assert queue_job_is_user_paused({"status": "running"}) is False
    assert queue_job_is_user_paused({"status": "queued"}) is False
    assert queue_job_is_user_paused({"status": "complete"}) is False
    assert queue_job_is_user_paused(None) is False


def test_job_has_user_stop_covers_in_flight_running_rows() -> None:
    """Recovery writers must hold a running row the user has already stopped."""
    assert job_has_user_stop({"status": "running", "cancel_requested": True}) is True
    assert job_has_user_stop(
        {"status": "queued", "payload": {"cancelRequested": True}}
    ) is True
    assert job_has_user_stop({"status": "running"}) is False
    assert job_has_user_stop({"status": "queued"}) is False
    assert job_has_user_stop(None) is False


@pytest.mark.asyncio
async def test_paused_queue_job_returns_the_row_catchup_must_not_requeue() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.row_by_key = {
        "project_1:frame_generation": {
            "job_key": "frame_generation",
            "status": "cancel_requested",
        },
        "project_1:video_generation": {"job_key": "video_generation", "status": "running"},
    }

    assert await paused_queue_job(
        "project_1",
        "frame_generation",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    ) == {"job_key": "frame_generation", "status": "cancel_requested"}
    assert await paused_queue_job(
        "project_1",
        "video_generation",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    ) is None


@pytest.mark.asyncio
async def test_paused_queue_job_fails_open_when_the_lookup_errors() -> None:
    """A Supabase blip must not freeze catch-up for the project forever."""

    class Boom(FakePipelineJobsPersistence):
        async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
            raise RuntimeError("supabase unavailable")

    logged: list[tuple[Any, ...]] = []
    assert await paused_queue_job(
        "project_1",
        "frame_generation",
        persistence=Boom(),
        log_exception=lambda *args, **kwargs: logged.append(args),
    ) is None
    assert logged and logged[0][1] == "paused_queue_job_lookup_failed"


@pytest.mark.asyncio
async def test_any_paused_queue_job_finds_a_stop_on_another_key() -> None:
    persistence = FakePipelineJobsPersistence()
    persistence.rows = [
        {"job_key": "frame_generation", "status": "complete"},
        {
            "job_key": "video_generation",
            "status": "error",
            "cancel_requested": True,
            "message": "Stopped by user",
        },
    ]

    paused = await any_paused_queue_job(
        "project_1",
        persistence=persistence,
        log_exception=lambda *args, **kwargs: None,
    )
    assert paused is not None
    assert paused["job_key"] == "video_generation"


@pytest.mark.asyncio
async def test_any_paused_queue_job_fails_open_when_the_lookup_errors() -> None:
    class Boom(FakePipelineJobsPersistence):
        async def list_pipeline_jobs(self, project_id: str, *, include_terminal: bool = True):
            raise RuntimeError("supabase unavailable")

    logged: list[tuple[Any, ...]] = []
    assert await any_paused_queue_job(
        "project_1",
        persistence=Boom(),
        log_exception=lambda *args, **kwargs: logged.append(args),
    ) is None
    assert logged and logged[0][1] == "paused_queue_job_lookup_failed"


@pytest.mark.asyncio
async def test_a_cancelled_running_job_is_paused_the_moment_the_stop_lands(tmp_path: Path) -> None:
    """End-to-end on the two helpers that used to disagree.

    `cancel_queue_job` writes the row, and the guard catch-up consults has to
    recognise that exact write. Asserting the predicate against a hand-built
    dict would not catch a drift in what the writer produces.
    """
    persistence = FakePipelineJobsPersistence()
    job = {
        "job_key": "frame_generation",
        "status": "running",
        "progress": 30,
        "target_phase": 5,
        "payload": {},
        "result": {},
        "claimed_by": "worker-1",
    }

    await cancel_queue_job(
        job,
        project_id="project_1",
        project_dir=tmp_path,
        persistence=persistence,
        requester={"id": "user_1", "email": "user@example.com"},
        mark_pipeline_invalidation=lambda *args, **kwargs: None,
        log=lambda *args, **kwargs: None,
    )

    written = persistence.updates[0]
    assert queue_job_is_user_paused(written) is True
    # ...and the guard that predates this fix still cannot see it, which is
    # precisely why a second guard was needed rather than a wider `error` test.
    assert str(written["status"]) != "error"


def test_queue_job_stop_phase_and_approvals_preserves_phase_mapping() -> None:
    assert queue_job_stop_phase_and_approvals({"target_phase": 5}) == (
        5,
        ("timelineApprovedAt", "videoApprovedAt"),
    )
    assert queue_job_stop_phase_and_approvals(
        {"target_phase": 5, "job_key": "script_generation"}
    ) == (
        5,
        ("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
    )
    assert queue_job_stop_phase_and_approvals({"target_phase": 4}) is None
    assert queue_job_stop_phase_and_approvals(
        {"target_phase": 6, "job_key": "media_style_change"}
    ) is None
    assert queue_job_stop_phase_and_approvals(
        {"target_phase": 6, "job_key": "media_restyle"}
    ) is None


@pytest.mark.asyncio
async def test_director_stop_queues_atomic_unpaid_cleanup_instead_of_parking_without_a_worker(tmp_path):
    from unittest.mock import AsyncMock
    persistence=FakePipelineJobsPersistence()
    persistence.rpc=AsyncMock(return_value={'cleanup_job_id':'cleanup','status':'queued'})
    job={'id':'original','job_key':'frame_generation','status':'queued',
         'payload':{'ms_director':{'mode':'ms.director','run_id':'run'}}}
    await cancel_queue_job(job,project_id='project',project_dir=tmp_path,persistence=persistence,
        requester={'id':'owner'},mark_pipeline_invalidation=lambda *args,**kwargs:None,log=lambda *args,**kwargs:None)
    assert persistence.rpc.await_args.args==('morpheuswire_request_production_stop',{
        'p_run_id':'run','p_owner_user_id':'owner','p_original_job_id':'original'})
    assert persistence.updates==[]
