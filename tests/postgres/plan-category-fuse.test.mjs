// The actual reservation chain through 20260914160000 on isolated PGlite.
// Proves morpheuswire_plan_category_fuse exists and gates per counter; this is
// not hosted proof that production already carries the helper.
import {before,after,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db;
const owner=randomUUID(),project='test-project',sha='b'.repeat(64);
const revision={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',catalog_revision:'catalog-v1',
  board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const legacy={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:40000000,repair_hold_micro_usd:0,
  image_attempt_cap:18,video_attempt_cap:9,agent_call_cap:2,generated_video_ms_cap:240000,delivered_video_ms_cap:60000,
  per_image_attempt_cap:3,per_clip_attempt_cap:3,contract_repair_call_cap:3,semantic_replan_cap:2,upper_frames:6};
const current={format:'ms.spend_authorization/v1',budget_revision:'budget-v1',tariff_revision:'tariff-v1',
  authorized_micro_usd:40000000,scene_ids:['scene-a'],max_attempts:4,video_enabled:true,runaway_request_fuse:3,
  generated_video_ms_fuse:3600000,delivered_video_ms_fuse:3600000};
const rpc=async(name,args)=>(await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) value`,args)).rows[0].value;
const fuse=async(plan,key)=>Number((await db.query('select public.morpheuswire_plan_category_fuse($1,$2) n',[plan,key])).rows[0].n);

before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
    create schema extensions;create extension "uuid-ossp" schema extensions;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key default gen_random_uuid(),project_id text,owner_user_id uuid,
      status text,job_key text,cancel_requested boolean default false,payload jsonb default '{}',result jsonb default '{}',
      target_phase int,active_phase int,progress int,message text,attempt_count int,next_eligible_at timestamptz,
      completed_at timestamptz,updated_at timestamptz,unique(project_id,job_key));
    create table morpheuswire_usage_jobs(id uuid primary key,status text,project_id text,user_id uuid,pipeline_job_id uuid,team_id uuid);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric,metadata jsonb);
    create table morpheuswire_media_execution_authorizations(id uuid primary key,project_id text,actor_id uuid,status text,metadata jsonb,updated_at timestamptz);
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,status text);
    create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    -- 20260910180000 declares this rowtype; look verdicts are out of scope here.
    create table morpheuswire_machine_look_verdicts(id uuid primary key,run_id uuid,project_id text,owner_user_id uuid,
      candidate_reference jsonb,candidate jsonb,receipt_reference jsonb,receipt jsonb,owner_attempt_id uuid,
      verdict_reference jsonb,verdict jsonb,job_id uuid,fence_token uuid,fence_version bigint,created_at timestamptz default now());
    grant usage on schema public,auth,extensions to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;
    alter default privileges in schema public grant all on tables to service_role;
    alter default privileges in schema public grant execute on functions to service_role;`);
  await db.query('insert into auth.users values($1)',[owner]);
  await db.query('insert into user_projects values($1,$2)',[project,owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql','20260905151500_ms_attempt_diagnostics.sql',
    '20260905170000_ms_production_runs.sql','20260905184000_ms_owner_stop.sql','20260905200000_ms_reasoning_request_families.sql',
    '20260906220000_ms_reasoning_replacements.sql','20260906221000_ms_reasoning_replacement_reservation.sql',
    '20260906233000_ms_run_reasoning_purpose_caps.sql','20260910180000_ms_spend_authorization.sql',
    '20260911070000_ms_spend_plan_classification.sql','20260911180000_ms_current_spend_repair_contract.sql',
    '20260914160000_ms_spend_auth_purpose_limit_per_target.sql','20260915090000_ms_plan_category_fuse.sql']) {
    try {await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));}
    catch(error) {throw new Error(file+': '+error.message,{cause:error});}
  }
  await db.exec('set role service_role');
});
after(async()=>{await db?.close();});

async function budget(plan) {
  const run=randomUUID();
  await rpc('create_production_budget',[run,project,owner,plan,revision]);
  return run;
}
async function reserve(run,{target=randomUUID(),category='agent',cost=100}={}) {
  return rpc('reserve_production_attempt',[run,owner,randomUUID(),target,category,false,sha,
    {provider:'xai',model:'grok-test',operation:'responses',revision:'tariff-v1',maximum_micro_usd:cost,
      meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:cost,units_per_price:1}]},
    revision,cost,category==='video'?1000:0,'normal']);
}

test('every reservation resolves the helper 20260914160000 calls',async()=>{
  // Without 20260915090000 this raises 42883 undefined_function, which the
  // worker reports as an opaque cloud_state_operation_failed on every lane.
  const run=await budget(current);
  assert.equal((await reserve(run)).category,'agent');
  assert.equal((await db.query(
    "select count(*) n from pg_proc p join pg_namespace s on s.oid=p.pronamespace "+
    "where s.nspname='public' and p.proname='morpheuswire_plan_category_fuse'")).rows[0].n,1);
});

test('spend authorization fuses every counter on the single runaway request fuse',async()=>{
  for(const key of ['image_attempt_cap','video_attempt_cap','agent_call_cap'])
    assert.equal(await fuse(current,key),current.runaway_request_fuse);
  const run=await budget(current);
  await reserve(run,{category:'image'});await reserve(run,{category:'image'});await reserve(run,{category:'image'});
  // The counter is per category; the fuse is the run-wide declared maximum.
  await assert.rejects(reserve(run,{category:'image'}),/production_attempt_or_duration_limit/);
  assert.equal((await reserve(run,{category:'agent'})).category,'agent');
});

test('legacy BudgetPlan fuses each counter on its own declared cap',async()=>{
  assert.equal(await fuse(legacy,'image_attempt_cap'),18);
  assert.equal(await fuse(legacy,'video_attempt_cap'),9);
  assert.equal(await fuse(legacy,'agent_call_cap'),2);
  const run=await budget(legacy);
  await reserve(run);await reserve(run);
  // Pre-20260910180000 behaviour: the smallest declared cap binds its own
  // counter instead of the maximum of all three (which would allow 18 here).
  await assert.rejects(reserve(run),/production_attempt_or_duration_limit/);
  assert.equal((await reserve(run,{category:'image'})).category,'image');
});

test('a counter the legacy plan never declared falls back to the runaway fuse',async()=>{
  // A NULL fuse would make the guard comparison NULL, which silently passes
  // every limit. Fall back to the declared run-wide fuse, never to no fuse.
  const {agent_call_cap,...undeclared}=legacy;
  assert.equal(await fuse(undeclared,'agent_call_cap'),18);
  assert.equal(await fuse(legacy,'generated_video_ms_cap'),18);
  assert.equal(await fuse({...legacy,runaway_request_fuse:5},'agent_call_cap'),2);
  assert.equal(await fuse({budget_revision:'b',tariff_revision:'t'},'agent_call_cap'),0);
  // A malformed cap is no worse than the sibling it falls back to: both raise
  // the same classified cast error instead of returning an absent fuse.
  const malformed={...legacy,agent_call_cap:'nope'};
  await assert.rejects(fuse(malformed,'agent_call_cap'),/invalid input syntax/);
  await assert.rejects(db.query('select public.morpheuswire_plan_runaway_fuse($1) n',[malformed]),/invalid input syntax/);
});
