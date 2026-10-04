"""Actual SQL authority tests, isolated to mw-human-8bbf localhost:59432."""
import importlib.util
import json
import os
from pathlib import Path
import uuid
import copy
import threading

import pg8000.dbapi
import pytest

pytestmark = pytest.mark.skipif(os.getenv("MW_HUMAN_ISOLATED") != "1", reason="isolated PG17 required")
spec = importlib.util.spec_from_file_location("approval_fixture", Path(__file__).with_name("test_approval_authority_sql.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
run = base.run


def connect():
    db = pg8000.dbapi.connect(host="127.0.0.1", port=59432, user="postgres", password="postgres", database="postgres")
    db.autocommit = True
    run(db, "select set_config('morpheuswire.atomic_pointer_writer','on',false)")
    return db


base.connect = connect


def fixture(approve=False):
    project, owner, source, review, job, token = base.fixture()
    proof, evidence, command, approval = base.publish_and_approve(project, owner, review, job, token, approve=approve)
    db = connect()
    context = run(db, "select public.morpheuswire_approval_source_context(%s)", project)[0]
    staged = dict(logicalPath=review["logicalPath"],bucket="assets",
        objectPath=f"{project}/.objects/human/"+"c"*64+".json",sha256="c"*64,byteSize=110,
        assetKind="graph",fileName="project_graph.json",contentType="application/json")
    run(db, "insert into storage.objects(bucket_id,name,metadata) values(%s,%s,%s::jsonb)",staged["bucket"],staged["objectPath"],json.dumps({"size":110}))
    run(db, "set role service_role")
    run(db, "select set_config('morpheuswire.atomic_pointer_writer','off',false)")
    run(db,"select public.morpheuswire_record_verified_staged_asset(%s,%s,%s,%s,%s,%s)",project,owner,staged["bucket"],staged["objectPath"],staged["sha256"],staged["byteSize"])
    request = [project, owner, uuid.uuid4(), 1 if approve else 0,
        dict(publicationId=proof["publicationId"],inputRevision="input-a",outputRevision="output-b",reviewAssets=[review],
            affectedPublications=[dict(publicationId=proof["publicationId"],gate="skeleton",inputRevision="input-a",outputRevision="output-b",reviewAssets=[review])]),
        [source],context,[dict(logicalPath=review["logicalPath"],prior=review,next=staged)]]
    return db, copy.deepcopy(request), evidence, approval


def publish(db, request):
    return run(db, "select public.morpheuswire_publish_human_edit(%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb)",
        *request[:4], *(json.dumps(v) for v in request[4:]))[0]


def pointer(db, project):
    return run(db,"select storage_object_path,checksum_sha256 from public.morpheuswire_project_assets where project_id=%s and asset_kind='graph'",project)


def test_exact_retry_and_mismatched_reuse():
    db, req, _, _ = fixture(True)
    result = publish(db, req)
    assert result["approvalRevision"] == 2
    before = pointer(db,req[0])
    assert publish(db,req) == {**result,"replayed":True}
    req[7][0]["next"]["byteSize"] += 1
    with pytest.raises(Exception,match="human_edit_command_identity_conflict"):
        publish(db,req)
    assert pointer(db,req[0]) == before
    assert run(db,"select count(*) from public.morpheuswire_checkpoint_bindings where project_id=%s",req[0])[0] == 0
    assert run(db,"select state from public.morpheuswire_checkpoint_dispatch_outbox where project_id=%s",req[0])[0] == 'withdrawn'
    db.close()


@pytest.mark.parametrize("defect,expected",[("owner","approval_owner_or_project_mismatch"),
    ("revision","approval_revision_conflict"),("prior","human_edit_prior_pointer_stale"),
    ("publication","human_edit_publication_stale"),("source","approval_source_drift"),
    ("staged","human_edit_staged_object_missing"),("unregistered","human_edit_path_unregistered")])
def test_reject_invalid_authority_without_pointer_change(defect,expected):
    db,req,_,_ = fixture()
    before = pointer(db,req[0])
    if defect == "owner": req[1] = uuid.uuid4()
    if defect == "revision": req[3] = 1
    if defect == "prior": req[7][0]["prior"]={**req[7][0]["prior"],"sha256":"f"*64}
    if defect == "publication": req[4]["publicationId"] = str(uuid.uuid4())
    if defect == "source": req[5][0]["sha256"]="f"*64
    if defect == "staged":
        req[7][0]["next"]["sha256"]="f"*64
        req[7][0]["next"]["objectPath"]=req[0]+"/.objects/human/"+"f"*64+".json"
    if defect == "unregistered":
        req[7] = [dict(logicalPath="unregistered.json",prior=None,next={**req[7][0]["next"],"logicalPath":"unregistered.json"})]
    with pytest.raises(Exception,match=expected): publish(db,req)
    assert pointer(db,req[0])==before
    assert run(db,"select approval_revision from public.user_projects where id=%s",req[0])[0] == 0
    db.close()


def test_direct_writer_and_marker_spoof_rejected():
    db,req,_,_=fixture()
    run(db,"select set_config('morpheuswire.atomic_pointer_writer','on',false)")
    with pytest.raises(Exception,match="human_edit_atomic_publication_required"):
        run(db,"update public.morpheuswire_project_assets set checksum_sha256=%s where project_id=%s and asset_kind='graph'","f"*64,req[0])
    with pytest.raises(Exception,match="permission denied"):
        run(db,"insert into public.morpheuswire_human_edit_policy values('^x$','graph','assets','skeleton')")
    db.close()


def test_edit_wins_stale_approve_and_invalidated_byte_identical_proof():
    db,req,evidence,_=fixture()
    # Keep the same bytes to prove invalidation is not inferred from file drift.
    req[7][0]["next"].update(sha256=req[7][0]["prior"]["sha256"],byteSize=req[7][0]["prior"]["byteSize"])
    req[7][0]["next"]["objectPath"]=req[0]+"/.objects/human/"+"b"*64+".json"
    stage=connect()
    run(stage,"insert into storage.objects(bucket_id,name,metadata) values(%s,%s,%s::jsonb)",'assets',req[7][0]["next"]["objectPath"],json.dumps({"size":100}))
    run(stage,"set role service_role")
    run(stage,"select public.morpheuswire_record_verified_staged_asset(%s,%s,%s,%s,%s,%s)",req[0],req[1],'assets',req[7][0]["next"]["objectPath"],"b"*64,100)
    stage.close()
    publish(db,req)
    with pytest.raises(Exception,match="approval_revision_conflict"):
        run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','skeleton',0,%s::jsonb)",req[0],req[1],uuid.uuid4(),json.dumps(evidence))
    # Restore exact original pointers with privileged fixture tooling. Old proof remains invalid.
    admin=connect()
    run(admin,"update public.morpheuswire_project_assets set storage_object_path=%s,checksum_sha256=%s,byte_size=%s where id=%s",
        evidence["review_assets"][0]["objectPath"],"b"*64,100,evidence["review_assets"][0]["assetId"])
    admin.close()
    with pytest.raises(Exception,match="human_edit_publication_invalidated"):
        run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','skeleton',1,%s::jsonb)",req[0],req[1],uuid.uuid4(),json.dumps(evidence))
    db.close()


@pytest.mark.parametrize("first",["edit","approve"])
def test_simultaneous_edit_approve_both_lock_orders(first):
    db,req,evidence,_=fixture()
    other=connect(); run(other,"set role service_role")
    db.autocommit=False
    run(db,"select pg_advisory_xact_lock(hashtextextended(%s,0))",req[0])
    if first=="edit": publish(db,req)
    else: run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','skeleton',0,%s::jsonb)",req[0],req[1],uuid.uuid4(),json.dumps(evidence))
    outcomes=[]; entered=threading.Event()
    def competing_approve():
        entered.set()
        try: run(other,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','skeleton',0,%s::jsonb)",req[0],req[1],uuid.uuid4(),json.dumps(evidence))
        except Exception as exc: outcomes.append(str(exc))
    if first=="edit":
        thread=threading.Thread(target=competing_approve); thread.start(); assert entered.wait(5)
    else:
        with pytest.raises(Exception,match="approval_authority_busy"): publish(other,req)
    db.commit()
    if first=="edit":
        thread.join(5); assert not thread.is_alive() and "approval_revision_conflict" in outcomes[0]
    with pytest.raises(Exception,match="approval_revision_conflict"):
        if first=="edit": run(other,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','skeleton',0,%s::jsonb)",req[0],req[1],uuid.uuid4(),json.dumps(evidence))
        else: publish(other,req)
    db.close(); other.close()


def test_staged_objects_cannot_be_overwritten_or_deleted_after_publication():
    db,req,_,_=fixture()
    publish(db,req)
    admin=connect()
    with pytest.raises(Exception,match="human_edit_staged_object_immutable"):
        run(admin,"update storage.objects set metadata=%s::jsonb where name=%s",json.dumps({"size":110}),req[7][0]['next']['objectPath'])
    with pytest.raises(Exception,match="human_edit_staged_object_immutable"):
        run(admin,"delete from storage.objects where name=%s",req[7][0]['next']['objectPath'])
    admin.close(); db.close()


def test_unrelated_pointer_write_remains_available():
    db,req,_,_=fixture()
    asset_id=uuid.uuid4()
    run(db,"""insert into public.morpheuswire_project_assets(id,project_id,logical_path,asset_kind,storage_bucket,storage_object_path,byte_size)
      values(%s,%s,'logs/debug.txt','log_artifact','assets','logs/debug.txt',2)""",asset_id,req[0])
    run(db,"update public.morpheuswire_project_assets set byte_size=3 where id=%s",asset_id)
    run(db,"delete from public.morpheuswire_project_assets where id=%s",asset_id)
    db.close()


def test_affected_proof_snapshot_must_be_exact_and_batch_rolls_back():
    db,req,_,_=fixture()
    before=pointer(db,req[0])
    req[4]['affectedPublications']=[]
    with pytest.raises(Exception,match="human_edit_affected_publication_stale"): publish(db,req)
    assert pointer(db,req[0])==before
    admin=connect()
    assert run(admin,"select count(*) from public.morpheuswire_checkpoint_publication_invalidations where project_id=%s",req[0])[0]==0
    admin.close()
    db.close()


def compiler_fixture(new_asset=False):
    project,owner,source,review,job,token=base.fixture()
    db=connect()
    if new_asset:
        run(db,"delete from public.morpheuswire_project_assets where id=%s",review['assetId'])
        asset_id=str(uuid.uuid4()); prior=None
    else: asset_id=review['assetId']; prior=review
    context=run(db,"select public.morpheuswire_approval_source_context(%s)",project)[0]
    staged=dict(logicalPath=review['logicalPath'],assetId=asset_id,bucket='assets',objectPath=f'{project}/.objects/compiler/'+"d"*64+'.json',
        sha256="d"*64,byteSize=120,assetKind='graph',fileName='project_graph.json',contentType='application/json')
    run(db,"insert into storage.objects(bucket_id,name,metadata) values(%s,%s,%s::jsonb)",'assets',staged['objectPath'],json.dumps({'size':120}))
    run(db,'set role service_role')
    run(db,"select public.morpheuswire_record_verified_staged_asset(%s,%s,%s,%s,%s,%s)",project,owner,'assets',staged['objectPath'],"d"*64,120)
    identity={k:staged[k] for k in ('logicalPath','assetId','bucket','objectPath','sha256','byteSize')}
    transition=dict(p_project_id=project,p_job_key='atom_outline',p_worker_name='worker',p_lease_token=str(token),p_fence_version=1,p_status='complete',p_progress=100)
    publication=dict(p_project_id=project,p_owner_user_id=str(owner),p_job_id=str(job),p_fence_token=str(token),p_fence_version=1,
        p_gate='skeleton',p_input_revision='input-a',p_output_revision='e2',p_artifacts=[identity],p_checker={'passed':True,'kind':'storyatom_graph','scope':'outline'})
    request=[uuid.uuid4(),transition,publication,[source],context,[dict(logicalPath=review['logicalPath'],prior=prior,next=staged)]]
    return db,request,project,owner


def compiler_publish(db,request):
    return run(db,"select public.morpheuswire_complete_checkpoint_pointer_publication(%s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb)",
        request[0],*(json.dumps(x) for x in request[1:]))[0]


@pytest.mark.parametrize('new_asset',[False,True])
def test_compiler_initial_publication_new_asset_and_exact_retry(new_asset):
    db,req,project,_=compiler_fixture(new_asset)
    proof=compiler_publish(db,req)
    assert proof['outputRevision']=='e2'
    assert compiler_publish(db,req)=={**proof,'replayed':True}
    req[2]['p_output_revision']='forged'
    with pytest.raises(Exception,match='human_edit_command_identity_conflict'): compiler_publish(db,req)
    assert pointer(db,project)[1]=="d"*64
    db.close()


def test_compiler_wrong_fence_and_forged_policy_roll_back_pointer():
    db,req,project,_=compiler_fixture()
    before=pointer(db,project)
    req[1]['p_lease_token']=str(uuid.uuid4()); req[2]['p_fence_token']=req[1]['p_lease_token']
    with pytest.raises(Exception,match='approval_publication_stale_fence'): compiler_publish(db,req)
    assert pointer(db,project)==before
    token=run(db,'select lease_token from public.morpheuswire_project_execution_fences where project_id=%s',project)[0]
    req[1]['p_lease_token']=str(token); req[2]['p_fence_token']=str(token)
    req[2]['p_checker']['kind']='forged'
    with pytest.raises(Exception,match='approval_publication_policy_mismatch'): compiler_publish(db,req)
    assert pointer(db,project)==before
    db.close()


def test_compiler_consumes_outline_and_progresses_e2_to_f2():
    db,req,project,owner=compiler_fixture()
    compiler_publish(db,req)
    evidence=run(db,"select public.morpheuswire_checkpoint_review(%s,%s)",project,owner)[0]['gates']['skeleton']['evidence']
    command=uuid.uuid4()
    approved=run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','skeleton',0,%s::jsonb)",project,owner,command,json.dumps(evidence))[0]
    job,token=uuid.uuid4(),uuid.uuid4()
    run(db,"""insert into public.morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,target_phase,status,payload,expected_authoring_revision,project_fence_token,project_fence_version)
      values(%s,%s,%s,'preproduction_build',2,'queued',%s::jsonb,'e2',%s,2)""",job,project,owner,json.dumps({'approval_authority':approved['admission']}),token)
    run(db,"""update public.morpheuswire_project_execution_fences set status='held',owner_job_id=%s,owner_job_key='preproduction_build',owner_worker_name='worker',lease_token=%s,fence_version=2,expires_at=clock_timestamp()+interval '10 minutes' where project_id=%s""",job,token,project)
    run(db,"update public.morpheuswire_pipeline_jobs set status='running',worker_name='worker',claimed_by='worker' where id=%s",job)
    staged={**req[5][0]['next'],'sha256':"e"*64,'objectPath':f'{project}/.objects/compiler/'+"e"*64+'.json'}
    admin=connect(); run(admin,"insert into storage.objects(bucket_id,name,metadata) values(%s,%s,%s::jsonb)",'assets',staged['objectPath'],json.dumps({'size':120})); admin.close()
    run(db,"select public.morpheuswire_record_verified_staged_asset(%s,%s,%s,%s,%s,%s)",project,owner,'assets',staged['objectPath'],"e"*64,120)
    identity={k:staged[k] for k in ('logicalPath','assetId','bucket','objectPath','sha256','byteSize')}
    req[0]=uuid.uuid4(); req[1].update(p_job_key='preproduction_build',p_lease_token=str(token),p_fence_version=2)
    req[2].update(p_job_id=str(job),p_fence_token=str(token),p_fence_version=2,p_gate='pre_assets',p_input_revision='e2',p_output_revision='f2',
        p_consumed_command_id=str(command),p_artifacts=[identity],p_checker={'passed':True,'kind':'reference_park','scope':'entity'})
    req[5]=[dict(logicalPath=staged['logicalPath'],prior=evidence['review_assets'][0],next=staged)]
    proof=compiler_publish(db,req)
    assert proof['outputRevision']=='f2' and compiler_publish(db,req)['replayed']
    db.close()


@pytest.mark.parametrize('outcome',['accepted','paid_pending','prior_stale'])
def test_human_pointer_and_native_projection_change_are_one_transaction(outcome):
    db,req,_,_=fixture(True)
    admin=connect(); native_run,media=uuid.uuid4(),uuid.uuid4()
    run(admin,"insert into public.morpheuswire_production_budgets(id,project_id,owner_user_id,state) values(%s,%s,%s,'authorized')",native_run,req[0],req[1])
    run(admin,"""insert into public.morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,version,status)
      values(%s,%s,%s,'{}','{}',1,'ready')""",native_run,req[0],req[1])
    run(admin,"insert into public.morpheuswire_production_generated_media values(%s,%s,'frame')",media,native_run)
    run(admin,"insert into public.morpheuswire_production_frame_slots values(%s,'frame-one',1,%s,%s)",native_run,media,media)
    req[4]['nativeRun']=dict(runId=str(native_run),version=1,revisionStamp={})
    if outcome=='paid_pending': run(admin,"insert into public.morpheuswire_production_attempts(id,run_id,status) values(%s,%s,'reserved')",uuid.uuid4(),native_run)
    if outcome=='prior_stale': req[7][0]['prior']={**req[7][0]['prior'],'sha256':"f"*64}
    before=pointer(db,req[0])
    if outcome=='accepted':
        result=publish(db,req)
        assert result['nativeRun']['status']=='closed'
        assert run(admin,"select public.morpheuswire_production_output_snapshot(%s,%s)",req[0],req[1])[0] is None
        assert pointer(db,req[0])!=before
    else:
        expected='human_edit_native_reconciliation_required' if outcome=='paid_pending' else 'human_edit_prior_pointer_stale'
        with pytest.raises(Exception,match=expected): publish(db,req)
        assert pointer(db,req[0])==before
        assert run(db,"select status from public.morpheuswire_production_runs where run_id=%s",native_run)[0]=='ready'
        assert run(admin,"select public.morpheuswire_production_output_snapshot(%s,%s)",req[0],req[1])[0] is not None
    assert run(db,"select count(*) from public.morpheuswire_production_generated_media where id=%s",media)[0]==1
    assert run(admin,"select generated_media_id from public.morpheuswire_production_frame_slots where run_id=%s",native_run)[0]==media
    admin.close(); db.close()


def test_caller_marker_cannot_mutate_canonical_approval_projection():
    db,req,_,_=fixture(True)
    run(db,"select set_config('morpheuswire.approval_command','on',false)")
    with pytest.raises(Exception,match='approval_command_required'):
        run(db,"update public.user_projects set approval_revision=approval_revision+1 where id=%s",req[0])
    assert run(db,"select approval_revision from public.user_projects where id=%s",req[0])[0]==1
    db.close()


def test_shared_command_journal_rejects_edit_approval_collision_both_directions():
    db,req,evidence,_=fixture(True)
    req[2]=run(db,"select command_id from public.morpheuswire_checkpoint_commands where project_id=%s and action='approve'",req[0])[0]
    with pytest.raises(Exception,match='human_edit_command_identity_conflict'): publish(db,req)
    req[2]=uuid.uuid4()
    publish(db,req)
    with pytest.raises(Exception,match='approval_command_identity_conflict'):
        run(db,"select public.morpheuswire_checkpoint_command(%s,%s,%s,'approve','skeleton',2,%s::jsonb)",req[0],req[1],req[2],json.dumps(evidence))
    read=run(db,"select public.morpheuswire_checkpoint_review(%s,%s)",req[0],req[1])[0]
    assert read['gates']['skeleton']['evidence'] is None
    assert read['gates']['skeleton']['reconciliationNeeded']=='human_edit_revalidation_required'
    db.close()


def test_replay_reports_changed_index_uuid_despite_identical_bytes():
    db,req,_,_=fixture()
    published=publish(db,req)
    admin=connect()
    run(admin,"update public.morpheuswire_project_assets set id=%s where project_id=%s and asset_kind='graph'",uuid.uuid4(),req[0])
    replay=publish(db,req)
    assert replay['replayed'] and not replay['pointersCurrent']
    assert replay['publishedPointers']==published['publishedPointers']
    admin.close();db.close()
