from __future__ import annotations

import asyncio
import ast
import hashlib
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from workers import supabase_pipeline_worker as worker


class InputPersistence:
    def __init__(self, root: Path):
        self.owner = "owner-id"
        self.identities = []
        self.assets = {}
        for rel in ("project_manifest.json", "source_files/onboarding_config.json", "source_files/story.txt"):
            content = f"original:{rel}".encode()
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            identity = {"logicalPath": rel, "assetId": rel, "bucket": "project-assets",
                        "objectPath": f"project_123/{rel}",
                        "sha256": hashlib.sha256(content).hexdigest(), "byteSize": len(content)}
            self.identities.append(identity)
            self.assets[rel] = {"id": rel, "storage_bucket": identity["bucket"],
                                "storage_object_path": identity["objectPath"],
                                "checksum_sha256": identity["sha256"], "byte_size": len(content)}

    async def select_rows(self, _table, **_kwargs):
        return [{"id": "project_123", "owner_user_id": self.owner,
                 "manifest_summary": {"creationContract": {"version": "morpheus.project_creation/v1",
                     "state": "ready", "confirmedAssets": self.identities}}}]

    async def get_asset_by_rel_path(self, _project_id, rel):
        return self.assets.get(rel)


@pytest.mark.parametrize("rel", ["project_manifest.json", "source_files/onboarding_config.json", "source_files/story.txt"])
def test_authorized_input_edit_keeps_asset_id_and_verifies_current_durable_bytes(tmp_path, rel):
    persistence = InputPersistence(tmp_path)
    edited = b"authorized current bytes"
    (tmp_path / rel).write_bytes(edited)
    persistence.assets[rel].update(checksum_sha256=hashlib.sha256(edited).hexdigest(), byte_size=len(edited))
    assert asyncio.run(worker._verify_project_creation_hydration(
        persistence, "project_123", "owner-id", tmp_path)) == []


def test_stale_scratch_does_not_pass_current_durable_input_revision(tmp_path):
    persistence = InputPersistence(tmp_path)
    rel = "source_files/story.txt"
    edited = b"current cloud revision"
    persistence.assets[rel].update(checksum_sha256=hashlib.sha256(edited).hexdigest(), byte_size=len(edited))
    assert asyncio.run(worker._verify_project_creation_hydration(
        persistence, "project_123", "owner-id", tmp_path)) == [rel]


@pytest.mark.parametrize("field,value", [("storage_bucket", "wrong-bucket"), ("storage_object_path", "wrong/path")])
def test_create_receipt_still_pins_input_storage_identity(tmp_path, field, value):
    persistence = InputPersistence(tmp_path)
    rel = "project_manifest.json"
    persistence.assets[rel][field] = value
    assert asyncio.run(worker._verify_project_creation_hydration(
        persistence, "project_123", "owner-id", tmp_path)) == [rel]


def test_create_receipt_still_requires_expected_owner(tmp_path):
    persistence = InputPersistence(tmp_path)
    assert asyncio.run(worker._verify_project_creation_hydration(
        persistence, "project_123", "different-owner", tmp_path)) == ["project_creation_receipt"]


@pytest.mark.parametrize("code", sorted(worker._STORYATOM_LAUNCH_FAILURE_CODES))
def test_launch_contract_failure_codes_survive_supervisor_projection(code):
    assert worker._worker_supervisor_failure_cause(RuntimeError(f"{code}: refused")) == code


def test_unrelated_exception_does_not_claim_launch_reconciliation():
    assert worker._worker_supervisor_failure_cause(RuntimeError(
        "storage transport mentioning storyatom_launch_claim_rejected")) == "worker_exception"


@pytest.mark.parametrize("cause", sorted(worker._AUTOMATIC_CHECKPOINT_RETRY_LIMITS))
def test_terminal_launch_permit_cannot_be_requeued_as_checkpoint_recovery(cause):
    assert worker._automatic_checkpoint_retry_policy(
        cause, {}, launch_invocation_authorized=True) is None
    # Existing legacy and later-stage checkpoint recovery retains its budget.
    assert worker._automatic_checkpoint_retry_policy(cause, {}) is not None


def _launch_job(*, authorized=True, project_id="project_123", job_key="atom_outline"):
    job = {"id": "job-id", "project_id": project_id, "job_key": job_key, "target_phase": 1,
           "payload": {"storyatom_launch_intent_id": "intent-id", "correlation_id": "cid"}}
    if authorized:
        job["_storyatom_launch_invocation_authorized"] = "intent-id"
    return job


@pytest.mark.parametrize("authorized,project_id,job_key,expected", [
    (True, "project_123", "atom_outline", True),
    (False, "project_123", "atom_outline", False),
    (True, "legacy_project", "atom_outline", False),
    (True, "project_123", "script_generation", False),
])
def test_only_exact_authorized_initial_launch_blocks_recovery(authorized, project_id, job_key, expected):
    job = _launch_job(authorized=authorized, project_id=project_id, job_key=job_key)
    assert worker._authorized_initial_storyatom_launch(job) is expected
    job["_storyatom_launch_invocation_authorized"] = "other-intent"
    assert not worker._authorized_initial_storyatom_launch(job)


@pytest.mark.parametrize("reason", ["storyatom_provider_output_invalid", "storyatom_wrap_incomplete", "storyatom_timeout"])
def test_recovery_handoff_never_queues_an_authorized_initial_launch(reason):
    class Persistence:
        async def update_pipeline_job(self, **_kwargs):
            raise AssertionError("a terminal initial launch must not be queued")

    job = _launch_job()
    original_payload = dict(job["payload"])
    assert not asyncio.run(worker._requeue_transient_supabase_job(
        Persistence(), job, project_id=job["project_id"], job_key="atom_outline",
        target_phase=1, reason=reason, error_summary="original failure"))
    assert job["payload"] == original_payload


def _compile_nested_worker_function(name, globals_for_test):
    # Exercise the real nested shutdown routine without starting the claim loop.
    tree = ast.parse(inspect.getsource(worker.main))
    node = next(node for node in ast.walk(tree)
                if isinstance(node, ast.AsyncFunctionDef) and node.name == name)
    namespace = {**vars(worker), **globals_for_test}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "worker-drain", "exec"), namespace)
    return namespace[name]


@pytest.mark.asyncio
@pytest.mark.parametrize("sync_fails", [False, True])
async def test_shutdown_closes_authorized_launch_before_checkpoint_then_terminal_transition(tmp_path, sync_fails):
    actions = []
    job = _launch_job()
    job["_storyatom_launch_project_dir"] = str(tmp_path)

    async def author():
        try:
            await asyncio.Event().wait()
        finally:
            (tmp_path / "store.db").write_bytes(b"closed authored checkpoint")
            actions.append("closed")

    task = asyncio.create_task(author())
    await asyncio.sleep(0)

    class Persistence:
        async def sync_project_tree(self, path, *, include_story_atom_store, heartbeat):
            assert task.done()
            assert include_story_atom_store
            assert (path / "store.db").read_bytes() == b"closed authored checkpoint"
            actions.append("checkpoint")
            await heartbeat({})
            if sync_fails:
                raise RuntimeError("storage unavailable")

        async def update_pipeline_job(self, **kwargs):
            actions.append(("transition", kwargs))

    async def current(*_args):
        return {**job, "status": "running"}

    async def stopped(*_args, **_kwargs):
        return False

    async def heartbeat(*_args, **_kwargs):
        return True

    drain = _compile_nested_worker_function("_drain_and_requeue_on_shutdown", {
        "persistence": Persistence(), "in_flight_jobs": {task: job}, "active_tasks": {task},
        "_current_job_row": current, "_hold_if_user_stopped": stopped,
        "_heartbeat_claimed_job": heartbeat,
    })
    await drain([job], "SIGTERM")
    assert actions[0:2] == ["closed", "checkpoint"]
    transition = actions[2][1]
    assert transition["status"] == "error"
    assert transition["payload"]["failure_cause"] == "worker_shutdown_interrupted"
    assert transition["payload"]["interrupt_signal"] == "SIGTERM"
    assert transition["payload"]["retryable"] is False
    assert transition["payload"]["checkpointPreserved"] is (not sync_fails)
    assert transition["payload"]["correlation_id"] == "cid"


@pytest.mark.asyncio
@pytest.mark.parametrize("project_id,job_key,authorized", [
    ("legacy_project", "atom_outline", True),
    ("project_123", "script_generation", True),
    ("project_123", "atom_outline", False),
])
async def test_shutdown_keeps_other_claims_recoverable(project_id, job_key, authorized):
    job = _launch_job(project_id=project_id, job_key=job_key, authorized=authorized)
    transitions = []

    class Persistence:
        async def update_pipeline_job(self, **kwargs):
            transitions.append(kwargs)

    async def current(*_args):
        return job

    async def stopped(*_args, **_kwargs):
        return False

    drain = _compile_nested_worker_function("_drain_and_requeue_on_shutdown", {
        "persistence": Persistence(), "in_flight_jobs": {}, "active_tasks": set(),
        "_current_job_row": current, "_hold_if_user_stopped": stopped,
    })
    await drain([job], "SIGTERM")
    assert transitions[0]["status"] == "queued"


@pytest.mark.asyncio
@pytest.mark.parametrize("authorized,expected_status", [(True, "error"), (False, "queued")])
async def test_stalled_launch_saves_checkpoint_and_preserves_stall_evidence(authorized, expected_status):
    actions = []
    job = _launch_job(authorized=authorized)
    stdout_task = asyncio.create_task(asyncio.sleep(0))
    stderr_task = asyncio.create_task(asyncio.sleep(0))

    class Persistence:
        async def sync_project_tree(self, _path, *, include_story_atom_store, heartbeat, **_kwargs):
            assert include_story_atom_store
            actions.append("checkpoint")
            await heartbeat({})

        async def update_pipeline_job(self, **kwargs):
            actions.append(kwargs)

        async def append_pipeline_event(self, **_kwargs):
            pass

    async def stopped(*_args, **_kwargs):
        return False

    async def heartbeat(*_args, **_kwargs):
        return True

    async def no_op(*_args, **_kwargs):
        pass

    tree = ast.parse(inspect.getsource(worker._run_claimed_job_body))
    block = next(node for node in ast.walk(tree) if isinstance(node, ast.If)
                 and isinstance(node.test, ast.Name) and node.test.id == "is_stuck")
    wrapper = ast.parse("async def stalled_recovery():\n    pass\n").body[0]
    wrapper.body = [block]
    namespace = {**vars(worker), "is_stuck": True, "job": job, "persistence": Persistence(),
        "project_id": job["project_id"], "job_key": job["job_key"], "target_phase": 1,
        "active_phase": 1, "progress": 10, "stuck_idle_seconds": 100,
        "stuck_watchdog": SimpleNamespace(threshold_seconds=50), "display_message": "waiting",
        "stuck_signature": "unchanged", "proc": SimpleNamespace(), "stdout_task": stdout_task,
        "stderr_task": stderr_task, "pause_applied": False, "payload": dict(job["payload"]),
        "current": job, "owner_user_id": "owner-id", "usage_handle": None, "tracker": None,
        "project_dir": Path("scratch"), "artifact_progress": {"agents": 1}, "ms_claim": False,
        "registered_checkpoint": False,
        "_hold_if_user_stopped": stopped, "_heartbeat_claimed_job": heartbeat,
        "terminate_process_tree": no_op, "_sync_completed_project_listing": no_op,
    }
    exec(compile(ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[])),
                 "worker-stall-recovery", "exec"), namespace)
    await namespace["stalled_recovery"]()
    assert actions[0] == "checkpoint"
    transition = actions[1]
    assert transition["status"] == expected_status
    assert transition["payload"]["stuck_idle_seconds"] == 100
    assert transition["payload"]["stuck_signature"] == "unchanged"
    if authorized:
        assert transition["next_eligible_at"] is None
        assert transition["payload"]["failure_cause"] == "semantic_progress_heartbeat_stale"
        assert transition["payload"]["retryable"] is False
