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
    state: dict[str, Any] = {}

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
