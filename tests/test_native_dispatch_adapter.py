import asyncio
from unittest.mock import AsyncMock

import pytest

from persistence.pipeline_jobs import PipelineJobs


def client():
    instance = object.__new__(PipelineJobs)
    instance.rpc = AsyncMock()
    instance.upsert_rows = AsyncMock()
    instance._read_pipeline_job_payload = AsyncMock()
    return instance


def args():
    return dict(project_id="project", job_key="frame_generation", status="queued",
                progress=0, message="Queued", owner_user_id="owner", cancel_requested=False,
                expected_authoring_revision="e2", payload={"worker_origin": "isolated"},
                native_dispatch=dict(command_id="dispatch", approval_command_id="approval",
                                     approval_revision=4, run_id="run", run_version=2))


def test_atomic_dispatch_returns_canceled_replay_without_queue_fallback():
    db = client()
    db.rpc.return_value = {"replayed": True, "dispatchCurrent": False,
                           "currentJob": {"id": "job", "status": "error", "cancel_requested": True}}
    result = asyncio.run(db.update_pipeline_job(**args()))
    assert result["cancel_requested"] is True
    db.rpc.assert_awaited_once()
    assert db.rpc.call_args.args[0] == "morpheuswire_dispatch_production_stage"
    assert db.rpc.call_args.args[1]["p_payload"] == {"worker_origin": "isolated"}
    db.upsert_rows.assert_not_awaited()
    db._read_pipeline_job_payload.assert_not_awaited()


def test_atomic_dispatch_failure_never_falls_back_to_unconditional_upsert():
    db = client()
    db.rpc.side_effect = RuntimeError("approval_authority_stale")
    with pytest.raises(RuntimeError, match="approval_authority_stale"):
        asyncio.run(db.update_pipeline_job(**args()))
    db.upsert_rows.assert_not_awaited()


@pytest.mark.parametrize("changed", [{"status": "running"}, {"cancel_requested": None},
                                   {"owner_user_id": None}, {"expected_authoring_revision": None},
                                   {"native_dispatch": {"command_id": "dispatch"}}])
def test_atomic_dispatch_requires_explicit_complete_admission(changed):
    db = client()
    with pytest.raises(ValueError, match="native_dispatch"):
        asyncio.run(db.update_pipeline_job(**(args() | changed)))
    db.rpc.assert_not_awaited()
    db.upsert_rows.assert_not_awaited()
