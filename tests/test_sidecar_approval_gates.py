from __future__ import annotations

from typing import Any

import pytest

from web.sidecar_approval_gates import (
    apply_gate_approval,
    approval_key,
    approval_keys_to_revoke,
    current_gate_for_approval_gate,
    implied_approval_keys,
    missing_prior_approval_keys,
    normalize_gate,
    sync_checkpoint_state_to_supabase,
    target_phase_threshold_for_gate_revoke,
)


def test_approval_key_maps_gate_aliases() -> None:
    assert normalize_gate(" References ") == "references"
    assert approval_key("skeleton") == "skeletonApprovedAt"
    assert approval_key("entity_review") == "preAssetsApprovedAt"
    assert approval_key("reference") == "referencesApprovedAt"
    assert approval_key("script_review") == "scriptApprovedAt"
    assert approval_key("missing") is None
    assert implied_approval_keys("timeline") == (
        "skeletonApprovedAt",
        "preAssetsApprovedAt",
        "referencesApprovedAt",
        "scriptApprovedAt",
        "timelineApprovedAt",
    )


def test_current_gate_for_approval_gate_maps_aliases() -> None:
    assert current_gate_for_approval_gate("entity") == "entity_review"
    assert current_gate_for_approval_gate("pre_assets") == "entity_review"
    assert current_gate_for_approval_gate("references") == "references"
    assert current_gate_for_approval_gate("script") == "script_review"
    assert current_gate_for_approval_gate("video") == "video"
    assert current_gate_for_approval_gate("missing") is None


def test_approval_keys_to_revoke_clears_selected_and_downstream_rungs() -> None:
    assert approval_keys_to_revoke("references") == (
        "referencesApprovedAt",
        "scriptApprovedAt",
        "timelineApprovedAt",
        "videoApprovedAt",
    )
    assert approval_keys_to_revoke("missing") == ()


def test_missing_prior_approval_keys_prevents_active_project_gate_skips() -> None:
    assert missing_prior_approval_keys("script", {}) == (
        "skeletonApprovedAt",
        "preAssetsApprovedAt",
        "referencesApprovedAt",
    )
    assert missing_prior_approval_keys(
        "script",
        {
            "skeletonApprovedAt": "one",
            "preAssetsApprovedAt": "two",
            "referencesApprovedAt": "three",
        },
    ) == ()
    assert missing_prior_approval_keys("missing", {}) == ()


def test_target_phase_threshold_for_gate_revoke_maps_downstream_work() -> None:
    assert target_phase_threshold_for_gate_revoke("skeleton") == 2
    assert target_phase_threshold_for_gate_revoke("pre_asset") == 4
    assert target_phase_threshold_for_gate_revoke("references") == 5
    assert target_phase_threshold_for_gate_revoke("script") == 5
    assert target_phase_threshold_for_gate_revoke("timeline") == 6
    assert target_phase_threshold_for_gate_revoke("video") == 6


def test_apply_gate_approval_updates_state_and_persists() -> None:
    saved: list[dict[str, Any]] = []
    state: dict[str, Any] = {"approvals": {"skeletonApprovedAt": "old"}}

    approvals = apply_gate_approval(
        state,
        "references",
        save_workspace_state_file=lambda item: saved.append(dict(item)),
        now_iso=lambda: "2026-05-14T12:00:00+00:00",
    )

    assert approvals == {
        "skeletonApprovedAt": "old",
        "preAssetsApprovedAt": "2026-05-14T12:00:00+00:00",
        "referencesApprovedAt": "2026-05-14T12:00:00+00:00",
    }
    assert state["approvals"] == approvals
    assert saved == [{"approvals": approvals}]


def test_apply_gate_approval_backfills_prior_gate_approvals() -> None:
    approvals = apply_gate_approval(
        {"approvals": {}},
        "timeline",
        save_workspace_state_file=lambda _item: None,
        now_iso=lambda: "2026-05-14T12:00:00+00:00",
    )

    assert approvals == {
        "skeletonApprovedAt": "2026-05-14T12:00:00+00:00",
        "preAssetsApprovedAt": "2026-05-14T12:00:00+00:00",
        "referencesApprovedAt": "2026-05-14T12:00:00+00:00",
        "scriptApprovedAt": "2026-05-14T12:00:00+00:00",
        "timelineApprovedAt": "2026-05-14T12:00:00+00:00",
    }


def test_apply_gate_approval_rejects_unknown_gate() -> None:
    with pytest.raises(ValueError, match="Unknown approval gate"):
        apply_gate_approval({}, "missing", save_workspace_state_file=lambda _state: None)


@pytest.mark.asyncio
async def test_sync_checkpoint_state_to_supabase_updates_persistence() -> None:
    calls: list[dict[str, Any]] = []

    class FakePersistence:
        async def update_user_project_checkpoint_state(self, project_id: str, approvals: dict[str, Any], *, current_gate: str | None) -> None:
            calls.append({"project_id": project_id, "approvals": approvals, "current_gate": current_gate})

    await sync_checkpoint_state_to_supabase(
        "project_1",
        {"timelineApprovedAt": "now"},
        current_gate="timeline",
        persistence=FakePersistence(),
        log_exception=lambda *args, **kwargs: None,
    )

    assert calls == [
        {
            "project_id": "project_1",
            "approvals": {"timelineApprovedAt": "now"},
            "current_gate": "timeline",
        }
    ]


@pytest.mark.asyncio
async def test_sync_checkpoint_state_to_supabase_logs_failures() -> None:
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    class FailingPersistence:
        async def update_user_project_checkpoint_state(self, *_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError("boom")

    await sync_checkpoint_state_to_supabase(
        "project_1",
        None,
        current_gate=None,
        persistence=FailingPersistence(),
        log_exception=lambda *args, **kwargs: logs.append((args, kwargs)),
    )

    assert logs[0][0][0:2] == ("SupabasePersistence", "checkpoint_state_sync_failed")
    assert logs[0][1]["project_id"] == "project_1"
    assert logs[0][1]["current_gate"] is None
