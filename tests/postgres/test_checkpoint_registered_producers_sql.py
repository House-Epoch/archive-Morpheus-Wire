"""Isolated PostgreSQL checks after the registered-producer migration.

The migration remains closed until indexed Store/graph evidence and the
worker terminal bridge can be installed together. Run only after the fixture
database owner has explicitly loaded this migration.
"""
from __future__ import annotations

import json
import os
import uuid

import pg8000.dbapi
import pytest


pytestmark = pytest.mark.skipif(
    os.getenv("MW_REGISTERED_PRODUCERS_ISOLATED") != "1"
    or not all(os.getenv(name) for name in (
        "MW_REGISTERED_PRODUCERS_DB_PORT", "MW_REGISTERED_PRODUCERS_DB_NAME",
        "MW_REGISTERED_PRODUCERS_DB_PASSWORD")),
    reason="requires explicitly owned isolated PostgreSQL fixture",
)


def connect():
    db = pg8000.dbapi.connect(host="127.0.0.1", port=int(os.environ["MW_REGISTERED_PRODUCERS_DB_PORT"]), user="postgres",
                             password=os.environ["MW_REGISTERED_PRODUCERS_DB_PASSWORD"],
                             database=os.environ["MW_REGISTERED_PRODUCERS_DB_NAME"])
    db.autocommit = True
    return db


def one(db, sql, *args):
    cursor = db.cursor()
    cursor.execute(sql, args)
    return cursor.fetchone() if cursor.description else None


def seed_owned_project(db, project, owner):
    email = f"{owner}@example.invalid"
    one(db, """insert into auth.users(id,instance_id,aud,role,email,created_at,updated_at)
      values (%s,'00000000-0000-0000-0000-000000000000','authenticated','authenticated',%s,
        clock_timestamp(),clock_timestamp())""", owner, email)
    one(db, """insert into public.user_projects(id,owner_user_id,owner_email,name)
      values (%s,%s,%s,'registered proof fixture')""", project, owner, email)
    # The active job FK targets the canonical project mirror, while owner and
    # approval authority still use user_projects. Seed both real relations.
    one(db, """insert into public.morpheuswire_projects
      (id,owner_user_id,name,storage_prefix) values (%s,%s,'registered proof fixture',%s)""",
      project, owner, project)


def test_only_reviewed_fixed_and_inherited_producers_are_registered_closed():
    db = connect()
    rows = one(db, """select jsonb_object_agg(gate,jsonb_build_object(
      'kind',checker_kind,'mode',path_mode,'operation',producer_operation,
      'enabled',enabled,'paths',cardinality(reviewed_paths)))
      from public.morpheuswire_checkpoint_publication_policy""")[0]
    assert rows["skeleton"] == {"kind": "outline_stage1_v1", "mode": "fixed",
                                "operation": "atom_outline", "enabled": False, "paths": 6}
    assert rows["pre_assets"] == {"kind": "pre_assets_park_v1", "mode": "inherited",
                                  "operation": "preproduction_build", "enabled": False, "paths": 6}
    assert rows["script"] == {"kind": "script_stage3_v1", "mode": "fixed",
                              "operation": "script_generation", "enabled": False, "paths": 1}
    for gate, kind, operation in (
        ("references", "reference_packages_v1", "reference_build"),
        ("timeline", "observed_frames_v1", "frame_generation"),
        ("video", "observed_clips_or_pages_v1", "video_generation"),
    ):
        assert rows[gate] == {"kind": kind, "mode": "dynamic",
                              "operation": operation, "enabled": False, "paths": 0}
    assert set(rows) == {"skeleton", "pre_assets", "references", "script", "timeline", "video"}
    with pytest.raises(Exception, match="checkpoint_policy_typed_paths"):
        one(db, """update public.morpheuswire_checkpoint_publication_policy
          set reviewed_paths=array['*'] where gate='references'""")
    db.close()


def test_opted_in_current_job_cannot_complete_without_publication_wrapper():
    db = connect()
    one(db, "begin")
    project = "checkpoint_" + uuid.uuid4().hex
    owner, job_id = uuid.uuid4(), uuid.uuid4()
    seed_owned_project(db, project, owner)
    one(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,target_phase,status,payload)
      values (%s,%s,%s,'atom_outline',1,'running',%s::jsonb)""",
      job_id, project, owner,
      json.dumps({"checkpoint_publication_contract": "v1"}))
    one(db, "savepoint terminal_refusal")
    with pytest.raises(Exception, match="checkpoint_registered_terminal_wrapper_required"):
        one(db, "update public.morpheuswire_pipeline_jobs set status='complete' where id=%s", job_id)
    one(db, "rollback to savepoint terminal_refusal")
    assert one(db, "select status from public.morpheuswire_pipeline_jobs where id=%s", job_id)[0] == "running"
    one(db, "rollback")
    db.close()


def test_enabled_policy_marks_real_queue_and_preserves_marker_through_claim():
    db = connect()
    one(db, "begin")
    try:
        project = "marker_" + uuid.uuid4().hex
        legacy_project = "marker_old_" + uuid.uuid4().hex
        owner, legacy_owner, job_id, legacy_id = (uuid.uuid4() for _ in range(4))
        seed_owned_project(db, project, owner)
        seed_owned_project(db, legacy_project, legacy_owner)
        one(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload)
          values (%s,%s,%s,'atom_outline',1,'running','{}'::jsonb)""", legacy_id, legacy_project, legacy_owner)
        assert one(db, "select payload->>'checkpoint_publication_contract' from public.morpheuswire_pipeline_jobs where id=%s", legacy_id)[0] is None
        one(db, "update public.morpheuswire_checkpoint_publication_policy set enabled=true where gate='skeleton'")
        one(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload)
          values (%s,%s,%s,'atom_outline',1,'queued','{}'::jsonb)""", job_id, project, owner)
        assert one(db, "select payload->>'checkpoint_publication_contract' from public.morpheuswire_pipeline_jobs where id=%s", job_id)[0] == "v1"
        one(db, "update public.morpheuswire_pipeline_jobs set status='running',payload='{}'::jsonb where id=%s", job_id)
        assert one(db, "select payload->>'checkpoint_publication_contract' from public.morpheuswire_pipeline_jobs where id=%s", job_id)[0] == "v1"
        one(db, "savepoint terminal_refusal")
        with pytest.raises(Exception, match="checkpoint_registered_terminal_wrapper_required"):
            one(db, "update public.morpheuswire_pipeline_jobs set status='complete' where id=%s", job_id)
        one(db, "rollback to savepoint terminal_refusal")
        assert one(db, "select payload->>'checkpoint_publication_contract' from public.morpheuswire_pipeline_jobs where id=%s", legacy_id)[0] is None
    finally:
        one(db, "rollback")
        db.close()


def test_actual_publication_trigger_binds_all_six_reviews_and_staged_heads():
    db = connect()
    one(db, "begin")
    try:
        project = "registered_" + uuid.uuid4().hex
        owner, job_id, fence, usage_id = (uuid.uuid4() for _ in range(4))
        seed_owned_project(db, project, owner)
        one(db, "insert into storage.buckets(id,name) values ('assets','assets') on conflict(id) do nothing")
        # A current source asset predates the accepted launch intent. All
        # reviewed outputs below are instead installed by the real atomic
        # compiler wrapper, never by direct project_assets inserts.
        source = {"logicalPath": "source_files/onboarding_config.json",
                  "assetId": str(uuid.uuid4()), "bucket": "assets",
                  "objectPath": f"{project}/source_files/onboarding_config.json",
                  "sha256": "a" * 64, "byteSize": 42}
        one(db, """insert into public.morpheuswire_project_assets
          (id,project_id,logical_path,storage_bucket,storage_object_path,asset_kind,
           file_name,content_type,byte_size,checksum_sha256)
          values (%s,%s,%s,%s,%s,'source_file','onboarding_config.json',
            'application/json',42,%s)""", source["assetId"], project,
            source["logicalPath"], source["bucket"], source["objectPath"], source["sha256"])
        manifest = {"logicalPath": "project_manifest.json", "assetId": str(uuid.uuid4()),
                    "bucket": "assets", "objectPath": f"{project}/project_manifest.json",
                    "sha256": "c" * 64, "byteSize": 45}
        one(db, """insert into public.morpheuswire_project_assets
          (id,project_id,logical_path,storage_bucket,storage_object_path,asset_kind,
           file_name,content_type,byte_size,checksum_sha256)
          values (%s,%s,%s,%s,%s,'project_file','project_manifest.json',
            'application/json',45,%s)""", manifest["assetId"], project,
            manifest["logicalPath"], manifest["bucket"], manifest["objectPath"],
            manifest["sha256"])
        creation_contract = {
            "version": "morpheus.project_creation/v1", "state": "ready",
            "inputs": {"description": "A durable story premise."},
            "confirmedAssets": [manifest, source],
        }
        one(db, """update public.user_projects
          set manifest_summary=%s::jsonb,concept=%s::jsonb where id=%s""",
            json.dumps({"creationContract": creation_contract}),
            json.dumps({"sourceText": "A durable story premise."}), project)
        launch_id, input_revision = one(db, """select id,input_revision
          from public.create_morpheuswire_storyatom_launch_intent(%s,%s,%s)""",
            project, owner, uuid.uuid4())
        one(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload,
           expected_authoring_revision,project_fence_token,project_fence_version,
           worker_name,claimed_by)
          values (%s,%s,%s,'atom_outline',1,'running',%s::jsonb,%s,%s,1,'worker','worker')""",
            job_id, project, owner,
            json.dumps({"storyatom_launch_intent_id": str(launch_id),
                        "checkpoint_publication_contract": "v1"}), input_revision, fence)
        one(db, """insert into public.morpheuswire_project_execution_fences
          (project_id,status,owner_job_id,owner_job_key,owner_worker_name,
           lease_token,fence_version,expires_at)
          values (%s,'held',%s,'atom_outline','worker',%s,1,
            clock_timestamp()+interval '10 minutes')""", project, job_id, fence)
        one(db, """insert into public.morpheuswire_usage_jobs
          (id,project_id,user_id,pipeline_job_id,job_type,status)
          values (%s,%s,%s,%s,'pipeline_run','running')""", usage_id, project, owner, job_id)
        one(db, "update public.morpheuswire_checkpoint_publication_policy set enabled=true where gate='skeleton'")
        fixed = ["creative_output/atom_outline.md", "creative_output/outline_skeleton.md",
                 "bible/bible_cast.json", "bible/bible_locations.json",
                 "bible/bible_props.json", "bible/bible_summary.json"]
        head_paths = {"store": "story_atom/sw_fixture/store.db",
                      "graph": "story_atom/sw_fixture/graph/project_graph.json"}
        rows, heads, changes = [], [], []
        for index, path in enumerate([*fixed, *head_paths.values()], 1):
            asset_id = uuid.uuid4()
            sha = f"{index:064x}"
            object_path = f"{project}/.objects/compiler/{sha}" + (".db" if path.endswith(".db") else ".json")
            one(db, """insert into storage.objects(bucket_id,name,metadata)
              values ('assets',%s,%s::jsonb)""", object_path,
              json.dumps({"size": 10 + index}))
            row = {"logicalPath": path, "assetId": str(asset_id), "bucket": "assets",
                   "objectPath": object_path, "sha256": sha, "byteSize": 10 + index}
            rows.append(row)
            changes.append({"logicalPath": path, "prior": None, "next": {
                **row, "assetKind": "review", "fileName": path.rsplit("/", 1)[-1],
                "contentType": "application/octet-stream", "metadata": {}}})
            if path in head_paths.values():
                role = next(key for key, value in head_paths.items() if value == path)
                heads.append({"role": role, **row})
        one(db, "set local role service_role")
        def callback_claim(input_revision_value=input_revision, fence_value=fence,
                           owner_value=owner, job_value=job_id, usage_value=usage_id,
                           billing_value=None):
            return one(db, """select public.morpheuswire_validate_registered_internal_claim(
              %s,%s,%s,%s,1,%s,%s,%s)""", job_value, project, owner_value,
              fence_value, input_revision_value, usage_value, billing_value)[0]
        assert callback_claim() is True
        assert one(db, """select public.morpheuswire_registered_internal_usage_requires_claim(%s)""",
                   usage_id)[0] is True
        assert one(db, """select public.morpheuswire_registered_internal_project_requires_claim(%s)""",
                   project)[0] is True
        assert callback_claim(input_revision_value="stale") is False
        assert callback_claim(fence_value=uuid.uuid4()) is False
        assert callback_claim(owner_value=uuid.uuid4()) is False
        assert callback_claim(job_value=uuid.uuid4()) is False
        assert callback_claim(usage_value=uuid.uuid4()) is False
        assert callback_claim(billing_value=uuid.uuid4()) is False
        one(db, "savepoint stale_callback")
        one(db, """update public.morpheuswire_project_execution_fences
          set expires_at=clock_timestamp()-interval '1 second' where project_id=%s""", project)
        assert callback_claim() is False
        assert one(db, """select public.morpheuswire_registered_internal_project_requires_claim(%s)""",
                   project)[0] is True
        one(db, "rollback to savepoint stale_callback")
        one(db, "savepoint changed_concept")
        one(db, """update public.user_projects set concept=%s::jsonb where id=%s""",
            json.dumps({"sourceText": "An unauthorized later premise."}), project)
        assert callback_claim() is False
        one(db, "rollback to savepoint changed_concept")
        for row in rows:
            one(db, """select public.morpheuswire_record_verified_staged_asset(
              %s,%s,%s,%s,%s,%s)""", project, owner, row["bucket"], row["objectPath"],
              row["sha256"], row["byteSize"])
        source_assets = one(db, "select public.morpheuswire_approval_source_assets(%s)", project)[0]
        source_context = one(db, "select public.morpheuswire_approval_source_context(%s)", project)[0]
        assert source_assets == [source]
        checker = {"format": "morpheuswire.registered_checkpoint_checker/v1",
                   "passed": True, "kind": "outline_stage1_v1", "scope": "skeleton",
                   "operation": "atom_outline", "project_id": project,
                   "owner_user_id": str(owner), "job_id": str(job_id),
                   "fence_token": str(fence), "fence_version": 1,
                   "input_revision": input_revision, "output_revision": "output",
                   "scopes": ["film"], "required_facts": ["outline_authored"],
                   "verified_facts": ["outline_authored"], "path_mode": "fixed",
                   "canonical_heads": heads}
        def publish(assets=rows, evidence=checker, staged_changes=changes,
                    expected_source_context=source_context):
            transition = {"p_project_id": project, "p_job_key": "atom_outline",
                          "p_worker_name": "worker", "p_lease_token": str(fence),
                          "p_fence_version": 1, "p_status": "complete", "p_progress": 100,
                          "p_message": "complete", "p_active_phase": 1, "p_target_phase": 1,
                          "p_cancel_requested": False, "p_payload": {
                              "storyatom_launch_intent_id": str(launch_id),
                              "checkpoint_publication_contract": "v1"},
                          "p_result": {}, "p_expected_authoring_revision": "output"}
            publication = {"p_project_id": project, "p_owner_user_id": str(owner),
                           "p_job_id": str(job_id), "p_fence_token": str(fence),
                           "p_fence_version": 1, "p_gate": "skeleton",
                           "p_input_revision": input_revision, "p_output_revision": "output",
                           "p_artifacts": assets, "p_checker": evidence,
                           "p_consumed_command_id": None}
            return one(db, """select public.morpheuswire_complete_checkpoint_pointer_publication(
              %s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb)""",
              uuid.uuid4(), json.dumps(transition), json.dumps(publication),
              json.dumps(source_assets), json.dumps(expected_source_context),
              json.dumps(staged_changes))[0]
        one(db, "savepoint changed_concept_publication")
        one(db, """update public.user_projects set concept=%s::jsonb where id=%s""",
            json.dumps({"sourceText": "An unauthorized later premise."}), project)
        changed_context = one(db,
            "select public.morpheuswire_approval_source_context(%s)", project)[0]
        with pytest.raises(Exception, match="storyatom_launch_stale_inputs"):
            publish(expected_source_context=changed_context)
        one(db, "rollback to savepoint changed_concept_publication")
        for variant, assets, evidence, marker in (
            ("omitted", rows[:-3] + rows[-2:], checker, "checkpoint_registered_review_set_invalid"),
            ("extra", [*rows, {**rows[0], "logicalPath": "unexpected/extra.json"}], checker,
             "approval_asset_drift"),
            ("stale", rows, {**checker, "canonical_heads": [
                {**head, "sha256": "f" * 64} if head["role"] == "store" else head for head in heads]},
             "checkpoint_canonical_head_index_drift"),
        ):
            one(db, "savepoint bad_publication")
            with pytest.raises(Exception, match=marker):
                publish(assets, evidence,
                        [change for change in changes if change["logicalPath"] in
                         {asset["logicalPath"] for asset in assets}])
            one(db, "rollback to savepoint bad_publication")
            one(db, "release savepoint bad_publication")
        proof = publish()
        assert proof["gate"] == "skeleton" and proof["pointersCurrent"] is True
        assert one(db, "select status from public.morpheuswire_pipeline_jobs where id=%s", job_id)[0] == "complete"
        assert callback_claim() is False
        assert one(db, """select public.morpheuswire_registered_internal_project_requires_claim(%s)""",
                   project)[0] is False
        listing = one(db, """select status,progress,current_gate,approval_revision
          from public.user_projects where id=%s""", project)
        assert tuple(listing) == ("skeleton_review", 20, None, 0)
        assert one(db, """select gate_waiting_since is not null from public.morpheuswire_projects
          where id=%s and owner_user_id=%s""", project, owner)[0] is True
    finally:
        one(db, "rollback")
        db.close()
