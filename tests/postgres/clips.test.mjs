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
async function paid(id,target,category,artifact,stamp,contractWarnings=[]) {
  const attempt=randomUUID(), request=randomUUID();
  const tariff={revision:'tariff-v1',provider:'synthetic',model:'test',operation:'test',maximum_micro_usd:1,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:1,units_per_price:1}]};
  await rpc('reserve_production_attempt',[id,owner,attempt,target,category,false,sha,tariff,stamp,1,0,'normal']);
  await rpc('begin_production_submission',[id,owner,attempt,job,fence,1,sha]);
  await rpc('record_production_receipt',[id,owner,attempt,sha,request,{request_id:request,provider:'synthetic',response_digest:sha}]);
  await rpc('settle_production_attempt',[id,owner,attempt,1,0,'delivered',artifact.artifact_id,
    {request_id:request,status:'succeeded',response_digest:sha,actual_micro_usd:1,actual_generated_ms:0}]);
  if(category==='image' && contractWarnings!==null) {
    const diagnostic=await asset('observation');
    await rpc('record_production_diagnostic',[id,owner,attempt,sha,diagnostic]);
    await rpc('record_media_contract',[id,owner,attempt,sha,artifact,diagnostic,contractWarnings]);
  }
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
  record.image_attempt_id=options.reuse?null:await paid(id,frame,'image',record.artifact,stamp,options.contractWarnings===undefined?[]:options.contractWarnings);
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
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql','20260905151500_ms_attempt_diagnostics.sql','20260905160000_ms_clip_acceptance.sql','20260905190000_ms_media_contract_acceptance.sql'])
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
  await db.exec('set role service_role');
});

async function clipRun() {
  const {id}=await run('human_every_frame');
  for(let i=0;i<3;i++) await rpc('commit_frame_acceptance',await candidate(id,'frame-'+(i+1)));
  const stamp=(await snapshot(id)).revision_stamp;
  const intent=await asset('intent');
  const clipSlots=[1,2].map(n=>({clip_id:'clip-'+n,scene_id:'scene-1',intent_sha256:sha,required_frame_ids:['frame-'+n]}));
  await rpc('register_clip_lane',[id,owner,stamp,intent,clipSlots,'human_every_clip',job,fence,1]);
  return id;
}

async function clipAttempt(id,target,category,artifact,stamp,input,contractWarnings=[]) {
  const attempt=randomUUID(), request=randomUUID(), generated=category==='video'?3000:0;
  const tariff={revision:'tariff-v1',provider:'synthetic',model:'test',operation:'test',maximum_micro_usd:1,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:1,units_per_price:1}]};
  await rpc('reserve_production_request',[id,owner,attempt,target,category,false,sha,tariff,stamp,1,generated,'normal',input]);
  await rpc('begin_production_submission',[id,owner,attempt,job,fence,1,sha]);
  await rpc('record_production_receipt',[id,owner,attempt,sha,request,{request_id:request,provider:'synthetic',response_digest:sha}]);
  await rpc('settle_production_attempt',[id,owner,attempt,1,generated,'delivered',artifact.artifact_id,
    {request_id:request,status:'succeeded',response_digest:sha,actual_micro_usd:1,actual_generated_ms:generated}]);
  if(category==='video' && contractWarnings!==null) {
    const diagnostic=await asset('observation');
    await rpc('record_production_diagnostic',[id,owner,attempt,sha,diagnostic]);
    await rpc('record_media_contract',[id,owner,attempt,sha,artifact,diagnostic,contractWarnings]);
  }
  return attempt;
}

async function clipAcceptance(id,index=0,contractWarnings=[]) {
  const state=await rpc('production_clip_snapshot',[id,owner]), frame=(await snapshot(id)).slots[index];
  const stamp=state.revision_stamp, clip='clip-'+(index+1);
  const record={format:'morpheus.clip_acceptance/v1',intent_sha256:sha,operation:'image_to_video',request_digest:sha,
    review:{mode:'human',reason:'Synthetic explicit review',reviewer_user_id:owner},
    delivery:{start_ms:0,end_ms:3000},timing:{generated_duration_ms:3000,returned_duration_ms:3000,
      delivered_start_ms:0,delivered_end_ms:3000,source_duration_ms:null},measured_media:{duration_ms:3000},
    frame_takes:[{frame_id:frame.frame_id,acceptance_id:frame.accepted_take_id,artifact:frame.acceptance.record.artifact}]};
  for(const key of ['input','request','observation_evidence','director_request','observer_request']) record[key]=await asset('manifest');
  for(const key of ['direction','observation']) record[key]=await asset('observation');
  record.artifact=await asset('clip');
  record.director_attempt_id=await clipAttempt(id,clip+':director','agent',record.direction,stamp,record.director_request);
  record.video_attempt_id=await clipAttempt(id,clip,'video',record.artifact,stamp,record.request,contractWarnings);
  record.observer_attempt_id=await clipAttempt(id,clip+':observer','agent',record.observation,stamp,record.observer_request);
  return [id,owner,randomUUID(),clip,stamp,'board-'+randomUUID(),index?state.slots[index-1].accepted_take_id:null,record,job,fence,1];
}

test('clip acceptance advances exact order, replays, and counts only accepted delivered intervals',async()=>{
  const id=await clipRun(), first=await clipAcceptance(id);
  const accepted=await rpc('commit_clip_acceptance',first);
  assert.equal(accepted.replayed,false);
  assert.equal((await rpc('commit_clip_acceptance',first)).replayed,true);
  const second=await clipAcceptance(id,1);
  await rpc('commit_clip_acceptance',second);
  const state=await rpc('production_clip_snapshot',[id,owner]);
  assert.equal(state.next_clip_id,null);
  assert.equal((await db.query('select counters from morpheuswire_production_budgets where id=$1',[id])).rows[0].counters.delivered_video_ms_cap,6000);
  await assert.rejects(rpc('commit_clip_acceptance',[...first.slice(0,7),{...first[7],request_digest:'b'.repeat(64)},...first.slice(8)]),/identity_conflict/);
});

test('direct clip RPC rejects missing or warning evidence atomically despite explicit human approval',async()=>{
  for(const warnings of [null,[{code:'provider_output_contract_mismatch'}]]) {
    const id=await clipRun(), args=await clipAcceptance(id,0,warnings);
    args[7].review.reason='Accept all warnings'; args[7].contract_warnings=[];
    await assert.rejects(rpc('commit_clip_acceptance',args),warnings===null?/contract_proof_required/:/warning_unresolved/);
    assert.equal((await rpc('production_clip_snapshot',[id,owner])).next_clip_id,'clip-1');
    assert.equal((await db.query('select counters from morpheuswire_production_budgets where id=$1',[id])).rows[0].counters.delivered_video_ms_cap||0,0);
  }
});

test('unaccepted predecessor, stale lease, mismatched manifest and automatic review cannot advance',async()=>{
  const id=await clipRun(), args=await clipAcceptance(id,1);
  await assert.rejects(rpc('commit_clip_acceptance',args),/dependency_unaccepted/);
  const first=await clipAcceptance(id);
  const badFence=[...first];badFence[10]=99;
  await assert.rejects(rpc('commit_clip_acceptance',badFence),/stale_fence/);
  const badManifest=structuredClone(first);badManifest[7].request=await asset('manifest');
  await assert.rejects(rpc('commit_clip_acceptance',badManifest),/attempt_unsettled/);
  const auto=structuredClone(first);auto[7].review.mode='automatic';
  await assert.rejects(rpc('commit_clip_acceptance',auto),/human_review_required/);
  const missing=structuredClone(first);missing[7].frame_takes[0].acceptance_id=randomUUID();
  await assert.rejects(rpc('commit_clip_acceptance',missing),/required_frame_unaccepted/);
});

test('extension returned source cannot be duplicated and cap applies to new delivery',async()=>{
  const id=await clipRun(), args=await clipAcceptance(id);
  args[7].operation='extend';args[7].timing.source_duration_ms=2000;
  args[7].timing.returned_duration_ms=5000;args[7].measured_media.duration_ms=5000;
  await assert.rejects(rpc('commit_clip_acceptance',args),/extension_source_duplicated/);
  args[7].delivery={start_ms:2000,end_ms:5000};
  args[7].timing.delivered_start_ms=2000;args[7].timing.delivered_end_ms=5000;
  await rpc('commit_clip_acceptance',args);
  assert.equal((await db.query('select counters from morpheuswire_production_budgets where id=$1',[id])).rows[0].counters.delivered_video_ms_cap,3000);
});

test('changing an accepted source frame invalidates dependent clips without deleting paid takes',async()=>{
  const id=await clipRun(), first=await clipAcceptance(id);
  await rpc('commit_clip_acceptance',first);
  const second=await clipAcceptance(id,1);await rpc('commit_clip_acceptance',second);
  await db.query('update morpheuswire_production_frame_slots set accepted_take_id=null where run_id=$1 and frame_id=$2',[id,'frame-1']);
  const state=await rpc('production_clip_snapshot',[id,owner]);
  assert.equal(state.next_clip_id,'clip-1');
  assert.ok(state.slots.every(s=>s.accepted_take_id===null));
  assert.equal((await db.query('select count(*) from morpheuswire_production_clip_acceptances where run_id=$1',[id])).rows[0].count,2);
  assert.equal((await db.query('select counters from morpheuswire_production_budgets where id=$1',[id])).rows[0].counters.delivered_video_ms_cap,0);
});

after(async()=>{await db.close();});
