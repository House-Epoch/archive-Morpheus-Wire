"""Catch-up must retry a prerequisite refusal after the producer recovers.

Live on The Gambit Demo 2026-08-25: ``script_generation`` failed with
``worker_prerequisite_incomplete`` because ``reference_build`` was still
``error``. References later completed. Catch-up kept seeing the script error
and skipped forever, so Studio showed "Scripting in progress 0%" with no Retry.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

import web.sidecar_app as server


def _iso(delta_seconds: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=delta_seconds)).isoformat()


class _FakeJobs:
    def __init__(self, rows: dict[str, dict[str, Any]]) -> None:
        self.rows = rows

    async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
        return self.rows.get(job_key)


@pytest.mark.asyncio
async def test_prerequisite_error_still_blocks_when_producer_is_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        server,
        "get_pipeline_jobs_persistence",
        lambda _client: _FakeJobs(
            {
                "reference_build": {
                    "job_key": "reference_build",
                    "status": "error",
                    "updated_at": _iso(60),
                }
            }
        ),
    )
    failed = {
        "job_key": "script_generation",
        "status": "error",
        "updated_at": _iso(30),
        "payload": {"failure_cause": "worker_prerequisite_incomplete"},
        "message": "Worker error: worker_prerequisite_incomplete: reference_build status is error",
    }
    assert await server._failed_job_still_blocks_catchup(
        "gambit", "script_generation", failed
    )


@pytest.mark.asyncio
async def test_prerequisite_error_unblocks_after_producer_completes_later(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        server,
        "get_pipeline_jobs_persistence",
        lambda _client: _FakeJobs(
            {
                "reference_build": {
                    "job_key": "reference_build",
                    "status": "complete",
                    "updated_at": _iso(10),
                }
            }
        ),
    )
    failed = {
        "job_key": "script_generation",
        "status": "error",
        "updated_at": _iso(3600),
        "payload": {"failure_cause": "worker_prerequisite_incomplete"},
        "message": "Worker error: worker_prerequisite_incomplete: reference_build status is error",
    }
    assert not await server._failed_job_still_blocks_catchup(
        "gambit", "script_generation", failed
    )


@pytest.mark.asyncio
async def test_ordinary_errors_still_require_explicit_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        server,
        "get_pipeline_jobs_persistence",
        lambda _client: _FakeJobs(
            {
                "reference_build": {
                    "job_key": "reference_build",
                    "status": "complete",
                    "updated_at": _iso(10),
                }
            }
        ),
    )
    failed = {
        "job_key": "script_generation",
        "status": "error",
        "updated_at": _iso(3600),
        "payload": {"failure_cause": "xai_api"},
        "message": "Pipeline job failed (exit 1, xai_api)",
    }
    assert await server._failed_job_still_blocks_catchup(
        "gambit", "script_generation", failed
    )


@pytest.mark.asyncio
async def test_windows_path_failure_gets_one_wrapper_recovery_attempt() -> None:
    first_failure = {
        "job_key": "atom_outline",
        "status": "error",
        "payload": {
            "failure_cause": "project_path_too_long",
            "circuit_breaker": {"total_count": 1},
        },
        "message": "Pipeline job failed (exit 1, project_path_too_long)",
    }
    repeated_failure = {
        **first_failure,
        "payload": {
            "failure_cause": "project_path_too_long",
            "circuit_breaker": {"total_count": 2},
        },
    }

    assert not await server._failed_job_still_blocks_catchup(
        "long-way-home", "atom_outline", first_failure
    )
    assert await server._failed_job_still_blocks_catchup(
        "long-way-home", "atom_outline", repeated_failure
    )


@pytest.mark.asyncio
async def test_morpheus_authorization_failure_unblocks_after_safe_repair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def repair(project_id: str, job_key: str, failed_job: dict[str, Any]) -> bool:
        return (
            project_id == "long-way-home"
            and job_key == "frame_generation"
            and failed_job["payload"]["failure_cause"] == "media_authorization_missing"
        )

    monkeypatch.setattr(server, "_repair_media_authorization_handoff", repair)
    failed = {
        "job_key": "frame_generation",
        "status": "error",
        "payload": {"failure_cause": "media_authorization_missing"},
    }

    assert not await server._failed_job_still_blocks_catchup(
        "long-way-home", "frame_generation", failed
    )


@pytest.mark.asyncio
async def test_morpheus_authorization_failure_stays_blocked_when_repair_is_unsafe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def decline(*_args: Any, **_kwargs: Any) -> bool:
        return False

    monkeypatch.setattr(server, "_repair_media_authorization_handoff", decline)
    failed = {
        "job_key": "frame_generation",
        "status": "error",
        "payload": {"failure_cause": "media_authorization_missing"},
    }

    assert await server._failed_job_still_blocks_catchup(
        "long-way-home", "frame_generation", failed
    )


@pytest.mark.asyncio
async def test_package_wait_still_blocks_when_lane_is_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        server,
        "_package_readiness_has_recovered",
        lambda _job_key: False,
    )
    failed = {
        "job_key": "reference_build",
        "status": "error",
        "updated_at": _iso(3600),
        "payload": {"failure_cause": "waiting_for_story_atom"},
        "message": "waiting_for_story_atom (package is not provider_ready)",
    }
    assert await server._failed_job_still_blocks_catchup(
        "orchids", "reference_build", failed
    )


@pytest.mark.asyncio
async def test_package_wait_unblocks_after_package_recovers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        server,
        "_package_readiness_has_recovered",
        lambda job_key: job_key == "reference_build",
    )
    failed = {
        "job_key": "reference_build",
        "status": "error",
        "updated_at": _iso(3600),
        "payload": {"failure_cause": "unknown"},
        "message": "pkg_cast_madame_chou: waiting_for_story_atom (package is not provider_ready)",
    }
    assert not await server._failed_job_still_blocks_catchup(
        "orchids", "reference_build", failed
    )


@pytest.mark.asyncio
async def test_package_incomplete_unblocks_when_lane_has_retry_targets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        server,
        "_package_readiness_has_recovered",
        lambda _job_key: True,
    )
    failed = {
        "job_key": "frame_generation",
        "status": "error",
        "updated_at": _iso(3600),
        "payload": {"failure_cause": "storyatom_package_incomplete"},
        "message": "storyatom_package_incomplete: unresolved handoff gap(s)",
    }
    assert not await server._failed_job_still_blocks_catchup(
        "strangers", "frame_generation", failed
    )


@pytest.mark.asyncio
async def test_provider_transient_unblocks_catchup_inside_retry_window() -> None:
    now = datetime.now(timezone.utc)
    failed = {
        "job_key": "reference_build",
        "status": "error",
        "updated_at": (now - timedelta(seconds=80)).isoformat(),
        "payload": {
            "failure_cause": "provider_transient",
            "replicateRetryWindowStartedAt": (now - timedelta(seconds=120)).isoformat(),
            "replicateRetryAttempt": 2,
            "failedItemIds": ["pkg_xtr_ernie_freeman"],
        },
        "message": "Things are busy right now. Retrying leftover references shortly.",
    }
    assert not await server._failed_job_still_blocks_catchup(
        "strangers", "reference_build", failed
    )


@pytest.mark.asyncio
async def test_provider_transient_blocks_catchup_after_window_expires() -> None:
    now = datetime.now(timezone.utc)
    failed = {
        "job_key": "reference_build",
        "status": "error",
        "updated_at": (now - timedelta(seconds=80)).isoformat(),
        "payload": {
            "failure_cause": "provider_transient",
            "replicateRetryWindowStartedAt": (now - timedelta(seconds=1000)).isoformat(),
            "replicateRetryAttempt": 2,
        },
        "message": "Things are busy right now. Try again in a minute.",
    }
    assert await server._failed_job_still_blocks_catchup(
        "strangers", "reference_build", failed
    )


def test_package_readiness_recovers_when_lane_has_retry_targets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pipeline.storyatom.recovery as recovery

    monkeypatch.setattr(
        recovery,
        "reconcile_storyatom_production",
        lambda _project_dir: {
            "references": {
                "ready": False,
                "recoverable": True,
                "retryTargets": ["pkg_cast_madame_chou"],
                "details": {"decisions": []},
            }
        },
    )
    assert server._package_readiness_has_recovered("reference_build")


def test_package_readiness_stays_blocked_for_authored_invalid_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pipeline.storyatom.recovery as recovery

    monkeypatch.setattr(
        recovery,
        "reconcile_storyatom_production",
        lambda _project_dir: {
            "references": {
                "ready": False,
                "recoverable": True,
                "retryTargets": ["pkg_cast_madame_chou"],
                "details": {
                    "decisions": [
                        {"reasonCode": "authored_package_contract_invalid"}
                    ]
                },
            }
        },
    )
    assert not server._package_readiness_has_recovered("reference_build")


@pytest.mark.asyncio
async def test_leftover_video_waiting_does_not_auto_requeue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        server,
        "_package_readiness_has_recovered",
        lambda _job_key: False,
    )
    failed = {
        "job_key": "video_generation",
        "status": "error",
        "updated_at": _iso(30),
        "payload": {
            "failure_cause": "waiting_for_story_atom",
            "failedItemIds": ["clip_scene_0002_0002", "clip_scene_0003_0001"],
            "retryTargets": [],
        },
        "message": "Some clips are waiting for Story Atom. Ready clips already rendered.",
    }
    assert await server._failed_job_still_blocks_catchup(
        "strangers", "video_generation", failed
    )
