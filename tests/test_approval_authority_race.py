"""Characterization of the checkpoint approval lost-update race.

These tests run the real ProjectsPersistence PATCH method and the real
Story Atom gate mapping helpers against a deterministic PostgREST-shaped row.
The fake only supplies database transport; it deliberately applies each PATCH
as the current implementation does (by project id, without a revision CAS).
"""
from __future__ import annotations

import asyncio

from persistence import SupabasePersistence, SupabaseSettings
from persistence.projects import USER_PROJECTS_TABLE
from pipeline.storyatom.progression import _approved
from web.sidecar_approval_gates import (
    APPROVAL_LADDER,
    approval_keys_to_revoke,
    apply_gate_approval,
)


PROJECT_ID = "project_race_fixture"
INITIAL_APPROVALS = {
    "skeletonApprovedAt": "2026-10-01T10:00:00Z",
    "preAssetsApprovedAt": "2026-10-01T10:01:00Z",
    "referencesApprovedAt": "2026-10-01T10:02:00Z",
    "scriptApprovedAt": "2026-10-01T10:03:00Z",
    "timelineApprovedAt": "2026-10-01T10:04:00Z",
    "videoApprovedAt": "2026-10-01T10:05:00Z",
}


def _client_and_row(*, pause_first_patch: bool = False):
    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="test-only",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=60,
        )
    )
    row = {
        "id": PROJECT_ID,
        "current_gate": "video",
        **{
            key.replace("ApprovedAt", "_approved_at").replace(
                "skeleton", "skeleton"
            ): value
            for key, value in INITIAL_APPROVALS.items()
        },
    }
    # Keep the mapping explicit: it mirrors USER_PROJECT_APPROVAL_COLUMNS.
    row.update(
        {
            "skeleton_approved_at": INITIAL_APPROVALS["skeletonApprovedAt"],
            "pre_assets_approved_at": INITIAL_APPROVALS["preAssetsApprovedAt"],
            "references_approved_at": INITIAL_APPROVALS["referencesApprovedAt"],
            "script_approved_at": INITIAL_APPROVALS["scriptApprovedAt"],
            "timeline_approved_at": INITIAL_APPROVALS["timelineApprovedAt"],
            "video_approved_at": INITIAL_APPROVALS["videoApprovedAt"],
        }
    )
    first_patch_entered = asyncio.Event()
    release_first_patch = asyncio.Event()
    patch_count = 0

    async def select_rows(table, *, filters, columns="*"):
        assert table == USER_PROJECTS_TABLE
        assert filters["id"] == f"eq.{PROJECT_ID}"
        return [dict(row)]

    async def request(method, path, **kwargs):
        nonlocal patch_count
        assert method == "PATCH"
        assert path == f"/rest/v1/{USER_PROJECTS_TABLE}"
        assert kwargs["params"] == {"id": f"eq.{PROJECT_ID}"}
        patch_count += 1
        if pause_first_patch and patch_count == 1:
            first_patch_entered.set()
            await release_first_patch.wait()
        # PostgREST applies a PATCH atomically, but the caller's full-map write
        # still replaces every gate column represented in its JSON body.
        row.update(kwargs["json"])

    client.select_rows = select_rows
    client._request = request
    return client, row, first_patch_entered, release_first_patch


async def _approve_video(client) -> None:
    durable = await client.fetch_user_project_approvals(PROJECT_ID)
    state = {"approvals": dict(durable or {})}
    approvals = apply_gate_approval(
        state,
        "video",
        save_workspace_state_file=lambda _state: None,
        now_iso=lambda: "2026-10-03T12:00:00Z",
    )
    await client.update_user_project_checkpoint_state(
        PROJECT_ID, approvals, current_gate=None
    )


async def _revoke_script_and_successors(client) -> None:
    durable = await client.fetch_user_project_approvals(PROJECT_ID)
    approvals = dict(durable or {})
    for key in approval_keys_to_revoke("script"):
        approvals.pop(key, None)
    await client.update_user_project_checkpoint_state(
        PROJECT_ID, approvals, current_gate="script_review"
    )


def test_stale_approval_patch_after_revoke_restores_revoked_frontier():
    async def scenario():
        client, row, approve_entered, release_approve = _client_and_row(
            pause_first_patch=True
        )
        # The click reads and composes its full approval map before pausing at
        # the network boundary, just like a request already in flight.
        stale_approve = asyncio.create_task(_approve_video(client))
        await approve_entered.wait()
        await _revoke_script_and_successors(client)
        release_approve.set()
        await stale_approve
        return client, row

    _client, row = asyncio.run(scenario())
    assert row["script_approved_at"] == INITIAL_APPROVALS["scriptApprovedAt"]
    assert row["timeline_approved_at"] == INITIAL_APPROVALS["timelineApprovedAt"]
    assert row["video_approved_at"] == INITIAL_APPROVALS["videoApprovedAt"]


def test_revoke_patch_last_clears_approval_frontier():
    async def scenario():
        client, row, _entered, _release = _client_and_row()
        await _approve_video(client)
        await _revoke_script_and_successors(client)
        return row

    row = asyncio.run(scenario())
    assert row["script_approved_at"] is None
    assert row["timeline_approved_at"] is None
    assert row["video_approved_at"] is None


def test_future_approval_stamp_cannot_grant_prior_authority():
    # A corrupted/legacy future stamp must not authorize an earlier gate.
    future_only = {"videoApprovedAt": "2026-10-03T12:00:00Z"}
    assert APPROVAL_LADDER[-1] == "videoApprovedAt"
    assert _approved(future_only, "script") is False
