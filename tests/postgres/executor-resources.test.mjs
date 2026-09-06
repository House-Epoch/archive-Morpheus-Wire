// Actual additive SQL on ephemeral PostgreSQL. Hosted/cloud proof is separate.
import { before, after, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { randomUUID, createHash } from 'node:crypto';
import { PGlite } from '@electric-sql/pglite';
let db;
let inheritedWritePrivileges;
const owner=randomUUID(),other=randomUUID();
const sha=text=>createHash('sha256').update(text).digest('hex');
const encode=value=>JSON.stringify(value);
const revision={story_revision:'story',coverage_revision:'coverage',catalog_revision:'catalog',look_revision:'look',
  board_revision:'board',capability_revision:'cap',budget_revision:'budget',branch_id:'main'};
const plan={budget_revision:'budget',tariff_revision:'tariff',authorized_micro_usd:10000000,repair_hold_micro_usd:1000000,
  image_attempt_cap:18,video_attempt_cap:18,agent_call_cap:100,generated_video_ms_cap:240000,delivered_video_ms_cap:60000,
  per_image_attempt_cap:3,per_clip_attempt_cap:3,contract_repair_call_cap:3,semantic_replan_cap:2,upper_frames:6};
async function rpc(name,args) {
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
}
async function asset(project,value,role='manifest') {
  const body=typeof value==='string'?value:encode(value), id=randomUUID(),key=project+'/'+id;
  await db.query('insert into morpheuswire_project_assets values($1,$2,$3,$4,$5,$6,$7,$8,$9)',
    [id,project,'ms_artifact',sha(body),Buffer.byteLength(body),'assets',key,'application/json',{role}]);
  return {artifact_id:id,sha256:sha(body),media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
async function fixture() {
  const project='resource-'+randomUUID(),run=randomUUID();
  await db.query('insert into user_projects values($1,$2)',[project,owner]);
  const old={format:'ms.executor_config/v1',revision:'old-'+run,recorded_at:'2020-01-01T00:00:00Z',
    expires_at:'2099-01-01T00:00:00Z',capability_revision:'cap',tariff_revision:'tariff',
    director:{model:'grok-4.6',context_window_tokens:500000,tariff:{rate:4}},image:{profile:'unchanged14'},videos:[{profile:'unchanged'}],
    limits:{images:{max_images:14,max_image_bytes:7000000,max_total_bytes:80000000,max_pixels:8300000},max_samples:16},
    evidence_references:[{artifact_id:'original-proof'}]};
  const next=structuredClone(old); next.revision='new-'+run;next.recorded_at=new Date().toISOString();next.limits.images.max_images=32;
  const protocol=structuredClone(old);for(const key of ['revision','recorded_at','evidence_references'])delete protocol[key];
  delete protocol.limits.images.max_images;
  const protocolText=encode(protocol),protocolSha=sha(protocolText);
  const review={format:'ms.executor_resource_review/v1',old_revision:old.revision,old_config_sha256:sha(encode(old)),
    new_revision:next.revision,old_max_images:14,new_max_images:32,protocol_sha256:protocolSha,
    provider_documentation:'https://docs.x.ai/developers/model-capabilities/images/understanding',provider_image_count_limit:null,
    operator_authorized:true,reason:'Preserve all visual context and retake evidence.',recorded_at:next.recorded_at};
  const reviewRef=await asset(project,review);next.evidence_references.push(reviewRef);
  const oldRef=await asset(project,old),newRef=await asset(project,next);
  for (const config of [old,next]) await db.query('insert into morpheuswire_director_executor_configs(revision,config,sha256,active) values($1,$2,$3,true)',
    [config.revision,config,sha(encode(config))]);
  const context={format:'ms.director_runtime/v1',mode:'ms.director',run_id:run,project_id:project,
    authoring_revision:'authoring',revision_stamp:revision,review_policy:'human_every_frame',refs:{executor_config:oldRef},prerequisites:['coverage']};
  const contextRef=await asset(project,context);
  await rpc('create_production_run',[run,project,owner,plan,context,contextRef]);
  const nextContext=structuredClone(context);nextContext.refs.executor_config=newRef;
  const proposal={format:'ms.executor_resource_amendment/v1',amendment_id:randomUUID(),project_id:project,owner_user_id:owner,
    run_id:run,expected_version:1,old_context_reference:contextRef,old_config_reference:oldRef,old_revision:old.revision,
    new_revision:next.revision,new_config_reference:newRef,old_config_canonical:encode(old),new_config_canonical:encode(next),
    new_context_reference:await asset(project,nextContext),new_context_canonical:encode(nextContext),
    resource_review_reference:reviewRef,resource_review_canonical:encode(review),protocol_canonical:protocolText,
    bounds:{old_max_images:14,new_max_images:32,protocol_sha256:protocolSha}};
  return {project,run,old,next,review,context,nextContext,proposal};
}
async function submit(f, user=owner) {
  const ref=await asset(f.project,f.proposal);
  return rpc('amend_executor_resources',[user,ref,encode(f.proposal)]);
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon;create role authenticated;create role service_role;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,status text);
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,status text);
    create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
    create table morpheuswire_usage_jobs(id uuid primary key,status text);
    create table morpheuswire_media_execution_authorizations(id uuid primary key,project_id text,actor_id uuid,status text,metadata jsonb,updated_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,byte_size bigint,
      storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_production_clip_lanes(run_id uuid primary key);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905170000_ms_production_runs.sql','20260905180000_ms_executor_registry.sql','20260907030000_ms_executor_resource_amendment.sql',
    '20260907031000_ms_executor_resource_history_grants.sql']) {
    if(file==='20260907030000_ms_executor_resource_amendment.sql') {
      await db.exec('alter default privileges in schema public grant all on tables to service_role');
    }
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
    if(file==='20260907030000_ms_executor_resource_amendment.sql') {
      inheritedWritePrivileges=(await db.query(`select
        has_table_privilege('service_role','morpheuswire_executor_resource_amendments','UPDATE') as update,
        has_table_privilege('service_role','morpheuswire_executor_resource_amendments','DELETE') as delete,
        has_table_privilege('service_role','morpheuswire_executor_resource_amendments','TRUNCATE') as truncate`)).rows[0];
    }
    if(file.startsWith('20260905120000')) await db.exec(`alter table morpheuswire_production_attempts
      add column usage_job_id uuid,add column input_manifest jsonb,add column response_manifest jsonb`);
  }
  await db.exec('set role service_role');
});
after(async()=>db.close());

test('amendment preserves entire budget including unknown hold and current story context',async()=>{
  const f=await fixture();
  const paid=randomUUID(),input=await asset(f.project,{original:'unchanged paid request'});
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status,provider_request_id,usage_job_id,input_manifest)
    values($1,$2,'original:owner','agent',false,$3,$4,$5,2598304,0,'submitted',$6,$7,$8)`,
    [paid,f.run,'a'.repeat(64),{provider:'xai',maximum_micro_usd:2598304},revision,'known-original-provider',randomUUID(),input]);
  const beforeAttempt=(await db.query('select to_jsonb(a) value from morpheuswire_production_attempts a where id=$1',[paid])).rows[0].value;
  await db.query('update morpheuswire_production_budgets set held_micro_usd=2598304,committed_micro_usd=2473308 where id=$1',[f.run]);
  const before=(await db.query('select to_jsonb(b) value from morpheuswire_production_budgets b where id=$1',[f.run])).rows[0].value;
  const result=await submit(f);
  assert.deepEqual(result.budget_before,before);
  assert.deepEqual((await db.query('select to_jsonb(b) value from morpheuswire_production_budgets b where id=$1',[f.run])).rows[0].value,before);
  const after=(await db.query('select * from morpheuswire_production_runs where run_id=$1',[f.run])).rows[0];
  assert.equal(after.version,2);assert.deepEqual(after.context,f.nextContext);assert.equal(after.status,'pending_preparation');
  assert.deepEqual(result.old_context_reference,f.proposal.old_context_reference);
  assert.deepEqual((await db.query('select to_jsonb(a) value from morpheuswire_production_attempts a where id=$1',[paid])).rows[0].value,beforeAttempt);
});
for(const category of ['image','video','director','observer']) test('any prior '+category+' attempt forbids resource amendment',async()=>{
  const f=await fixture(),agent=['director','observer'].includes(category);
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms) values($1,$2,$3,$4,false,$5,$6,$7,1,0)`,
    [randomUUID(),f.run,agent?'target:'+category:'target',agent?'agent':category,'a'.repeat(64),{},revision]);
  await assert.rejects(submit(f),/media_already_started/);
});
test('same immutable proposal replay returns same record without a second revision',async()=>{
  const f=await fixture(),ref=await asset(f.project,f.proposal),args=[owner,ref,encode(f.proposal)];
  const first=await rpc('amend_executor_resources',args);
  assert.deepEqual(await rpc('amend_executor_resources',args),first);
  assert.equal((await db.query('select version from morpheuswire_production_runs where run_id=$1',[f.run])).rows[0].version,2);
});
for(const kind of ['frame','clip']) test('registered '+kind+' lane forbids amendment before any attempt',async()=>{
  const f=await fixture();
  if(kind==='frame') await db.query(`insert into morpheuswire_production_frame_lanes
    (run_id,coverage_reference,initial_revision_stamp,review_policy) values($1,$2,$3,'human_every_frame')`,
    [f.run,await asset(f.project,{coverage:'same'}),revision]);
  else await db.query('insert into morpheuswire_production_clip_lanes values($1)',[f.run]);
  await assert.rejects(submit(f),/media_already_started/);
});
for(const status of ['queued','running','cancel_requested']) test('active '+status+' job forbids amendment',async()=>{
  const f=await fixture();await db.query('insert into morpheuswire_pipeline_jobs values($1,$2,$3,$4)',[randomUUID(),f.project,owner,status]);
  await assert.rejects(submit(f),/executor_resource_active_work/);
});
test('live fence forbids amendment even if queue row is absent',async()=>{
  const f=await fixture();await db.query("insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 hour')",
    [f.project,randomUUID(),randomUUID()]);await assert.rejects(submit(f),/executor_resource_active_work/);
});
test('another owner and stale version cannot amend',async()=>{
  const f=await fixture();await assert.rejects(submit(f,other),/proposal_invalid/);
  f.proposal.expected_version=2;await assert.rejects(submit(f),/revision_conflict/);
});
for(const field of ['revision_stamp','review_policy','prerequisites']) test('cannot change '+field+' through resource grant',async()=>{
  const f=await fixture(),changed=structuredClone(f.nextContext);
  changed[field]=field==='revision_stamp'?{...revision,story_revision:'foreign'}:field==='review_policy'?'automatic_clear_after_scene_opening':[];
  f.proposal.new_context_canonical=encode(changed);f.proposal.new_context_reference=await asset(f.project,changed);
  await assert.rejects(submit(f),/context_changed/);
});
for(const change of ['price','expiry','image_bytes','total_bytes','over32','noincrease','replace_evidence']) test('cannot hide '+change+' in new registry',async()=>{
  const f=await fixture(),next=structuredClone(f.next);
  if(change==='price')next.director.tariff.rate=1;
  else if(change==='expiry')next.expires_at='2099-02-01T00:00:00Z';
  else if(change==='image_bytes')next.limits.images.max_image_bytes++;
  else if(change==='total_bytes')next.limits.images.max_total_bytes++;
  else if(change==='replace_evidence')next.evidence_references=[f.proposal.resource_review_reference];
  else next.limits.images.max_images=change==='over32'?33:14;
  f.proposal.new_config_canonical=encode(next);f.proposal.new_config_reference=await asset(f.project,next);
  await db.query('update morpheuswire_director_executor_configs set config=$1,sha256=$2 where revision=$3',[next,sha(encode(next)),next.revision]);
  await assert.rejects(submit(f),/protocol_changed|protocol_proof_invalid/);
});
test('cloud byte hashes and object ownership are verified by SQL',async()=>{
  const f=await fixture();f.proposal.resource_review_canonical=encode({...f.review,reason:'another'});
  await assert.rejects(submit(f),/body_mismatch/);
});
test('SQL verifies reviewed protocol hash and exact reported bounds',async()=>{
  const f=await fixture();f.proposal.bounds.new_max_images=99;
  await assert.rejects(submit(f),/protocol_proof_invalid/);
  f.proposal.bounds.new_max_images=32;f.proposal.protocol_canonical=encode({invented:true});
  await assert.rejects(submit(f),/protocol_proof_invalid/);
});
test('browser roles and service update/delete cannot rewrite amendment history',async()=>{
  const f=await fixture(),ref=await asset(f.project,f.proposal);await submit(f);
  await assert.rejects(db.query('update morpheuswire_executor_resource_amendments set expected_version=99'),/permission denied/);
  await assert.rejects(db.query('delete from morpheuswire_executor_resource_amendments'),/permission denied/);
  await assert.rejects(db.query('truncate morpheuswire_executor_resource_amendments'),/permission denied/);
  await db.exec('reset role;set role authenticated');
  await assert.rejects(rpc('amend_executor_resources',[owner,ref,encode(f.proposal)]),/permission denied/);
  await assert.rejects(db.query('select * from morpheuswire_executor_resource_amendments'),/permission denied/);
  await db.exec('reset role;set role service_role');
});

test('additive grant correction overrides hosted ALL defaults while preserving append and read',async()=>{
  assert.deepEqual(inheritedWritePrivileges,{update:true,delete:true,truncate:true});
  const permissions=(await db.query(`select
    has_table_privilege('service_role','morpheuswire_executor_resource_amendments','SELECT') as select,
    has_table_privilege('service_role','morpheuswire_executor_resource_amendments','INSERT') as insert,
    has_table_privilege('service_role','morpheuswire_executor_resource_amendments','UPDATE') as update,
    has_table_privilege('service_role','morpheuswire_executor_resource_amendments','DELETE') as delete,
    has_table_privilege('service_role','morpheuswire_executor_resource_amendments','TRUNCATE') as truncate`)).rows[0];
  assert.deepEqual(permissions,{select:true,insert:true,update:false,delete:false,truncate:false});
  const f=await fixture(),result=await submit(f);
  assert.equal(result.run_id,f.run);
  assert.equal((await db.query('select count(*)::int as count from morpheuswire_executor_resource_amendments where run_id=$1',[f.run])).rows[0].count,1);
});
