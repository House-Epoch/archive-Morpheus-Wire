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
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql','20260905151500_ms_attempt_diagnostics.sql','20260905160000_ms_clip_acceptance.sql','20260905190000_ms_media_contract_acceptance.sql','20260905200000_ms_reasoning_request_families.sql'])
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
  await db.exec('set role service_role');
});

test('director attribution is immutable, owned and linked to the active pipeline job before POST',async()=>{
  const {id}=await run(), attempt=randomUUID(), usage=randomUUID(), input=await asset('manifest');
  const tariff={revision:'tariff-v1',provider:'xai',model:'synthetic',operation:'responses',maximum_micro_usd:5,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:5,units_per_price:1}]};
  const args=[id,owner,attempt,'frame-1:director','agent',false,sha,tariff,revision,5,0,'normal',input,usage];
  await assert.rejects(rpc('reserve_director_request',args),/usage_job_forbidden/);
  assert.equal((await db.query('select count(*) from morpheuswire_production_attempts where id=$1',[attempt])).rows[0].count,0);
  await db.query('insert into morpheuswire_usage_jobs values ($1,$2,$3,null,$4,$5)',[usage,'test-project',owner,job,'running']);
  await rpc('reserve_director_request',args); await rpc('reserve_director_request',args);
  const another=randomUUID();
  await db.query('insert into morpheuswire_usage_jobs values ($1,$2,$3,null,$4,$5)',[another,'test-project',owner,job,'running']);
  await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===13?another:v)),/usage_job_conflict/);
  await db.query("update morpheuswire_usage_jobs set status='succeeded' where id=$1",[usage]);
  const begin=[id,owner,attempt,job,fence,1,sha];
  await assert.rejects(rpc('begin_director_request',begin),/active_usage_job_required/);
  await db.query("update morpheuswire_usage_jobs set status='running' where id=$1",[usage]);
  await assert.rejects(rpc('begin_director_request',begin.map((v,i)=>i===3?randomUUID():v)),/active_usage_job_required/);
  assert.equal((await rpc('begin_director_request',begin)).may_submit,true);
  assert.equal((await rpc('begin_director_request',begin)).may_submit,false);
  const diagnostic=await asset('observation');
  const diagnosticArgs=[id,owner,attempt,sha,diagnostic];
  await rpc('record_production_diagnostic',diagnosticArgs); await rpc('record_production_diagnostic',diagnosticArgs);
  const state=await rpc('recover_production_attempt',[id,owner,attempt]);
  assert.equal(state.action,'operator_reconciliation');
  assert.deepEqual(state.attempt.diagnostic_manifests,[diagnostic]);
  await rpc('record_production_diagnostic',diagnosticArgs);
  const lateDiagnostic=await asset('observation');
  await rpc('record_production_diagnostic',diagnosticArgs.map((v,i)=>i===4?lateDiagnostic:v));
  assert.deepEqual((await rpc('recover_production_attempt',[id,owner,attempt])).attempt.diagnostic_manifests,[diagnostic,lateDiagnostic]);
  assert.equal(state.attempt.maximum_micro_usd,5); assert.equal(state.attempt.actual_micro_usd,null);
  await assert.rejects(rpc('record_production_diagnostic',diagnosticArgs.map((v,i)=>i===1?other:v)),/run_forbidden/);
});

// Exact target from the first real preparation request, retained as cloud
// manifest dc7ccee0-67cf-5c6c-9723-b4f388ba69ca. Other SQL rows are synthetic.
const capturedOwnerTarget='owner_c794f840-0b40-5356-b20e-59836e5ff3ae:owner';
for(const target of ['frame-1:director',capturedOwnerTarget,'frame-1:observer'])
test(`${target} usage and budget settle atomically once with exact ticks`,async()=>{
  const {id}=await run(), attempt=randomUUID(), usage=randomUUID(), input=await asset('manifest'), response=await asset('observation');
  const tariff={revision:'tariff-v1',provider:'xai',model:'synthetic',operation:'responses',maximum_micro_usd:5,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:5,units_per_price:1}]};
  await db.query('insert into morpheuswire_usage_jobs values ($1,$2,$3,null,$4,$5)',[usage,'test-project',owner,job,'running']);
  await rpc('reserve_director_request',[id,owner,attempt,target,'agent',false,sha,tariff,revision,5,0,'normal',input,usage]);
  await rpc('begin_director_request',[id,owner,attempt,job,fence,1,sha]);
  const request=randomUUID();
  await rpc('record_production_receipt',[id,owner,attempt,sha,request,{provider:'xai',request_id:request,response_digest:sha}]);
  await rpc('record_production_response',[id,owner,attempt,sha,request,response]);
  const counts={cost_in_usd_ticks:12345,input_tokens:100,output_tokens:40,
    input_tokens_details:{cached_tokens:25},output_tokens_details:{reasoning_tokens:10}};
  const terminal={request_id:request,status:'succeeded',response_digest:sha,actual_micro_usd:2,actual_generated_ms:0};
  const args=[id,owner,attempt,2,0,'delivered',response.artifact_id,terminal,counts];
  await assert.rejects(rpc('settle_director_request',args.map((v,i)=>i===3?1:v)),/actual_cost_conflict/);
  await assert.rejects(rpc('settle_director_request',args.map((v,i)=>i===6?randomUUID():v)),/artifact_unavailable/);
  assert.equal((await db.query('select count(*) from morpheuswire_token_usage where id=$1',[attempt])).rows[0].count,0);
  assert.equal((await rpc('recover_production_attempt',[id,owner,attempt])).attempt.status,'submitted');
  await rpc('settle_director_request',args); await rpc('settle_director_request',args);
  const rows=(await db.query('select * from morpheuswire_token_usage where id=$1',[attempt])).rows;
  assert.equal(rows.length,1);
  assert.equal(rows[0].provider_cost_ticks,12345); assert.equal(Number(rows[0].provider_reported_cost_usd),0.0000012345);
  assert.deepEqual([rows[0].input_tokens,rows[0].output_tokens,rows[0].cached_input_tokens,rows[0].reasoning_tokens],[75,30,25,10]);
  assert.equal(rows[0].request_kind,'responses'); assert.equal(rows[0].usage_job_id,usage);
  assert.equal(rows[0].metadata.target_id,target);
  assert.equal((await db.query('select committed_micro_usd from morpheuswire_production_budgets where id=$1',[id])).rows[0].committed_micro_usd,2);
  await assert.rejects(rpc('settle_director_request',args.map((v,i)=>i===8?{...counts,cost_in_usd_ticks:12346}:v)),/usage_identity_conflict/);
});
after(async()=>{if(db)await db.close();});

test('direct frame RPC cannot bypass absent or warning contract proof with a human reason',async()=>{
  for(const warnings of [null,[{code:'provider_output_format_mismatch'}]]) {
    const {id}=await run('human_every_frame');
    const args=await candidate(id,'frame-1',{contractWarnings:warnings});
    args[7].review.reason='Approve despite any media issue';
    args[7].contract_warnings=[];
    await assert.rejects(rpc('commit_frame_acceptance',args),warnings===null?/contract_proof_required/:/warning_unresolved/);
    assert.equal((await snapshot(id)).slots[0].accepted_take_id,null);
    assert.equal((await db.query('select count(*) from morpheuswire_production_frame_acceptances where run_id=$1',[id])).rows[0].count,0);
    assert.equal((await db.query('select status from morpheuswire_production_attempts where id=$1',[args[7].image_attempt_id])).rows[0].status,'complete');
    if(warnings!==null) {
      const proof=(await db.query('select * from morpheuswire_media_contract_checks where attempt_id=$1',[args[7].image_attempt_id])).rows[0];
      await assert.rejects(rpc('record_media_contract',[id,owner,proof.attempt_id,sha,proof.output_reference,proof.diagnostic_reference,[]]),/identity_conflict/);
      await assert.rejects(db.query('update morpheuswire_media_contract_checks set contract_warnings=$1 where attempt_id=$2',[[],proof.attempt_id]),/permission denied/);
      await assert.rejects(rpc('record_media_contract',[id,other,proof.attempt_id,sha,proof.output_reference,proof.diagnostic_reference,warnings]),/run_forbidden/);
    }
  }
});

test('reasoning family support preserves suffix, ownership, provider, tariff and budget guards',async()=>{
  const {id}=await run(), usage=randomUUID(), input=await asset('manifest');
  await db.query('insert into morpheuswire_usage_jobs values ($1,$2,$3,null,$4,$5)',[usage,'test-project',owner,job,'running']);
  const tariff={revision:'tariff-v1',provider:'xai',model:'synthetic',operation:'responses',maximum_micro_usd:5,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:5,units_per_price:1}]};
  const args=[id,owner,randomUUID(),capturedOwnerTarget,'agent',false,sha,tariff,revision,5,0,'normal',input,usage];
  for(const target of ['owner:unsupported','frame:observer_extra','owner',':owner',''])
    await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===3?target:v)),/director_route_required/);
  await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===1?other:v)),/run_forbidden/);
  await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===13?randomUUID():v)),/usage_job_forbidden/);
  for(const change of [{provider:'other'},{operation:'images'}])
    await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===7?{...tariff,...change}:v)),/director_route_required/);
  await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===4?'image':v)),/director_route_required/);
  await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===7?{...tariff,revision:'foreign-tariff'}:v)),/tariff/);
  await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===8?{...revision,story_revision:'changed'}:v)),/revision/);
  const exhausted=await run();
  await db.query('update morpheuswire_production_budgets set held_micro_usd=1000 where id=$1',[exhausted.id]);
  await assert.rejects(rpc('reserve_director_request',args.map((v,i)=>i===0?exhausted.id:v)),/spending_limit/);
  assert.equal((await db.query('select count(*) from morpheuswire_production_attempts where run_id=$1',[id])).rows[0].count,0);
});

test('initial slots retain exact authored order; replay and snapshot never add slots or outbox facts',async()=>{
  const {id,args}=await run();
  await rpc('register_frame_lane',args);
  assert.deepEqual((await snapshot(id)).slots.map(s=>s.frame_id),slots.map(s=>s.frame_id));
  assert.equal((await snapshot(id)).next_frame_id,'frame-1');
  const count=(await db.query('select count(*) from morpheuswire_outbox_events where run_id=$1',[id])).rows[0].count;
  assert.equal(Number(count),1);
  await assert.rejects(rpc('register_frame_lane',args.map((v,i)=>i===4?[...v].reverse():v)),/lane_identity_conflict/);
});
test('every dependent frame waits for accepted predecessors; automatic scene opening is refused',async()=>{
  const {id}=await run();
  const early=await candidate(id,'frame-2');
  await assert.rejects(rpc('commit_frame_acceptance',early),/dependency_unaccepted/);
  const first=await candidate(id,'frame-1',{mode:'automatic'});
  await assert.rejects(rpc('commit_frame_acceptance',first),/human_review_required/);
  first[7].review.mode='human';
  await rpc('commit_frame_acceptance',first);
  const second=await candidate(id,'frame-2',{mode:'automatic'});
  await rpc('commit_frame_acceptance',second);
  const third=await candidate(id,'frame-3',{mode:'automatic'});
  await assert.rejects(rpc('commit_frame_acceptance',third),/human_review_required/);
});
test('one acceptance advances once; replacing a prior take invalidates descendants and preserves all paid history',async()=>{
  const {id}=await run();
  const first=await candidate(id,'frame-1'); await rpc('commit_frame_acceptance',first);
  const second=await candidate(id,'frame-2'); await rpc('commit_frame_acceptance',second);
  const third=await candidate(id,'frame-3'); await rpc('commit_frame_acceptance',third);
  const replacement=await candidate(id,'frame-1');
  const result=await rpc('commit_frame_acceptance',replacement);
  assert.deepEqual(result.acceptance.invalidated_frame_ids,['frame-2','frame-3']);
  const replay=await rpc('commit_frame_acceptance',replacement);
  assert.equal(replay.replayed,true);
  const oldReplay=await rpc('commit_frame_acceptance',first);
  assert.equal(oldReplay.current_revision_stamp.board_revision,replacement[5]);
  const state=await snapshot(id);
  assert.equal(state.next_frame_id,'frame-2'); assert.equal(state.slots[1].acceptance,null);
  assert.equal(Number((await db.query('select count(*) from morpheuswire_production_frame_acceptances where run_id=$1',[id])).rows[0].count),4);
  assert.equal(Number((await db.query("select count(*) from morpheuswire_production_attempts where run_id=$1 and outcome='delivered'",[id])).rows[0].count),12);
  await assert.rejects(rpc('commit_frame_acceptance',replacement.map((v,i)=>i===7?{...v,operation:'edit'}:v)),/identity_conflict/);
});
test('changed board invalidates an unsubmitted paid decision',async()=>{
  const {id}=await run(); const first=await candidate(id,'frame-1'); await rpc('commit_frame_acceptance',first);
  const before=(await snapshot(id)).revision_stamp;
  const attempt=randomUUID();
  const tariff={revision:'tariff-v1',provider:'synthetic',model:'test',operation:'test',maximum_micro_usd:1,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:1,units_per_price:1}]};
  await rpc('reserve_production_attempt',[id,owner,attempt,'frame-2:director','agent',false,sha,tariff,before,1,0,'normal']);
  const replacement=await candidate(id,'frame-1'); await rpc('commit_frame_acceptance',replacement);
  await assert.rejects(rpc('begin_production_submission',[id,owner,attempt,job,fence,1,sha]),/revision_or_state_conflict/);
  assert.equal((await rpc('recover_production_attempt',[id,owner,attempt])).action,'cancel_stale_reservation');
});
test('reuse occupies its slot with fresh direction and observation, without another image attempt',async()=>{
  const {id}=await run(); const first=await candidate(id,'frame-1'); await rpc('commit_frame_acceptance',first);
  const second=await candidate(id,'frame-2',{reuse:first[7].artifact}); await rpc('commit_frame_acceptance',second);
  assert.equal((await snapshot(id)).next_frame_id,'frame-3');
  const counters=(await db.query('select counters from morpheuswire_production_budgets where id=$1',[id])).rows[0].counters;
  assert.equal(counters.image_attempt_cap,1); assert.equal(counters.agent_call_cap,4);
});
test('foreign tenant, stale fence, changed predecessor, missing settled observation and annotated image all fail closed',async()=>{
  const {id}=await run(); const first=await candidate(id,'frame-1');
  await assert.rejects(rpc('commit_frame_acceptance',first.map((v,i)=>i===1?other:v)),/forbidden/);
  await assert.rejects(rpc('commit_frame_acceptance',first.map((v,i)=>i===9?randomUUID():v)),/stale_fence/);
  await assert.rejects(rpc('commit_frame_acceptance',first.map((v,i)=>i===6?randomUUID():v)),/predecessor_changed/);
  await assert.rejects(rpc('commit_frame_acceptance',first.map((v,i)=>i===7?{...v,observer_attempt_id:randomUUID()}:v)),/attempt_unsettled/);
  const annotated=await asset('analysis_board');
  await assert.rejects(rpc('commit_frame_acceptance',first.map((v,i)=>i===7?{...v,artifact:annotated}:v)),/artifact_unavailable/);
  assert.equal((await snapshot(id)).next_frame_id,'frame-1');
});
test('browser roles cannot write acceptances or invoke their RPC',async()=>{
  const {id}=await run();
  try {
    await db.exec('reset role; set role authenticated');
    await assert.rejects(rpc('production_board_snapshot',[id,owner]),/permission denied/);
    await assert.rejects(db.query('select * from morpheuswire_production_frame_acceptances'),/permission denied/);
  } finally {await db.exec('reset role; set role service_role');}
});

test('paid input binding is atomic with reservation and cannot change on replay',async()=>{
  const {id}=await run(), attempt=randomUUID(), input=await asset('manifest');
  const tariff={revision:'tariff-v1',provider:'synthetic',model:'test',operation:'test',maximum_micro_usd:1,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:1,units_per_price:1}]};
  const args=[id,owner,attempt,'frame-1:director','agent',false,sha,tariff,revision,1,0,'normal',input];
  const reserved=await rpc('reserve_production_request',args);
  assert.deepEqual(reserved.input_manifest,input);
  assert.deepEqual((await rpc('reserve_production_request',args)).input_manifest,input);
  const otherInput=await asset('manifest');
  await assert.rejects(rpc('reserve_production_request',args.map((v,i)=>i===12?otherInput:v)),/input_manifest_conflict/);
  const invalid=await asset('observation');
  await assert.rejects(rpc('reserve_production_request',args.map((v,i)=>i===2?randomUUID():i===12?invalid:v)),/input_manifest_unavailable/);
  assert.equal(Number((await db.query('select held_micro_usd from morpheuswire_production_budgets where id=$1',[id])).rows[0].held_micro_usd),1);
  assert.equal((await rpc('begin_production_request',[id,owner,attempt,job,fence,1,sha])).may_submit,true);
  assert.equal((await rpc('begin_production_request',[id,owner,attempt,job,fence,1,sha])).may_submit,false);
});
test('request dispatcher requires cloud input and response binding requires the same provider receipt',async()=>{
  const {id}=await run(), attempt=randomUUID();
  const tariff={revision:'tariff-v1',provider:'synthetic',model:'test',operation:'test',maximum_micro_usd:1,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:1,units_per_price:1}]};
  const reserveArgs=[id,owner,attempt,'frame-1:director','agent',false,sha,tariff,revision,1,0,'normal'];
  await rpc('reserve_production_attempt',reserveArgs);
  await assert.rejects(rpc('begin_production_request',[id,owner,attempt,job,fence,1,sha]),/input_manifest_required/);
  const input=await asset('manifest');
  await rpc('reserve_production_request',[...reserveArgs,input]);
  const output=await asset('observation'), request=randomUUID();
  const args=[id,owner,attempt,sha,request,output];
  await assert.rejects(rpc('record_production_response',args),/response_without_receipt/);
  await rpc('begin_production_request',[id,owner,attempt,job,fence,1,sha]);
  await rpc('record_production_receipt',[id,owner,attempt,sha,request,{provider:'synthetic',request_id:request,response_digest:sha}]);
  await assert.rejects(rpc('record_production_response',args.map((v,i)=>i===4?randomUUID():v)),/response_without_receipt/);
  await rpc('record_production_response',args); await rpc('record_production_response',args);
  const changed=await asset('observation');
  await assert.rejects(rpc('record_production_response',args.map((v,i)=>i===5?changed:v)),/response_manifest_conflict/);
  const recovered=await rpc('recover_production_attempt',[id,owner,attempt]);
  assert.deepEqual(recovered.attempt.input_manifest,input); assert.deepEqual(recovered.attempt.response_manifest,output);
  assert.equal(recovered.action,'recover_same_request');
});
