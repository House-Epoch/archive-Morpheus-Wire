"""Stop must not re-arm the phase it just stopped.

A user cancel on a claimed row writes ``status='cancel_requested'``. That value
is neither ``queued``/``running`` (so ``active_queue_jobs``, which filters
``include_terminal=False``, cannot see it) nor ``error`` (so
``failed_queue_job`` returns ``None``). Every guard in ``_ensure_pipeline_catchup``
therefore read the project as "nothing running, nothing failed, gate still
unmet" and re-queued the very phase being cancelled -- writing
``cancel_requested=False`` over a request the owning worker had not yet read on
its 2s poll.

The Studio's own Stop handler is what usually triggered it: ``handleStop``
refreshes ``/workspace`` and ``/workers`` the moment the cancel returns, and
both run catch-up. Stopping phase 5 or 6 also calls ``mark_pipeline_invalidation``
to rewind the phase and retract its approval, which is exactly the state that
makes ``_next_pipeline_target`` name it again -- so the re-queue was not a race
that sometimes lost, it was the ordinary outcome.

The workspace already rendered both cancel shapes as "Paused by user" with a
Resume CTA (``web/workspace_phase_status.py``). This pins the scheduler-side
half of that contract.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from types import SimpleNamespace

import pytest

import web.sidecar_app as server


@pytest.fixture
def catchup_harness(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Drive `_ensure_pipeline_catchup` down to its scheduling decision.

    Everything before the decision is stubbed to a no-op steady state so the
    test asserts the guard rather than the manifest/overlay machinery around it.
    """
    spawned: list[tuple[str, int]] = []
    logs: list[tuple[Any, ...]] = []
    project_dir = tmp_path / "project_1"
    project_dir.mkdir()

    monkeypatch.setattr(server, "_assert_project", lambda project_id: project_dir)
    monkeypatch.setattr(server, "_catchup_signature_from_disk", lambda: "sig")
    monkeypatch.setattr(server, "_catchup_last_run", {})
    monkeypatch.setattr(server, "load_pipeline_invalidations", lambda project_dir: {})
    monkeypatch.setattr(server, "get_persistence_bundle", lambda client: None)
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(
        server, "_next_pipeline_target", lambda *args, **kwargs: ("frame_generation", 5)
    )
    monkeypatch.setattr(server, "_pipeline_spawn_kwargs", lambda job_name, target_phase: {})

    async def _spawn(job_name: str, target_phase: int, **kwargs: Any) -> dict[str, Any]:
        spawned.append((job_name, target_phase))
        return {"id": job_name}

    monkeypatch.setattr(server, "_spawn_pipeline_phase_job", _spawn)
    monkeypatch.setattr(server, "log", lambda *args, **kwargs: logs.append(args))

    # Empty, not None: this IS the defect being pinned. `active_queue_jobs`
    # filters `status in (queued, running)`, so a row parked in
    # `cancel_requested` is absent from it and catch-up reads the project as
    # having nothing in flight. Returning None instead would short-circuit
    # catch-up on "queue state is unavailable" and make the assertions below
    # pass without ever reaching the guard.
    async def _no_active(project_id: str) -> list[Any]:
        return []

    monkeypatch.setattr(server, "_active_queue_jobs", _no_active)

    async def _no_failed(project_id: str, job_key: str) -> None:
        return None

    async def _no_completed(project_id: str, job_key: str, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(server, "_failed_queue_job", _no_failed)
    monkeypatch.setattr(server, "_completed_queue_job_covers_dirty_state", _no_completed)

    async def _no_any_paused(project_id: str) -> None:
        return None

    monkeypatch.setattr(server, "_any_paused_queue_job", _no_any_paused)

    token = server._set_project_context(project_dir)
    try:
        yield {"spawned": spawned, "logs": logs, "monkeypatch": monkeypatch}
    finally:
        server._project_dir_var.reset(token)


def _set_paused(monkeypatch: pytest.MonkeyPatch, row: dict[str, Any] | None) -> None:
    async def _paused(project_id: str, job_key: str) -> dict[str, Any] | None:
        return row

    async def _any(project_id: str) -> dict[str, Any] | None:
        return row

    monkeypatch.setattr(server, "_paused_queue_job", _paused)
    monkeypatch.setattr(server, "_any_paused_queue_job", _any)


@pytest.mark.asyncio
@pytest.mark.parametrize("state", [None, "accepted", "claimed", "invocation_authorized", "unavailable"])
async def test_initial_source_poll_only_repairs_an_existing_unclaimed_command(catchup_harness, state):
    harness = catchup_harness
    patch = harness["monkeypatch"]
    patch.setattr(server, "_next_pipeline_target", lambda *args, **kwargs: ("atom_outline", 1))
    patch.setattr(server, "current_request_user_ctx", lambda: {"id": "owner_1"})
    reads = []
    async def read(**kwargs):
        reads.append(kwargs)
        if state == "unavailable":
            raise RuntimeError("unavailable")
        return None if state is None else {"state": state}
    patch.setattr(server, "get_pipeline_jobs_persistence",
                  lambda _client: SimpleNamespace(get_initial_storyatom_launch_intent=read))
    _set_paused(patch, None)
    # Polls from a second instance/reload do not authorize a first run. An
    # accepted explicit command can recover its interrupted queue publication.
    await server._ensure_pipeline_catchup("project_1")
    assert harness["spawned"] == ([("atom_outline", 1)] if state == "accepted" else [])
    assert reads == [{"project_id": "project_1", "owner_user_id": "owner_1"}]


@pytest.mark.asyncio
async def test_initial_catchup_absorbs_worker_owned_publication_race(catchup_harness):
    patch = catchup_harness["monkeypatch"]
    patch.setattr(server, "_next_pipeline_target", lambda *args, **kwargs: ("atom_outline", 1))
    patch.setattr(server, "current_request_user_ctx", lambda: {"id": "owner_1"})
    async def read(**_kwargs):
        return {"state": "accepted"}
    patch.setattr(server, "get_pipeline_jobs_persistence",
                  lambda _client: SimpleNamespace(get_initial_storyatom_launch_intent=read))
    async def raced(*_args, **_kwargs):
        raise server.HTTPException(status_code=409, detail={
            "error": "storyatom_initial_publication_blocked", "reason": "invocation_authorized"})
    patch.setattr(server, "_spawn_pipeline_phase_job", raced)
    _set_paused(patch, None)
    await server._ensure_pipeline_catchup("project_1")
    assert catchup_harness["spawned"] == []


@pytest.mark.asyncio
async def test_catchup_does_not_requeue_a_job_the_user_stopped(
    catchup_harness: dict[str, Any],
) -> None:
    _set_paused(
        catchup_harness["monkeypatch"],
        {"job_key": "frame_generation", "status": "cancel_requested", "message": "Stopped by user"},
    )

    await server._ensure_pipeline_catchup("project_1")

    assert catchup_harness["spawned"] == [], (
        "catch-up re-queued the phase the user just stopped"
    )


@pytest.mark.asyncio
async def test_catchup_does_not_requeue_a_finalized_cancel(
    catchup_harness: dict[str, Any],
) -> None:
    """The shape the worker's drain leaves behind, once it observes the flag."""
    _set_paused(
        catchup_harness["monkeypatch"],
        {"job_key": "frame_generation", "status": "error", "cancel_requested": True},
    )

    await server._ensure_pipeline_catchup("project_1")

    assert catchup_harness["spawned"] == []


@pytest.mark.asyncio
async def test_catchup_still_schedules_when_nothing_is_paused(
    catchup_harness: dict[str, Any],
) -> None:
    """The guard must be narrow: an ordinary behind-the-ladder project still runs.

    Without this, a guard that accidentally matched every row would present as
    a project that never advances -- a worse failure than the one being fixed.
    """
    _set_paused(catchup_harness["monkeypatch"], None)

    await server._ensure_pipeline_catchup("project_1")

    assert catchup_harness["spawned"] == [("frame_generation", 5)]


@pytest.mark.asyncio
async def test_catchup_does_not_spawn_when_another_job_on_the_project_is_paused(
    catchup_harness: dict[str, Any],
) -> None:
    """Stopping video must not let catch-up start a different operation."""
    _set_paused(
        catchup_harness["monkeypatch"],
        {
            "job_key": "video_generation",
            "status": "error",
            "cancel_requested": True,
            "message": "Stopped by user",
        },
    )

    await server._ensure_pipeline_catchup("project_1")

    assert catchup_harness["spawned"] == []
