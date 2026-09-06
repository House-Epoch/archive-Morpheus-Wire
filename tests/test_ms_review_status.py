"""Read-path projection only; no generation, approval or queue mutation."""
import asyncio
from copy import deepcopy

import pytest

from tests.test_gateway_bridge_project_routes import _deps
from web.routes import gateway_bridge_projects as routes
from web.sidecar_pipeline_jobs import (
    default_job_name,
    pipeline_execution_state_from_row,
    pipeline_job_status_from_row,
)
from web.sidecar_worker_payloads import supabase_job_to_worker_payload
from web.workspace_snapshot import derive_workspace_execution_state

RUN = "b1c71e04-fd7f-4c5b-95e7-7bec27800e82"
REVIEW = "3709d7bd-4082-5104-9d4a-9743fc3ed3b4"


def review_job(stage="prepare"):
    result = {"format": "ms.director_runtime_result/v1", "status": "pending_review",
              "run_id": RUN, "stage": stage, "review_id": REVIEW, "completed": 0, "total": 1}
    return {"id": "job_1", "project_id": "project_1", "status": "error", "progress": 0,
            "job_key": {"prepare": "production_prepare", "frames": "frame_generation", "clips": "video_generation"}[stage],
            "result": deepcopy(result), "payload": {"failureCause": "ms_director_pending_review",
                "requiresUserInput": True, "retryable": True,
                "ms_director": {"mode": "ms.director", "run_id": RUN, "operation": stage},
                "ms_director_result": result}}


@pytest.mark.parametrize("stage", ["prepare", "frames", "clips"])
def test_review_survives_worker_and_workspace_projection_without_retry(stage):
    row = review_job(stage)
    original = deepcopy(row)
    worker = supabase_job_to_worker_payload(row, default_job_name=default_job_name,
        pipeline_job_status_from_row=pipeline_job_status_from_row, job_sub_progress=lambda *a, **k: None)
    execution = derive_workspace_execution_state({"status": "generating_video"}, None, None, [worker])
    assert execution["state"] == "awaiting_user_gate"
    assert execution["action"] == "review_gate" and execution["retryable"] is False
    assert execution["resolutionAction"] == "review_production"
    assert worker["message"] == execution["displayMessage"] == "Review the generated production draft to continue."
    assert row == original and row["status"] == "error"


@pytest.mark.parametrize("mutation", ["missing_mode", "other_run", "other_stage", "bad_review", "not_pending",
    "no_user_input", "different_stored_result", "other_job", "prose_only"])
def test_unbound_review_claims_remain_failures(mutation):
    row = review_job()
    payload = row["payload"]
    if mutation == "missing_mode":
        payload["ms_director"].pop("mode")
    elif mutation == "other_run":
        payload["ms_director"]["run_id"] = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    elif mutation == "other_stage":
        payload["ms_director"]["operation"] = "clips"
    elif mutation == "bad_review":
        payload["ms_director_result"]["review_id"] = "not-an-id"
    elif mutation == "not_pending":
        payload["ms_director_result"]["status"] = "needs_input"
    elif mutation == "no_user_input":
        payload["requiresUserInput"] = False
    elif mutation == "different_stored_result":
        row["result"]["review_id"] = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    elif mutation == "other_job":
        row["job_key"] = "video_generation"
    else:
        row["message"] = "Waiting for review"
        row["payload"] = {}
    assert pipeline_execution_state_from_row(row)["state"] == "failed"


@pytest.mark.parametrize(("status", "cancel", "state"), [
    ("queued", False, "queued"), ("running", False, "generating"),
    ("error", True, "paused"), ("cancel_requested", True, "paused")])
def test_retained_review_never_relabels_current_execution(status, cancel, state):
    row = review_job()
    row.update(status=status, cancel_requested=cancel)
    result = pipeline_execution_state_from_row(row)
    assert result["state"] == state
    assert result["resolutionAction"] != "review_production"


def test_directory_route_keeps_owned_pending_review_without_writing_queue_or_project(tmp_path, monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_MS_DIRECTOR_ENABLED", "true")
    calls = {}
    job = review_job()
    original = deepcopy(job)

    async def fetch(_owner, **kwargs):
        return [{"id": "project_1", "name": "Project", "status": "generating_video", "progress": 85}]

    async def select(table, *, params):
        if table == "morpheuswire_production_runs":
            return [{"project_id": "project_1", "owner_user_id": "owner_1", "run_id": RUN,
                     "status": "pending_preparation", "context": {}}]
        assert table == "morpheuswire_pipeline_jobs"
        return [job]

    result = asyncio.run(routes.bridge_list_projects(object(), deps=_deps(tmp_path, calls,
        fetch_user_projects_rows=fetch, supabase_rest_select=select)))
    item = result["items"][0]
    assert item["status"] == "generating_assets" and item["progress"] == 0
    assert item["pipelineJob"]["execution"]["state"] == "awaiting_user_gate"
    assert item["pipelineJob"]["message"] == "Review the generated production draft to continue."
    assert not calls.get("touches") and not calls.get("writes") and job == original
