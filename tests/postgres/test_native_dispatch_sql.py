"""Real PG17 dispatch authority seams. Only localhost:59432, no schema reset."""
import importlib.util
import json
import os
from pathlib import Path
import threading
import uuid

import pg8000.dbapi
import pytest

pytestmark = pytest.mark.skipif(os.getenv("MW_HUMAN_ISOLATED") != "1", reason="isolated PG17 required")
spec = importlib.util.spec_from_file_location("native_approval_fixture", Path(__file__).with_name("test_approval_authority_sql.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
run = base.run


def connect():
    db = pg8000.dbapi.connect(host="127.0.0.1", port=59432, user="postgres", password="postgres", database="postgres")
    db.autocommit = True
    run(db, "select set_config('morpheuswire.atomic_pointer_writer','on',false)")
    return db


base.connect = connect


def fixture(video=False):
    project, owner, source, review, outline, token = base.fixture()
    _, _, command, approval = base.publish_and_approve(project, owner, review, outline, token)
    db = connect()
    run(db, "set role service_role")
    stages = [('preproduction_build','pre_assets'),('reference_build','references'),('script_generation','script')]
    if video:
        stages.append(('frame_generation','timeline'))
    for version, (key, gate) in enumerate(stages, 2):
        job, token = uuid.uuid4(), uuid.uuid4()
        run(db, """insert into public.morpheuswire_pipeline_jobs
          (id,project_id,owner_user_id,job_key,target_phase,status,payload,expected_authoring_revision)
          values(%s,%s,%s,%s,%s,'queued',%s::jsonb,'e2')""", job, project, owner, key, version,
            json.dumps({'approval_authority': approval['admission']}))
        run(db, """update public.morpheuswire_project_execution_fences
          set status='held',owner_job_id=%s,owner_job_key=%s,owner_worker_name='worker',
          lease_token=%s,fence_version=%s,expires_at=clock_timestamp()+interval '10 minutes'
          where project_id=%s""", job, key, token, version, project)
        run(db, """update public.morpheuswire_pipeline_jobs set status='running',worker_name='worker',claimed_by='worker',
          project_fence_token=%s,project_fence_version=%s where id=%s""", token, version, job)
        transition = dict(p_project_id=project,p_job_key=key,p_worker_name='worker',p_lease_token=str(token),
                          p_fence_version=version,p_status='complete',p_progress=100,p_message='complete')
        publication = dict(p_project_id=project,p_owner_user_id=str(owner),p_job_id=str(job),p_fence_token=str(token),
            p_fence_version=version,p_gate=gate,p_input_revision='e2',p_output_revision='e2',p_artifacts=[review],
            p_checker={'passed': True,'kind': 'reference_park' if gate=='pre_assets' else 'isolated_native_checker',
                       'scope':'isolated'},p_consumed_command_id=str(command))
        run(db, "select public.morpheuswire_complete_checkpoint_publication(%s::jsonb,%s::jsonb)",
            json.dumps(transition),json.dumps(publication))
        evidence = run(db,"select public.morpheuswire_checkpoint_review(%s,%s)",project,owner)[0]['gates'][gate]['evidence']
        if gate=='script': evidence['dispatch_jobs']=['production_prepare','frame_generation']
        command = uuid.uuid4()
        approval = run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve',%s,%s,%s::jsonb)",
            project,owner,command,gate,version-1,json.dumps(evidence))[0]
    db.close()
    db=connect()
    production=uuid.uuid4()
    run(db,"insert into public.morpheuswire_production_budgets(id,project_id,owner_user_id,state) values(%s,%s,%s,'authorized')",production,project,owner)
    run(db,"insert into public.morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,version,status) values(%s,%s,%s,%s::jsonb,'{}',1,'ready')",
        production,project,owner,json.dumps({'authoring_revision':'e2','prerequisites':[],
            'revision_stamp':{'board_revision':None}}))
    run(db,"set role service_role")
    request=[project,owner,uuid.uuid4(),command,approval['approvalRevision'],production,1,
             'video_generation' if video else 'frame_generation','e2',{'worker_origin':'isolated'}]
    return db,request


def dispatch(db,request):
    return run(db,"select public.morpheuswire_dispatch_production_stage(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)",
               *request[:9],json.dumps(request[9]))[0]


def test_real_admission_receipt_replay_and_withdrawn_replay():
    db,req=fixture()
    result=dispatch(db,req)
    assert result['approval_authority']['command_id']==str(req[3])
    assert result['currentJob']['payload']['ms_director']['run_id']==str(req[5])
    replay=dispatch(db,req)
    assert replay['replayed'] and replay['jobId']==result['jobId']
    assert run(db,"select count(*) from public.morpheuswire_native_dispatch_commands where project_id=%s",req[0])[0]==1
    run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','script',%s,'{}')",
        req[0],req[1],uuid.uuid4(),req[4])
    replay=dispatch(db,req)
    assert replay['replayed'] and not replay['dispatchCurrent']
    assert replay['currentJob']['cancel_requested'] and replay['currentJob']['status']=='error'
    db.close()


def test_mismatched_command_reuse_rejected_without_requeue():
    db,req=fixture()
    original=dispatch(db,req)
    req[9]['worker_origin']='other'
    with pytest.raises(Exception,match='native_dispatch_command_identity_conflict'):
        dispatch(db,req)
    assert run(db,"select payload->>'worker_origin' from public.morpheuswire_pipeline_jobs where id=%s",original['jobId'])[0]=='isolated'
    db.close()


@pytest.mark.parametrize('defect,expected',[
    ('owner','approval_owner_or_project_mismatch'),('revision','approval_authority_stale'),
    ('command','approval_authority_stale'),('source','approval_source_drift'),
    ('review','approval_asset_drift'),('run','native_dispatch_context_stale'),
    ('payload','native_dispatch_payload_authority_conflict'),('budget','native_dispatch_context_stale'),
    ('authored','native_dispatch_publication_stale')])
def test_rejected_dispatch_does_not_consume_outbox(defect,expected):
    db,req=fixture()
    if defect=='owner': req[1]=uuid.uuid4()
    if defect=='revision': req[4]-=1
    if defect=='command': req[3]=uuid.uuid4()
    if defect=='run': req[6]+=1
    if defect=='payload': req[9]['approval_authority']={'revision':100}
    if defect=='authored':
        req[8]='forged-current-context'
        admin=connect()
        run(admin,"update public.morpheuswire_production_runs set context=jsonb_set(context,'{authoring_revision}',%s::jsonb) where run_id=%s",json.dumps(req[8]),req[5])
        admin.close()
    if defect=='budget':
        admin=connect()
        run(admin,"update public.morpheuswire_production_budgets set revision_stamp=%s::jsonb where id=%s",json.dumps({'budget_revision':2}),req[5])
        admin.close()
    if defect in ('source','review'):
        admin=connect()
        run(admin,"update public.morpheuswire_project_assets set checksum_sha256=%s where project_id=%s and asset_kind=%s",
            'f'*64,req[0],'source_file' if defect=='source' else 'graph')
        admin.close()
    with pytest.raises(Exception,match=expected): dispatch(db,req)
    assert run(db,"select count(*) from public.morpheuswire_pipeline_jobs where project_id=%s and job_key='frame_generation'",req[0])[0]==0
    assert run(db,"select state from public.morpheuswire_checkpoint_dispatch_outbox where project_id=%s and job_key='frame_generation'",req[0])[0]=='pending'
    db.close()


@pytest.mark.parametrize('first',['dispatch','withdrawal'])
def test_dispatch_withdrawal_both_lock_orders(first):
    db,req=fixture()
    other=connect(); run(other,'set role service_role')
    db.autocommit=False
    run(db,"select pg_advisory_xact_lock(hashtextextended(%s,0))",req[0])
    if first=='dispatch': dispatch(db,req)
    else: run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','script',%s,'{}')",req[0],req[1],uuid.uuid4(),req[4])
    if first=='dispatch':
        started,done=threading.Event(),threading.Event()
        errors=[]
        def withdraw():
            started.set()
            try:
                run(other,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','script',%s,'{}')",req[0],req[1],uuid.uuid4(),req[4])
            except Exception as exc: errors.append(exc)
            finally: done.set()
        thread=threading.Thread(target=withdraw)
        thread.start();assert started.wait(2)
        assert not done.wait(0.1)
        db.commit()
        thread.join(5);assert not thread.is_alive() and not errors
    else:
        with pytest.raises(Exception,match='approval_authority_busy'): dispatch(other,req)
        db.commit()
        with pytest.raises(Exception,match='approval_authority_stale'): dispatch(other,req)
    assert run(other,"select count(*) from public.morpheuswire_pipeline_jobs where project_id=%s and job_key='frame_generation' and status in ('queued','running') and not cancel_requested",req[0])[0]==0
    db.close(); other.close()


def test_native_video_requires_current_complete_selected_frames():
    db,req=fixture(video=True)
    with pytest.raises(Exception,match='native_dispatch_frame_selection_incomplete'): dispatch(db,req)
    admin=connect()
    media,moment=uuid.uuid4(),uuid.uuid4()
    run(admin,"insert into public.morpheuswire_production_director_finish values(%s)",req[5])
    run(admin,"insert into public.morpheuswire_production_director_moments values(%s,%s,%s)",moment,req[5],media)
    with pytest.raises(Exception,match='native_dispatch_frame_selection_incomplete'): dispatch(db,req)
    run(admin,"insert into public.morpheuswire_production_generated_media values(%s,%s,'frame')",media,req[5])
    result=dispatch(db,req)
    assert result['currentJob']['job_key']=='video_generation'
    admin.close(); db.close()


def test_native_preparation_consumes_explicit_script_outbox_even_before_ready():
    db,req=fixture()
    req[7]='production_prepare'
    admin=connect()
    run(admin,"update public.morpheuswire_production_runs set status='pending_preparation',context=jsonb_set(context,'{prerequisites}','[\"refs\"]') where run_id=%s",req[5])
    result=dispatch(db,req)
    assert result['currentJob']['target_phase']==4
    assert result['currentJob']['payload']['ms_director']['operation']=='prepare'
    assert run(db,"select state from public.morpheuswire_checkpoint_dispatch_outbox where project_id=%s and job_key='production_prepare'",req[0])[0]=='admitted'
    assert run(db,"select state from public.morpheuswire_checkpoint_dispatch_outbox where project_id=%s and job_key='frame_generation'",req[0])[0]=='pending'
    admin.close();db.close()


def expected_run(req):
    return {'runId':str(req[5]),'version':1,'revisionStamp':{}}


def invalidate(db,req,expected=None):
    return run(db,"select public.morpheuswire_invalidate_human_edit_run(%s,%s,%s::jsonb)",
        req[0],req[1],json.dumps(expected_run(req) if expected is None else expected))[0]


def test_human_native_close_uses_real_rpc_revokes_future_grants_preserves_paid_facts():
    db,req=fixture()
    run(db,'reset role')
    grant,media=uuid.uuid4(),uuid.uuid4()
    run(db,"insert into public.morpheuswire_media_execution_authorizations(id,project_id,actor_id,metadata,status) values(%s,%s,%s,%s::jsonb,'authorized')",
        grant,req[0],req[1],json.dumps({'mode':'ms.director','production_run_id':str(req[5])}))
    run(db,"insert into public.morpheuswire_production_generated_media values(%s,%s,'frame')",media,req[5])
    run(db,"insert into public.morpheuswire_production_frame_slots values(%s,'frame-one',1,%s,%s)",req[5],media,media)
    assert run(db,"select public.morpheuswire_production_output_snapshot(%s,%s)",req[0],req[1])[0]['frames'][0]['generated_media_id']==str(media)
    result=invalidate(db,req)
    assert result['status']=='closed' and result['historicalSelectionsRetained']
    assert run(db,"select state from public.morpheuswire_production_budgets where id=%s",req[5])[0]=='paused'
    assert run(db,"select status from public.morpheuswire_media_execution_authorizations where id=%s",grant)[0]=='revoked'
    assert run(db,"select count(*) from public.morpheuswire_production_generated_media where id=%s",media)[0]==1
    assert run(db,"select generated_media_id from public.morpheuswire_production_frame_slots where run_id=%s",req[5])[0]==media
    assert run(db,"select public.morpheuswire_production_output_snapshot(%s,%s)",req[0],req[1])[0] is None
    assert run(db,"select count(*) from public.morpheuswire_production_runs where project_id=%s and status<>'closed'",req[0])[0]==0
    with pytest.raises(Exception,match='human_edit_native_run_stale'): invalidate(db,req)
    assert run(db,"select public.morpheuswire_invalidate_human_edit_run(%s,%s,'null')",req[0],req[1])[0]['status']=='no_active_run'
    db.close()


@pytest.mark.parametrize('blocked',['active','paid'])
def test_human_native_close_requires_reconciliation_preserves_open_context(blocked):
    db,req=fixture()
    if blocked=='active': dispatch(db,req)
    run(db,'reset role')
    if blocked=='paid':
        run(db,"insert into public.morpheuswire_production_attempts(id,run_id,status) values(%s,%s,'reserved')",uuid.uuid4(),req[5])
    result=invalidate(db,req)
    assert result['status']=='reconciliation_required'
    assert result['reason']=='production_close_active_work' if blocked=='active' else result['reason']=='production_close_unsettled_usage'
    assert run(db,"select status,version from public.morpheuswire_production_runs where run_id=%s",req[5])==['ready',1]
    db.close()


@pytest.mark.parametrize('changed',[{'version':2},{'runId':str(uuid.uuid4())},{'revisionStamp':{'other':1}}])
def test_human_native_close_exact_authority_and_private_helper(changed):
    db,req=fixture()
    assert run(db,"select has_function_privilege('service_role','public.morpheuswire_invalidate_human_edit_run(text,uuid,jsonb)','EXECUTE')")[0] is False
    run(db,'reset role')
    with pytest.raises(Exception,match='human_edit_native_run_stale'): invalidate(db,req,expected_run(req)|changed)
    assert run(db,"select status from public.morpheuswire_production_runs where run_id=%s",req[5])[0]=='ready'
    db.close()


def test_no_active_assertion_serializes_new_native_context_activation():
    db,req=fixture();run(db,'reset role')
    invalidate(db,req)
    other=connect()
    new_run=uuid.uuid4()
    create_sql="""insert into public.morpheuswire_production_runs(run_id,project_id,owner_user_id,
      context,context_reference,version,status) select %s,project_id,owner_user_id,context,context_reference,1,'ready'
      from public.morpheuswire_production_runs where run_id=%s"""
    with pytest.raises(Exception,match='native_run_closed_immutable'):
        run(other,"update public.morpheuswire_production_runs set status='ready' where run_id=%s",req[5])
    db.autocommit=False
    assert run(db,"select public.morpheuswire_invalidate_human_edit_run(%s,%s,'null')",req[0],req[1])[0]['status']=='no_active_run'
    with pytest.raises(Exception,match='approval_authority_busy'):
        run(other,create_sql,new_run,req[5])
    db.commit()
    run(other,create_sql,new_run,req[5])
    with pytest.raises(Exception,match='human_edit_native_run_stale'):
        run(db,"select public.morpheuswire_invalidate_human_edit_run(%s,%s,'null')",req[0],req[1])
    db.rollback();db.close();other.close()


def test_corrupt_multiple_active_native_runs_fail_closed():
    db,req=fixture();run(db,'reset role')
    # The real schema has an active-project unique index. This minimal fixture
    # models legacy corruption to exercise the helper's explicit ambiguity guard.
    run(db,"""insert into public.morpheuswire_production_runs(run_id,project_id,owner_user_id,
      context,context_reference,version,status) select %s,project_id,owner_user_id,context,context_reference,1,'ready'
      from public.morpheuswire_production_runs where run_id=%s""",uuid.uuid4(),req[5])
    with pytest.raises(Exception,match='human_edit_native_run_ambiguous'): invalidate(db,req)
    assert run(db,"select count(*) from public.morpheuswire_production_runs where project_id=%s and status='ready'",req[0])[0]==2
    db.close()


def test_generic_native_queue_writer_and_spoofed_guc_are_rejected():
    db,req=fixture()
    authority=run(db,"select result->'admission' from public.morpheuswire_checkpoint_commands where project_id=%s and command_id=%s",req[0],req[3])[0]
    payload={'approval_authority':authority,'native_dispatch_command_id':str(req[2]),
             'ms_director':{'mode':'ms.director','run_id':str(req[5]),'operation':'frames'}}
    run(db,"select set_config('morpheuswire.native_dispatch_writer',%s,false)",str(req[2]))
    with pytest.raises(Exception,match='native_dispatch_atomic_admission_required'):
        run(db,"""insert into public.morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,target_phase,status,payload)
          values(%s,%s,%s,'frame_generation',5,'queued',%s::jsonb)""",uuid.uuid4(),req[0],req[1],json.dumps(payload))
    assert run(db,"select state from public.morpheuswire_checkpoint_dispatch_outbox where project_id=%s and job_key='frame_generation'",req[0])[0]=='pending'
    db.close()


def test_native_active_binding_core_immutable_but_claim_extensions_and_prepared_context_allowed():
    db,req=fixture()
    result=dispatch(db,req)
    payload=result['currentJob']['payload']
    forged=json.loads(json.dumps(payload));forged['ms_director']['run_id']=str(uuid.uuid4())
    with pytest.raises(Exception,match='native_dispatch_job_binding_immutable'):
        run(db,"update public.morpheuswire_pipeline_jobs set payload=%s::jsonb where id=%s",json.dumps(forged),result['jobId'])
    forged=json.loads(json.dumps(payload));forged['native_dispatch_command_id']=str(uuid.uuid4())
    with pytest.raises(Exception,match='native_dispatch_job_binding_immutable'):
        run(db,"update public.morpheuswire_pipeline_jobs set payload=%s::jsonb where id=%s",json.dumps(forged),result['jobId'])
    payload['ms_director']['job_id']=result['jobId']
    payload['ms_director']['usage_job_id']=str(uuid.uuid4())
    run(db,"update public.morpheuswire_pipeline_jobs set payload=%s::jsonb where id=%s",json.dumps(payload),result['jobId'])
    admin=connect();run(admin,"update public.morpheuswire_production_runs set version=2,context_reference='{\"prepared\":true}' where run_id=%s",req[5])
    payload['ms_director'].update(context_version=2,context_reference={'prepared':True})
    run(db,"update public.morpheuswire_pipeline_jobs set payload=%s::jsonb where id=%s",json.dumps(payload),result['jobId'])
    payload['ms_director']['context_version']=3
    with pytest.raises(Exception,match='native_dispatch_context_stale'):
        run(db,"update public.morpheuswire_pipeline_jobs set payload=%s::jsonb where id=%s",json.dumps(payload),result['jobId'])
    admin.close();db.close()


def test_dispatch_and_checkpoint_journal_reject_cross_action_uuid_reuse_both_directions():
    db,req=fixture()
    dispatch_id=req[2];req[2]=req[3]
    with pytest.raises(Exception,match='native_dispatch_command_identity_conflict'):dispatch(db,req)
    req[2]=dispatch_id
    result=dispatch(db,req)
    with pytest.raises(Exception,match='native_dispatch_command_identity_conflict'):
        run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','script',%s,'{}')",req[0],req[1],dispatch_id,req[4])
    assert run(db,"select status,cancel_requested from public.morpheuswire_pipeline_jobs where id=%s",result['jobId'])==['queued',False]
    db.close()


def test_native_claim_wrong_fence_rejected_and_valid_claim_extensions_recovery_allowed():
    db,req=fixture();result=dispatch(db,req)
    with pytest.raises(Exception,match='native_dispatch_stale_fence'):
        run(db,"update public.morpheuswire_pipeline_jobs set status='running' where id=%s",result['jobId'])
    admin=connect();token=uuid.uuid4()
    run(admin,"""update public.morpheuswire_project_execution_fences set status='held',owner_job_id=%s,
      owner_job_key='frame_generation',owner_worker_name='worker',lease_token=%s,fence_version=9,
      expires_at=clock_timestamp()+interval '10 minutes' where project_id=%s""",result['jobId'],token,req[0])
    run(db,"""update public.morpheuswire_pipeline_jobs set status='running',project_fence_token=%s,
      project_fence_version=9,worker_name='worker',claimed_by='worker' where id=%s""",token,result['jobId'])
    assert run(db,"select status from public.morpheuswire_pipeline_jobs where id=%s",result['jobId'])[0]=='running'
    assert run(db,"select public.transition_morpheuswire_pipeline_job(%s,'frame_generation','worker',%s,9,'queued',0,'recover')",req[0],token)[0]
    assert run(db,"select status from public.morpheuswire_pipeline_jobs where id=%s",result['jobId'])[0]=='queued'
    admin.close();db.close()


def test_missing_native_receipt_cannot_be_reclaimed_as_new_work():
    db,req=fixture();result=dispatch(db,req)
    admin=connect()
    # Privileged fixture deletion models a legacy or corrupt in-flight native
    # job whose original durable receipt does not exist. No automatic bypass.
    run(admin,"delete from public.morpheuswire_native_dispatch_commands where project_id=%s",req[0])
    with pytest.raises(Exception,match='native_dispatch_receipt_required'):
        run(db,"update public.morpheuswire_pipeline_jobs set status='running' where id=%s",result['jobId'])
    admin.close();db.close()


def test_old_dispatch_replay_after_new_approval_reuses_job_is_not_current():
    db,req=fixture();original=list(req);first=dispatch(db,req)
    run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','script',%s,'{}')",req[0],req[1],uuid.uuid4(),req[4])
    evidence=run(db,"select public.morpheuswire_checkpoint_review(%s,%s)",req[0],req[1])[0]['gates']['script']['evidence']
    approval_id=uuid.uuid4()
    approved=run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','script',%s,%s::jsonb)",
        req[0],req[1],approval_id,req[4]+1,json.dumps(evidence))[0]
    req[2],req[3],req[4]=uuid.uuid4(),approval_id,approved['approvalRevision']
    second=dispatch(db,req)
    assert first['jobId']==second['jobId']
    replay=dispatch(db,original)
    assert replay['replayed'] and not replay['dispatchCurrent']
    assert replay['currentJob']['payload']['native_dispatch_command_id']==str(req[2])
    db.close()


def test_unregistered_producer_proof_cannot_dispatch_even_with_existing_approval():
    db,req=fixture()
    db.autocommit=False
    run(db,'reset role')
    run(db,"delete from public.morpheuswire_checkpoint_publication_policy where gate='script'")
    run(db,'set role service_role')
    with pytest.raises(Exception,match='native_dispatch_publication_unregistered'): dispatch(db,req)
    db.rollback();db.close()


def test_native_running_withdrawal_allows_stop_but_blocks_new_paid_submission():
    db,req=fixture();result=dispatch(db,req)
    admin=connect();token=uuid.uuid4();attempt=uuid.uuid4()
    run(admin,"""update public.morpheuswire_project_execution_fences set status='held',owner_job_id=%s,
      owner_job_key='frame_generation',owner_worker_name='worker',lease_token=%s,fence_version=9,
      expires_at=clock_timestamp()+interval '10 minutes' where project_id=%s""",result['jobId'],token,req[0])
    run(db,"""update public.morpheuswire_pipeline_jobs set status='running',project_fence_token=%s,
      project_fence_version=9,worker_name='worker',claimed_by='worker' where id=%s""",token,result['jobId'])
    run(admin,"insert into public.morpheuswire_production_attempts(id,run_id,job_id,status) values(%s,%s,%s,'reserved')",attempt,req[5],result['jobId'])
    run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'revoke','script',%s,'{}')",req[0],req[1],uuid.uuid4(),req[4])
    assert run(db,"select status,cancel_requested from public.morpheuswire_pipeline_jobs where id=%s",result['jobId'])==['running',True]
    with pytest.raises(Exception,match='approval_paid_job_inactive'):
        run(db,"update public.morpheuswire_production_attempts set status='submitting' where id=%s",attempt)
    assert run(db,"select status from public.morpheuswire_production_attempts where id=%s",attempt)[0]=='reserved'
    admin.close();db.close()
