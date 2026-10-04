"""Genuine predecessor approval and typed-cutover compatibility on an owned DB.

Run the prepare phase on the actual CAS/human schema before 55959, apply 55959
and 60000 in timestamp order, then run the verify phase. This test deliberately
uses canonical staged pointer publication and checkpoint approval RPCs. It does
not insert publication or binding rows, enable a typed policy, or buy media.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
import uuid

import pg8000.dbapi
import pytest


_REQUIRED = ("MW_HISTORY_DB_PORT", "MW_HISTORY_DB_NAME", "MW_HISTORY_DB_PASSWORD")
pytestmark = pytest.mark.skipif(
    os.getenv("MW_HISTORY_ISOLATED") != "1"
    or not all(os.getenv(key) for key in _REQUIRED),
    reason="requires explicitly owned isolated historical-cutover PostgreSQL",
)


def connect():
    db = pg8000.dbapi.connect(
        host="127.0.0.1", port=int(os.environ["MW_HISTORY_DB_PORT"]),
        user=os.getenv("MW_HISTORY_DB_USER", "supabase_admin"),
        password=os.environ["MW_HISTORY_DB_PASSWORD"],
        database=os.environ["MW_HISTORY_DB_NAME"],
    )
    db.autocommit = True
    return db


def one(db, sql, *args):
    cursor = db.cursor()
    cursor.execute(sql, args)
    return cursor.fetchone() if cursor.description else None


def _fixture_project():
    db = connect()
    project = "history_" + uuid.uuid4().hex
    owner, job, fence = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    email = f"{owner}@example.invalid"
    one(db, """insert into auth.users(id,instance_id,aud,role,email,created_at,updated_at)
      values (%s,'00000000-0000-0000-0000-000000000000','authenticated','authenticated',%s,
        clock_timestamp(),clock_timestamp())""", owner, email)
    one(db, """insert into public.user_projects(id,owner_user_id,owner_email,name)
      values (%s,%s,%s,'historical policy fixture')""", project, owner, email)
    one(db, """insert into public.morpheuswire_projects
      (id,owner_user_id,name,storage_prefix) values (%s,%s,'historical policy fixture',%s)""",
        project, owner, project)
    one(db, "insert into storage.buckets(id,name) values ('assets','assets') on conflict(id) do nothing")
    source = {"logicalPath": "source_files/onboarding_config.json", "assetId": str(uuid.uuid4()),
              "bucket": "assets", "objectPath": f"{project}/source_files/onboarding_config.json",
              "sha256": "a" * 64, "byteSize": 42}
    manifest = {"logicalPath": "project_manifest.json", "assetId": str(uuid.uuid4()),
                "bucket": "assets", "objectPath": f"{project}/project_manifest.json",
                "sha256": "c" * 64, "byteSize": 45}
    for asset, kind in ((source, "source_file"), (manifest, "project_file")):
        one(db, """insert into public.morpheuswire_project_assets
          (id,project_id,logical_path,storage_bucket,storage_object_path,asset_kind,
           file_name,content_type,byte_size,checksum_sha256)
          values (%s,%s,%s,%s,%s,%s,%s,'application/json',%s,%s)""",
            asset["assetId"], project, asset["logicalPath"], asset["bucket"],
            asset["objectPath"], kind, asset["logicalPath"].rsplit("/", 1)[-1],
            asset["byteSize"], asset["sha256"])
    creation_contract = {"version": "morpheus.project_creation/v1", "state": "ready",
                         "inputs": {"description": "A durable story premise."},
                         "confirmedAssets": [manifest, source]}
    one(db, """update public.user_projects set manifest_summary=%s::jsonb,
      concept=%s::jsonb where id=%s""",
        json.dumps({"creationContract": creation_contract}),
        json.dumps({"sourceText": "A durable story premise."}), project)
    launch, input_revision = one(db, """select id,input_revision
      from public.create_morpheuswire_storyatom_launch_intent(%s,%s,%s)""",
        project, owner, uuid.uuid4())
    one(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload,
       expected_authoring_revision,project_fence_token,project_fence_version,worker_name,claimed_by)
      values (%s,%s,%s,'atom_outline',1,'running',%s::jsonb,%s,%s,1,'worker','worker')""",
        job, project, owner, json.dumps({"storyatom_launch_intent_id": str(launch)}),
        input_revision, fence)
    one(db, """insert into public.morpheuswire_project_execution_fences
      (project_id,status,owner_job_id,owner_job_key,owner_worker_name,lease_token,fence_version,expires_at)
      values (%s,'held',%s,'atom_outline','worker',%s,1,
        clock_timestamp()+interval '10 minutes')""", project, job, fence)
    return db, project, owner, job, fence, input_revision


def _publish_and_approve_old(*, approve=True, checker_kind="historical_outline_v1",
                             checker_format=None):
    db, project, owner, job, fence, input_revision = _fixture_project()
    path = "story_atom/sw_fixture/graph/project_graph.json"
    sha = "d" * 64
    staged = {"logicalPath": path, "assetId": str(uuid.uuid4()), "bucket": "assets",
              "objectPath": f"{project}/.objects/compiler/{sha}.json", "sha256": sha,
              "byteSize": 120}
    next_asset = {**staged, "assetKind": "graph", "fileName": "project_graph.json",
                  "contentType": "application/json", "metadata": {}}
    one(db, """insert into public.morpheuswire_checkpoint_publication_policy
      (gate,checker_kind,reviewed_paths) values ('skeleton',%s,%s)
      on conflict(gate) do nothing""",
        checker_kind, [path])
    one(db, """insert into storage.objects(bucket_id,name,metadata)
      values ('assets',%s,%s::jsonb)""", staged["objectPath"], json.dumps({"size": 120}))
    one(db, "set role service_role")
    one(db, """select public.morpheuswire_record_verified_staged_asset(
      %s,%s,%s,%s,%s,%s)""", project, owner, "assets", staged["objectPath"], sha, 120)
    source = one(db, "select public.morpheuswire_approval_source_assets(%s)", project)[0]
    context = one(db, "select public.morpheuswire_approval_source_context(%s)", project)[0]
    transition = {"p_project_id": project, "p_job_key": "atom_outline",
                  "p_worker_name": "worker", "p_lease_token": str(fence),
                  "p_fence_version": 1, "p_status": "complete", "p_progress": 100,
                  "p_message": "Complete", "p_active_phase": 1, "p_target_phase": 1,
                  "p_cancel_requested": False,
                  "p_payload": {"storyatom_launch_intent_id": context["launch_intent_id"]},
                  "p_result": {}, "p_expected_authoring_revision": "old-output"}
    publication = {"p_project_id": project, "p_owner_user_id": str(owner),
                   "p_job_id": str(job), "p_fence_token": str(fence),
                   "p_fence_version": 1, "p_gate": "skeleton",
                   "p_input_revision": input_revision,
                   "p_output_revision": "old-output", "p_artifacts": [staged],
                   "p_checker": {"passed": True, "kind": checker_kind,
                                 "scope": "outline", **({"format": checker_format}
                                                     if checker_format else {})}}
    proof = one(db, """select public.morpheuswire_complete_checkpoint_pointer_publication(
      %s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb)""",
        uuid.uuid4(), json.dumps(transition), json.dumps(publication),
        json.dumps(source), json.dumps(context),
        json.dumps([{"logicalPath": path, "prior": None, "next": next_asset}]))[0]
    command = None
    if approve:
        evidence = one(db, "select public.morpheuswire_checkpoint_review(%s,%s)",
                       project, owner)[0]["gates"]["skeleton"]["evidence"]
        command = uuid.uuid4()
        accepted = one(db, """select public.morpheuswire_checkpoint_command(
          %s,%s,%s,'approve','skeleton',0,%s::jsonb)""",
            project, owner, command, json.dumps(evidence))[0]
        assert accepted["approvalRevision"] == 1
        assert str(proof["publicationId"]) == evidence["publication_id"]
    db.close()
    return project, owner, str(proof["publicationId"]), command


def _publish_predecessor_script_chain():
    """Advance four actual predecessor gates without inventing a binding row."""
    project, owner, _, previous_command = _publish_and_approve_old()
    db = connect()
    path_for = {
        "pre_assets": "story_atom/sw_fixture/graph/pre_assets.json",
        "references": "story_atom/sw_fixture/graph/references.json",
        "script": "story_atom/sw_fixture/graph/script.json",
    }
    for gate, path in path_for.items():
        one(db, """insert into public.morpheuswire_checkpoint_publication_policy
          (gate,checker_kind,reviewed_paths) values (%s,%s,%s)
          on conflict(gate) do nothing""", gate, f"historical_{gate}_v1", [path])
    one(db, "set role service_role")
    source = one(db, "select public.morpheuswire_approval_source_assets(%s)", project)[0]
    context = one(db, "select public.morpheuswire_approval_source_context(%s)", project)[0]
    previous_revision = "old-output"
    for number, (gate, job_key, phase) in enumerate((
        ("pre_assets", "preproduction_build", 2),
        ("references", "reference_build", 3),
        ("script", "script_generation", 4),
    ), 2):
        path = path_for[gate]
        next_revision = f"old-output-{number}"
        job, fence = uuid.uuid4(), uuid.uuid4()
        authority = one(db, """select result->'admission' from public.morpheuswire_checkpoint_commands
          where project_id=%s and command_id=%s""", project, previous_command)[0]
        assert authority["command_id"] == str(previous_command)
        one(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload,
           expected_authoring_revision,project_fence_token,project_fence_version)
          values (%s,%s,%s,%s,%s,'queued',%s::jsonb,%s,%s,%s)""",
            job, project, owner, job_key, phase,
            json.dumps({"approval_authority": authority}), previous_revision, fence, number)
        one(db, """update public.morpheuswire_project_execution_fences
          set status='held',owner_job_id=%s,owner_job_key=%s,owner_worker_name='worker',
            lease_token=%s,fence_version=%s,expires_at=clock_timestamp()+interval '10 minutes'
          where project_id=%s""", job, job_key, fence, number, project)
        one(db, """update public.morpheuswire_pipeline_jobs
          set status='running',worker_name='worker',claimed_by='worker' where id=%s""", job)
        sha = f"{number:064x}"
        staged = {"logicalPath": path, "assetId": str(uuid.uuid4()), "bucket": "assets",
                  "objectPath": f"{project}/.objects/compiler/{sha}.json", "sha256": sha,
                  "byteSize": 120 + number}
        next_asset = {**staged, "assetKind": "graph", "fileName": path.rsplit("/", 1)[-1],
                      "contentType": "application/json", "metadata": {}}
        admin = connect()
        one(admin, """insert into storage.objects(bucket_id,name,metadata)
          values ('assets',%s,%s::jsonb)""", staged["objectPath"],
            json.dumps({"size": staged["byteSize"]}))
        admin.close()
        one(db, """select public.morpheuswire_record_verified_staged_asset(
          %s,%s,'assets',%s,%s,%s)""", project, owner, staged["objectPath"],
            sha, staged["byteSize"])
        transition = {"p_project_id": project, "p_job_key": job_key,
                      "p_worker_name": "worker", "p_lease_token": str(fence),
                      "p_fence_version": number, "p_status": "complete", "p_progress": 100,
                      "p_message": "Complete", "p_active_phase": phase,
                      "p_target_phase": phase, "p_cancel_requested": False,
                      "p_payload": {"approval_authority": authority},
                      "p_result": {}, "p_expected_authoring_revision": next_revision}
        publication = {"p_project_id": project, "p_owner_user_id": str(owner),
                       "p_job_id": str(job), "p_fence_token": str(fence),
                       "p_fence_version": number, "p_gate": gate,
                       "p_input_revision": previous_revision,
                       "p_output_revision": next_revision, "p_artifacts": [staged],
                       "p_checker": {"passed": True, "kind": f"historical_{gate}_v1",
                                     "scope": gate},
                       "p_consumed_command_id": str(previous_command)}
        proof = one(db, """select public.morpheuswire_complete_checkpoint_pointer_publication(
          %s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb)""",
            uuid.uuid4(), json.dumps(transition), json.dumps(publication),
            json.dumps(source), json.dumps(context),
            json.dumps([{"logicalPath": path, "prior": None, "next": next_asset}]))[0]
        evidence = one(db, "select public.morpheuswire_checkpoint_review(%s,%s)",
                       project, owner)[0]["gates"][gate]["evidence"]
        previous_command = uuid.uuid4()
        accepted = one(db, """select public.morpheuswire_checkpoint_command(
          %s,%s,%s,'approve',%s,%s,%s::jsonb)""",
            project, owner, previous_command, gate, number - 1,
            json.dumps(evidence))[0]
        assert accepted["approvalRevision"] == number
        assert str(proof["publicationId"]) == evidence["publication_id"]
        previous_revision = next_revision
    db.close()
    return project, owner, previous_command, previous_revision


def test_prepare_genuine_pre_cutover_approval():
    if os.getenv("MW_HISTORY_PHASE") != "prepare":
        pytest.skip("prepare phase only")
    db = connect()
    assert one(db, "select to_regclass('public.morpheuswire_checkpoint_publication_policy_history')")[0] is None
    assert one(db, "select count(*) from public.morpheuswire_checkpoint_publication_policy")[0] == 0
    db.close()
    project, owner, proof, command = _publish_and_approve_old()
    script_project, script_owner, script_command, script_revision = _publish_predecessor_script_chain()
    # Before the typed schema exists, a legacy policy can use the same strings
    # as the later registered checker. Its unapproved proof must stay old.
    admin = connect()
    one(admin, """update public.morpheuswire_checkpoint_publication_policy
      set checker_kind='outline_stage1_v1' where gate='skeleton'""")
    collision = _publish_and_approve_old(
        approve=False, checker_kind="outline_stage1_v1",
        checker_format="morpheuswire.registered_checkpoint_checker/v1")
    one(admin, """update public.morpheuswire_checkpoint_publication_policy
      set checker_kind='historical_outline_v1' where gate='skeleton'""")
    admin.close()
    print("HISTORY_FIXTURE=" + json.dumps({"project": project, "owner": str(owner),
                                          "publication": proof, "command": str(command)}))
    print("HISTORY_SCRIPT=" + json.dumps({"project": script_project,
                                         "owner": str(script_owner),
                                         "command": str(script_command),
                                         "revision": script_revision}))
    print("HISTORY_UNAPPROVED_COLLISION=" + json.dumps(collision, default=str))


def test_between_migrations_approved_only_is_witnessed_at_cutover():
    if os.getenv("MW_HISTORY_PHASE") != "between":
        pytest.skip("between-migrations phase only")
    db = connect()
    assert one(db, "select to_regclass('public.morpheuswire_checkpoint_publication_policy_history')")[0]
    assert one(db, "select count(*) from public.morpheuswire_checkpoint_publication_policy_history")[0] == 5
    db.close()
    approved = _publish_and_approve_old()
    unapproved = _publish_and_approve_old(approve=False)
    unapproved_after_cutover = _publish_and_approve_old(approve=False)
    print("HISTORY_APPROVED_AFTER_55959=" + json.dumps(approved, default=str))
    print("HISTORY_UNAPPROVED_AFTER_55959=" + json.dumps(unapproved, default=str))
    print("HISTORY_UNAPPROVED_AFTER_CUTOVER=" + json.dumps(unapproved_after_cutover, default=str))


def test_capture_skips_only_expected_stale_validator_states():
    if os.getenv("MW_HISTORY_PHASE") != "between":
        pytest.skip("between-migrations fault classification only")
    db = connect()
    policy = one(db, """select gate,checker_kind,reviewed_paths
      from public.morpheuswire_checkpoint_publication_policy where gate='skeleton'""")
    assert policy is not None
    for sqlstate, should_skip in (("40001", True), ("23514", True), ("22000", False)):
        one(db, "begin")
        # Fault injection is confined to a rolled-back transaction. The
        # production validator and every accepted proof remain untouched.
        one(db, """create or replace function public.morpheuswire_approval_validate_assets(
          p_project_id text,p_assets jsonb) returns void language plpgsql
          set search_path=public,pg_temp as $$ begin
            raise exception 'fixture_validator_fault' using errcode='%s';
          end; $$""".replace("'%s'", f"'{sqlstate}'"))
        try:
            if should_skip:
                assert one(db, """select public.morpheuswire_capture_checkpoint_policy_history(
                  %s,%s,%s)""", *policy)[0] == 0
            else:
                with pytest.raises(Exception, match="fixture_validator_fault"):
                    one(db, """select public.morpheuswire_capture_checkpoint_policy_history(
                      %s,%s,%s)""", *policy)
        finally:
            one(db, "rollback")
    db.close()


def test_committing_approval_holds_policy_row_until_real_typed_cutover():
    if os.getenv("MW_HISTORY_PHASE") != "race":
        pytest.skip("actual cutover race phase only")
    db = connect()
    one(db, "set role service_role")
    unapproved = one(db, """select p.id,p.project_id,p.owner_user_id
      from public.morpheuswire_checkpoint_publications p
      where p.gate='skeleton' and not exists(select 1 from public.morpheuswire_checkpoint_bindings b
        where b.project_id=p.project_id and b.gate=p.gate)
        and p.checker->>'kind'=(select checker_kind from public.morpheuswire_checkpoint_publication_policy
          where gate='skeleton')
      order by p.project_id limit 1""")
    assert unapproved is not None
    publication, project, owner = unapproved
    evidence = one(db, "select public.morpheuswire_checkpoint_review(%s,%s)",
                   project, owner)[0]["gates"]["skeleton"]["evidence"]
    one(db, "begin")
    command = uuid.uuid4()
    one(db, """select public.morpheuswire_checkpoint_command(
      %s,%s,%s,'approve','skeleton',0,%s::jsonb)""",
        project, owner, command, json.dumps(evidence))
    migration = Path(__file__).resolve().parents[2] / "supabase" / "migrations" / \
        "20261004060000_checkpoint_registered_producer_contracts.sql"
    assert migration.is_file()
    finished = threading.Event()
    errors = []

    def cutover():
        other = connect()
        try:
            one(other, migration.read_text(encoding="utf-8"))
        except Exception as exc:  # thread exceptions must fail the test
            errors.append(exc)
        finally:
            other.close()
            finished.set()

    thread = threading.Thread(target=cutover, daemon=True)
    thread.start()
    time.sleep(0.3)
    assert not finished.is_set(), "typed cutover overtook an uncommitted old approval"
    one(db, "commit")
    assert finished.wait(30), "typed policy cutover did not finish after approval commit"
    thread.join(timeout=1)
    assert not errors, errors
    one(db, "reset role")
    assert one(db, """select count(*) from public.morpheuswire_checkpoint_publication_policy_history
      where publication_id=%s and approval_command_id=%s""", publication, command)[0] == 1
    one(db, "set role service_role")
    assert one(db, "select public.morpheuswire_historical_checkpoint_policy_matches(%s)",
               publication)[0] is True
    db.close()


def test_captured_approval_survives_typed_cutover_without_new_grants():
    if os.getenv("MW_HISTORY_PHASE") != "verify":
        pytest.skip("verify phase only")
    db = connect()
    witnesses = one(db, "select count(*) from public.morpheuswire_checkpoint_publication_policy_history")[0]
    assert witnesses == 7
    assert one(db, "select count(*) from public.morpheuswire_checkpoint_pre_cutover_publications")[0] == 9
    rows = db.cursor()
    rows.execute("""select h.project_id,h.owner_user_id,h.publication_id,h.approval_command_id
      from public.morpheuswire_checkpoint_publication_policy_history h
      order by h.project_id,h.gate""")
    witnessed = rows.fetchall()
    one(db, "set role service_role")
    for project, owner, publication, command in witnessed:
        assert one(db, "select public.morpheuswire_historical_checkpoint_policy_matches(%s)",
                   publication)[0] is True
        gate, revision, approval_revision = one(db, """select b.gate,p.output_revision,b.approval_revision
          from public.morpheuswire_checkpoint_bindings b
          join public.morpheuswire_checkpoint_publications p on p.id=%s
          where b.project_id=%s and b.command_id=%s""",
            publication, project, command)
        one(db, """select public.morpheuswire_assert_native_publication(
          %s,%s,%s,%s,%s,%s)""", project, owner, command, gate,
            approval_revision, revision)
    # An accepted old proof remains readable, but current source changes must
    # remove its future admission authority without mutating that old proof.
    first_project, _, first_publication, _ = witnessed[0]
    one(db, "reset role")
    one(db, "begin")
    one(db, """update public.user_projects set concept=%s::jsonb where id=%s""",
        json.dumps({"sourceText": "A different current premise."}), first_project)
    one(db, "set role service_role")
    assert one(db, "select public.morpheuswire_historical_checkpoint_policy_matches(%s)",
               first_publication)[0] is False
    one(db, "reset role")
    one(db, "rollback")
    one(db, "reset role")
    unapproved = one(db, """select p.id,p.project_id,p.owner_user_id
      from public.morpheuswire_checkpoint_publications p
      where p.gate='skeleton' and not exists(select 1
        from public.morpheuswire_checkpoint_publication_policy_history h where h.publication_id=p.id)""")
    assert unapproved is not None
    unapproved_id, unapproved_project, unapproved_owner = unapproved
    one(db, "set role service_role")
    assert one(db, "select public.morpheuswire_historical_checkpoint_policy_matches(%s)",
               unapproved_id)[0] is False
    evidence = one(db, "select public.morpheuswire_checkpoint_review(%s,%s)",
                   unapproved_project, unapproved_owner)[0]["gates"]["skeleton"]["evidence"]
    with pytest.raises(Exception, match="checkpoint_policy_binding_cutover_retry"):
        one(db, """select public.morpheuswire_checkpoint_command(
          %s,%s,%s,'approve','skeleton',0,%s::jsonb)""",
            unapproved_project, unapproved_owner, uuid.uuid4(), json.dumps(evidence))
    assert one(db, """select count(*) from public.morpheuswire_checkpoint_bindings
      where project_id=%s""", unapproved_project)[0] == 0
    assert one(db, "select bool_and(not enabled) from public.morpheuswire_checkpoint_publication_policy")[0]
    with pytest.raises(Exception, match="permission denied"):
        one(db, """insert into public.morpheuswire_checkpoint_publication_policy_history
          (publication_id,project_id,owner_user_id,job_id,gate,
           approval_command_id,checker_kind,reviewed_paths,identity_sha256)
          values (%s,%s,%s,%s,'skeleton',%s,'forged',array['x'],repeat('0',64))""",
            uuid.uuid4(), unapproved_project, unapproved_owner, uuid.uuid4(), uuid.uuid4())
    with pytest.raises(Exception, match="permission denied"):
        one(db, """insert into public.morpheuswire_checkpoint_pre_cutover_publications
          (publication_id,gate) values (%s,'skeleton')""", uuid.uuid4())
    one(db, "reset role")
    collision = one(db, """select p.id,p.project_id,p.owner_user_id
      from public.morpheuswire_checkpoint_publications p
      where p.checker->>'kind'='outline_stage1_v1'
        and p.checker->>'format'='morpheuswire.registered_checkpoint_checker/v1'""")
    assert collision is not None
    collision_id, collision_project, collision_owner = collision
    assert one(db, """select count(*) from public.morpheuswire_checkpoint_pre_cutover_publications
      where publication_id=%s and gate='skeleton'""", collision_id)[0] == 1
    one(db, "set role service_role")
    collision_evidence = one(db, "select public.morpheuswire_checkpoint_review(%s,%s)",
                             collision_project, collision_owner)[0]["gates"]["skeleton"]["evidence"]
    with pytest.raises(Exception, match="checkpoint_policy_binding_cutover_retry"):
        one(db, """select public.morpheuswire_checkpoint_command(
          %s,%s,%s,'approve','skeleton',0,%s::jsonb)""",
            collision_project, collision_owner, uuid.uuid4(), json.dumps(collision_evidence))
    assert one(db, "select public.morpheuswire_historical_checkpoint_policy_matches(%s)",
               collision_id)[0] is False
    db.close()


def test_cutover_policy_lock_wins_over_waiting_legacy_approval():
    if os.getenv("MW_HISTORY_PHASE") != "verify":
        pytest.skip("verify phase only")
    admin = connect()
    unapproved = one(admin, """select p.id,p.project_id,p.owner_user_id
      from public.morpheuswire_checkpoint_publications p
      where p.gate='skeleton' and not exists(select 1
        from public.morpheuswire_checkpoint_publication_policy_history h where h.publication_id=p.id)""")
    assert unapproved is not None
    _, project, owner = unapproved
    service = connect()
    one(service, "set role service_role")
    evidence = one(service, "select public.morpheuswire_checkpoint_review(%s,%s)",
                   project, owner)[0]["gates"]["skeleton"]["evidence"]
    one(admin, "begin")
    one(admin, """select checker_kind from public.morpheuswire_checkpoint_publication_policy
      where gate='skeleton' for update""")
    finished = threading.Event()
    errors = []
    command = uuid.uuid4()

    def delayed_approval():
        try:
            one(service, """select public.morpheuswire_checkpoint_command(
              %s,%s,%s,'approve','skeleton',0,%s::jsonb)""",
                project, owner, command, json.dumps(evidence))
        except Exception as exc:
            errors.append(exc)
        finally:
            finished.set()

    thread = threading.Thread(target=delayed_approval, daemon=True)
    thread.start()
    time.sleep(0.3)
    assert not finished.is_set(), "the approval did not wait for the policy row lock"
    one(admin, "commit")
    assert finished.wait(10)
    thread.join(timeout=1)
    assert len(errors) == 1 and "checkpoint_policy_binding_cutover_retry" in str(errors[0])
    assert one(admin, """select count(*) from public.morpheuswire_checkpoint_bindings
      where project_id=%s""", project)[0] == 0
    assert one(admin, """select count(*) from public.morpheuswire_checkpoint_commands
      where project_id=%s and command_id=%s""", project, command)[0] == 0
    service.close()
    admin.close()
