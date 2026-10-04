from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import web.sidecar_app as sidecar


PROJECT_ID = "project_checkpoint_spawn_test"
OWNER_ID = "c4af912e-4f25-4c61-b798-c2c88acd7b54"
OLD_COMMAND = "51bfce74-709d-4fdb-84a8-e96ec7b8c612"
NEW_COMMAND = "2a8ba157-8df1-4432-95f6-904bc3fcc74e"


class _Graph:
    ready = True


class _QueuePersistence:
    def __init__(self, persisted, events, admitted_outbox=None):
        self.persisted = persisted
        self.events = events
        self.admitted_outbox = admitted_outbox or []
        self.enqueued = None

    async def get_pipeline_job(self, _project_id, _job_key):
        return self.persisted

    async def sync_project_tree(self, *_args, **_kwargs):
        return {"synced": 0, "skipped": 0}

    async def select_rows(self, table, *, filters, columns):
        assert table == "morpheuswire_checkpoint_dispatch_outbox"
        assert filters["project_id"] == f"eq.{PROJECT_ID}"
        assert filters["job_id"] == f"eq.{self.persisted['id']}"
        assert filters["state"] == "eq.admitted"
        self.events.append(("outbox-query", filters, columns))
        if self.admitted_outbox:
            return self.admitted_outbox
        if self.persisted and self.persisted.get("admitted"):
            return [{"command_id": OLD_COMMAND}]
        return []

    async def update_pipeline_job(self, **kwargs):
        self.events.append("enqueue")
        self.enqueued = kwargs
        return True


def _configure_spawn(
    monkeypatch,
    tmp_path,
    *,
    events,
    persisted=None,
    active_rows=None,
    authority=None,
    paid_grant_error=None,
    admitted_outbox=None,
):
    import core.economy as economy
    import core.quotas as quotas
    import pipeline.media.items as media_items
    import pipeline.production.runs as production_runs
    import pipeline.project_runtime_config as runtime_config
    import pipeline.storyatom.graph_handle as graph_handle
    import web.authoring_gate as authoring_gate
    import web.checkpoint_authority as checkpoint_authority

    persistence = _QueuePersistence(persisted, events, admitted_outbox)
    admissions = {"reference_build": {"state": "pending", "admission": authority}}

    async def authorize(_project_dir, _stage, **kwargs):
        events.append(("paid-grant", kwargs["approval_authority"]))
        if paid_grant_error is not None:
            raise paid_grant_error
        return {"id": "grant-reference"}

    async def read_authority(*_args):
        return {"admissions": admissions}

    monkeypatch.setattr(sidecar, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(sidecar, "supabase_http_client", object())
    monkeypatch.setattr(sidecar, "_current_project_id", lambda: PROJECT_ID)
    monkeypatch.setattr(sidecar, "_assert_project", lambda _project: tmp_path)
    monkeypatch.setattr(sidecar, "_refresh_project_scaffold", _async_none)
    monkeypatch.setattr(sidecar, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(sidecar, "_active_queue_jobs", lambda _project: _async_value(active_rows or []))
    monkeypatch.setattr(sidecar, "get_pipeline_jobs_persistence", lambda _client: persistence)
    monkeypatch.setattr(sidecar, "get_projects_persistence", lambda _client: object())
    monkeypatch.setattr(sidecar, "_workspace_state", lambda: {"approvals": {}})
    monkeypatch.setattr(sidecar, "_phase_ready_for_downstream", lambda _manifest, _phase: True)
    monkeypatch.setattr(sidecar, "_dirty_preproduction_start_phase", lambda _phase: None)
    monkeypatch.setattr(sidecar, "dirty_pipeline_phases", lambda _project: [])
    monkeypatch.setattr(sidecar, "rewind_manifest_phases", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(sidecar, "load_json", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(sidecar, "_job_progress_details", lambda _phase: (4, 0, "Queued"))
    monkeypatch.setattr(sidecar, "_resolve_worker_origin", lambda: "test-origin")
    monkeypatch.setattr(sidecar, "_service_build_revision", lambda: "test-revision")
    monkeypatch.setattr(sidecar, "current_correlation_id", lambda: "test-correlation")
    monkeypatch.setattr(sidecar, "current_request_user_ctx", lambda: {"id": OWNER_ID})
    monkeypatch.setattr(sidecar, "_authorize_paid_stage_spend", authorize)
    monkeypatch.setattr(checkpoint_authority, "read_authority", read_authority)
    monkeypatch.setattr(authoring_gate, "require_authoring_gate", lambda *_args: "authored-rev-17")
    monkeypatch.setattr(runtime_config, "read_project_scopes", lambda _project: ["film"])
    monkeypatch.setattr(production_runs, "production_director_enabled", lambda: False)
    monkeypatch.setattr(media_items, "paid_stage_scopes_for_job", lambda *_args, **_kwargs: [("references", None)])
    monkeypatch.setattr(media_items, "job_ceiling_usd", lambda *_args, **_kwargs: 1.0)
    monkeypatch.setattr(graph_handle, "open_story_atom_graph", lambda _project: _Graph())
    monkeypatch.setattr(quotas, "resolve_team_id_for_project", _async_none)
    monkeypatch.setattr(quotas, "check_team_quota", lambda *_args, **_kwargs: _async_value(
        SimpleNamespace(allowed=True, reason="", as_dict=lambda: {})
    ))
    monkeypatch.setattr(economy, "job_preflight_cost_for_phases", lambda *_args: (1.0, 0))
    monkeypatch.setattr(economy, "economy_preflight_gate", lambda *_args, **_kwargs: _async_value(
        SimpleNamespace(allowed=True, hold_id="hold-test", reason="", as_dict=lambda: {})
    ))
    return persistence, admissions


async def _async_none(*_args, **_kwargs):
    return None


async def _async_value(value):
    return value


def _admission(command_id=NEW_COMMAND):
    return {
        "revision": 42,
        "required_gate": "references",
        "command_id": command_id,
        "source_assets": [{"assetId": "source-a", "revision": "sha256:a"}],
    }


@pytest.mark.parametrize("admitted", [True, False])
@pytest.mark.asyncio
async def test_paused_rebinding_parks_admitted_intent_before_paid_grant(tmp_path, monkeypatch, admitted):
    events = []
    admission = _admission()
    persistence, _admissions = _configure_spawn(
        monkeypatch, tmp_path, events=events, authority=admission,
        persisted={
            "id": "09e00e2a-9b8a-4c5e-aa4b-82c8b3739db7",
            "status": "paused", "admitted": admitted,
            "payload": {"approval_authority": _admission(OLD_COMMAND)},
        },
    )
    if admitted:
        with pytest.raises(HTTPException) as error:
            await sidecar._spawn_pipeline_phase_job(
                "reference_build", 4, expected_authoring_revision="authored-rev-17",
            )
        assert error.value.status_code == 409
        assert error.value.detail["error"] == "checkpoint_dispatch_pending"
        assert events == [("outbox-query", {
            "project_id": f"eq.{PROJECT_ID}",
            "job_id": "eq.09e00e2a-9b8a-4c5e-aa4b-82c8b3739db7",
            "state": "eq.admitted",
            "limit": "1",
        }, "command_id")]
        assert persistence.enqueued is None
    else:
        await sidecar._spawn_pipeline_phase_job(
            "reference_build", 4, expected_authoring_revision="authored-rev-17",
        )
        assert events == [
            ("outbox-query", {
                "project_id": f"eq.{PROJECT_ID}",
                "job_id": "eq.09e00e2a-9b8a-4c5e-aa4b-82c8b3739db7",
                "state": "eq.admitted",
                "limit": "1",
            }, "command_id"),
            ("paid-grant", admission),
            "enqueue",
        ]

@pytest.mark.asyncio
async def test_spawn_unwraps_sql_admission_and_publishes_paid_grant_before_enqueue(tmp_path, monkeypatch):
    events = []
    admission = _admission()
    persistence, _admissions = _configure_spawn(
        monkeypatch, tmp_path, events=events, authority=admission,
    )

    await sidecar._spawn_pipeline_phase_job(
        "reference_build", 4, expected_authoring_revision="authored-rev-17",
    )

    assert events[0] == ("paid-grant", admission)
    assert events[1] == "enqueue"
    assert persistence.enqueued["payload"]["approval_authority"] == admission


@pytest.mark.asyncio
async def test_new_command_reapproves_sql_terminalized_cancelled_queue_row(tmp_path, monkeypatch):
    events = []
    admission = _admission(NEW_COMMAND)
    persisted = {
        "status": "error",
        "cancel_requested": True,
        "payload": {"approval_authority": _admission(OLD_COMMAND)},
    }
    persistence, _admissions = _configure_spawn(
        monkeypatch,
        tmp_path,
        events=events,
        persisted=persisted,
        authority=admission,
    )

    await sidecar._spawn_pipeline_phase_job(
        "reference_build", 4, expected_authoring_revision="authored-rev-17",
    )

    assert events[0] == ("paid-grant", admission)
    assert persistence.enqueued["payload"]["approval_authority"]["command_id"] == NEW_COMMAND
    assert persistence.enqueued["payload"]["cancelRequested"] is False


@pytest.mark.asyncio
async def test_cancelled_running_job_fails_before_paid_grant(tmp_path, monkeypatch):
    events = []
    admission = _admission()
    _persistence, _admissions = _configure_spawn(
        monkeypatch,
        tmp_path,
        events=events,
        persisted={"status": "cancel_requested", "cancel_requested": True, "payload": {}},
        authority=admission,
    )

    with pytest.raises(HTTPException) as excinfo:
        await sidecar._spawn_pipeline_phase_job(
            "reference_build", 4, expected_authoring_revision="authored-rev-17",
        )

    assert excinfo.value.status_code == 409
    assert excinfo.value.detail["error"] == "job_cancel_in_progress"
    assert events == []


@pytest.mark.asyncio
async def test_failed_paid_grant_leaves_dispatch_pending_without_queue_write(tmp_path, monkeypatch):
    events = []
    admission = _admission()
    persistence, admissions = _configure_spawn(
        monkeypatch,
        tmp_path,
        events=events,
        authority=admission,
        paid_grant_error=HTTPException(503, detail="grant unavailable"),
    )

    with pytest.raises(HTTPException) as excinfo:
        await sidecar._spawn_pipeline_phase_job(
            "reference_build", 4, expected_authoring_revision="authored-rev-17",
        )

    assert excinfo.value.status_code == 503
    assert persistence.enqueued is None
    assert events == [("paid-grant", admission)]
    assert admissions["reference_build"]["state"] == "pending"


@pytest.mark.asyncio
async def test_same_command_replay_of_paused_admitted_row_conflicts_before_paid_grant(tmp_path, monkeypatch):
    events = []
    admission = _admission(NEW_COMMAND)
    persisted = {
        "id": "09e00e2a-9b8a-4c5e-aa4b-82c8b3739db7",
        "status": "paused",
        "payload": {"approval_authority": admission},
    }
    persistence, _admissions = _configure_spawn(
        monkeypatch,
        tmp_path,
        events=events,
        persisted=persisted,
        authority=admission,
        admitted_outbox=[{"command_id": NEW_COMMAND}],
    )

    with pytest.raises(HTTPException) as excinfo:
        await sidecar._spawn_pipeline_phase_job(
            "reference_build", 4, expected_authoring_revision="authored-rev-17",
        )

    assert excinfo.value.status_code == 409
    assert excinfo.value.detail["error"] == "checkpoint_dispatch_pending"
    assert events == [("outbox-query", {
        "project_id": f"eq.{PROJECT_ID}",
        "job_id": "eq.09e00e2a-9b8a-4c5e-aa4b-82c8b3739db7",
        "state": "eq.admitted",
        "limit": "1",
    }, "command_id")]
    assert persistence.enqueued is None
