"""Modern generated AV authority against the complete isolated PostgreSQL schema.

MW_AV_ISOLATED=1 targets only mw-av-7d27 on localhost:64432. The harness
loads no DDL and makes no provider, Storage, or production network request.
Fixture rows represent the minimum durable facts the installed SQL checks.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import UUID, uuid4, uuid5

import pg8000.dbapi
import pytest

from pipeline.production.spend_envelope import build_spend_authorization
from pipeline.production.tariffs import Meter, TariffSnapshot
from pipeline.directing.runtime import DirectorRuntime
from pipeline.directing.av_profiles import AV, EVIDENCE, EVIDENCE_SHA, tariff as av_tariff
from pipeline.production.board import digest
from pipeline.production.av_input_failure import ERROR as AV_MIME_ERROR, POLICY as AV_MIME_POLICY


pytestmark = pytest.mark.skipif(
    os.getenv("MW_AV_ISOLATED") != "1", reason="dedicated localhost:64432 full-schema PostgreSQL required"
)


def connect(*, service: bool = False):
    db = pg8000.dbapi.connect(
        host="127.0.0.1", port=64432, user="supabase_admin",
        password=os.getenv("MW_AV_DB_PASSWORD", "avsql_local_test_only"), database="mw_av_full"
    )
    db.autocommit = True
    if service:
        one(db, "set role service_role")
    return db


def one(db, sql: str, *params):
    cur = db.cursor()
    cur.execute(sql, params)
    return cur.fetchone() if cur.description else None


def canonical(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def saved_manifest(db, project: str, content: dict, *, role: str = "manifest") -> dict:
    raw = canonical(content).encode()
    asset_id = str(uuid4())
    checksum = hashlib.sha256(raw).hexdigest()
    path = f"{project}/ms/production/{role}/{asset_id}/{checksum}"
    one(db, """insert into public.morpheuswire_project_assets
      (id,project_id,logical_path,asset_kind,storage_bucket,storage_object_path,file_name,
       checksum_sha256,byte_size,content_type,metadata)
      values (%s,%s,%s,'ms_artifact','assets',%s,%s,%s,%s,'application/json',%s::jsonb)""",
        asset_id, project, f".objects/modern-av/{asset_id}.json", path, f"{asset_id}.json", checksum, len(raw),
        json.dumps({"namespace": "production", "role": role}))
    return {"artifact_id": asset_id, "sha256": checksum, "media_type": "application/json",
            "durable_uri": f"supabase://assets/{path}"}


def seed_asset(db, project: str, logical_path: str, kind: str, *, content: bytes = b"fixture") -> dict:
    asset_id = str(uuid4())
    path = f"{project}/{logical_path}"
    checksum = hashlib.sha256(content).hexdigest()
    one(db, """insert into public.morpheuswire_project_assets
      (id,project_id,logical_path,asset_kind,storage_bucket,storage_object_path,
       file_name,checksum_sha256,byte_size,content_type,metadata)
      values (%s,%s,%s,%s,'assets',%s,%s,%s,%s,'application/json','{}'::jsonb)""",
        asset_id, project, logical_path, kind, path, logical_path.rsplit("/", 1)[-1],
        checksum, len(content))
    return {"logicalPath": logical_path, "assetId": asset_id, "bucket": "assets",
            "objectPath": path, "sha256": checksum, "byteSize": len(content)}


def saved_frame(db, project: str) -> dict:
    payload = b"\x89PNG\r\n\x1a\nframe-test"
    asset_id = str(uuid4())
    sha = hashlib.sha256(payload).hexdigest()
    path = f"{project}/ms/production/frame/{asset_id}/{sha}"
    one(db, """insert into public.morpheuswire_project_assets
      (id,project_id,logical_path,asset_kind,storage_bucket,storage_object_path,
       file_name,checksum_sha256,byte_size,content_type,metadata)
      values(%s,%s,%s,'ms_artifact','assets',%s,%s,%s,%s,'image/png',
        '{"namespace":"production","role":"frame"}'::jsonb)""",
      asset_id, project, f".objects/modern-av/{asset_id}.png", path,
      f"{asset_id}.png", sha, len(payload))
    return {"artifact_id": asset_id, "sha256": sha, "media_type": "image/png",
            "durable_uri": f"supabase://assets/{path}"}


def saved_clip(db, project: str) -> dict:
    payload = b"\x00\x00\x00\x18ftypmp42fixture"
    asset_id = str(uuid4())
    sha = hashlib.sha256(payload).hexdigest()
    path = f"{project}/ms/production/clip/{asset_id}/{sha}"
    one(db, """insert into public.morpheuswire_project_assets
      (id,project_id,logical_path,asset_kind,storage_bucket,storage_object_path,
       file_name,checksum_sha256,byte_size,content_type,metadata)
      values(%s,%s,%s,'ms_artifact','assets',%s,%s,%s,%s,'video/mp4',
        '{"namespace":"production","role":"clip"}'::jsonb)""",
      asset_id, project, f".objects/modern-av/{asset_id}.mp4", path,
      f"{asset_id}.mp4", sha, len(payload))
    return {"artifact_id": asset_id, "sha256": sha, "media_type": "video/mp4",
            "durable_uri": f"supabase://assets/{path}"}


@dataclass
class Run:
    project: str
    owner: str
    run_id: str
    plan: dict
    revision: dict
    context: dict
    context_reference: dict


@dataclass
class AuthorityFixture:
    run: Run
    job_id: str
    fence_token: str
    director_id: str
    media_id: str
    observer_id: str
    target_id: str
    request: dict
    request_reference: dict
    command_id: str


@dataclass
class ClipFixture:
    run: Run
    job_id: str
    fence_token: str
    director_id: str
    media_id: str
    observer_id: str
    target_id: str
    video_decision_id: str
    request: dict
    request_reference: dict
    frame_reference: dict


def seed_run(*, authorized_micro_usd: int = 50_000_000,
             executor_config: dict | None = None) -> Run:
    db = connect()
    project = "avsql_" + uuid4().hex
    owner, run_id = str(uuid4()), str(uuid4())
    one(db, "insert into auth.users(id) values (%s)", owner)
    one(db, """insert into public.user_projects(id,owner_user_id,owner_email,name)
      values (%s,%s,%s,%s)""", project, owner, f"{owner}@example.invalid", "AV SQL fixture")
    one(db, """insert into public.morpheuswire_projects
      (id,name,owner_user_id,storage_prefix,manifest_project_id)
      values (%s,%s,%s,%s,%s)""", project, "AV SQL fixture", owner, project, project)
    revision = {"story_revision": "story-v1", "coverage_revision": "coverage-v1",
                "look_revision": "look-v1", "catalog_revision": "catalog-v1",
                "board_revision": "board-v1", "capability_revision": "cap-v1",
                "budget_revision": "budget-v1", "branch_id": "main"}
    plan = build_spend_authorization(
        budget_revision="budget-v1", tariff_revision="tariff-v1",
        scene_ids=["scene-1"], authorized_micro_usd=authorized_micro_usd,
    )
    refs = {}
    if executor_config is not None:
        refs["executor_config"] = saved_manifest(db, project, executor_config)
    context = {"format": "ms.director_runtime/v1", "mode": "ms.director",
               "run_id": run_id, "project_id": project,
               "authoring_revision": "authored-v1", "revision_stamp": revision,
               "refs": refs, "prerequisites": []}
    ref = saved_manifest(db, project, context)
    db.close()
    return Run(project, owner, run_id, plan, revision, context, ref)


def create_run(run: Run, *, context: dict | None = None):
    db = connect(service=True)
    try:
        return one(db, """select public.morpheuswire_create_production_run(
            %s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb)""",
            run.run_id, run.project, run.owner, json.dumps(run.plan),
            json.dumps(context or run.context), json.dumps(run.context_reference))[0]
    finally:
        db.close()


def seed_frame_authority(run: Run) -> AuthorityFixture:
    """Seed only durable source/approval/job/decision facts on the real schema.

    The checker registration is explicitly local test configuration. It cannot
    establish that a production checker has been registered or run.
    """
    db = connect()
    one(db, "delete from public.morpheuswire_checkpoint_publication_policy where gate='script'")
    source = seed_asset(db, run.project, "source_files/avsql.json", "source_file")
    review = seed_asset(db, run.project, f"story_atom/graph/{run.project}.json", "graph")
    one(db, """insert into public.morpheuswire_storyatom_launch_intents
      (project_id,launch_request_id,job_key,owner_user_id,contract_version,
       input_revision,source_snapshot,confirmed_assets,launch_inputs)
      values (%s,%s,'atom_outline',%s,'morpheus.storyatom_launch/v1',%s,
        %s::jsonb,%s::jsonb,'{}'::jsonb)""", run.project, str(uuid4()), run.owner,
        "a" * 64, json.dumps([source]), json.dumps([source]))
    source_assets = one(db, "select public.morpheuswire_approval_source_assets(%s)", run.project)[0]
    source_context = one(db, "select public.morpheuswire_approval_source_context(%s)", run.project)[0]
    one(db, """insert into public.morpheuswire_checkpoint_publication_policy
      (gate,checker_kind,reviewed_paths) values
      ('script','avsql_local_checker',array['story_atom/graph/{project_id}.json'])
      on conflict(gate) do update set checker_kind=excluded.checker_kind,
        reviewed_paths=excluded.reviewed_paths""")
    approval_job, approval_fence, publication_id, command_id = (str(uuid4()) for _ in range(4))
    one(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,status) values
      (%s,%s,%s,'production_prepare','complete')""", approval_job, run.project, run.owner)
    one(db, """insert into public.morpheuswire_checkpoint_publications
      (id,project_id,owner_user_id,job_id,gate,fence_token,fence_version,
       input_revision,output_revision,source_assets,source_context,review_assets,checker)
      values(%s,%s,%s,%s,'script',%s,1,'input-v1',%s,%s::jsonb,%s::jsonb,
        %s::jsonb,%s::jsonb)""", publication_id, run.project, run.owner, approval_job,
        approval_fence, run.context["authoring_revision"], json.dumps(source_assets),
        json.dumps(source_context), json.dumps([review]),
        json.dumps({"passed": True, "kind": "avsql_local_checker", "scope": "script"}))
    evidence = {"publication_id": publication_id, "input_revision": "input-v1",
                "output_revision": run.context["authoring_revision"],
                "source_assets": source_assets, "source_context": source_context,
                "review_assets": [review]}
    one(db, """insert into public.morpheuswire_checkpoint_commands
      (project_id,command_id,actor_user_id,action,gate,expected_revision,evidence,result)
      values(%s,%s,%s,'approve','script',0,%s::jsonb,'{}'::jsonb)""",
        run.project, command_id, run.owner, json.dumps(evidence))
    one(db, """insert into public.morpheuswire_checkpoint_bindings
      (project_id,gate,command_id,approval_revision,source_assets,source_context,
       review_assets,producer_jobs,approved_at)
      values(%s,'script',%s,1,%s::jsonb,%s::jsonb,%s::jsonb,'[]'::jsonb,now())""",
        run.project, command_id, json.dumps(source_assets), json.dumps(source_context),
        json.dumps([review]))
    one(db, """insert into public.morpheuswire_checkpoint_dispatch_outbox
      (project_id,command_id,job_key,gate) values
      (%s,%s,'frame_generation','script')""", run.project, command_id)
    dispatch_id = str(uuid4())
    version = one(db, "select version from public.morpheuswire_production_runs where run_id=%s", run.run_id)[0]
    db.close()
    service = connect(service=True)
    dispatched = one(service, """select public.morpheuswire_dispatch_production_stage(
      %s,%s,%s,%s,1,%s,%s,'frame_generation',%s,'{}'::jsonb)""",
      run.project, run.owner, dispatch_id, command_id, run.run_id, version,
      run.context["authoring_revision"])[0]
    job_id = dispatched["jobId"]
    service.close()
    db = connect()
    fence_token = str(uuid4())
    one(db, """insert into public.morpheuswire_project_execution_fences
      (project_id,fence_version,lease_token,owner_job_id,owner_job_key,
       owner_worker_name,status,expires_at)
      values(%s,1,%s,%s,'frame_generation','avsql-worker','held',now()+interval '1 hour')""",
      run.project, fence_token, job_id)
    one(db, """update public.morpheuswire_pipeline_jobs set status='running',
      project_fence_token=%s,project_fence_version=1,worker_name='avsql-worker',
      claimed_by='avsql-worker' where id=%s""", fence_token, job_id)
    decision_id, director_id = (str(uuid4()) for _ in range(2))
    media_id = str(uuid5(UUID(decision_id), "frame-render/v1"))
    observer_id = str(uuid5(UUID(media_id), "generated-media-observer/v1"))
    director_ref = saved_manifest(db, run.project, {"director": decision_id})
    db.autocommit = False
    one(db, """insert into public.morpheuswire_production_attempts
      (id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
       revision_stamp,maximum_micro_usd,generated_ms,status,provider_request_id,
       terminal_receipt,actual_micro_usd,artifact_id,outcome)
      values(%s,%s,'turn_00001:director','agent',false,%s,'{}'::jsonb,
        %s::jsonb,100,0,'complete','director-paid','{}'::jsonb,1,%s,'delivered')""",
        director_id, run.run_id, "b" * 64, json.dumps(run.revision),
        director_ref["artifact_id"])
    one(db, """update public.morpheuswire_production_budgets set
      committed_micro_usd=1,normal_committed_micro_usd=1,
      counters=jsonb_set(counters,'{agent_call_cap}','1'::jsonb)
      where id=%s""", run.run_id)
    db.commit()
    db.autocommit = True
    one(db, """insert into public.morpheuswire_production_director_moments
      (id,run_id,position,chronology_context,decision_reference,turn_attempt_id)
      values(%s,%s,1,'{}'::jsonb,%s::jsonb,%s)""", str(uuid4()), run.run_id,
        json.dumps({"decision_id": decision_id, "reference": director_ref}), director_id)
    request = {"format": "ms.compiled-image/1.0.0", "revision": run.revision,
               "request_digest": "c" * 64}
    request_reference = saved_manifest(db, run.project, request)
    db.close()
    return AuthorityFixture(run, job_id, fence_token, director_id, media_id,
                            observer_id, decision_id, request, request_reference, command_id)


def seed_clip_authority(run: Run, *, request_profile_id: str = "fixture-video") -> ClipFixture:
    frame = seed_frame_authority(run)
    db = connect()
    moment_id = one(db, """select id from public.morpheuswire_production_director_moments
      where run_id=%s and decision_reference->>'decision_id'=%s""",
      run.run_id, frame.target_id)[0]
    frame_ref = saved_frame(db, run.project)
    observation_ref = saved_manifest(db, run.project, {"accepted_frame": frame.target_id},
                                     role="observation")
    frame_fact_id = str(uuid4())
    frame_record = {"format": "morpheus.generated_media/v1", "target_id": frame.target_id,
                    "provider_receipt": {"observer_attempt_id": frame.observer_id}}
    coverage_ref = saved_manifest(db, run.project, {"coverage": [frame.target_id]})
    one(db, """insert into public.morpheuswire_production_frame_lanes
      (run_id,coverage_reference,initial_revision_stamp)
      values(%s,%s::jsonb,%s::jsonb)""", run.run_id,
      json.dumps(coverage_ref), json.dumps(run.revision))
    one(db, """insert into public.morpheuswire_production_frame_slots
      (run_id,frame_id,position,scene_id,intent_sha256)
      values(%s,%s,1,'scene-1',%s)""", run.run_id, frame.target_id, "d" * 64)
    one(db, """insert into public.morpheuswire_generated_observation_proofs
      (generated_media_id,run_id,target_kind,target_id,record,observer_attempt_id,
       observation_reference,decision)
      values(%s,%s,'frame',%s,%s::jsonb,%s,%s::jsonb,'accept')""",
      frame_fact_id, run.run_id, frame.target_id, json.dumps(frame_record),
      frame.observer_id, json.dumps(observation_ref))
    one(db, """insert into public.morpheuswire_production_generated_media
      (id,run_id,target_kind,target_id,intent_sha256,operation,input_reference,
       direction_reference,artifact_reference,provider_receipt,observation_reference,
       record,job_id,fence_token,fence_version,director_moment_id)
      values(%s,%s,'frame',%s,%s,'generate',%s::jsonb,%s::jsonb,%s::jsonb,
        '{}'::jsonb,%s::jsonb,%s::jsonb,%s,%s,1,%s)""",
      frame_fact_id, run.run_id, frame.target_id, "d" * 64,
      json.dumps(frame.request_reference), json.dumps(coverage_ref),
      json.dumps(frame_ref), json.dumps(observation_ref), json.dumps(frame_record),
      frame.job_id, frame.fence_token, moment_id)
    one(db, """update public.morpheuswire_production_frame_slots
      set generated_media_id=%s where run_id=%s and frame_id=%s""",
      frame_fact_id, run.run_id, frame.target_id)
    one(db, """insert into public.morpheuswire_production_generated_media_current
      (run_id,target_kind,target_id,generated_media_id)
      values(%s,'frame',%s,%s)""", run.run_id, frame.target_id, frame_fact_id)
    one(db, """update public.morpheuswire_production_director_moments
      set generated_media_id=%s where id=%s""", frame_fact_id, moment_id)
    one(db, """insert into public.morpheuswire_production_director_finish
      (run_id,decision_reference,selected_count,frame_budget)
      values(%s,%s::jsonb,1,1)""", run.run_id, json.dumps(coverage_ref))
    one(db, """update public.morpheuswire_pipeline_jobs set status='complete'
      where id=%s""", frame.job_id)
    one(db, "delete from public.morpheuswire_checkpoint_publication_policy where gate='timeline'")
    timeline_review = seed_asset(db, run.project, f"story_atom/timeline/{run.project}.json", "graph")
    one(db, """insert into public.morpheuswire_checkpoint_publication_policy
      (gate,checker_kind,reviewed_paths) values
      ('timeline','avsql_local_checker',array['story_atom/timeline/{project_id}.json'])""")
    source_assets = one(db, "select public.morpheuswire_approval_source_assets(%s)", run.project)[0]
    source_context = one(db, "select public.morpheuswire_approval_source_context(%s)", run.project)[0]
    approval_job, approval_token, publication_id, command_id = (str(uuid4()) for _ in range(4))
    one(db, """insert into public.morpheuswire_pipeline_jobs
      (id,project_id,owner_user_id,job_key,status) values
      (%s,%s,%s,'timeline_generation','complete')""", approval_job, run.project, run.owner)
    one(db, """insert into public.morpheuswire_checkpoint_publications
      (id,project_id,owner_user_id,job_id,gate,fence_token,fence_version,
       input_revision,output_revision,source_assets,source_context,review_assets,checker)
      values(%s,%s,%s,%s,'timeline',%s,1,'timeline-input-v1',%s,%s::jsonb,
        %s::jsonb,%s::jsonb,%s::jsonb)""", publication_id, run.project, run.owner,
      approval_job, approval_token, run.context["authoring_revision"],
      json.dumps(source_assets), json.dumps(source_context), json.dumps([timeline_review]),
      json.dumps({"passed": True, "kind": "avsql_local_checker", "scope": "timeline"}))
    evidence = {"publication_id": publication_id, "input_revision": "timeline-input-v1",
                "output_revision": run.context["authoring_revision"],
                "source_assets": source_assets, "source_context": source_context,
                "review_assets": [timeline_review]}
    one(db, """insert into public.morpheuswire_checkpoint_commands
      (project_id,command_id,actor_user_id,action,gate,expected_revision,evidence,result)
      values(%s,%s,%s,'approve','timeline',0,%s::jsonb,'{}'::jsonb)""",
      run.project, command_id, run.owner, json.dumps(evidence))
    one(db, """insert into public.morpheuswire_checkpoint_bindings
      (project_id,gate,command_id,approval_revision,source_assets,source_context,
       review_assets,producer_jobs,approved_at)
      values(%s,'timeline',%s,1,%s::jsonb,%s::jsonb,%s::jsonb,'[]'::jsonb,now())""",
      run.project, command_id, json.dumps(source_assets), json.dumps(source_context),
      json.dumps([timeline_review]))
    one(db, """insert into public.morpheuswire_checkpoint_dispatch_outbox
      (project_id,command_id,job_key,gate)
      values(%s,%s,'video_generation','timeline')""", run.project, command_id)
    intent_ref = saved_manifest(db, run.project, {"clip": "clip-1"})
    one(db, """insert into public.morpheuswire_production_clip_lanes
      (run_id,intent_reference,initial_revision_stamp)
      values(%s,%s::jsonb,%s::jsonb)""", run.run_id,
      json.dumps(intent_ref), json.dumps(run.revision))
    one(db, """insert into public.morpheuswire_production_clip_slots
      (run_id,clip_id,position,scene_id,intent_sha256,required_frame_ids)
      values(%s,'clip-1',1,'scene-1',%s,%s::jsonb)""",
      run.run_id, "e" * 64, json.dumps([frame.target_id]))
    version = one(db, "select version from public.morpheuswire_production_runs where run_id=%s",
                  run.run_id)[0]
    db.close()
    service = connect(service=True)
    dispatched = one(service, """select public.morpheuswire_dispatch_production_stage(
      %s,%s,%s,%s,1,%s,%s,'video_generation',%s,'{}'::jsonb)""",
      run.project, run.owner, str(uuid4()), command_id, run.run_id, version,
      run.context["authoring_revision"])[0]
    job_id = dispatched["jobId"]
    service.close()
    db = connect()
    video_token = str(uuid4())
    one(db, """update public.morpheuswire_project_execution_fences
      set fence_version=2,lease_token=%s,owner_job_id=%s,
        owner_job_key='video_generation',owner_worker_name='avsql-worker',
        status='held',expires_at=now()+interval '1 hour'
      where project_id=%s""", video_token, job_id, run.project)
    one(db, """update public.morpheuswire_pipeline_jobs set status='running',
      project_fence_token=%s,project_fence_version=2,worker_name='avsql-worker',
      claimed_by='avsql-worker' where id=%s""", video_token, job_id)
    decision_ref = saved_manifest(db, run.project, {"selected_frame": frame.target_id},
                                  role="observation")
    director_input = saved_manifest(db, run.project, {"clip_input": "clip-1"})
    director_id = str(uuid4())
    db.autocommit = False
    one(db, """insert into public.morpheuswire_production_attempts
      (id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
       revision_stamp,maximum_micro_usd,generated_ms,status,provider_request_id,
       terminal_receipt,actual_micro_usd,artifact_id,outcome,input_manifest)
      values(%s,%s,'clip-1:director','agent',false,%s,'{}'::jsonb,%s::jsonb,
        100,0,'complete','clip-director-paid','{}'::jsonb,1,%s,'delivered',%s::jsonb)""",
      director_id, run.run_id, "f" * 64, json.dumps(run.revision),
      decision_ref["artifact_id"], json.dumps(director_input))
    one(db, """update public.morpheuswire_production_budgets set
      committed_micro_usd=2,normal_committed_micro_usd=2,
      counters=jsonb_set(counters,'{agent_call_cap}','2'::jsonb)
      where id=%s""", run.run_id)
    db.commit()
    db.autocommit = True
    video_decision_id = str(uuid5(UUID(run.run_id),
                                  "video-decision/v1:" + decision_ref["artifact_id"]))
    one(db, """insert into public.morpheuswire_production_video_decisions
      (id,run_id,position,clip_id,intent_sha256,turn_attempt_id,input_reference,
       decision_reference,selected_moments)
      values(%s,%s,1,'clip-1',%s,%s,%s::jsonb,%s::jsonb,%s::jsonb)""",
      video_decision_id, run.run_id, "e" * 64, director_id,
      json.dumps(director_input), json.dumps({"reference": decision_ref}),
      json.dumps([{"moment_id": str(moment_id), "decision_id": frame.target_id,
                   "generated_media_id": frame_fact_id, "artifact_reference": frame_ref}]))
    request = {"format": "ms.compiled-video/4.0.0", "branch_revision": run.revision,
               "request_profile_id": request_profile_id,
               "request_digest": "a" * 64, "selected_frame_ids": [frame.target_id],
               "references": [{**frame_ref, "role": "opening_anchor",
                               "uri": "https://fixture.invalid/frame.png"}]}
    request_ref = saved_manifest(db, run.project, request)
    db.close()
    media_id = str(uuid5(UUID(video_decision_id), "video-render/v1"))
    observer_id = str(uuid5(UUID(media_id), "generated-media-observer/v1"))
    return ClipFixture(run, job_id, video_token, director_id, media_id, observer_id,
                       "clip-1", video_decision_id, request, request_ref, frame_ref)


def test_full_predecessor_and_modern_run_creation():
    db = connect()
    try:
        # This must be the loaded real schema, not a table/function double.
        for signature in (
            "public.morpheuswire_create_production_run(uuid,text,uuid,jsonb,jsonb,jsonb)",
            "public.morpheuswire_checkpoint_assert_source(text,uuid,jsonb,jsonb)",
            "public.morpheuswire_commit_observed_generated_media(uuid,uuid,uuid,text,text,uuid,jsonb,text,uuid,jsonb,jsonb,uuid,uuid,bigint)",
        ):
            assert one(db, "select to_regprocedure(%s)", signature)[0], signature
        assert one(db, """select count(*) from pg_trigger
          where tgrelid='public.morpheuswire_production_attempts'::regclass
            and tgname='approval_paid_submission_guard'""")[0] == 1
    finally:
        db.close()
    run = seed_run()
    created = create_run(run)
    assert created["status"] == "ready"
    assert created["context"] == run.context
    assert "review_policy" not in created["context"]
    assert create_run(run) == created  # Exact retry keeps one canonical run.


def test_retired_review_policy_is_rejected_by_real_run_rpc():
    run = seed_run()
    retired = {**run.context, "review_policy": "automatic_clear"}
    with pytest.raises(Exception, match="production_context_invalid"):
        create_run(run, context=retired)
    db = connect()
    try:
        assert one(db, "select count(*) from public.morpheuswire_production_runs where run_id=%s", run.run_id)[0] == 0
    finally:
        db.close()


def authority(db, run: Run, *, owner: str | None = None, job_id: str | None = None,
              request: dict | None = None, request_reference: dict | None = None):
    request = request or {"format": "ms.compiled-video/4.0.0", "branch_revision": run.revision,
                          "request_digest": "a" * 64, "references": [], "selected_frame_ids": []}
    request_reference = request_reference or saved_manifest(db, run.project, request)
    return one(db, """select public.morpheuswire_assert_modern_media_authority(
      %s,%s,'clips','clip-1',%s,%s,%s::jsonb,%s,%s,%s,1,null)""",
        run.run_id, owner or run.owner, str(uuid4()), str(uuid4()),
        json.dumps(request_reference), canonical(request), job_id or str(uuid4()), str(uuid4()))[0]


def test_modern_authority_rejects_wrong_owner_and_unproven_job():
    run = seed_run()
    create_run(run)
    db = connect()
    try:
        with pytest.raises(Exception, match="generated_av_modern_run_required"):
            authority(db, run, owner=str(uuid4()))
        with pytest.raises(Exception, match="generated_av_job_forbidden"):
            authority(db, run)
    finally:
        db.close()
    service = connect(service=True)
    try:
        with pytest.raises(Exception, match="permission denied"):
            authority(service, run)
    finally:
        service.close()


def test_current_source_and_native_publication_are_real_sql_authorities():
    run = seed_run()
    create_run(run)
    fixture = seed_frame_authority(run)
    db = connect(service=True)
    try:
        binding = one(db, """select source_assets,source_context from
          public.morpheuswire_checkpoint_bindings where project_id=%s and gate='script'""",
          run.project)
        source = one(db, """select public.morpheuswire_checkpoint_assert_source(
          %s,%s,%s::jsonb,%s::jsonb)""", run.project, run.owner,
          json.dumps(binding[0]), json.dumps(binding[1]))[0]
        assert source["source_assets"] == binding[0]
        one(db, """select public.morpheuswire_assert_native_publication(
          %s,%s,%s,'script',1,%s)""", run.project, run.owner,
          fixture.command_id, run.context["authoring_revision"])
    finally:
        db.close()


def observer_tariff() -> dict:
    return TariffSnapshot(
        revision="tariff-v1", provider="xai", model="grok-4.7", operation="responses",
        recorded_at="2026-10-04T00:00:00Z", meters=(Meter("input_tokens", 1),
                                                    Meter("output_tokens", 1)),
        additional_max_micro_usd=0,
    ).reservation_snapshot({"input_tokens": 1, "output_tokens": 1})


class SQLRpcClient:
    """The production RPC shape, executing named calls against actual PostgreSQL."""

    def __init__(self, db):
        self.db = db

    async def rpc(self, name: str, payload: dict):
        assert name == "morpheuswire_ensure_generated_observation_commitment"
        names = []
        values = []
        for key, value in payload.items():
            assert key.startswith("p_")
            names.append(f"{key} => %s::jsonb" if isinstance(value, (dict, list)) else f"{key} => %s")
            values.append(json.dumps(value) if isinstance(value, (dict, list)) else value)
        return one(self.db, f"select public.{name}({','.join(names)})", *values)[0]


def ensure_frame_via_producer(db, f: AuthorityFixture):
    tariff = {
        "revision": "tariff-v1", "provider": "xai", "model": "grok-4.7",
        "operation": "responses", "recorded_at": "2026-10-04T00:00:00Z",
        "fixed_micro_usd": 0, "surcharge_basis_points": 0,
        "fees_and_taxes_included": False, "additional_max_micro_usd": 0,
        "meters": [{"name": "input_tokens", "micro_usd_per_unit": 1, "units_per_price": 1},
                   {"name": "output_tokens", "micro_usd_per_unit": 1, "units_per_price": 1}],
    }
    runtime = object.__new__(DirectorRuntime)
    runtime.client = SQLRpcClient(db)
    runtime.config = {"director": {"model": "grok-4.7", "context_window_tokens": 1,
                                   "max_output_tokens": 1, "tariff": tariff}}
    runtime.identity = {"run_id": f.run.run_id, "user_id": f.run.owner,
                        "project_id": f.run.project}
    runtime.fence = {"job_id": f.job_id, "fence_token": f.fence_token, "fence_version": 1}
    runtime.repair = None
    runtime.context = {}
    runtime.replacement_attempt_ids = set()
    asyncio.run(runtime._preflight_observer_budget(
        stage="frames", target=f.target_id, revision=f.run.revision,
        director_id=f.director_id, media_id=f.media_id, media_maximum=1_000_000,
        request_reference=f.request_reference, compiled=f.request))
    return one(db, """select to_jsonb(c) from public.morpheuswire_observer_commitments c
      where c.observer_attempt_id=%s""", f.observer_id)[0]


def ensure_frame(db, fixture: AuthorityFixture, *, owner: str | None = None,
                 request_reference: dict | None = None, media_maximum: int = 1_000_000,
                 observer_id: str | None = None):
    f = fixture
    return one(db, """select public.morpheuswire_ensure_generated_observation_commitment(
      %s,%s,'frames',%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,false,'normal',
      %s::jsonb,%s,%s,%s,1,null)""",
      f.run.run_id, owner or f.run.owner, f.target_id, f.director_id, f.media_id,
      observer_id or f.observer_id, json.dumps(f.run.revision), json.dumps(observer_tariff()),
      media_maximum, json.dumps(request_reference or f.request_reference),
      canonical(f.request), f.job_id, f.fence_token)[0]


def ensure_clip(db, f: ClipFixture, *, request: dict | None = None,
                reference: dict | None = None):
    return one(db, """select public.morpheuswire_ensure_generated_observation_commitment(
      %s,%s,'clips',%s,%s,%s,%s,%s::jsonb,%s::jsonb,1000000,false,'normal',
      %s::jsonb,%s,%s,%s,2,null)""",
      f.run.run_id, f.run.owner, f.target_id, f.director_id, f.media_id,
      f.observer_id, json.dumps(f.run.revision), json.dumps(observer_tariff()),
      json.dumps(reference or f.request_reference), canonical(request or f.request),
      f.job_id, f.fence_token)[0]


def seed_video_usage_job(f: ClipFixture) -> str:
    usage_id = str(uuid4())
    db = connect()
    one(db, """insert into public.morpheuswire_usage_jobs
      (id,project_id,user_id,pipeline_job_id,run_id,job_type,status)
      values(%s,%s,%s,%s,'video_generation','pipeline_run','running')""",
      usage_id, f.run.project, f.run.owner, f.job_id)
    one(db, """update public.morpheuswire_pipeline_jobs
      set payload=jsonb_set(payload,'{ms_director_usage_job_id}',to_jsonb(%s::text))
      where id=%s""", usage_id, f.job_id)
    db.close()
    return usage_id


def reserve_clip_media(db, f: ClipFixture, usage_id: str, *, tariff: dict | None = None):
    tariff = tariff or {"revision": "tariff-v1", "provider": "replicate", "model": "fixture-video",
                        "operation": "video", "meters": [{"name": "generated_ms"}],
                        "maximum_micro_usd": 1_000_000}
    return one(db, """select public.morpheuswire_reserve_media_request(
      %s,%s,%s,%s,'video',false,%s,%s::jsonb,%s::jsonb,1000000,1000,'normal',
      %s::jsonb,%s,%s,%s,2)""", f.run.run_id, f.run.owner, f.media_id,
      f.target_id, f.request["request_digest"], json.dumps(tariff),
      json.dumps(f.run.revision), json.dumps(f.request_reference), usage_id,
      f.job_id, f.fence_token)[0]


def seed_clip_wallet(f: ClipFixture, usage_id: str,
                     *, provider: str = "replicate", model: str = "fixture-video") -> tuple[str, str]:
    db = connect()
    authorization_id, charge_id, lease = (str(uuid4()) for _ in range(3))
    lineage = {"mode": "ms.director", "production_run_id": f.run.run_id,
               "budget_revision": f.run.revision["budget_revision"]}
    one(db, """insert into public.morpheuswire_media_execution_authorizations
      (id,project_id,stage,authoring_revision,actor_id,estimated_max_usd,
       idempotency_key,status,metadata)
      values(%s,%s,'clips',%s,%s,1,%s,'authorized',%s::jsonb)""",
      authorization_id, f.run.project, f.run.revision["story_revision"],
      f.run.owner, "avsql-" + authorization_id, json.dumps(lineage))
    one(db, """insert into public.morpheuswire_media_item_charges
      (id,authorization_id,user_id,project_id,pipeline_job_id,stage,item_id,
       input_hash,status,provider,model,max_cost_usd,usage_job_id,lease_token,metadata)
      values(%s,%s,%s,%s,%s,'clips',%s,%s,'reserved',%s,
        %s,1,%s,%s,%s::jsonb)""",
      charge_id, authorization_id, f.run.owner, f.run.project,
      f"{f.run.project}:video_generation",
      f.target_id, f.request["request_digest"], provider, model, usage_id, lease,
      json.dumps({**lineage, "production_attempt_id": f.media_id,
                  "authoring_revision": f.run.revision["story_revision"],
                  "fence_token": f.fence_token}))
    db.close()
    return charge_id, lease


def settle_clip_media(db, f: ClipFixture, charge_id: str) -> dict:
    provider_request_id = "avsql-video-" + uuid4().hex
    receipt = {"provider": "replicate", "model": "fixture-video", "operation": "video",
               "request_id": provider_request_id, "status": "submitted",
               "received_at": "2026-10-04T00:00:00Z", "idempotency_key": f.media_id,
               "response_digest": "a" * 64}
    submitted = one(db, """select public.morpheuswire_record_production_receipt(
      %s,%s,%s,%s,%s,%s::jsonb)""", f.run.run_id, f.run.owner, f.media_id,
      f.request["request_digest"], provider_request_id, json.dumps(receipt))[0]
    assert submitted["status"] == "submitted"
    admin = connect()
    response_ref = saved_manifest(admin, f.run.project, {"provider_output": provider_request_id},
                                  role="observation")
    clip_ref = saved_clip(admin, f.run.project)
    admin.close()
    one(db, """select public.morpheuswire_record_production_response(
      %s,%s,%s,%s,%s,%s::jsonb)""", f.run.run_id, f.run.owner,
      f.media_id, f.request["request_digest"], provider_request_id,
      json.dumps(response_ref))
    admin = connect()
    one(admin, """update public.morpheuswire_media_item_charges set
      status='settled',actual_cost_usd=1,provider_request_id=%s,
      artifact_content_hash=%s,settled_at=now() where id=%s""",
      provider_request_id, clip_ref["sha256"], charge_id)
    admin.close()
    terminal = {"request_id": provider_request_id, "status": "succeeded",
                "response_digest": response_ref["sha256"], "actual_micro_usd": 1_000_000,
                "actual_generated_ms": 1000}
    with pytest.raises(Exception, match="generated_av_canonical_settlement_required"):
        one(db, """update public.morpheuswire_production_attempts set
          status='complete',outcome='delivered',actual_micro_usd=1000000,
          actual_generated_ms=1000,artifact_id=%s,terminal_receipt=%s::jsonb
          where id=%s""", clip_ref["artifact_id"], json.dumps(terminal), f.media_id)
    with pytest.raises(Exception, match="generated_av_canonical_settlement_required"):
        one(db, """select public.morpheuswire_settle_media_request(
          %s,%s,%s,1000000,1000,%s,%s::jsonb,'provider_invoice',10000000000)""",
          f.run.run_id, f.run.owner, f.media_id, clip_ref["artifact_id"],
          json.dumps(terminal))
    settled = one(db, """select public.morpheuswire_settle_media_request(
      %s,%s,%s,1000000,1000,%s,%s::jsonb,'provider_invoice',10000000000,
      %s,%s,2)""",
      f.run.run_id, f.run.owner, f.media_id, clip_ref["artifact_id"],
      json.dumps(terminal), f.job_id, f.fence_token)[0]
    assert settled["status"] == "complete"
    assert settled["outcome"] == "delivered"
    return clip_ref


def reserve_clip_av(db, f: ClipFixture, clip_ref: dict, usage_id: str,
                    *, lineage_case: str = "committed") -> dict:
    """Prepare SQL-bound AV metadata and use the public reservation RPC.

    The synthetic clip/frame bytes do not prove FFmpeg decoding, cloud reads,
    signed URLs, or a provider response. This tests the SQL authority only.
    """
    admin = connect()
    evidence_ref = saved_manifest(admin, f.run.project, EVIDENCE)
    assert evidence_ref["sha256"] == EVIDENCE_SHA
    director_input = one(admin, """select input_reference from
      public.morpheuswire_production_video_decisions where id=%s""",
      f.video_decision_id)[0]
    context_ref = saved_manifest(admin, f.run.project, {"authored_context": "fixture"})
    recorded_at = "2026-10-04T00:00:00Z"
    approval = {
        "format": "ms.generated_media_av_authorization/v1",
        "project_id": f.run.project, "owner_user_id": f.run.owner,
        "run_id": f.run.run_id, "media_attempt_id": f.media_id,
        "video_decision_id": f.video_decision_id,
        "source_reference": clip_ref, "request_reference": f.request_reference,
        "director_input_reference": director_input,
        "request_profile_ids": [AV], "actor": "machine",
        "reviewer_user_id": None, "automatic_acceptance": False,
        "evidence_sha256": EVIDENCE_SHA, "evidence_reference": evidence_ref,
        "revision_stamp": f.run.revision, "recorded_at": recorded_at,
        "lineage_case": lineage_case, "decision_projection_canonical": None,
    }
    approval_ref = saved_manifest(admin, f.run.project, approval)
    source_evidence = {
        "format": "ms.full_av_evidence/v1", "source_reference": clip_ref,
        "image_references": [f.frame_reference], "context_reference": context_ref,
    }
    source_ref = saved_manifest(admin, f.run.project, source_evidence)
    av_tariff_snapshot = av_tariff(AV, revision=f.run.plan["tariff_revision"],
                                  recorded_at=recorded_at).reservation_snapshot(
                                      {"input_tokens": 1_048_576, "output_tokens": 65_536})
    request = {
        "format": "ms.paid_av_observation/v2", "project_id": f.run.project,
        "owner_user_id": f.run.owner, "run_id": f.run.run_id,
        "request_profile_id": AV, "input_reference": source_ref,
        "approval_reference": approval_ref, "source_reference": clip_ref,
        "source_evidence": source_evidence,
        "media_urls": [{"reference": clip_ref}, {"reference": f.frame_reference}],
        "tariff_snapshot": av_tariff_snapshot, "revision_stamp": f.run.revision,
        "automatic_acceptance": False,
    }
    request["request_digest"] = digest(request)
    request_ref = saved_manifest(admin, f.run.project, request)
    admin.close()
    attempt_id = str(uuid5(UUID(f.run.run_id),
                           f"production-av:{clip_ref['artifact_id']}:{f.request_reference['artifact_id']}"))
    attempt = one(db, """select public.morpheuswire_reserve_generated_av_observation(
      %s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s::jsonb,%s,%s,%s,2)""",
      f.run.run_id, f.run.owner, attempt_id, clip_ref["artifact_id"] + ":av_audit",
      request["request_digest"], json.dumps(av_tariff_snapshot), json.dumps(f.run.revision),
      json.dumps(request_ref), canonical(request), usage_id,
      json.dumps(approval_ref), canonical(approval), f.job_id, f.fence_token)[0]
    return {"attempt": attempt, "attempt_id": attempt_id, "request": request,
            "request_reference": request_ref, "approval": approval,
            "approval_reference": approval_ref}


def replay_clip_av(db, f: ClipFixture, clip_ref: dict, usage_id: str, prepared: dict):
    return one(db, """select public.morpheuswire_reserve_generated_av_observation(
      %s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s::jsonb,%s,%s,%s,2)""",
      f.run.run_id, f.run.owner, prepared["attempt_id"],
      clip_ref["artifact_id"] + ":av_audit", prepared["request"]["request_digest"],
      json.dumps(prepared["request"]["tariff_snapshot"]), json.dumps(f.run.revision),
      json.dumps(prepared["request_reference"]), canonical(prepared["request"]), usage_id,
      json.dumps(prepared["approval_reference"]), canonical(prepared["approval"]),
      f.job_id, f.fence_token)[0]


def settle_clip_av(db, f: ClipFixture, prepared: dict, *, replace_fence: bool = False) -> dict:
    attempt_id = prepared["attempt_id"]
    request_digest = prepared["request"]["request_digest"]
    provider_request_id = "avsql-audit-" + uuid4().hex
    receipt = {"provider": "replicate", "model": "google/gemini-3.1-pro",
               "operation": "av_observation", "request_id": provider_request_id,
               "status": "submitted", "received_at": "2026-10-04T00:00:00Z",
               "idempotency_key": attempt_id, "response_digest": "c" * 64}
    submitted = one(db, """select public.morpheuswire_record_production_receipt(
      %s,%s,%s,%s,%s,%s::jsonb)""", f.run.run_id, f.run.owner, attempt_id,
      request_digest, provider_request_id, json.dumps(receipt))[0]
    assert submitted["status"] == "submitted"
    admin = connect()
    response_ref = saved_manifest(admin, f.run.project,
                                  {"provider_response": provider_request_id}, role="observation")
    report_ref = saved_manifest(admin, f.run.project,
                                {"advisory_report": provider_request_id}, role="observation")
    admin.close()
    one(db, """select public.morpheuswire_record_production_response(
      %s,%s,%s,%s,%s,%s::jsonb)""", f.run.run_id, f.run.owner, attempt_id,
      request_digest, provider_request_id, json.dumps(response_ref))
    actual = 100 * 2 + 20 * 12
    usage = {"basis": "provider_metrics_at_authorized_tariff",
             "metrics": {"token_input_count": 100, "token_output_count": 20},
             "request_profile_id": AV, "evidence_sha256": EVIDENCE_SHA,
             "input_tokens": 100, "output_tokens": 20,
             "input_micro_usd_per_token": 2, "output_micro_usd_per_token": 12,
             "actual_micro_usd": actual}
    terminal = {"request_id": provider_request_id, "status": "succeeded",
                "response_digest": response_ref["sha256"], "actual_micro_usd": actual,
                "actual_generated_ms": 0}
    settlement_token, settlement_version = f.fence_token, 2
    if replace_fence:
        settlement_token, settlement_version = str(uuid4()), 3
        admin = connect()
        one(admin, """update public.morpheuswire_project_execution_fences
          set lease_token=%s,fence_version=3,expires_at=now()+interval '1 hour'
          where project_id=%s and owner_job_id=%s""",
          settlement_token, f.run.project, f.job_id)
        one(admin, """update public.morpheuswire_pipeline_jobs
          set project_fence_token=%s,project_fence_version=3
          where id=%s""", settlement_token, f.job_id)
        admin.close()
    with pytest.raises(Exception, match="generated_av_canonical_settlement_required"):
        one(db, """select public.morpheuswire_settle_av_observation(
          %s,%s,%s,%s,0,'delivered',%s,%s::jsonb,%s::jsonb)""",
          f.run.run_id, f.run.owner, attempt_id, actual, report_ref["artifact_id"],
          json.dumps(terminal), json.dumps(usage))
    if replace_fence:
        with pytest.raises(Exception, match="production_stale_fence"):
            one(db, """select public.morpheuswire_settle_av_observation(
              %s,%s,%s,%s,0,'delivered',%s,%s::jsonb,%s::jsonb,%s,%s,2)""",
              f.run.run_id, f.run.owner, attempt_id, actual, report_ref["artifact_id"],
              json.dumps(terminal), json.dumps(usage), f.job_id, f.fence_token)
    settled = one(db, """select public.morpheuswire_settle_av_observation(
      %s,%s,%s,%s,0,'delivered',%s,%s::jsonb,%s::jsonb,%s,%s,%s)""",
      f.run.run_id, f.run.owner, attempt_id, actual, report_ref["artifact_id"],
      json.dumps(terminal), json.dumps(usage), f.job_id, settlement_token,
      settlement_version)[0]
    assert settled["status"] == "complete"
    assert settled["outcome"] == "delivered"
    replay = one(db, """select public.morpheuswire_settle_av_observation(
      %s,%s,%s,%s,0,'delivered',%s,%s::jsonb,%s::jsonb,%s,%s,%s)""",
      f.run.run_id, f.run.owner, attempt_id, actual, report_ref["artifact_id"],
      json.dumps(terminal), json.dumps(usage), f.job_id, settlement_token,
      settlement_version)[0]
    assert replay == settled
    return settled


def seed_submitting_clip_av():
    run = seed_run()
    create_run(run)
    f = seed_clip_authority(run)
    usage_id = seed_video_usage_job(f)
    db = connect(service=True)
    ensure_clip(db, f)
    reserve_clip_media(db, f, usage_id)
    charge_id, lease = seed_clip_wallet(f, usage_id)
    one(db, """select public.morpheuswire_bind_production_media_wallet(
      %s,%s,%s,%s,%s)""", run.run_id, run.owner, f.media_id, charge_id, lease)
    one(db, """select public.morpheuswire_begin_media_request(
      %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, f.media_id,
      f.job_id, f.fence_token, f.request["request_digest"])
    clip_ref = settle_clip_media(db, f, charge_id)
    prepared = reserve_clip_av(db, f, clip_ref, usage_id)
    begun = one(db, """select public.morpheuswire_begin_av_observation(
      %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, prepared["attempt_id"],
      f.job_id, f.fence_token, prepared["request"]["request_digest"])[0]
    assert begun["may_submit"] is True
    return db, f, clip_ref, usage_id, prepared


def settle_mime_failure(db, f: ClipFixture, prepared: dict) -> dict:
    attempt_id = prepared["attempt_id"]
    request_digest = prepared["request"]["request_digest"]
    provider_request_id = "avsql-mime-" + uuid4().hex
    response = {"id": provider_request_id, "model": "google/gemini-3.1-pro",
                "status": "failed", "output": None, "error": AV_MIME_ERROR,
                "metrics": {}}
    admin = connect()
    response_ref = saved_manifest(admin, f.run.project, response, role="observation")
    admin.close()
    receipt = {"provider": "replicate", "model": "google/gemini-3.1-pro",
               "operation": "av_observation", "request_id": provider_request_id,
               "status": "submitted", "received_at": "2026-10-04T00:00:00Z",
               "idempotency_key": attempt_id, "response_digest": "d" * 64}
    one(db, """select public.morpheuswire_record_production_receipt(
      %s,%s,%s,%s,%s,%s::jsonb)""", f.run.run_id, f.run.owner, attempt_id,
      request_digest, provider_request_id, json.dumps(receipt))
    one(db, """select public.morpheuswire_record_production_response(
      %s,%s,%s,%s,%s,%s::jsonb)""", f.run.run_id, f.run.owner, attempt_id,
      request_digest, provider_request_id, json.dumps(response_ref))
    proof = {"format": "ms.av_failed_input_receipt/v1", "actor": "machine",
             "policy": AV_MIME_POLICY, "request_digest": request_digest,
             "provider_request_id": provider_request_id,
             "response_reference": response_ref, "actual_micro_usd": 0}
    admin = connect()
    proof_ref = saved_manifest(admin, f.run.project, proof, role="observation")
    admin.close()
    one(db, """select public.morpheuswire_record_production_diagnostic(
      %s,%s,%s,%s,%s::jsonb)""", f.run.run_id, f.run.owner, attempt_id,
      request_digest, json.dumps(proof_ref))
    failed = one(db, """select public.morpheuswire_settle_av_input_failure(
      %s,%s,%s,%s,%s::jsonb,%s,%s,%s,2)""",
      f.run.run_id, f.run.owner, attempt_id, canonical(response),
      json.dumps(proof_ref), canonical(proof), f.job_id, f.fence_token)[0]
    assert failed["status"] == "complete"
    assert failed["outcome"] == "provider_failed"
    assert failed["actual_micro_usd"] == 0
    return failed


def reserve_mime_retry(db, f: ClipFixture, clip_ref: dict, usage_id: str,
                       prepared: dict) -> dict:
    retry_request = {key: value for key, value in prepared["request"].items()
                     if key != "request_digest"}
    retry_request["mime_repair"] = "explicit video/mp4 input MIME"
    retry_request["request_digest"] = digest(retry_request)
    admin = connect()
    retry_ref = saved_manifest(admin, f.run.project, retry_request)
    admin.close()
    retry_id = str(uuid5(UUID(prepared["attempt_id"]), "av-input-repair/v1"))
    attempt = one(db, """select public.morpheuswire_reserve_generated_av_observation(
      %s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s::jsonb,%s,%s,%s,2)""",
      f.run.run_id, f.run.owner, retry_id, clip_ref["artifact_id"] + ":av_audit",
      retry_request["request_digest"], json.dumps(retry_request["tariff_snapshot"]),
      json.dumps(f.run.revision), json.dumps(retry_ref), canonical(retry_request),
      usage_id, json.dumps(prepared["approval_reference"]),
      canonical(prepared["approval"]), f.job_id, f.fence_token)[0]
    return {"attempt": attempt, "attempt_id": retry_id, "request": retry_request,
            "request_reference": retry_ref, "approval": prepared["approval"],
            "approval_reference": prepared["approval_reference"]}


def test_frame_commitment_requires_current_authority_and_holds_exact_replay():
    run = seed_run()
    create_run(run)
    f = seed_frame_authority(run)
    fixture_admin = connect()
    alternate_reference = saved_manifest(fixture_admin, run.project, f.request)
    fixture_admin.close()
    db = connect(service=True)
    try:
        with pytest.raises(Exception, match="generated_observation_commitment_required"):
            one(db, """insert into public.morpheuswire_production_attempts
              (id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
               revision_stamp,maximum_micro_usd,generated_ms)
              values(%s,%s,%s,'image',false,%s,'{}'::jsonb,%s::jsonb,1000000,0)""",
              f.media_id, run.run_id, f.target_id, f.request["request_digest"],
              json.dumps(run.revision))
        first = ensure_frame_via_producer(db, f)
        assert first["state"] == "held"
        assert ensure_frame(db, f)["id"] == first["id"]
        with pytest.raises(Exception, match="generated_av_commitment_conflict"):
            ensure_frame(db, f, media_maximum=2_000_000)
        with pytest.raises(Exception, match="generated_av_commitment_conflict"):
            ensure_frame(db, f, request_reference=alternate_reference)
        budget = one(db, """select held_micro_usd,normal_held_micro_usd from
          public.morpheuswire_production_budgets where id=%s""", run.run_id)
        assert budget == [2, 2]
    finally:
        db.close()


def test_frame_commitment_rejects_insufficient_cap_and_stale_source():
    run = seed_run()
    create_run(run)
    f = seed_frame_authority(run)
    db = connect(service=True)
    try:
        with pytest.raises(Exception, match="production_observer_funding_required"):
            ensure_frame(db, f, media_maximum=run.plan["authorized_micro_usd"])
        assert one(db, """select count(*) from public.morpheuswire_observer_commitments
          where run_id=%s""", run.run_id)[0] == 0
    finally:
        db.close()
    admin = connect()
    one(admin, "update public.user_projects set concept=%s::jsonb where id=%s",
        json.dumps({"changed": True}), run.project)
    admin.close()
    db = connect(service=True)
    try:
        with pytest.raises(Exception, match="approval_source_drift"):
            ensure_frame(db, f)
    finally:
        db.close()


def test_concurrent_exact_frame_commitment_replay_holds_once():
    run = seed_run()
    create_run(run)
    f = seed_frame_authority(run)
    barrier = Barrier(2)

    def call():
        db = connect(service=True)
        try:
            barrier.wait(timeout=10)
            return ensure_frame(db, f)["id"]
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(call)
        second = pool.submit(call)
        assert first.result(timeout=15) == second.result(timeout=15)
    db = connect()
    try:
        assert one(db, """select count(*) from public.morpheuswire_observer_commitments
          where run_id=%s and state='held'""", run.run_id)[0] == 1
        assert one(db, "select held_micro_usd from public.morpheuswire_production_budgets where id=%s",
                   run.run_id)[0] == 2
    finally:
        db.close()


def test_clip_commitment_requires_selected_accepted_frame_and_full_av_hold():
    run = seed_run()
    create_run(run)
    f = seed_clip_authority(run)
    db = connect(service=True)
    try:
        with pytest.raises(Exception, match="generated_observation_commitment_required"):
            one(db, """insert into public.morpheuswire_production_attempts
              (id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
               revision_stamp,maximum_micro_usd,generated_ms,input_manifest)
              values(%s,%s,%s,'video',false,%s,'{}'::jsonb,%s::jsonb,1000000,1000,
                %s::jsonb)""", f.media_id, run.run_id, f.target_id,
                f.request["request_digest"], json.dumps(run.revision),
                json.dumps(f.request_reference))
        held = ensure_clip(db, f)
        assert held["state"] == "held"
        assert ensure_clip(db, f)["id"] == held["id"]
        assert one(db, """select state,maximum_micro_usd from
          public.morpheuswire_av_commitments where media_attempt_id=%s""",
          f.media_id) == ["held", 5_800_000]
        assert one(db, """select held_micro_usd from public.morpheuswire_production_budgets
          where id=%s""", run.run_id)[0] == 5_800_002
    finally:
        db.close()


def test_clip_media_reservation_and_begin_require_exact_upfront_holds():
    run = seed_run()
    create_run(run)
    f = seed_clip_authority(run)
    usage_id = seed_video_usage_job(f)
    db = connect(service=True)
    try:
        ensure_clip(db, f)
        attempt = reserve_clip_media(db, f, usage_id)
        assert attempt["status"] == "reserved"
        assert attempt["input_manifest"] == f.request_reference
        charge_id, lease = seed_clip_wallet(f, usage_id)
        bound = one(db, """select public.morpheuswire_bind_production_media_wallet(
          %s,%s,%s,%s,%s)""", run.run_id, run.owner, f.media_id,
          charge_id, lease)[0]
        assert bound["media_wallet"]["item_charge_id"] == charge_id
        begun = one(db, """select public.morpheuswire_begin_media_request(
          %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, f.media_id,
          f.job_id, f.fence_token, f.request["request_digest"])[0]
        assert begun["may_submit"] is True
        assert begun["attempt"]["status"] == "submitting"
        clip_ref = settle_clip_media(db, f, charge_id)
        assert clip_ref["media_type"] == "video/mp4"
        assert one(db, """select held_micro_usd from public.morpheuswire_production_budgets
          where id=%s""", run.run_id)[0] == 5_800_002
    finally:
        db.close()


def test_paid_clip_redeems_full_av_hold_only_through_exact_fenced_reservation():
    run = seed_run()
    create_run(run)
    f = seed_clip_authority(run)
    usage_id = seed_video_usage_job(f)
    db = connect(service=True)
    try:
        ensure_clip(db, f)
        reserve_clip_media(db, f, usage_id)
        charge_id, lease = seed_clip_wallet(f, usage_id)
        one(db, """select public.morpheuswire_bind_production_media_wallet(
          %s,%s,%s,%s,%s)""", run.run_id, run.owner, f.media_id, charge_id, lease)
        one(db, """select public.morpheuswire_begin_media_request(
          %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, f.media_id,
          f.job_id, f.fence_token, f.request["request_digest"])
        clip_ref = settle_clip_media(db, f, charge_id)
        assert one(db, """select count(*) from
          public.morpheuswire_generated_av_recovery_sources where source_attempt_id=%s""",
          f.media_id)[0] == 0
        result = reserve_clip_av(db, f, clip_ref, usage_id)
        attempt = result["attempt"]
        assert attempt["status"] == "reserved"
        assert attempt["input_manifest"] == result["request_reference"]
        assert replay_clip_av(db, f, clip_ref, usage_id, result)["id"] == result["attempt_id"]
        assert one(db, """select state,attempt_id from public.morpheuswire_av_commitments
          where media_attempt_id=%s""", f.media_id) == ["redeemed", UUID(result["attempt_id"])]
        assert one(db, """select held_micro_usd from public.morpheuswire_production_budgets
          where id=%s""", run.run_id)[0] == 5_800_002
        with pytest.raises(Exception, match="production_stale_fence"):
            one(db, """select public.morpheuswire_begin_av_observation(
              %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, result["attempt_id"],
              f.job_id, str(uuid4()), result["request"]["request_digest"])
        admin = connect()
        prior_concept = one(admin, "select concept::text from public.user_projects where id=%s",
                            run.project)[0]
        one(admin, "update public.user_projects set concept=%s::jsonb where id=%s",
            json.dumps({"changed_after_av_reservation": True}), run.project)
        admin.close()
        with pytest.raises(Exception, match="approval_paid_authority_stale"):
            one(db, """select public.morpheuswire_begin_av_observation(
              %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, result["attempt_id"],
              f.job_id, f.fence_token, result["request"]["request_digest"])
        assert one(db, """select status from public.morpheuswire_production_attempts
          where id=%s""", result["attempt_id"])[0] == "reserved"
        admin = connect()
        one(admin, "update public.user_projects set concept=%s::jsonb where id=%s",
            prior_concept, run.project)
        admin.close()
        begun = one(db, """select public.morpheuswire_begin_av_observation(
          %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, result["attempt_id"],
          f.job_id, f.fence_token, result["request"]["request_digest"])[0]
        assert begun["may_submit"] is True
        assert begun["attempt"]["status"] == "submitting"
        settled = settle_clip_av(db, f, result)
        assert settled["actual_micro_usd"] == 440
        assert one(db, """select held_micro_usd from public.morpheuswire_production_budgets
          where id=%s""", run.run_id)[0] == 2
    finally:
        db.close()


def test_official_zero_charge_mime_failure_allows_one_bounded_paid_retry():
    db, f, clip_ref, usage_id, prepared = seed_submitting_clip_av()
    try:
        failed = settle_mime_failure(db, f, prepared)
        assert failed["actual_micro_usd"] == 0
        assert one(db, """select metadata->>'cost_basis' from
          public.morpheuswire_token_usage where id=%s""",
          prepared["attempt_id"])[0] == "official_model_mime_failure_no_charge"
        retry = reserve_mime_retry(db, f, clip_ref, usage_id, prepared)
        assert retry["attempt"]["status"] == "reserved"
        assert retry["attempt"]["repair"] is True
        assert retry["attempt"]["purpose"] == "contract_repair"
        assert one(db, """select held_micro_usd from public.morpheuswire_production_budgets
          where id=%s""", f.run.run_id)[0] == 5_800_002
        begun = one(db, """select public.morpheuswire_begin_av_observation(
          %s,%s,%s,%s,%s,2,%s)""", f.run.run_id, f.run.owner,
          retry["attempt_id"], f.job_id, f.fence_token,
          retry["request"]["request_digest"])[0]
        assert begun["may_submit"] is True
        assert settle_clip_av(db, f, retry)["actual_micro_usd"] == 440
        assert one(db, """select held_micro_usd from public.morpheuswire_production_budgets
          where id=%s""", f.run.run_id)[0] == 2
    finally:
        db.close()


def test_paid_av_response_settles_under_replacement_worker_claim_only():
    db, f, _clip_ref, _usage_id, prepared = seed_submitting_clip_av()
    try:
        settled = settle_clip_av(db, f, prepared, replace_fence=True)
        assert settled["status"] == "complete"
        assert settled["actual_micro_usd"] == 440
        admission = one(db, """select settlement_fence_version,settlement_fence_token
          from public.morpheuswire_generated_terminal_admissions where attempt_id=%s""",
          prepared["attempt_id"])
        assert admission[0] == 3
        assert str(admission[1]) != f.fence_token
    finally:
        db.close()


def test_synthetic_historical_snapshot_requires_exact_original_paid_source():
    """Simulate an installation-time snapshot row; no historical user data exists here."""
    run = seed_run()
    create_run(run)
    f = seed_clip_authority(run)
    usage_id = seed_video_usage_job(f)
    db = connect(service=True)
    try:
        ensure_clip(db, f)
        reserve_clip_media(db, f, usage_id)
        charge_id, lease = seed_clip_wallet(f, usage_id)
        one(db, """select public.morpheuswire_bind_production_media_wallet(
          %s,%s,%s,%s,%s)""", run.run_id, run.owner, f.media_id, charge_id, lease)
        one(db, """select public.morpheuswire_begin_media_request(
          %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, f.media_id,
          f.job_id, f.fence_token, f.request["request_digest"])
        clip_ref = settle_clip_media(db, f, charge_id)
        assert one(db, """select count(*) from public.morpheuswire_generated_av_recovery_sources
          where source_attempt_id=%s""", f.media_id)[0] == 0
        admin = connect()
        admin.autocommit = False
        one(admin, "delete from public.morpheuswire_av_commitments where media_attempt_id=%s",
            f.media_id)
        one(admin, "delete from public.morpheuswire_observer_commitments where media_attempt_id=%s",
            f.media_id)
        one(admin, """update public.morpheuswire_production_budgets set
          held_micro_usd=held_micro_usd-5800002,
          normal_held_micro_usd=normal_held_micro_usd-5800002,
          counters=jsonb_set(counters,'{agent_call_cap}',
            to_jsonb((counters->>'agent_call_cap')::bigint-2))
          where id=%s""", run.run_id)
        admin.commit()
        admin.autocommit = True
        admin.close()
        with pytest.raises(Exception, match="generated_av_upfront_commitment_required"):
            reserve_clip_av(db, f, clip_ref, usage_id,
                            lineage_case="historical_paid_recovery")
        admin = connect()
        one(admin, """insert into public.morpheuswire_generated_av_recovery_sources
          (source_attempt_id,run_id,request_digest,provider_request_id,artifact_id,
           item_charge_id,terminal_receipt)
          select a.id,a.run_id,a.request_digest,a.provider_request_id,a.artifact_id,
            (a.media_wallet->>'item_charge_id')::uuid,a.terminal_receipt
          from public.morpheuswire_production_attempts a where a.id=%s""", f.media_id)
        admin.close()
        prepared = reserve_clip_av(db, f, clip_ref, usage_id,
                                   lineage_case="historical_paid_recovery")
        assert prepared["attempt"]["status"] == "reserved"
        assert one(db, """select count(*) from public.morpheuswire_production_attempts
          where run_id=%s and category='video'""", run.run_id)[0] == 1
        assert one(db, """select held_micro_usd from public.morpheuswire_production_budgets
          where id=%s""", run.run_id)[0] == 5_800_000
        with pytest.raises(Exception, match="generated_media_paid_identity_immutable"):
            one(db, """update public.morpheuswire_production_attempts
              set terminal_receipt='{}'::jsonb where id=%s""", f.media_id)
    finally:
        db.close()


def seed_synthetic_higgs_replay():
    """Seed SQL-only Higgsfield route and durable pre-POST receipt metadata.

    Returns (run, clip_fixture, intent, config, service_db, admin_db). Callers
    must close both connections. No provider request or Storage upload occurs.
    """
    now = datetime.now(timezone.utc)
    recorded_at = (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    expires_at = (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    profile_id = "avsql_higgsfield_i2v"
    model = "higgsfield-fixture"
    price = TariffSnapshot("tariff-v1", "higgsfield", model, "image_to_video",
                           recorded_at, (Meter("generated_ms", 1000),),
                           fees_and_taxes_included=True)
    snapshot = price.reservation_snapshot({"generated_ms": 1000})
    base_tariff = {k: v for k, v in snapshot.items() if k != "maximum_micro_usd"}
    base_tariff["meters"] = [{k: v for k, v in meter.items()
                             if k != "maximum_quantity"} for meter in snapshot["meters"]]
    config = {"format": "ms.executor_config/v1", "revision": "avsql-" + uuid4().hex,
              "capability_revision": "cap-v1", "tariff_revision": "tariff-v1",
              "recorded_at": recorded_at, "expires_at": expires_at,
              "videos": [{"request_profile_id": profile_id, "account_access": True,
                          "capability_verified": True, "transport_canary_passed": True,
                          "tariff": base_tariff}]}
    run = seed_run(executor_config=config)
    create_run(run)
    admin = connect()
    one(admin, """insert into public.morpheuswire_director_executor_configs
      (revision,config,sha256,active) values(%s,%s::jsonb,%s,true)""",
      config["revision"], json.dumps(config), digest(config))
    admin.close()
    f = seed_clip_authority(run, request_profile_id=profile_id)
    usage_id = seed_video_usage_job(f)
    db = connect(service=True)
    ensure_clip(db, f)
    reserve_clip_media(db, f, usage_id, tariff=snapshot)
    charge_id, lease = seed_clip_wallet(f, usage_id, provider="higgsfield", model=model)
    one(db, """select public.morpheuswire_bind_production_media_wallet(
      %s,%s,%s,%s,%s)""", run.run_id, run.owner, f.media_id, charge_id, lease)
    begun = one(db, """select public.morpheuswire_begin_media_request(
      %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, f.media_id,
      f.job_id, f.fence_token, f.request["request_digest"])[0]
    assert begun["may_submit"] is True
    body = {"prompt": "fixture replay proof", "image_url": "https://fixture.invalid/frame.png"}
    body_text = canonical(body)
    intent = {"schema": "morpheus.higgsfield_submission_intent/v1",
              "provider": "higgsfield", "model": model, "operation": "image-to-video",
              "idempotency_key": f.media_id,
              "endpoint": "https://api.higgsfield.ai/" + model,
              "body_sha256": hashlib.sha256(body_text.encode()).hexdigest(),
              "request_body": body, "compiled_request_sha256": f.request_reference["sha256"],
              "ordered_inputs": [{"entity_id": f.request["selected_frame_ids"][0],
                                  "role": "opening_anchor",
                                  "url": "https://fixture.invalid/frame.png",
                                  "asset_id": f.frame_reference["artifact_id"],
                                  "checksum_sha256": f.frame_reference["sha256"]}]}
    admin = connect()
    one(admin, """update public.morpheuswire_production_attempts
      set receipt=%s::jsonb where id=%s""",
      json.dumps({"submission_intent": intent, "submission_body_text": body_text}),
      f.media_id)
    return run, f, intent, config, db, admin


def test_private_higgsfield_replay_gate_requires_integrated_service_caller():
    """Both direct callers are denied until the public 65000 caller is installed."""
    run, f, intent, _config, db, admin = seed_synthetic_higgs_replay()
    try:
        with pytest.raises(Exception, match="permission denied"):
            one(db, """select public.morpheuswire_assert_renderer_replay_authority(
              %s,%s,%s,%s,%s,2,%s::jsonb)""",
              f.media_id, run.owner, run.project, f.job_id, f.fence_token,
              json.dumps(intent))
        with pytest.raises(Exception, match="approval_service_role_required"):
            one(admin, """select public.morpheuswire_assert_renderer_replay_authority(
              %s,%s,%s,%s,%s,2,%s::jsonb)""",
              f.media_id, run.owner, run.project, f.job_id, f.fence_token,
              json.dumps(intent))
        assert one(admin, """select status,provider_request_id from
          public.morpheuswire_production_attempts where id=%s""",
          f.media_id) == ["submitting", None]
    finally:
        admin.close()
        db.close()
