from __future__ import annotations

from typing import Any

import pytest
from fastapi import HTTPException

from web.sidecar_approval_runtime import SidecarApprovalRuntime


class FakeProjectsPersistence:
    def __init__(self, approvals: dict[str, str] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.approvals = approvals

    async def fetch_user_project_approvals(
        self, project_id: str
    ) -> dict[str, str] | None:
        assert project_id == "project_1"
        return self.approvals

    async def update_user_project_checkpoint_state(
        self,
        project_id: str,
        approvals: dict[str, Any],
        *,
        current_gate: str | None,
    ) -> None:
        self.calls.append(
            {
                "project_id": project_id,
                "approvals": approvals,
                "current_gate": current_gate,
            }
        )


def _runtime(saved: list[dict[str, Any]], persistence: FakeProjectsPersistence | None = None) -> SidecarApprovalRuntime:
    return SidecarApprovalRuntime(
        save_workspace_state_file=lambda state: saved.append(dict(state)),
        get_projects_persistence=lambda _client: persistence,
        get_http_client=lambda: object(),
        log_exception=lambda *_args, **_kwargs: None,
    )


def test_approval_runtime_maps_gates_and_rejects_unknown() -> None:
    runtime = _runtime([])

    assert runtime.approval_key("references") == "referencesApprovedAt"
    assert runtime.current_gate_for_approval_gate("reference") == "references"
    assert runtime.target_phase_threshold_for_gate_revoke("timeline") == 6
    with pytest.raises(HTTPException) as exc_info:
        runtime.approval_key("missing")
    assert exc_info.value.status_code == 400


def test_approval_runtime_applies_gate_and_saves_workspace_state() -> None:
    saved: list[dict[str, Any]] = []
    state: dict[str, Any] = {"approvals": {
        "skeletonApprovedAt": "outline", "preAssetsApprovedAt": "cast",
        "referencesApprovedAt": "references", "scriptApprovedAt": "script",
    }}

    approvals = _runtime(saved).apply_gate_approval(state, "timeline")

    assert "timelineApprovedAt" in approvals
    assert saved == [{"approvals": approvals}]


@pytest.mark.asyncio
async def test_approval_runtime_syncs_checkpoint_state_to_persistence() -> None:
    persistence = FakeProjectsPersistence()

    await _runtime([], persistence).sync_checkpoint_state_to_supabase(
        "project_1",
        {"timelineApprovedAt": "now"},
        current_gate="timeline",
    )

    assert persistence.calls == [
        {
            "project_id": "project_1",
            "approvals": {"timelineApprovedAt": "now"},
            "current_gate": "timeline",
        }
    ]


@pytest.mark.asyncio
async def test_approval_runtime_replaces_stale_local_approvals_from_durable_row() -> None:
    saved: list[dict[str, Any]] = []
    persistence = FakeProjectsPersistence(approvals={})

    state = await _runtime(saved, persistence).refresh_checkpoint_state_from_supabase(
        "project_1",
        {
            "approvals": {
                "skeletonApprovedAt": "old",
                "preAssetsApprovedAt": "stale",
            },
            "changeRequests": [],
        },
    )

    assert state == {"approvals": {}, "changeRequests": []}
    assert saved == [state]


@pytest.mark.asyncio
async def test_approval_runtime_fails_closed_when_durable_row_is_unavailable() -> None:
    persistence = FakeProjectsPersistence(approvals=None)

    with pytest.raises(HTTPException) as exc_info:
        await _runtime([], persistence).refresh_checkpoint_state_from_supabase(
            "project_1",
            {"approvals": {"preAssetsApprovedAt": "stale"}},
        )

    assert exc_info.value.status_code == 503


@pytest.mark.asyncio
async def test_read_reconcile_advances_a_replica_that_never_saw_the_approve() -> None:
    """`logs/` is not persisted, so a replica hydrates whatever frozen copy of
    ui_workspace_state.json Storage happens to hold. Live on
    `The Last Signal 24F` 2026-08-21: the sidecar read served the references
    gate for 10+ minutes after that gate was approved and the script authored,
    because only the durable row knew about the approval."""
    saved: list[dict[str, Any]] = []
    durable = {
        "skeletonApprovedAt": "t1",
        "preAssetsApprovedAt": "t2",
        "referencesApprovedAt": "t3",
    }
    persistence = FakeProjectsPersistence(approvals=durable)

    state = await _runtime(saved, persistence).reconcile_checkpoint_state_for_read(
        "project_1",
        {"approvals": {"skeletonApprovedAt": "t1", "preAssetsApprovedAt": "t2"}},
    )

    assert state["approvals"] == durable
    assert saved == [state]


@pytest.mark.asyncio
async def test_read_reconcile_keeps_local_state_when_the_row_is_unreachable() -> None:
    """The write path answers 503 here because approving on a stale ladder is
    unsafe. A read must not: refusing the snapshot makes the project
    unopenable, which is worse than serving the local cache."""

    class Exploding(FakeProjectsPersistence):
        async def fetch_user_project_approvals(self, project_id: str) -> dict[str, str]:
            raise RuntimeError("supabase unreachable")

    saved: list[dict[str, Any]] = []
    local = {"approvals": {"skeletonApprovedAt": "t1"}}

    state = await _runtime(saved, Exploding()).reconcile_checkpoint_state_for_read(
        "project_1", local
    )

    assert state == local
    assert saved == []

    saved.clear()
    state = await _runtime(
        saved, FakeProjectsPersistence(approvals=None)
    ).reconcile_checkpoint_state_for_read("project_1", local)

    assert state == local
    assert saved == []


@pytest.mark.asyncio
async def test_read_reconcile_does_not_rewrite_an_already_current_ladder() -> None:
    """This runs behind the workspace read, which the WS loop drives on a
    1 s / 5 s cadence. Rewriting the state file on every agreeing read would
    put a disk write in that loop for no state change."""
    saved: list[dict[str, Any]] = []
    approvals = {"skeletonApprovedAt": "t1", "referencesApprovedAt": "t3"}
    persistence = FakeProjectsPersistence(approvals=dict(approvals))

    state = await _runtime(saved, persistence).reconcile_checkpoint_state_for_read(
        "project_1", {"approvals": dict(approvals), "changeRequests": []}
    )

    assert state["approvals"] == approvals
    assert saved == []


@pytest.mark.asyncio
async def test_read_reconcile_applies_a_full_revocation() -> None:
    """An empty durable mapping is a real state (revoke), not a missing read,
    so it must replace a local ladder rather than be treated as 'no data'."""
    saved: list[dict[str, Any]] = []
    persistence = FakeProjectsPersistence(approvals={})

    state = await _runtime(saved, persistence).reconcile_checkpoint_state_for_read(
        "project_1", {"approvals": {"skeletonApprovedAt": "t1"}}
    )

    assert state["approvals"] == {}
    assert saved == [state]
