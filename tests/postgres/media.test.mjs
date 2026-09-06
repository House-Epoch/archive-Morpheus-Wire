// Actual migrations with synthetic rows. No cloud bytes, model inspection or
// independent-session contention is claimed by this in-process SQL suite.
import {before,after,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db;
const owner=randomUUID(), other=randomUUID(), job=randomUUID(), fence=randomUUID();
const revision={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',
  catalog_revision:'catalog-v1',board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:1000,repair_hold_micro_usd:0,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:1,upper_frames:6};
const sha='a'.repeat(64);
const slots=[1,2,3].map(n=>({frame_id:'frame-'+n,scene_id:n===3?'scene-2':'scene-1',intent_sha256:sha}));
async function rpc(name,args) {
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) as result`,args)).rows[0].result;
}
async function asset(role,project='test-project') {
  const id=randomUUID(), mime=role==='frame'?'image/png':'application/json', key=project+'/'+id;
  await db.query(`insert into morpheuswire_project_assets values ($1,$2,'ms_artifact',$3,10,'assets',$4,$5,$6)`,
    [id,project,sha,key,mime,{role}]);
  return {artifact_id:id,sha256:sha,media_type:mime,durable_uri:'supabase://assets/'+key};
}
async function run(policy='automatic_clear_after_scene_opening') {
  const id=randomUUID(), coverage=await asset('intent');
  await rpc('create_production_budget',[id,'test-project',owner,plan,revision]);
  const args=[id,owner,revision,coverage,slots,policy,job,fence,1];
  await rpc('register_frame_lane',args);
  return {id,args};
}
async function snapshot(id) {return rpc('production_board_snapshot',[id,owner]);}
async function paid(id,target,category,artifact,stamp) {
  const attempt=randomUUID(), request=randomUUID();
  const tariff={revision:'tariff-v1',provider:'synthetic',model:'test',operation:'test',maximum_micro_usd:1,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:1,units_per_price:1}]};
  await rpc('reserve_production_attempt',[id,owner,attempt,target,category,false,sha,tariff,stamp,1,0,'normal']);
  await rpc('begin_production_submission',[id,owner,attempt,job,fence,1,sha]);
  await rpc('record_production_receipt',[id,owner,attempt,sha,request,{request_id:request,provider:'synthetic',response_digest:sha}]);
  await rpc('settle_production_attempt',[id,owner,attempt,1,0,'delivered',artifact.artifact_id,
    {request_id:request,status:'succeeded',response_digest:sha,actual_micro_usd:1,actual_generated_ms:0}]);
  return attempt;
}
async function candidate(id,frame,options={}) {
  const state=await snapshot(id), stamp=state.revision_stamp;
  const index=slots.findIndex(s=>s.frame_id===frame);
  const record={format:'morpheus.frame_acceptance/v1',intent_sha256:sha,operation:options.reuse?'reuse':'generate',
    input:await asset('manifest'),direction:await asset('observation'),observation:await asset('observation'),
    artifact:options.reuse||await asset('frame'),review:{mode:options.mode||'human',reason:'Synthetic SQL review',reviewer_user_id:owner}};
  record.director_attempt_id=await paid(id,frame+':director','agent',record.direction,stamp);
  record.observer_attempt_id=await paid(id,frame+':observer','agent',record.observation,stamp);
  record.image_attempt_id=options.reuse?null:await paid(id,frame,'image',record.artifact,stamp);
  return [id,owner,randomUUID(),frame,stamp,'board-'+randomUUID(),index?state.slots[index-1].accepted_take_id:null,
    record,job,fence,1];
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key);
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,team_id uuid,pipeline_job_id uuid,status text);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),metadata jsonb);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query("insert into user_projects values ('test-project',$1)",[owner]);
  await db.query('insert into morpheuswire_pipeline_jobs values ($1)',[job]);
  await db.query("insert into morpheuswire_project_execution_fences values ('test-project','held',$1,1,$2,now()+interval '1 hour')",[fence,job]);
  for (const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql','20260905151500_ms_attempt_diagnostics.sql','20260905160000_ms_clip_acceptance.sql'])
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
  await db.exec(`create table morpheuswire_media_execution_authorizations(id uuid primary key, actor_id uuid,project_id text,stage text,status text,authoring_revision text,metadata jsonb);
    create table morpheuswire_media_item_charges(id uuid primary key,authorization_id uuid,user_id uuid,project_id text,item_id text,
      input_hash text,provider text,model text,stage text,status text,lease_token uuid,max_cost_usd numeric,actual_cost_usd numeric,
      metadata jsonb,provider_request_id text,artifact_content_hash text,usage_job_id uuid);
    alter table morpheuswire_token_usage add column billing_item_id uuid;
    alter table morpheuswire_token_usage add column estimated_cost_usd numeric;
    alter table morpheuswire_token_usage add column rate_card_estimate_usd numeric;
    grant select,insert,update on morpheuswire_media_execution_authorizations,morpheuswire_media_item_charges to service_role;`);
  await db.exec(await readFile(new URL('../../supabase/migrations/20260905181000_ms_media_wallet_bindings.sql',import.meta.url),'utf8'));
  await db.exec('set role service_role');
});

async function media() {
  const id=randomUUID(),attempt=randomUUID(),wallet=randomUUID(),token=randomUUID(),auth=randomUUID(),usage=randomUUID();
  await rpc('create_production_budget',[id,'test-project',owner,plan,revision]);
  const input=await asset('manifest');
  const tariff={revision:'tariff-v1',provider:'replicate',model:'synthetic-image',operation:'image',maximum_micro_usd:11,
    meters:[{name:'output_images',maximum_quantity:1,micro_usd_per_unit:11,units_per_price:1}]};
  await rpc('reserve_production_request',[id,owner,attempt,'frame-1','image',false,sha,tariff,revision,11,0,'normal',input]);
  await db.query(`insert into morpheuswire_usage_jobs values ($1,'test-project',$2,null,$3,'running')`,[usage,owner,job]);
  await db.query(`insert into morpheuswire_media_execution_authorizations values ($1,$2,'test-project','frames','authorized','story-v1',$3)`,
    [auth,owner,{mode:'ms.director',production_run_id:id,budget_revision:revision.budget_revision}]);
  await db.query(`insert into morpheuswire_media_item_charges(id,authorization_id,user_id,project_id,item_id,input_hash,provider,model,stage,
    status,lease_token,max_cost_usd,metadata,usage_job_id) values($1,$2,$3,'test-project','frame-1',$4,'replicate','synthetic-image','frames','reserved',$5,0.000011,$6,$7)`,
    [wallet,auth,owner,sha,token,{mode:'ms.director',production_attempt_id:attempt,production_run_id:id,budget_revision:revision.budget_revision,authoring_revision:'story-v1'},usage]);
  return {id,attempt,wallet,token,auth,usage};
}
async function beginMedia(row) { return rpc('begin_media_request',[row.id,owner,row.attempt,job,fence,1,sha]); }

test('media cannot submit before exact wallet binding; binding recovery does not release or replace a lease',async()=>{
  const row=await media();
  await assert.rejects(beginMedia(row),/wallet_required/);
  await assert.rejects(rpc('bind_production_media_wallet',[row.id,other,row.attempt,row.wallet,row.token]),/forbidden/);
  await assert.rejects(rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,randomUUID()]),/wallet_unavailable/);
  const bound=await rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,row.token]);
  assert.equal(bound.media_wallet.item_charge_id,row.wallet);
  assert.equal((await rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,row.token])).media_wallet.lease_token,row.token);
  assert.equal((await beginMedia(row)).may_submit,true);
  assert.equal((await beginMedia(row)).may_submit,false);
  assert.equal((await db.query('select lease_token,status from morpheuswire_media_item_charges where id=$1',[row.wallet])).rows[0].lease_token,row.token);
});

test('revoked wallet authorization blocks a previously bound reserved request',async()=>{
  const row=await media();await rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,row.token]);
  await db.query("update morpheuswire_media_execution_authorizations set status='revoked' where id=$1",[row.auth]);
  await assert.rejects(beginMedia(row),/authorization_expired/);
});

test('a same-story grant from another run or budget cannot start new media',async()=>{
  for (const metadata of [{production_run_id:randomUUID(),budget_revision:revision.budget_revision},
    {production_run_id:null,budget_revision:'old-budget'}]) {
    const row=await media();await rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,row.token]);
    if(metadata.production_run_id===null) metadata.production_run_id=row.id;
    await db.query('update morpheuswire_media_execution_authorizations set metadata=$2 where id=$1',[row.auth,{mode:'ms.director',...metadata}]);
    await assert.rejects(beginMedia(row),/authorization_expired/);
    assert.equal((await db.query('select status from morpheuswire_production_attempts where id=$1',[row.attempt])).rows[0].status,'reserved');
  }
});

test('settlement atomically inserts one attributed usage row with wallet exclusion and exact cost',async()=>{
  const row=await media();await rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,row.token]);
  await beginMedia(row);
  const request='provider-'+randomUUID(),response=await asset('observation'),output=await asset('frame');
  await rpc('record_production_receipt',[row.id,owner,row.attempt,sha,request,{request_id:request,provider:'replicate',response_digest:sha}]);
  await rpc('record_production_response',[row.id,owner,row.attempt,sha,request,response]);
  const args=[row.id,owner,row.attempt,11,0,output.artifact_id,
    {request_id:request,status:'succeeded',response_digest:sha,actual_micro_usd:11,actual_generated_ms:0},
    'observed_units_at_authorized_fee_inclusive_tariff',null];
  await assert.rejects(rpc('settle_media_request',args),/wallet_unsettled/);
  await db.query("update morpheuswire_media_item_charges set status='settled',actual_cost_usd=0.000011,provider_request_id=$2,artifact_content_hash=$3,lease_token=null where id=$1",[row.wallet,request,sha]);
  assert.equal((await rpc('settle_media_request',args)).status,'complete');
  await rpc('settle_media_request',args);
  const usages=(await db.query('select * from morpheuswire_token_usage where id=$1',[row.attempt])).rows;
  assert.equal(usages.length,1);assert.equal(usages[0].billing_item_id,row.wallet);
  assert.equal(usages[0].usage_job_id,row.usage);assert.equal(usages[0].request_id,request);
  assert.equal(Number(usages[0].estimated_cost_usd),0.000011);
  assert.equal(usages[0].provider_reported_cost_usd,null);
});
after(async()=>{await db.close();});
