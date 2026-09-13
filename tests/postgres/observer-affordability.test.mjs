// Actual installed budget, Stop, usage and new allocation migrations on PGlite.
// Synthetic rows, one PostgreSQL engine; no hosted concurrency, wallet debit or provider proof.
import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db;
const currentPlan = JSON.parse(await readFile(new URL('../fixtures/spend-authorization.json', import.meta.url), 'utf8'));
const owner=randomUUID(), other=randomUUID(), sha='a'.repeat(64);
const revision={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',
  catalog_revision:'catalog-v1',board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:1000000,repair_hold_micro_usd:0,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:1,upper_frames:6};
async function rpc(name,args) {
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) as result`,args)).rows[0].result;
}
async function migration(file) {
  await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
}
before(async()=>{
  db=process.env.MW_TEST_POSTGRES_DOCKER==='1'
    ? await (await import('./docker-postgres.mjs')).DockerPostgres.create()
    : await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema extensions; create extension "uuid-ossp" with schema extensions; create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,job_key text,status text,payload jsonb,cancel_requested boolean default false,unique(project_id,job_key));
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,team_id uuid,pipeline_job_id uuid,
      status text,run_id text,created_at timestamptz default now(),job_type text default 'pipeline_run',
      started_at timestamptz default now()-interval '2 hours',completed_at timestamptz default now()+interval '1 hour');
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),metadata jsonb,
      billing_item_id uuid,estimated_cost_usd numeric,rate_card_estimate_usd numeric);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb,created_at timestamptz default now());
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_media_execution_authorizations(id uuid primary key, actor_id uuid,project_id text,stage text,status text,authoring_revision text,metadata jsonb);
    create table morpheuswire_media_item_charges(id uuid primary key,authorization_id uuid,user_id uuid,project_id text,item_id text,
      input_hash text,provider text,model text,stage text,status text,lease_token uuid,max_cost_usd numeric,actual_cost_usd numeric,reserved_credits numeric default 0,settled_credits numeric default 0,
      metadata jsonb,provider_request_id text,artifact_content_hash text,usage_job_id uuid,updated_at timestamptz default now());
    create table morpheuswire_credit_transactions(id uuid primary key,user_id uuid,reference_id uuid,credits integer,metadata jsonb);
    create table morpheuswire_wallets(user_id uuid primary key,balance_credits integer);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;
    -- Model the hosted default-ACL trap, rather than relying on clean defaults.
    alter default privileges in schema public grant all on tables to service_role;
    alter default privileges in schema public grant execute on functions to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query('insert into morpheuswire_wallets values ($1,999)',[owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql',
    '20260905151500_ms_attempt_diagnostics.sql','20260905160000_ms_clip_acceptance.sql',
    '20260905170000_ms_production_runs.sql','20260905181000_ms_media_wallet_bindings.sql','20260905183000_ms_paid_recovery_claim.sql',
    '20260905190000_ms_media_contract_acceptance.sql','20260907040000_ms_media_usage_attribution.sql']) await migration(file);
  for(const file of ['20260905184000_ms_owner_stop.sql','20260905200000_ms_reasoning_request_families.sql',
    '20260906220000_ms_reasoning_replacements.sql','20260906221000_ms_reasoning_replacement_reservation.sql',
    '20260906233000_ms_run_reasoning_purpose_caps.sql','20260907041000_ms_original_media_usage_lineage.sql',
    '20260907042000_ms_media_creation_usage.sql','20260907043000_ms_observer_affordability.sql',
    '20260907053000_ms_observer_replacement_commitment.sql','20260907058000_ms_clip_director_rewrite_commitment.sql']) await migration(file);
  await migration('20260906230000_ms_av_observation_usage.sql');
  await db.exec("create unique index mw_production_av_source_once on morpheuswire_av_observation_authorizations(run_id,request_profile_id) where approval->>'format'='ms.production_av_authorization/v1'");
  await migration('20260907060000_ms_av_input_failure_recovery.sql');
  await migration('20260907063000_ms_full_av_commitment.sql');
  await migration('20260907064000_ms_reserved_av_capacity.sql');
  await db.exec('create table morpheuswire_machine_look_verdicts(id uuid primary key)');
  await migration('20260911055406_ms_spend_authorization_with_legacy_caps.sql');
  await migration('20260911070000_ms_spend_plan_classification.sql');
  await migration('20260911180000_ms_current_spend_repair_contract.sql');
  await migration('20260913052829_align_current_spend_duration_contract.sql');
  await migration('20260913055133_ms_director_contract_repair.sql');
  await migration('20260913063802_ms_shared_director_repair_admission.sql');
  await db.exec('set role service_role');
});
after(async()=>{await db.close();});

async function rewriteFixture() {
  const f=await fresh({category:'video',overrides:{authorized_micro_usd:7000000,repair_hold_micro_usd:500000}});
  const allocation=await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_director_request',reasoning(f));await beginDirector(f);
  const provider=randomUUID();
  await rpc('record_production_receipt',[f.run,owner,f.director,sha,provider,
    {provider:'xai',model:'grok-test',operation:'responses',request_id:provider,response_digest:sha}]);
  const output=await asset(f.project);
  await db.query("update morpheuswire_project_assets set metadata=jsonb_set(metadata,'{role}','\"observation\"') where id=$1",[output.artifact_id]);
  await rpc('record_production_response',[f.run,owner,f.director,sha,provider,output]);
  await rpc('settle_director_request',[f.run,owner,f.director,1000,0,'delivered',output.artifact_id,
    {request_id:provider,status:'succeeded',response_digest:sha,actual_micro_usd:1000,actual_generated_ms:0},
    {input_tokens:100,output_tokens:10,cost_in_usd_ticks:10000000}]);
  await db.query(`insert into morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,status)
    values($1,$2,$3,$4,$5,'ready')`,[f.run,f.project,owner,{review_policy:'automatic_clear',authoring_revision:'story-v1'},f.input]);
  await rpc('ensure_observer_commitment',f.ensure);
  await db.exec('reset role');
  const successor=(await db.query("select extensions.uuid_generate_v5($1,'renderer-prompt-repair/v1') id",[f.director])).rows[0].id;
  await db.exec('set role service_role');
  const input={format:'morpheus.video_director_input/v2',task_json:JSON.stringify({CALL:{decision_id:'direction_'+successor},
    EXECUTION:{compiler_feedback:{format:'ms.renderer_prompt_repair/v1',actor:'machine',previous_attempt_id:f.director,
      previous_decision_reference:output,measurement:'Prompt has 4590 Unicode characters; profile permits 4096.'}}})};
  const raw=JSON.stringify(input),ref=await asset(f.project),hash=createHash('sha256').update(raw).digest('hex');
  await db.query('update morpheuswire_project_assets set checksum_sha256=$2 where id=$1',[ref.artifact_id,hash]);ref.sha256=hash;
  return {f,allocation,successor,args:[f.run,owner,f.director,successor,ref,raw,f.job,f.fence,1]};
}

test('settled clip direction can rewrite against one unchanged observation hold and reserve once',async()=>{
  const {f,allocation,successor,args}=await rewriteFixture(),before=await facts(f);
  const binding=await rpc('bind_clip_director_rewrite',args);
  assert.equal(binding.actor,'machine');assert.equal(binding.commitment_id,allocation.id);
  assert.deepEqual(await facts(f),before);
  assert.deepEqual(await rpc('bind_clip_director_rewrite',args),binding);
  const reserve=reasoning(f);reserve[2]=successor;reserve[5]=true;reserve[11]='contract_repair';
  await rpc('reserve_director_request',reserve);
  const after=await facts(f);assert.equal(after.budget.held_micro_usd,before.budget.held_micro_usd+10000);
  assert.deepEqual(after.allocations,before.allocations);
  await rpc('reserve_director_request',reserve);assert.deepEqual(await facts(f),after);
  assert.equal((await rpc('begin_director_request',[f.run,owner,successor,f.job,f.fence,1,sha])).may_submit,true);
  await rpc('reserve_media_request',media(f));
  assert.deepEqual((await facts(f)).allocations,before.allocations);
});

for(const kind of ['fence','owner','identity','input','purchased','unsettled','policy'])
test('rewrite binding rejects '+kind+' without changing money or paid records',async()=>{
  const {f,args}=await rewriteFixture();
  if(kind==='fence')args[7]=randomUUID();
  if(kind==='owner')args[1]=other;
  if(kind==='identity')args[3]=randomUUID();
  if(kind==='input')args[5]='{}';
  if(kind==='purchased')await rpc('reserve_media_request',media(f));
  if(kind==='unsettled') {await db.exec('reset role');await db.query('delete from morpheuswire_token_usage where id=$1',[f.director]);await db.exec('set role service_role');}
  if(kind==='policy')await db.query("update morpheuswire_production_runs set context=jsonb_set(context,'{review_policy}','\"human_every_clip\"') where run_id=$1",[f.run]);
  const before=await facts(f);
  await assert.rejects(rpc('bind_clip_director_rewrite',args),/production_/);
  assert.deepEqual(await facts(f),before);
});

const tariff={revision:'tariff-v1',provider:'xai',model:'grok-test',operation:'responses',recorded_at:'2026-09-06T00:00:00Z',
  fixed_micro_usd:0,surcharge_basis_points:0,fees_and_taxes_included:false,additional_max_micro_usd:1000,
  maximum_micro_usd:10000,meters:[{name:'input_tokens',maximum_quantity:2000,micro_usd_per_unit:4,units_per_price:1},
    {name:'output_tokens',maximum_quantity:100,micro_usd_per_unit:10,units_per_price:1}]};
async function asset(project) {
  const id=randomUUID(),key=project+'/ms/production/manifest/'+id+'/'+sha;
  await db.query(`insert into morpheuswire_project_assets(id,project_id,asset_kind,checksum_sha256,byte_size,storage_bucket,
    storage_object_path,content_type,metadata) values($1,$2,'ms_artifact',$3,10,'assets',$4,'application/json',$5)`,
    [id,project,sha,key,{role:'manifest',namespace:'production'}]);
  return {artifact_id:id,sha256:sha,media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
async function fresh({category='image',overrides={},slot=true,repair=false,purpose='normal',current=false}={}) {
  const f={run:randomUUID(),director:randomUUID(),media:randomUUID(),observer:randomUUID(),job:randomUUID(),usage:randomUUID(),
    fence:randomUUID(),category,repair,purpose,target:'target-1'};
  f.project='observation-'+f.run;f.stage=category==='image'?'frames':'clips';
  const job=category==='image'?'frame_generation':'video_generation';
  await db.query('insert into user_projects values($1,$2)',[f.project,owner]);
  await db.query(`insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,payload)
    values($1,$2,$3,$4,'running',$5)`,[f.job,f.project,owner,job,{ms_director:{mode:'ms.director',run_id:f.run},ms_director_usage_job_id:f.usage}]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id,created_at,started_at,completed_at)
    values($1,$2,$3,$4,'running',$5,now()-interval '1 minute',now()-interval '1 minute',null)`,[f.usage,f.project,owner,f.job,job]);
  await db.query(`insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 hour')`,[f.project,f.fence,f.job]);
  await rpc('create_production_budget',[f.run,f.project,owner,{...(current?currentPlan:plan),...overrides},revision]);
  f.input=await asset(f.project);
  if(slot) await addSlot(f);
  f.ensure=[f.run,owner,f.stage,f.target,f.director,f.media,f.observer,revision,tariff,repair,purpose,f.job,f.fence,1,repair,purpose];
  return f;
}
async function addSlot(f) {
  if(f.stage==='frames') {
    await db.query('insert into morpheuswire_production_frame_lanes values($1,$2,$3,$4)',[f.run,f.input,revision,'human_every_frame']);
    await db.query('insert into morpheuswire_production_frame_slots values($1,$2,1,$3,$4,null)',[f.run,f.target,'scene-1',sha]);
  } else {
    await db.query('insert into morpheuswire_production_clip_lanes values($1,$2,$3,$4)',[f.run,f.input,revision,'human_every_clip']);
    await db.query('insert into morpheuswire_production_clip_slots values($1,$2,1,$3,$4,$5,null)',[f.run,f.target,'scene-1',sha,[]]);
  }
}
function reasoning(f,kind='director') {return [f.run,owner,f[kind],f.target+':'+kind,'agent',f.repair,sha,tariff,revision,10000,0,f.purpose,f.input,f.usage];}
function media(f) {return [f.run,owner,f.media,f.target,f.category,f.repair,sha,
  {revision:'tariff-v1',provider:'replicate',model:'synthetic',operation:f.category,maximum_micro_usd:15000,
    meters:[{name:'output',maximum_quantity:1,micro_usd_per_unit:15000,units_per_price:1}]},
  revision,15000,f.category==='video'?1000:0,'normal',f.input,f.usage,f.job,f.fence,1];}
async function facts(f) {
  return (await db.query(`select to_jsonb(b) budget,
    (select coalesce(jsonb_agg(to_jsonb(a) order by a.id),'[]') from morpheuswire_production_attempts a where a.run_id=b.id) attempts,
    (select coalesce(jsonb_agg(to_jsonb(c) order by c.id),'[]') from morpheuswire_observer_commitments c where c.run_id=b.id) allocations
    from morpheuswire_production_budgets b where b.id=$1`,[f.run])).rows[0];
}
async function automaticVideo(overrides={}) {
  const f=await fresh({category:'video',overrides:{authorized_micro_usd:7000000,...overrides}});
  await db.query(`insert into morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,status)
    values($1,$2,$3,$4,$5,'ready')`,[f.run,f.project,owner,{review_policy:'automatic_clear'},f.input]);
  return f;
}

test('automatic video earmarks full AV money and its call before direction, with idempotent replay',async()=>{
  const f=await automaticVideo(),first=await rpc('ensure_observer_commitment',f.ensure),before=await facts(f);
  assert.equal(before.budget.held_micro_usd,5810000);assert.equal(before.budget.counters.agent_call_cap,2);
  assert.equal(before.attempts.length,0);
  assert.deepEqual(await rpc('ensure_observer_commitment',f.ensure),first);assert.deepEqual(await facts(f),before);
  await rpc('reserve_director_request',reasoning(f));await rpc('reserve_media_request',media(f));
  // $7 total authorization covers the existing $5.8 AV earmark, not two copies.
  await rpc('require_production_av_capacity',[f.run,owner,f.media,f.job,f.fence,1]);
  await assert.rejects(rpc('require_production_av_capacity',[f.run,owner,f.media,f.job,randomUUID(),1]),/fence/);
});

for(const [name,overrides] of [['total money',{authorized_micro_usd:5819999}],
    ['normal partition',{authorized_micro_usd:7000000,repair_hold_micro_usd:1180001}],
    ['agent calls',{agent_call_cap:2}]])
test('full AV '+name+' failure rolls back every earmark before a paid request',async()=>{
  const f=await automaticVideo(overrides),before=await facts(f);
  await assert.rejects(rpc('ensure_observer_commitment',f.ensure),/observer_funding_required|observer_call_capacity_required/);
  assert.deepEqual(await facts(f),before);
  assert.equal((await db.query('select count(*) n from morpheuswire_av_commitments where run_id=$1',[f.run])).rows[0].n,0);
});

test('automatic video cannot bypass the full AV earmark at reservation',async()=>{
  const f=await automaticVideo(),before=await facts(f);
  await assert.rejects(rpc('reserve_media_request',media(f)),/observer_funding_required|observer_commitment_required/);
  assert.deepEqual(await facts(f),before);
});

test('Stop releases unsubmitted full AV hold once and retains both holds after video POST',async()=>{
  const unpaid=await automaticVideo();await rpc('ensure_observer_commitment',unpaid.ensure);
  await stop(unpaid);const stopped=await facts(unpaid);
  assert.equal(stopped.budget.held_micro_usd,0);assert.equal(stopped.budget.counters.agent_call_cap,0);
  await stop(unpaid);assert.deepEqual(await facts(unpaid),stopped);
  const paid=await automaticVideo();await rpc('ensure_observer_commitment',paid.ensure);
  await rpc('reserve_media_request',media(paid));await walletFor(paid);
  await rpc('begin_media_request',[paid.run,owner,paid.media,paid.job,paid.fence,1,sha]);
  const before=await facts(paid);await stop(paid);assert.deepEqual((await facts(paid)).budget,before.budget);
  assert.equal((await db.query('select state from morpheuswire_av_commitments where media_attempt_id=$1',[paid.media])).rows[0].state,'held');
});

test('full AV private helper and direct DML cannot allocate or release budget',async()=>{
  assert.equal((await db.query("select has_function_privilege('service_role','morpheuswire_ensure_full_av_commitment(uuid)','execute') allowed")).rows[0].allowed,false);
  assert.equal((await db.query("select has_table_privilege('service_role','morpheuswire_av_commitments','insert,update,delete') allowed")).rows[0].allowed,false);
});

test('full AV redemption exchanges its hold atomically, rolls back failure, and replays without growth',async()=>{
  const f=await automaticVideo();await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_media_request',media(f));await walletFor(f);
  await rpc('begin_media_request',[f.run,owner,f.media,f.job,f.fence,1,sha]);
  async function document(value,role='manifest',mime='application/json',checksum=null) {
    const ref=await asset(f.project),body=JSON.stringify(value),digest=checksum||createHash('sha256').update(body).digest('hex');
    const path=f.project+'/ms/production/'+role+'/'+ref.artifact_id+'/'+digest;
    await db.query('update morpheuswire_project_assets set checksum_sha256=$2,storage_object_path=$3,content_type=$4,metadata=$5,byte_size=$6 where id=$1',
      [ref.artifact_id,digest,path,mime,{role,namespace:'production'},Buffer.byteLength(body)]);
    return {artifact_id:ref.artifact_id,sha256:digest,media_type:mime,durable_uri:'supabase://assets/'+path};
  }
  const source=await document({},'clip','video/mp4');
  // Synthetic settled source: this test exercises the AV allocation transaction,
  // not provider output or the already separately tested media settlement RPC.
  await db.query("update morpheuswire_production_attempts set status='complete',outcome='delivered',actual_micro_usd=0,artifact_id=$2,provider_request_id=$3 where id=$1",
    [f.media,source.artifact_id,randomUUID()]);
  const evidenceSHA='dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8';
  const evidence=await document({},'manifest','application/json',evidenceSHA);
  const authority={format:'ms.production_av_authorization/v1',project_id:f.project,owner_user_id:owner,run_id:f.run,
    source_reference:source,request_reference:f.input,director_input_reference:f.input,
    request_profile_ids:['gemini31_av_24fps_v1'],actor:'machine',policy:'automatic_clear',reviewer_user_id:null,
    automatic_acceptance:false,evidence_sha256:evidenceSHA,evidence_reference:evidence,revision_stamp:revision,recorded_at:'2026-09-07'};
  const approval=await document(authority),audit=randomUUID();
  const price={revision:'tariff-v1',recorded_at:'2026-09-07',provider:'replicate',model:'google/gemini-3.1-pro',operation:'av_observation',
    fixed_micro_usd:0,surcharge_basis_points:0,fees_and_taxes_included:false,additional_max_micro_usd:426048,maximum_micro_usd:5800000,
    meters:[{name:'input_tokens',micro_usd_per_unit:4,units_per_price:1,maximum_quantity:1048576},
      {name:'output_tokens',micro_usd_per_unit:18,units_per_price:1,maximum_quantity:65536}]};
  const args=[f.run,owner,audit,source.artifact_id+':av_audit',sha,price,revision,f.input,f.usage,approval,JSON.stringify(authority)];
  const before=await facts(f),bad=[...args];bad[4]='wrong';
  await assert.rejects(rpc('reserve_production_av_observation',bad),/production_|constraint/);
  assert.deepEqual(await facts(f),before);
  assert.equal((await db.query('select state from morpheuswire_av_commitments where media_attempt_id=$1',[f.media])).rows[0].state,'held');
  const reserved=await rpc('reserve_production_av_observation',args),after=await facts(f);
  assert.equal(after.budget.held_micro_usd,before.budget.held_micro_usd);
  assert.deepEqual(after.budget.counters,before.budget.counters);
  assert.equal((await db.query('select state from morpheuswire_av_commitments where media_attempt_id=$1',[f.media])).rows[0].state,'redeemed');
  assert.deepEqual(await rpc('reserve_production_av_observation',args),reserved);assert.deepEqual(await facts(f),after);
});
async function stop(f) {
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[f.job]);
  return rpc('stop_unsubmitted_production',[f.run,owner,f.job,f.fence,1]);
}
async function beginDirector(f) {return rpc('begin_director_request',[f.run,owner,f.director,f.job,f.fence,1,sha]);}
async function walletFor(f) {
  const authorization=randomUUID(),wallet=randomUUID(),token=randomUUID();
  await db.query(`insert into morpheuswire_media_execution_authorizations values($1,$2,$3,$4,'authorized','story-v1',$5)`,
    [authorization,owner,f.project,f.stage,{mode:'ms.director',production_run_id:f.run,budget_revision:revision.budget_revision}]);
  await db.query(`insert into morpheuswire_media_item_charges(id,authorization_id,user_id,project_id,item_id,input_hash,
    provider,model,stage,status,lease_token,max_cost_usd,metadata,usage_job_id)
    values($1,$2,$3,$4,$5,$6,'replicate','synthetic',$7,'reserved',$8,0.015,$9,$10)`,
    [wallet,authorization,owner,f.project,f.target,sha,f.stage,token,{mode:'ms.director',production_attempt_id:f.media,
      production_run_id:f.run,budget_revision:revision.budget_revision,authoring_revision:'story-v1'},f.usage]);
  await rpc('bind_production_media_wallet',[f.run,owner,f.media,wallet,token]);
}

for(const [name,overrides,error] of [
  ['money',{authorized_micro_usd:19999},/observer_funding_required/],
  ['normal repair partition',{authorized_micro_usd:30000,repair_hold_micro_usd:10001},/observer_funding_required/],
  ['agent slots',{agent_call_cap:1},/observer_call_capacity_required/],
]) test('pre-direction allocation refuses insufficient '+name+' atomically',async()=>{
  const f=await fresh({overrides}),before=await facts(f);
  await assert.rejects(rpc('ensure_observer_commitment',f.ensure),error);
  assert.deepEqual(await facts(f),before);
});

for(const category of ['image','video']) test(category+' allocation survives cold replay and redeems exactly once',async()=>{
  const f=await fresh({category}),allocation=await rpc('ensure_observer_commitment',f.ensure);
  assert.equal(allocation.state,'held');assert.equal((await facts(f)).budget.held_micro_usd,10000);
  assert.equal((await facts(f)).budget.counters.agent_call_cap,1);
  assert.deepEqual(await rpc('ensure_observer_commitment',[...f.ensure]),allocation);
  await rpc('reserve_director_request',reasoning(f));await rpc('reserve_media_request',media(f));
  const before=await facts(f);assert.equal(before.budget.held_micro_usd,35000);assert.equal(before.budget.counters.agent_call_cap,2);
  const observed=await rpc('reserve_director_request',reasoning(f,'observer'));
  const after=await facts(f);assert.equal(after.allocations[0].state,'redeemed');
  assert.equal(after.budget.held_micro_usd,before.budget.held_micro_usd);assert.deepEqual(after.budget.counters,before.budget.counters);
  assert.deepEqual(await rpc('reserve_director_request',reasoning(f,'observer')),observed);
  assert.deepEqual(await facts(f),after);
});

for(const kind of ['director','media']) test('authored '+kind+' cannot reserve without an observation allocation',async()=>{
  const f=await fresh(),before=await facts(f);
  await assert.rejects(rpc(kind==='director'?'reserve_director_request':'reserve_media_request',kind==='director'?reasoning(f):media(f)),/observer_commitment_required/);
  assert.deepEqual(await facts(f),before);
});

for(const [name,index,value] of [
  ['owner',1,other],['fence',12,randomUUID()],['version',13,2],['stage',2,'clips'],['target',3,'missing'],
  ['revision',7,{...revision,story_revision:'wrong'}],['duplicate attempt',5,null],
]) test('allocation rejects '+name+' before a hold',async()=>{
  const f=await fresh(),args=[...f.ensure];args[index]=name==='duplicate attempt'?f.director:value;
  const before=await facts(f);await assert.rejects(rpc('ensure_observer_commitment',args),/production_/);assert.deepEqual(await facts(f),before);
});

for(const alter of [t=>t.maximum_micro_usd=9999,t=>t.meters[1].name='input_tokens',t=>t.meters[0].units_per_price=0,
  t=>delete t.additional_max_micro_usd,t=>t.meters[0].maximum_quantity=0,t=>t.meters.push({...t.meters[0]})])
  test('tariff quantities, fees and arithmetic must justify the exact earmark',async()=>{
    const f=await fresh(),args=[...f.ensure],t=structuredClone(tariff);alter(t);args[8]=t;
    const before=await facts(f);await assert.rejects(rpc('ensure_observer_commitment',args),/observer_tariff_required/);assert.deepEqual(await facts(f),before);
  });

test('redeeming with invalid usage rolls the allocation and all budget changes back',async()=>{
  const f=await fresh();await rpc('ensure_observer_commitment',f.ensure);
  const before=await facts(f),args=reasoning(f,'observer');args[13]=randomUUID();
  await assert.rejects(rpc('reserve_director_request',args),/director_usage_job_forbidden/);assert.deepEqual(await facts(f),before);
  await rpc('reserve_director_request',reasoning(f,'observer'));
});

test('conflicting redemption cannot lower money, alter purpose or consume the original allocation',async()=>{
  const f=await fresh();await rpc('ensure_observer_commitment',f.ensure);const before=await facts(f);
  for(const [index,value] of [[3,'other:observer'],[5,true],[9,1],[11,'contract_repair'],[8,{...revision,board_revision:'stale'}]]) {
    const args=reasoning(f,'observer');args[index]=value;
    await assert.rejects(rpc('reserve_director_request',args),/observer_commitment_conflict/);assert.deepEqual(await facts(f),before);
  }
});

test('Stop before any submission releases the earmark and cancels reserved direction once',async()=>{
  const f=await fresh();await rpc('ensure_observer_commitment',f.ensure);await rpc('reserve_director_request',reasoning(f));
  const result=await stop(f),after=await facts(f);
  assert.equal(result.released_observer_commitment_ids.length,1);assert.equal(after.budget.held_micro_usd,0);
  assert.equal(after.budget.counters.agent_call_cap,0);assert.equal(after.allocations[0].state,'canceled');
  await stop(f);assert.deepEqual(await facts(f),after);
});

test('Stop after buying direction releases only future observation and preserves the paid request',async()=>{
  const f=await fresh();await rpc('ensure_observer_commitment',f.ensure);await rpc('reserve_director_request',reasoning(f));
  assert.equal((await beginDirector(f)).may_submit,true);
  const before=await facts(f),result=await stop(f),after=await facts(f);
  assert.equal(result.released_observer_commitment_ids.length,1);assert.equal(after.allocations[0].state,'canceled');
  assert.equal(after.budget.held_micro_usd,before.budget.held_micro_usd-10000);assert.deepEqual(after.attempts,before.attempts);
  assert.equal((await beginDirector(f)).may_submit,false);
});

test('Stop of a redeemed unsubmitted observer never subtracts its allocation twice',async()=>{
  const f=await fresh();await rpc('ensure_observer_commitment',f.ensure);await rpc('reserve_director_request',reasoning(f,'observer'));
  await stop(f);const after=await facts(f);assert.equal(after.budget.held_micro_usd,0);assert.equal(after.budget.counters.agent_call_cap,0);
  assert.equal(after.allocations[0].state,'canceled');await stop(f);assert.deepEqual(await facts(f),after);
});

for(const category of ['image','video']) test(category+' POST preserves observation earmark through Stop and cold redemption',async()=>{
  const f=await fresh({category});await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_media_request',media(f));await walletFor(f);
  assert.equal((await rpc('begin_media_request',[f.run,owner,f.media,f.job,f.fence,1,sha])).may_submit,true);
  const before=await facts(f);await stop(f);const after=await facts(f);
  assert.deepEqual(after.budget,before.budget);assert.equal(after.allocations[0].state,'held');assert.deepEqual(after.attempts,before.attempts);
  await rpc('reserve_director_request',reasoning(f,'observer'));
  assert.equal((await facts(f)).budget.held_micro_usd,before.budget.held_micro_usd);
});

test('stopped unsubmitted media can resume with a new immutable ID and one fresh observer allocation',async()=>{
  const f=await fresh();await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_director_request',reasoning(f));await beginDirector(f);
  await rpc('reserve_media_request',media(f));await stop(f);
  const after=await facts(f);assert.equal(after.allocations[0].state,'canceled');assert.equal(after.budget.held_micro_usd,10000);
  f.media=randomUUID();f.ensure[5]=f.media;
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=false where id=$1',[f.job]);
  await rpc('ensure_observer_commitment',f.ensure);await rpc('reserve_media_request',media(f));
  const resumed=await facts(f);assert.equal(resumed.allocations.length,2);assert.equal(resumed.budget.held_micro_usd,35000);
  assert.equal(resumed.budget.counters.agent_call_cap,2);
});

test('sequential duplicate calls model a lost reply without a duplicate allocation',async()=>{
  const f=await fresh();const results=await Promise.all([rpc('ensure_observer_commitment',f.ensure),rpc('ensure_observer_commitment',f.ensure)]);
  assert.deepEqual(results[0],results[1]);assert.equal((await facts(f)).allocations.length,1);
});

test('held observation slots count against every other agent reservation',async()=>{
  const f=await fresh({overrides:{agent_call_cap:2}});await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_director_request',reasoning(f));const before=await facts(f);
  const args=reasoning(f);args[2]=randomUUID();args[3]='unrelated:owner';
  await assert.rejects(rpc('reserve_director_request',args),/production_attempt_or_duration_limit/);assert.deepEqual(await facts(f),before);
  await rpc('reserve_director_request',reasoning(f,'observer'));
});

test('repair allocation honors the run-wide purpose cap across unrelated target IDs',async()=>{
  const f=await fresh({repair:true,purpose:'contract_repair',overrides:{contract_repair_call_cap:2}});
  await rpc('ensure_observer_commitment',f.ensure);await rpc('reserve_director_request',reasoning(f));
  const args=reasoning(f);args[2]=randomUUID();args[3]='unrelated:owner';const before=await facts(f);
  await assert.rejects(rpc('reserve_director_request',args),/observer_purpose_capacity_required/);assert.deepEqual(await facts(f),before);
  await rpc('reserve_director_request',reasoning(f,'observer'));
});

test('old paid direction and observer replay do not acquire new holds',async()=>{
  const f=await fresh({slot:false});await rpc('reserve_director_request',reasoning(f));await beginDirector(f);
  await rpc('reserve_director_request',reasoning(f,'observer'));await addSlot(f);
  const before=await facts(f);assert.equal(before.allocations.length,0);
  await rpc('reserve_director_request',reasoning(f));await rpc('reserve_director_request',reasoning(f,'observer'));
  assert.equal((await beginDirector(f)).may_submit,false);assert.deepEqual(await facts(f),before);
});

test('old reserved direction requires funding before its first POST, while no-lane canaries remain unchanged',async()=>{
  const f=await fresh({slot:false});await rpc('reserve_director_request',reasoning(f));await addSlot(f);
  const before=await facts(f);await assert.rejects(beginDirector(f),/observer_commitment_required/);assert.deepEqual(await facts(f),before);
  await rpc('ensure_observer_commitment',f.ensure);assert.equal((await beginDirector(f)).may_submit,true);
  const canary=await fresh({slot:false});await rpc('reserve_director_request',reasoning(canary));assert.equal((await beginDirector(canary)).may_submit,true);
});

test('private cores and allocation DML cannot bypass public financial guards',async()=>{
  const rows=(await db.query(`select proname,has_function_privilege('service_role',oid,'execute') allowed from pg_proc
    where proname in ('morpheuswire_reserve_director_before_observer_commitment','morpheuswire_stop_before_observer_commitment')`)).rows;
  assert.equal(rows.length,2);assert.ok(rows.every(r=>!r.allowed));
  assert.equal((await db.query("select has_table_privilege('service_role','morpheuswire_observer_commitments','insert,update,delete') allowed")).rows[0].allowed,false);
});

test('repair direction and ordinary observation consume their exact separate funding partitions',async()=>{
  const f=await fresh({overrides:{authorized_micro_usd:20000,repair_hold_micro_usd:10000}});
  f.ensure[14]=true;f.ensure[15]='contract_repair';
  await rpc('ensure_observer_commitment',f.ensure);
  const args=reasoning(f);args[5]=true;args[11]='contract_repair';
  await rpc('reserve_director_request',args);await rpc('reserve_director_request',reasoning(f,'observer'));
  const snapshot=await facts(f);
  assert.equal(snapshot.budget.held_micro_usd,20000);assert.equal(snapshot.budget.normal_held_micro_usd,10000);
  assert.equal(snapshot.budget.counters.agent_call_cap,2);
});

test('an existing foreign director cannot suppress the predictive extra call maximum',async()=>{
  const f=await fresh(),otherRun=await fresh({slot:false});await rpc('reserve_director_request',reasoning(otherRun));
  f.ensure[4]=otherRun.director;const before=await facts(f);
  await assert.rejects(rpc('ensure_observer_commitment',f.ensure),/observer_commitment_conflict/);assert.deepEqual(await facts(f),before);
});

for(const field of ['director','media','tariff','purpose']) test('held allocation exact replay rejects changed '+field,async()=>{
  const f=await fresh();await rpc('ensure_observer_commitment',f.ensure);const before=await facts(f),args=[...f.ensure];
  if(field==='director')args[4]=randomUUID();else if(field==='media')args[5]=randomUUID();
  else if(field==='tariff')args[8]={...tariff,maximum_micro_usd:1};else args[9]=true;
  await assert.rejects(rpc('ensure_observer_commitment',args),/observer_commitment_conflict/);assert.deepEqual(await facts(f),before);
});

for(const kind of ['wrong run','wrong mode','stopped','expired']) test('new allocation requires an exact live '+kind+' claim',async()=>{
  const f=await fresh();
  if(kind==='expired')await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 minute' where project_id=$1",[f.project]);
  else if(kind==='stopped')await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[f.job]);
  else await db.query('update morpheuswire_pipeline_jobs set payload=$2 where id=$1',
    [f.job,{ms_director:{mode:kind==='wrong mode'?'legacy':'ms.director',run_id:kind==='wrong run'?randomUUID():f.run}}]);
  const before=await facts(f);await assert.rejects(rpc('ensure_observer_commitment',f.ensure),/production_/);assert.deepEqual(await facts(f),before);
});

test('earmark creates no fake request, usage event, outbox dispatch or wallet charge',async()=>{
  const f=await fresh();
  async function counts(){return (await db.query(`select (select count(*) from morpheuswire_token_usage) usage,
    (select count(*) from morpheuswire_outbox_events) outbox,(select count(*) from morpheuswire_media_item_charges) wallets,
    (select count(*) from morpheuswire_credit_transactions) credits`)).rows[0];}
  const before=await counts();await rpc('ensure_observer_commitment',f.ensure);
  assert.deepEqual(await counts(),before);assert.deepEqual((await facts(f)).attempts,[]);
});


async function replacementCommitment() {
  const f=await fresh({overrides:{repair_hold_micro_usd:500000}});
  const allocation=await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_director_request',reasoning(f)); await beginDirector(f);
  await rpc('record_production_receipt',[f.run,owner,f.director,sha,f.director,
    {provider:'xai',model:'grok-test',operation:'responses',request_id:f.director,response_digest:sha}]);
  const replacement=randomUUID();
  await db.exec('reset role');
  await db.query("insert into morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,status) values($1,$2,$3,'{}',$4,'ready')",[f.run,f.project,owner,f.input]);
  await db.query(`insert into morpheuswire_reasoning_replacements(authorization_id,run_id,project_id,owner_user_id,
    original_attempt_id,replacement_attempt_id,context_version,revision_stamp,target_id,original_request_digest,
    original_provider_request_id,original_usage_job_id,original_maximum_micro_usd,reason,proof_reference,diagnostic_reference)
    values($1,$2,$3,$4,$5,$6,1,$7,$8,$9,'original-response',$10,10000,'Synthetic prior operator authorization',$11,$11)`,
    [randomUUID(),f.run,f.project,owner,f.director,replacement,revision,f.target+':director',sha,f.usage,f.input]);
  await db.exec('set role service_role');
  const args=[...f.ensure];args[4]=replacement;args[14]=true;args[15]='contract_repair';
  return {f,allocation,args};
}
test('authorized replacement transfers only unspent observer funding and keeps every paid fact',async()=>{
  const {f,allocation,args}=await replacementCommitment(),before=await facts(f);
  const result=await rpc('ensure_observer_commitment',args),after=await facts(f);
  assert.notEqual(result.id,allocation.id);assert.equal(result.director_attempt_id,args[4]);
  assert.equal(after.budget.held_micro_usd,before.budget.held_micro_usd);
  assert.deepEqual(after.budget.counters,before.budget.counters);assert.deepEqual(after.attempts,before.attempts);
  assert.equal(after.allocations.find(a=>a.id===allocation.id).cancellation.reason,'authorized_director_replacement');
  assert.deepEqual(await rpc('ensure_observer_commitment',args),result);
});
test('replacement cannot move observation funding once media is reserved',async()=>{
  const {f,args}=await replacementCommitment();await rpc('reserve_media_request',media(f));const before=await facts(f);
  await assert.rejects(rpc('ensure_observer_commitment',args),/observer_commitment_conflict/);
  assert.deepEqual(await facts(f),before);
});
test('replacement funding failure rolls back cancellation of its prior allocation',async()=>{
  const {f,args}=await replacementCommitment();
  await db.query("update morpheuswire_production_budgets set plan=jsonb_set(plan,'{agent_call_cap}','2') where id=$1",[f.run]);
  const before=await facts(f);await assert.rejects(rpc('ensure_observer_commitment',args),/observer_call_capacity_required/);
  assert.deepEqual(await facts(f),before);
});
test('an unapproved replacement cannot take over an observer allocation',async()=>{
  const {f,args}=await replacementCommitment();args[4]=randomUUID();const before=await facts(f);
  await assert.rejects(rpc('ensure_observer_commitment',args),/observer_commitment_conflict/);
  assert.deepEqual(await facts(f),before);
});

async function contractFixture(category='image',current=false,authorized=7000000) {
  const f=await fresh({category,current,overrides:{authorized_micro_usd:authorized,...(current?{}:{repair_hold_micro_usd:500000})}});
  const allocation=await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_director_request',reasoning(f));await beginDirector(f);
  const provider=randomUUID();
  await rpc('record_production_receipt',[f.run,owner,f.director,sha,provider,
    {provider:'xai',model:'grok-test',operation:'responses',request_id:provider,response_digest:sha}]);
  const output=await asset(f.project);
  await db.query("update morpheuswire_project_assets set metadata=jsonb_set(metadata,'{role}','\"observation\"') where id=$1",[output.artifact_id]);
  const rejected=category==='image'?{decision_summary:'a',result:{decision_summary:'b'}}:{envelope:{decision_summary:'a',result:{decision_summary:'b'}}};
  const rejectedRaw=JSON.stringify(rejected),rejectedHash=createHash('sha256').update(rejectedRaw).digest('hex');
  await db.query('update morpheuswire_project_assets set checksum_sha256=$2 where id=$1',[output.artifact_id,rejectedHash]);output.sha256=rejectedHash;
  await rpc('record_production_response',[f.run,owner,f.director,sha,provider,output]);
  await rpc('settle_director_request',[f.run,owner,f.director,1000,0,'delivered',output.artifact_id,
    {request_id:provider,status:'succeeded',response_digest:rejectedHash,actual_micro_usd:1000,actual_generated_ms:0},
    {input_tokens:100,output_tokens:10,cost_in_usd_ticks:10000000}]);
  await db.query(`insert into morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,status)
    values($1,$2,$3,$4,$5,'ready')`,[f.run,f.project,owner,{review_policy:'automatic_clear',authoring_revision:'story-v1'},f.input]);
  await rpc('ensure_observer_commitment',f.ensure);
  await db.exec('reset role');
  const successor=(await db.query("select extensions.uuid_generate_v5($1,'director-contract-repair/v1') id",[f.director])).rows[0].id;
  await db.exec('set role service_role');
  const input={format:category==='image'?'morpheus.director_input/v1':'morpheus.video_director_input/v2',task_json:JSON.stringify({CALL:{decision_id:'direction_'+successor},
    EXECUTION:{contract_feedback:{format:'ms.director_contract_repair/v1',actor:'machine',previous_attempt_id:f.director,
      previous_decision_reference:output,previous_decision_canonical:rejectedRaw,source_error:{system:'story_atom',code:'STALE_CONTEXT',pointer:'/decision_summary'}}}})};
  const raw=JSON.stringify(input),ref=await asset(f.project),hash=createHash('sha256').update(raw).digest('hex');
  await db.query('update morpheuswire_project_assets set checksum_sha256=$2 where id=$1',[ref.artifact_id,hash]);ref.sha256=hash;
  return {f,allocation,successor,args:[f.run,owner,f.director,successor,ref,raw,f.job,f.fence,1]};
}


for(const category of ['image','video']) test('contract repair '+category+' retains settled predecessor and one observer hold',async()=>{
  const {f,allocation,successor,args}=await contractFixture(category),before=await facts(f);
  const binding=await rpc('bind_director_contract_repair',args);
  assert.equal(binding.commitment_id,allocation.id);
  assert.deepEqual(await facts(f),before);
  assert.deepEqual(await rpc('bind_director_contract_repair',args),binding);
  const reserve=reasoning(f);reserve[2]=successor;reserve[5]=true;reserve[11]='contract_repair';
  await rpc('reserve_director_request',reserve);
  const paid=await facts(f);await rpc('reserve_director_request',reserve);
  assert.deepEqual(await facts(f),paid);assert.deepEqual(paid.allocations,before.allocations);
  assert.equal((await rpc('begin_director_request',[f.run,owner,successor,f.job,f.fence,1,sha])).may_submit,true);
});
for(const kind of ['fence','owner','identity','input','purchased','unsettled','policy'])
test('contract repair rejects '+kind,async()=>{
  const {f,args}=await contractFixture();
  if(kind==='fence')args[7]=randomUUID();
  if(kind==='owner')args[1]=other;
  if(kind==='identity')args[3]=randomUUID();
  if(kind==='input')args[5]='{}';
  if(kind==='purchased')await rpc('reserve_media_request',media(f));
  if(kind==='unsettled'){await db.exec('reset role');await db.query('delete from morpheuswire_token_usage where id=$1',[f.director]);await db.exec('set role service_role');}
  if(kind==='policy')await db.query("update morpheuswire_production_runs set context=jsonb_set(context,'{review_policy}','\"human_every_clip\"') where run_id=$1",[f.run]);
  const before=await facts(f);await assert.rejects(rpc('bind_director_contract_repair',args),/production_/);
  assert.deepEqual(await facts(f),before);
});

test('contract repair rejects exhausted shared repair allowance',async()=>{
  const {f,args,allocation}=await contractFixture();
  await db.query("update morpheuswire_production_budgets set plan=jsonb_set(plan,'{contract_repair_call_cap}','0') where id=$1",[f.run]);
  await assert.rejects(rpc('bind_director_contract_repair',args),/production_rewrite_retry_limit/);
});

async function nextMixedRepair(f,predecessor,kind) {
  const paid=(await db.query('select * from morpheuswire_production_attempts where id=$1',[predecessor])).rows[0];
  const outputRow=(await db.query('select * from morpheuswire_project_assets where id=$1',[paid.artifact_id])).rows[0];
  const output={artifact_id:outputRow.id,sha256:outputRow.checksum_sha256,media_type:outputRow.content_type,
    durable_uri:'supabase://'+outputRow.storage_bucket+'/'+outputRow.storage_object_path};
  await db.exec('reset role');
  const successor=(await db.query('select extensions.uuid_generate_v5($1,$2) id',[predecessor,kind==='summary'?'director-contract-repair/v1':'renderer-prompt-repair/v1'])).rows[0].id;
  await db.exec('set role service_role');
  const rejected={envelope:{decision_summary:'a',result:{decision_summary:'b'}}};
  const feedback=kind==='summary'?{contract_feedback:{format:'ms.director_contract_repair/v1',actor:'machine',previous_attempt_id:predecessor,
    previous_decision_reference:output,previous_decision_canonical:JSON.stringify(rejected),
    source_error:{system:'story_atom',code:'STALE_CONTEXT',pointer:'/decision_summary'}}}:
    {compiler_feedback:{format:'ms.renderer_prompt_repair/v1',actor:'machine',previous_attempt_id:predecessor,
      previous_decision_reference:output,measurement:'Prompt has 4590 Unicode characters; profile permits 4096.'}};
  const input={format:'morpheus.video_director_input/v2',task_json:JSON.stringify({CALL:{decision_id:'direction_'+successor},EXECUTION:feedback})};
  const raw=JSON.stringify(input),ref=await asset(f.project),hash=createHash('sha256').update(raw).digest('hex');
  await db.query('update morpheuswire_project_assets set checksum_sha256=$2 where id=$1',[ref.artifact_id,hash]);ref.sha256=hash;
  return {kind,successor,args:[f.run,owner,predecessor,successor,ref,raw,f.job,f.fence,1]};
}
const bindMixed=r=>rpc(r.kind==='summary'?'bind_director_contract_repair':'bind_clip_director_rewrite',r.args);
async function settleMixed(f,r,repair=true) {
  const reserve=reasoning(f);reserve[2]=r.successor;reserve[5]=repair;reserve[11]=repair?'contract_repair':'normal';reserve[12]=r.args[4];
  await rpc('reserve_director_request',reserve);
  await rpc('begin_director_request',[f.run,owner,r.successor,f.job,f.fence,1,sha]);
  const provider=randomUUID();
  await rpc('record_production_receipt',[f.run,owner,r.successor,sha,provider,
    {provider:'xai',model:'grok-test',operation:'responses',request_id:provider,response_digest:sha}]);
  const output=await asset(f.project),rejected={envelope:{decision_summary:'a',result:{decision_summary:'b'}}};
  const hash=createHash('sha256').update(JSON.stringify(rejected)).digest('hex');
  await db.query("update morpheuswire_project_assets set checksum_sha256=$2,metadata=jsonb_set(metadata,'{role}','\"observation\"') where id=$1",[output.artifact_id,hash]);output.sha256=hash;
  await rpc('record_production_response',[f.run,owner,r.successor,sha,provider,output]);
  await rpc('settle_director_request',[f.run,owner,r.successor,1000,0,'delivered',output.artifact_id,
    {request_id:provider,status:'succeeded',response_digest:hash,actual_micro_usd:1000,actual_generated_ms:0},
    {input_tokens:100,output_tokens:10,cost_in_usd_ticks:10000000}]);
}
async function bindingFacts(f) {
  return (await db.query(`select 'summary' kind,r.* from morpheuswire_director_contract_repairs r
    join morpheuswire_observer_commitments c on c.id=r.commitment_id where c.run_id=$1
    union all select 'renderer' kind,r.* from morpheuswire_clip_director_rewrites r
    join morpheuswire_observer_commitments c on c.id=r.commitment_id where c.run_id=$1 order by created_at,attempt_id`,[f.run])).rows;
}
for(const current of [false,true]) for(const first of ['summary','renderer'])
test(`${current?'current':'legacy'} ${first} first shares durable repair allowance across both orders and cold replays`,async()=>{
  const {f,allocation}=await contractFixture('video',current),original=(await facts(f)).attempts[0];
  const limit=current?3:2,repairs=[];
  let previous=f.director;
  for(let i=0;i<limit;i++) {
    const kind=i%2===0?first:(first==='summary'?'renderer':'summary');
    const r=await nextMixedRepair(f,previous,kind),binding=await bindMixed(r);
    assert.equal(binding.commitment_id,allocation.id);
    // Replay from serialized durable arguments, with no in-memory lineage cache.
    assert.deepEqual(await bindMixed(JSON.parse(JSON.stringify(r))),binding);
    await settleMixed(f,r);repairs.push(r);previous=r.successor;
  }
  const before=await facts(f),bindings=await bindingFacts(f);
  assert.ok(before.budget.committed_micro_usd+before.budget.held_micro_usd<before.budget.plan.authorized_micro_usd);
  for(const kind of ['summary','renderer']) {
    const excess=await nextMixedRepair(f,previous,kind);
    await assert.rejects(bindMixed(excess),/production_rewrite_retry_limit/);
    const bypass=reasoning(f);bypass[2]=excess.successor;bypass[5]=true;bypass[11]='contract_repair';bypass[12]=excess.args[4];
    await assert.rejects(rpc('reserve_director_request',bypass),/production_(observer_commitment_required|run_purpose_limit|target_attempt_limit)/);
  }
  assert.deepEqual(await facts(f),before);assert.deepEqual(await bindingFacts(f),bindings);
  assert.deepEqual(before.attempts.find(a=>a.id===f.director),original);
  for(const r of repairs) await bindMixed(JSON.parse(JSON.stringify(r)));
  assert.deepEqual(await facts(f),before);assert.deepEqual(await bindingFacts(f),bindings);
});
for(const current of [false,true]) for(const kind of ['summary','renderer']) for(const failure of ['fence','cancel','unknown'])
test(`${current?'current':'legacy'} mixed ${kind} rejects ${failure} without admitting or charging`,async()=>{
  const {f}=await contractFixture('video',current),first=await nextMixedRepair(f,f.director,kind==='summary'?'renderer':'summary');
  await bindMixed(first);await settleMixed(f,first);
  const next=await nextMixedRepair(f,first.successor,kind);
  if(failure==='fence') next.args[7]=randomUUID();
  if(failure==='cancel')await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[f.job]);
  if(failure==='unknown')await db.query("update morpheuswire_production_attempts set status='submitted',outcome=null,actual_micro_usd=null where id=$1",[first.successor]);
  const before=await facts(f),bindings=await bindingFacts(f);
  await assert.rejects(bindMixed(next),/production_(claim|rewrite|execution|stale_fence)/);
  assert.deepEqual(await facts(f),before);assert.deepEqual(await bindingFacts(f),bindings);
});
for(const current of [false,true]) test(`${current?'current':'legacy'} competing repair admissions cannot consume the last allowance twice`,async()=>{
  const {f}=await contractFixture('video',current),limit=current?3:2;
  let previous=f.director;
  for(let i=0;i<limit-1;i++){const r=await nextMixedRepair(f,previous,'summary');await bindMixed(r);await settleMixed(f,r);previous=r.successor;}
  const candidates=await Promise.all(['summary','renderer'].map(kind=>nextMixedRepair(f,previous,kind)));
  // PGlite serializes submitted queries. This proves both entry points use the
  // same atomic admission/count; it is not a two-server lock-contention test.
  const results=await Promise.allSettled(candidates.map(bindMixed));
  assert.equal(results.filter(r=>r.status==='fulfilled').length,1);
  assert.match(results.find(r=>r.status==='rejected').reason.message,/production_rewrite_retry_limit/);
  assert.equal((await bindingFacts(f)).length,limit);
});
test('shared capacity helper is private, and both bindings lock the same budget before admission',async()=>{
  assert.equal((await db.query("select has_function_privilege('service_role','morpheuswire_assert_director_repair_capacity(uuid,jsonb)','execute') allowed")).rows[0].allowed,false);
  for(const name of ['morpheuswire_bind_director_contract_repair','morpheuswire_bind_clip_director_rewrite']) {
    const body=(await db.query("select prosrc from pg_proc where proname=$1",[name])).rows[0].prosrc;
    assert.ok(body.indexOf('where id=p_run_id for update')<body.indexOf('morpheuswire_assert_director_repair_capacity'));
  }
});

for(const current of [false,true]) test(`real PostgreSQL ${current?'current':'legacy'} concurrent last-slot admission`,
  {skip:process.env.MW_TEST_POSTGRES_DOCKER!=='1'},async()=>{
  const {f}=await contractFixture('video',current),limit=current?3:2;
  let previous=f.director;
  for(let i=0;i<limit-1;i++){const r=await nextMixedRepair(f,previous,'summary');await bindMixed(r);await settleMixed(f,r);previous=r.successor;}
  const candidates=[];
  for(const kind of ['summary','renderer'])candidates.push(await nextMixedRepair(f,previous,kind));
  const before=await facts(f),release=await db.lockBudget(f.run);
  let pending;
  try {
    pending=Promise.allSettled(candidates.map(bindMixed));
    await db.waitForBlockedAdmissions(2);
  } finally {await release();}
  const results=await pending;
  assert.equal(results.filter(r=>r.status==='fulfilled').length,1);
  assert.match(results.find(r=>r.status==='rejected').reason.message,/production_rewrite_retry_limit/);
  assert.equal((await bindingFacts(f)).length,limit);
  assert.deepEqual(await facts(f),before);
});

// Characterize the existing current-plan run-wide purpose cap. This does not
// propose a new policy or change any cap: a new target is not a fresh run.
test('current run-wide four repair cap survives multiple target commitments with remaining money',async()=>{
  const {f}=await contractFixture('video',true,30000000);
  const second={...f,target:'target-2',director:randomUUID(),media:randomUUID(),observer:randomUUID()};
  await db.query('insert into morpheuswire_production_clip_slots values($1,$2,2,$3,$4,$5,null)',[f.run,second.target,'scene-1',sha,[]]);
  second.ensure=[...f.ensure];second.ensure[3]=second.target;second.ensure[4]=second.director;
  second.ensure[5]=second.media;second.ensure[6]=second.observer;
  await rpc('ensure_observer_commitment',second.ensure);
  await settleMixed(second,{successor:second.director,args:[null,null,null,null,f.input]},false);
  const completed=[];
  for(const target of [f,second]) {
    let previous=target.director;
    for(const kind of ['summary','renderer']) {
      const next=await nextMixedRepair(target,previous,kind);
      await bindMixed(next);await settleMixed(target,next);
      completed.push({target,next});previous=next.successor;
    }
  }
  const before=await facts(f);
  assert.equal(before.attempts.filter(a=>a.purpose==='contract_repair').length,4);
  assert.ok(before.budget.plan.authorized_micro_usd-before.budget.committed_micro_usd-before.budget.held_micro_usd>10000);
  // Target 2 has only two repairs. Its third binding is within the per-take
  // ceiling, but paid admission must still reject the fifth run-wide repair.
  const fifth=await nextMixedRepair(second,completed.at(-1).next.successor,'summary');
  await bindMixed(fifth);
  const args=reasoning(second);args[2]=fifth.successor;args[5]=true;args[11]='contract_repair';args[12]=fifth.args[4];
  await assert.rejects(rpc('reserve_director_request',args),/production_run_purpose_limit/);
  assert.deepEqual(await facts(f),before);
  // Durable replay at the exhausted limit retains all settled calls and costs.
  for(const {target,next} of completed) {
    const replay=reasoning(target);replay[2]=next.successor;replay[5]=true;replay[11]='contract_repair';replay[12]=next.args[4];
    await rpc('reserve_director_request',replay);
  }
  assert.deepEqual(await facts(f),before);
});
