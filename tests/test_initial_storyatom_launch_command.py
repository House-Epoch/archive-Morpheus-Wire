"""Source and workspace reads cannot authorize paid initial authoring."""
from types import SimpleNamespace
from pathlib import Path
import uuid

import pytest

from persistence.pipeline_jobs import PipelineJobs, initial_storyatom_launch_request_id


def command():
    return {"id": "fe77524d-8fd8-493f-9ac9-50d0f47a44da", "project_id": "project_1", "owner_user_id": "owner_1",
            "launch_request_id": initial_storyatom_launch_request_id("project_1"),
            "job_key": "atom_outline", "contract_version": "morpheus.storyatom_launch/v1",
            "state": "accepted"}


async def read(rows):
    async def select(table, **kwargs):
        assert table == "morpheuswire_storyatom_launch_intents"
        assert kwargs["filters"]["owner_user_id"] == "eq.owner_1"
        assert kwargs["filters"]["project_id"] == "eq.project_1"
        return rows
    return await PipelineJobs.get_initial_storyatom_launch_intent(
        SimpleNamespace(select_rows=select), project_id="project_1", owner_user_id="owner_1")


@pytest.mark.asyncio
async def test_confirmed_absence_and_accepted_owner_command_are_distinct():
    assert await read([]) is None
    assert await read([command()]) == command()


@pytest.mark.asyncio
@pytest.mark.parametrize("field,value", [("owner_user_id", "other_owner"),
    ("project_id", "other_project"), ("launch_request_id", "other_command"),
    ("job_key", "script_generation"), ("contract_version", "unknown"),
    ("state", "unknown"), ("id", ""), ("id", True), ("id", "malformed")])
async def test_command_read_rejects_mismatched_identity_or_state(field, value):
    row = command()
    row[field] = value
    with pytest.raises(ValueError):
        await read([row])


@pytest.mark.asyncio
@pytest.mark.parametrize("rows", [None, {}, [None], [command(), command()]])
async def test_unconfirmed_lookup_is_not_treated_as_absence(rows):
    with pytest.raises(ValueError, match="read_unconfirmed"):
        await read(rows)


@pytest.mark.asyncio
async def test_concurrent_create_unique_conflict_rechecks_immutable_intent():
    from core.cloud_errors import SupabaseRequestError
    calls = []
    async def rpc(_name, _payload):
        calls.append(1)
        if len(calls) == 1:
            raise SupabaseRequestError("duplicate key value", database_code="23505")
        return [command()]
    result = await PipelineJobs.create_storyatom_launch_intent(
        SimpleNamespace(rpc=rpc, _single_rpc_row=PipelineJobs._single_rpc_row),
        project_id="project_1", owner_user_id="owner_1",
        launch_request_id=initial_storyatom_launch_request_id("project_1"))
    assert result == command()
    assert len(calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome,status", [
    ("published", "queued"), ("replayed", "queued"),
    ("worker_owned", "running"), ("worker_owned", "complete"),
    ("worker_owned", "queued"), ("blocked", "error")])
async def test_initial_spawn_uses_only_atomic_publication_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str, status: str,
):
    import web.sidecar_app as server
    from pipeline.production import runs
    from pipeline.storyatom import consumption
    from core import economy, quotas

    project = tmp_path / "project_1"
    project.mkdir()
    owner = str(uuid.uuid4())
    winner = {"status": status, "progress": 17, "message": "winning job",
              "active_phase": 1, "target_phase": 1,
              "payload": {"correlation_id": "winning-correlation"}}
    calls = []
    class Persistence:
        async def get_pipeline_job(self, *_args):
            return None
        async def sync_project_tree(self, *_args):
            return {"synced": 0, "skipped": 0}
        async def create_storyatom_launch_intent(self, **kwargs):
            calls.append(("create", kwargs))
            return {"id": command()["id"], "state": "accepted"}
        async def publish_initial_storyatom_job(self, **kwargs):
            calls.append(("publish", kwargs))
            return {"outcome": outcome, "job": winner, "reason": None}
        async def update_pipeline_job(self, **kwargs):
            pytest.fail("Initial launch used generic queue upsert")
    persistence = Persistence()
    async def no_refresh(*_args, **_kwargs):
        return None
    async def no_completed(*_args, **_kwargs):
        return ""
    async def no_active(*_args):
        return []
    async def no_team(*_args):
        return None
    async def quota(*_args, **_kwargs):
        return SimpleNamespace(allowed=True)
    async def economy_gate(*_args, **_kwargs):
        return SimpleNamespace(allowed=True, hold_id=None)
    monkeypatch.setattr(server, "_refresh_project_scaffold", no_refresh)
    monkeypatch.setattr(server, "_authoring_revision_from_completed_jobs", no_completed)
    monkeypatch.setattr(server, "_active_queue_jobs", no_active)
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: persistence)
    monkeypatch.setattr(server, "current_request_user_ctx", lambda: {"id": owner, "email": "owner@example.test"})
    monkeypatch.setattr(server, "load_json", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(server, "_workspace_state", lambda: {})
    monkeypatch.setattr(server, "log", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(runs, "production_director_enabled", lambda: False)
    monkeypatch.setattr(consumption, "resolve_presentation_revision", lambda *_args, **_kwargs: ("", "", False))
    monkeypatch.setattr(quotas, "resolve_team_id_for_project", no_team)
    monkeypatch.setattr(quotas, "check_team_quota", quota)
    monkeypatch.setattr(economy, "economy_preflight_gate", economy_gate)
    monkeypatch.setattr(economy, "job_preflight_cost_for_phases", lambda *_args: (0.0, 0))
    token = server._set_project_context(project)
    try:
        if outcome == "blocked" or (outcome == "worker_owned" and status == "queued"):
            with pytest.raises(server.HTTPException) as exc:
                await server._spawn_pipeline_phase_job("atom_outline", 1, skeleton_only=True)
            assert exc.value.status_code == 409
            result = None
        else:
            result = await server._spawn_pipeline_phase_job("atom_outline", 1, skeleton_only=True)
    finally:
        server._project_dir_var.reset(token)
    if result is not None:
        assert result["status"] == status
        assert result["message"] == "winning job"
        assert result["correlationId"] == "winning-correlation"
    assert [name for name, _ in calls] == ["create", "publish"]
    assert calls[-1][1]["payload"]["storyatom_launch_intent_id"] == command()["id"]
