// Actual migration execution; local synthetic records, no provider or live wallet.
import {before,after,test} from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID,createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';
let db;
const assets=new Map();
const owner=randomUUID(),other=randomUUID(),build='1234567abcde';
const encoded=value=>JSON.stringify(value),sha=value=>createHash('sha256').update(value).digest('hex');
const stamp={story_revision:'story',coverage_revision:'coverage',catalog_revision:'catalog',look_revision:'look',
  board_revision:'board',budget_revision:'budget',capability_revision:'cap',branch_id:'main'};
const plan={budget_revision:'budget',tariff_revision:'tariff',authorized_micro_usd:10000000,repair_hold_micro_usd:1000000,
  image_attempt_cap:18,video_attempt_cap:18,agent_call_cap:100,generated_video_ms_cap:240000,delivered_video_ms_cap:60000,
  per_image_attempt_cap:3,per_clip_attempt_cap:3,contract_repair_call_cap:3,semantic_replan_cap:2,upper_frames:6,
  scene_allocations:[{scene_id:'scene-1',upper_frames:6}]};
const rpc=async(name,args)=>(await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) value`,args)).rows[0].value;
async function asset(project,value,role='manifest',mime='application/json') {
  const bytes=typeof value==='string'?value:encoded(value),id=randomUUID(),key=project+'/ms/production/'+role+'/'+id+'/'+sha(bytes);
  const identity=project+':'+role+':'+mime+':'+sha(bytes);
  if(assets.has(identity))return assets.get(identity);
  await db.query(`insert into morpheuswire_project_assets(id,project_id,asset_kind,checksum_sha256,byte_size,storage_bucket,
    storage_object_path,content_type,metadata) values($1,$2,'ms_artifact',$3,$4,'assets',$5,$6,$7)`,
    [id,project,sha(bytes),Buffer.byteLength(bytes),key,mime,{role,namespace:'production'}]);
  const ref={artifact_id:id,sha256:sha(bytes),media_type:mime,durable_uri:'supabase://assets/'+key};
  assets.set(identity,ref);return ref;
}
before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
    create schema extensions;create extension "uuid-ossp" schema extensions;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,job_key text,status text,
      payload jsonb default '{}',result jsonb default '{}',progress integer default 0,target_phase integer,active_phase integer,
      cancel_requested boolean default false,message text,claimed_by text,worker_name text,started_at timestamptz,
      completed_at timestamptz,updated_at timestamptz default now(),attempt_count integer default 0,next_eligible_at timestamptz,
      expected_authoring_revision text,retry_scope_revision text,
      project_fence_token uuid,project_fence_version bigint,unique(project_id,job_key));
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,team_id uuid,pipeline_job_id uuid,
      status text,run_id text,created_at timestamptz default now(),completed_at timestamptz);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text check(request_kind in ('chat','responses','completion','image','video','embedding','audio','rerank','other')),request_id text,input_tokens integer not null default 0,output_tokens integer not null default 0,
      cached_input_tokens integer not null default 0,reasoning_tokens integer not null default 0,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),billing_item_id uuid,metadata jsonb,estimated_cost_usd numeric,rate_card_estimate_usd numeric);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,byte_size bigint,
      storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_media_execution_authorizations(id uuid primary key,project_id text,stage text,actor_id uuid,
      authoring_revision text,estimated_max_usd numeric,defer_authoring_binding boolean,idempotency_key text,status text,
      metadata jsonb,updated_at timestamptz default now());
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,status text);
    create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
    create table morpheuswire_observer_commitments(id uuid primary key,run_id uuid,stage text,target_id text,
      media_attempt_id uuid,maximum_micro_usd bigint,repair boolean,state text,canceled_at timestamptz,cancellation jsonb,
      director_attempt_id uuid,observer_attempt_id uuid);
    create table morpheuswire_av_commitments(media_attempt_id uuid primary key,run_id uuid,observer_commitment_id uuid,
      maximum_micro_usd bigint,repair boolean,state text,updated_at timestamptz);
    grant usage on schema public,auth,extensions to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;
    grant execute on all functions in schema extensions to service_role;
    alter default privileges in schema public grant all on tables to service_role;
    alter default privileges in schema public grant execute on functions to service_role;`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql','20260905151500_ms_attempt_diagnostics.sql','20260905160000_ms_clip_acceptance.sql',
    '20260905170000_ms_production_runs.sql','20260905183000_ms_paid_recovery_claim.sql','20260905190000_ms_media_contract_acceptance.sql',
    '20260906230000_ms_av_observation_usage.sql',
    '20260907045000_ms_automatic_production_policy.sql',
    '20260907050000_ms_autonomous_sequential_media.sql',
    '20260907051000_ms_automatic_continuation_job_schema.sql',
    '20260907054000_ms_automatic_job_revision_binding.sql',
    '20260907055000_ms_clip_continuation_sweep.sql',
    '20260907056000_ms_unrendered_clip_replan.sql',
    '20260907057000_ms_clip_replan_audit_policy.sql','20260907060000_ms_av_input_failure_recovery.sql',
    '20260907061000_ms_av_usage_schema_alignment.sql','20260907062000_ms_av_report_normalization.sql',
    '20260913220000_remove_frame_acceptance_gate.sql',
    '20260914070000_thin_automatic_clear_skip_observer_attempt.sql',
    '20260914110000_automatic_continuation_reclaim_usage_fence.sql',
    '20260914130000_thin_clip_automatic_clear_skip_observer.sql',
    '20260915100000_ms_thin_frame_observer_commitment.sql']) {
    try {await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));}
    catch(error) {throw new Error(file+': '+error.message,{cause:error});}
  }
  await db.exec('set role service_role');
});
after(async()=>{await db?.close();});
async function clipMachine({avAuthorized=true}={}) {
  const f=await machine();await rpc('record_machine_take_verdict',f.args);const frame=await accept(f);
  const revision=frame.current_revision_stamp;
  const continuation=await rpc('request_automatic_continuation',[f.run,owner,'frames',f.job,f.fence,1]);
  await finish(f);
  await db.query("update morpheuswire_pipeline_jobs set payload=jsonb_set(payload,'{ms_director_result,stage}','\"frames\"') where id=$1",[f.job]);
  const sweep=await rpc('advance_pending_automatic_continuations',[build,100]);
  const queued=sweep.results.find(result=>result.intent_id===continuation.id);
  assert.ok(queued,'the worker cold sweep must select the saved clip continuation');
  assert.equal(queued.status,'queued');
  assert.deepEqual((await rpc('advance_automatic_continuation',[continuation.id,build])).dispatch,queued.dispatch);
  const claim=await running(f,'video_generation');
  const intent=await asset(f.project,{clip:'authored'},'intent');
  await rpc('register_clip_lane',[f.run,owner,revision,intent,[{clip_id:'clip-1',scene_id:'scene-1',required_frame_ids:['frame-1'],intent_sha256:'a'.repeat(64)}],
    'automatic_clear',claim.job,claim.fence,1]);
  const source=await asset(f.project,'paid-mp4','clip','video/mp4'),input=await asset(f.project,{clipDirector:'exact'});
  const direction=await asset(f.project,{direction:'exact'},'observation'),request=await asset(f.project,{renderer:'original'});
  const videoId=randomUUID(),directorId=randomUUID(),observerId=randomUUID(),avId=randomUUID(),acceptanceId=randomUUID();
  const response=await asset(f.project,{id:'original-av-provider'},'observation');
  const report={format:'ms.operator_av_report/v1',request_profile_id:'gemini31_av_24fps_v1',
    source_reference:source,contract_warnings:[],findings:{source_sha256:source.sha256,dialogue:[],uncertainties:['Provider attention unknown']},
    request_digest:'d'.repeat(64),provider_request_id:'original-av-provider',provider_response_reference:response};
  const reportRef=await asset(f.project,report,'observation');
  const avProof={attempt_id:avId,report_reference:reportRef};
  const evidence={source,format:'morpheus.video_samples/v1',clip_id:'clip-1',av_observation:avProof,
    full_av_report:report,full_av_report_canonical:encoded(report)};
  const evidenceRef=await asset(f.project,evidence);
  const observation={observation_id:'clip-observation',artifact_id:source.artifact_id,intent_id:'clip-1',
    modality:'sampled_video',context_manifest_id:'clip-context',differences:[{severity:'minor',description:'Compatible camera drift'}],
    uncertainties:['Provider attention unknown'],evidence:[{artifact_id:source.artifact_id}],recommendation:'review'};
  const observationRef=await asset(f.project,observation,'observation');
  const observerInput={format:'morpheus.observer_input/v1',task_json:encoded({director_input_reference:input,
    observation_evidence_reference:evidenceRef,EVIDENCE:evidence,TARGET:{artifact:source,intent_id:'clip-1',observation_id:'clip-observation'},
    CALL:{context_manifest:{context_manifest_id:'clip-context'}}})};
  const observerInputRef=await asset(f.project,observerInput);
  const observerRequest={format:'morpheus.paid_observer/v1',input_reference:observerInputRef,
    request_digest:'c'.repeat(64),target_id:'clip-1:observer',revision_stamp:revision};
  const observerRequestRef=await asset(f.project,observerRequest);
  const directorRequest=await asset(f.project,{input_reference:input});
  for(const [id,target,category,artifact,manifest,hash,provider] of [
    [videoId,'clip-1','video',source,request,'b'.repeat(64),'original-video-provider'],
    [directorId,'clip-1:director','agent',direction,directorRequest,'c'.repeat(64),'original-director'],
    [observerId,'clip-1:observer','agent',observationRef,observerRequestRef,'c'.repeat(64),'original-observer'],
    [avId,source.artifact_id+':av_audit','agent',reportRef,request,'d'.repeat(64),'original-av-provider']]) {
    await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
      revision_stamp,maximum_micro_usd,generated_ms,status,outcome,actual_micro_usd,artifact_id,usage_job_id,input_manifest,response_manifest,terminal_receipt,provider_request_id)
      values($1,$2,$3,$4,false,$5,'{}',$6,1,0,'complete','delivered',1,$7,$8,$9,$10,$11,$12)`,
      [id,f.run,target,category,hash,revision,artifact.artifact_id,claim.usage,manifest,response,{response_digest:response.sha256},provider]);
    if(category==='agent')await db.query('insert into morpheuswire_token_usage(id,usage_job_id,project_id,user_id,metadata) values($1,$2,$3,$4,$5)',
      [id,claim.usage,f.project,owner,{production_attempt_id:id}]);
  }
  if(avAuthorized) await db.query('insert into morpheuswire_av_observation_authorizations(attempt_id,run_id,request_profile_id,approval_reference,approval) values($1,$2,$3,$4,$5)',
    [avId,f.run,'gemini31_av_24fps_v1',request,{format:'ms.production_av_authorization/v1',source_reference:source,
      director_input_reference:input,request_reference:request,revision_stamp:revision}]);
  const diagnostic=await asset(f.project,{warnings:[]},'observation');
  await db.query('update morpheuswire_production_attempts set diagnostic_manifests=$2 where id=$1',[videoId,[diagnostic]]);
  await rpc('record_media_contract',[f.run,owner,videoId,'b'.repeat(64),source,diagnostic,[]]);
  const acceptance={acceptance_id:acceptanceId,clip_id:'clip-1',expected_revision_stamp:revision,board_revision:'board-clip',
    predecessor_take_id:null,input_reference:input,direction_reference:direction,request_reference:request,
    artifact_reference:source,observation_reference:observationRef,observation_evidence_reference:evidenceRef,
    video_attempt_id:videoId,director_attempt_id:directorId,observer_attempt_id:observerId,delivered_start_ms:0,delivered_end_ms:5000};
  const candidate={format:'ms.director_review/v1',stage:'clips',target_id:'clip-1',revision_stamp:revision,
    artifact_reference:source,observation_reference:observationRef,acceptance};
  const candidateRef=await asset(f.project,candidate);
  const verdict={...f.verdict,verdict_id:randomUUID(),stage:'clips',target_id:'clip-1',revision_stamp:revision,
    candidate_reference:candidateRef,observation_reference:observationRef,observer_attempt_id:observerId,
    retained_differences:observation.differences,retained_uncertainties:observation.uncertainties};
  const verdictRef=await asset(f.project,verdict,'observation');
  const args=[f.run,owner,verdict.verdict_id,'clips','clip-1',revision,candidateRef,encoded(candidate),encoded(observation),
    encoded(observerRequest),encoded(observerInput),verdictRef,encoded(verdict),claim.job,claim.fence,1];
  const record={format:'morpheus.clip_acceptance/v1',intent_sha256:'a'.repeat(64),operation:'image_to_video',request_digest:'b'.repeat(64),
    artifact:source,input,direction,request,observation:observationRef,observation_evidence:evidenceRef,
    director_request:directorRequest,observer_request:observerRequestRef,director_attempt_id:directorId,
    observer_attempt_id:observerId,video_attempt_id:videoId,delivery:{start_ms:0,end_ms:5000},
    timing:{generated_duration_ms:5000,target_duration_ms:5000,returned_duration_ms:5000,delivered_start_ms:0,delivered_end_ms:5000},measured_media:{duration_ms:5000},
    frame_takes:[{frame_id:'frame-1',acceptance_id:frame.acceptance.id,artifact:f.record.artifact}],
    review:{mode:'automatic',actor:'machine',reason:verdict.reason,reviewer_user_id:null,machine_verdict_reference:verdictRef}};
  return {...f,...claim,revision,acceptanceId,args,record,avId,observerId,videoId,candidateRef,continuation};
}
const acceptClip=f=>rpc('commit_clip_acceptance',[f.run,owner,f.acceptanceId,'clip-1',f.revision,'board-clip',null,f.record,f.job,f.fence,1]);

async function reserveAVFixture() {
  const f=await clipMachine({avAuthorized:false});
  await db.query("update morpheuswire_production_budgets set plan=jsonb_set(plan,'{authorized_micro_usd}','20000000') where id=$1",[f.run]);
  const evidence=await asset(f.project,{primary:'synthetic indexed evidence'});
  evidence.sha256='dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8';
  const evidenceKey=f.project+'/ms/production/manifest/'+evidence.artifact_id+'/'+evidence.sha256;
  evidence.durable_uri='supabase://assets/'+evidenceKey;
  await db.query('update morpheuswire_project_assets set checksum_sha256=$2,storage_object_path=$3 where id=$1',[evidence.artifact_id,evidence.sha256,evidenceKey]);
  const authority={format:'ms.production_av_authorization/v1',project_id:f.project,owner_user_id:owner,run_id:f.run,
    source_reference:f.record.artifact,director_input_reference:f.record.input,request_reference:f.record.request,
    request_profile_ids:['gemini31_av_24fps_v1'],actor:'machine',policy:'automatic_clear',reviewer_user_id:null,
    evidence_sha256:evidence.sha256,evidence_reference:evidence,automatic_acceptance:false,revision_stamp:f.revision,
    recorded_at:'2026-09-06T00:00:00Z'};
  const authorityRef=await asset(f.project,authority),attempt=randomUUID();
  const price={revision:'tariff',provider:'replicate',model:'google/gemini-3.1-pro',operation:'av_observation',
    recorded_at:authority.recorded_at,fixed_micro_usd:0,surcharge_basis_points:0,fees_and_taxes_included:false,
    additional_max_micro_usd:426048,maximum_micro_usd:5800000,meters:[
      {name:'input_tokens',micro_usd_per_unit:4,units_per_price:1,maximum_quantity:1048576},
      {name:'output_tokens',micro_usd_per_unit:18,units_per_price:1,maximum_quantity:65536}]};
  const args=[f.run,owner,attempt,f.record.artifact.artifact_id+':av_audit','d'.repeat(64),price,f.revision,
    f.record.request,f.usage,authorityRef,encoded(authority)];
  const first=await rpc('reserve_production_av_observation',args),before=await business(f);
  return {f,args,first,before,attempt};
}

test('production AV reserves once under the run budget and begins only under the current fence',async()=>{
  const {f,args,first,before,attempt}=await reserveAVFixture();
  assert.equal(first.status,'reserved');
  assert.deepEqual(await rpc('reserve_production_av_observation',args),first);
  assert.deepEqual(await business(f),before);
  await assert.rejects(rpc('begin_av_observation',[f.run,owner,attempt,f.job,randomUUID(),1,'d'.repeat(64)]),/fence/);
  const begun=await rpc('begin_av_observation',[f.run,owner,attempt,f.job,f.fence,1,'d'.repeat(64)]);
  assert.equal(begun.may_submit,true);
  assert.equal((await rpc('begin_av_observation',[f.run,owner,attempt,f.job,f.fence,1,'d'.repeat(64)])).may_submit,false);
});

async function failedAVFixture(patch={}) {
  const fixture=await reserveAVFixture(),{f,args,attempt}=fixture;
  await rpc('begin_av_observation',[f.run,owner,attempt,f.job,f.fence,1,args[4]]);
  const response={id:randomUUID(),model:'google/gemini-3.1-pro',version:'hidden',status:'failed',output:null,
    error:'Prediction failed: Async prediction failed: ValueError: Unknown mime type: Could not determine the mimetype for your file\n    please set the `mime_type` argument',
    metrics:{predict_time:2.8,total_time:2.9},...patch};
  const responseRef=await asset(f.project,response,'observation');
  await rpc('record_production_receipt',[f.run,owner,attempt,args[4],response.id,
    {provider:'replicate',model:'google/gemini-3.1-pro',operation:'av_observation',request_id:response.id,response_digest:responseRef.sha256}]);
  await rpc('record_production_response',[f.run,owner,attempt,args[4],response.id,responseRef]);
  const proof={format:'ms.av_failed_input_receipt/v1',actor:'machine',request_digest:args[4],provider_request_id:response.id,
    response_reference:responseRef,actual_micro_usd:0,policy:{format:'ms.replicate_failed_input_policy/v1',
      source_url:'https://replicate.com/docs/topics/billing#failed-and-canceled-runs',verified_at:'2026-09-07',
      scope:'official_google_gemini_mime_preprocessing_failure',quote:'For all models, if a run fails, we don’t charge you.'}};
  const proofRef=await asset(f.project,proof,'observation');
  await rpc('record_production_diagnostic',[f.run,owner,attempt,args[4],proofRef]);
  return {...fixture,settle:[f.run,owner,attempt,encoded(response),proofRef,encoded(proof),f.job,f.fence,1]};
}

test('known failed AV input settles once from exact receipt and permits one bounded successor',async()=>{
  const {f,args,attempt,settle}=await failedAVFixture();
  const before=(await db.query('select * from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  const result=await rpc('settle_av_input_failure',settle);
  assert.equal(result.outcome,'provider_failed');assert.equal(result.actual_micro_usd,0);assert.equal(result.artifact_id,null);
  assert.deepEqual(await rpc('settle_av_input_failure',settle),result);
  const after=(await db.query('select * from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  assert.equal(before.held_micro_usd-after.held_micro_usd,5800000);
  assert.equal(after.committed_micro_usd,before.committed_micro_usd);
  const usage=(await db.query('select * from morpheuswire_token_usage where id=$1',[attempt])).rows[0];
  assert.equal(usage.input_tokens,0);assert.equal(usage.output_tokens,0);assert.equal(usage.metadata.token_counts_observed,false);
  const successor=(await db.query("select extensions.uuid_generate_v5($1,'av-input-repair/v1') id",[attempt])).rows[0].id;
  const retry=[...args];retry[2]=successor;retry[4]='e'.repeat(64);
  const reserved=await rpc('reserve_production_av_observation',retry);
  assert.equal(reserved.repair,true);assert.equal(reserved.purpose,'contract_repair');
  assert.deepEqual(await rpc('reserve_production_av_observation',retry),reserved);
  const extra=[...retry];extra[2]=randomUUID();
  await assert.rejects(rpc('reserve_production_av_observation',extra),/already_authorized/);
  const lineage=(await db.query('select predecessor_attempt_id from morpheuswire_av_observation_authorizations where attempt_id=$1',[successor])).rows[0];
  assert.equal(lineage.predecessor_attempt_id,attempt);
  assert.equal(usage.request_kind,'other');
  await rpc('begin_av_observation',[f.run,owner,successor,f.job,f.fence,1,retry[4]]);
  const findings={source_sha256:f.record.artifact.sha256,visual_findings:[],dialogue:[],speaker_matches:[],
    uncertainties:['Slight bobbing; identity unchanged.'],automatic_acceptance:false};
  const response={id:randomUUID(),status:'succeeded',output:['```json\n',encoded(findings),'\n```']},
    responseRef=await asset(f.project,response,'observation');
  const original={format:'ms.operator_av_report/v1',request_profile_id:'gemini31_av_24fps_v1',
    source_reference:f.record.artifact,provider_response_reference:responseRef,request_digest:retry[4],
    provider_request_id:response.id,findings:null,contract_warnings:['Expected JSON'],automatic_acceptance:false};
  const output=await asset(f.project,original,'observation');
  await rpc('record_production_receipt',[f.run,owner,successor,retry[4],response.id,
    {provider:'replicate',request_id:response.id,response_digest:responseRef.sha256}]);
  await rpc('record_production_response',[f.run,owner,successor,retry[4],response.id,responseRef]);
  const cost={basis:'provider_metrics_at_authorized_tariff',request_profile_id:'gemini31_av_24fps_v1',
    evidence_sha256:'dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8',
    metrics:{token_input_count:10,token_output_count:5},input_tokens:10,output_tokens:5,
    input_micro_usd_per_token:2,output_micro_usd_per_token:12,actual_micro_usd:80};
  const params=[f.run,owner,successor,80,0,'delivered',output.artifact_id,
    {request_id:response.id,status:'succeeded',response_digest:responseRef.sha256,actual_micro_usd:80,actual_generated_ms:0},cost];
  const delivered=await rpc('settle_av_observation',params);
  assert.equal(delivered.outcome,'delivered');assert.equal(delivered.actual_micro_usd,80);
  assert.deepEqual(await rpc('settle_av_observation',params),delivered);
  const normalized={...original,findings,contract_warnings:[]},normalizedRef=await asset(f.project,normalized,'observation');
  const norm=[f.run,owner,successor,output,encoded(original),encoded(response),normalizedRef,encoded(normalized),f.job,f.fence,1];
  const stale=[...norm];stale[9]=randomUUID();
  await assert.rejects(rpc('record_av_report_normalization',stale),/fence/);
  const changed={...normalized,findings:{...findings,uncertainties:[]}},changedRef=await asset(f.project,changed,'observation');
  const forged=[...norm];forged[6]=changedRef;forged[7]=encoded(changed);
  await assert.rejects(rpc('record_av_report_normalization',forged),/changed_findings/);
  await assert.rejects(db.query('insert into morpheuswire_av_report_normalizations(attempt_id,run_id,original_reference,report_reference,response_reference,actor) values($1,$2,$3,$4,$5,$6)',
    [successor,f.run,output,normalizedRef,responseRef,'machine']),/permission denied/);
  const beforeNormalization=await business(f);
  const acceptanceEvidence={source:f.record.artifact,av_observation:{attempt_id:successor,report_reference:normalizedRef},
    full_av_report:normalized,full_av_report_canonical:encoded(normalized)};
  await assert.rejects(rpc('require_clip_av_evidence',[f.run,owner,f.record.artifact,acceptanceEvidence]),/settlement_mismatch/);
  await rpc('record_av_report_normalization',norm);await rpc('record_av_report_normalization',norm);
  await rpc('require_clip_av_evidence',[f.run,owner,f.record.artifact,acceptanceEvidence]);
  assert.deepEqual(await business(f),beforeNormalization);
  const normalizedRow=(await db.query('select * from morpheuswire_av_report_normalizations where attempt_id=$1',[successor])).rows[0];
  assert.deepEqual(normalizedRow.report_reference,normalizedRef);assert.deepEqual(normalizedRow.original_reference,output);
  assert.equal(normalizedRow.actor,'machine');
});

for(const [name,patch] of [['canceled',{status:'canceled'}],['unknown error',{error:'other failure'}],
    ['output',{output:['some analysis']}],['billing',{metrics:{token_input_count:10}}]])
test('AV '+name+' cannot be priced as a known zero-cost input failure',async()=>{
  const {f,settle}=await failedAVFixture(patch),before=await business(f);
  await assert.rejects(rpc('settle_av_input_failure',settle),/nonbillable/);
  assert.deepEqual(await business(f),before);
});

test('failed AV settlement rejects stale fencing and mismatched receipt bytes',async()=>{
  const {f,settle}=await failedAVFixture(),before=await business(f);
  const stale=[...settle];stale[7]=randomUUID();
  await assert.rejects(rpc('settle_av_input_failure',stale),/fence/);
  const changed=[...settle];changed[3]='{}';
  await assert.rejects(rpc('settle_av_input_failure',changed),/evidence_hash/);
  assert.deepEqual(await business(f),before);
});

test('AV input retry cannot exceed the authorized repair-call limit',async()=>{
  const {f,args,attempt,settle}=await failedAVFixture();
  await rpc('settle_av_input_failure',settle);
  await db.query("update morpheuswire_production_budgets set plan=jsonb_set(plan,'{contract_repair_call_cap}','0') where id=$1",[f.run]);
  const successor=(await db.query("select extensions.uuid_generate_v5($1,'av-input-repair/v1') id",[attempt])).rows[0].id;
  const retry=[...args];retry[2]=successor;retry[4]='e'.repeat(64);
  const before=await business(f);
  await assert.rejects(rpc('reserve_production_av_observation',retry),/limit|capacity|cap/);
  assert.deepEqual(await business(f),before);
});
test('frames dispatch video after settlement, and a machine clip commits once with retained discrepancies',async()=>{
  const f=await clipMachine();const before=await business(f);
  await rpc('record_machine_take_verdict',f.args);
  const first=await acceptClip(f),again=await acceptClip(f);
  assert.equal(again.replayed,true);assert.deepEqual(first.acceptance,again.acceptance);
  assert.equal(first.acceptance.record.review.reviewer_user_id,null);
  assert.deepEqual((await business(f)).attempts,before.attempts);
});
test('automatic_clear clip commits sampled evidence without an observer attempt or machine verdict',async()=>{
  const f=await clipMachine();
  const beforeHolds=(await db.query('select held_micro_usd,normal_held_micro_usd,counters from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  const commitmentId=randomUUID(),observerMaximum=100,avMaximum=5800000;
  await db.query(`insert into morpheuswire_observer_commitments values($1,$2,'clips','clip-1',$3,$4,false,'held',null,null)`,
    [commitmentId,f.run,f.videoId,observerMaximum]);
  await db.query(`insert into morpheuswire_av_commitments values($1,$2,$3,$4,false,'held',now())`,
    [f.videoId,f.run,commitmentId,avMaximum]);
  await db.query(`update morpheuswire_production_budgets set held_micro_usd=held_micro_usd+$2,
    normal_held_micro_usd=normal_held_micro_usd+$2,
    counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint+2)) where id=$1`,
    [f.run,observerMaximum+avMaximum]);
  const observation={format:'morpheus.observation/v1',observation_id:'clip-clear',artifact_id:f.record.artifact.artifact_id,
    intent_id:'clip-1',modality:'sampled_video',context_manifest_id:'clip-context',differences:[],
    uncertainties:['No paid observer inspected the full audiovisual stream.'],
    evidence:[{artifact_id:f.record.artifact.artifact_id}],recommendation:'accept'};
  const evidence={format:'morpheus.video_samples/v1',clip_id:'clip-1',source:f.record.artifact,
    measured_media:{duration_ms:5000},samples:[]};
  f.record.observation=await asset(f.project,observation,'observation');
  f.record.observation_evidence=await asset(f.project,evidence);
  delete f.record.observer_attempt_id;
  delete f.record.observer_request;
  f.record.review={mode:'automatic',reason:'automatic_clear sampled-video acceptance',reviewer_user_id:null};
  const accepted=await acceptClip(f);
  assert.equal(accepted.acceptance.record.review.mode,'automatic');
  assert.equal(accepted.acceptance.record.observer_attempt_id,undefined);
  assert.equal(accepted.acceptance.record.timing.returned_duration_ms,5000);
  assert.equal((await db.query('select state from morpheuswire_observer_commitments where id=$1',[commitmentId])).rows[0].state,'canceled');
  assert.equal((await db.query('select state from morpheuswire_av_commitments where media_attempt_id=$1',[f.videoId])).rows[0].state,'canceled');
  const released=(await db.query('select held_micro_usd,normal_held_micro_usd,counters from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  assert.equal(Number(released.held_micro_usd),Number(beforeHolds.held_micro_usd));
  assert.equal(Number(released.normal_held_micro_usd),Number(beforeHolds.normal_held_micro_usd));
  assert.equal(Number(released.counters.agent_call_cap),Number(beforeHolds.counters.agent_call_cap));
});
for(const failure of ['missing_verdict','unsettled_av','changed_audio_source','human_actor','wrong_frames','wrong_interval'])test('machine clip rejects '+failure,async()=>{
  const f=await clipMachine();
  if(failure==='unsettled_av')await db.query("update morpheuswire_production_attempts set status='submitted' where id=$1",[f.avId]);
  if(failure==='changed_audio_source')await db.query("update morpheuswire_production_attempts set provider_request_id='different' where id=$1",[f.avId]);
  if(['unsettled_av','changed_audio_source'].includes(failure)) {
    await assert.rejects(rpc('record_machine_take_verdict',f.args),/machine_full_av/);return;
  }
  if(failure!=='missing_verdict')await rpc('record_machine_take_verdict',f.args);
  if(failure==='human_actor')f.record.review={mode:'human',reason:'stale browser',reviewer_user_id:owner};
  if(failure==='wrong_frames')f.record.frame_takes[0].acceptance_id=randomUUID();
  if(failure==='wrong_interval')f.record.delivery.end_ms=4000;
  await assert.rejects(acceptClip(f),/machine|production_clip/);
});
test('stale browser cannot record a human review on an autonomous candidate',async()=>{
  const f=await machine(),id=randomUUID();
  await rpc('publish_production_review',[f.run,owner,id,'frames','frame-1',stamp,f.args[6],f.job,f.fence,1]);
  await assert.rejects(rpc('decide_production_review',[f.run,owner,id,stamp,'approved','Stale browser']),/production_machine_managed/);
});
test('exhausted repair limits produce a durable blocked verdict instead of another attempt',async()=>{
  const f=await machine({blocking:true});
  await db.query("update morpheuswire_production_budgets set counters=jsonb_set(counters,'{image_attempt_cap}','18') where id=$1",[f.run]);
  const reason=await rpc('machine_repair_block_reason',[f.run,owner,'frames','frame-1']);
  assert.match(reason,/image_attempt_cap exhausted/);
  const verdict={...f.verdict,decision:'blocked',reason},args=[...f.args];
  args[11]=await asset(f.project,verdict,'observation');args[12]=encoded(verdict);
  assert.equal((await rpc('record_machine_take_verdict',args)).verdict.decision,'blocked');
  const take=await accept(f);assert.equal(take.acceptance.record.review.reviewer_user_id,null);
});

async function fixture({automatic=false,ready=false}={}) {
  const project='auto-'+randomUUID(),run=randomUUID();
  await db.query('insert into user_projects values($1,$2)',[project,owner]);
  const context={format:'ms.director_runtime/v1',mode:'ms.director',run_id:run,project_id:project,authoring_revision:'story',
    revision_stamp:stamp,review_policy:automatic?'automatic_clear':'human_every_frame',refs:{},prerequisites:ready?[]:['coverage']};
  const ref=await asset(project,context),args=[run,project,owner,plan,context,ref];
  if(!automatic) await rpc('create_production_run',args);
  return {project,run,context,ref,args};
}
async function create(f) {return rpc('create_automatic_run',[f.run,f.project,owner,plan,encoded(f.context),f.ref,build]);}
async function proposal(f) {
  const context={...f.context,review_policy:'automatic_clear'},next=await asset(f.project,context);
  const value={format:'ms.automatic_policy_amendment/v1',amendment_id:randomUUID(),run_id:f.run,project_id:f.project,
    owner_user_id:owner,expected_version:1,old_context_reference:f.ref,new_context_reference:next,new_context_canonical:encoded(context),
    revision_stamp:stamp,plan,review_policy:'automatic_clear',reason:'Continue sequentially within the unchanged budget.'};
  return value;
}
async function amend(f,value=undefined,user=owner) {
  value??=await proposal(f);const ref=await asset(f.project,value);
  return rpc('amend_automatic_policy',[user,ref,encoded(value),build]);
}
async function business(f) {
  const result={};
  for(const [key,sql] of Object.entries({budget:'select to_jsonb(b) row from morpheuswire_production_budgets b where id=$1',
    attempts:'select to_jsonb(a) row from morpheuswire_production_attempts a where run_id=$1 order by id',
    reviews:'select to_jsonb(r) row from morpheuswire_production_reviews r where run_id=$1 order by id',
    slots:'select to_jsonb(s) row from morpheuswire_production_frame_slots s where run_id=$1 order by position'})) {
    result[key]=(await db.query(sql,[f.run])).rows;
  }
  return result;
}

test('one budget transaction creates exactly one preparation queue and replay survives later preparation',async()=>{
  const f=await fixture({automatic:true});await create(f);
  const first=(await db.query('select * from morpheuswire_pipeline_jobs where project_id=$1',[f.project])).rows;
  assert.equal(first.length,1);assert.equal(first[0].job_key,'production_prepare');assert.equal(first[0].payload.worker_origin,'railway-prod');
  await create(f);
  await db.query(`update morpheuswire_production_runs set version=2,status='ready',context=jsonb_set(context,'{prerequisites}','[]') where run_id=$1`,[f.run]);
  assert.equal((await create(f)).version,2);
  assert.equal((await db.query('select * from morpheuswire_pipeline_jobs where project_id=$1',[f.project])).rows.length,1);
  assert.equal((await db.query('select * from morpheuswire_automatic_dispatches where run_id=$1',[f.run])).rows.length,1);
});
test('ordinary run creation cannot bypass atomic automatic start',async()=>{
  const f=await fixture({automatic:true});await assert.rejects(rpc('create_production_run',f.args),/automatic_atomic_start_required/);
  assert.equal((await db.query('select * from morpheuswire_production_budgets where id=$1',[f.run])).rows.length,0);
});
test('active project work rolls back the entire new automatic budget and intent',async()=>{
  const f=await fixture({automatic:true});
  await db.query(`insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status) values($1,$2,$3,'old-work','running')`,[randomUUID(),f.project,owner]);
  await assert.rejects(create(f),/automatic_start_active_work/);
  assert.equal((await db.query('select * from morpheuswire_production_budgets where id=$1',[f.run])).rows.length,0);
  assert.equal((await db.query('select * from morpheuswire_automatic_continuations where run_id=$1',[f.run])).rows.length,0);
});
test('idle policy amendment preserves unknown liabilities and existing human facts',async()=>{
  const f=await fixture({ready:true});
  const oldJob=randomUUID(),paid=randomUUID(),reviewId=randomUUID();
  await db.query(`insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,payload)
    values($1,$2,$3,'frame_generation','error',$4)`,[oldJob,f.project,owner,{ms_director:{run_id:f.run},old_diagnostic:'retained historical failure'}]);
  const oldInput=await asset(f.project,{paid_request:'original unchanged body'});
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status,provider_request_id,input_manifest)
    values($1,$2,'original:owner','agent',false,$3,'{}',$4,2598304,0,'submitted','original-uncertain-provider',$5)`,
    [paid,f.run,'d'.repeat(64),stamp,oldInput]);
  await db.query(`insert into morpheuswire_production_reviews(id,run_id,stage,target_id,revision_stamp,candidate_reference,job_id)
    values($1,$2,'frames','frame-1',$3,$4,$5)`,[reviewId,f.run,stamp,oldInput,oldJob]);
  await db.query(`update morpheuswire_production_budgets set held_micro_usd=2598304,committed_micro_usd=2473308 where id=$1`,[f.run]);
  const before=await business(f),p=await proposal(f),first=await amend(f,p);
  assert.deepEqual(await business(f),before);assert.equal(first.resulting_version,2);
  const updated=(await db.query('select * from morpheuswire_production_runs where run_id=$1',[f.run])).rows[0];
  assert.deepEqual(updated.context,{...f.context,review_policy:'automatic_clear'});
  assert.deepEqual(await amend(f,p),first);
  const jobs=(await db.query('select * from morpheuswire_pipeline_jobs where project_id=$1',[f.project])).rows;
  assert.equal(jobs.length,1);assert.equal(jobs[0].job_key,'frame_generation');
  assert.equal(jobs[0].id,oldJob);
  const dispatch=(await db.query('select * from morpheuswire_automatic_dispatches where run_id=$1',[f.run])).rows[0];
  assert.equal(dispatch.job_before.payload.old_diagnostic,'retained historical failure');
  const grants=(await db.query('select * from morpheuswire_media_execution_authorizations where project_id=$1',[f.project])).rows;
  assert.equal(grants.length,1);assert.equal(grants[0].metadata.production_run_id,f.run);
  assert.equal(grants[0].metadata.budget_revision,stamp.budget_revision);assert.equal(grants[0].actor_id,owner);
});
for(const [name,mutate] of Object.entries({owner:p=>p.owner_user_id=other,version:p=>p.expected_version=2,
  source:p=>{const c=JSON.parse(p.new_context_canonical);c.refs={source:'forged'};p.new_context_canonical=encoded(c);},
  budget:p=>p.plan={...plan,authorized_micro_usd:99999999},board:p=>p.revision_stamp={...stamp,board_revision:'different'},
  extra:p=>p.unapproved=true})) test('amendment rejects '+name+' changes atomically',async()=>{
  const f=await fixture(),p=await proposal(f),before=await business(f);mutate(p);
  await assert.rejects(amend(f,p));assert.deepEqual(await business(f),before);
  assert.equal((await db.query('select * from morpheuswire_automatic_dispatches where run_id=$1',[f.run])).rows.length,0);
});
for(const status of ['running','queued','cancel_requested','paused']) test('amendment preserves '+status+' control',async()=>{
  const f=await fixture();await db.query(`insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status) values($1,$2,$3,'old-work',$4)`,[randomUUID(),f.project,owner,status]);
  await assert.rejects(amend(f),/automatic_amendment_active_work/);
});
test('hosted default ALL grants cannot mutate audit facts or invoke private cores',async()=>{
  for(const table of ['production_policy_amendments','machine_take_verdicts','machine_look_verdicts','automatic_continuations','automatic_dispatches']) {
    for(const privilege of ['INSERT','UPDATE','DELETE','TRUNCATE']) {
      assert.equal((await db.query('select has_table_privilege($1,$2,$3) allowed',['service_role','morpheuswire_'+table,privilege])).rows[0].allowed,false);
    }
  }
  for(const role of ['anon','authenticated']) assert.equal((await db.query(`select has_function_privilege($1,
    'morpheuswire_create_automatic_run(uuid,text,uuid,jsonb,text,jsonb,text)','EXECUTE') allowed`,[role])).rows[0].allowed,false);
  assert.equal((await db.query(`select has_function_privilege('service_role',
    'morpheuswire_create_production_run_automatic_core(uuid,text,uuid,jsonb,jsonb,jsonb)','EXECUTE') allowed`)).rows[0].allowed,false);
});

async function machineLook({blocking=false}={}) {
  const f=await fixture({automatic:true}),attemptId=randomUUID(),requestId='owner-'+randomUUID();
  const plate=await asset(f.project,'supplied original plate','identity','image/jpeg');
  const catalog={project_id:f.project,catalog_revision:'catalog',story_revision:'story',look_revision:'look',entries:[{entity_id:'cast-one',variants:[
    {variant_id:'state-one',availability:'reference_pending',assets:[{artifact:plate,approval:'pending',role:'identity',width:1024,height:1024}]},
    {variant_id:'missing-variant',availability:'reference_pending',assets:[]}]}]};
  const catalogRef=await asset(f.project,catalog,'catalog'),sourcesRef=await asset(f.project,{sources:'original'});
  f.context.refs={catalog_draft:catalogRef,catalog_sources:sourcesRef};f.ref=await asset(f.project,f.context);
  await create(f);const claim=await running(f);
  const bible={bible_id:'bible-one',look_revision:'look',approval:'draft',unresolved_decisions:[],reference_artifact_ids:[plate.artifact_id],
    values:{lighting_grammar:['supplied look']},locks:[],overrides:[{scope_id:'scene-1',pointer:'/values/lighting_grammar',operation:'append',value:['blue hour']}]};
  const raw=encoded({request_id:requestId,status:'ready',result:bible});
  const response={id:'saved-owner-provider',status:'completed',model:'grok-4.6',output:[{type:'message',role:'assistant',content:[{type:'output_text',text:raw}]}]};
  const receipt={format:'storyatom.visual_authoring_receipt/v1',request_id:requestId,raw_response:raw,raw_response_sha256:sha(raw),
    status:blocking?'rejected':'accepted',response:JSON.parse(raw),result:blocking?null:bible,...(blocking?{draft_result:bible}:{})};
  const receiptRef=await asset(f.project,receipt,'observation'),responseRef=await asset(f.project,response,'observation');
  const envelopeRef=await asset(f.project,JSON.parse(raw),'observation');
  const input={format:'morpheus.owner_input/v1',task_json:encoded({OWNER_REQUEST:{phase:'visuals',request_id:requestId,
    task:{runtime_context:{project_id:f.project,bible_id:bible.bible_id,revision_stamp:stamp,catalog_draft_reference:catalogRef,
      catalog_draft:catalog,reference_artifact_ids:[plate.artifact_id]}}}})};
  const inputRef=await asset(f.project,input);
  const request={format:'morpheus.paid_story_owner/v1',input_reference:inputRef,request_digest:'e'.repeat(64),target_id:requestId+':owner',revision_stamp:stamp};
  const requestRef=await asset(f.project,request);
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
    revision_stamp,maximum_micro_usd,generated_ms,status,outcome,actual_micro_usd,artifact_id,usage_job_id,input_manifest,response_manifest,terminal_receipt,provider_request_id)
    values($1,$2,$3,'agent',false,$4,$5,$6,1,0,'complete','delivered',1,$7,$8,$9,$10,$11,'saved-owner-provider')`,
    [attemptId,f.run,request.target_id,request.request_digest,{model:'grok-4.6'},stamp,envelopeRef.artifact_id,claim.usage,requestRef,responseRef,{response_digest:responseRef.sha256}]);
  await db.query(`insert into morpheuswire_token_usage(id,usage_job_id,project_id,user_id,metadata) values($1,$2,$3,$4,$5)`,
    [attemptId,claim.usage,f.project,owner,{production_attempt_id:attemptId}]);
  const bibleRef=await asset(f.project,bible,'look');
  const candidate={format:'ms.director_review/v1',stage:'look',target_id:bible.bible_id,revision_stamp:stamp,owner_attempt_id:attemptId,
    visual_bible_reference:bibleRef,receipt_reference:receiptRef,catalog_reference:catalogRef,catalog_sources_reference:sourcesRef};
  const candidateRef=await asset(f.project,candidate),reviewId=randomUUID();
  await rpc('publish_production_review',[f.run,owner,reviewId,'look',bible.bible_id,stamp,candidateRef,claim.job,claim.fence,1]);
  const approved={...bible,approval:'approved'},approvedCatalog=structuredClone(catalog);
  approvedCatalog.entries[0].variants[0].assets[0].approval='approved';approvedCatalog.entries[0].variants[0].availability='ready';
  const look={schema_version:'1.0.0',snapshot_id:'look-one',scene_id:'scene-1',source_bible_id:bible.bible_id,look_revision:'look',
    values:{lighting_grammar:['supplied look','blue hour']},field_origins:[{pointer:'/values/lighting_grammar',source_id:'scene-1',source_revision:'look',operation:'append',locked:false}]};
  const promoted=blocking?{}:{visual_bible:await asset(f.project,approved,'look'),catalog:await asset(f.project,approvedCatalog,'catalog'),
    looks:{'scene-1':await asset(f.project,look,'look')}};
  const promotedText=blocking?{}:{visual_bible:encoded(approved),catalog:encoded(approvedCatalog),looks:{'scene-1':encoded(look)}};
  const verdict={format:'ms.machine_look_verdict/v1',verdict_id:randomUUID(),run_id:f.run,owner_user_id:owner,project_id:f.project,
    stage:'look',target_id:bible.bible_id,revision_stamp:stamp,candidate_reference:candidateRef,receipt_reference:receiptRef,
    owner_attempt_id:attemptId,policy:'automatic_clear',decision:blocking?'repair':'accept',actor:'machine',reviewer_user_id:null,
    reason:blocking?'Repair the recorded semantic, renderer-capacity or unresolved visual constraints within the approved limits; preserve the complete creative brief and locks.':
      'The exact paid visual draft preserves its supplied references and passes semantic and renderer checks.',
    look_preflight:{valid:!blocking,bible_sha256:bibleRef.sha256,issues:blocking?[{code:'conflicting-look'}]:[]},renderer_capacity:{blocked:false},unresolved_decisions:[],promoted_refs:promoted};
  const verdictRef=await asset(f.project,verdict,'observation');
  const args=[f.run,owner,verdict.verdict_id,candidateRef,encoded(candidate),receiptRef,encoded(receipt),encoded(response),
    encoded(request),encoded(input),encoded(bible),promotedText,attemptId,verdictRef,encoded(verdict),claim.job,claim.fence,1];
  return {...f,...claim,args,candidate,receipt,response,input,request,bible,verdict,promotedText,attemptId,reviewId};
}
async function promoteLook(f) {
  const context={...f.context,refs:{...f.context.refs,...f.verdict.promoted_refs}};
  return rpc('attach_production_context',[f.run,owner,1,context,await asset(f.project,context),f.job,f.fence,1]);
}
test('automatic look journals exact paid bytes and promotes without fabricating a human decision',async()=>{
  const f=await machineLook(),before=await business(f),first=await rpc('record_machine_look_verdict',f.args);
  assert.deepEqual(await rpc('record_machine_look_verdict',f.args),first);
  await promoteLook(f);assert.deepEqual(await business(f),before);
  const review=(await db.query('select * from morpheuswire_production_reviews where id=$1',[f.reviewId])).rows[0];
  assert.equal(review.decision,'pending');assert.equal(review.reviewer_user_id,null);assert.equal(first.verdict.actor,'machine');
  await db.query(`update morpheuswire_pipeline_jobs set status='complete' where id=$1`,[f.job]);
  assert.deepEqual(await rpc('record_machine_look_verdict',f.args),first);
});
test('repair look preserves its draft and cannot attach unjournaled approved references',async()=>{
  const f=await machineLook({blocking:true}),before=await business(f);
  assert.equal((await rpc('record_machine_look_verdict',f.args)).verdict.decision,'repair');
  assert.deepEqual(await business(f),before);
  const clean=await machineLook();await assert.rejects(promoteLook(clean),/machine_look_accept_verdict_required/);
});
for(const blocking of [false,true])test('paid raw result cannot be replaced inside a '+(blocking?'rejected':'accepted')+' SDK receipt',async()=>{
  const f=await machineLook({blocking}),args=[...f.args],bible={...f.bible,values:{lighting_grammar:['different paid result']}};
  const receipt={...f.receipt,[blocking?'draft_result':'result']:bible};
  const receiptRef=await asset(f.project,receipt,'observation'),bibleRef=await asset(f.project,bible,'look');
  const candidate={...f.candidate,receipt_reference:receiptRef,visual_bible_reference:bibleRef},candidateRef=await asset(f.project,candidate);
  const verdict={...f.verdict,candidate_reference:candidateRef,receipt_reference:receiptRef,
    look_preflight:{...f.verdict.look_preflight,bible_sha256:bibleRef.sha256}};
  args[3]=candidateRef;args[4]=encoded(candidate);args[5]=receiptRef;args[6]=encoded(receipt);args[10]=encoded(bible);
  args[13]=await asset(f.project,verdict,'observation');args[14]=encoded(verdict);
  await assert.rejects(rpc('record_machine_look_verdict',args),/machine_look_draft_mismatch/);
});
test('same-bible direct catalog or looks updates cannot bypass the journal',async()=>{
  const f=await machineLook();await rpc('record_machine_look_verdict',f.args);await promoteLook(f);
  for(const field of ['catalog','looks','visual_bible']) {
    await assert.rejects(db.query(`update morpheuswire_production_runs set context=jsonb_set(context,$2,$3) where run_id=$1`,
      [f.run,['refs',field],{}]),/machine_look_accept_verdict_required/);
  }
});
for(const field of ['owner','fence','attempt','input','response','receipt','draft','reviewer','decision','budget','catalog','scene','approval']) {
  test('machine look refuses '+field+' substitution before promotion',async()=>{
    const f=await machineLook(),args=[...f.args],before=await business(f);
    if(field==='owner')args[1]=other;
    if(field==='fence')args[16]=randomUUID();
    if(field==='attempt')args[12]=randomUUID();
    if(field==='input')args[9]=encoded({...f.input,task_json:'{}'});
    if(field==='response')args[7]=encoded({...f.response,id:'other-provider'});
    if(field==='receipt')args[6]=encoded({...f.receipt,raw_response:'another-paid-output'});
    if(field==='draft')args[10]=encoded({...f.bible,values:{lighting:'changed'}});
    if(field==='budget') {
      const v={...f.verdict,revision_stamp:{...stamp,budget_revision:'other'}};
      args[13]=await asset(f.project,v,'observation');args[14]=encoded(v);
    }
    if(['reviewer','decision'].includes(field)) {
      const v={...f.verdict,[field==='reviewer'?'reviewer_user_id':'decision']:field==='reviewer'?owner:'repair'};
      args[13]=await asset(f.project,v,'observation');args[14]=encoded(v);
    }
    if(['catalog','scene','approval'].includes(field)) {
      const v=structuredClone(f.verdict),texts=structuredClone(f.promotedText);
      if(field==='catalog') {
        const value=JSON.parse(texts.catalog);value.entries[0].variants[1].availability='ready';
        texts.catalog=encoded(value);v.promoted_refs.catalog=await asset(f.project,value,'catalog');
      }
      if(field==='approval') {
        const value=JSON.parse(texts.visual_bible);value.values.lighting='different creative policy';
        texts.visual_bible=encoded(value);v.promoted_refs.visual_bible=await asset(f.project,value,'look');
      }
      if(field==='scene') {texts.looks={};v.promoted_refs.looks={};}
      args[11]=texts;args[13]=await asset(f.project,v,'observation');args[14]=encoded(v);
    }
    await assert.rejects(rpc('record_machine_look_verdict',args));assert.deepEqual(await business(f),before);
    assert.equal((await db.query('select * from morpheuswire_machine_look_verdicts where run_id=$1',[f.run])).rows.length,0);
  });
}

async function running(f,key='production_prepare') {
  const job=(await db.query('select * from morpheuswire_pipeline_jobs where project_id=$1 and job_key=$2',[f.project,key])).rows[0];
  const usage=randomUUID(),fence=randomUUID();
  await db.query(`update morpheuswire_pipeline_jobs set status='running',project_fence_token=$2,project_fence_version=1,
    payload=payload||jsonb_build_object('ms_director_usage_job_id',$3::text) where id=$1`,[job.id,fence,usage]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status) values($1,$2,$3,$4,'running')`,[usage,f.project,owner,job.id]);
  await db.query(`insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 hour')
    on conflict(project_id) do update set status='held',lease_token=excluded.lease_token,owner_job_id=excluded.owner_job_id,
      fence_version=1,expires_at=excluded.expires_at`,[f.project,fence,job.id]);
  return {job:job.id,usage,fence};
}
async function preparedIntent() {
  const f=await fixture({automatic:true,ready:true});await create(f);const claim=await running(f);
  const args=[f.run,owner,'prepare',claim.job,claim.fence,1];
  const intent=await rpc('request_automatic_continuation',args);
  return {...f,...claim,intent,args};
}
async function finish(f,{usage=true}={}) {
  await db.query(`update morpheuswire_pipeline_jobs set status='complete',payload=payload||$2::jsonb where id=$1`,
    [f.job,{ms_director_result:{status:'complete',stage:'prepare',run_id:f.run}}]);
  await db.query(`update morpheuswire_project_execution_fences set status='released' where project_id=$1`,[f.project]);
  if(usage)await db.query(`update morpheuswire_usage_jobs set status='succeeded',completed_at=now() where id=$1`,[f.usage]);
}
test('reclaim after complete refreshes usage and fence on the same continuation intent',async()=>{
  const f=await preparedIntent();
  const prior=f.intent;
  const usage=randomUUID(),fence=randomUUID();
  await db.query(`update morpheuswire_pipeline_jobs set project_fence_token=$2,project_fence_version=2,
    payload=payload||jsonb_build_object('ms_director_usage_job_id',$3::text) where id=$1`,[f.job,fence,usage]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status) values($1,$2,$3,$4,'running')`,
    [usage,f.project,owner,f.job]);
  await db.query(`update morpheuswire_project_execution_fences set lease_token=$2,fence_version=2,owner_job_id=$3,
    status='held',expires_at=now()+interval '1 hour' where project_id=$1`,[f.project,fence,f.job]);
  const args=[f.run,owner,'prepare',f.job,fence,2];
  const refreshed=await rpc('request_automatic_continuation',args);
  assert.equal(refreshed.id,prior.id);
  assert.equal(refreshed.source_job_id,f.job);
  assert.equal(refreshed.source_usage_job_id,usage);
  assert.equal(refreshed.source_fence_token,fence);
  assert.equal(refreshed.source_fence_version,2);
  assert.notEqual(refreshed.source_usage_job_id,prior.source_usage_job_id);
  assert.notEqual(refreshed.source_fence_token,prior.source_fence_token);
  assert.deepEqual(await rpc('request_automatic_continuation',args),refreshed);
});
test('continuation records under the real fence and cannot queue until source usage finalizes',async()=>{
  const f=await preparedIntent();assert.deepEqual(await rpc('request_automatic_continuation',f.args),f.intent);
  assert.equal((await rpc('advance_automatic_continuation',[f.intent.id,build])).reason,'active_work');
  await finish(f,{usage:false});
  assert.equal((await rpc('advance_automatic_continuation',[f.intent.id,build])).reason,'usage_not_finalized');
  assert.equal((await db.query(`select * from morpheuswire_pipeline_jobs where project_id=$1 and job_key='frame_generation'`,[f.project])).rows.length,0);
  await db.query(`update morpheuswire_usage_jobs set status='succeeded',completed_at=now() where id=$1`,[f.usage]);
  const queued=await rpc('advance_automatic_continuation',[f.intent.id,build]);
  assert.equal(queued.status,'queued');assert.equal(queued.replayed,false);
  assert.deepEqual((await rpc('advance_automatic_continuation',[f.intent.id,build])).dispatch,queued.dispatch);
  assert.equal((await db.query('select * from morpheuswire_media_execution_authorizations where project_id=$1',[f.project])).rows.length,1);
});
test('a cold worker batch advances durable pending work after scratch/process loss',async()=>{
  const f=await preparedIntent();await finish(f);
  const first=await rpc('advance_pending_automatic_continuations',[build,20]);
  assert.equal(first.results.find(r=>r.intent_id===f.intent.id)?.status,'queued');
  assert.equal((await rpc('advance_pending_automatic_continuations',[build,20])).results.some(r=>r.intent_id===f.intent.id),false);
});
test('clip sweep waits for settled frame usage then dispatches exactly once without a browser',async()=>{
  const f=await machine();await rpc('record_machine_take_verdict',f.args);await accept(f);
  const intent=await rpc('request_automatic_continuation',[f.run,owner,'frames',f.job,f.fence,1]);
  await finish(f,{usage:false});
  await db.query("update morpheuswire_pipeline_jobs set payload=jsonb_set(payload,'{ms_director_result,stage}','\"frames\"') where id=$1",[f.job]);
  assert.equal((await rpc('advance_pending_automatic_continuations',[build,100])).results.some(r=>r.intent_id===intent.id),false);
  await db.query("update morpheuswire_usage_jobs set status='succeeded',completed_at=now() where id=$1",[f.usage]);
  assert.equal((await rpc('advance_pending_automatic_continuations',[build,100])).results.find(r=>r.intent_id===intent.id)?.status,'queued');
  assert.equal((await rpc('advance_pending_automatic_continuations',[build,100])).results.some(r=>r.intent_id===intent.id),false);
  const jobs=(await db.query("select * from morpheuswire_pipeline_jobs where project_id=$1 and job_key='video_generation'",[f.project])).rows;
  assert.equal(jobs.length,1);assert.equal(jobs[0].payload.ms_director.operation,'clips');
});
for (const reused of [false,true]) test(`automatic queue binds the worker's required revision (reused=${reused})`,async()=>{
  const f=await preparedIntent();await finish(f);
  if(reused)await db.query(`insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,
    expected_authoring_revision,retry_scope_revision) values($1,$2,$3,'frame_generation','error','old-story','old-story')`,
    [randomUUID(),f.project,owner]);
  const result=await rpc('advance_automatic_continuation',[f.intent.id,build]);
  const job=(await db.query('select * from morpheuswire_pipeline_jobs where id=$1',[result.dispatch.job_id])).rows[0];
  assert.equal(job.expected_authoring_revision,job.payload.authoring_revision);
  assert.equal(job.retry_scope_revision,job.payload.authoring_revision);
  assert.ok(job.expected_authoring_revision);
  assert.equal(job.status,'queued');
});
test('Stop and a late old fence cannot authorize a continuation',async()=>{
  const f=await preparedIntent();await finish(f);
  await db.query(`update morpheuswire_pipeline_jobs set status='cancelled',cancel_requested=true where id=$1`,[f.job]);
  assert.equal((await rpc('advance_automatic_continuation',[f.intent.id,build])).reason,'source_not_complete');
  await assert.rejects(rpc('request_automatic_continuation',f.args),/claim_unavailable|stale_fence/);
  assert.equal((await rpc('advance_pending_automatic_continuations',[build,20])).results.some(r=>r.intent_id===f.intent.id),false);
});

async function machine({blocking=false,policy='automatic_clear'}={}) {
  const f=await fixture({ready:true});await amend(f);const claim=await running(f,'frame_generation');
  const coverage=await asset(f.project,{coverage:'exact'},'intent');
  const slot={frame_id:'frame-1',scene_id:'scene-1',intent_sha256:'a'.repeat(64)};
  await rpc('register_frame_lane',[f.run,owner,stamp,coverage,[slot],policy,claim.job,claim.fence,1]);
  const image=await asset(f.project,'exact-purchased-image','frame','image/jpeg');
  const input=await asset(f.project,{director:'exact'}),direction=await asset(f.project,{direction:'exact'},'observation');
  const observation={observation_id:'obs-1',artifact_id:image.artifact_id,intent_id:'frame-1',modality:'still',context_manifest_id:'ctx-1',
    summary:'Exact inspected image',differences:[{severity:blocking?'blocking':'minor',description:'Visible difference retained'}],
    uncertainties:['Shadow hides a small detail'],evidence:[{artifact_id:image.artifact_id}],recommendation:'review'};
  const obsref=await asset(f.project,observation,'observation'),observerId=randomUUID(),directorId=randomUUID(),imageId=randomUUID();
  const observerInput={format:'morpheus.observer_input/v1',task_json:encoded({director_input_reference:input,
    TARGET:{artifact:image,intent_id:'frame-1',observation_id:'obs-1'},CALL:{context_manifest:{context_manifest_id:'ctx-1'}}})};
  const observerInputRef=await asset(f.project,observerInput);
  const observerRequest={format:'morpheus.paid_observer/v1',input_reference:observerInputRef,request_digest:'c'.repeat(64),target_id:'frame-1:observer',revision_stamp:stamp};
  const observerRequestRef=await asset(f.project,observerRequest);
  const response=await asset(f.project,{provider:'terminal'},'observation');
  for(const [id,target,category,artifact] of [[directorId,'frame-1:director','agent',direction],[observerId,'frame-1:observer','agent',obsref],[imageId,'frame-1','image',image]]) {
    await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
      revision_stamp,maximum_micro_usd,generated_ms,status,outcome,actual_micro_usd,artifact_id,usage_job_id,input_manifest,response_manifest,terminal_receipt)
      values($1,$2,$3,$4,false,$5,'{}',$6,1,0,'complete','delivered',1,$7,$8,$9,$10,$11)`,
      [id,f.run,target,category,'c'.repeat(64),stamp,artifact.artifact_id,claim.usage,observerRequestRef,response,{response_digest:response.sha256}]);
  }
  await db.query(`insert into morpheuswire_token_usage(id,usage_job_id,project_id,user_id,metadata) values($1,$2,$3,$4,$5)`,
    [observerId,claim.usage,f.project,owner,{production_attempt_id:observerId}]);
  const diagnostic=await asset(f.project,{warnings:[]},'observation');
  await db.query(`update morpheuswire_production_attempts set diagnostic_manifests=$2,provider_request_id='saved-media-provider' where id=$1`,[imageId,[diagnostic]]);
  await rpc('record_media_contract',[f.run,owner,imageId,'c'.repeat(64),image,diagnostic,[]]);
  const acceptance={frame_id:'frame-1',expected_revision_stamp:stamp,artifact_reference:image,observation_reference:obsref,
    input_reference:input,direction_reference:direction,image_attempt_id:imageId,observer_attempt_id:observerId,director_attempt_id:directorId};
  const candidate={format:'ms.director_review/v1',stage:'frames',target_id:'frame-1',revision_stamp:stamp,
    artifact_reference:image,observation_reference:obsref,acceptance};
  const candidateRef=await asset(f.project,candidate),verdictId=randomUUID();
  const verdict={format:'ms.machine_take_verdict/v1',verdict_id:verdictId,run_id:f.run,owner_user_id:owner,project_id:f.project,
    stage:'frames',target_id:'frame-1',revision_stamp:stamp,candidate_reference:candidateRef,observation_reference:obsref,
    observer_attempt_id:observerId,policy:'automatic_clear',decision:blocking?'repair':'accept',actor:'machine',reviewer_user_id:null,
    reason:blocking?'Blocking story, continuity or visual-contract differences require a bounded repair from the saved observation.':
      'No blocking differences were observed; retain the exact nonblocking details for subsequent direction.',
    retained_differences:observation.differences,retained_uncertainties:observation.uncertainties};
  const verdictRef=await asset(f.project,verdict,'observation');
  const args=[f.run,owner,verdictId,'frames','frame-1',stamp,candidateRef,encoded(candidate),encoded(observation),
    encoded(observerRequest),encoded(observerInput),verdictRef,encoded(verdict),claim.job,claim.fence,1];
  const record={format:'morpheus.frame_acceptance/v1',intent_sha256:slot.intent_sha256,operation:'generate',artifact:image,
    input,direction,observation:obsref,director_attempt_id:directorId,image_attempt_id:imageId,observer_attempt_id:observerId,
    review:{mode:'automatic',reason:verdict.reason,reviewer_user_id:null,machine_verdict_reference:verdictRef}};
  return {...f,...claim,args,record,verdict,candidate,observerId,observerInput,observerRequest};
}
async function accept(f) {return rpc('commit_frame_acceptance',[f.run,owner,randomUUID(),'frame-1',stamp,'board-next',null,f.record,f.job,f.fence,1]);}
test('automatic scene opening accepts nonblocking differences and uncertainty with exact machine provenance',async()=>{
  const f=await machine();const first=await rpc('record_machine_take_verdict',f.args);
  assert.deepEqual(first.verdict,f.verdict);assert.deepEqual(await rpc('record_machine_take_verdict',f.args),first);
  const take=await accept(f);assert.equal(take.acceptance.record.review.reviewer_user_id,null);
  assert.deepEqual(first.observation.uncertainties,f.verdict.retained_uncertainties);
  assert.equal((await db.query('select * from morpheuswire_production_reviews where run_id=$1',[f.run])).rows.length,0);
});
test('blocking observer evidence is retained but does not gate automatic frame acceptance',async()=>{
  const f=await machine({blocking:true});
  const take=await accept(f);
  assert.equal(take.acceptance.record.review.reviewer_user_id,null);
});
test('a direct automatic frame acceptance needs no machine verdict',async()=>{
  const f=await machine();
  const take=await accept(f);
  assert.equal(take.acceptance.record.review.reviewer_user_id,null);
});
test('automatic_clear frame commits without an observer attempt and releases its earmark',async()=>{
  // The whole thin frames lane: no paid observer call, and no observation hold
  // left behind to drain held_micro_usd and agent_call_cap on the next frame.
  const f=await machine();
  const before=(await db.query('select held_micro_usd,normal_held_micro_usd,counters from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  const commitmentId=randomUUID(),observerMaximum=100;
  await db.query(`insert into morpheuswire_observer_commitments values($1,$2,'frames','frame-1',$3,$4,false,'held',null,null,$5,$6)`,
    [commitmentId,f.run,f.record.image_attempt_id,observerMaximum,f.record.director_attempt_id,randomUUID()]);
  await db.query(`update morpheuswire_production_budgets set held_micro_usd=held_micro_usd+$2,
    normal_held_micro_usd=normal_held_micro_usd+$2,
    counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint+1)) where id=$1`,
    [f.run,observerMaximum]);
  const observation={format:'morpheus.observation/v1',observation_id:'frame-clear',artifact_id:f.record.artifact.artifact_id,
    intent_id:'frame-1',modality:'still',context_manifest_id:'ctx-1',differences:[],
    uncertainties:['No paid observer inspected this frame.'],evidence:[{artifact_id:f.record.artifact.artifact_id}],
    recommendation:'accept'};
  f.record.observation=await asset(f.project,observation,'observation');
  delete f.record.observer_attempt_id;
  f.record.review={mode:'automatic',reason:'automatic_clear sequential frame acceptance',reviewer_user_id:null};
  const accepted=await accept(f);
  assert.equal(accepted.acceptance.record.observer_attempt_id,undefined);
  assert.equal((await db.query('select state from morpheuswire_observer_commitments where id=$1',[commitmentId])).rows[0].state,'canceled');
  const released=(await db.query('select held_micro_usd,normal_held_micro_usd,counters from morpheuswire_production_budgets where id=$1',[f.run])).rows[0];
  assert.equal(Number(released.held_micro_usd),Number(before.held_micro_usd));
  assert.equal(Number(released.normal_held_micro_usd),Number(before.normal_held_micro_usd));
  assert.equal(Number(released.counters.agent_call_cap),Number(before.counters.agent_call_cap));
});
test('legacy automatic policy still requires the scene opening human review',async()=>{
  const f=await machine({policy:'automatic_clear_after_scene_opening'});await rpc('record_machine_take_verdict',f.args);
  await assert.rejects(accept(f),/production_frame_human_review_required/);
});
for(const field of ['target','context','input','reviewer','decision','cost','fence'])test('machine verdict refuses changed '+field+' evidence',async()=>{
  const f=await machine();const args=[...f.args];
  if(field==='target')args[4]='frame-other';
  if(field==='context')args[5]={...stamp,board_revision:'other'};
  if(field==='fence')args[14]=randomUUID();
  if(field==='input')args[10]=encoded({...f.observerInput,task_json:'{}'});
  if(['reviewer','decision'].includes(field)) {
    const v={...f.verdict,[field==='reviewer'?'reviewer_user_id':'decision']:field==='reviewer'?owner:'repair'};
    args[11]=await asset(f.project,v,'observation');args[12]=encoded(v);
  }
  if(field==='cost')await db.query('update morpheuswire_token_usage set metadata=$2 where id=$1',[f.observerId,{}]);
  await assert.rejects(rpc('record_machine_take_verdict',args));
  assert.equal((await db.query('select * from morpheuswire_machine_take_verdicts where run_id=$1',[f.run])).rows.length,0);
});

async function unrenderedReplan() {
  const f=await fixture({automatic:true,ready:true});
  const oldLane={format:'morpheus.clip_lane/v1',clip_intents:[{clip_id:'clip-1',scene_id:'scene-1',required_frame_ids:['frame-1'],description:'verbose'}]};
  const oldRef=await asset(f.project,oldLane,'intent');
  f.context.refs.clip_lane=oldRef;f.ref=await asset(f.project,f.context);await create(f);
  const claim=await running(f),oldSlots=[{clip_id:'clip-1',scene_id:'scene-1',required_frame_ids:['frame-1'],intent_sha256:sha(encoded(oldLane.clip_intents[0]))}];
  await rpc('register_clip_lane',[f.run,owner,stamp,oldRef,oldSlots,'automatic_clear',claim.job,claim.fence,1]);
  const nextLane={...oldLane,clip_intents:[{...oldLane.clip_intents[0],description:'concise'}]};
  const nextRef=await asset(f.project,nextLane,'intent'),nextContext={...f.context,refs:{...f.context.refs,clip_lane:nextRef}};
  const nextContextRef=await asset(f.project,nextContext),id=randomUUID(),requestId='owner_'+randomUUID();
  const responseText=JSON.stringify({request_id:requestId,status:'ready',result:nextLane},null,2);
  const raw=await asset(f.project,JSON.parse(responseText),'observation'),request=await asset(f.project,{requestId});
  const providerResponse={id:'paid-provider',status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text:responseText}]}]};
  const providerRef=await asset(f.project,providerResponse,'observation');
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,purpose,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status,outcome,actual_micro_usd,artifact_id,
    usage_job_id,input_manifest,response_manifest,terminal_receipt,provider_request_id)
    values($1,$2,$3,'agent',true,'semantic_replan',$4,'{}',$5,1,0,'complete','delivered',1,$6,$7,$8,$8,'{}','paid-provider')`,
    [id,f.run,requestId+':owner','d'.repeat(64),stamp,raw.artifact_id,claim.usage,request]);
  await db.query('update morpheuswire_production_attempts set response_manifest=$2,terminal_receipt=$3 where id=$1',
    [id,providerRef,{response_digest:providerRef.sha256}]);
  const receipt={format:'storyatom.clip_authoring_receipt/v1',request_id:requestId,status:'accepted',result:nextLane,
    result_sha256:nextRef.sha256,raw_response:responseText,raw_response_sha256:sha(responseText)};
  await db.query('insert into morpheuswire_token_usage(id,usage_job_id,project_id,user_id) values($1,$2,$3,$4)',[id,claim.usage,f.project,owner]);
  const receiptRef=await asset(f.project,receipt,'observation'),slots=[{...oldSlots[0],intent_sha256:sha(encoded(nextLane.clip_intents[0])),intent_canonical:encoded(nextLane.clip_intents[0])}];
  return {...f,...claim,id,oldRef,nextRef,nextContextRef,slots,args:[f.run,owner,1,oldRef,nextContext,nextContextRef,id,
    receiptRef,encoded(receipt),slots,claim.job,claim.fence,1,encoded(nextContext),encoded(nextLane),encoded(providerResponse)]};
}
test('unrendered clip replan preserves all accounting and immutable history, and replays once',async()=>{
  const f=await unrenderedReplan(),before=await business(f);
  const changed=await rpc('replan_unrendered_clip_lane',f.args);
  assert.equal(changed.version,2);assert.deepEqual(changed.context.refs.clip_lane,f.nextRef);
  assert.deepEqual(await business(f),before);
  const history=(await db.query('select * from morpheuswire_production_clip_replans where run_id=$1',[f.run])).rows;
  assert.equal(history.length,1);assert.equal(history[0].actor,'machine');
  assert.deepEqual(history[0].previous_context.refs.clip_lane,f.oldRef);
  assert.equal((await rpc('replan_unrendered_clip_lane',f.args)).version,2);
});
for(const [name,modify,pattern] of [
  ['stale fence',async f=>{f.args[11]=randomUUID()},/fence|claim/],
  ['stale version',async f=>{f.args[2]=99},/state_conflict/],
  ['changed frame partition',async f=>{f.args[9]=[{...f.slots[0],required_frame_ids:['other']}]},/partition_conflict/],
  ['changed budget context',async f=>{f.args[4]={...f.args[4],review_policy:'human_every_clip'}},/context_conflict/],
  ['unsettled owner',async f=>{await db.query("update morpheuswire_production_attempts set terminal_receipt=null where id=$1",[f.id])},/paid_evidence_mismatch/],
  ['missing usage identity',async f=>{await db.exec('reset role');await db.query('delete from morpheuswire_token_usage where id=$1',[f.id]);await db.exec('set role service_role')},/paid_evidence_mismatch/],
  ['changed cloud context',async f=>{f.args[13]='{}'},/artifact_hash/],
  ['changed cloud lane',async f=>{f.args[14]='{}'},/artifact_hash/],
  ['changed paid response',async f=>{f.args[15]='{}'},/response_hash/],
  ['prior paid director',async f=>{await db.query("update morpheuswire_production_attempts set target_id='clip-1:director' where id=$1",[f.id])},/paid_evidence_mismatch|already_purchased/],
  ['existing clip request',async f=>{await db.query(`insert into morpheuswire_production_attempts
    select (jsonb_populate_record(null::morpheuswire_production_attempts,to_jsonb(a)||$2::jsonb)).*
    from morpheuswire_production_attempts a where id=$1`,[f.id,{id:randomUUID(),target_id:'clip-1:director',provider_request_id:'other-provider'}])},/already_purchased/],
]) test('unrendered clip replan rejects '+name,async()=>{
  const f=await unrenderedReplan();await modify(f);await assert.rejects(rpc('replan_unrendered_clip_lane',f.args),pattern);
  assert.equal((await db.query('select count(*) n from morpheuswire_production_clip_replans where run_id=$1',[f.run])).rows[0].n,0);
});
