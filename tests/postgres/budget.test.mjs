// Ephemeral SQL contract tests. This is not Supabase, a cloud restart test,
// provider evidence, or a concurrent multi-connection reservation proof.
import { before, after, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { PGlite } from '@electric-sql/pglite';

let db;
const owner = randomUUID();
const other = randomUUID();
const job = randomUUID();
const fence = randomUUID();
const digest = 'a'.repeat(64);
const revision = { budget_revision: 'budget-v1', story_revision: 'story-v1', branch_id: 'branch-v1' };
const basePlan = { budget_revision: 'budget-v1', tariff_revision: 'tariff-v1',
  authorized_micro_usd: 100, repair_hold_micro_usd: 15, image_attempt_cap: 10,
  video_attempt_cap: 4, agent_call_cap: 20, generated_video_ms_cap: 10000,
  delivered_video_ms_cap: 6000, per_image_attempt_cap: 2, per_clip_attempt_cap: 2,
  contract_repair_call_cap: 2, semantic_replan_cap: 1, upper_frames: 6 };

async function rpc(name, args) {
  if (name==='settle_production_attempt' && args.length===7) {
    const a = (await db.query('select provider_request_id from morpheuswire_production_attempts where id=$1',[args[2]])).rows[0];
    args = [...args, {request_id:a?.provider_request_id,status:args[5]==='delivered'?'succeeded':'failed',
      response_digest:digest,actual_micro_usd:args[3],actual_generated_ms:args[4]}];
  }
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) as result`, args)).rows[0].result;
}
async function run(overrides={}) {
  const id = randomUUID();
  await rpc('create_production_budget', [id,'test-project',owner,{...basePlan,...overrides},revision]);
  return id;
}
async function reserve(id, options={}) {
  const o = {attempt:randomUUID(),target:'frame-1',category:'image',repair:false,cost:20,ms:0,purpose:'normal',...options};
  return rpc('reserve_production_attempt', [id,owner,o.attempt,o.target,o.category,o.repair,digest,
    {revision:'tariff-v1',provider:'test-provider',model:'test-model',operation:'generate',
      meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:o.cost,units_per_price:1}],
      maximum_micro_usd:o.cost},revision,o.cost,o.ms,o.purpose]);
}
async function begin(id, attempt) {
  return rpc('begin_production_submission',[id,owner,attempt,job,fence,1,digest]);
}
async function receipt(id, attempt) {
  const providerId = randomUUID();
  const body = {provider:'test-provider',request_id:providerId,response_digest:digest,status:'succeeded'};
  await rpc('record_production_receipt',[id,owner,attempt,digest,providerId,body]);
  return {providerId,body};
}
async function budget(id) {
  return (await db.query('select * from morpheuswire_production_budgets where id=$1',[id])).rows[0];
}

before(async () => {
  db = await PGlite.create();
  await db.exec(`
    create role anon; create role authenticated; create role service_role;
    create schema auth;
    create table auth.users(id uuid primary key);
    create table public.user_projects(id text primary key, owner_user_id uuid);
    create table public.morpheuswire_pipeline_jobs(id uuid primary key);
    create table public.morpheuswire_project_assets(id uuid primary key, project_id text,
      asset_kind text, checksum_sha256 text, byte_size bigint, storage_bucket text, storage_object_path text);
    create table public.morpheuswire_outbox_events(id uuid default gen_random_uuid(), run_id uuid,
      stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table public.morpheuswire_project_execution_fences(project_id text primary key,status text,
      lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;
  `);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query('insert into user_projects values ($1,$2)',['test-project',owner]);
  await db.query('insert into morpheuswire_pipeline_jobs values ($1)',[job]);
  await db.query("insert into morpheuswire_project_execution_fences values ($1,'held',$2,1,$3,now()+interval '1 hour')",['test-project',fence,job]);
  await db.exec(await readFile(new URL('../../supabase/migrations/20260905120000_ms_production_budget.sql', import.meta.url),'utf8'));
  await db.exec('set role service_role');
});
after(async () => { if (db) await db.close(); });

test('last funds are reserved once; reserve replay does not duplicate counters or outbox', async () => {
  const id = await run();
  const first = await reserve(id,{cost:85});
  await reserve(id,{attempt:first.id,cost:85});
  await assert.rejects(reserve(id,{target:'frame-2',cost:1}),/production_repair_allowance_reserved/);
  await reserve(id,{target:'repair-1',repair:true,cost:15});
  await assert.rejects(reserve(id,{target:'repair-2',repair:true,cost:1}),/production_spending_limit/);
  assert.equal(Number((await budget(id)).held_micro_usd),100);
  assert.equal(Number((await db.query('select count(*) from morpheuswire_outbox_events where run_id=$1',[id])).rows[0].count),2);
});

test('unknown submission outcome retains hold and refuses replacement dispatch', async () => {
  const id = await run(); const a = await reserve(id);
  assert.equal((await begin(id,a.id)).may_submit,true);
  assert.equal((await begin(id,a.id)).may_submit,false);
  const recovered = await rpc('recover_production_attempt',[id,owner,a.id]);
  assert.equal(recovered.action,'operator_reconciliation');
  await assert.rejects(reserve(id),/target_attempt_unresolved/);
  assert.equal(Number((await budget(id)).held_micro_usd),20);
  await rpc('cancel_production_attempt',[id,owner,a.id]);
  assert.equal(Number((await budget(id)).held_micro_usd),20);
  const r = await receipt(id,a.id);
  await rpc('record_production_receipt',[id,owner,a.id,digest,r.providerId,r.body]);
  assert.equal((await rpc('recover_production_attempt',[id,owner,a.id])).action,'recover_same_request');
});

test('cancel before submission returns funds and attempt/duration capacity exactly once', async () => {
  const id = await run(); const a = await reserve(id,{category:'video',ms:9000});
  await rpc('cancel_production_attempt',[id,owner,a.id]);
  await rpc('cancel_production_attempt',[id,owner,a.id]);
  const b = await budget(id);
  assert.equal(Number(b.held_micro_usd),0);
  assert.equal(b.counters.video_attempt_cap,0);
  assert.equal(b.counters.generated_video_ms_cap,0);
  assert.equal((await begin(id,a.id)).may_submit,false);
});

test('settlement preserves actual spend, releases only unused bounds and is idempotent', async () => {
  const id = await run(); const a = await reserve(id,{category:'video',ms:9000});
  await begin(id,a.id); await receipt(id,a.id);
  const args = [id,owner,a.id,12,8000,'provider_failed',null];
  await rpc('settle_production_attempt',args); await rpc('settle_production_attempt',args);
  const b = await budget(id);
  assert.equal(Number(b.held_micro_usd),0); assert.equal(Number(b.committed_micro_usd),12);
  assert.equal(b.counters.video_attempt_cap,1); assert.equal(b.counters.generated_video_ms_cap,8000);
  await assert.rejects(rpc('settle_production_attempt',[id,owner,a.id,10,8000,'provider_failed',null]),/identity_conflict/);
});

test('provider bound discrepancy records the real bill and blocks further spend', async () => {
  const id = await run(); const a = await reserve(id); await begin(id,a.id); await receipt(id,a.id);
  await rpc('settle_production_attempt',[id,owner,a.id,120,0,'provider_failed',null]);
  assert.equal((await budget(id)).state,'billing_discrepancy');
  assert.equal(Number((await budget(id)).committed_micro_usd),120);
  await assert.rejects(reserve(id,{target:'frame-2'}),/revision_or_state_conflict/);
});

test('stale fence, foreign owner and changed attempt identity are refused', async () => {
  const id = await run(); const a = await reserve(id);
  await assert.rejects(rpc('begin_production_submission',[id,owner,a.id,job,randomUUID(),1,digest]),/stale_fence/);
  await assert.rejects(rpc('recover_production_attempt',[id,other,a.id]),/forbidden/);
  await assert.rejects(reserve(id,{attempt:a.id,target:'different-frame'}),/identity_conflict/);
});

test('submitted clip duration and per-target attempt caps include every retry', async () => {
  const id = await run();
  await reserve(id,{category:'video',ms:6000});
  await assert.rejects(reserve(id,{category:'video',target:'clip-2',ms:5000}),/attempt_or_duration_limit/);
  await reserve(id,{category:'video',target:'clip-2',ms:4000});
  const imageRun = await run();
  for (let i=0;i<2;i++) {
    const a = await reserve(imageRun); await begin(imageRun,a.id); await receipt(imageRun,a.id);
    await rpc('settle_production_attempt',[imageRun,owner,a.id,1,0,'provider_failed',null]);
  }
  await assert.rejects(reserve(imageRun),/target_attempt_limit/);
});

test('unreconciled results, missing artifacts and URL-bearing receipts cannot complete', async () => {
  const id = await run(); const a = await reserve(id); await begin(id,a.id);
  await assert.rejects(rpc('settle_production_attempt',[id,owner,a.id,0,0,'provider_failed',null]),/unreconciled_receipt/);
  await assert.rejects(rpc('record_production_receipt',[id,owner,a.id,digest,'provider-id',{
    provider:'test-provider',request_id:'provider-id',response_digest:digest,url:'https://example.com/expiring'}]),/receipt_invalid/);
  await receipt(id,a.id);
  await assert.rejects(rpc('settle_production_attempt',[id,owner,a.id,10,0,'delivered',null]),/artifact_required/);
  await assert.rejects(rpc('settle_production_attempt',[id,owner,a.id,10,0,'delivered',randomUUID()]),/artifact_unavailable/);
});

test('browser roles cannot call reservation RPCs or read production money tables', async () => {
  await db.exec('reset role; set role authenticated');
  try {
    await assert.rejects(db.query('select * from morpheuswire_production_budgets'),/permission denied/);
    await assert.rejects(db.query('select * from morpheuswire_production_budget_revisions'),/permission denied/);
    await assert.rejects(rpc('recover_production_attempt',[randomUUID(),owner,randomUUID()]),/permission denied/);
  } finally { await db.exec('reset role; set role service_role'); }
});

test('contract repair and semantic replanning have independent per-decision caps', async () => {
  const id = await run();
  const common = {category:'agent',repair:true,cost:1};
  const initial = await reserve(id,{...common,purpose:'normal'});
  await begin(id,initial.id); await receipt(id,initial.id);
  await rpc('settle_production_attempt',[id,owner,initial.id,1,0,'provider_failed',null]);
  for (let i=0;i<2;i++) {
    const a = await reserve(id,{...common,purpose:'contract_repair'});
    await begin(id,a.id); await receipt(id,a.id);
    await rpc('settle_production_attempt',[id,owner,a.id,1,0,'provider_failed',null]);
  }
  await assert.rejects(reserve(id,{...common,purpose:'contract_repair'}),/target_attempt_limit/);
  const a = await reserve(id,{...common,purpose:'semantic_replan'});
  await begin(id,a.id); await receipt(id,a.id);
  await rpc('settle_production_attempt',[id,owner,a.id,1,0,'provider_failed',null]);
  await assert.rejects(reserve(id,{...common,purpose:'semantic_replan'}),/target_attempt_limit/);
  assert.equal((await budget(id)).counters.agent_call_cap,4);
});

test('successful paid output cannot be discarded by settling as failed or canceled', async () => {
  const id=await run(); const a=await reserve(id); await begin(id,a.id); const r=await receipt(id,a.id);
  const final={request_id:r.providerId,status:'succeeded',response_digest:digest,actual_micro_usd:10,actual_generated_ms:0};
  await assert.rejects(rpc('settle_production_attempt',[id,owner,a.id,10,0,'provider_failed',null,final]),/outcome_conflict/);
  await assert.rejects(rpc('settle_production_attempt',[id,owner,a.id,10,0,'canceled',null,final]),/artifact_required/);
  assert.equal(Number((await budget(id)).held_micro_usd),20);
});

test('cap revisions preserve unknown holds and reject reductions below money or capacity already consumed', async () => {
  const id=await run(); const a=await reserve(id); await begin(id,a.id);
  const next={...revision,budget_revision:'budget-v2'};
  const revise=(changes)=>rpc('revise_production_budget',[id,owner,revision,{...basePlan,budget_revision:'budget-v2',...changes},next]);
  await assert.rejects(revise({authorized_micro_usd:19,repair_hold_micro_usd:0}),/below_committed_and_held/);
  await assert.rejects(revise({authorized_micro_usd:30,repair_hold_micro_usd:15}),/below_committed_and_held/);
  await assert.rejects(revise({image_attempt_cap:0}),/below_consumed_capacity/);
  await revise({authorized_micro_usd:35});
  assert.equal(Number((await budget(id)).held_micro_usd),20);
  assert.equal((await rpc('recover_production_attempt',[id,owner,a.id])).action,'operator_reconciliation');
  await receipt(id,a.id);
  await rpc('settle_production_attempt',[id,owner,a.id,12,0,'provider_failed',null]);
  assert.equal(Number((await budget(id)).committed_micro_usd),12);
});

test('compare-and-swap revisions are idempotent and delayed replay never reinstates an old cap', async () => {
  const id=await run();
  const v2={...revision,budget_revision:'budget-v2'},v3={...revision,budget_revision:'budget-v3'};
  const p2={...basePlan,budget_revision:'budget-v2',authorized_micro_usd:150};
  const args=[id,owner,revision,p2,v2];
  await rpc('revise_production_budget',args); await rpc('revise_production_budget',args);
  await assert.rejects(rpc('revise_production_budget',[id,owner,revision,{...p2,authorized_micro_usd:160},v2]),/identity_conflict/);
  await assert.rejects(rpc('revise_production_budget',[id,owner,revision,{...basePlan,budget_revision:'budget-v3'},v3]),/revision_or_state_conflict/);
  await rpc('revise_production_budget',[id,owner,v2,{...basePlan,budget_revision:'budget-v3',authorized_micro_usd:200},v3]);
  assert.equal((await rpc('revise_production_budget',args)).plan.authorized_micro_usd,200);
  assert.equal((await rpc('create_production_budget',[id,'test-project',owner,basePlan,revision])).plan.authorized_micro_usd,200);
  assert.equal((await db.query('select count(*) from morpheuswire_production_budget_revisions where run_id=$1',[id])).rows[0].count,3);
  assert.equal((await db.query("select count(*) from morpheuswire_outbox_events where run_id=$1 and event_type='ms_production_budget_revised'",[id])).rows[0].count,2);
});

test('budget revision cannot mutate coverage, reuse a revision ID, or submit a stale reservation', async () => {
  const id=await run(); const a=await reserve(id);
  const v2={...revision,budget_revision:'budget-v2'};
  await assert.rejects(rpc('revise_production_budget',[id,owner,revision,{...basePlan,budget_revision:'budget-v2',upper_frames:12},v2]),/structure_change/);
  await assert.rejects(rpc('revise_production_budget',[id,other,revision,{...basePlan,budget_revision:'budget-v2'},v2]),/forbidden/);
  await assert.rejects(rpc('revise_production_budget',[id,owner,revision,basePlan,revision]),/revision_invalid/);
  await rpc('revise_production_budget',[id,owner,revision,{...basePlan,budget_revision:'budget-v2'},v2]);
  assert.equal((await rpc('recover_production_attempt',[id,owner,a.id])).action,'cancel_stale_reservation');
  await assert.rejects(begin(id,a.id),/revision_or_state_conflict/);
  await rpc('cancel_production_attempt',[id,owner,a.id]);
  assert.equal(Number((await budget(id)).held_micro_usd),0);
});
