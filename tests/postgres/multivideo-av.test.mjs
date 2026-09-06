// Actual installed SQL composition with synthetic records, not hosted Storage,
// paid provider, cross-session contention or generated-clip acceptance evidence.
import {before,after,beforeEach,afterEach,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db, originalDirectors;
const owner=randomUUID(),other=randomUUID();
const AV='gemini31_av_24fps_v1',MULTI='gemini31_av_24fps_three_sources_v1',AUDIO='whisper_diarization_120s_v1';
const evidenceSHA='dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8';
const sha='a'.repeat(64),hash=value=>createHash('sha256').update(value).digest('hex');
const migration=name=>readFile(new URL('../../supabase/migrations/'+name,import.meta.url),'utf8');
const revision={story_revision:'story-v1',branch_id:'branch-v1',capability_revision:'capability-v1',
  coverage_revision:'coverage-v1',budget_revision:'budget-v1',catalog_revision:'catalog-v1',
  look_revision:'look-v1',board_revision:'board-v1'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:6000000,repair_hold_micro_usd:0,
  image_attempt_cap:0,video_attempt_cap:0,agent_call_cap:2,generated_video_ms_cap:0,delivered_video_ms_cap:0,
  per_image_attempt_cap:1,per_clip_attempt_cap:1,contract_repair_call_cap:0,semantic_replan_cap:0,upper_frames:6};
async function rpc(name,args=[]) {
  const call=`public.${name}(${args.map((_,i)=>'$'+(i+1)).join(',')})`;
  try {return (await db.query(name.startsWith('claim_')?`select to_jsonb(v) result from ${call} v`:`select ${call} result`,args)).rows[0]?.result;}
  catch(error) {throw new Error(`${name}: ${error.message} (${error.code})`);}
}
async function refuses(action,pattern) {
  await db.exec('savepoint refusal');
  try {await assert.rejects(action,pattern);} finally {await db.exec('rollback to refusal;release refusal');}
}
async function asset(project,role='manifest',{checksum=sha,mime='application/json',bytes=10}={}) {
  const id=randomUUID(),path=`${project}/ms/production/${role}/${id}/${checksum}`;
  await db.query('insert into morpheuswire_project_assets values($1,$2,$3,$4,$5,$6,$7,$8,$9)',
    [id,project,'ms_artifact',checksum,bytes,'assets',path,mime,{role,namespace:'production'}]);
  return {artifact_id:id,sha256:checksum,media_type:mime,durable_uri:'supabase://assets/'+path};
}
async function document(project,value) {
  const canonical=JSON.stringify(value),reference=await asset(project,'manifest',{checksum:hash(canonical),bytes:Buffer.byteLength(canonical)});
  return {value,canonical,reference};
}
async function snapshot(run) {
  const result={};
  for(const [key,table,column] of [['attempts','morpheuswire_production_attempts','run_id'],
    ['budget','morpheuswire_production_budgets','id'],['usage','morpheuswire_token_usage','usage_job_id'],
    ['stops','morpheuswire_av_audit_stops','run_id'],['cancellations','morpheuswire_av_audit_cancellations','run_id']]) {
    const where=key==='usage'?'usage_job_id in (select u.id from morpheuswire_usage_jobs u join morpheuswire_production_budgets b on b.project_id=u.project_id where b.id=$1)':`${column}=$1`;
    result[key]=(await db.query(`select to_jsonb(t) value from ${table} t where ${where} order by to_jsonb(t)::text`,[run])).rows.map(row=>row.value);
  }
  return result;
}
async function definitions() {
  return (await db.query(`select proname,pg_get_functiondef(oid) definition from pg_proc where pronamespace='public'::regnamespace
    and proname in ('morpheuswire_reserve_director_request','morpheuswire_begin_director_request',
    'morpheuswire_settle_director_request') order by proname`)).rows;
}
async function sourceSelection({multi=true,images=0,rejected=false,predecessorTakeId=null}={}) {
  const sourceRun=randomUUID(),run=randomUUID(),project='audit_'+run.replaceAll('-','');
  await rpc('morpheuswire_create_production_budget',[sourceRun,'source',owner,plan,revision]);
  const source=await asset('source','clip',{checksum:'b'.repeat(64),mime:'video/mp4'}),media=randomUUID();
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status,provider_request_id,actual_micro_usd,artifact_id,outcome)
    values($1,$2,'clip-one','video',false,$3,'{}',$4,1,4000,'complete','source-provider',1,$5,'delivered')`,
    [media,sourceRun,sha,revision,source.artifact_id]);
  const selected={format:multi?'ms.operator_multivideo_av_selection/v1':'ms.operator_av_selection/v1',
    source_project_id:'source',user_id:owner,source_run_id:sourceRun,clip_id:'clip-one',source_reference:source,
    candidate_reference:await asset('source'),director_input_reference:await asset('source'),
    direction_reference:await asset('source','observation'),compiled_request_reference:await asset('source'),
    media_attempt_id:media,image_references:[],audit_project_id:project,audit_run_id:run,
    reason:'Synthetic SQL accounting/Stop test; never generated quality acceptance.',
    recorded_at:new Date(Date.now()-1000).toISOString(),expires_at:new Date(Date.now()+3600000).toISOString(),
    maximum_micro_usd:6000000,operator_authorized:true,automatic_acceptance:false};
  for(let i=0;i<images;i++) selected.image_references.push(await asset('source','identity',{mime:'image/jpeg'}));
  const candidate=await document('source',{format:'ms.director_review/v1',stage:'clips',target_id:selected.clip_id,
    artifact_reference:source,acceptance:{artifact_reference:source,predecessor_take_id:predecessorTakeId,
      input_reference:selected.director_input_reference,direction_reference:selected.direction_reference,
      request_reference:selected.compiled_request_reference}});
  selected.candidate_reference=candidate.reference;
  if(multi) Object.assign(selected,{request_profile_ids:[MULTI,AUDIO],rejected_review_id:rejected?randomUUID():null});
  return {run,project,sourceRun,source,media,candidate,selection:await document('source',selected)};
}
async function dispatch(value,{multi=true,actor=owner,canonical=value.selection.canonical}={}) {
  return rpc(multi?'morpheuswire_dispatch_multivideo_av_audit':'morpheuswire_dispatch_av_audit',
    [actor,value.selection.reference,canonical,'new-build']);
}
const claim=(capabilities=['operator_multivideo_av_audit/v1'])=>rpc('claim_morpheuswire_pipeline_job_with_capabilities',
  ['worker','railway-prod','new-build',capabilities]);
async function fixedIds(run,profile= MULTI) {
  const result=[];
  for(const item of [profile,AUDIO]) result.push((await db.query("select extensions.uuid_generate_v5($1,'ms.operator_av:'||$2) id",[run,item])).rows[0].id);
  return result;
}
function tariff(identity=MULTI) {
  return {revision:'tariff-v1',provider:'replicate',model:identity===AUDIO?'thomasmol/whisper-diarization':'google/gemini-3.1-pro',
    operation:identity===AUDIO?'audio_observation':'av_observation',recorded_at:'2026-09-06T00:00:00Z',
    fixed_micro_usd:0,surcharge_basis_points:0,fees_and_taxes_included:false,
    additional_max_micro_usd:identity===AUDIO?83000:426048,maximum_micro_usd:identity===AUDIO?200000:5800000,
    meters:identity===AUDIO?[{name:'compute_ms',micro_usd_per_unit:975,units_per_price:1000,maximum_quantity:120000}]:
      [{name:'input_tokens',micro_usd_per_unit:4,units_per_price:1,maximum_quantity:1048576},
       {name:'output_tokens',micro_usd_per_unit:18,units_per_price:1,maximum_quantity:65536}]};
}

async function prepare({videos=3,images=10,originalImages=images+(videos-1)*3,rejectedSourceMismatch=false}={}) {
  const predecessorTakeId=videos>1?randomUUID():null;
  const value=await sourceSelection({images:originalImages,rejected:videos===3,predecessorTakeId});
  await dispatch(value);value.job=await claim();value.ids=await fixedIds(value.run);
  value.usage=(await db.query("select extensions.uuid_generate_v5($1,'ms.operator_av:usage') id",[value.run])).rows[0].id;
  await rpc('morpheuswire_create_production_budget',[value.run,value.project,owner,plan,revision]);
  await db.query('insert into morpheuswire_usage_jobs values($1,$2,$3,null,$4,$5)',[value.usage,value.project,owner,value.job.id,'running']);
  const originals=[{reference:value.source,role:'clip',byte_size:10}];
  for(let i=1;i<videos;i++) originals.push({reference:await asset('source','clip',{mime:'video/mp4',checksum:String(i).repeat(64)}),role:'clip',byte_size:10});
  originals.push(...value.selection.value.image_references.map(reference=>({reference,role:'identity',byte_size:10})));
  originals.push({reference:value.candidate.reference,role:'manifest',byte_size:Buffer.byteLength(value.candidate.canonical)});
  const rejectedCandidate=videos===3?await document('source',{format:'ms.director_review/v1',stage:'clips',
    target_id:value.selection.value.clip_id,revision_stamp:revision,
    artifact_reference:rejectedSourceMismatch?await asset('source','clip',{mime:'video/mp4'}):originals[2].reference,
    acceptance:{artifact_reference:originals[2].reference}}):null;
  if(rejectedCandidate) originals.push({reference:rejectedCandidate.reference,role:'manifest',
    byte_size:Buffer.byteLength(rejectedCandidate.canonical)});
  const copies=[];
  for(const item of originals) copies.push({source_reference:item.reference,
    copied_reference:await asset(value.project,item.role,{mime:item.reference.media_type,checksum:item.reference.sha256,
      bytes:item.byte_size}),role:item.role,byte_size:item.byte_size});
  const roles=['current','accepted_predecessor','rejected_target'];
  const selected=value.selection.value;
  const diagnostic=await asset('source','observation'),response=await asset('source','observation');
  await db.query('update morpheuswire_production_attempts set response_manifest=$2 where id=$1',[value.media,response]);
  const sourceAttempt=(await db.query('select to_jsonb(a) value from morpheuswire_production_attempts a where id=$1',[value.media])).rows[0].value;
  const wallet=(await db.query("insert into morpheuswire_media_item_charges values($1,'source',$2,'settled',$3) returning to_jsonb(morpheuswire_media_item_charges) value",
    [randomUUID(),owner,{production_attempt_id:value.media}])).rows[0].value;
  const mediaContract=(await db.query('insert into morpheuswire_media_contract_checks values($1,$2,$3,$4,$5) returning to_jsonb(morpheuswire_media_contract_checks) value',
    [value.media,value.sourceRun,value.source,[],diagnostic])).rows[0].value;
  const authentication={attempt:sourceAttempt,wallet,media_contract:mediaContract};
  const predecessor=videos>1?(await db.query('insert into morpheuswire_production_clip_acceptances values($1,$2,$3,$4) returning to_jsonb(morpheuswire_production_clip_acceptances) value',
    [predecessorTakeId,value.sourceRun,'clip_2',{format:'morpheus.clip_acceptance/v1',artifact:originals[1].reference}])).rows[0].value:null;
  let rejectedReview=null;
  if(videos===3) {
    await db.query("insert into morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,status) values($1,'source',$2,'{}',$3,'ready')",
      [value.sourceRun,owner,selected.director_input_reference]);
    rejectedReview=(await db.query(`insert into morpheuswire_production_reviews(id,run_id,stage,target_id,revision_stamp,candidate_reference,job_id,decision,reviewer_user_id,reason)
      values($1,$2,'clips',$3,$4,$5,$6,'rejected',$7,'Exact prior target rejection') returning to_jsonb(morpheuswire_production_reviews) value`,
      [selected.rejected_review_id,value.sourceRun,selected.clip_id,revision,rejectedCandidate.reference,value.job.id,owner])).rows[0].value;
  }
  const authorityCopies=[];
  for(const reference of [diagnostic,response]) authorityCopies.push({source_reference:reference,
    copied_reference:await asset(value.project,'observation',{checksum:reference.sha256}),role:'observation',byte_size:10});
  const archive={format:'ms.multivideo_av_cloud_archive/v1',project_id:value.project,owner_user_id:owner,run_id:value.run,
    automatic_acceptance:false,semantic_audio_inspected:false,provider_frame_coverage_verified:false,
    source_reference:copies[0].copied_reference,video_references:copies.slice(0,videos).map(row=>row.copied_reference),
    image_references:copies.slice(videos,videos+images).map(row=>row.copied_reference),copies,authority_copies:authorityCopies,
    audio_reference:await asset(value.project,'observation',{mime:'audio/wav'}),source_authentication:authentication,
    source_authentication_reference:(await document(value.project,authentication)).reference,
    projection:{format:'ms.multivideo_av_projection/v1',requested_video_fps:24,
      selection:{project_id:'source',user_id:owner,run_id:value.sourceRun,clip_id:selected.clip_id,
        ...Object.fromEntries(['source_reference','candidate_reference','director_input_reference','direction_reference','compiled_request_reference'].map(key=>[key,selected[key]]))},
      source_rows:{predecessor,rejected_review:rejectedReview,current_candidate_original_json:value.candidate.canonical,
        rejected_candidate_original_json:rejectedCandidate?.canonical??null},archive_index:originals,
      videos:originals.slice(0,videos).map((item,index)=>({video_index:index+1,role:roles[index],reference:item.reference,
        full_media_evidence:{source_sha256:item.reference.sha256,all_packets_decoded:true,requested_video_fps:24,measured_media:{duration_ms:4000}}})),
      images:originals.slice(videos,videos+images).map(row=>row.reference),
      independent_audio_scope:{video_index:1,source_reference:value.source}}};
  const attachments=selected.image_references.map((reference,index)=>({...reference,
    allowed_reference_roles:index<images?['identity']:[],annotated:false,
    source_ids:index<images?['cast_subject']:[index<images+3?'clip_2':selected.clip_id]}));
  archive.projection.semantic_context={director_input:{attachments}};
  archive.projection.videos.forEach((video,index)=>{
    video.clip_id=index===1?'clip_2':selected.clip_id;
    video.sample_proof={source_sha256:video.reference.sha256,full_media_evidence:video.full_media_evidence,samples:[]};
  });
  archive.projection.attachment_partition=attachments.map((attachment,index)=>{
    const common={original_image_index:index+1,original_attachment:attachment};
    if(index<images) return {...common,representation:'original_still',provider_image_index:index+1};
    const video=archive.projection.videos[Math.floor((index-images)/3)+1];
    const sample={sample_reference:selected.image_references[index],decoded_pixels_equal:true,timestamp_ms:(index-images)%3*1000};
    video.sample_proof.samples.push(sample);
    return {...common,representation:'verified_full_video_source',bindings:[{video_index:video.video_index,
      video_reference:video.reference,video_role:video.role,sample}]};
  });
  value.archive=await document(value.project,archive);
  const evidence=await asset(value.project,'manifest',{checksum:evidenceSHA});
  value.approval=await document(value.project,{format:'ms.operator_multivideo_av_approval/v1',project_id:value.project,
    owner_user_id:owner,run_id:value.run,source_reference:archive.source_reference,request_profile_ids:[MULTI,AUDIO],
    maximum_micro_usd:6000000,evidence_sha256:evidenceSHA,automatic_acceptance:false,operator_authorized:true,
    reason:selected.reason,recorded_at:selected.recorded_at,expires_at:selected.expires_at,revision_stamp:revision,
    evidence_reference:evidence,archive_reference:value.archive.reference});
  value.control=await document(value.project,{format:'ms.operator_multivideo_av_control/v1',project_id:value.project,
    user_id:owner,run_id:value.run,job_id:value.job.id,job_key:'operator_av_audit',usage_job_id:value.usage,
    selection_reference:value.selection.reference,selection:selected,profiles:[MULTI,AUDIO],maximum_micro_usd:6000000,
    automatic_acceptance:false,plan,revision_stamp:revision,attempts:{[MULTI]:value.ids[0],[AUDIO]:value.ids[1]},
    input_reference:value.archive.reference,archive_reference:value.archive.reference,
    source_reference:archive.source_reference,approval_reference:value.approval.reference});
  return value;
}
const archiveCheck=value=>rpc('morpheuswire_require_multivideo_archive',[value.run,owner,value.archive.reference,value.archive.canonical]);
const attach=value=>rpc('morpheuswire_attach_multivideo_av_control',[value.run,owner,value.job.id,
  value.job.project_fence_token,value.job.project_fence_version,value.control.reference,value.control.canonical,value.archive.canonical]);
async function parameters(value,identity=MULTI) {
  return [value.run,owner,value.ids[identity===AUDIO?1:0],value.archive.value.source_reference.artifact_id+(identity===AUDIO?':audio_audit':':av_audit'),
    sha,tariff(identity),revision,await asset(value.project),value.usage,value.approval.reference,value.approval.canonical,value.archive.canonical];
}
const reserve=args=>rpc('morpheuswire_reserve_multivideo_av_observation',args);
const begin=(value,args)=>rpc('morpheuswire_begin_multivideo_av_observation',[value.run,owner,args[2],value.job.id,
  value.job.project_fence_token,value.job.project_fence_version,sha]);
const balance=async run=>(await db.query('select * from morpheuswire_production_budgets where id=$1',[run])).rows[0];
async function complete(value,args) {
  assert.equal((await begin(value,args)).may_submit,true);
  const provider=randomUUID(),response=await asset(value.project,'observation'),output=await asset(value.project,'observation');
  await rpc('morpheuswire_record_production_receipt',[value.run,owner,args[2],sha,provider,{provider:'replicate',request_id:provider,response_digest:sha}]);
  await rpc('morpheuswire_record_production_response',[value.run,owner,args[2],sha,provider,response]);
  return {provider,response,output};
}
function usage(profile=MULTI,{inputs=10,outputs=5,seconds=1.234}={}) {
  const common={basis:'provider_metrics_at_authorized_tariff',request_profile_id:profile,evidence_sha256:evidenceSHA};
  if(profile===MULTI) {
    const inputRate=inputs<=200000?2:4,outputRate=inputs<=200000?12:18;
    return {...common,metrics:{token_input_count:inputs,token_output_count:outputs,predict_time:6},input_tokens:inputs,
      output_tokens:outputs,input_micro_usd_per_token:inputRate,output_micro_usd_per_token:outputRate,
      actual_micro_usd:inputs*inputRate+outputs*outputRate};
  }
  return {...common,metrics:{predict_time:seconds},compute_seconds:String(seconds),hardware:'gpu-l40s',
    micro_usd_per_second:975,actual_micro_usd:Math.ceil(seconds*975)};
}
const settlement=(args,paid,cost)=>[args[0],owner,args[2],cost.actual_micro_usd,0,'delivered',paid.output.artifact_id,
  {request_id:paid.provider,status:'succeeded',response_digest:paid.response.sha256,
    actual_micro_usd:cost.actual_micro_usd,actual_generated_ms:0},cost];
const settle=args=>rpc('morpheuswire_settle_multivideo_av_observation',args);
async function stop(value,{expire=true}={}) {
  await db.query("update morpheuswire_pipeline_jobs set status='error',cancel_requested=true where id=$1",[value.job.id]);
  if(expire) await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=$1",[value.project]);
}
const sweep=()=>rpc('morpheuswire_reconcile_stopped_av_audits');

before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon;create role authenticated;create role service_role;
    create schema extensions;create extension "uuid-ossp" with schema extensions;create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid,owner_email text not null,name text,concept jsonb,storage_prefix text);
    create table morpheuswire_projects(id text primary key,slug text,name text,owner_user_id uuid,storage_prefix text,metadata jsonb);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text references user_projects(id),owner_user_id uuid,
      job_key text,status text,progress integer,target_phase integer,cancel_requested boolean default false,payload jsonb default '{}',
      attempt_count integer default 0,next_eligible_at timestamptz,started_at timestamptz,created_at timestamptz default now(),updated_at timestamptz default now(),
      worker_name text,claimed_by text,project_fence_token uuid,project_fence_version bigint,project_fence_expires_at timestamptz,result jsonb);
    create table worker_health_signals(service_name text,version text,updated_at timestamptz);
    create table morpheuswire_project_execution_fences(project_id text primary key,fence_version bigint,lease_token uuid,owner_job_id uuid,
      owner_job_key text,owner_worker_name text,status text,acquired_at timestamptz,heartbeat_at timestamptz,expires_at timestamptz,released_at timestamptz,updated_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,byte_size bigint,
      storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_credit_wallets(user_id uuid primary key,balance_credits numeric,lifetime_spent numeric,updated_at timestamptz);
    -- Source authority rows are synthetic read fixtures. The composed SQL below
    -- owns all queue, budget, usage, authorization, Stop and settlement behavior.
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,user_id uuid,status text,metadata jsonb);
    create table morpheuswire_media_contract_checks(attempt_id uuid primary key,run_id uuid,output_reference jsonb,contract_warnings jsonb,diagnostic_reference jsonb);
    create table morpheuswire_production_clip_acceptances(id uuid primary key,run_id uuid,clip_id text,record jsonb);
    create table morpheuswire_credit_transactions(id uuid primary key default gen_random_uuid(),user_id uuid,kind text,credits numeric,
      balance_after numeric,reference_id text,reference_kind text,tier_id text,api_markup_rate numeric,description text,metadata jsonb);
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,team_id uuid,pipeline_job_id uuid,status text);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),
      estimated_cost_usd numeric(16,10),rate_card_estimate_usd numeric(16,10),billing_item_id uuid,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    grant usage on schema public,auth to service_role;grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  await db.query("insert into user_projects(id,owner_user_id,owner_email) values('source',$1,'fixture@example.invalid'),('foreign',$2,'other@example.invalid')",[owner,other]);
  await db.query('insert into morpheuswire_credit_wallets values($1,1000,0,now())',[owner]);
  const economics=await migration('20260811120000_post_paid_economics.sql');
  const start=economics.indexOf('create or replace function public.morpheuswire_overdraft_floor()');
  await db.exec(economics.slice(start,economics.indexOf('$$;',start)+3));
  await db.exec(await migration('20260825070346_incremental_usage_charges.sql'));
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql',
    '20260905151500_ms_attempt_diagnostics.sql','20260905170000_ms_production_runs.sql','20260905181000_ms_media_wallet_bindings.sql',
    '20260905200000_ms_reasoning_request_families.sql','20260906220000_ms_reasoning_replacements.sql',
    '20260906221000_ms_reasoning_replacement_reservation.sql','20260906230000_ms_av_observation_usage.sql',
    '20260906233000_ms_run_reasoning_purpose_caps.sql','20260907010000_ms_av_worker.sql']) await db.exec(await migration(file));
  originalDirectors=await definitions();
  try {await db.exec(await migration('20260907050000_ms_multivideo_av_observation.sql'));}
  catch(error) {
    await db.exec('rollback');
    const names=(await db.query("select conname from pg_constraint where conrelid='morpheuswire_av_observation_authorizations'::regclass order by conname")).rows;
    throw new Error(`050000 compile: ${error.message} (${error.code}); existing constraints ${JSON.stringify(names)}`);
  }
});
beforeEach(async()=>{await db.exec('begin');});
afterEach(async()=>{await db.exec('rollback');});
after(async()=>{if(db)await db.close();});

test('multi-video migration leaves the installed xAI paid director boundaries byte-for-byte unchanged',async()=>{
  assert.deepEqual(await definitions(),originalDirectors);
});

test('legacy operator dispatch retains its exact old identity and can be claimed with only the original capability',async()=>{
  const value=await sourceSelection({multi:false});
  const first=await dispatch(value,{multi:false});
  assert.deepEqual(await dispatch(value,{multi:false}),first);
  assert.equal((await claim(['operator_multivideo_av_audit/v1']))?.id,undefined);
  const job=await claim(['operator_av_audit/v1']);
  assert.equal(job.id,first.job_id);
  const ids=await fixedIds(value.run,AV);
  assert.equal(ids.length,2);
  await refuses(()=>dispatch(value,{multi:true}),/av_/);
});

test('multi-video dispatch creates one exact isolated job and requires its separate worker capability',async()=>{
  const value=await sourceSelection({images:32});
  const first=await dispatch(value);
  assert.deepEqual(await dispatch(value),first);
  assert.equal((await claim(['operator_av_audit/v1']))?.id,undefined);
  assert.equal((await claim()).id,first.job_id);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_pipeline_jobs where project_id=$1',[value.project])).rows[0].n,1);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_production_budgets where id=$1',[value.run])).rows[0].n,0);
});

for(const mutation of ['owner','hash','source_unsettled','source_foreign','images33','old_profile','ceiling','acceptance','expired','unknown_key'])
test(`multi-video dispatch rejects ${mutation} without creating a new project, queue or budget`,async()=>{
  const value=await sourceSelection({images:mutation==='images33'?33:0});
  const selected=structuredClone(value.selection.value);
  let actor=owner,canonical;
  if(mutation==='owner') actor=other;
  if(mutation==='hash') canonical=JSON.stringify({...selected,reason:'Unreviewed replacement text'});
  if(mutation==='source_unsettled') await db.query("update morpheuswire_production_attempts set status='submitted',actual_micro_usd=null where id=$1",[value.media]);
  if(mutation==='source_foreign') selected.source_reference=await asset('foreign','clip',{mime:'video/mp4'});
  if(mutation==='old_profile') selected.request_profile_ids=[AV,AUDIO];
  if(mutation==='ceiling') selected.maximum_micro_usd=6000001;
  if(mutation==='acceptance') selected.automatic_acceptance=true;
  if(mutation==='expired') selected.expires_at=new Date(Date.now()-100).toISOString();
  if(mutation==='unknown_key') selected.unsupported_authority=true;
  if(!['owner','hash','source_unsettled','images33'].includes(mutation)) value.selection=await document('source',selected);
  await refuses(()=>dispatch(value,{actor,...(canonical?{canonical}:{})}),/av_|invalid input syntax/);
  for(const [table,column,id] of [['user_projects','id',value.project],['morpheuswire_projects','id',value.project],
    ['morpheuswire_pipeline_jobs','project_id',value.project],['morpheuswire_production_budgets','id',value.run]]) {
    assert.equal((await db.query(`select count(*)::int n from ${table} where ${column}=$1`,[id])).rows[0].n,0);
  }
});

test('public and authenticated roles cannot create an operator multi-video job',async()=>{
  const value=await sourceSelection();
  for(const role of ['anon','authenticated']) {
    await db.exec('savepoint permissions;set local role '+role);
    try {await assert.rejects(dispatch(value),/permission denied/);}
    finally {await db.exec('rollback to permissions;release permissions');}
  }
});

test('three full videos retain all sixteen original image references and bind ten remaining stills before reservation',async()=>{
  const value=await prepare();
  assert.deepEqual(await archiveCheck(value),value.archive.value);
  const first=await attach(value);assert.deepEqual(await attach(value),first);
  assert.deepEqual(await rpc('morpheuswire_av_audit_fixed_slots',[value.run]),value.ids);
  const av=await parameters(value),audio=await parameters(value,AUDIO);
  const reserved=await reserve(av);assert.deepEqual(await reserve(av),reserved);await reserve(audio);
  assert.equal(Number((await balance(value.run)).held_micro_usd),6000000);
  assert.equal((await balance(value.run)).counters.agent_call_cap,2);
  assert.equal((await balance(value.run)).counters.generated_video_ms_cap,0);
  await refuses(()=>reserve(av.map((v,i)=>i===2?randomUUID():v)),/av_|multivideo_/);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_av_observation_authorizations where run_id=$1',[value.run])).rows[0].n,2);
});

for(const change of ['hash','omitted_original','sample_wrong_video','sample_pixels','sample_reference','sample_role','sample_source','still_order',
  'video_order','rejected_lineage','four_videos','eleven_stills','long_video','combined_duration','audio_scope','copy_hash','copy_owner',
  'auth_attempt','auth_wallet','auth_contract','auth_predecessor','auth_rejection'])
test(`archive rejects ${change} before registering control or consuming capacity`,async()=>{
  const value=await prepare(),body=structuredClone(value.archive.value),projection=body.projection;
  if(change==='hash') value.archive.canonical=JSON.stringify({...body,semantic_audio_inspected:true});
  if(change==='omitted_original') {
    body.copies.pop();projection.archive_index.pop();
  }
  if(change==='sample_wrong_video') projection.attachment_partition[10].bindings[0].video_index=3;
  if(change==='sample_pixels') projection.attachment_partition[10].bindings[0].sample.decoded_pixels_equal=false;
  if(change==='sample_reference') projection.attachment_partition[10].bindings[0].sample.sample_reference=projection.images[0];
  if(change==='sample_role') projection.attachment_partition[10].original_attachment.allowed_reference_roles=['identity'];
  if(change==='sample_source') projection.attachment_partition[10].original_attachment.source_ids=['clip_wrong'];
  if(change==='still_order') projection.attachment_partition[0].provider_image_index=2;
  if(change==='video_order') body.video_references.reverse();
  if(change==='rejected_lineage') projection.source_rows.rejected_review.id=randomUUID();
  if(change==='four_videos') {body.video_references.push(body.video_references[0]);projection.videos.push(projection.videos[0]);}
  if(change==='eleven_stills') {body.image_references.push(body.image_references[0]);projection.images.push(projection.images[0]);}
  if(change==='long_video') projection.videos[0].full_media_evidence.measured_media.duration_ms=15065;
  if(change==='combined_duration') for(const video of projection.videos) video.full_media_evidence.measured_media.duration_ms=15001;
  if(change==='audio_scope') projection.independent_audio_scope.video_index=2;
  if(change==='copy_hash') body.copies[0].copied_reference.sha256='f'.repeat(64);
  if(change==='copy_owner') body.copies[0].copied_reference=await asset('foreign','clip',{mime:'video/mp4',checksum:body.copies[0].source_reference.sha256});
  if(change==='auth_attempt') body.source_authentication.attempt.actual_micro_usd++;
  if(change==='auth_wallet') body.source_authentication.wallet.metadata.production_attempt_id=randomUUID();
  if(change==='auth_contract') body.source_authentication.media_contract.diagnostic_reference=await asset('source','observation');
  if(change==='auth_predecessor') projection.source_rows.predecessor.record={clip_reference:value.source};
  if(change==='auth_rejection') projection.source_rows.rejected_review.reason='Substituted rejection';
  if(change!=='hash') value.archive=await document(value.project,body);
  await refuses(()=>archiveCheck(value),/multivideo_|av_/);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_multivideo_av_controls where run_id=$1',[value.run])).rows[0].n,0);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
});

test('registered exact copied archive can reserve after original indices become unavailable; new unregistered archive cannot bypass source checks',async()=>{
  const value=await prepare();await attach(value);
  await db.query("update morpheuswire_project_assets set checksum_sha256=repeat('f',64) where project_id='source'");
  assert.deepEqual(await archiveCheck(value),value.archive.value);
  const args=await parameters(value);assert.equal((await reserve(args)).status,'reserved');
  const altered=await document(value.project,{...value.archive.value,unreviewed_copy:true});
  await refuses(()=>archiveCheck({...value,archive:altered}),/av_|multivideo_/);
  assert.equal(Number((await balance(value.run)).held_micro_usd),5800000);
});

for(const change of ['predecessor_artifact','predecessor_clip_id','rejected_artifact','rejected_document_hash'])
test(`actual authority row cannot authorize an unrelated projected video: ${change}`,async()=>{
  const value=await prepare({rejectedSourceMismatch:change==='rejected_artifact'});
  const body=structuredClone(value.archive.value);
  if(change.startsWith('predecessor')) {
    const prior=body.projection.source_rows.predecessor;
    if(change==='predecessor_artifact') prior.record.artifact=await asset('source','clip',{mime:'video/mp4'});
    else prior.clip_id='different-accepted-clip';
    await db.query('update morpheuswire_production_clip_acceptances set clip_id=$2,record=$3 where id=$1',
      [prior.id,prior.clip_id,prior.record]);
  }
  if(change==='rejected_document_hash') {
    const candidate=JSON.parse(body.projection.source_rows.rejected_candidate_original_json);
    candidate.artifact_reference=value.source;
    body.projection.source_rows.rejected_candidate_original_json=JSON.stringify(candidate);
  }
  value.archive=await document(value.project,body);
  await refuses(()=>archiveCheck(value),/multivideo_(predecessor|rejected)_video/);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_multivideo_av_controls where run_id=$1',[value.run])).rows[0].n,0);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
});

test('missing original index before first attach cannot register even a complete matching declaration',async()=>{
  const value=await prepare();await db.query('delete from morpheuswire_project_assets where id=$1',[value.selection.value.image_references[0].artifact_id]);
  await refuses(()=>attach(value),/av_owned_immutable_reference_required/);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_multivideo_av_controls where run_id=$1',[value.run])).rows[0].n,0);
});

test('authentic paired predecessor row and video cannot replace the candidate predecessor',async()=>{
  const value=await prepare({videos:2});const body=structuredClone(value.archive.value);
  const projection=body.projection,video=projection.videos[1];
  const replacement=await asset('source','clip',{mime:'video/mp4',checksum:'d'.repeat(64)});
  const copied=await asset(value.project,'clip',{mime:'video/mp4',checksum:replacement.sha256});
  const prior=(await db.query('insert into morpheuswire_production_clip_acceptances values($1,$2,$3,$4) returning to_jsonb(morpheuswire_production_clip_acceptances) value',
    [randomUUID(),value.sourceRun,'unrelated-accepted-clip',{format:'morpheus.clip_acceptance/v1',artifact:replacement}])).rows[0].value;
  projection.source_rows.predecessor=prior;
  projection.archive_index[1].reference=replacement;
  Object.assign(body.copies[1],{source_reference:replacement,copied_reference:copied});body.video_references[1]=copied;
  video.reference=replacement;video.clip_id=prior.clip_id;
  video.full_media_evidence.source_sha256=replacement.sha256;video.sample_proof.source_sha256=replacement.sha256;
  for(const row of projection.attachment_partition.filter(item=>item.representation==='verified_full_video_source')) {
    row.original_attachment.source_ids=[prior.clip_id];
    for(const binding of row.bindings) binding.video_reference=replacement;
  }
  value.archive=await document(value.project,body);
  await refuses(()=>archiveCheck(value),/multivideo_current_candidate_lineage_required/);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_multivideo_av_controls where run_id=$1',[value.run])).rows[0].n,0);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
});

test('changing the current candidate predecessor requires its exact original hash',async()=>{
  const value=await prepare();const body=structuredClone(value.archive.value);
  const candidate=JSON.parse(body.projection.source_rows.current_candidate_original_json);
  candidate.acceptance.predecessor_take_id=randomUUID();
  body.projection.source_rows.current_candidate_original_json=JSON.stringify(candidate);
  value.archive=await document(value.project,body);
  await refuses(()=>archiveCheck(value),/multivideo_current_candidate_hash_required/);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
});

for(const change of ['owner','body','old_profile','fees','rate','target','usage','approval','archive','third_slot'])
test(`new finite reservation refuses ${change} and preserves zero hold`,async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);
  if(change==='owner') args[1]=other;
  if(change==='body') args[10]=JSON.stringify({...value.approval.value,reason:'Changed reviewed bytes'});
  if(change==='old_profile') {const approval=await document(value.project,{...value.approval.value,request_profile_ids:[AV,AUDIO]});args[9]=approval.reference;args[10]=approval.canonical;}
  if(change==='fees') args[5]={...args[5],additional_max_micro_usd:0};
  if(change==='rate') args[5].meters[0].micro_usd_per_unit++;
  if(change==='target') args[3]=randomUUID()+':av_audit';
  if(change==='usage') args[8]=randomUUID();
  if(change==='approval') args[9]=await asset('foreign');
  if(change==='archive') args[11]=JSON.stringify({...value.archive.value,provider_frame_coverage_verified:true});
  if(change==='third_slot') args[2]=randomUUID();
  await refuses(()=>reserve(args),/production_|av_|multivideo_/);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_production_attempts where run_id=$1',[value.run])).rows[0].n,0);
});

test('legacy attach/reserve/begin/settle cannot reinterpret a multi-video approval',async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);await reserve(args);
  await refuses(()=>rpc('morpheuswire_attach_av_audit_control',[value.run,owner,value.job.id,value.job.project_fence_token,value.job.project_fence_version,value.control.reference]),/av_original_dispatch_required/);
  await refuses(()=>rpc('morpheuswire_reserve_av_observation',args.slice(0,11)),/av_/);
  await refuses(()=>rpc('morpheuswire_begin_av_observation',[value.run,owner,args[2],value.job.id,value.job.project_fence_token,value.job.project_fence_version,sha]),/av_|multivideo_/);
  const paid=await complete(value,args),cost=usage();
  await refuses(()=>rpc('morpheuswire_settle_av_observation',settlement(args,paid,cost)),/av_|multivideo_/);
});

test('fence and active original usage are required before the sole submit permit',async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);await reserve(args);
  await refuses(()=>begin({...value,job:{...value.job,project_fence_token:randomUUID()}},args),/claim_lost|fence/);
  await db.query("update morpheuswire_usage_jobs set status='complete' where id=$1",[value.usage]);
  await refuses(()=>begin(value,args),/active_usage_job_required/);
  await db.query("update morpheuswire_usage_jobs set status='running' where id=$1",[value.usage]);
  assert.equal((await begin(value,args)).may_submit,true);assert.equal((await begin(value,args)).may_submit,false);
});

for(const inputs of [10,200000,200001]) test(`inclusive ${inputs} tokens settle once under the exact multi-video profile and preserve the original wallet`,async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);await reserve(args);
  const paid=await complete(value,args),cost=usage(MULTI,{inputs}),params=settlement(args,paid,cost);
  const first=await settle(params);assert.deepEqual(await settle(params),first);
  const recovered=await rpc('morpheuswire_recover_production_attempt',[value.run,owner,args[2]]);
  assert.equal(recovered.attempt.status,'complete');assert.equal(first.actual_micro_usd,cost.actual_micro_usd);
  const rows=(await snapshot(value.run)).usage;assert.equal(rows.length,1);
  assert.equal(Number(rows[0].estimated_cost_usd),cost.actual_micro_usd/1000000);
  assert.equal(rows[0].provider_reported_cost_usd,null);assert.equal(rows[0].provider_cost_ticks,null);
  assert.deepEqual(rows[0].metadata.archive_reference,value.archive.reference);
  assert.equal(rows[0].metadata.automatic_acceptance,false);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
  assert.equal(Number((await db.query('select balance_credits from morpheuswire_credit_wallets where user_id=$1',[owner])).rows[0].balance_credits),1000);
});

test('exact audio compute is separately metered with no combined-audio or invented invoice claim',async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value,AUDIO);await reserve(args);
  const paid=await complete(value,args),cost=usage(AUDIO),params=settlement(args,paid,cost);await settle(params);await settle(params);
  const row=(await snapshot(value.run)).usage[0];assert.equal(row.metadata.provider_usage.compute_seconds,'1.234');
  assert.equal(Number(row.estimated_cost_usd),0.001204);assert.equal(row.provider_cost_ticks,null);
  assert.deepEqual(row.metadata.source_reference,value.archive.value.video_references[0]);
});

for(const change of ['quantity','cost','receipt','invoice','contradictory_metric','rate','bound','owner','output','legacy_profile'])
test(`invalid paid ${change} retains the hold and writes no usage`,async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);await reserve(args);
  const paid=await complete(value,args),cost=usage(),params=settlement(args,paid,cost);
  if(change==='quantity') params[8]={...cost,input_tokens:999};
  if(change==='cost') params[3]++;
  if(change==='receipt') params[7]={...params[7],request_id:'other-provider'};
  if(change==='invoice') params[8]={...cost,cost_in_usd_ticks:8000};
  if(change==='contradictory_metric') params[8]={...cost,metrics:{...cost.metrics,billed_tokens:999}};
  if(change==='rate') params[8]={...cost,input_micro_usd_per_token:1};
  if(change==='bound') params[8]=usage(MULTI,{inputs:1048577});
  if(change==='owner') params[1]=other;
  if(change==='output') params[6]=(await asset('foreign','observation')).artifact_id;
  if(change==='legacy_profile') params[8]={...cost,request_profile_id:AV};
  await refuses(()=>settle(params),/av_|production_|multivideo_/);
  assert.equal((await snapshot(value.run)).usage.length,0);assert.equal(Number((await balance(value.run)).held_micro_usd),5800000);
});

test('settled cold replay refuses changed metrics even when the calculated total is equal',async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);await reserve(args);
  const paid=await complete(value,args),cost=usage();await settle(settlement(args,paid,cost));
  await refuses(()=>settle(settlement(args,paid,{...cost,metrics:{...cost.metrics,predict_time:7}})),/av_usage_identity_conflict/);
  assert.equal((await snapshot(value.run)).usage.length,1);
});

test('Stop before preparation records exactly two absent new-profile slots with no money rows',async()=>{
  const value=await sourceSelection();await dispatch(value);value.job=await claim();value.ids=await fixedIds(value.run);
  await stop(value);assert.deepEqual((await sweep()).reconciled_run_ids,[value.run]);
  const before=await snapshot(value.run);assert.equal(before.attempts.length,0);assert.equal(before.budget.length,0);
  assert.equal(before.usage.length,0);assert.equal(before.cancellations.length,2);
  assert.deepEqual(before.cancellations.map(row=>row.attempt_id).sort(),value.ids.toSorted());
  assert.ok(before.cancellations.every(row=>row.kind==='never_reserved'&&row.original_attempt===null));
  assert.equal(before.stops[0].control_reference,null);
  assert.equal((await claim()).id,value.job.id);await sweep();assert.deepEqual(await snapshot(value.run),before);
});

test('Stop archives and cancels only the two exact unsubmitted slots; it cannot authorize another POST',async()=>{
  const value=await prepare();await attach(value);const av=await parameters(value),audio=await parameters(value,AUDIO);
  await reserve(av);await reserve(audio);const before=await snapshot(value.run);await stop(value);await sweep();const after=await snapshot(value.run);
  assert.equal(after.budget[0].held_micro_usd,0);assert.equal(after.budget[0].normal_held_micro_usd,0);
  assert.equal(after.budget[0].counters.agent_call_cap,0);assert.equal(after.budget[0].committed_micro_usd,0);assert.equal(after.usage.length,0);
  for(const id of value.ids) {
    assert.deepEqual(after.cancellations.find(row=>row.attempt_id===id).original_attempt,before.attempts.find(row=>row.id===id));
    assert.equal(await rpc('morpheuswire_av_cancellation_matches',[value.run,id]),true);
  }
  await sweep();assert.deepEqual(await snapshot(value.run),after);
  const reclaimed=await claim();assert.equal(reclaimed.id,value.job.id);
  assert.equal((await begin({...value,job:reclaimed},av)).may_submit,false);
  await refuses(()=>reserve(av.map((v,i)=>i===2?randomUUID():v)),/av_|multivideo_/);
});

for(const state of ['submitting','submitted','complete'])
test(`Stop preserves ${state} liability and permits only explicit known-request recovery`,async()=>{
  const value=await prepare();await attach(value);const av=await parameters(value),audio=await parameters(value,AUDIO);
  await reserve(av);await reserve(audio);
  let paid;
  if(state==='submitting') await begin(value,av);
  else paid=await complete(value,av);
  if(state==='complete') await settle(settlement(av,paid,usage()));
  const original=(await snapshot(value.run)).attempts.find(row=>row.id===av[2]);await stop(value);await sweep();const after=await snapshot(value.run);
  assert.deepEqual(after.attempts.find(row=>row.id===av[2]),original);
  assert.equal(after.budget[0].held_micro_usd,state==='complete'?0:5800000);
  assert.equal(after.cancellations.length,1);assert.equal(after.cancellations[0].attempt_id,audio[2]);
  const reclaimed=await claim();assert.equal(reclaimed.id,value.job.id);
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[value.job.id]);
  await db.query("update morpheuswire_project_execution_fences set status='released' where project_id=$1",[value.project]);
  const args=[value.run,owner,value.control.reference,randomUUID(),'Recover the same known provider request after Stop.'];
  if(state==='submitting') await refuses(()=>rpc('morpheuswire_resume_av_audit',args),/exact_known_pair_required/);
  else {await rpc('morpheuswire_resume_av_audit',args);const next=await claim();assert.equal(next.id,value.job.id);
    assert.equal((await begin({...value,job:next},av)).may_submit,false);}
});

test('live Stop fence retains all liability; exact expiry permits one sweep and invalidates old begin fence',async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);await reserve(args);
  await stop(value,{expire:false});const before=await snapshot(value.run);
  assert.equal((await sweep()).skipped[0].reason,'live_execution');assert.deepEqual(await snapshot(value.run),before);
  await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=$1",[value.project]);
  await sweep();const next=await claim();assert.equal(next.id,value.job.id);
  assert.ok(next.project_fence_version>value.job.project_fence_version);assert.notEqual(next.project_fence_token,value.job.project_fence_token);
  await refuses(()=>rpc('morpheuswire_validate_av_audit_claim',[value.run,owner,value.job.id,value.job.project_fence_token,value.job.project_fence_version]),/claim_lost/);
});

test('a reserved row with uncertain submission evidence is retained and cannot masquerade as a refundable hold',async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);await reserve(args);
  await db.query("update morpheuswire_production_attempts set receipt='{\"id\":\"uncertain\"}' where id=$1",[args[2]]);
  const original=(await snapshot(value.run)).attempts;await stop(value);await sweep();const after=await snapshot(value.run);
  assert.deepEqual(after.attempts,original);assert.equal(after.budget[0].held_micro_usd,5800000);
  assert.equal(after.cancellations.length,1);assert.equal(after.cancellations[0].attempt_id,value.ids[1]);
});

test('actual incremental wallet settlement charges the known partial total once after canceling the unsubmitted audio slot',async()=>{
  const value=await prepare();await attach(value);const av=await parameters(value),audio=await parameters(value,AUDIO);
  await reserve(av);await reserve(audio);const paid=await complete(value,av),cost=usage(MULTI,{inputs:49970,outputs:5});
  assert.equal(cost.actual_micro_usd,100000);await settle(settlement(av,paid,cost));
  const original=(await snapshot(value.run)).attempts.find(row=>row.id===av[2]);await stop(value);await sweep();
  const args=[owner,value.usage,value.project,3,'Synthetic known partial AV tariff total',{billable_usd:0.1},null,null];
  const first=await rpc('economy_apply_incremental_charge',args);assert.equal(first.transitioned,true);assert.equal(first.charged_credits,3);
  const replay=await rpc('economy_apply_incremental_charge',args);assert.equal(replay.transitioned,false);assert.equal(replay.reason,'no_delta');
  const ledger=(await db.query('select * from morpheuswire_credit_transactions where reference_id=$1',[value.usage])).rows;
  assert.equal(ledger.length,1);assert.equal(Number(ledger[0].credits),-3);
  assert.equal(Number((await db.query('select balance_credits from morpheuswire_credit_wallets where user_id=$1',[owner])).rows[0].balance_credits),997);
  const after=await snapshot(value.run);assert.equal(after.budget[0].held_micro_usd,0);assert.equal(after.usage.length,1);
  assert.deepEqual(after.attempts.find(row=>row.id===av[2]),original);
});

test('service cannot rewrite or truncate exact authorization/control/proof rows; public cannot invoke new paid functions',async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value);await reserve(args);await stop(value);await sweep();
  await db.exec('set local role service_role');
  for(const table of ['morpheuswire_av_observation_authorizations','morpheuswire_multivideo_av_controls','morpheuswire_av_audit_cancellations','morpheuswire_av_audit_stops']) {
    await refuses(()=>db.exec('delete from '+table),/permission denied|immutable/);
    await refuses(()=>db.exec('truncate '+table),/permission denied|immutable/);
  }
  await db.exec('reset role;set local role authenticated');
  await refuses(()=>reserve(args),/permission denied/);
  await refuses(()=>begin(value,args),/permission denied/);
  await refuses(()=>rpc('morpheuswire_require_multivideo_archive',[value.run,owner,value.archive.reference,value.archive.canonical]),/permission denied/);
});

for(const identity of [MULTI,AUDIO])
test(`original AV endpoints and their private cores cannot submit the new ${identity} authorization`,async()=>{
  const value=await prepare();await attach(value);const args=await parameters(value,identity);await reserve(args);
  const beginArgs=[value.run,owner,args[2],value.job.id,value.job.project_fence_token,value.job.project_fence_version,sha];
  await refuses(()=>rpc('morpheuswire_begin_av_observation',beginArgs),/av_|multivideo_/);
  const paid=await complete(value,args),settleArgs=settlement(args,paid,usage(identity));
  await refuses(()=>rpc('morpheuswire_settle_av_observation',settleArgs),/av_|multivideo_/);
  await db.exec('set local role service_role');
  await refuses(()=>rpc('morpheuswire_begin_av_observation_before_multivideo',beginArgs),/permission denied/);
  await refuses(()=>rpc('morpheuswire_settle_av_observation_before_multivideo',settleArgs),/permission denied/);
  await db.exec('reset role');
  await settle(settleArgs);
});

test('actual one-video and two-video archives remain valid bounded subsets under the distinct new profile',async()=>{
  for(const videos of [1,2]) {
    const value=await prepare({videos,images:0});assert.deepEqual(await archiveCheck(value),value.archive.value);
    await attach(value);const args=await parameters(value);await reserve(args);assert.equal((await begin(value,args)).may_submit,true);
    // Each source job is independent; releasing this synthetic claim only lets
    // the next source fixture claim without creating any provider request.
    await db.query("update morpheuswire_pipeline_jobs set status='complete' where id=$1",[value.job.id]);
    await db.query("update morpheuswire_project_execution_fences set status='released' where project_id=$1",[value.project]);
  }
});

test('copied image corruption after registration refuses new reserve even when source rows are no longer needed',async()=>{
  const value=await prepare();await attach(value);
  await db.query('update morpheuswire_project_assets set checksum_sha256=$2 where id=$1',[value.archive.value.image_references[0].artifact_id,'f'.repeat(64)]);
  await refuses(()=>reserveFromFreshManifest(value),/av_owned_immutable_reference_required/);
  assert.equal(Number((await balance(value.run)).held_micro_usd),0);
});
async function reserveFromFreshManifest(value) {return reserve(await parameters(value));}

test('service role can attach, reserve, begin and settle the exact new control without elevated rights',async()=>{
  const value=await prepare(),args=await parameters(value),provider=randomUUID();
  const response=await asset(value.project,'observation'),output=await asset(value.project,'observation');
  await db.exec('set local role service_role');
  await attach(value);await reserve(args);assert.equal((await begin(value,args)).may_submit,true);
  await rpc('morpheuswire_record_production_receipt',[value.run,owner,args[2],sha,provider,{provider:'replicate',request_id:provider,response_digest:sha}]);
  await rpc('morpheuswire_record_production_response',[value.run,owner,args[2],sha,provider,response]);
  const params=settlement(args,{provider,response,output},usage());
  await settle(params);await settle(params);assert.equal((await snapshot(value.run)).usage.length,1);
});

test('legacy v1 two-profile reservation and paid usage settlement still work through the original public endpoints',async()=>{
  const value=await sourceSelection({multi:false});await dispatch(value,{multi:false});
  value.job=await claim(['operator_av_audit/v1']);value.ids=await fixedIds(value.run,AV);
  value.usage=(await db.query("select extensions.uuid_generate_v5($1,'ms.operator_av:usage') id",[value.run])).rows[0].id;
  await rpc('morpheuswire_create_production_budget',[value.run,value.project,owner,plan,revision]);
  await db.query('insert into morpheuswire_usage_jobs values($1,$2,$3,null,$4,$5)',[value.usage,value.project,owner,value.job.id,'running']);
  const control=await asset(value.project),source=await asset(value.project,'clip',{mime:'video/mp4'});
  await rpc('morpheuswire_attach_av_audit_control',[value.run,owner,value.job.id,value.job.project_fence_token,value.job.project_fence_version,control]);
  const approval=await document(value.project,{format:'ms.operator_av_approval/v1',project_id:value.project,
    owner_user_id:owner,run_id:value.run,source_reference:source,request_profile_ids:[AV,AUDIO],maximum_micro_usd:6000000,
    evidence_sha256:evidenceSHA,automatic_acceptance:false,operator_authorized:true,reason:'Exact legacy SQL lifecycle',
    recorded_at:new Date(Date.now()-1000).toISOString(),expires_at:new Date(Date.now()+3600000).toISOString(),revision_stamp:revision,
    evidence_reference:await asset(value.project,'manifest',{checksum:evidenceSHA})});
  for(const [index,identity] of [AV,AUDIO].entries()) {
    const args=[value.run,owner,value.ids[index],source.artifact_id+(index?':audio_audit':':av_audit'),sha,
      tariff(identity),revision,await asset(value.project),value.usage,approval.reference,approval.canonical];
    const first=await rpc('morpheuswire_reserve_av_observation',args);assert.deepEqual(await rpc('morpheuswire_reserve_av_observation',args),first);
    assert.equal((await rpc('morpheuswire_begin_av_observation',[value.run,owner,args[2],value.job.id,value.job.project_fence_token,value.job.project_fence_version,sha])).may_submit,true);
    const provider=randomUUID(),response=await asset(value.project,'observation'),output=await asset(value.project,'observation');
    await rpc('morpheuswire_record_production_receipt',[value.run,owner,args[2],sha,provider,{provider:'replicate',request_id:provider,response_digest:sha}]);
    await rpc('morpheuswire_record_production_response',[value.run,owner,args[2],sha,provider,response]);
    const cost=index?usage(AUDIO):{...usage(MULTI),request_profile_id:AV};
    const params=settlement(args,{provider,response,output},cost);
    const settled=await rpc('morpheuswire_settle_av_observation',params);assert.deepEqual(await rpc('morpheuswire_settle_av_observation',params),settled);
  }
  const facts=await snapshot(value.run);assert.equal(facts.usage.length,2);assert.equal(facts.budget[0].held_micro_usd,0);
  assert.deepEqual(await rpc('morpheuswire_av_audit_fixed_slots',[value.run]),value.ids);
});

test('expired copied approval preserves exact reservation replay while refusing its first POST',async()=>{
  const value=await prepare({videos:1,images:0});
  const expires=new Date(Date.now()+1300).toISOString();
  value.approval=await document(value.project,{...value.approval.value,expires_at:expires});
  value.control=await document(value.project,{...value.control.value,approval_reference:value.approval.reference});
  await attach(value);const args=await parameters(value);const first=await reserve(args);
  // End the setup transaction so PostgreSQL now() advances on later RPCs.
  // This final test's records exist only in this disposable PGlite instance.
  await db.exec('commit');
  await new Promise(resolve=>setTimeout(resolve,Math.max(0,new Date(expires).getTime()-Date.now())+50));
  assert.deepEqual(await reserve(args),first);
  await assert.rejects(begin(value,args),/av_approval_expired/);
  assert.equal(Number((await balance(value.run)).held_micro_usd),5800000);
  assert.equal((await db.query('select status from morpheuswire_production_attempts where id=$1',[args[2]])).rows[0].status,'reserved');
});
