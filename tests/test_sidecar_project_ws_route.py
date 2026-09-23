from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes import project_ws
from web.routes.project_ws import ProjectWebSocketDependencies, create_project_ws_router


def test_project_websocket_sends_initial_workspace_snapshot(tmp_path: Path) -> None:
    from web.sidecar_identity_context import (
        _request_user_var, current_request_user, current_request_user_ctx,
    )
    calls: list[tuple[str, Any]] = []
    token = object()

    async def ensure_project_dir(project_id: str) -> Path:
        calls.append(("ensure", project_id))
        return tmp_path / project_id

    def set_project_context(project_dir: Path) -> object:
        calls.append(("set_context", project_dir.name))
        return token

    def reset_project_context(received_token: object) -> None:
        calls.append(("reset_context", received_token is token))

    async def workspace_snapshot(project_id: str) -> dict[str, Any]:
        assert current_request_user_ctx()["id"] == "9835f239-5a5d-4797-a1b2-b3f8915e6e44"
        calls.append(("workspace_snapshot", project_id))
        return {
            "project": {"id": project_id, "title": "Project A"},
            "workers": [{"id": "worker-1", "status": "running"}],
            "frames": [],
        }

    async def project_workers_payload(project_id: str) -> list[dict[str, Any]]:
        calls.append(("worker_payload", project_id))
        return [{"id": "worker-1", "status": "running"}]

    app = FastAPI()
    app.include_router(
        create_project_ws_router(
            ProjectWebSocketDependencies(
                ensure_project_dir=ensure_project_dir,
                set_project_context=set_project_context,
                reset_project_context=reset_project_context,
                log=lambda *_args, **_kwargs: None,
                workspace_snapshot=workspace_snapshot,
                project_workers_payload=project_workers_payload,
                get_project_asset_revision=lambda: 1,
                get_project_asset_event=lambda: None,
                bind_user_context=lambda socket: _request_user_var.set(current_request_user(socket)),
                reset_user_context=_request_user_var.reset,
            )
        )
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/projects/project-a", headers={
            "x-morpheuswire-user-id": "9835f239-5a5d-4797-a1b2-b3f8915e6e44",
        }) as websocket:
            assert websocket.receive_json() == {"type": "connected", "data": {"projectId": "project-a"}}
            assert websocket.receive_json() == {
                "type": "workspace_update",
                "data": {
                    "project": {"id": "project-a", "title": "Project A"},
                    "workers": [{"id": "worker-1", "status": "running"}],
                    "frames": [],
                },
                "seq": 1,
            }
            assert websocket.receive_json() == {
                "type": "worker_snapshot",
                "data": [{"id": "worker-1", "status": "running"}],
            }
            assert websocket.receive_json() == {
                "type": "project_update",
                "data": {"id": "project-a", "title": "Project A"},
            }

    # The connection establishes context, then the shared per-project feed
    # establishes its own (it runs in its own task and does not inherit the
    # connection's ContextVar), and the snapshot is read by the feed.
    assert calls[:2] == [
        ("ensure", "project-a"),
        ("set_context", "project-a"),
    ]
    assert ("workspace_snapshot", "project-a") in calls
    assert ("reset_context", True) in calls


def test_concurrent_clients_share_one_project_feed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two sockets on the same project must not double the Supabase polling.

    Each client used to run its own 1s worker poll and 5s snapshot poll, so
    N clients meant N times the queue queries -- the pool exhaustion that took
    the web pod down on railway-dev 2026-07-24.
    """
    # Push both cadences past any plausible test duration. Otherwise a slow
    # run lets the feed's own timer fire and the counters move for reasons
    # that have nothing to do with the second client attaching.
    monkeypatch.setattr(project_ws, "_SNAPSHOT_POLL_INTERVAL", 3600.0)
    monkeypatch.setattr(project_ws, "_ACTIVE_SNAPSHOT_POLL_INTERVAL", 3600.0)
    monkeypatch.setattr(project_ws, "_WORKER_POLL_INTERVAL", 3600.0)
    poll_counts = {"snapshot": 0, "workers": 0}

    async def ensure_project_dir(project_id: str) -> Path:
        return tmp_path / project_id

    async def workspace_snapshot(project_id: str) -> dict[str, Any]:
        poll_counts["snapshot"] += 1
        return {
            "project": {"id": project_id, "title": "Project A"},
            "workers": [{"id": "worker-1", "status": "running"}],
            "frames": [],
        }

    async def project_workers_payload(project_id: str) -> list[dict[str, Any]]:
        poll_counts["workers"] += 1
        return [{"id": "worker-1", "status": "running"}]

    app = FastAPI()
    app.include_router(
        create_project_ws_router(
            ProjectWebSocketDependencies(
                ensure_project_dir=ensure_project_dir,
                set_project_context=lambda _dir: object(),
                reset_project_context=lambda _token: None,
                log=lambda *_args, **_kwargs: None,
                workspace_snapshot=workspace_snapshot,
                project_workers_payload=project_workers_payload,
                get_project_asset_revision=lambda: 1,
                get_project_asset_event=lambda: None,
            )
        )
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/projects/project-a") as first:
            assert first.receive_json()["type"] == "connected"
            for _ in range(3):
                first.receive_json()
            after_first = dict(poll_counts)

            with client.websocket_connect("/ws/projects/project-a") as second:
                assert second.receive_json()["type"] == "connected"
                for _ in range(3):
                    second.receive_json()
                # The second client is served entirely from the shared feed's
                # cached snapshot -- attaching it must not trigger a new poll
                # of either kind.
                assert poll_counts == after_first


def test_project_feed_uses_active_snapshot_cadence_only_while_work_is_in_flight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(project_ws, "_ACTIVE_SNAPSHOT_POLL_INTERVAL", 5.0)
    monkeypatch.setattr(project_ws, "_SNAPSHOT_POLL_INTERVAL", 30.0)

    async def unused_snapshot(_project_id: str) -> dict[str, Any]:
        return {"project": {}, "workers": [], "frames": []}

    feed = project_ws._ProjectFeed(
        "project-a",
        tmp_path / "project-a",
        ProjectWebSocketDependencies(
            ensure_project_dir=lambda _project_id: None,  # type: ignore[arg-type]
            set_project_context=lambda _dir: object(),
            reset_project_context=lambda _token: None,
            log=lambda *_args, **_kwargs: None,
            workspace_snapshot=unused_snapshot,
            project_workers_payload=lambda _project_id: None,  # type: ignore[arg-type]
            get_project_asset_revision=lambda: 1,
            get_project_asset_event=lambda: None,
        ),
    )

    feed.workers = [{"id": "worker-1", "status": "running"}]
    assert feed._snapshot_poll_interval() == 5.0

    feed.workers = [{"id": "worker-1", "status": "error"}]
    assert feed._snapshot_poll_interval() == 30.0


def test_worker_status_flip_is_a_checkpoint_change() -> None:
    """A running -> complete flip must refresh the snapshot immediately.

    script_generation never reports ``completedCount``/``lastCompleted``, so
    before this the signature was identical on both sides of completion and
    the feed only pushed a worker_snapshot; the project status (and with it
    the script gate) waited for the idle 30 s snapshot cadence.
    """
    running = [{"id": "script_generation", "status": "running", "completedCount": 0}]
    complete = [{"id": "script_generation", "status": "complete", "completedCount": 0}]
    assert project_ws._ProjectFeed._checkpoint_signature(
        running
    ) != project_ws._ProjectFeed._checkpoint_signature(complete)

    # Progress-only churn on an unchanged status is still not a checkpoint.
    early = [{"id": "script_generation", "status": "running", "progress": 10}]
    later = [{"id": "script_generation", "status": "running", "progress": 40}]
    assert project_ws._ProjectFeed._checkpoint_signature(
        early
    ) == project_ws._ProjectFeed._checkpoint_signature(later)


def test_progressive_events_are_replayed_per_authenticated_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A shared project feed must never share owner-scoped durable events."""
    from web.sidecar_identity_context import _request_user_var, current_request_user

    monkeypatch.setattr(project_ws, "_SNAPSHOT_POLL_INTERVAL", 3600.0)
    monkeypatch.setattr(project_ws, "_ACTIVE_SNAPSHOT_POLL_INTERVAL", 3600.0)
    monkeypatch.setattr(project_ws, "_WORKER_POLL_INTERVAL", 3600.0)
    monkeypatch.setattr(project_ws, "_PROGRESSIVE_POLL_SECONDS", 0.01)
    owner_events = {
        "owner-a": {"project": [
            {"sequence": 1, "event_id": "a-story", "kind": "story_atom"},
        ], "run": [
            {"sequence": 1, "event_id": "a-frame", "kind": "frame"},
        ]},
        "owner-b": {"project": [
            {"sequence": 1, "event_id": "b-story", "kind": "story_atom"},
        ], "run": [
            {"sequence": 1, "event_id": "b-reference", "kind": "reference_asset"},
        ]},
    }
    reads: list[tuple[str, int, int, str]] = []
    owner_a_reads = 0

    async def replay(
        project_id: str, owner_id: str, after_project_sequence: int,
        after_run_sequence: int, cursor_run_id: str
    ) -> dict[str, Any]:
        nonlocal owner_a_reads
        reads.append((owner_id, after_project_sequence, after_run_sequence, cursor_run_id))
        if owner_id == "owner-a":
            owner_a_reads += 1
            if owner_a_reads > 1:
                # Simulate a new current run: its sequence starts independently
                # at one, and the old cursor must not skip its first event.
                return {
                    "runId": "run-owner-a-next",
                    "projectEvents": [],
                    "runEvents": [{"sequence": 1, "event_id": "a-next-run", "kind": "frame"}],
                }
        if cursor_run_id != f"run-{owner_id}":
            after_run_sequence = 0
        return {
            "runId": f"run-{owner_id}",
            "projectEvents": [event for event in owner_events[owner_id]["project"]
                              if event["sequence"] > after_project_sequence],
            "runEvents": [event for event in owner_events[owner_id]["run"]
                          if event["sequence"] > after_run_sequence],
        }

    async def snapshot(project_id: str) -> dict[str, Any]:
        return {"project": {"id": project_id}, "workers": [], "frames": []}

    app = FastAPI()
    app.include_router(create_project_ws_router(ProjectWebSocketDependencies(
        ensure_project_dir=lambda project_id: _resolved(tmp_path / project_id),
        set_project_context=lambda _dir: object(),
        reset_project_context=lambda _token: None,
        log=lambda *_args, **_kwargs: None,
        workspace_snapshot=snapshot,
        project_workers_payload=lambda _project_id: _empty_list(),
        get_project_asset_revision=lambda: 1,
        get_project_asset_event=lambda: None,
        bind_user_context=lambda socket: _request_user_var.set(current_request_user(socket)),
        reset_user_context=_request_user_var.reset,
        progressive_run_events=replay,
    )))

    with TestClient(app) as client:
        with client.websocket_connect(
            "/ws/projects/shared-project?after_run_id=run-owner-a&after_project_sequence=0&after_run_sequence=0",
            headers={"x-morpheuswire-user-id": "owner-a"},
        ) as first:
            assert first.receive_json()["type"] == "connected"
            for _ in range(3):
                first.receive_json()
            first_project_event = first.receive_json()
            first_run_event = first.receive_json()
            assert first_project_event["type"] == "progressive_run_event"
            assert first_project_event["scope"] == "project"
            assert first_project_event["runId"] is None
            assert first_project_event["data"]["event_id"] == "a-story"
            assert first_run_event["type"] == "progressive_run_event"
            assert first_run_event["scope"] == "run"
            assert first_run_event["runId"] == "run-owner-a"
            assert first_run_event["data"]["event_id"] == "a-frame"
            next_run_event = first.receive_json()
            assert next_run_event["type"] == "progressive_run_event"
            assert next_run_event["scope"] == "run"
            assert next_run_event["runId"] == "run-owner-a-next"
            assert next_run_event["seq"] == 1
            assert next_run_event["data"]["event_id"] == "a-next-run"

        with client.websocket_connect(
            "/ws/projects/shared-project",
            headers={"x-morpheuswire-user-id": "owner-b"},
        ) as second:
            assert second.receive_json()["type"] == "connected"
            for _ in range(3):
                second.receive_json()
            second_project_event = second.receive_json()
            second_run_event = second.receive_json()
            assert second_project_event["type"] == "progressive_run_event"
            assert second_project_event["scope"] == "project"
            assert second_project_event["data"]["event_id"] == "b-story"
            assert second_run_event["type"] == "progressive_run_event"
            assert second_run_event["scope"] == "run"
            assert second_run_event["runId"] == "run-owner-b"
            assert second_run_event["data"]["event_id"] == "b-reference"

    assert all(owner_id in {"owner-a", "owner-b"} for owner_id, *_ in reads)
    assert ("owner-a", 0, 0, "run-owner-a") in reads
    assert ("owner-b", 0, 0, "") in reads
    assert all(
        event["event_id"].startswith("b-")
        for scope_events in owner_events["owner-b"].values()
        for event in scope_events
    )


async def _resolved(value: Path) -> Path:
    return value


async def _empty_list() -> list[dict[str, Any]]:
    return []
