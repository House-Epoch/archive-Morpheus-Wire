// Actual additive migration, isolated PostgreSQL engine; no cloud or money changes.
import {after, before, test} from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID, createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {PGlite} from '@electric-sql/pglite';

let db;
const owner=randomUUID(),other=randomUUID(),project='test-project';
const revision={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',catalog_revision:'catalog-v1',
  board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:40000000,repair_hold_micro_usd:10000000,
  image_attempt_cap:18,video_attempt_cap:18,agent_call_cap:100,generated_video_ms_cap:240000,delivered_video_ms_cap:60000,
  per_image_attempt_cap:3,per_clip_attempt_cap:3,contract_repair_call_cap:3,semantic_replan_cap:2,upper_frames:6};
const message='Response is too large to store. You can avoid this error by setting `store` to false in your request.';
const sha=value=>createHash('sha256').update(value).digest('hex');
const canonical=value=>JSON.stringify(value);
async function rpc(args) {
  return (await db.query(`select morpheuswire_authorize_reasoning_replacement(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
}
async function asset(value,role='manifest',ownedProject=project) {
  const id=randomUUID(),text=typeof value==='string'?value:canonical(value),key=ownedProject+'/'+id;
  await db.query('insert into morpheuswire_project_assets values($1,$2,$3,$4,$5,$6,$7,$8,$9)',
    [id,ownedProject,'ms_artifact',sha(text),Buffer.byteLength(text),'assets',key,'application/json',{role}]);
  return {artifact_id:id,sha256:sha(text),media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
async function setup(family='owner') {
  await db.exec("reset role; update morpheuswire_production_runs set status='closed'; delete from morpheuswire_project_execution_fences; update morpheuswire_pipeline_jobs set status='complete';");
  const run=randomUUID(),attempt=randomUUID(),usage=randomUUID(),job=randomUUID(),provider='response-'+randomUUID(),target='target:'+family;
  const context={format:'ms.director_runtime/v1',mode:'ms.director',run_id:run,project_id:project,authoring_revision:'authoring-v1',
    revision_stamp:revision,review_policy:'human_every_frame',refs:{},prerequisites:['looks']};
  const contextRef=await asset(context);
  await db.query('select morpheuswire_create_production_run($1,$2,$3,$4,$5,$6)',[run,project,owner,plan,context,contextRef]);
  await db.query("insert into morpheuswire_usage_jobs values($1,'running',$2,$3)",[usage,project,owner]);
  await db.query("insert into morpheuswire_pipeline_jobs values($1,$2,$3,'error')",[job,project,owner]);
  const body=[{type:'response.created',response:{id:provider,status:'in_progress'}},
    {type:'response.output_text.delta',delta:'partial draft must never be accepted'},
    {type:'error',code:null,param:null,message}].map(e=>'data: '+canonical(e)+'\r\n\r\n').join('');
  const diagnostic={format:'morpheus.provider_http_failure/v1',status_code:200,body_sha256:sha(body),body_truncated:false,
    body_base64:Buffer.from(body).toString('base64'),request_digest:'d'.repeat(64),provider_request_id:provider};
  const diagnosticRef=await asset(diagnostic,'observation');
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,purpose,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status,job_id,provider_request_id,receipt,usage_job_id,diagnostic_manifests)
    values($1,$2,$3,'agent',false,'normal',$4,$5,$6,2598304,0,'submitted',$7,$8,$9,$10,$11)`,
    [attempt,run,target,'d'.repeat(64),{provider:'xai',model:'grok-test',operation:'responses'},revision,job,provider,
      {provider:'xai',model:'grok-test',operation:'responses',request_id:provider},usage,[diagnosticRef]]);
  await db.query("update morpheuswire_production_budgets set held_micro_usd=2598304,normal_held_micro_usd=2598304,counters=jsonb_set(counters,'{agent_call_cap}','1') where id=$1",[run]);
  const proof={format:'ms.reasoning_replacement_authorization/v1',authorization_id:randomUUID(),replacement_attempt_id:randomUUID(),
    original_attempt_id:attempt,run_id:run,project_id:project,owner_user_id:owner,context_version:1,revision_stamp:revision,
    reason:'Authorize a separate repair while keeping the original unknown charge.',diagnostic_reference:diagnosticRef,
    original_request_digest:'d'.repeat(64),original_provider_request_id:provider,original_usage_job_id:usage,
    original_maximum_micro_usd:2598304,target_id:target};
  const proofRef=await asset(proof);
  const args=[project,owner,run,1,attempt,canonical(proof),proofRef,canonical(diagnostic)];
  await db.exec('set role service_role');
  return {run,attempt,usage,job,proof,diagnostic,args};
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon;create role authenticated;create role service_role;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text references user_projects(id),owner_user_id uuid,status text);
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,status text);
    create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
    create table morpheuswire_usage_jobs(id uuid primary key,status text,project_id text,user_id uuid);
    create table morpheuswire_media_execution_authorizations(id uuid primary key,project_id text,actor_id uuid,status text,metadata jsonb,updated_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth to service_role;grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  await db.query('insert into user_projects values($1,$2)',[project,owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql','20260905170000_ms_production_runs.sql','20260906220000_ms_reasoning_replacements.sql']){
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
    if(file.startsWith('20260905120000'))await db.exec('alter table morpheuswire_production_attempts add column usage_job_id uuid,add column input_manifest jsonb,add column response_manifest jsonb,add column diagnostic_manifests jsonb default \'[]\'::jsonb');
  }
});
after(async()=>db.close());

for(const family of ['owner','observer','director'])test('explicit '+family+' replacement preserves every attempt/budget/usage fact',async()=>{
  const f=await setup(family);
  const before=await db.query('select to_jsonb(a) attempt,to_jsonb(b) budget,to_jsonb(u) usage from morpheuswire_production_attempts a join morpheuswire_production_budgets b on b.id=a.run_id join morpheuswire_usage_jobs u on u.id=a.usage_job_id where a.id=$1',[f.attempt]);
  const result=await rpc(f.args);
  assert.equal(result.original_attempt_id,f.attempt);assert.equal(result.replacement_attempt_id,f.proof.replacement_attempt_id);
  assert.deepEqual(await rpc(f.args),result);
  const after=await db.query('select to_jsonb(a) attempt,to_jsonb(b) budget,to_jsonb(u) usage from morpheuswire_production_attempts a join morpheuswire_production_budgets b on b.id=a.run_id join morpheuswire_usage_jobs u on u.id=a.usage_job_id where a.id=$1',[f.attempt]);
  assert.deepEqual(after.rows,before.rows);
  assert.equal((await db.query('select count(*) from morpheuswire_production_attempts where run_id=$1',[f.run])).rows[0].count,1);
  const changed=structuredClone(f.args),proof={...f.proof,reason:'Changed decision'};
  changed[5]=canonical(proof);changed[6]=await asset(proof);
  await assert.rejects(rpc(changed),/identity_conflict/);
});

test('owner, context, budget and exact original attempt are compare-and-swap protected',async()=>{
  const f=await setup();
  const foreign=[...f.args];foreign[1]=other;await assert.rejects(rpc(foreign),/forbidden/);
  const stale=[...f.args];stale[3]=2;await assert.rejects(rpc(stale),/proof_invalid/);
  await db.query('update morpheuswire_production_budgets set revision_stamp=$1 where id=$2',[{...revision,board_revision:'new-board'},f.run]);
  await assert.rejects(rpc(f.args),/revision_conflict/);
  await db.query('update morpheuswire_production_budgets set revision_stamp=$1 where id=$2',[revision,f.run]);
  await db.query('update morpheuswire_production_attempts set actual_micro_usd=123 where id=$1',[f.attempt]);
  await assert.rejects(rpc(f.args),/attempt_conflict/);
});

test('queued work and live fences prevent authorization, even with valid evidence',async()=>{
  const f=await setup();
  await db.query("update morpheuswire_pipeline_jobs set status='queued' where id=$1",[f.job]);
  await assert.rejects(rpc(f.args),/active_work/);
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[f.job]);
  await db.query("insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 minute')",[project,randomUUID(),f.job]);
  await assert.rejects(rpc(f.args),/active_work/);
});

test('paired proof changes cannot reuse reviewed bytes and generic404 cannot authorize replacement',async()=>{
  const f=await setup();
  const bad=[...f.args];bad[5]=canonical({...f.proof,replacement_attempt_id:randomUUID(),original_maximum_micro_usd:1});
  await assert.rejects(rpc(bad),/proof_invalid/);
  const diagnostic={...f.diagnostic,status_code:404};
  const proof={...f.proof,diagnostic_reference:await asset(diagnostic,'observation')};
  const generic=[...f.args];generic[5]=canonical(proof);generic[6]=await asset(proof);generic[7]=canonical(diagnostic);
  await db.query('update morpheuswire_production_attempts set diagnostic_manifests=$1 where id=$2',[[proof.diagnostic_reference],f.attempt]);
  await assert.rejects(rpc(generic),/diagnostic_invalid/);
});

test('even hash-correct proof cannot substitute a terminal result or another response identity',async()=>{
  for(const body of [
    'data: '+canonical({type:'response.created',response:{id:'foreign-id'}})+'\r\n\r\ndata: '+canonical({type:'error',message})+'\r\n\r\n',
    'data: '+canonical({type:'response.completed',response:{id:'response'}})+'\r\n\r\ndata: '+canonical({type:'error',message})+'\r\n\r\n']){
    const f=await setup();
    const diagnostic={...f.diagnostic,body_base64:Buffer.from(body).toString('base64'),body_sha256:sha(body)};
    const proof={...f.proof,diagnostic_reference:await asset(diagnostic,'observation')};
    const args=[...f.args];args[5]=canonical(proof);args[6]=await asset(proof);args[7]=canonical(diagnostic);
    await db.query('update morpheuswire_production_attempts set diagnostic_manifests=$1 where id=$2',[[proof.diagnostic_reference],f.attempt]);
    await assert.rejects(rpc(args),/diagnostic_invalid/);
  }
});

test('service can only append via guardedRPC; browser roles cannot read or authorize',async()=>{
  const f=await setup();await rpc(f.args);
  await assert.rejects(db.query('delete from morpheuswire_reasoning_replacements where original_attempt_id=$1',[f.attempt]),/permission denied/);
  await assert.rejects(db.query('update morpheuswire_reasoning_replacements set reason=$1 where original_attempt_id=$2',['other',f.attempt]),/permission denied/);
  await db.exec('reset role;set role authenticated');
  await assert.rejects(rpc(f.args),/permission denied/);
  await assert.rejects(db.query('select * from morpheuswire_reasoning_replacements'),/permission denied/);
});
