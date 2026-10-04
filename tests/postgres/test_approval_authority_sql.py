"""Real PostgreSQL authority checks for an isolated DB on localhost:58432.

Run with MW_APPROVAL_ISOLATED=1 after loading approval-authority-schema.sql and
the bounded_checkpoint_approval_authority migration into mw-approval-c0b2.
"""
import json
import os
import threading
import uuid

import pg8000.dbapi
import pytest


pytestmark = pytest.mark.skipif(
    os.getenv("MW_APPROVAL_ISOLATED") != "1", reason="requires isolated PostgreSQL fixture"
)


def connect():
    db = pg8000.dbapi.connect(
        host="127.0.0.1", port=58432, user="postgres", password="postgres", database="postgres"
    )
    db.autocommit = True
    return db


def run(db, sql, *args):
    cursor = db.cursor()
    cursor.execute(sql, args)
    return cursor.fetchone() if cursor.description else None


def fixture():
    db = connect()
    project = "approval_" + uuid.uuid4().hex
    owner = uuid.uuid4()
    source_id, review_id, job_id, token, launch_id = (uuid.uuid4() for _ in range(5))
    source = dict(logicalPath="source_files/onboarding_config.json", assetId=str(source_id),
                  bucket="assets", objectPath="src/onboarding.json", sha256="a" * 64,
                  byteSize=42)
    review = dict(logicalPath="story_atom/graph/project_graph.json", assetId=str(review_id),
                  bucket="assets", objectPath="graph/first.json", sha256="b" * 64,
                  byteSize=100)
    run(db, "insert into public.user_projects(id,owner_user_id) values (%s,%s)", project, owner)
    for asset, kind in ((source, "source_file"), (review, "graph")):
        run(db, """insert into public.morpheuswire_project_assets
          (id,project_id,logical_path,asset_kind,storage_bucket,storage_object_path,checksum_sha256,byte_size)
          values (%s,%s,%s,%s,%s,%s,%s,%s)""",
            asset["assetId"], project, asset["logicalPath"], kind, asset["bucket"],
            asset["objectPath"], asset["sha256"], asset["byteSize"])
    run(db, """insert into public.morpheuswire_storyatom_launch_intents
      (id,project_id,input_revision,confirmed_assets) values (%s,%s,'input-a',%s::jsonb)""",
      launch_id, project, json.dumps([source]))
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload,expected_authoring_revision,
       project_fence_token,project_fence_version,worker_name,claimed_by)
      values (%s,%s,%s,'atom_outline',1,'running',%s::jsonb,'input-a',%s,1,'worker','worker')""",
      job_id, project, owner, json.dumps({"storyatom_launch_intent_id":str(launch_id)}), token)
    run(db, """insert into public.morpheuswire_project_execution_fences
      (project_id,status,owner_job_id,owner_job_key,owner_worker_name,
       lease_token,fence_version,expires_at)
      values (%s,'held',%s,'atom_outline','worker',%s,1,clock_timestamp()+interval '10 minutes')""",
      project, job_id, token)
    db.close()
    return project, owner, source, review, job_id, token


def publish_and_approve(project, owner, review, job_id, token, *, approve=True):
    db = connect()
    run(db, "set role service_role")
    transition = dict(p_project_id=project, p_job_key="atom_outline", p_worker_name="worker",
                      p_lease_token=str(token), p_fence_version=1, p_status="complete",
                      p_progress=100, p_message="complete")
    publication = dict(p_project_id=project, p_owner_user_id=str(owner), p_job_id=str(job_id),
                       p_fence_token=str(token), p_fence_version=1, p_gate="skeleton",
                       p_input_revision="input-a", p_output_revision="output-b",
                       p_artifacts=[review], p_checker={"passed": True, "kind":"storyatom_graph", "scope":"outline"})
    proof = run(db, "select public.morpheuswire_complete_checkpoint_publication(%s::jsonb,%s::jsonb)",
                json.dumps(transition), json.dumps(publication))[0]
    assert run(db, "select status from public.morpheuswire_project_execution_fences where project_id=%s", project)[0] == "released"
    assert run(db, "select project_fence_token from public.morpheuswire_pipeline_jobs where id=%s", job_id)[0] is None
    read = run(db, "select public.morpheuswire_checkpoint_review(%s,%s)", project, owner)[0]
    evidence = read["gates"]["skeleton"]["evidence"]
    if not approve:
        db.close()
        return proof, evidence, None, None
    command = uuid.uuid4()
    result = run(db, """select public.morpheuswire_checkpoint_command(
      %s,%s,%s,'approve','outline',0,%s::jsonb)""", project, owner, command,
      json.dumps(evidence))[0]
    db.close()
    return proof, evidence, command, result


def test_owner_replay_and_dispatch_admission():
    project, owner, _source, review, job_id, token = fixture()
    proof, evidence, command, result = publish_and_approve(project, owner, review, job_id, token)
    assert proof["publicationId"] == evidence["publication_id"]
    assert result["approvalRevision"] == 1
    db = connect()
    run(db, "set role service_role")
    replay = run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','outline',0,%s::jsonb)",
                 project, owner, command, json.dumps(evidence))[0]
    assert replay["replayed"] is True
    assert replay["approvalRevision"] == 1
    pending = run(db, "select public.morpheuswire_checkpoint_dispatch_pending(%s,%s)", project, owner)[0]
    assert [item["jobKey"] for item in pending] == ["preproduction_build"]
    next_job = uuid.uuid4()
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
      next_job, project, owner, json.dumps({"approval_authority": result["admission"]}))
    assert run(db, "select state from public.morpheuswire_checkpoint_dispatch_outbox where project_id=%s", project)[0] == "admitted"
    with pytest.raises(Exception, match="approval_owner_or_project_mismatch"):
        run(db, "select public.morpheuswire_checkpoint_review(%s,%s)", project, uuid.uuid4())
    with pytest.raises(Exception, match="approval_command_identity_conflict"):
        run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','outline',0,'{}'::jsonb)",
            project, owner, command)
    db.close()


def test_stale_approve_cannot_restore_withdrawn_frontier():
    project, owner, _source, review, job_id, token = fixture()
    _proof, evidence, _command, result = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    revoked = run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','outline',1,'{}'::jsonb)",
                  project, owner, uuid.uuid4())[0]
    assert revoked["approvalRevision"] == 2
    assert revoked["approvals"]["skeletonApprovedAt"] is None
    with pytest.raises(Exception, match="approval_revision_conflict"):
        run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','outline',1,%s::jsonb)",
            project, owner, uuid.uuid4(), json.dumps(evidence))
    assert run(db, "select count(*) from public.morpheuswire_checkpoint_bindings where project_id=%s", project)[0] == 0
    replay = run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','outline',0,%s::jsonb)",
                 project, owner, _command, json.dumps(evidence))[0]
    assert replay["replayed"] is True and replay["dispatchCurrent"] is False
    assert replay["admission"] == result["admission"]
    db.close()


def test_queued_admission_race_with_withdrawal_never_leaves_active_job():
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, _command, result = publish_and_approve(project, owner, review, job_id, token)
    barrier = threading.Barrier(2)
    outcomes = []
    next_job = uuid.uuid4()

    def enqueue():
        db = connect()
        run(db, "set role service_role")
        barrier.wait()
        try:
            run(db, """insert into public.morpheuswire_pipeline_jobs
              (id,project_id,owner_user_id,job_key,target_phase,status,payload)
              values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
              next_job, project, owner, json.dumps({"approval_authority": result["admission"]}))
            outcomes.append("admitted")
        except Exception:
            outcomes.append("rejected")
        db.close()

    thread = threading.Thread(target=enqueue)
    thread.start()
    db = connect()
    run(db, "set role service_role")
    barrier.wait()
    run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','outline',1,'{}'::jsonb)",
        project, owner, uuid.uuid4())
    thread.join(timeout=10)
    assert outcomes and not thread.is_alive()
    assert run(db, """select count(*) from public.morpheuswire_pipeline_jobs
      where project_id=%s and job_key='preproduction_build' and status in ('queued','running')
      and not cancel_requested""", project)[0] == 0
    db.close()


def test_revoke_queued_then_reapprove_reuses_row_with_new_command():
    project, owner, _source, review, job_id, token = fixture()
    _proof, evidence, _command, first = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    queued = uuid.uuid4()
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
      queued, project, owner, json.dumps({"approval_authority": first["admission"]}))
    run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','skeleton',1,'{}'::jsonb)",
        project, owner, uuid.uuid4())
    assert run(db, "select status,cancel_requested from public.morpheuswire_pipeline_jobs where id=%s", queued) == ["error", True]
    second = run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','skeleton',2,%s::jsonb)",
                 project, owner, uuid.uuid4(), json.dumps(evidence))[0]
    run(db, """update public.morpheuswire_pipeline_jobs
      set status='queued',cancel_requested=false,payload=%s::jsonb where id=%s""",
      json.dumps({"approval_authority": second["admission"]}), queued)
    assert run(db, "select status,cancel_requested from public.morpheuswire_pipeline_jobs where id=%s", queued) == ["queued", False]
    assert run(db, """select state,job_id from public.morpheuswire_checkpoint_dispatch_outbox
      where project_id=%s and command_id=%s""", project, second["commandId"]) == ["admitted", queued]
    with pytest.raises(Exception, match="approval_job_binding_immutable"):
        run(db, """update public.morpheuswire_pipeline_jobs set payload=%s::jsonb where id=%s""",
            json.dumps({"approval_authority": first["admission"]}), queued)
    db.close()


def test_foreign_owner_cannot_consume_approved_dispatch():
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, command, approved = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    with pytest.raises(Exception, match="approval_job_owner_mismatch"):
        run(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload)
          values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
          uuid.uuid4(), project, uuid.uuid4(),
          json.dumps({"approval_authority": approved["admission"]}))
    assert run(db, """select state from public.morpheuswire_checkpoint_dispatch_outbox
      where project_id=%s and command_id=%s""", project, command)[0] == "pending"
    assert run(db, """select count(*) from public.morpheuswire_pipeline_jobs
      where project_id=%s and job_key='preproduction_build'""", project)[0] == 0
    db.close()


def test_active_job_owner_rewrite_is_rejected():
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, _command, approved = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    queued = uuid.uuid4()
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
      queued, project, owner, json.dumps({"approval_authority": approved["admission"]}))
    with pytest.raises(Exception, match="approval_job_owner_mismatch|approval_job_owner_immutable"):
        run(db, "update public.morpheuswire_pipeline_jobs set owner_user_id=%s where id=%s",
            uuid.uuid4(), queued)
    assert run(db, "select owner_user_id from public.morpheuswire_pipeline_jobs where id=%s", queued)[0] == owner
    other_project = "approval_" + uuid.uuid4().hex
    run(db, "insert into public.user_projects(id,owner_user_id) values (%s,%s)", other_project, owner)
    with pytest.raises(Exception, match="approval_job_project_immutable"):
        run(db, "update public.morpheuswire_pipeline_jobs set project_id=%s where id=%s",
            other_project, queued)
    assert run(db, "select project_id from public.morpheuswire_pipeline_jobs where id=%s", queued)[0] == project
    db.close()


def test_paused_admitted_job_cannot_rebind_identity_or_command():
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, command, approved = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    paused = uuid.uuid4()
    payload = {"approval_authority": approved["admission"]}
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
      paused, project, owner, json.dumps(payload))
    run(db, "update public.morpheuswire_pipeline_jobs set status='paused' where id=%s", paused)
    assert run(db, """select state,job_id from public.morpheuswire_checkpoint_dispatch_outbox
      where project_id=%s and command_id=%s""", project, command) == ["admitted", paused]
    other_project = "approval_" + uuid.uuid4().hex
    run(db, "insert into public.user_projects(id,owner_user_id) values (%s,%s)", other_project, owner)
    changes = [
        ("owner_user_id=%s", uuid.uuid4()),
        ("project_id=%s", other_project),
        ("job_key=%s", "script_generation"),
        ("id=%s", uuid.uuid4()),
        ("payload=%s::jsonb", json.dumps({"approval_authority": {**approved["admission"], "revision": 999}})),
    ]
    for status in ("paused", "queued"):
        for assignment, value in changes:
            with pytest.raises(Exception, match="approval_paused_admission_identity_immutable"):
                run(db, f"update public.morpheuswire_pipeline_jobs set {assignment},status=%s where id=%s",
                    value, status, paused)
    assert run(db, """select id,project_id,owner_user_id,job_key,status,payload
      from public.morpheuswire_pipeline_jobs where id=%s""", paused) == [
          paused, project, owner, "preproduction_build", "paused", payload
      ]
    # Unchanged pause maintenance and terminal cleanup remain possible.
    run(db, "update public.morpheuswire_pipeline_jobs set progress=17 where id=%s", paused)
    run(db, "update public.morpheuswire_pipeline_jobs set cancel_requested=true where id=%s", paused)
    run(db, "update public.morpheuswire_pipeline_jobs set status='error' where id=%s", paused)
    assert run(db, "select status,cancel_requested from public.morpheuswire_pipeline_jobs where id=%s",
               paused) == ["error", True]
    db.close()


def test_paused_legacy_job_cleanup_remains_available_without_admitted_outbox():
    db = connect()
    project, owner, job_id = "approval_" + uuid.uuid4().hex, uuid.uuid4(), uuid.uuid4()
    run(db, "insert into public.user_projects(id,owner_user_id) values (%s,%s)", project, owner)
    run(db, "set role service_role")
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'preproduction_build',2,'paused','{}'::jsonb)""",
      job_id, project, owner)
    run(db, "update public.morpheuswire_pipeline_jobs set progress=5,cancel_requested=true where id=%s", job_id)
    run(db, "update public.morpheuswire_pipeline_jobs set status='error' where id=%s", job_id)
    assert run(db, "select status,cancel_requested from public.morpheuswire_pipeline_jobs where id=%s",
               job_id) == ["error", True]
    db.close()


def test_paused_admission_recovery_uses_terminal_then_fresh_command():
    project, owner, _source, review, job_id, token = fixture()
    _proof, evidence, old_command, first = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    paused = uuid.uuid4()
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
      paused, project, owner, json.dumps({"approval_authority": first["admission"]}))
    run(db, "update public.morpheuswire_pipeline_jobs set status='paused' where id=%s", paused)
    run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','skeleton',1,'{}'::jsonb)",
        project, owner, uuid.uuid4())
    with pytest.raises(Exception, match="approval_authority_stale"):
        run(db, "update public.morpheuswire_pipeline_jobs set status='queued' where id=%s", paused)
    second = run(db, """select public.morpheuswire_checkpoint_command(
      %s,%s,%s,'approve','skeleton',2,%s::jsonb)""",
      project, owner, uuid.uuid4(), json.dumps(evidence))[0]
    with pytest.raises(Exception, match="approval_paused_admission_identity_immutable"):
        run(db, """update public.morpheuswire_pipeline_jobs
          set status='queued',payload=%s::jsonb where id=%s""",
          json.dumps({"approval_authority": second["admission"]}), paused)
    run(db, "update public.morpheuswire_pipeline_jobs set status='error',cancel_requested=true where id=%s", paused)
    run(db, """update public.morpheuswire_pipeline_jobs
      set status='queued',cancel_requested=false,payload=%s::jsonb where id=%s""",
      json.dumps({"approval_authority": second["admission"]}), paused)
    assert run(db, """select state from public.morpheuswire_checkpoint_dispatch_outbox
      where project_id=%s and command_id=%s""", project, old_command)[0] == "admitted"
    assert run(db, """select state from public.morpheuswire_checkpoint_dispatch_outbox
      where project_id=%s and command_id=%s""", project, second["commandId"])[0] == "admitted"
    db.close()


@pytest.mark.parametrize("status", ["queued", "running"])
def test_admitted_active_job_cannot_rewrite_primary_key(status):
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, command, approved = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    active_id, active_token = uuid.uuid4(), uuid.uuid4()
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload,
       project_fence_token,project_fence_version)
      values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb,%s,2)""",
      active_id, project, owner, json.dumps({"approval_authority": approved["admission"]}),
      active_token)
    if status == "running":
        run(db, """update public.morpheuswire_project_execution_fences
          set status='held',owner_job_id=%s,owner_job_key='preproduction_build',
          owner_worker_name='worker',lease_token=%s,fence_version=2,
          expires_at=clock_timestamp()+interval '10 minutes' where project_id=%s""",
          active_id, active_token, project)
        run(db, """update public.morpheuswire_pipeline_jobs
          set status='running',worker_name='worker',claimed_by='worker' where id=%s""",
          active_id)
    with pytest.raises(Exception, match="approval_admitted_job_id_immutable"):
        run(db, "update public.morpheuswire_pipeline_jobs set id=%s where id=%s",
            uuid.uuid4(), active_id)
    assert run(db, "select id,status from public.morpheuswire_pipeline_jobs where id=%s", active_id) == [active_id, status]
    assert run(db, """select job_id,state from public.morpheuswire_checkpoint_dispatch_outbox
      where project_id=%s and command_id=%s""", project, command) == [active_id, "admitted"]
    db.close()


def test_unadmitted_legacy_queued_job_id_rewrite_is_not_caught_by_admission_guard():
    db = connect()
    project, owner, old_id, new_id = (
        "approval_" + uuid.uuid4().hex, uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    )
    run(db, "insert into public.user_projects(id,owner_user_id) values (%s,%s)", project, owner)
    run(db, "set session_replication_role=replica")
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'preproduction_build',2,'queued','{}'::jsonb)""",
      old_id, project, owner)
    run(db, "set session_replication_role=origin")
    run(db, "set role service_role")
    run(db, "update public.morpheuswire_pipeline_jobs set id=%s where id=%s", new_id, old_id)
    assert run(db, "select id from public.morpheuswire_pipeline_jobs where project_id=%s", project)[0] == new_id
    assert run(db, "select count(*) from public.morpheuswire_checkpoint_dispatch_outbox where project_id=%s", project)[0] == 0
    db.close()


@pytest.mark.parametrize("bad_revision", [-1, 1.5, "nope", "9" * 100, 9223372036854775808])
def test_invalid_authority_revision_rejects_without_consuming_outbox(bad_revision):
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, command, approved = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    authority = {**approved["admission"], "revision": bad_revision}
    with pytest.raises(Exception, match="approval_authority_revision_invalid"):
        run(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload)
          values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
          uuid.uuid4(), project, owner, json.dumps({"approval_authority": authority}))
    assert run(db, """select state from public.morpheuswire_checkpoint_dispatch_outbox
      where project_id=%s and command_id=%s""", project, command)[0] == "pending"
    db.close()


def test_bigint_max_revision_reaches_stale_comparison_without_overflow():
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, command, approved = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    authority = {**approved["admission"], "revision": 9223372036854775807}
    with pytest.raises(Exception, match="approval_authority_stale"):
        run(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload)
          values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
          uuid.uuid4(), project, owner, json.dumps({"approval_authority": authority}))
    assert run(db, """select state from public.morpheuswire_checkpoint_dispatch_outbox
      where project_id=%s and command_id=%s""", project, command)[0] == "pending"
    db.close()


def test_paid_predecessor_guard_rejects_preexisting_malformed_authority():
    db = connect()
    project, owner, job_id, attempt_id = "approval_" + uuid.uuid4().hex, uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    run(db, "insert into public.user_projects(id,owner_user_id) values (%s,%s)", project, owner)
    # Model an already-persisted active row from before this additive guard.
    run(db, "set session_replication_role=replica")
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'frame_generation',5,'running',%s::jsonb)""",
      job_id, project, owner, json.dumps({"approval_authority": {"revision": "9" * 100}}))
    run(db, "set session_replication_role=origin")
    run(db, "insert into public.morpheuswire_production_attempts(id,job_id,status) values (%s,%s,'reserved')",
        attempt_id, job_id)
    run(db, "set role service_role")
    with pytest.raises(Exception, match="approval_paid_revision_invalid"):
        run(db, "update public.morpheuswire_production_attempts set status='submitting' where id=%s", attempt_id)
    assert run(db, "select status from public.morpheuswire_production_attempts where id=%s", attempt_id)[0] == "reserved"
    db.close()


@pytest.mark.parametrize("payload", [{}, {"approval_authority": {"revision": "9" * 100}}])
def test_revoke_cancels_preexisting_malformed_running_job(payload):
    db = connect()
    project, owner, job_id, fence_token = (
        "approval_" + uuid.uuid4().hex, uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    )
    run(db, "insert into public.user_projects(id,owner_user_id) values (%s,%s)", project, owner)
    # A pre-migration active job must remain withdrawable, even if its old
    # authority envelope is absent or malformed. Keep a real held fence.
    run(db, "set session_replication_role=replica")
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload,
       project_fence_token,project_fence_version,worker_name,claimed_by)
      values (%s,%s,%s,'frame_generation',5,'running',%s::jsonb,%s,1,'worker','worker')""",
      job_id, project, owner, json.dumps(payload), fence_token)
    run(db, "set session_replication_role=origin")
    run(db, """insert into public.morpheuswire_project_execution_fences
      (project_id,status,owner_job_id,owner_job_key,owner_worker_name,
       lease_token,fence_version,expires_at)
      values (%s,'held',%s,'frame_generation','worker',%s,1,
        clock_timestamp()+interval '10 minutes')""", project, job_id, fence_token)
    run(db, "set role service_role")
    revoked = run(db, """select public.morpheuswire_checkpoint_command(
      %s,%s,%s,'revoke','script',0,'{}'::jsonb)""", project, owner, uuid.uuid4())[0]
    assert revoked["approvalRevision"] == 1
    assert run(db, "select status,cancel_requested from public.morpheuswire_pipeline_jobs where id=%s",
               job_id) == ["running", True]
    db.close()


def test_website_media_reserve_checks_withdrawal_even_for_existing_lease():
    project, owner, source, review, atom_job, atom_token = fixture()
    _proof, _evidence, skeleton_command, skeleton = publish_and_approve(
        project, owner, review, atom_job, atom_token
    )
    db = connect()
    run(db, "set role service_role")
    pre_job, pre_token = uuid.uuid4(), uuid.uuid4()
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload,
       expected_authoring_revision,project_fence_token,project_fence_version)
      values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb,'pre-in',%s,2)""",
      pre_job, project, owner, json.dumps({"approval_authority": skeleton["admission"]}), pre_token)
    run(db, """update public.morpheuswire_project_execution_fences
      set status='held',owner_job_id=%s,owner_job_key='preproduction_build',
      owner_worker_name='worker',lease_token=%s,fence_version=2,
      expires_at=clock_timestamp()+interval '10 minutes' where project_id=%s""",
      pre_job, pre_token, project)
    run(db, """update public.morpheuswire_pipeline_jobs
      set status='running',worker_name='worker',claimed_by='worker' where id=%s""", pre_job)
    # The admitted compiler may replace a prior mutable graph pointer. Its new
    # terminal publication becomes the next gate's exact reviewed identity.
    review = {**review, "objectPath": "graph/second.json", "sha256": "d" * 64}
    run(db, """update public.morpheuswire_project_assets
      set storage_object_path=%s,checksum_sha256=%s where id=%s""",
      review["objectPath"], review["sha256"], review["assetId"])
    transition = dict(p_project_id=project, p_job_key="preproduction_build",
                      p_worker_name="worker", p_lease_token=str(pre_token),
                      p_fence_version=2, p_status="complete", p_progress=100)
    publication = dict(p_project_id=project, p_owner_user_id=str(owner),
                       p_job_id=str(pre_job), p_fence_token=str(pre_token),
                       p_fence_version=2, p_gate="entity", p_input_revision="pre-in",
                       p_output_revision="pre-in", p_artifacts=[review],
                       p_checker={"passed": True, "kind": "reference_park", "scope": "entity"},
                       p_consumed_command_id=str(skeleton_command))
    run(db, "select public.morpheuswire_complete_checkpoint_publication(%s::jsonb,%s::jsonb)",
        json.dumps(transition), json.dumps(publication))
    entity_evidence = run(db, "select public.morpheuswire_checkpoint_review(%s,%s)", project, owner)[0]["gates"]["pre_assets"]["evidence"]
    entity_command = uuid.uuid4()
    entity = run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','entity',1,%s::jsonb)",
                 project, owner, entity_command, json.dumps(entity_evidence))[0]
    ref_job, ref_token = uuid.uuid4(), uuid.uuid4()
    run(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload,
       project_fence_token,project_fence_version)
      values (%s,%s,%s,'reference_build',4,'queued',%s::jsonb,%s,3)""",
      ref_job, project, owner, json.dumps({"approval_authority": entity["admission"]}), ref_token)
    run(db, """update public.morpheuswire_project_execution_fences
      set status='held',owner_job_id=%s,owner_job_key='reference_build',
      owner_worker_name='worker',lease_token=%s,fence_version=3,
      expires_at=clock_timestamp()+interval '10 minutes' where project_id=%s""",
      ref_job, ref_token, project)
    run(db, """update public.morpheuswire_pipeline_jobs
      set status='running',worker_name='worker',claimed_by='worker' where id=%s""", ref_job)
    reserve_sql = """select public.economy_reserve_media_item(
      %s,%s,%s,'references','item',%s,'','',1,0,'tier',0,NULL,%s::jsonb)"""
    reserve_args = (uuid.uuid4(), owner, project + ':reference_build', 'c'*64,
                    json.dumps({"fence_token": str(ref_token)}))
    assert run(db, reserve_sql, *reserve_args)[0]["transitioned"] is True
    run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','entity',2,'{}'::jsonb)",
        project, owner, uuid.uuid4())
    with pytest.raises(Exception, match="approval_media_job_inactive|approval_media_authority_stale"):
        run(db, reserve_sql, *reserve_args)
    # Inspect ACL instead of intentionally invoking a revoked SECURITY DEFINER
    # function: this Supabase PostgreSQL image crashes its backend on that call.
    assert run(db, """select has_function_privilege('service_role',
      'public.economy_reserve_media_item_unchecked(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb)',
      'EXECUTE')""")[0] is False
    db.close()


@pytest.mark.parametrize("change,expected", [
    ("source_asset", "approval_source_drift|approval_asset_drift"),
    ("source_context", "approval_publication_stale|approval_source_context_drift"),
    ("review_asset", "approval_asset_drift"),
])
def test_publication_cannot_be_approved_after_evidence_drift(change, expected):
    project, owner, source, review, job_id, token = fixture()
    _proof, evidence, _command, _result = publish_and_approve(
        project, owner, review, job_id, token, approve=False
    )
    db = connect()
    run(db, "set role service_role")
    if change == "source_asset":
        run(db, "update public.morpheuswire_project_assets set checksum_sha256=%s where id=%s",
            "e" * 64, source["assetId"])
    elif change == "source_context":
        run(db, "update public.user_projects set concept=%s::jsonb where id=%s",
            json.dumps({"new": True}), project)
        with pytest.raises(Exception, match="approval_source_drift"):
            run(db, "select public.morpheuswire_checkpoint_assert_source(%s,%s,%s::jsonb,%s::jsonb)",
                project, owner, json.dumps(evidence["source_assets"]),
                json.dumps(evidence["source_context"]))
    else:
        run(db, "update public.morpheuswire_project_assets set storage_object_path='graph/edited.json' where id=%s",
            review["assetId"])
    with pytest.raises(Exception, match=expected):
        run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','outline',0,%s::jsonb)",
            project, owner, uuid.uuid4(), json.dumps(evidence))
    assert run(db, "select approval_revision from public.user_projects where id=%s", project)[0] == 0
    db.close()


def test_terminal_failure_rolls_back_proof_and_preserves_running_job():
    project, owner, _source, review, job_id, token = fixture()
    db = connect()
    run(db, "set role service_role")
    transition = dict(p_project_id=project, p_job_key="atom_outline", p_worker_name="wrong",
                      p_lease_token=str(token), p_fence_version=1, p_status="complete",
                      p_progress=100)
    publication = dict(p_project_id=project, p_owner_user_id=str(owner), p_job_id=str(job_id),
                       p_fence_token=str(token), p_fence_version=1, p_gate="skeleton",
                       p_input_revision="input-a", p_output_revision="output-b",
                       p_artifacts=[review], p_checker={"passed": True, "kind": "storyatom_graph", "scope": "outline"})
    with pytest.raises(Exception, match="approval_terminal_transition_failed"):
        run(db, "select public.morpheuswire_complete_checkpoint_publication(%s::jsonb,%s::jsonb)",
            json.dumps(transition), json.dumps(publication))
    assert run(db, "select count(*) from public.morpheuswire_checkpoint_publications where project_id=%s", project)[0] == 0
    assert run(db, "select status from public.morpheuswire_pipeline_jobs where id=%s", job_id)[0] == "running"
    transition["p_worker_name"] = "worker"
    publication["p_checker"] = {"passed": True}
    with pytest.raises(Exception, match="approval_publication_contract_invalid"):
        run(db, "select public.morpheuswire_complete_checkpoint_publication(%s::jsonb,%s::jsonb)",
            json.dumps(transition), json.dumps(publication))
    publication["p_checker"] = {"passed": True, "kind": "storyatom_graph", "scope": "outline"}
    run(db, "update public.morpheuswire_project_execution_fences set fence_version=2 where project_id=%s", project)
    with pytest.raises(Exception, match="approval_publication_stale_fence"):
        run(db, "select public.morpheuswire_complete_checkpoint_publication(%s::jsonb,%s::jsonb)",
            json.dumps(transition), json.dumps(publication))
    assert run(db, "select count(*) from public.morpheuswire_checkpoint_publications where project_id=%s", project)[0] == 0
    assert run(db, """select has_function_privilege('service_role',
      'public.morpheuswire_record_checkpoint_publication(text,uuid,uuid,uuid,bigint,text,text,text,jsonb,jsonb,uuid)',
      'EXECUTE')""")[0] is False
    assert run(db, "select has_table_privilege('service_role','public.morpheuswire_checkpoint_publications','INSERT')")[0] is False
    db.close()


def test_publication_requires_registered_gate_specific_checker_and_paths():
    project, owner, _source, review, job_id, token = fixture()
    db = connect()
    db.autocommit = False
    transition = dict(p_project_id=project, p_job_key="atom_outline", p_worker_name="worker",
                      p_lease_token=str(token), p_fence_version=1, p_status="complete")
    publication = dict(p_project_id=project, p_owner_user_id=str(owner), p_job_id=str(job_id),
                       p_fence_token=str(token), p_fence_version=1, p_gate="skeleton",
                       p_input_revision="input-a", p_output_revision="output-b",
                       p_artifacts=[review],
                       p_checker={"passed": True, "kind": "storyatom_graph", "scope": "outline"})
    run(db, "delete from public.morpheuswire_checkpoint_publication_policy where gate='skeleton'")
    run(db, "set role service_role")
    with pytest.raises(Exception, match="approval_publication_gate_unregistered"):
        run(db, "select public.morpheuswire_complete_checkpoint_publication(%s::jsonb,%s::jsonb)",
            json.dumps(transition), json.dumps(publication))
    db.rollback()
    run(db, "set role service_role")
    publication["p_artifacts"] = [{**review, "logicalPath": "unrelated/file.json"}]
    with pytest.raises(Exception, match="approval_publication_policy_mismatch"):
        run(db, "select public.morpheuswire_complete_checkpoint_publication(%s::jsonb,%s::jsonb)",
            json.dumps(transition), json.dumps(publication))
    db.rollback()
    db.autocommit = True
    assert run(db, "select status from public.morpheuswire_pipeline_jobs where id=%s", job_id)[0] == "running"
    db.close()


def test_future_and_nonprefix_legacy_stamps_only_report_reconciliation():
    db = connect()
    project1, project2 = ("legacy_" + uuid.uuid4().hex for _ in range(2))
    owner = uuid.uuid4()
    run(db, """insert into public.user_projects(id,owner_user_id,video_approved_at)
      values (%s,%s,clock_timestamp()+interval '1 year')""", project1, owner)
    run(db, """insert into public.user_projects(id,owner_user_id,video_approved_at)
      values (%s,%s,clock_timestamp()-interval '1 day')""", project2, owner)
    run(db, "set role service_role")
    assert run(db, "select public.morpheuswire_checkpoint_review(%s,%s)", project1, owner)[0]["reconciliationNeeded"] == "legacy_future_timestamp"
    assert run(db, "select public.morpheuswire_checkpoint_review(%s,%s)", project2, owner)[0]["reconciliationNeeded"] == "legacy_nonprefix_approval"
    db.close()


def test_revoke_first_rejects_late_queue_and_direct_grant_patch():
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, _command, approved = publish_and_approve(project, owner, review, job_id, token)
    db = connect()
    run(db, "set role service_role")
    run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','outline',1,'{}'::jsonb)",
        project, owner, uuid.uuid4())
    with pytest.raises(Exception, match="approval_authority_stale"):
        run(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload)
          values (%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb)""",
          uuid.uuid4(), project, owner, json.dumps({"approval_authority": approved["admission"]}))
    with pytest.raises(Exception, match="approval_command_required"):
        run(db, "update public.user_projects set skeleton_approved_at=clock_timestamp() where id=%s", project)
    with pytest.raises(Exception, match="approval_command_required"):
        run(db, "update public.user_projects set current_gate='video' where id=%s", project)
    db.close()


def test_service_role_cannot_spoof_command_marker_to_patch_projection():
    project, owner, _source, review, job_id, token = fixture()
    _proof, _evidence, _command, approved = publish_and_approve(project, owner, review, job_id, token)
    assert approved["approvalRevision"] == 1  # canonical definer call still succeeds
    db = connect()
    run(db, "set role service_role")
    run(db, "select set_config('morpheuswire.approval_command','on',false)")
    for statement in (
        "update public.user_projects set skeleton_approved_at=clock_timestamp() where id=%s",
        "update public.user_projects set approval_revision=approval_revision+1 where id=%s",
        "update public.user_projects set current_gate='video' where id=%s",
    ):
        with pytest.raises(Exception, match="approval_command_required"):
            run(db, statement, project)
    assert run(db, "select approval_revision,current_gate from public.user_projects where id=%s", project) == [1, None]
    db.close()


def test_revoke_before_pending_approve_wins_and_source_helper_checks_owner():
    project, owner, source, review, job_id, token = fixture()
    _proof, evidence, _command, _result = publish_and_approve(
        project, owner, review, job_id, token, approve=False
    )
    db = connect()
    run(db, "set role service_role")
    frozen = run(db, "select public.morpheuswire_checkpoint_assert_source(%s,%s,%s::jsonb,%s::jsonb)",
                 project, owner, json.dumps(evidence["source_assets"]),
                 json.dumps(evidence["source_context"]))[0]
    assert frozen["source_assets"] == evidence["source_assets"]
    assert run(db, """select has_function_privilege('anon',
      'public.morpheuswire_checkpoint_assert_source(text,uuid,jsonb,jsonb)',
      'EXECUTE')""")[0] is False
    with pytest.raises(Exception, match="approval_owner_or_project_mismatch"):
        run(db, "select public.morpheuswire_checkpoint_assert_source(%s,%s,%s::jsonb,%s::jsonb)",
            project, uuid.uuid4(), json.dumps(evidence["source_assets"]),
            json.dumps(evidence["source_context"]))
    revoke = run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','outline',0,'{}'::jsonb)",
                 project, owner, uuid.uuid4())[0]
    assert revoke["approvalRevision"] == 1
    with pytest.raises(Exception, match="approval_revision_conflict"):
        run(db, "select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','outline',0,%s::jsonb)",
            project, owner, uuid.uuid4(), json.dumps(evidence))
    db.close()
