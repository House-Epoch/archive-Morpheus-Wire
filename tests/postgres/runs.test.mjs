// Actual run migration in isolated PostgreSQL WASM. No hosted migration or
// provider execution; native live UI coverage is reported separately.
import { before, after, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { PGlite } from '@electric-sql/pglite';

let db;
const owner=randomUUID(), other=randomUUID(), job=randomUUID(), fence=randomUUID();
const revision={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',
  catalog_revision:'catalog-v1',board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:1000,repair_hold_micro_usd:0,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:1,upper_frames:6};
const sha='a'.repeat(64);
async function rpc(name,args) {
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
}
async function asset(role,project='test-project') {
  const id=randomUUID(),key=project+'/'+id;
  await db.query('insert into morpheuswire_project_assets values ($1,$2,$3,$4,10,$5,$6,$7,$8)',
    [id,project,'ms_artifact',sha,'assets',key,'application/json',{role}]);
  return {artifact_id:id,sha256:sha,media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
async function create() {
  await db.exec("update morpheuswire_production_runs set status='closed'");
  const id=randomUUID(), reference=await asset('manifest');
  const context={format:'ms.director_runtime/v1',mode:'ms.director',run_id:id,project_id:'test-project',
    authoring_revision:'authoring-v1',revision_stamp:revision,review_policy:'human_every_frame',
    refs:{},prerequisites:['coverage','catalog','looks','executor_config']};
  const args=[id,'test-project',owner,plan,context,reference];
  return {id,context,reference,args,row:await rpc('create_production_run',args)};
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,status text);
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,status text);
    create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
    create table morpheuswire_usage_jobs(id uuid primary key,status text);
    create table morpheuswire_media_execution_authorizations(id uuid primary key,project_id text,actor_id uuid,status text,metadata jsonb,updated_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query("insert into user_projects values ('test-project',$1)",[owner]);
  await db.query("insert into morpheuswire_pipeline_jobs values ($1,'test-project',$2,'running')",[job,owner]);
  await db.query("insert into morpheuswire_project_execution_fences values ('test-project','held',$1,1,$2,now()+interval '1 hour')",[fence,job]);
  for (const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql','20260905170000_ms_production_runs.sql']) {
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
    if (file.startsWith('20260905120000')) await db.exec('alter table morpheuswire_production_attempts add column usage_job_id uuid');
  }
  await db.exec('set role service_role');
});
after(async()=>db.close());

test('pending context and budget authorization are atomic and idempotent',async()=>{
  const {args,id,row}=await create();
  assert.equal(row.status,'pending_preparation');
  assert.deepEqual(row.context.refs,{});
  assert.equal((await rpc('create_production_run',args)).run_id,id);
  const bad=[...args];bad[2]=other;
  await assert.rejects(rpc('create_production_run',bad),/project_forbidden/);
  const changed=structuredClone(args);changed[4].review_policy='automatic_clear_after_scene_opening';
  await assert.rejects(rpc('create_production_run',changed),/identity_conflict/);
  const second=structuredClone(args), secondId=randomUUID();second[0]=secondId;second[4].run_id=secondId;
  await assert.rejects(rpc('create_production_run',second),/mw_production_active_project/);
  assert.equal((await db.query('select count(*) from morpheuswire_production_budgets where id=$1',[secondId])).rows[0].count,0);
});

test('attachment CAS preserves immutable context and exact artifact ownership',async()=>{
  const run=await create(), reference=await asset('manifest');
  const prepared={...run.context,refs:{coverage:await asset('intent')},prerequisites:['catalog','looks','executor_config']};
  const args=[run.id,owner,1,prepared,reference,job,fence,1];
  const updated=await rpc('attach_production_context',args);
  assert.equal(updated.version,2);
  await assert.rejects(rpc('attach_production_context',args),/revision_conflict/);
  const changed=structuredClone(args);changed[2]=2;changed[3].authoring_revision='invented';
  await assert.rejects(rpc('attach_production_context',changed),/identity_conflict/);
  const wrong=structuredClone(args);wrong[2]=2;wrong[4]=await asset('manifest','other-project');
  await assert.rejects(rpc('attach_production_context',wrong),/artifact_unavailable/);
});

test('claim verifies owner, queue and current lease with server time',async()=>{
  const run=await create();
  const args=[run.id,owner,job,fence,1,run.reference,'authoring-v1'];
  assert.equal((await rpc('validate_production_claim',args)).valid,true);
  await assert.rejects(rpc('validate_production_claim',[run.id,owner,job,fence,2,run.reference,'authoring-v1']),/stale_fence/);
  await assert.rejects(rpc('validate_production_claim',[run.id,other,...args.slice(2)]),/run_forbidden/);
  await db.exec("update morpheuswire_pipeline_jobs set status='complete'");
  await assert.rejects(rpc('validate_production_claim',args),/claim_unavailable/);
  await db.exec("update morpheuswire_pipeline_jobs set status='running'");
});

test('real owner decision is immutable and cannot approve a stale board',async()=>{
  const run=await create(), id=randomUUID(), candidate=await asset('manifest');
  await rpc('publish_production_review',[run.id,owner,id,'frames','frame-1',revision,candidate,job,fence,1]);
  const decision=[run.id,owner,id,revision,'approved','Viewed this exact image'];
  await assert.rejects(rpc('decide_production_review',[run.id,other,...decision.slice(2)]),/run_forbidden/);
  const accepted=await rpc('decide_production_review',decision);
  assert.equal(accepted.reviewer_user_id,owner);assert.equal(accepted.decision,'approved');
  assert.deepEqual(await rpc('decide_production_review',decision),accepted);
  await assert.rejects(rpc('decide_production_review',[...decision.slice(0,4),'rejected','Changed mind']),/identity_conflict/);
  const another=randomUUID();
  await rpc('publish_production_review',[run.id,owner,another,'frames','frame-2',revision,candidate,job,fence,1]);
  await db.query('update morpheuswire_production_budgets set revision_stamp=$1 where id=$2',[{...revision,board_revision:'changed'},run.id]);
  await assert.rejects(rpc('decide_production_review',[run.id,owner,another,revision,'approved','Viewed']),/review_stale/);
});

test('browser database roles cannot write run authorization or approvals',async()=>{
  await db.exec('reset role; set role authenticated');
  await assert.rejects(db.query('select * from morpheuswire_production_runs'),/permission denied/);
  await assert.rejects(rpc('create_production_run',[randomUUID(),'test-project',owner,plan,{},{}]),/permission denied/);
  await db.exec('reset role; set role service_role');
});

test('closing is owner/version bound and blocks active work, unpaid reservations and held invoices',async()=>{
  const run=await create(), args=[run.id,owner,1,'Replace missing reference plates'];
  await assert.rejects(rpc('close_production_run',[run.id,other,1,args[3]]),/run_forbidden/);
  await assert.rejects(rpc('close_production_run',[run.id,owner,9,args[3]]),/revision_conflict/);
  await assert.rejects(rpc('close_production_run',args),/active_work/);
  await db.exec("update morpheuswire_pipeline_jobs set status='complete'");
  await assert.rejects(rpc('close_production_run',args),/active_work/);
  await db.exec("update morpheuswire_project_execution_fences set status='released'");
  await db.query('update morpheuswire_production_budgets set held_micro_usd=10 where id=$1',[run.id]);
  await assert.rejects(rpc('close_production_run',args),/unsettled_usage/);
  await db.query('update morpheuswire_production_budgets set held_micro_usd=0 where id=$1',[run.id]);
  await db.query("insert into morpheuswire_media_item_charges values ($1,'test-project','reserved')",[randomUUID()]);
  await assert.rejects(rpc('close_production_run',args),/unsettled_usage/);
  await db.exec("update morpheuswire_media_item_charges set status='settled'");
  await db.query("insert into morpheuswire_credit_holds values ($1,$2,'test-project:frame_generation','held')",[randomUUID(),owner]);
  await assert.rejects(rpc('close_production_run',args),/unsettled_usage/);
  await db.exec("update morpheuswire_credit_holds set status='settled'");
  const tariff={revision:'tariff-v1',provider:'test',model:'test',operation:'generate',maximum_micro_usd:10,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:10,units_per_price:1}]};
  const attempt=randomUUID();
  const reserveArgs=[run.id,owner,attempt,'frame-1','image',false,sha,tariff,revision,10,0,'normal'];
  await rpc('reserve_production_attempt',reserveArgs);
  await assert.rejects(rpc('close_production_run',args),/unsettled_usage/);
  await rpc('cancel_production_attempt',[run.id,owner,attempt]);
  const usage=randomUUID();await db.query("insert into morpheuswire_usage_jobs values ($1,'running')",[usage]);
  await db.query('update morpheuswire_production_attempts set usage_job_id=$1 where id=$2',[usage,attempt]);
  await assert.rejects(rpc('close_production_run',args),/unsettled_usage/);
  await db.query("update morpheuswire_usage_jobs set status='succeeded' where id=$1",[usage]);
  await db.query('update morpheuswire_production_budgets set committed_micro_usd=300 where id=$1',[run.id]);
  const oldGrant=randomUUID(), unrelatedGrant=randomUUID();
  await db.query("insert into morpheuswire_media_execution_authorizations values ($1,'test-project',$2,'authorized',$3,now()),($4,'test-project',$2,'authorized',$5,now())",
    [oldGrant,owner,{mode:'ms.director',production_run_id:run.id},unrelatedGrant,{mode:'ms.director',production_run_id:randomUUID()}]);
  const closed=await rpc('close_production_run',args);
  assert.equal(closed.status,'closed');assert.equal(closed.version,2);assert.deepEqual(closed.context,run.context);
  assert.deepEqual(await rpc('close_production_run',args),closed);
  const budget=(await db.query('select * from morpheuswire_production_budgets where id=$1',[run.id])).rows[0];
  assert.equal(budget.state,'paused');assert.equal(budget.committed_micro_usd,300);
  assert.equal((await db.query('select status from morpheuswire_media_execution_authorizations where id=$1',[oldGrant])).rows[0].status,'revoked');
  assert.equal((await db.query('select status from morpheuswire_media_execution_authorizations where id=$1',[unrelatedGrant])).rows[0].status,'authorized');
  const later=[...reserveArgs];later[2]=randomUUID();
  await assert.rejects(rpc('reserve_production_attempt',later),/revision_or_state_conflict/);
  assert.equal((await db.query('select count(*) from morpheuswire_production_attempts where run_id=$1',[run.id])).rows[0].count,1);
  const next=await create();assert.notEqual(next.id,run.id);assert.equal(next.row.status,'pending_preparation');
});
