// Actual additive migration, synthetic rows. This is not real Storage bytes,
// provider AV understanding, a paid call, or a multi-session concurrency proof.
import {before,after,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db, previousDirectorDefinitions;
const owner=randomUUID(),other=randomUUID(),job=randomUUID(),fence=randomUUID();
const sha='a'.repeat(64), evidenceSHA='dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8';
const AV='gemini31_av_24fps_v1', AUDIO='whisper_diarization_120s_v1';
const revision={story_revision:'story-v1',branch_id:'branch-v1',capability_revision:'capability-v1',
  coverage_revision:'coverage-v1',budget_revision:'budget-v1',catalog_revision:'catalog-v1',
  look_revision:'look-v1',board_revision:'board-v1'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:6000000,repair_hold_micro_usd:0,
  image_attempt_cap:0,video_attempt_cap:0,agent_call_cap:2,generated_video_ms_cap:0,delivered_video_ms_cap:0,
  per_image_attempt_cap:1,per_clip_attempt_cap:1,contract_repair_call_cap:0,semantic_replan_cap:0,upper_frames:6};
const hash=value=>createHash('sha256').update(value).digest('hex');
const definitions=async()=> (await db.query(`select proname,pg_get_functiondef(oid) as definition from pg_proc where
  pronamespace='public'::regnamespace and proname in ('morpheuswire_reserve_director_request',
  'morpheuswire_begin_director_request','morpheuswire_settle_director_request') order by proname`)).rows;
async function rpc(name,args) {
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) as result`,args)).rows[0].result;
}
async function asset(role,{project='test-project',checksum=sha,mime=role==='clip'?'video/mp4':'application/json',bytes=10}={}) {
  const id=randomUUID(), key=`${project}/ms/production/${role}/${id}/${checksum}`;
  await db.query('insert into morpheuswire_project_assets values ($1,$2,$3,$4,$5,$6,$7,$8,$9)',
    [id,project,'ms_artifact',checksum,bytes,'assets',key,mime,{role,namespace:'production'}]);
  return {artifact_id:id,sha256:checksum,media_type:mime,durable_uri:'supabase://assets/'+key};
}
async function approve(value) {
  const canonical=JSON.stringify(value), reference=await asset('manifest',{checksum:hash(canonical),bytes:Buffer.byteLength(canonical)});
  return {value,canonical,reference};
}
async function setup({planChanges={},approvalChanges={}}={}) {
  const run=randomUUID(),usage=randomUUID(),source=await asset('clip'),evidence=await asset('manifest',{checksum:evidenceSHA});
  await rpc('create_production_budget',[run,'test-project',owner,{...plan,...planChanges},revision]);
  await db.query('insert into morpheuswire_usage_jobs values ($1,$2,$3,null,$4,$5)',[usage,'test-project',owner,job,'running']);
  const approval=await approve({format:'ms.operator_av_approval/v1',project_id:'test-project',owner_user_id:owner,run_id:run,
    source_reference:source,request_profile_ids:[AV,AUDIO],maximum_micro_usd:6000000,evidence_sha256:evidenceSHA,
    automatic_acceptance:false,operator_authorized:true,reason:'Explicit synthetic operator audit; no acceptance',
    recorded_at:new Date(Date.now()-1000).toISOString(),expires_at:new Date(Date.now()+3600000).toISOString(),
    revision_stamp:revision,evidence_reference:evidence,...approvalChanges});
  return {run,usage,source,evidence,approval};
}
function tariff(profile=AV) {
  return {revision:'tariff-v1',provider:'replicate',model:profile===AV?'google/gemini-3.1-pro':'thomasmol/whisper-diarization',
    operation:profile===AV?'av_observation':'audio_observation',recorded_at:'2026-09-06T00:00:00Z',
    fixed_micro_usd:0,surcharge_basis_points:0,fees_and_taxes_included:false,
    additional_max_micro_usd:profile===AV?426048:83000,maximum_micro_usd:profile===AV?5800000:200000,
    meters:profile===AV?[{name:'input_tokens',micro_usd_per_unit:4,units_per_price:1,maximum_quantity:1048576},
      {name:'output_tokens',micro_usd_per_unit:18,units_per_price:1,maximum_quantity:65536}]:
      [{name:'compute_ms',micro_usd_per_unit:975,units_per_price:1000,maximum_quantity:120000}]};
}
async function parameters(value,profile=AV) {
  const input=await asset('manifest');
  return [value.run,owner,randomUUID(),value.source.artifact_id+(profile===AV?':av_audit':':audio_audit'),sha,
    tariff(profile),revision,input,value.usage,value.approval.reference,value.approval.canonical];
}
const reserve=args=>rpc('reserve_av_observation',args);
const begin=args=>rpc('begin_av_observation',[args[0],args[1],args[2],job,fence,1,args[4]]);
async function balance(run) {return (await db.query('select * from morpheuswire_production_budgets where id=$1',[run])).rows[0];}
async function complete(args) {
  assert.equal((await begin(args)).may_submit,true);
  const provider=randomUUID(), response=await asset('observation'), output=await asset('observation');
  await rpc('record_production_receipt',[args[0],owner,args[2],sha,provider,{provider:'replicate',request_id:provider,response_digest:sha}]);
  await rpc('record_production_response',[args[0],owner,args[2],sha,provider,response]);
  return {provider,response,output};
}
function usage(profile=AV,{inputs=10,outputs=5,seconds=1.234}={}) {
  const common={basis:'provider_metrics_at_authorized_tariff',request_profile_id:profile,evidence_sha256:evidenceSHA};
  if(profile===AV) {
    const inputRate=inputs<=200000?2:4,outputRate=inputs<=200000?12:18;
    return {...common,metrics:{token_input_count:inputs,token_output_count:outputs,predict_time:6},input_tokens:inputs,
      output_tokens:outputs,input_micro_usd_per_token:inputRate,output_micro_usd_per_token:outputRate,
      actual_micro_usd:inputs*inputRate+outputs*outputRate};
  }
  return {...common,metrics:{predict_time:seconds},compute_seconds:String(seconds),hardware:'gpu-l40s',
    micro_usd_per_second:975,actual_micro_usd:Math.ceil(seconds*975)};
}
function settlement(args,paid,cost) {
  return [args[0],owner,args[2],cost.actual_micro_usd,0,'delivered',paid.output.artifact_id,
    {request_id:paid.provider,status:'succeeded',response_digest:paid.response.sha256,
      actual_micro_usd:cost.actual_micro_usd,actual_generated_ms:0},cost];
}

before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema extensions; create extension "uuid-ossp" with schema extensions;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key);
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,team_id uuid,pipeline_job_id uuid,status text);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text check(request_kind in ('chat','responses','completion','image','video','embedding','audio','rerank','other')),request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),
      estimated_cost_usd numeric(16,10),rate_card_estimate_usd numeric(16,10),billing_item_id uuid,metadata jsonb);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_credit_wallets(user_id uuid,balance_credits bigint);
    grant usage on schema public,auth to service_role; grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query("insert into user_projects values ('test-project',$1),('other-project',$2)",[owner,other]);
  await db.query('insert into morpheuswire_pipeline_jobs values ($1)',[job]);
  await db.query('insert into morpheuswire_credit_wallets values ($1,100)',[owner]);
  await db.query("insert into morpheuswire_project_execution_fences values ('test-project','held',$1,1,$2,now()+interval '1 hour')",[fence,job]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql',
    '20260905151500_ms_attempt_diagnostics.sql','20260905170000_ms_production_runs.sql',
    '20260905200000_ms_reasoning_request_families.sql','20260906220000_ms_reasoning_replacements.sql',
    '20260906221000_ms_reasoning_replacement_reservation.sql'])
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
  previousDirectorDefinitions=await definitions();
  await db.exec(await readFile(new URL('../../supabase/migrations/20260906230000_ms_av_observation_usage.sql',import.meta.url),'utf8'));
  // Current additive recovery functions, including the real usage-category constraint above.
  await db.exec('alter table morpheuswire_av_observation_authorizations add column predecessor_attempt_id uuid');
  const alignment=await readFile(new URL('../../supabase/migrations/20260907061000_ms_av_usage_schema_alignment.sql',import.meta.url),'utf8');
  await db.exec(alignment.slice(alignment.indexOf('CREATE OR REPLACE FUNCTION public.morpheuswire_settle_av_observation'),alignment.lastIndexOf('commit;')));
  await db.exec('set role service_role');
});
after(async()=>{if(db)await db.close();});

test('additive migration preserves every existing xAI director function exactly',async()=>{
  assert.deepEqual(await definitions(),previousDirectorDefinitions);
});

test('AV reservations compose with the installed reasoning replacement reservation function',async()=>{
  const body=(await db.query("select pg_get_functiondef('morpheuswire_reserve_production_attempt(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text)'::regprocedure) as body")).rows[0].body;
  assert.match(body,/morpheuswire_reasoning_replacements/);
  assert.equal((await db.query('select count(*) as n from morpheuswire_reasoning_replacements')).rows[0].n,0);
  const value=await setup(), args=await parameters(value);
  assert.equal((await reserve(args)).status,'reserved');
  assert.equal(Number((await balance(value.run)).held_micro_usd),5800000);
  assert.equal((await begin(args)).may_submit,true);
});

test('exact approved source gets two finite slots and exact reservation replay without more capacity',async()=>{
  const value=await setup(),av=await parameters(value),audio=await parameters(value,AUDIO);
  const first=await reserve(av);assert.deepEqual(await reserve(av),first);
  await reserve(audio);
  assert.equal(Number((await balance(value.run)).held_micro_usd),6000000);
  assert.equal((await balance(value.run)).counters.agent_call_cap,2);
  await assert.rejects(reserve(av.map((v,i)=>i===2?randomUUID():v)),/av_profile_already_authorized/);
  assert.equal((await db.query('select count(*) as n from morpheuswire_av_observation_authorizations where run_id=$1',[value.run])).rows[0].n,2);
});

for(const change of ['owner','body','source','evidence','target','fees','rate','capacity','approval_flag'])
test(`rejects changed ${change} before any attempt or hold`,async()=>{
  const value=await setup(change==='capacity'?{planChanges:{agent_call_cap:3}}:{}),args=await parameters(value);
  if(change==='owner') args[1]=other;
  if(change==='body') args[10]=JSON.stringify({...value.approval.value,reason:'Substituted after approval'});
  if(change==='target') args[3]=randomUUID()+':av_audit';
  if(change==='fees') args[5]={...args[5],additional_max_micro_usd:0};
  if(change==='rate') args[5]={...args[5],meters:[{...args[5].meters[0],micro_usd_per_unit:5},args[5].meters[1]]};
  if(['source','evidence','approval_flag'].includes(change)) {
    const altered={...value.approval.value};
    if(change==='source') altered.source_reference=await asset('clip',{project:'other-project'});
    if(change==='evidence') altered.evidence_reference=await asset('manifest',{checksum:'b'.repeat(64)});
    if(change==='approval_flag') altered.automatic_acceptance=true;
    const signed=await approve(altered);args[9]=signed.reference;args[10]=signed.canonical;
  }
  await assert.rejects(reserve(args),/production_run_forbidden|av_/);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
  assert.equal((await db.query('select count(*) as n from morpheuswire_production_attempts where run_id=$1',[value.run])).rows[0].n,0);
});

test('two profiles cannot use separate clip approvals within one run',async()=>{
  const value=await setup();await reserve(await parameters(value));
  const another=await approve({...value.approval.value,source_reference:await asset('clip')});
  const args=await parameters({...value,source:another.value.source_reference,approval:another},AUDIO);
  await assert.rejects(reserve(args),/av_run_approval_conflict/);
});

test('usage and live fence are checked before the one submission permit',async()=>{
  const value=await setup(),args=await parameters(value);await reserve(args);
  await assert.rejects(rpc('begin_av_observation',[args[0],owner,args[2],job,randomUUID(),1,sha]),/fence/);
  await db.query("update morpheuswire_usage_jobs set status='complete' where id=$1",[value.usage]);
  await assert.rejects(begin(args),/active_usage_job_required/);
  await db.query("update morpheuswire_usage_jobs set status='running' where id=$1",[value.usage]);
  assert.equal((await begin(args)).may_submit,true);assert.equal((await begin(args)).may_submit,false);
});

test('approval expiry after reservation refuses first POST without losing its hold',async()=>{
  const value=await setup({approvalChanges:{expires_at:new Date(Date.now()+5000).toISOString()}}),args=await parameters(value);
  assert.equal((await reserve(args)).status,'reserved');
  const remaining=new Date(value.approval.value.expires_at).getTime()-Date.now();
  await new Promise(resolve=>setTimeout(resolve,Math.max(remaining,0)+100));
  await reserve(args); // exact replay must not renew the expiry or reserve twice
  await assert.rejects(begin(args),/av_approval_expired/);
  assert.equal(Number((await balance(value.run)).held_micro_usd),5800000);
  assert.equal((await db.query('select status from morpheuswire_production_attempts where id=$1',[args[2]])).rows[0].status,'reserved');
});

test('changed immutable source index before first POST is rejected without consuming a permit',async()=>{
  const value=await setup(),args=await parameters(value);await reserve(args);
  await db.query("update morpheuswire_project_assets set storage_object_path='changed-source' where id=$1",[value.source.artifact_id]);
  await assert.rejects(begin(args),/av_owned_immutable_reference_required/);
  assert.equal((await db.query('select status from morpheuswire_production_attempts where id=$1',[args[2]])).rows[0].status,'reserved');
});

test('cancel before POST returns the bound but never creates a fresh authorized profile slot',async()=>{
  const value=await setup(),args=await parameters(value);await reserve(args);
  await rpc('cancel_production_attempt',[value.run,owner,args[2]]);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
  await assert.rejects(reserve(args.map((v,i)=>i===2?randomUUID():v)),/av_profile_already_authorized/);
});

for(const inputs of [10,200000,200001])
test(`inclusive token tier at ${inputs} settles exact rate card once with cold row recovery`,async()=>{
  const value=await setup(),args=await parameters(value);await reserve(args);const paid=await complete(args),cost=usage(AV,{inputs});
  const params=settlement(args,paid,cost);const first=await rpc('settle_av_observation',params);
  assert.equal(first.actual_micro_usd,cost.actual_micro_usd);assert.deepEqual(await rpc('settle_av_observation',params),first);
  const recovered=await rpc('recover_production_attempt',[value.run,owner,args[2]]);assert.equal(recovered.attempt.status,'complete');
  const rows=(await db.query('select * from morpheuswire_token_usage where id=$1',[args[2]])).rows;
  assert.equal(rows.length,1);assert.equal(Number(rows[0].rate_card_estimate_usd),cost.actual_micro_usd/1000000);
  assert.equal(rows[0].provider_cost_ticks,null);assert.equal(rows[0].provider_reported_cost_usd,null);
  assert.equal(rows[0].metadata.automatic_acceptance,false);assert.deepEqual(rows[0].metadata.source_reference,value.source);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
  assert.equal(Number((await db.query('select balance_credits from morpheuswire_credit_wallets where user_id=$1',[owner])).rows[0].balance_credits),100);
});

test('actual compute seconds round once and retain source/metric provenance without invoice claims',async()=>{
  const value=await setup(),args=await parameters(value,AUDIO);await reserve(args);const paid=await complete(args),cost=usage(AUDIO);
  assert.equal(cost.actual_micro_usd,1204);const params=settlement(args,paid,cost);
  await rpc('settle_av_observation',params);await rpc('settle_av_observation',params);
  const row=(await db.query('select * from morpheuswire_token_usage where id=$1',[args[2]])).rows[0];
  assert.equal(row.metadata.provider_usage.compute_seconds,'1.234');assert.equal(row.provider_cost_ticks,null);
  assert.equal(Number(row.estimated_cost_usd),0.001204);
});

test('bounded scientific decimal compute stays exact while out-of-bound compute retains the hold',async()=>{
  const value=await setup(),args=await parameters(value,AUDIO);await reserve(args);const paid=await complete(args);
  await assert.rejects(rpc('settle_av_observation',settlement(args,paid,usage(AUDIO,{seconds:120.001}))),/av_compute_bound_exceeded/);
  assert.equal(Number((await balance(value.run)).held_micro_usd),200000);
  const cost=usage(AUDIO,{seconds:0.0000001});assert.equal(cost.actual_micro_usd,1);
  await rpc('settle_av_observation',settlement(args,paid,cost));
});

for(const change of ['quantity','cost','receipt','invoice','contradictory_metric','rate','bound','owner','output'])
test(`invalid settlement ${change} rolls back usage and retains the exact paid hold`,async()=>{
  const value=await setup(),args=await parameters(value);await reserve(args);const paid=await complete(args),cost=usage();
  const params=settlement(args,paid,cost);
  if(change==='quantity') params[8]={...cost,input_tokens:999};
  if(change==='cost') params[3]++;
  if(change==='receipt') params[7]={...params[7],request_id:'wrong-receipt'};
  if(change==='invoice') params[8]={...cost,cost_in_usd_ticks:800000};
  if(change==='contradictory_metric') params[8]={...cost,metrics:{...cost.metrics,billed_tokens:9999}};
  if(change==='rate') params[8]={...cost,input_micro_usd_per_token:1};
  if(change==='bound') params[8]=usage(AV,{inputs:1048577});
  if(change==='owner') params[1]=other;
  if(change==='output') params[6]=(await asset('observation',{project:'other-project'})).artifact_id;
  await assert.rejects(rpc('settle_av_observation',params),/av_|production_/);
  assert.equal((await db.query('select count(*) as n from morpheuswire_token_usage where id=$1',[args[2]])).rows[0].n,0);
  assert.equal(Number((await balance(value.run)).held_micro_usd),5800000);
});

test('absent independent billing metadata stays null without becoming a fabricated invoice',async()=>{
  const value=await setup(),args=await parameters(value);await reserve(args);const paid=await complete(args),cost=usage();
  cost.metrics.cost_in_usd_ticks=null;
  await rpc('settle_av_observation',settlement(args,paid,cost));
  const saved=(await db.query('select * from morpheuswire_token_usage where id=$1',[args[2]])).rows[0];
  assert.equal(saved.provider_cost_ticks,null);
  assert.equal(saved.metadata.provider_usage.metrics.cost_in_usd_ticks,null);
});

test('settled replay rejects altered provider metrics even when its arithmetic total is unchanged',async()=>{
  const value=await setup(),args=await parameters(value);await reserve(args);const paid=await complete(args),cost=usage();
  await rpc('settle_av_observation',settlement(args,paid,cost));
  const changed={...cost,metrics:{...cost.metrics,predict_time:7}};
  await assert.rejects(rpc('settle_av_observation',settlement(args,paid,changed)),/av_usage_identity_conflict/);
});

test('approval rows cannot be updated or deleted and public roles cannot invoke paid boundaries',async()=>{
  const value=await setup(),args=await parameters(value);await reserve(args);
  await assert.rejects(db.query("update morpheuswire_av_observation_authorizations set approval='{}' where attempt_id=$1",[args[2]]),/permission denied|immutable/);
  await assert.rejects(db.query('delete from morpheuswire_av_observation_authorizations where attempt_id=$1',[args[2]]),/permission denied|immutable/);
  await db.exec('reset role;set role authenticated');
  try {await assert.rejects(reserve(args),/permission denied/);} finally {await db.exec('reset role;set role service_role');}
});
