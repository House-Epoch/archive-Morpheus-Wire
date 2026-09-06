// Actual production/wallet SQL in isolated PostgreSQL. No paid request.
import {before,after,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
let db;
const owner=randomUUID(),other=randomUUID(),job=randomUUID(),fence=randomUUID();
const sha='a'.repeat(64);
const revision={story_revision:'story',coverage_revision:'coverage',look_revision:'look',catalog_revision:'catalog',
  board_revision:'board',capability_revision:'cap',budget_revision:'budget',branch_id:'main'};
const plan={budget_revision:'budget',tariff_revision:'tariff',authorized_micro_usd:1000,repair_hold_micro_usd:0,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:1,upper_frames:6};
const tariff={revision:'tariff',provider:'test',model:'test',operation:'generate',maximum_micro_usd:10,
  meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:10,units_per_price:1}]};
async function rpc(name,args){return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon;create role authenticated;create role service_role;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key default gen_random_uuid(),project_id text,owner_user_id uuid,status text,cancel_requested boolean,payload jsonb,
      job_key text,target_phase int,active_phase int,progress int,message text,result jsonb,attempt_count int,next_eligible_at timestamptz,
      completed_at timestamptz,updated_at timestamptz,unique(project_id,job_key));
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,pipeline_job_id uuid,status text,completed_at timestamptz);
    create table morpheuswire_token_usage(id uuid primary key);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,byte_size bigint,
      storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_credit_wallets(user_id uuid primary key,balance_credits numeric,lifetime_spent numeric,updated_at timestamptz);
    create table morpheuswire_credit_transactions(id uuid default gen_random_uuid(),user_id uuid,kind text,credits numeric,balance_after numeric,
      reference_id text,reference_kind text,tier_id text,api_markup_rate numeric,description text,metadata jsonb);
    grant usage on schema auth,public to service_role;
    grant select,insert,update on all tables in schema auth,public to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query("insert into user_projects values ('project',$1)",[owner]);
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,cancel_requested,payload,job_key) values ($1,'project',$2,'running',true,'{}','frame_generation')",[job,owner]);
  await db.query("insert into morpheuswire_project_execution_fences values ('project','held',$1,1,$2,now()+interval '1 hour')",[fence,job]);
  await db.query('insert into morpheuswire_credit_wallets values ($1,98,2,now())',[owner]);
  for(const name of ['20260821232535_per_item_media_billing.sql','20260905120000_ms_production_budget.sql','20260905150000_ms_attempt_manifests.sql'])
    await db.exec(await readFile(new URL('../../supabase/migrations/'+name,import.meta.url),'utf8'));
  await db.exec('alter table morpheuswire_production_attempts add column usage_job_id uuid;alter table morpheuswire_production_attempts add column media_wallet jsonb;');
  await db.exec(await readFile(new URL('../../supabase/migrations/20260905184000_ms_owner_stop.sql',import.meta.url),'utf8'));
  await db.exec('set role service_role');
});
after(async()=>db.close());
async function setup(){
  const run=randomUUID(),attempt=randomUUID(),usage=randomUUID();
  await db.query("update morpheuswire_pipeline_jobs set status='running',cancel_requested=true,payload=$1 where id=$2",[{ms_director:{mode:'ms.director',run_id:run}},job]);
  await db.query("update morpheuswire_project_execution_fences set status='held',lease_token=$1,fence_version=1,owner_job_id=$2,expires_at=now()+interval '1 hour'",[fence,job]);
  await rpc('create_production_budget',[run,'project',owner,plan,revision]);
  await rpc('reserve_production_attempt',[run,owner,attempt,'frame','image',false,sha,tariff,revision,10,0,'normal']);
  await db.query("insert into morpheuswire_usage_jobs values ($1,'project',$2,$3,'running',null)",[usage,owner,job]);
  await db.query('update morpheuswire_production_attempts set usage_job_id=$1 where id=$2',[usage,attempt]);
  return {run,attempt,usage,args:[run,owner,job,fence,1]};
}
test('Stop is owner/fence bound and never refunds submitting or known submitted requests',async()=>{
  const row=await setup();
  await assert.rejects(rpc('stop_unsubmitted_production',[row.run,other,job,fence,1]),/run_forbidden/);
  await assert.rejects(rpc('stop_unsubmitted_production',[row.run,owner,job,randomUUID(),1]),/stale_fence/);
  await db.exec('update morpheuswire_pipeline_jobs set cancel_requested=false');
  await assert.rejects(rpc('stop_unsubmitted_production',row.args),/owner_stop_required/);
  await db.exec('update morpheuswire_pipeline_jobs set cancel_requested=true');
  await rpc('begin_production_submission',[row.run,owner,row.attempt,job,fence,1,sha]);
  const result=await rpc('stop_unsubmitted_production',row.args);
  assert.deepEqual(result.canceled_attempt_ids,[]);assert.equal(result.unresolved_attempts,1);
  const attempt=(await db.query('select * from morpheuswire_production_attempts where id=$1',[row.attempt])).rows[0];
  assert.equal(attempt.status,'submitting');assert.equal(attempt.stopped_before_submission,null);
  assert.equal((await db.query('select held_micro_usd from morpheuswire_production_budgets where id=$1',[row.run])).rows[0].held_micro_usd,10);
  assert.deepEqual(await rpc('finish_production_usage',[...row.args,row.usage,'canceled']),{closed:false,reason:'unresolved_attempts'});
  await rpc('record_production_receipt',[row.run,owner,row.attempt,sha,'paid-1',{request_id:'paid-1',provider:'test',response_digest:sha}]);
  assert.deepEqual((await rpc('stop_unsubmitted_production',row.args)).canceled_attempt_ids,[]);
});
test('unsubmitted wallet refund and budget cancellation commit together and replay once',async()=>{
  const row=await setup(),auth=randomUUID(),wallet=randomUUID(),lease=randomUUID();
  await db.query("insert into morpheuswire_media_execution_authorizations(id,project_id,stage,authoring_revision,actor_id,idempotency_key,metadata) values ($1,'project','frames','story',$2,$3,$4)",
    [auth,owner,auth,{mode:'ms.director',production_run_id:row.run,budget_revision:'budget'}]);
  await db.query(`insert into morpheuswire_media_item_charges(id,authorization_id,user_id,project_id,pipeline_job_id,stage,item_id,input_hash,status,
    provider,model,reserved_credits,lease_token,usage_job_id,metadata) values ($1,$2,$3,'project','project:frame_generation','frames','frame',$4,'reserved','test','test',2,$5,$6,$7)`,
    [wallet,auth,owner,sha,lease,row.usage,{production_run_id:row.run,production_attempt_id:row.attempt}]);
  await db.query('update morpheuswire_production_attempts set media_wallet=$1 where id=$2', [{item_charge_id:wallet,lease_token:lease},row.attempt]);
  await db.query('update morpheuswire_media_item_charges set provider_request_id=$1 where id=$2',['uncertain-paid',wallet]);
  await assert.rejects(rpc('stop_unsubmitted_production',row.args),/wallet_uncertain/);
  assert.equal((await db.query('select balance_credits from morpheuswire_credit_wallets')).rows[0].balance_credits,'98');
  await db.query('update morpheuswire_media_item_charges set provider_request_id=null where id=$1',[wallet]);
  assert.deepEqual((await rpc('stop_unsubmitted_production',row.args)).canceled_attempt_ids,[row.attempt]);
  assert.deepEqual((await rpc('stop_unsubmitted_production',row.args)).canceled_attempt_ids,[]);
  const attempt=(await db.query('select * from morpheuswire_production_attempts where id=$1',[row.attempt])).rows[0];
  assert.equal(attempt.status,'canceled');assert.equal(attempt.job_id,null);
  assert.equal(attempt.stopped_before_submission.format,'ms.owner_stop_before_submission/v1');
  assert.equal(attempt.stopped_before_submission.reason,'owner_stop');assert.equal(attempt.stopped_before_submission.fence_token,fence);
  assert.equal((await db.query('select balance_credits from morpheuswire_credit_wallets')).rows[0].balance_credits,'100.0000');
  assert.equal((await db.query('select count(*) from morpheuswire_credit_transactions')).rows[0].count,1);
  assert.equal((await db.query('select status from morpheuswire_media_item_charges where id=$1',[wallet])).rows[0].status,'cancelled');
  assert.equal((await db.query('select held_micro_usd from morpheuswire_production_budgets where id=$1',[row.run])).rows[0].held_micro_usd,0);
  await db.query("update morpheuswire_pipeline_jobs set status='error',payload=$1 where id=$2",[{ms_director:{run_id:row.run},
    ms_director_terminal_claim:{job_id:job,fence_token:fence,fence_version:1}},job]);
  await db.exec("update morpheuswire_project_execution_fences set status='released',lease_token=null,owner_job_id=null");
  assert.equal((await rpc('finish_production_usage',[...row.args,row.usage,'canceled'])).closed,true);
  assert.equal((await db.query('select status from morpheuswire_usage_jobs where id=$1',[row.usage])).rows[0].status,'canceled');
  await db.exec('update morpheuswire_project_execution_fences set fence_version=2');
  await assert.rejects(rpc('finish_production_usage',[...row.args,row.usage,'canceled']),/stale_fence/);
});

test('parked Stop atomically queues an unpaid fenced cleanup without resuming generation',async()=>{
  const row=await setup();
  await db.query("update morpheuswire_pipeline_jobs set status='queued',cancel_requested=false,payload=payload||$1 where id=$2",
    [{ms_director_usage_job_id:row.usage},job]);
  await db.exec("update morpheuswire_project_execution_fences set status='released',lease_token=null,owner_job_id=null");
  await assert.rejects(rpc('request_production_stop',[row.run,other,job]),/run_forbidden/);
  const queued=await rpc('request_production_stop',[row.run,owner,job]);
  assert.equal((await rpc('request_production_stop',[row.run,owner,job])).cleanup_job_id,queued.cleanup_job_id);
  const original=(await db.query('select * from morpheuswire_pipeline_jobs where id=$1',[job])).rows[0];
  const cleanup=(await db.query('select * from morpheuswire_pipeline_jobs where id=$1',[queued.cleanup_job_id])).rows[0];
  assert.equal(original.status,'error');assert.equal(original.cancel_requested,true);
  assert.equal(cleanup.status,'queued');assert.equal(cleanup.cancel_requested,false);assert.equal(cleanup.target_phase,0);
  assert.equal(cleanup.payload.ms_director,undefined);assert.equal(cleanup.payload.ms_director_stop.original_usage_job_id,row.usage);
  await db.query("update morpheuswire_pipeline_jobs set status='running' where id=$1",[cleanup.id]);
  await db.query("update morpheuswire_project_execution_fences set status='held',fence_version=2,lease_token=$1,owner_job_id=$2,expires_at=now()+interval '1 hour'",[fence,cleanup.id]);
  const args=[row.run,owner,cleanup.id,fence,2];
  assert.deepEqual((await rpc('stop_unsubmitted_production',args)).canceled_attempt_ids,[row.attempt]);
  assert.equal((await rpc('finish_production_usage',[...args,row.usage,'canceled'])).closed,true);
  assert.equal((await db.query('select status from morpheuswire_pipeline_jobs where id=$1',[job])).rows[0].status,'error');
});
