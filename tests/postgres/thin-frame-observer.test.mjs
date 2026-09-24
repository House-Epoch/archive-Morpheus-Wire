// The installed observer-commitment chain plus 20260915100000 on PGlite.
// Synthetic rows, one PostgreSQL engine; no hosted concurrency, wallet debit or
// provider proof, and no claim that production already carries the migration.
import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db;
const owner=randomUUID(), sha='a'.repeat(64);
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
  db=await PGlite.create({extensions:{uuid_ossp}});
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
  await db.query('insert into auth.users values ($1)',[owner]);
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
  await migration('20260913220000_remove_frame_acceptance_gate.sql');
  await migration('20260914070000_thin_automatic_clear_skip_observer_attempt.sql');
  await migration('20260915100000_ms_thin_frame_observer_commitment.sql');
  // The automatic_clear policy value itself arrives in 20260907045000, whose
  // machine-verdict machinery is out of scope here; take only its constraint.
  await db.exec(`alter table morpheuswire_production_frame_lanes drop constraint morpheuswire_production_frame_lanes_review_policy_check;
    alter table morpheuswire_production_frame_lanes add constraint morpheuswire_production_frame_lanes_review_policy_check
      check(review_policy in ('human_every_frame','automatic_clear_after_scene_opening','automatic_clear'));
    -- Acceptance rows below are synthetic release fixtures, not media-contract
    -- proof; that gate has its own suite (board.test.mjs) and is not retested.
    alter table morpheuswire_production_frame_acceptances disable trigger mw_frame_media_contract;`);
  await db.exec('set role service_role');
});
after(async()=>{await db.close();});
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
async function fresh({category='image',overrides={},slot=true,repair=false,purpose='normal',policy}={}) {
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
  await rpc('create_production_budget',[f.run,f.project,owner,{...plan,...overrides},revision]);
  f.input=await asset(f.project);
  if(slot) await addSlot(f,policy);
  f.ensure=[f.run,owner,f.stage,f.target,f.director,f.media,f.observer,revision,tariff,repair,purpose,f.job,f.fence,1,repair,purpose];
  return f;
}
async function addSlot(f,policy) {
  if(f.stage==='frames') {
    await db.query('insert into morpheuswire_production_frame_lanes values($1,$2,$3,$4)',[f.run,f.input,revision,policy||'human_every_frame']);
    await db.query('insert into morpheuswire_production_frame_slots values($1,$2,1,$3,$4,null)',[f.run,f.target,'scene-1',sha]);
  } else {
    await db.query('insert into morpheuswire_production_clip_lanes values($1,$2,$3,$4)',[f.run,f.input,revision,policy||'human_every_clip']);
    await db.query('insert into morpheuswire_production_clip_slots values($1,$2,1,$3,$4,$5,null)',[f.run,f.target,'scene-1',sha,[]]);
  }
}
function reasoning(f,kind='director') {return [f.run,owner,f[kind],f.target+':'+kind,'agent',f.repair,sha,tariff,revision,10000,0,f.purpose,f.input,f.usage];}
function media(f) {return [f.run,owner,f.media,f.target,f.category,f.repair,sha,
  {revision:'tariff-v1',provider:'replicate',model:'synthetic',operation:f.category,maximum_micro_usd:15000,
    meters:[{name:'output',maximum_quantity:1,micro_usd_per_unit:15000,units_per_price:1}]},
  revision,15000,f.category==='video'?1000:0,'normal',f.input,f.usage,f.job,f.fence,1];}
async function holds(run) {
  const row=(await db.query('select held_micro_usd,normal_held_micro_usd,counters from morpheuswire_production_budgets where id=$1',[run])).rows[0];
  return {held:Number(row.held_micro_usd),normal:Number(row.normal_held_micro_usd),calls:Number(row.counters.agent_call_cap)};
}
async function commitments(run) {
  return (await db.query('select id,state,maximum_micro_usd from morpheuswire_observer_commitments where run_id=$1 order by id',[run])).rows;
}
async function acceptance(f,{director=f.director,observer=null,mode='automatic'}={}) {
  const id=randomUUID();
  await db.exec('reset role');
  await db.query(`insert into morpheuswire_production_frame_acceptances(id,run_id,frame_id,previous_revision_stamp,
    board_revision,predecessor_take_id,record,invalidated_frame_ids,job_id,fence_token,fence_version)
    values($1,$2,$3,$4,$5,null,$6,'[]',$7,$8,1)`,[id,f.run,f.target,revision,'board-'+id,
    {format:'morpheus.frame_acceptance/v1',director_attempt_id:director,image_attempt_id:f.media,
      observer_attempt_id:observer,review:{mode,reason:'Synthetic thin acceptance',reviewer_user_id:mode==='human'?owner:null}},
    f.job,f.fence]);
  await db.exec('set role service_role');
  return id;
}
const release=(f,id,director=f.director)=>rpc('release_frame_observer_commitment',[f.run,f.target,director,id,f.job,f.fence,1]);

test('a thin automatic_clear frames lane reserves direction and image with no observer earmark',async()=>{
  const f=await fresh({policy:'automatic_clear'});
  const before=await holds(f.run);
  await rpc('reserve_director_request',reasoning(f));
  await rpc('reserve_media_request',media(f));
  const after=await holds(f.run);
  // Exactly the two paid attempts: no mandatory-observation hold and no third
  // agent call earmarked for an observer this lane never dispatches.
  assert.deepEqual(await commitments(f.run),[]);
  assert.equal(after.held,before.held+25000);
  assert.equal(after.normal,before.normal+25000);
  assert.equal(after.calls,before.calls+1);
});

for(const [name,fixture] of [['human frames',{policy:'human_every_frame'}],
  ['scene-opening frames',{policy:'automatic_clear_after_scene_opening'}],
  ['automatic clips',{category:'video',policy:'automatic_clear'}]])
test(name+' still refuse an unearmarked paid request',async()=>{
  const f=await fresh(fixture),before=await holds(f.run);
  await assert.rejects(rpc('reserve_director_request',reasoning(f)),/production_observer_commitment_required/);
  await assert.rejects(rpc('reserve_media_request',media(f)),/production_observer_commitment_required/);
  assert.deepEqual(await holds(f.run),before);
  assert.deepEqual(await commitments(f.run),[]);
});

test('an existing thin frame earmark is released by its acceptance, once',async()=>{
  // Runs reserved under the older gate still hold one commitment per frame.
  const f=await fresh({policy:'automatic_clear'}),baseline=await holds(f.run);
  const earmark=await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_director_request',reasoning(f));
  await rpc('reserve_media_request',media(f));
  const held=await holds(f.run);
  assert.equal(held.held,baseline.held+35000);
  assert.equal(held.calls,baseline.calls+2);
  const accepted=await acceptance(f);
  assert.equal(await release(f,accepted),earmark.id);
  const drained=await holds(f.run);
  assert.equal(drained.held,held.held-10000);
  assert.equal(drained.normal,held.normal-10000);
  assert.equal(drained.calls,held.calls-1);
  assert.deepEqual((await commitments(f.run)).map(row=>row.state),['canceled']);
  // Replay of the same acceptance must not release a second time.
  assert.equal(await release(f,accepted),null);
  assert.deepEqual(await holds(f.run),drained);
});

test('release is authorized by the durable acceptance, not by its caller',async()=>{
  const f=await fresh({policy:'automatic_clear'});
  await rpc('ensure_observer_commitment',f.ensure);
  const held=await holds(f.run);
  await assert.rejects(release(f,randomUUID()),/production_frame_release_acceptance_required/);
  const human=await acceptance(f,{mode:'human'});
  await assert.rejects(release(f,human),/production_frame_release_acceptance_required/);
  const paid=await acceptance(f,{observer:f.observer});
  await assert.rejects(release(f,paid),/production_frame_release_acceptance_required/);
  const other=await acceptance(f,{director:f.media});
  await assert.rejects(release(f,other),/production_frame_release_acceptance_required/);
  await assert.rejects(release(f,await acceptance(f),randomUUID()),/production_frame_release_acceptance_required/);
  assert.deepEqual(await holds(f.run),held);
  assert.deepEqual((await commitments(f.run)).map(row=>row.state),['held']);
});

test('a reserved observer call keeps its own earmark through acceptance',async()=>{
  // Only the never-dispatched allocation drains here; a real observer attempt
  // is owned by its own redeem path and must not be released twice.
  const f=await fresh({policy:'automatic_clear'});
  await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_director_request',reasoning(f,'observer'));
  const held=await holds(f.run);
  assert.equal(await release(f,await acceptance(f)),null);
  assert.deepEqual(await holds(f.run),held);
  assert.deepEqual((await commitments(f.run)).map(row=>row.state),['redeemed']);
});

test('a human frames lane cannot release an earmark it still needs',async()=>{
  const f=await fresh({policy:'human_every_frame'});
  await rpc('ensure_observer_commitment',f.ensure);
  const held=await holds(f.run);
  await assert.rejects(release(f,await acceptance(f)),/production_frame_release_acceptance_required/);
  assert.deepEqual(await holds(f.run),held);
});

test('generated-media frame and clip reservations survive the retired review column',async()=>{
  // The older observer suite above intentionally uses reviewed lanes. This
  // final test crosses the production cutover: current runs have no review
  // policy, while the physical lane columns have been removed.
  const frame=await fresh({policy:'automatic_clear'});
  const clip=await fresh({category:'video',policy:'automatic_clear'});
  const repairClip=await fresh({category:'video',policy:'automatic_clear'});
  const reviewed=await fresh({category:'video',policy:'human_every_clip'});
  const oldAutomatic=await fresh({policy:'automatic_clear'});
  for(const f of [frame,clip,repairClip]) await db.query(`insert into morpheuswire_production_runs
    (run_id,project_id,owner_user_id,context,context_reference,status)
    values($1,$2,$3,$4,$5,'ready')`,[f.run,f.project,owner,
      {format:'ms.director_runtime/v1',mode:'ms.director',authoring_revision:'story-v1',
        run_id:f.run,project_id:f.project},f.input]);
  for(const [f,policy] of [[reviewed,'human_every_clip'],[oldAutomatic,'automatic_clear']])
    await db.query(`insert into morpheuswire_production_runs
      (run_id,project_id,owner_user_id,context,context_reference,status)
      values($1,$2,$3,$4,$5,'ready')`,[f.run,f.project,owner,{review_policy:policy},f.input]);
  await db.exec('reset role');
  await db.exec(`alter table morpheuswire_production_frame_lanes drop column review_policy;
    alter table morpheuswire_production_clip_lanes drop column review_policy;
    alter table morpheuswire_production_clip_slots add column generated_media_id uuid;
    create table morpheuswire_production_video_decisions(run_id uuid,clip_id text);`);
  await migration('20260924180000_ms_generated_media_observer_guard.sql');
  await migration('20260924184500_ms_generated_clip_director_rewrite.sql');
  await db.exec('set role service_role');
  for(const f of [frame,clip]) {
    await rpc('reserve_director_request',reasoning(f));
    await rpc('reserve_media_request',media(f));
    assert.deepEqual(await commitments(f.run),[]);
  }
  await assert.rejects(rpc('reserve_director_request',reasoning(reviewed)),
    /production_observer_commitment_required/);
  await rpc('reserve_director_request',reasoning(oldAutomatic));

  // A generated-media run has no observer commitment. The actual rewrite RPC
  // must bind one settled malformed response to a single machine successor.
  await rpc('reserve_director_request',reasoning(repairClip));
  await db.exec('reset role');
  const output=await asset(repairClip.project);
  await db.query(`update morpheuswire_project_assets
    set metadata=jsonb_set(metadata,'{role}','"observation"') where id=$1`,[output.artifact_id]);
  await db.query(`update morpheuswire_production_attempts set status='complete',outcome='delivered',
    actual_micro_usd=1000,provider_request_id='provider-1',artifact_id=$2,
    terminal_receipt='{"request_id":"provider-1","status":"succeeded"}'::jsonb
    where id=$1`,[repairClip.director,output.artifact_id]);
  await db.query(`insert into morpheuswire_token_usage(id,usage_job_id,project_id,user_id)
    values($1,$2,$3,$4)`,[repairClip.director,repairClip.usage,repairClip.project,owner]);
  const instructionSha='b'.repeat(64);
  const successor=(await db.query(`select extensions.uuid_generate_v5($1,$2) as id`,
    [repairClip.director,'live-emit-repair/v1:'+instructionSha])).rows[0].id;
  const input={format:'morpheus.video_director_input/v2',instruction_sha256:instructionSha,
    task_json:JSON.stringify({CALL:{decision_id:'direction_'+successor},EXECUTION:{
      compiler_feedback:{format:'ms.director_contract_repair/v1',actor:'machine',
        previous_attempt_id:repairClip.director,previous_decision_reference:output,
        instruction_sha256:instructionSha,upstream_code:'INVALID_SHAPE',field_path:'/'}}})};
  const canonical=JSON.stringify(input), inputSha=createHash('sha256').update(canonical).digest('hex');
  const inputId=randomUUID(),inputKey=repairClip.project+'/ms/production/manifest/'+inputId+'/'+inputSha;
  await db.query(`insert into morpheuswire_project_assets(id,project_id,asset_kind,checksum_sha256,
    byte_size,storage_bucket,storage_object_path,content_type,metadata)
    values($1,$2,'ms_artifact',$3,$4,'assets',$5,'application/json',$6)`,
    [inputId,repairClip.project,inputSha,Buffer.byteLength(canonical),inputKey,
      {role:'manifest',namespace:'production'}]);
  const inputRef={artifact_id:inputId,sha256:inputSha,media_type:'application/json',
    durable_uri:'supabase://assets/'+inputKey};
  await db.exec('set role service_role');
  const args=[repairClip.run,owner,repairClip.director,successor,inputRef,canonical,
    repairClip.job,repairClip.fence,1];
  const bound=await rpc('bind_clip_director_rewrite',args);
  assert.equal(bound.commitment_id,null);
  assert.deepEqual(await rpc('bind_clip_director_rewrite',args),bound);
  assert.equal((await db.query(`select count(*)::int as n from morpheuswire_clip_director_rewrites
    where predecessor_id=$1`,[repairClip.director])).rows[0].n,1);
});
