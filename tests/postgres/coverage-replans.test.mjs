// Actual isolated PostgreSQL-WASM transaction checks. No hosted writes.
import {after, before, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createHash, randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db, installedDefinitions;
const owner=randomUUID(), other=randomUUID(), project='coverage-project';
const stamp={story_revision:'story-1',coverage_revision:'coverage-1',look_revision:'look-1',catalog_revision:'catalog-1',
  board_revision:'board-1',capability_revision:'cap-1',budget_revision:'budget-1',branch_id:'main'};
const plan={budget_revision:'budget-1',tariff_revision:'tariff-1',authorized_micro_usd:1000,repair_hold_micro_usd:200,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:2,upper_frames:6};
function stable(value) {
  if (Array.isArray(value)) return value.map(stable);
  if (value && typeof value==='object') return Object.fromEntries(Object.keys(value).sort().map(k=>[k,stable(value[k])]));
  return value;
}
const canonical=value=>JSON.stringify(stable(value));
const sha=text=>createHash('sha256').update(text).digest('hex');
async function rpc(name,args) {
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
}
async function asset(value,role='manifest',assetProject=project) {
  const id=randomUUID(),hash=sha(canonical(value)),key=assetProject+'/'+id;
  await db.query('insert into morpheuswire_project_assets values ($1,$2,$3,$4,$5,$6,$7,$8,$9)',
    [id,assetProject,'ms_artifact',hash,Buffer.byteLength(canonical(value)),'assets',key,'application/json',{role}]);
  return {artifact_id:id,sha256:hash,media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
async function setup() {
  await db.exec("update morpheuswire_production_runs set status='closed'; update morpheuswire_pipeline_jobs set status='complete'; update morpheuswire_project_execution_fences set status='released'");
  const id=randomUUID(), coverage={coverage_revision:stamp.coverage_revision,parent_revision:null,frame_intents:[{frame_id:'frame-1'}]};
  const coverageRef=await asset(coverage,'intent');
  const context={format:'ms.director_runtime/v1',mode:'ms.director',run_id:id,project_id:project,
    authoring_revision:'source-owner-v1',revision_stamp:stamp,review_policy:'human_every_frame',
    refs:{coverage:coverageRef,executor_config:await asset({config:'exact-amended-config'}),
      authoring_authorization:await asset({revision_stamp:stamp,reason:'Original owner consent'})},prerequisites:[]};
  const contextRef=await asset(context);
  await rpc('create_production_run',[id,project,owner,plan,context,contextRef]);
  return {id,coverage,coverageRef,context,contextRef};
}
async function proposal(run,overrides={}) {
  const id=randomUUID(), proof={format:'ms.coverage_replan_authorization/v1',authorization_id:id,run_id:run.id,
    project_id:project,owner_user_id:owner,context_version:run.version??1,previous_context_reference:run.contextRef,
    previous_coverage_reference:run.coverageRef,previous_revision_stamp:run.context.revision_stamp,
    revision_stamp:{...run.context.revision_stamp,coverage_revision:'coverage-replan-'+id},
    authorized_revision_stamp:run.context.authorized_revision_stamp??run.context.revision_stamp,
    parent_revision:run.coverage.coverage_revision,purpose:'semantic_replan',allowed_change:'ordered_optional_eligible_variant_narrowing_only',
    automatic_dispatch:false,reason:'Narrow only redundant optional references; preserve all required canonical coverage.',
    capacity_evidence:{format:'ms.coverage_observer_capacity/v1',blocked:true,coverage_sha256:run.coverageRef.sha256},
    previous_authorization_reference:run.context.refs.coverage_replan??null,...overrides};
  const proofRef=await asset(proof);
  const refs={...run.context.refs,coverage_replan:proofRef}; delete refs.coverage;
  const context={...run.context,revision_stamp:proof.revision_stamp,authorized_revision_stamp:proof.authorized_revision_stamp,
    refs,prerequisites:['coverage']};
  const contextRef=await asset(context);
  return {id,proof,proofRef,context,contextRef,args:[project,owner,run.id,run.version??1,canonical(proof),proofRef,
    canonical(run.coverage),canonical(context),contextRef]};
}
async function attempt(run,{category='agent',purpose='normal',status='complete',target='owner_previous:owner',revision=stamp}={}) {
  const id=randomUUID();
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,purpose,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status) values ($1,$2,$3,$4,false,$5,$6,'{}',$7,10,0,$8)`,
    [id,run.id,target,category,purpose,'a'.repeat(64),revision,status]);
  return id;
}
const definitions=async()=> (await db.query(`select proname,pg_get_functiondef(oid) as body from pg_proc where
  pronamespace='public'::regnamespace and proname like 'morpheuswire_%' order by oid`)).rows;
before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon; create role authenticated; create role service_role; create schema auth;
    create schema extensions; create extension "uuid-ossp" with schema extensions;
    create table auth.users(id uuid primary key); create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text references user_projects(id),owner_user_id uuid,status text);
    create table morpheuswire_usage_jobs(id uuid primary key,status text);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric,metadata jsonb);
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,status text);
    create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
    create table morpheuswire_media_execution_authorizations(id uuid primary key,project_id text,actor_id uuid,status text,metadata jsonb,updated_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query('insert into user_projects values ($1,$2)',[project,owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql','20260905151500_ms_attempt_diagnostics.sql',
    '20260905160000_ms_clip_acceptance.sql','20260905170000_ms_production_runs.sql','20260905180000_ms_executor_registry.sql',
    '20260905184000_ms_owner_stop.sql','20260905200000_ms_reasoning_request_families.sql',
    '20260906220000_ms_reasoning_replacements.sql','20260906221000_ms_reasoning_replacement_reservation.sql',
    '20260906233000_ms_run_reasoning_purpose_caps.sql','20260907030000_ms_executor_resource_amendment.sql',
    '20260907031000_ms_executor_resource_history_grants.sql']) {
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
    if(file.startsWith('20260905150000')) await db.exec('alter table morpheuswire_production_attempts add column media_wallet jsonb');
  }
  installedDefinitions=await definitions();
  // Hosted public defaults must not grant mutation rights on the journal.
  await db.exec('alter default privileges in schema public grant all on tables to service_role');
  await db.exec(await readFile(new URL('../../supabase/migrations/20260907020000_ms_coverage_reference_replans.sql',import.meta.url),'utf8'));
  await db.exec('set role service_role');
});
after(async()=>db.close());

test('exact authorization appends history and changes only the coverage pin/context',async()=>{
  const run=await setup(), p=await proposal(run);
  const paid=await attempt(run,{status:'reconcile_required'});
  const usage=randomUUID(); await db.query("insert into morpheuswire_usage_jobs values ($1,'complete')",[usage]);
  await db.exec('reset role');
  // Existing explicit replacement journal is a test input; its authorization
  // lifecycle is exercised by the installed replacement tests separately.
  await db.query(`insert into morpheuswire_reasoning_replacements(authorization_id,run_id,project_id,owner_user_id,
    original_attempt_id,replacement_attempt_id,context_version,revision_stamp,target_id,original_request_digest,
    original_provider_request_id,original_usage_job_id,original_maximum_micro_usd,reason,proof_reference,diagnostic_reference)
    values($1,$2,$3,$4,$5,$6,1,$7,'old:owner',$8,'known-provider',$9,10,'Existing explicit replacement',$10,$10)`,
    [randomUUID(),run.id,project,owner,paid,randomUUID(),stamp,'a'.repeat(64),usage,p.proofRef]);
  await db.exec('set role service_role');
  await db.query('update morpheuswire_production_budgets set committed_micro_usd=40,held_micro_usd=10 where id=$1',[run.id]);
  const before=(await db.query('select * from morpheuswire_production_attempts where id=$1',[paid])).rows[0];
  const result=await rpc('authorize_coverage_replan',p.args);
  assert.equal(result.version,2); assert.equal(result.status,'pending_preparation');
  assert.deepEqual(result.context,p.context);
  assert.deepEqual((await db.query('select * from morpheuswire_production_attempts where id=$1',[paid])).rows[0],before);
  const budget=(await db.query('select * from morpheuswire_production_budgets where id=$1',[run.id])).rows[0];
  assert.deepEqual(budget.plan,plan); assert.equal(budget.committed_micro_usd,40); assert.equal(budget.held_micro_usd,10);
  assert.deepEqual(budget.revision_stamp,p.proof.revision_stamp);
  assert.deepEqual(await rpc('authorize_coverage_replan',p.args),result);
  assert.equal((await db.query('select count(*) from morpheuswire_coverage_replans where run_id=$1',[run.id])).rows[0].count,1);
});
test('proof bytes, parent, permissions and arbitrary context changes fail atomically',async()=>{
  const run=await setup(), p=await proposal(run);
  const changed=structuredClone(p.args); changed[4]=canonical({...p.proof,reason:'Different reviewed body'});
  await assert.rejects(rpc('authorize_coverage_replan',changed),/proof_invalid/);
  for(const mutation of [{parent_revision:'fake-parent'},{allowed_change:'rewrite_story'},{revision_stamp:{...p.proof.revision_stamp,look_revision:'new-look'}}]) {
    const bad=await proposal(run,mutation);
    await assert.rejects(rpc('authorize_coverage_replan',bad.args),/proof_invalid|scope_invalid/);
  }
  const context={...p.context,review_policy:'automatic_clear_after_scene_opening'};
  const bad=[...p.args]; bad[7]=canonical(context); bad[8]=await asset(context);
  await assert.rejects(rpc('authorize_coverage_replan',bad),/context_invalid/);
  assert.equal((await db.query('select count(*) from morpheuswire_coverage_replans where run_id=$1',[run.id])).rows[0].count,0);
});
test('current owner, context CAS and asset ownership remain required',async()=>{
  const run=await setup(), p=await proposal(run);
  const otherOwner=[...p.args]; otherOwner[1]=other;
  await assert.rejects(rpc('authorize_coverage_replan',otherOwner),/forbidden/);
  await db.query('update morpheuswire_production_runs set version=2 where run_id=$1',[run.id]);
  await assert.rejects(rpc('authorize_coverage_replan',p.args),/context_conflict/);
  await db.query('update morpheuswire_production_runs set version=1 where run_id=$1',[run.id]);
  const otherAsset=[...p.args]; otherAsset[5]=await asset(p.proof,'manifest','other-project');
  await assert.rejects(rpc('authorize_coverage_replan',otherAsset),/artifact_unavailable/);
});
test('active claims, any media attempt and unresolved current owner refuse revision',async()=>{
  const run=await setup(), p=await proposal(run), job=randomUUID();
  await db.query('insert into morpheuswire_pipeline_jobs values ($1,$2,$3,$4)',[job,project,owner,'queued']);
  await assert.rejects(rpc('authorize_coverage_replan',p.args),/active_work/);
  await db.query("update morpheuswire_pipeline_jobs set status='complete' where id=$1",[job]);
  const id=await attempt(run,{status:'reserved'});
  await assert.rejects(rpc('authorize_coverage_replan',p.args),/unsettled_owner/);
  await db.query("update morpheuswire_production_attempts set status='canceled',category='image' where id=$1",[id]);
  await assert.rejects(rpc('authorize_coverage_replan',p.args),/media_started/);
});
test('run-wide replan allowance counts distinct targets but excludes canceled attempts',async()=>{
  const run=await setup(), p=await proposal(run);
  await attempt(run,{purpose:'semantic_replan',target:'first:owner'});
  const second=await attempt(run,{purpose:'semantic_replan',target:'second:owner'});
  await assert.rejects(rpc('authorize_coverage_replan',p.args),/production_run_purpose_limit/);
  await db.query("update morpheuswire_production_attempts set status='canceled' where id=$1",[second]);
  assert.equal((await rpc('authorize_coverage_replan',p.args)).version,2);
});
test('browser roles cannot insert authorizations or execute the service transaction',async()=>{
  await db.exec('reset role; set role authenticated');
  await assert.rejects(db.query('select * from morpheuswire_coverage_replans'),/permission denied/);
  await assert.rejects(rpc('authorize_coverage_replan',[project,owner,randomUUID(),1,'{}',{},'{}','{}',{}]),/permission denied/);
  await db.exec('reset role; set role service_role');
});

test('exact authorization replay remains available at cap and never rewinds a later context',async()=>{
  const run=await setup(), p=await proposal(run);
  await rpc('authorize_coverage_replan',p.args);
  await attempt(run,{purpose:'semantic_replan',target:'first:owner'});
  await attempt(run,{purpose:'semantic_replan',target:'second:owner'});
  const current={...p.context,prerequisites:['coverage','exact-later-diagnostic']};
  const currentRef=await asset(current);
  await db.query('update morpheuswire_production_runs set context=$2,context_reference=$3,version=3 where run_id=$1',
    [run.id,current,currentRef]);
  const replay=await rpc('authorize_coverage_replan',p.args);
  assert.equal(replay.version,3); assert.deepEqual(replay.context,current);
  assert.equal((await db.query('select count(*) from morpheuswire_coverage_replans where run_id=$1',[run.id])).rows[0].count,1);
});

test('second explicit authorization retains original consent and waits for the first owner attempt',async()=>{
  const run=await setup(), p=await proposal(run);
  await rpc('authorize_coverage_replan',p.args);
  const next={...run,version:2,context:p.context,contextRef:p.contextRef};
  const second=await proposal(next);
  await assert.rejects(rpc('authorize_coverage_replan',second.args),/awaiting_preparation/);
  await attempt(run,{purpose:'semantic_replan',revision:p.proof.revision_stamp});
  assert.equal((await rpc('authorize_coverage_replan',second.args)).version,3);
  assert.deepEqual(second.proof.authorized_revision_stamp,stamp);
  assert.equal(second.proof.parent_revision,run.coverage.coverage_revision);
  assert.deepEqual(second.context.refs.executor_config,run.context.refs.executor_config);
  assert.deepEqual(second.context.refs.authoring_authorization,run.context.refs.authoring_authorization);
  const replay=await rpc('authorize_coverage_replan',p.args);
  assert.deepEqual(replay.context,second.context);
});

test('held fence and even an empty clip lane prohibit pre-media revision',async()=>{
  const run=await setup(), p=await proposal(run);
  await db.query(`insert into morpheuswire_project_execution_fences values ($1,'held',$2,1,$3,now()+interval '1 hour')
    on conflict(project_id) do update set status='held',expires_at=excluded.expires_at`,[project,randomUUID(),randomUUID()]);
  await assert.rejects(rpc('authorize_coverage_replan',p.args),/active_work/);
  await db.exec("update morpheuswire_project_execution_fences set status='released'; reset role");
  await db.query("insert into morpheuswire_production_clip_lanes(run_id,intent_reference,initial_revision_stamp,review_policy) values ($1,$2,$3,'human_every_clip')",[run.id,p.proofRef,stamp]);
  await db.exec('set role service_role');
  await assert.rejects(rpc('authorize_coverage_replan',p.args),/media_started/);
});

test('installed money, Stop, replacement and resource functions remain bytewise unchanged',async()=>{
  assert.deepEqual((await definitions()).filter(row=>row.proname!=='morpheuswire_authorize_coverage_replan'),installedDefinitions);
  const privileges=(await db.query(`select has_table_privilege('service_role','morpheuswire_coverage_replans','UPDATE') as update,
    has_table_privilege('service_role','morpheuswire_coverage_replans','DELETE') as delete,
    has_table_privilege('service_role','morpheuswire_coverage_replans','TRUNCATE') as truncate`)).rows[0];
  assert.deepEqual(privileges,{update:false,delete:false,truncate:false});
});
