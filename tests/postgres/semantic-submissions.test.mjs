import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
let db;
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,status text,cancel_requested boolean,payload jsonb,job_key text);
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,logical_path text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb,updated_at timestamptz default now());
    create table morpheuswire_workflow_anomalies(id text primary key,project_id text,severity text,code text,title text,message text,evidence jsonb,resolved_at timestamptz);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.exec(await readFile(new URL('../../supabase/migrations/20260912215025_ms_semantic_submissions.sql',import.meta.url),'utf8'));
  await db.exec(await readFile(new URL('../../supabase/migrations/20260927100011_ms_semantic_submission_replay_envelope.sql',import.meta.url),'utf8'));
  await db.exec('set role service_role');
});
after(async()=>db.close());

async function fixture(){
  const project=randomUUID(),owner=randomUUID(),job=randomUUID(),fence=randomUUID(),id=randomUUID();
  await db.query('insert into auth.users values ($1)',[owner]);
  await db.query('insert into user_projects values ($1,$2)',[project,owner]);
  await db.query("insert into morpheuswire_pipeline_jobs values ($1,$2,$3,'running',false,'{}','outline')",[job,project,owner]);
  await db.query("insert into morpheuswire_project_execution_fences values ($1,'held',$2,1,$3,now()+interval '1 hour')",[project,fence,job]);
  async function asset(role,path,checksum='b'.repeat(64),mime='application/json'){
    const assetId=randomUUID(),key=project+'/'+assetId;
    await db.query('insert into morpheuswire_project_assets(id,project_id,logical_path,asset_kind,checksum_sha256,byte_size,storage_bucket,storage_object_path,content_type,metadata) values ($1,$2,$3,$4,$5,10,$6,$7,$8,$9)',
      [assetId,project,path,role==='old'?'project_file':'ms_artifact',checksum,'assets',key,mime,{role,namespace:'semantic-submissions'}]);
    return {id:assetId,checksum_sha256:checksum,storage_bucket:'assets',storage_object_path:key,
      reference:{artifact_id:assetId,sha256:checksum,media_type:mime,durable_uri:'supabase://assets/'+key}};
  }
  const old=await asset('old','story_atom/sandbox/store.db','a'.repeat(64));
  const request=await asset('manifest','ms/request');
  const checkpoint=await asset('checkpoint','ms/checkpoint','b'.repeat(64),'application/vnd.sqlite3');
  const data={identity:{project:'sandbox',attempt_id:id,sequence:1,receipt_hash:'receipt',source_revision:'source'},
    request_reference:request.reference,checkpoint_reference:checkpoint.reference,
    request_fingerprint:'c'.repeat(64),capability:{retrieval:'single_use',retention_seconds:86400},
    provider:'xai',model:'model',conversation_id:project,before:old};
  const invoke=(operation='prepare',version=0,payload=data,overrides={})=>{
    const values=[project,owner,'outline',fence,1,id,operation,version,payload];
    for(const [i,value] of Object.entries(overrides)) values[Number(i)]=value;
    return db.query(`select morpheuswire_semantic_submission(${values.map((_,i)=>'$'+(i+1)).join(',')}) result`,values).then(r=>r.rows[0].result);
  };
  const pointer=()=>db.query('select checksum_sha256 from morpheuswire_project_assets where id=$1',[old.id]).then(r=>r.rows[0].checksum_sha256);
  return {project,owner,job,fence,id,data,invoke,pointer,asset};
}

test('prepare atomically publishes paid intent checkpoint and exact replay is read-only',async()=>{
  const f=await fixture(),s=await f.invoke();
  assert.equal(await f.pointer(),'b'.repeat(64));
  assert.deepEqual(await f.invoke(),s);
  const changed=structuredClone(f.data);changed.identity.source_revision='different';
  await assert.rejects(f.invoke('prepare',0,changed),/identity_conflict/);
  assert.equal((await db.query('select count(*) n from morpheuswire_semantic_submission_events where submission_id=$1',[f.id])).rows[0].n,1);
});

test('checkpoint mismatch, wrong owner, missing cloud artifact, stale fence and Stop all refuse prepare',async()=>{
  for(const kind of ['pointer','owner','artifact','fence','stop']){
    const f=await fixture(),data=structuredClone(f.data),overrides={};
    if(kind==='pointer') data.before.checksum_sha256='d'.repeat(64);
    if(kind==='owner') overrides[1]=randomUUID();
    if(kind==='artifact') data.checkpoint_reference.sha256='d'.repeat(64);
    if(kind==='fence') overrides[4]=2;
    if(kind==='stop') await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[f.job]);
    await assert.rejects(f.invoke('prepare',0,data,overrides),/semantic_submission_/);
    assert.equal(await f.pointer(),'a'.repeat(64));
    assert.equal((await db.query('select count(*) n from morpheuswire_semantic_submissions where id=$1',[f.id])).rows[0].n,0);
  }
});

test('only one compare-and-set caller can claim a POST; acknowledgement cannot reset it',async()=>{
  const f=await fixture();await f.invoke();
  const results=await Promise.allSettled([f.invoke('submission_started',0,{}),f.invoke('submission_started',0,{})]);
  assert.equal(results.filter(r=>r.status==='fulfilled').length,1);
  await assert.rejects(f.invoke('prepared',1,{}),/transition_forbidden/);
  await f.invoke('provider_acknowledged',1,{provider_request_id:'request-1'});
  await assert.rejects(f.invoke('submission_started',2,{}),/transition_forbidden/);
});

test('lost one-shot GET is never replayable; confirmed pending permits the next GET',async()=>{
  const f=await fixture();await f.invoke();await f.invoke('submission_started',0,{});
  await f.invoke('provider_acknowledged',1,{provider_request_id:'request-1'});
  await f.invoke('retrieval_started',2,{});
  await assert.rejects(f.invoke('retrieval_started',3,{}),/transition_forbidden/);
  await f.invoke('provider_acknowledged',3,{pending:true});
  await f.invoke('retrieval_started',4,{});
});

test('paid response survives owner Stop but Stop cannot authorize acceptance or provider work',async()=>{
  const f=await fixture();await f.invoke();await f.invoke('submission_started',0,{});
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[f.job]);
  await f.invoke('provider_acknowledged',1,{provider_request_id:'request-1'});
  await assert.rejects(f.invoke('retrieval_started',2,{}),/job_stopped/);
  const response=await f.asset('manifest','ms/response','e'.repeat(64),'application/octet-stream');
  const s=await f.invoke('response_received',2,{response_reference:response.reference,provider_response_id:'response-1'});
  assert.deepEqual(s.response_reference,response.reference);
  await assert.rejects(f.invoke('validated',3,{}),/job_stopped/);
});

test('semantic validation envelope reference is write-once and does not advance submission lifecycle',async()=>{
  const f=await fixture();await f.invoke();await f.invoke('submission_started',0,{});
  await f.invoke('provider_acknowledged',1,{provider_request_id:'request-1'});
  const response=await f.asset('manifest','ms/response','e'.repeat(64),'application/octet-stream');
  const before=await f.invoke('response_received',2,{response_reference:response.reference,provider_response_id:'response-1'});
  const envelope=await f.asset('semantic-validation-envelope','ms/semantic-validation-envelope','f'.repeat(64));
  const record=(reference=envelope.reference)=>db.query(`select morpheuswire_record_semantic_validation_envelope($1,$2,$3,$4,1,$5,$6) result`,
    [f.project,f.owner,'outline',f.fence,f.id,reference]).then(r=>r.rows[0].result);
  const saved=await record();
  assert.deepEqual(saved.semantic_validation_envelope_reference,envelope.reference);
  assert.equal(saved.state,before.state);assert.equal(saved.version,before.version);
  assert.deepEqual(await record(),saved);
  const other=await f.asset('semantic-validation-envelope','ms/another-envelope','d'.repeat(64));
  await assert.rejects(record(other.reference),/semantic_validation_envelope_immutable/);
  await db.exec('reset role');
  await assert.rejects(db.query('update morpheuswire_semantic_submissions set semantic_validation_envelope_reference=null where id=$1',[f.id]),
    /semantic_validation_envelope_immutable/);
  await db.exec('set role service_role');
  assert.equal((await db.query('select count(*) n from morpheuswire_semantic_submission_events where submission_id=$1',[f.id])).rows[0].n,4);
});

test('semantic validation observations append exact results, exceptions and envelope write failures',async()=>{
  const f=await fixture();await f.invoke();await f.invoke('submission_started',0,{});
  await f.invoke('provider_acknowledged',1,{provider_request_id:'request-1'});
  const response=await f.asset('manifest','ms/response','e'.repeat(64),'application/octet-stream');
  await f.invoke('response_received',2,{response_reference:response.reference,provider_response_id:'response-1'});
  const record=(type,evidence)=>db.query(`select morpheuswire_record_semantic_validation_evidence(
    $1,$2,$3,$4,1,$5,$6,$7,$8) result`,
    [f.project,f.owner,'outline',f.fence,f.id,type,randomUUID(),evidence]).then(r=>r.rows[0].result);
  await record('validation_result_observed',{outcome:'incomplete',sequence:'1',receipt_hash:'receipt',blocking_problems:['shape']});
  await record('call_agent_exception_after_response',{phase:'storyatom_call_agent',exception_type:'ValueError',sequence:'1'});
  await record('envelope_write_failed',{phase:'storage_artifact_write',error_type:'OSError'});
  await assert.rejects(record('validation_result_observed',{outcome:'rejected',sequence:'1',receipt_hash:'receipt'}),
    /semantic_validation_result_evidence_invalid/);
  await db.exec('reset role');
  const rows=(await db.query('select event_type,evidence from morpheuswire_semantic_validation_evidence where submission_id=$1 order by created_at',[f.id])).rows;
  assert.deepEqual(rows.map(row=>row.event_type),[
    'validation_result_observed','call_agent_exception_after_response','envelope_write_failed']);
  await assert.rejects(db.query('delete from morpheuswire_semantic_validation_evidence where submission_id=$1',[f.id]),
    /semantic_validation_evidence_immutable/);
  await db.exec('set role service_role');
});

test('public callers cannot read or mutate submission evidence',async()=>{
  const f=await fixture();await f.invoke();
  await db.exec('reset role; set role anon');
  try{
    await assert.rejects(db.query('select * from morpheuswire_semantic_submissions'),/permission denied/);
    await assert.rejects(f.invoke(),/permission denied/);
  } finally {await db.exec('reset role; set role service_role');}
});

test('terminal parent and unresolved attempt raises one durable warning; started is not live',async()=>{
  const f=await fixture();await f.invoke();await f.invoke('submission_started',0,{});
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[f.job]);
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[f.job]);
  const rows=(await db.query('select * from morpheuswire_workflow_anomalies where project_id=$1',[f.project])).rows;
  assert.equal(rows.length,1);
  assert.equal(rows[0].evidence.job_status,'error');
  assert.equal(rows[0].evidence.cost_status,'unknown');
  assert.equal(rows[0].evidence.submissions[0].state,'submission_started');
  assert.equal(rows[0].evidence.retry_permitted,false);
});

test('legacy terminal outcome without a provider receipt is also warned',async()=>{
  const f=await fixture();
  await db.query("update morpheuswire_pipeline_jobs set status='error',payload=$2 where id=$1",
    [f.job,{failure_cause:'storyatom_outcome_unknown'}]);
  const rows=(await db.query('select * from morpheuswire_workflow_anomalies where project_id=$1',[f.project])).rows;
  assert.equal(rows.length,1);assert.equal(rows[0].evidence.legacy_identity_missing,true);
});
