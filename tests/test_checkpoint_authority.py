from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from fastapi import HTTPException

import web.sidecar_app as sidecar
from web.routes.skeleton import (
    SkeletonRouteDependencies,
    UIChangeRequest,
    create_skeleton_router,
)
from web.checkpoint_authority import (
    CheckpointCommand,
    commit_command,
    is_recorded,
    read_authority,
    require_command,
)


PROJECT_ID = "project_checkpoint_authority_test"
OWNER_ID = "c4af912e-4f25-4c61-b798-c2c88acd7b54"
COMMAND_ID = "51bfce74-709d-4fdb-84a8-e96ec7b8c612"
REVIEW_BINDING = {
    "source_assets": [{"assetId": "src-1", "revision": "sha256:source"}],
    "review_assets": [{"assetId": "review-1", "revision": "sha256:review"}],
    "producer_jobs": [{"jobKey": "script_generation", "jobId": "job-1"}],
}


def _command(**updates) -> CheckpointCommand:
    payload = {
        "commandId": COMMAND_ID,
        "expectedApprovalRevision": 7,
        "reviewBinding": REVIEW_BINDING,
    }
    payload.update(updates)
    return require_command(payload)


def test_missing_or_partial_approval_command_fails_closed() -> None:
    with pytest.raises(HTTPException) as missing:
        require_command(None)
    assert missing.value.status_code == 428
    assert missing.value.detail["error"] == "checkpoint_command_required"

    with pytest.raises(HTTPException) as partial:
        require_command({"commandId": COMMAND_ID})
    assert partial.value.status_code == 422

    with pytest.raises(HTTPException) as malformed:
        require_command({
            "commandId": "not-a-uuid",
            "expectedApprovalRevision": 7,
            "reviewBinding": REVIEW_BINDING,
        })
    assert malformed.value.status_code == 422


@pytest.mark.parametrize("revision", [True, -1, 1.5, "7", 9223372036854775808])
def test_approval_revision_requires_a_canonical_nonnegative_bigint(revision):
    with pytest.raises(HTTPException) as error:
        _command(expectedApprovalRevision=revision)
    assert error.value.status_code == 422


def test_approval_revision_bigint_max_is_valid_input():
    assert _command(expectedApprovalRevision=9223372036854775807).expectedApprovalRevision == 9223372036854775807


@pytest.mark.parametrize("marker,status,code", [
    ("approval_job_owner_mismatch", 403, "checkpoint_forbidden"),
    ("approval_paid_job_owner_mismatch", 403, "checkpoint_forbidden"),
    ("approval_job_owner_immutable", 403, "checkpoint_forbidden"),
    ("approval_authority_revision_invalid", 409, "checkpoint_revision_conflict"),
    ("approval_paid_revision_invalid", 409, "checkpoint_revision_conflict"),
    ("approval_paused_admission_identity_immutable", 409, "checkpoint_dispatch_pending"),
    ("approval_admitted_job_id_immutable", 409, "checkpoint_dispatch_pending"),
])
def test_owner_and_revision_guard_errors_have_safe_public_labels(marker, status, code):
    from web.checkpoint_authority import checkpoint_problem
    problem = checkpoint_problem(RuntimeError(f"{marker} owner=private-owner payload=private-review"))
    assert problem.status_code == status
    assert problem.detail["error"] == code
    assert "private-" not in str(problem.detail)


@pytest.mark.asyncio
async def test_revoke_rpc_receives_stable_command_payload_including_feedback() -> None:
    calls: list[dict] = []

    class Persistence:
        async def checkpoint_command(self, **kwargs):
            calls.append(kwargs)
            return {"approvalRevision": 8, "replayed": bool(len(calls) > 1)}

    command = _command()
    first = await commit_command(
        Persistence(), PROJECT_ID, OWNER_ID, "script", command,
        action="revoke", feedback="  Rework the final scene.  ",
    )
    second = await commit_command(
        Persistence(), PROJECT_ID, OWNER_ID, "script", command,
        action="revoke", feedback="Rework the final scene.",
    )

    expected = {
        "project_id": PROJECT_ID,
        "actor_user_id": OWNER_ID,
        "command_id": COMMAND_ID,
        "action": "revoke",
        "gate": "script",
        "expected_revision": 7,
        "evidence": {**REVIEW_BINDING, "feedback": "Rework the final scene."},
    }
    assert calls == [expected, expected]
    assert first["replayed"] is False
    assert second["replayed"] is True
    assert UUID(calls[0]["command_id"]) == UUID(COMMAND_ID)


@pytest.mark.asyncio
async def test_database_errors_are_mapped_without_private_details() -> None:
    class Persistence:
        async def checkpoint_command(self, **_kwargs):
            raise RuntimeError("database credential=private-token evidence=private-review")

    with pytest.raises(HTTPException) as excinfo:
        await commit_command(Persistence(), PROJECT_ID, OWNER_ID, "script", _command())

    assert excinfo.value.status_code == 503
    assert excinfo.value.detail["error"] == "checkpoint_authority_unavailable"
    assert "private-token" not in str(excinfo.value.detail)
    assert "private-review" not in str(excinfo.value.detail)


@pytest.mark.asyncio
async def test_owner_mismatch_returns_safe_forbidden_problem() -> None:
    class Persistence:
        async def checkpoint_review(self, _project_id, _actor_id):
            raise RuntimeError("approval_owner_or_project_mismatch owner=private-user")

    with pytest.raises(HTTPException) as excinfo:
        await read_authority(Persistence(), PROJECT_ID, OWNER_ID)

    assert excinfo.value.status_code == 403
    assert excinfo.value.detail["error"] == "checkpoint_forbidden"
    assert "private-user" not in str(excinfo.value.detail)


@pytest.mark.asyncio
async def test_recorded_command_lookup_is_only_a_locator_and_never_calls_commit() -> None:
    calls: list[tuple[str, str]] = []

    class Persistence:
        async def fetch_checkpoint_command(self, project_id, command_id):
            calls.append((project_id, command_id))
            return {"command_id": command_id}

    assert await is_recorded(Persistence(), PROJECT_ID, _command()) is True
    assert calls == [(PROJECT_ID, COMMAND_ID)]


@pytest.mark.asyncio
async def test_script_review_binding_adds_scope_aware_dispatch_proof(tmp_path, monkeypatch) -> None:
    authority = {"approvalRevision": 9, "gates": {"script": {"evidence": dict(REVIEW_BINDING)}}}

    class Persistence:
        async def checkpoint_review(self, project_id, actor_id):
            assert project_id == PROJECT_ID
            assert actor_id == OWNER_ID
            return authority

    monkeypatch.setattr(sidecar, "supabase_http_client", object())
    monkeypatch.setattr(sidecar, "get_projects_persistence", lambda _client: Persistence())
    monkeypatch.setattr(sidecar, "current_request_user_ctx", lambda: {"id": OWNER_ID})
    monkeypatch.setattr(sidecar, "_assert_project", lambda _project_id: tmp_path)
    monkeypatch.setattr("pipeline.project_runtime_config.read_project_scopes", lambda _path: ["film"])
    monkeypatch.setattr("pipeline.production.runs.production_director_enabled", lambda: True)

    result = await sidecar._checkpoint_review(PROJECT_ID)

    assert result["gates"]["script"]["evidence"] == {
        **REVIEW_BINDING,
        "dispatch_jobs": ["production_prepare", "frame_generation"],
    }


@pytest.mark.asyncio
async def test_failed_canonical_commit_prevents_projection_spend_and_spawn(tmp_path, monkeypatch) -> None:
    command = _command()
    side_effects: list[str] = []

    class Persistence:
        async def fetch_checkpoint_command(self, _project_id, _command_id):
            return None

    async def refresh(*_args, **_kwargs):
        return None

    async def canonical_review(_project_id):
        return {"gates": {"script": {
            "evidence": REVIEW_BINDING,
            "outputRevision": "accepted-revision-17",
        }}}

    async def failed_commit(*_args, **_kwargs):
        raise HTTPException(503, detail={"error": "checkpoint_authority_unavailable"})

    async def forbidden_effect(*_args, **_kwargs):
        side_effects.append("async-effect")

    monkeypatch.setattr(sidecar, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(sidecar, "get_projects_persistence", lambda _client: Persistence())
    monkeypatch.setattr(sidecar, "supabase_http_client", object())
    monkeypatch.setattr(sidecar, "_assert_project", lambda _project_id: tmp_path)
    monkeypatch.setattr(sidecar, "_refresh_project_scaffold", refresh)
    monkeypatch.setattr(sidecar, "_workspace_state", lambda: {"approvals": {}})
    monkeypatch.setattr(sidecar, "_checkpoint_review", canonical_review)
    monkeypatch.setattr(
        "web.authoring_gate.require_authoring_gate",
        lambda _project_dir, _gate: "accepted-revision-17",
    )
    monkeypatch.setattr(sidecar, "_checkpoint_command", failed_commit)
    monkeypatch.setattr(sidecar, "_save_workspace_state_file", lambda _state: side_effects.append("save"))
    monkeypatch.setattr(sidecar, "_sync_checkpoint_state_to_supabase", forbidden_effect)
    monkeypatch.setattr(sidecar, "_spawn_pipeline_phase_job", forbidden_effect)
    monkeypatch.setattr(sidecar, "_authorize_paid_stage_spend", forbidden_effect)
    monkeypatch.setattr(sidecar, "current_request_user_ctx", lambda: {"id": OWNER_ID})
    monkeypatch.setattr("web.checkpoint_authority.is_recorded", lambda *_args: asyncio.sleep(0, result=False))

    class Graph:
        ready = False

    monkeypatch.setattr("pipeline.storyatom.graph_handle.open_story_atom_graph", lambda _path: Graph())
    monkeypatch.setattr(sidecar, "_workspace_snapshot_async", lambda *_args: asyncio.sleep(0, result={}))

    with pytest.raises(HTTPException) as excinfo:
        await sidecar._continue_workflow_gate(
            PROJECT_ID, "script", command=command,
        )

    assert excinfo.value.status_code == 503
    assert side_effects == []


def test_request_changes_failed_canonical_commit_prevents_cache_and_edit_side_effects(tmp_path) -> None:
    effects: list[str] = []

    async def failed_commit(*_args, **_kwargs):
        effects.append("commit")
        raise HTTPException(503, detail={"error": "checkpoint_authority_unavailable"})

    async def no_async_effect(*_args, **_kwargs):
        effects.append("async-side-effect")

    deps = SkeletonRouteDependencies(
        assert_project=lambda _project_id: tmp_path,
        load_json=lambda *_args: {},
        workspace_snapshot=lambda _project_id: {},
        workspace_snapshot_async=lambda _project_id: asyncio.sleep(0, result={}),
        spawn_pipeline_phase_job=no_async_effect,
        continue_workflow_gate=no_async_effect,
        workspace_state=lambda: {"approvals": {"scriptApprovedAt": "old"}},
        refresh_checkpoint_state=lambda *_args: asyncio.sleep(0, result={}),
        save_workspace_state_file=lambda _state: effects.append("save"),
        sync_checkpoint_state_to_supabase=no_async_effect,
        approval_key=lambda _gate: "scriptApprovedAt",
        approval_keys_to_revoke=lambda _gate: ("scriptApprovedAt",),
        current_gate_for_approval_gate=lambda _gate: "script_review",
        target_phase_threshold_for_gate_revoke=lambda _gate: 5,
        mark_pipeline_invalidation=lambda *_args, **_kwargs: effects.append("invalidate"),
        record_approval_revocations=lambda *_args, **_kwargs: effects.append("ledger-revoke"),
        active_queue_jobs=lambda _project_id: asyncio.sleep(0, result=[]),
        cancel_queue_job=no_async_effect,
        log_exception=lambda *_args, **_kwargs: None,
        log_event=lambda *_args, **_kwargs: None,
        run_checkpoint_change_request=lambda *_args: effects.append("edit"),
        checkpoint_command=failed_commit,
    )
    endpoint = next(
        route.endpoint for route in create_skeleton_router(deps).routes
        if getattr(route, "path", "").endswith("/request-changes")
    )
    request = object()
    req = UIChangeRequest(
        gate="script",
        commandId=COMMAND_ID,
        expectedApprovalRevision=7,
        reviewBinding=REVIEW_BINDING,
        feedback="Change the final scene.",
    )

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(endpoint(PROJECT_ID, req, request))

    assert excinfo.value.status_code == 503
    assert effects == ["commit"]


@pytest.mark.asyncio
async def test_lost_ack_recovers_current_pending_dispatch_after_projection_and_hydration(tmp_path, monkeypatch):
    events = []
    admission = {"command_id": COMMAND_ID, "revision": 7, "required_gate": "script", "source_assets": []}
    state = {"approvals": {"videoApprovedAt": "stale"}}

    class Persistence:
        async def checkpoint_dispatch_pending(self, project, actor):
            events.append("pending")
            return [{"commandId": COMMAND_ID, "jobKey": "frame_generation", "admission": admission}]

    async def review(_project):
        return {"approvalRevision": 7, "approvals": {"scriptApprovedAt": "current"}}

    async def hydrate(*_args, **_kwargs):
        events.append("hydrate")

    async def spawn(job, phase, **kwargs):
        assert job == "frame_generation" and phase == 5
        assert kwargs["approval_authority"] == admission
        assert state["approvals"] == {"scriptApprovedAt": "current"}
        events.append("spawn")

    monkeypatch.setattr(sidecar, "_assert_project", lambda _project: tmp_path)
    monkeypatch.setattr(sidecar, "get_projects_persistence", lambda _client: Persistence())
    monkeypatch.setattr(sidecar, "_checkpoint_review", review)
    monkeypatch.setattr(sidecar, "_workspace_state", lambda: state)
    monkeypatch.setattr(sidecar, "_save_workspace_state_file", lambda _state: events.append("projection"))
    monkeypatch.setattr(sidecar, "current_request_user_ctx", lambda: {"id": OWNER_ID})
    monkeypatch.setattr(sidecar, "_refresh_project_scaffold", hydrate)
    monkeypatch.setattr(sidecar, "_spawn_pipeline_phase_job", spawn)
    monkeypatch.setattr(sidecar, "_pipeline_spawn_kwargs", lambda *_args: {})
    await sidecar._recover_checkpoint_dispatch(PROJECT_ID, _command())
    assert events == ["projection", "pending", "hydrate", "spawn"]


@pytest.mark.asyncio
async def test_withdrawn_receipt_does_not_restore_cache_or_dispatch(tmp_path, monkeypatch):
    effects = []
    state = {"approvals": {"scriptApprovedAt": "stale"}}

    class Persistence:
        async def checkpoint_dispatch_pending(self, *_args):
            return []

    monkeypatch.setattr(sidecar, "_assert_project", lambda _project: tmp_path)
    monkeypatch.setattr(sidecar, "get_projects_persistence", lambda _client: Persistence())
    monkeypatch.setattr(sidecar, "_checkpoint_review", lambda _project: asyncio.sleep(
        0, result={"approvalRevision": 8, "approvals": {}}))
    monkeypatch.setattr(sidecar, "_workspace_state", lambda: state)
    monkeypatch.setattr(sidecar, "_save_workspace_state_file", lambda _state: None)
    monkeypatch.setattr(sidecar, "current_request_user_ctx", lambda: {"id": OWNER_ID})
    monkeypatch.setattr(sidecar, "_refresh_project_scaffold", lambda *_args, **_kwargs: effects.append("hydrate"))
    monkeypatch.setattr(sidecar, "_spawn_pipeline_phase_job", lambda *_args, **_kwargs: effects.append("spawn"))
    await sidecar._recover_checkpoint_dispatch(PROJECT_ID, _command())
    assert state["approvals"] == {}
    assert effects == []


@pytest.mark.asyncio
async def test_canonical_frame_edit_is_blocked_before_mutation_until_withdrawal(monkeypatch):
    monkeypatch.setattr(sidecar, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(sidecar, "_checkpoint_review", lambda _project: asyncio.sleep(
        0, result={"approvals": {"scriptApprovedAt": "current"}}))
    with pytest.raises(HTTPException) as error:
        await sidecar._assert_checkpoint_edit_authority(PROJECT_ID)
    assert error.value.status_code == 409
    assert error.value.detail["error"] == "checkpoint_edit_requires_withdrawal"
    monkeypatch.setattr(sidecar, "_checkpoint_review", lambda _project: asyncio.sleep(
        0, result={"approvals": {}}))
    await sidecar._assert_checkpoint_edit_authority(PROJECT_ID)
