// Actual additive migration, isolated PostgreSQL engine; no cloud or money changes.
import {after, before, test} from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID, createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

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
async function setup(family='owner',originalId=randomUUID()) {
  await db.exec("reset role; update morpheuswire_production_runs set status='closed'; delete from morpheuswire_project_execution_fences; update morpheuswire_pipeline_jobs set status='complete';");
  const run=randomUUID(),attempt=originalId,usage=randomUUID(),job=randomUUID(),provider='response-'+randomUUID(),target='target:'+family;
  const context={format:'ms.director_runtime/v1',mode:'ms.director',run_id:run,project_id:project,authoring_revision:'authoring-v1',
    revision_stamp:revision,review_policy:'human_every_frame',refs:{},prerequisites:['looks']};
  const contextRef=await asset(context);
  await db.query('select morpheuswire_create_production_run($1,$2,$3,$4,$5,$6)',[run,project,owner,plan,context,contextRef]);
  await db.query("insert into morpheuswire_usage_jobs(id,status,project_id,user_id,pipeline_job_id) values($1,'running',$2,$3,$4)",[usage,project,owner,job]);
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,job_key,payload) values($1,$2,$3,'error',$4,$5)",[job,project,owner,'prepare-'+job,{ms_director:{mode:'ms.director',run_id:run}}]);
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
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon;create role authenticated;create role service_role;
    create schema extensions;create extension "uuid-ossp" with schema extensions;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key default gen_random_uuid(),project_id text references user_projects(id),owner_user_id uuid,status text,
      job_key text,cancel_requested boolean default false,payload jsonb default '{}',target_phase int,active_phase int,progress int,message text,
      result jsonb default '{}',attempt_count int,next_eligible_at timestamptz,completed_at timestamptz,updated_at timestamptz,unique(project_id,job_key));
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,status text,user_id uuid,metadata jsonb,
      item_id text,input_hash text,provider text,model text,lease_token uuid,provider_request_id text,artifact_content_hash text,
      reserved_credits numeric,settled_credits numeric,updated_at timestamptz);
    create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
    create table morpheuswire_usage_jobs(id uuid primary key,status text,project_id text,user_id uuid,pipeline_job_id uuid,team_id uuid);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric,metadata jsonb);
    create table morpheuswire_media_execution_authorizations(id uuid primary key,project_id text,actor_id uuid,status text,metadata jsonb,updated_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth,extensions to service_role;grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  await db.query('insert into user_projects values($1,$2)',[project,owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql','20260905151500_ms_attempt_diagnostics.sql',
    '20260905170000_ms_production_runs.sql','20260905184000_ms_owner_stop.sql','20260905200000_ms_reasoning_request_families.sql',
    '20260906220000_ms_reasoning_replacements.sql','20260906221000_ms_reasoning_replacement_reservation.sql',
    '20260907052000_ms_unavailable_reasoning_recovery.sql']){
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
    if(file.startsWith('20260905150000'))await db.exec('alter table morpheuswire_production_attempts add column media_wallet jsonb');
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

async function call(name,args) {
  return (await db.query(`select morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
}
async function replacementArgs(f) {
  const usage=randomUUID();
  await db.query("insert into morpheuswire_usage_jobs(id,status,project_id,user_id,pipeline_job_id) values($1,'running',$2,$3,$4)",[usage,project,owner,f.job]);
  const tariff={provider:'xai',model:'grok-test',operation:'responses',revision:'tariff-v1',maximum_micro_usd:2598304,
    meters:[{name:'input_tokens',maximum_quantity:500000,micro_usd_per_unit:4,units_per_price:1},
      {name:'output_tokens',maximum_quantity:8192,micro_usd_per_unit:12,units_per_price:1}],additional_max_micro_usd:500000};
  return [f.run,owner,f.proof.replacement_attempt_id,f.proof.target_id,'agent',true,'e'.repeat(64),tariff,revision,2598304,0,
    'contract_repair',await asset({format:'morpheus.paid_story_owner/v1',request_digest:'e'.repeat(64)}),usage];
}
async function originalFacts(f) {
  return (await db.query('select to_jsonb(a) attempt,to_jsonb(u) usage from morpheuswire_production_attempts a join morpheuswire_usage_jobs u on u.id=a.usage_job_id where a.id=$1',[f.attempt])).rows;
}

for(const family of ['owner','observer','director'])test(family+' explicit mapping reserves, submits and settles only its distinct repair',async()=>{
  const f=await setup(family),before=await originalFacts(f),args=await replacementArgs(f);
  await assert.rejects(call('reserve_director_request',args),/target_attempt_unresolved/);
  await rpc(f.args);
  const reserved=await call('reserve_director_request',args);
  assert.equal(reserved.repair,true);assert.equal(reserved.purpose,'contract_repair');
  assert.deepEqual(await call('reserve_director_request',args),reserved);
  const fence=randomUUID();
  await db.query("update morpheuswire_pipeline_jobs set status='running' where id=$1",[f.job]);
  await db.query("insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 minute')",[project,fence,f.job]);
  const begin=[f.run,owner,reserved.id,f.job,fence,1,args[6]];
  await assert.rejects(call('begin_director_request',[...begin.slice(0,4),randomUUID(),1,args[6]]),/stale_fence/);
  assert.equal((await call('begin_director_request',begin)).may_submit,true);
  assert.equal((await call('begin_director_request',begin)).may_submit,false);
  const provider='replacement-'+randomUUID();
  await call('record_production_receipt',[f.run,owner,reserved.id,args[6],provider,
    {provider:'xai',model:'grok-test',operation:'responses',request_id:provider,response_digest:'a'.repeat(64)}]);
  const response=await asset({id:provider,status:'completed',usage:{cost_in_usd_ticks:3607600000}},'observation');
  await call('record_production_response',[f.run,owner,reserved.id,args[6],provider,response]);
  const output=await asset({format:'synthetic-owner-result/v1'});
  const terminal={request_id:provider,status:'succeeded',response_digest:response.sha256,actual_micro_usd:360760,actual_generated_ms:0};
  const settle=[f.run,owner,reserved.id,360760,0,'delivered',output.artifact_id,terminal,
    {input_tokens:1000,output_tokens:200,cost_in_usd_ticks:3607600000}];
  await call('settle_director_request',settle);await call('settle_director_request',settle);
  assert.deepEqual(await originalFacts(f),before);
  const budget=(await db.query('select * from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  assert.equal(Number(budget.held_micro_usd),2598304);assert.equal(Number(budget.normal_held_micro_usd),2598304);
  assert.equal(Number(budget.committed_micro_usd),360760);assert.equal(Number(budget.normal_committed_micro_usd),0);
  assert.equal(budget.counters.agent_call_cap,2);
  assert.equal((await db.query('select count(*) from morpheuswire_token_usage where id=$1',[reserved.id])).rows[0].count,1);
  assert.equal((await db.query("select count(*) from morpheuswire_outbox_events where run_id=$1 and event_type='ms_production_attempt_reserved'",[f.run])).rows[0].count,1);
  await assert.rejects(call('reserve_director_request',[...args.slice(0,2),randomUUID(),...args.slice(3)]),/target_attempt_unresolved/);
});

test('replacement permission cannot be borrowed for a new ID, target, revision, normal spend or model',async()=>{
  const f=await setup(),args=await replacementArgs(f);await rpc(f.args);
  for(const [index,value,pattern] of [[2,randomUUID(),/target_attempt_unresolved/],[3,'other:owner',/reservation_conflict/],
    [5,false,/purpose_invalid/],[11,'normal',/reservation_conflict/],
    [8,{...revision,board_revision:'other-board'},/revision_or_state_conflict/],
    [7,{...args[7],model:'unapproved-model'},/original_conflict/]]) {
    const changed=[...args];changed[index]=value;await assert.rejects(call('reserve_director_request',changed),pattern);
  }
  await db.query('update morpheuswire_production_runs set version=version+1 where run_id=$1',[f.run]);
  await assert.rejects(call('reserve_director_request',args),/context_conflict/);
});

test('unmapped sibling, current cap and malformed original still block an authorized replacement',async()=>{
  const f=await setup(),args=await replacementArgs(f);await rpc(f.args);
  await db.query("update morpheuswire_production_budgets set plan=jsonb_set(plan,'{authorized_micro_usd}','5000000') where id=$1",[f.run]);
  await assert.rejects(call('reserve_director_request',args),/spending_limit/);
  await db.query("update morpheuswire_production_budgets set plan=jsonb_set(plan,'{authorized_micro_usd}','40000000') where id=$1",[f.run]);
  const sibling=randomUUID();
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,purpose,request_digest,tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status)
    select $1,run_id,target_id,category,repair,purpose,request_digest,tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status from morpheuswire_production_attempts where id=$2`,[sibling,f.attempt]);
  await assert.rejects(call('reserve_director_request',args),/target_attempt_unresolved/);
  await db.query("update morpheuswire_production_attempts set status='complete' where id=$1",[sibling]);
  await db.query('update morpheuswire_production_attempts set actual_micro_usd=123 where id=$1',[f.attempt]);
  await assert.rejects(call('reserve_director_request',args),/original_conflict/);
});

for(const outcome of ['delivered','provider_failed'])test('original '+outcome+' settlement after authorization preserves replacement permission',async()=>{
  const f=await setup(),args=await replacementArgs(f);await rpc(f.args);
  const response=await asset({id:f.proof.original_provider_request_id,status:'completed'},'observation');
  await db.query('update morpheuswire_production_attempts set input_manifest=$1,response_manifest=$2 where id=$3',
    [await asset({format:'synthetic-original-input'}),response,f.attempt]);
  const output=outcome==='delivered'?await asset({format:'synthetic-original-output'}):null;
  const terminal={request_id:f.proof.original_provider_request_id,status:outcome==='delivered'?'succeeded':'failed',
    response_digest:response.sha256,actual_micro_usd:123,actual_generated_ms:0};
  await call('settle_director_request',[f.run,owner,f.attempt,123,0,outcome,output?.artifact_id||null,terminal,{cost_in_usd_ticks:1230000}]);
  const before=await originalFacts(f);
  const reserved=await call('reserve_director_request',args);
  assert.equal(reserved.repair,true);assert.equal(reserved.purpose,'contract_repair');
  assert.deepEqual(await originalFacts(f),before);
  const budget=(await db.query('select * from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  assert.equal(Number(budget.held_micro_usd),2598304);assert.equal(Number(budget.normal_held_micro_usd),0);
  assert.equal(Number(budget.committed_micro_usd),123);
});

test('a second explicit replacement follows only its mapped uncertain ancestors without forgetting either hold',async()=>{
  const f=await setup(),firstArgs=await replacementArgs(f);await rpc(f.args);
  const first=await call('reserve_director_request',firstArgs),provider='second-'+randomUUID();
  const fence=randomUUID();
  await db.query("update morpheuswire_pipeline_jobs set status='running' where id=$1",[f.job]);
  await db.query("insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 minute')",[project,fence,f.job]);
  await call('begin_director_request',[f.run,owner,first.id,f.job,fence,1,firstArgs[6]]);
  await call('record_production_receipt',[f.run,owner,first.id,firstArgs[6],provider,
    {provider:'xai',model:'grok-test',operation:'responses',request_id:provider,response_digest:'a'.repeat(64)}]);
  const body=[{type:'response.created',response:{id:provider}},{type:'error',message}].map(e=>'data: '+canonical(e)+'\r\n\r\n').join('');
  const diagnostic={...f.diagnostic,provider_request_id:provider,request_digest:firstArgs[6],body_base64:Buffer.from(body).toString('base64'),body_sha256:sha(body)};
  const diagnosticRef=await asset(diagnostic,'observation');
  await call('record_production_diagnostic',[f.run,owner,first.id,firstArgs[6],diagnosticRef]);
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[f.job]);
  await db.query("update morpheuswire_project_execution_fences set status='released' where project_id=$1",[project]);
  const proof={...f.proof,authorization_id:randomUUID(),replacement_attempt_id:randomUUID(),original_attempt_id:first.id,
    original_request_digest:firstArgs[6],original_provider_request_id:provider,original_usage_job_id:firstArgs[13],diagnostic_reference:diagnosticRef};
  await rpc([project,owner,f.run,1,first.id,canonical(proof),await asset(proof),canonical(diagnostic)]);
  const args=await replacementArgs({...f,proof});args[6]='f'.repeat(64);
  const before=await db.query('select to_jsonb(a) attempt from morpheuswire_production_attempts a where id=any($1::uuid[]) order by id',[[f.attempt,first.id]]);
  const second=await call('reserve_director_request',args);
  assert.equal(second.id,proof.replacement_attempt_id);
  assert.deepEqual((await db.query('select to_jsonb(a) attempt from morpheuswire_production_attempts a where id=any($1::uuid[]) order by id',[[f.attempt,first.id]])).rows,before.rows);
  const budget=(await db.query('select * from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  assert.equal(Number(budget.held_micro_usd),3*2598304);assert.equal(Number(budget.normal_held_micro_usd),2598304);
  assert.equal(budget.counters.agent_call_cap,3);
});

function resumeId(root,stopped) {
  const hash=createHash('sha1').update(Buffer.from(root.replaceAll('-',''),'hex')).update('resume-after-owner-stop:'+stopped).digest();
  hash[6]=(hash[6]&15)|80;hash[8]=(hash[8]&63)|128;
  const hex=hash.subarray(0,16).toString('hex');
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
}
async function ownerStop(f) {
  const fence=randomUUID();
  await db.query("update morpheuswire_pipeline_jobs set status='running',cancel_requested=true where id=$1",[f.job]);
  await db.query(`insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 minute')
    on conflict(project_id) do update set status='held',lease_token=excluded.lease_token,owner_job_id=excluded.owner_job_id,expires_at=excluded.expires_at`,[project,fence,f.job]);
  return call('stop_unsubmitted_production',[f.run,owner,f.job,fence,1]);
}

test('actual owner Stop before POST resumes only the mapped deterministic lineage and reserves once',async()=>{
  const f=await setup(),args=await replacementArgs(f);await rpc(f.args);
  const first=await call('reserve_director_request',args),before=await originalFacts(f);
  assert.deepEqual((await ownerStop(f)).canceled_attempt_ids,[first.id]);
  assert.deepEqual(await originalFacts(f),before);
  const next=resumeId(f.attempt,first.id),resume=[...args];resume[2]=next;
  assert.equal((await db.query("select extensions.uuid_generate_v5($1,'resume-after-owner-stop:'||$2::text) id",[f.attempt,first.id])).rows[0].id,next);
  for(const wrong of [resumeId(first.id,first.id),randomUUID()]) {
    const invalid=[...resume];invalid[2]=wrong;await assert.rejects(call('reserve_director_request',invalid),/target_attempt_unresolved/);
  }
  const result=await call('reserve_director_request',resume);
  assert.equal(result.id,next);assert.equal(result.repair,true);
  assert.deepEqual(await call('reserve_director_request',resume),result);
  assert.deepEqual((await ownerStop(f)).canceled_attempt_ids,[next]);
  const following=[...resume];following[2]=resumeId(f.attempt,next);
  assert.equal((await call('reserve_director_request',following)).id,following[2]);
  assert.deepEqual(await originalFacts(f),before);
  const budget=(await db.query('select * from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  assert.equal(Number(budget.held_micro_usd),5196608);assert.equal(Number(budget.normal_held_micro_usd),2598304);
  assert.equal(budget.counters.agent_call_cap,2);
});

test('cancel after submission cannot create a Stop descendant or waive the original unresolved hold',async()=>{
  const f=await setup(),args=await replacementArgs(f);await rpc(f.args);
  const first=await call('reserve_director_request',args),fence=randomUUID();
  await db.query("update morpheuswire_pipeline_jobs set status='running' where id=$1",[f.job]);
  await db.query("insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 minute')",[project,fence,f.job]);
  await call('begin_director_request',[f.run,owner,first.id,f.job,fence,1,args[6]]);
  assert.deepEqual((await ownerStop(f)).canceled_attempt_ids,[]);
  const invalid=[...args];invalid[2]=resumeId(f.attempt,first.id);
  await assert.rejects(call('reserve_director_request',invalid),/target_attempt_unresolved/);
  assert.equal((await db.query('select stopped_before_submission from morpheuswire_production_attempts where id=$1',[first.id])).rows[0].stopped_before_submission,null);
});

test('normal Stop before the first failure fixes the UUID namespace for every later mapped resume',async()=>{
  const root=randomUUID(),original=resumeId(root,root),f=await setup('owner',original);
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,purpose,request_digest,tariff_snapshot,
    revision_stamp,maximum_micro_usd,generated_ms,status) select $1,run_id,target_id,category,false,'normal',request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,0,'reserved' from morpheuswire_production_attempts where id=$2`,[root,f.attempt]);
  await db.query('update morpheuswire_production_budgets set held_micro_usd=held_micro_usd+2598304,normal_held_micro_usd=normal_held_micro_usd+2598304 where id=$1',[f.run]);
  assert.deepEqual((await ownerStop(f)).canceled_attempt_ids,[root]);
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[f.job]);
  await db.query("update morpheuswire_project_execution_fences set status='released' where project_id=$1",[project]);
  await rpc(f.args);const args=await replacementArgs(f);
  const replacement=await call('reserve_director_request',args);
  await ownerStop(f);
  const wrong=[...args];wrong[2]=resumeId(f.attempt,replacement.id);
  await assert.rejects(call('reserve_director_request',wrong),/target_attempt_unresolved/);
  const correct=[...args];correct[2]=resumeId(root,replacement.id);
  assert.equal((await call('reserve_director_request',correct)).id,correct[2]);
});

async function unavailableFixture() {
  const f=await setup('director');
  const body=canonical({code:'not-found',error:'Response with id='+f.proof.original_provider_request_id+' not found'});
  f.diagnostic={...f.diagnostic,status_code:404,body_base64:Buffer.from(body).toString('base64'),body_sha256:sha(body),
    missing_since:'2026-09-11T12:00:00+00:00',failure_class:'provider_response_unavailable'};
  const ref=await asset(f.diagnostic,'observation');
  await db.query("update morpheuswire_production_attempts set diagnostic_manifests=$2,created_at=now()-interval '11 minutes' where id=$1",[f.attempt,[ref]]);
  await db.query("update morpheuswire_production_runs set context=jsonb_set(context,'{review_policy}','\"automatic_clear\"') where run_id=$1",[f.run]);
  f.proof={...f.proof,format:'ms.unavailable_reasoning_replacement_authorization/v1',diagnostic_reference:ref};
  f.args=[project,owner,f.run,1,f.attempt,canonical(f.proof),await asset(f.proof),canonical(f.diagnostic)];
  return f;
}
const unavailableRpc=args=>call('authorize_unavailable_reasoning_replacement',args);
test('explicit missing-response recovery preserves unresolved paid work and is idempotent',async()=>{
  const f=await unavailableFixture(),before=await originalFacts(f);
  const budgetBefore=(await db.query('select to_jsonb(b) value from morpheuswire_production_budgets b where id=$1',[f.run])).rows;
  await db.query("update morpheuswire_pipeline_jobs set status='queued',payload=$2 where id=$1",[f.job,{ms_director:{run_id:f.run},ms_director_result:{status:'awaiting_provider'}}]);
  const result=await unavailableRpc(f.args);
  assert.deepEqual(await unavailableRpc(f.args),result);
  assert.deepEqual(await originalFacts(f),before);
  assert.deepEqual((await db.query('select to_jsonb(b) value from morpheuswire_production_budgets b where id=$1',[f.run])).rows,budgetBefore);
  assert.notEqual(result.replacement_attempt_id,f.attempt);
});
for(const [name,change,expected] of [
  ['young response',f=>db.query('update morpheuswire_production_attempts set created_at=now() where id=$1',[f.attempt]),/attempt_conflict/],
  ['active renderer',f=>db.query("update morpheuswire_pipeline_jobs set status='running' where id=$1",[f.job]),/active_work/],
  ['unrelated queue',f=>db.query("update morpheuswire_pipeline_jobs set status='queued' where id=$1",[f.job]),/active_work/],
  ['paused budget',f=>db.query("update morpheuswire_production_budgets set state='paused' where id=$1",[f.run]),/revision_conflict/],
])test('missing-response replacement refuses '+name,async()=>{
  const f=await unavailableFixture();await change(f);await assert.rejects(unavailableRpc(f.args),expected);
});
test('generic 404 cannot enter the historical storage-limit authorization',async()=>{
  const f=await unavailableFixture();await assert.rejects(rpc(f.args),/proof_invalid/);
});
