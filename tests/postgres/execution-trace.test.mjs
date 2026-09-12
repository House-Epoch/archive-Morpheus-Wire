import { before, after, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { PGlite } from '@electric-sql/pglite';
import { uuid_ossp } from '@electric-sql/pglite/contrib/uuid_ossp';

let db;
const owner=randomUUID(), other=randomUUID(), run=randomUUID();
const migration=name=>readFile(new URL('../../supabase/migrations/'+name,import.meta.url),'utf8');
const rpc=async(name,args)=>(await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema auth; create schema extensions; create extension "uuid-ossp" with schema extensions;
    create table auth.users(id uuid primary key);
    create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_production_budgets(id uuid primary key,project_id text,owner_user_id uuid,
      held_micro_usd bigint default 2600000,committed_micro_usd bigint default 0,state text default 'authorized');
    create table morpheuswire_production_attempts(id uuid primary key,run_id uuid,status text,category text,created_at timestamptz default now(),updated_at timestamptz default now());
    create table morpheuswire_production_runs(run_id uuid primary key,project_id text,owner_user_id uuid,status text,context jsonb,created_at timestamptz default now(),updated_at timestamptz default now());
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,status text,payload jsonb,result jsonb,
      job_key text default 'frame_generation',created_at timestamptz default now(),updated_at timestamptz default now(),started_at timestamptz,completed_at timestamptz);
    create table morpheuswire_reasoning_replacements(authorization_id uuid primary key,run_id uuid,original_attempt_id uuid,replacement_attempt_id uuid,
      original_provider_request_id text,original_request_digest text,original_maximum_micro_usd bigint,proof_reference jsonb,created_at timestamptz default clock_timestamp());
    create table morpheuswire_project_execution_fences(project_id text,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_teams(id uuid primary key);
    create table morpheuswire_team_members(team_id uuid,user_id uuid);
    create table morpheuswire_pipeline_events(id uuid primary key);
    grant usage on schema public,auth,extensions to service_role,authenticated,anon;`);
  const agents=await migration('20260527220000_agent_api_observability.sql');
  await db.exec(agents.split('create table if not exists public.morpheuswire_api_call_logs')[0]);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query('insert into user_projects values ($1,$2),($3,$4)',['project',owner,'other',other]);
  await db.query('insert into morpheuswire_production_budgets(id,project_id,owner_user_id) values ($1,$2,$3)',[run,'project',owner]);
  await db.query('insert into morpheuswire_production_runs(run_id,project_id,owner_user_id,status,context) values ($1,$2,$3,$4,$5)',[run,'project',owner,'ready',{review_policy:'automatic_clear'}]);
  await db.exec(await migration('20260911225500_canonical_execution_trace.sql'));
  await db.exec(`alter table morpheuswire_production_attempts
    add column job_id uuid, add column target_id text, add column tariff_snapshot jsonb,
    add column revision_stamp jsonb, add column purpose text, add column input_manifest jsonb,
    add column response_manifest jsonb, add column diagnostic_manifests jsonb default '[]',
    add column provider_request_id text, add column request_digest text, add column maximum_micro_usd bigint,
    add column actual_micro_usd bigint, add column artifact_id uuid, add column outcome text;`);
  await db.exec(await migration('20260911233000_execution_attempt_projection.sql'));
  await db.exec(await migration('20260905183000_ms_paid_recovery_claim.sql'));
  await db.exec(await migration('20260911234000_provider_recovery_schedule.sql'));
  await db.exec(await migration('20260911235000_execution_projection_outbox.sql'));
  await db.exec(await migration('20260911235500_execution_projection_lifecycle.sql'));
  await db.exec(await migration('20260912012559_preserve_provider_build_provenance.sql'));
  await db.exec(await migration('20260912054628_director_diagnostic_causes.sql'));
});
after(async()=>{await db.close();});

async function project(){
  const result=await rpc('project_execution_outbox',[100]);
  if(result.failed){
    // Make the first SQL error readable in a synthetic test; production stores
    // only SQLSTATE and never copies potentially sensitive exception messages.
    const event=(await db.query('select * from morpheuswire_execution_outbox where error_code is not null limit 1')).rows[0];
    if(['production_attempt','provider_recovery','reasoning_replacement'].includes(event.entity_type)) await rpc('project_attempt_trace',[event.entity_id,false]);
    await rpc('project_execution_lifecycle',[event.production_run_id]);
    assert.fail(JSON.stringify(event));
  }
  return result;
}

test('committed reservation, agent and provider converge through the outbox without changing accounting',async()=>{
  const attempt=randomUUID(), job=randomUUID();
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,status,category,target_id,tariff_snapshot,revision_stamp,purpose,maximum_micro_usd)
    values($1,$2,'reserved','agent','scene_1:observer',$3,$4,'normal',2600000)`,
    [attempt,run,{provider:'xai',model:'test-model',operation:'responses'},{board_revision:'board-1'}]);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_execution_spans where id=$1',[attempt])).rows[0].n,0);
  await project();
  let provider=(await db.query('select * from morpheuswire_execution_spans where id=$1',[attempt])).rows[0];
  assert.equal(provider.status,'pending'); assert.equal(provider.trace_id,run);
  const agent=(await db.query('select * from morpheuswire_agent_runs where span_id=$1',[provider.parent_span_id])).rows[0];
  assert.equal(agent.attempt_id,attempt); assert.equal(agent.status,'pending');
  assert.equal(agent.agent_role,'observer'); assert.equal(agent.agent_name,'frame_observer');
  assert.equal(agent.purpose,'normal'); assert.equal(agent.target_id,'scene_1');
  await db.query(`insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,payload)
    values($1,'project',$2,'running',$3)`,[job,owner,{ms_director:{run_id:run,operation:'frames'},dispatch_revision:'sha',worker_build_revision:'sha'}]);
  await db.query("update morpheuswire_production_attempts set status='submitting',job_id=$2 where id=$1",[attempt,job]);
  await db.query("update morpheuswire_production_attempts set status='submitted',provider_request_id='saved-request' where id=$1",[attempt]);
  const reference={artifact_id:randomUUID(),sha256:'b'.repeat(64),durable_uri:'supabase://project-assets/project/receipt'};
  await db.query('update morpheuswire_production_attempts set response_manifest=$2 where id=$1',[attempt,reference]);
  await project();
  provider=(await db.query('select * from morpheuswire_execution_spans where id=$1',[attempt])).rows[0];
  assert.equal(provider.metadata.lifecycle,'response_received'); assert.equal(provider.metadata.financial_state,'unresolved');
  assert.equal(provider.provider_request_id,'saved-request'); assert.equal(provider.pipeline_job_id,job);
  assert.equal(provider.stage,'frames'); assert.equal(provider.build_revision,'sha');
  assert.deepEqual(provider.output_reference,reference);
  const updatedAgent=(await db.query('select * from morpheuswire_agent_runs where span_id=$1',[provider.parent_span_id])).rows[0];
  assert.deepEqual(updatedAgent.response_reference,reference); assert.equal(updatedAgent.provider_request_id,'saved-request');
  const transitions=(await db.query("select to_state from morpheuswire_state_transitions where entity_type='production_attempt' and entity_id=$1 order by created_at,sequence",[attempt])).rows;
  assert.deepEqual(transitions.map(x=>x.to_state),['reserved','submitting','submitted','response_received']);
  await db.query("update morpheuswire_production_attempts set status='complete',actual_micro_usd=200,outcome='delivered' where id=$1",[attempt]);
  await project();
  provider=(await db.query('select * from morpheuswire_execution_spans where id=$1',[attempt])).rows[0];
  assert.equal(provider.status,'complete'); assert.equal(provider.metadata.actual_micro_usd,200);
  assert.equal(provider.metadata.financial_state,'settled'); assert.ok(provider.ended_at);
});

test('projection failure cannot roll back committed financial state',async()=>{
  const attempt=randomUUID(), foreignJob=randomUUID();
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,status,category,target_id,tariff_snapshot,purpose)
    values($1,$2,'reserved','image','frame_1',$3,'normal')`,[attempt,run,{provider:'replicate',model:'test',operation:'image'}]);
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status) values($1,'other',$2,'running')",[foreignJob,other]);
  await db.query("update morpheuswire_production_attempts set status='submitting',job_id=$2 where id=$1",[attempt,foreignJob]);
  const result=await rpc('project_execution_outbox',[100]);
  assert.ok(result.failed>0);
  assert.equal((await db.query('select status from morpheuswire_production_attempts where id=$1',[attempt])).rows[0].status,'submitting');
  assert.ok((await db.query('select error_code from morpheuswire_execution_outbox where entity_id=$1 and error_code is not null',[attempt])).rows.length);
  await db.query('update morpheuswire_production_attempts set job_id=null where id=$1',[attempt]);
  await db.query('update morpheuswire_execution_outbox set next_attempt_at=now() where entity_id=$1',[attempt]);
  await project();
});

test('even an outbox insertion failure never rolls back the authoritative attempt',async()=>{
  const attempt=randomUUID();
  await db.exec(`create function test_reject_outbox() returns trigger language plpgsql as $$begin raise exception 'synthetic telemetry failure'; end$$;
    create trigger test_outbox_failure before insert on morpheuswire_execution_outbox for each row execute function test_reject_outbox();`);
  try{
    await db.query("insert into morpheuswire_production_attempts(id,run_id,status,category,target_id,tariff_snapshot) values($1,$2,'reserved','image','unobserved-frame',$3)",[attempt,run,{provider:'replicate',operation:'image'}]);
    assert.equal((await db.query('select status from morpheuswire_production_attempts where id=$1',[attempt])).rows[0].status,'reserved');
  }finally{await db.exec('drop trigger test_outbox_failure on morpheuswire_execution_outbox; drop function test_reject_outbox();');}
  await project();
  assert.ok(await rpc('reconcile_execution_projection',[10])>=1);
  await project();
  const recovered=(await db.query('select metadata,time_accuracy from morpheuswire_execution_spans where id=$1',[attempt])).rows[0];
  assert.equal(recovered.metadata.historical_projection,true); assert.equal(recovered.time_accuracy,'observed');
  assert.equal(await rpc('reconcile_execution_projection',[10]),0);
  const newJob=randomUUID();
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,payload) values($1,'project',$2,'running',$3)",
    [newJob,owner,{ms_director:{run_id:run,operation:'frames'},worker_build_revision:'new-worker',dispatch_revision:'new-worker'}]);
  await db.query("update morpheuswire_production_attempts set status='submitted',provider_request_id='historical-request',updated_at=clock_timestamp(),job_id=$2 where id=$1",[attempt,newJob]);
  await project();
  const later=(await db.query('select metadata,time_accuracy,build_revision,worker_build_revision from morpheuswire_execution_spans where id=$1',[attempt])).rows[0];
  assert.equal(later.metadata.historical_projection,true);
  assert.equal(later.time_accuracy,'observed');
  assert.equal(later.build_revision,null); assert.equal(later.worker_build_revision,null);
});

async function start(extra={}){
  const id=randomUUID();
  return rpc('start_execution_span',[owner,{span_id:id,trace_id:run,project_id:'project',owner_user_id:owner,
    production_run_id:run,stage:'frames',operation:'frame_director',actor_type:'agent',actor_name:'frame_director',...extra}]);
}

test('actual migration records parentage, duration and state transitions atomically',async()=>{
  const parent=await start();
  const child=await start({parent_span_id:parent.span_id,actor_type:'provider',operation:'responses',provider:'xai'});
  assert.equal(child.trace_id,parent.trace_id);
  assert.equal(child.parent_span_id,parent.span_id);
  const result=await rpc('finish_execution_span',[owner,child.span_id,'waiting','provider_recovery_window_active',{}]);
  assert.equal(result.status,'waiting');
  assert.ok(result.duration_ms>=0);
  const changes=(await db.query('select from_state,to_state,reason_code from morpheuswire_state_transitions where span_id=$1 order by created_at,sequence',[child.span_id])).rows;
  assert.deepEqual(changes.map(x=>x.to_state),['running','waiting']);
  assert.equal(changes[1].reason_code,'provider_recovery_window_active');
});

test('cross-owner parent/run identities cannot manufacture a trace',async()=>{
  const parent=await start();
  await assert.rejects(rpc('start_execution_span',[other,{span_id:randomUUID(),trace_id:run,production_run_id:run,
    project_id:'other',owner_user_id:other,parent_span_id:parent.span_id,stage:'frames',operation:'stolen',actor_type:'agent'}]),/execution_trace_run_mismatch/);
  await assert.rejects(rpc('finish_execution_span',[other,parent.span_id,'complete','operation_complete',{}]),/execution_span_unavailable/);
});

test('agent row is linked before its call and finishes with its span',async()=>{
  const span=await start();
  const agent=await rpc('record_traced_agent',[owner,{id:span.id,span_id:span.id,trace_id:run,project_id:'project',
    production_run_id:run,agent_name:'frame_director',agent_role:'image_director',provider:'xai',model:'test',prompt_sha256:'a'.repeat(64)}]);
  assert.equal(agent.trace_id,run);
  assert.equal(agent.user_id,owner);
  await rpc('finish_execution_span',[owner,span.id,'failed','visual_schema_invalid',{error_code:'visual_schema_invalid',error_class:'ValidationError'}]);
  const row=(await db.query('select status,error_code,latency_ms from morpheuswire_agent_runs where id=$1',[span.id])).rows[0];
  assert.equal(row.status,'failed'); assert.equal(row.error_code,'visual_schema_invalid'); assert.ok(row.latency_ms>=0);
});

test('repeated completion retains timestamps and cannot rewrite a terminal outcome',async()=>{
  const span=await start();
  const first=await rpc('finish_execution_span',[owner,span.id,'complete','operation_complete',{}]);
  assert.deepEqual(await rpc('finish_execution_span',[owner,span.id,'complete','operation_complete',{}]),first);
  await assert.rejects(rpc('finish_execution_span',[owner,span.id,'failed','operation_failed',{}]),/execution_span_already_final/);
});

test('explicit transitions require reasons and preserve immutable replay identity',async()=>{
  const span=await start();
  const event={id:randomUUID(),trace_id:run,span_id:span.id,project_id:'project',production_run_id:run,
    entity_type:'production_attempt',entity_id:randomUUID(),from_state:'submitted',to_state:'response_unavailable',
    reason_code:'provider_response_unavailable'};
  const first=await rpc('record_execution_transition',[owner,event]);
  assert.deepEqual(await rpc('record_execution_transition',[owner,event]),first);
  await assert.rejects(rpc('record_execution_transition',[owner,{...event,reason_reference:{artifact_id:randomUUID()}}]),/execution_transition_immutable/);
  await assert.rejects(rpc('record_execution_transition',[owner,{...event,to_state:'complete'}]),/execution_transition_immutable/);
  await assert.rejects(rpc('record_execution_transition',[owner,{...event,id:randomUUID(),reason_code:''}]),/check constraint/);
});

test('build mismatch produces a durable anomaly with both exact revisions',async()=>{
  const span=await start({dispatch_revision:'old-sha',worker_build_revision:'new-sha'});
  const rows=(await db.query('select reason_code,details from morpheuswire_observability_anomalies where span_id=$1',[span.id])).rows;
  assert.deepEqual(rows,[{reason_code:'worker_build_revision_mismatch',details:{dispatch_revision:'old-sha',worker_build_revision:'new-sha'}}]);
});

test('one current diagnostic persists run state and denies foreign reads',async()=>{
  await db.query("update morpheuswire_pipeline_jobs set status='complete' where project_id='project'");
  const job=randomUUID();
  await db.query('insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,payload) values($1,$2,$3,$4,$5)',
    [job,'project',owner,'error',{ms_director:{run_id:run,operation:'frames'},ms_director_result:{run_id:run,stage:'frames',status:'needs_input',reason:'human_input_required'}}]);
  const row=await rpc('refresh_run_diagnostic',['project',owner,run]);
  assert.equal(row.status,'blocked'); assert.equal(row.reason_code,'human_input_required');
  assert.equal(row.pipeline_job_id,job); assert.equal(row.snapshot.recovery.action_required,null);
  await db.query('update morpheuswire_pipeline_jobs set status=$1 where id=$2',['running',job]);
  const resumed=await rpc('refresh_run_diagnostic',['project',owner,run]);
  assert.equal(resumed.status,'running'); assert.equal(resumed.reason_code,'execution_running');
  assert.equal(resumed.diagnostic_reference,null);
  assert.equal((await db.query('select * from morpheuswire_run_diagnostics where production_run_id=$1',[run])).rows.length,1);
  await assert.rejects(rpc('refresh_run_diagnostic',['project',other,run]),/execution_run_unavailable/);
});

test('authenticated owners can read their trace but cannot write spans or another owner data',async()=>{
  await db.exec('set role authenticated');
  try {
    await db.query("select set_config('request.jwt.claim.sub',$1,false)",[other]);
    assert.equal((await db.query('select id from morpheuswire_execution_spans')).rows.length,0);
    await db.query("select set_config('request.jwt.claim.sub',$1,false)",[owner]);
    assert.ok((await db.query('select id from morpheuswire_execution_spans')).rows.length>0);
    await assert.rejects(start(),/permission denied/);
  } finally { await db.exec('reset role'); }
});

async function recoveryFixture(){
  const projectId='recovery-'+randomUUID(), runId=randomUUID(), jobId=randomUUID(), attemptId=randomUUID(), fence=randomUUID();
  const reference={artifact_id:randomUUID(),sha256:'c'.repeat(64),durable_uri:'supabase://project-assets/'+projectId+'/diagnostic'};
  await db.query('insert into user_projects values($1,$2)',[projectId,owner]);
  await db.query('insert into morpheuswire_production_budgets(id,project_id,owner_user_id) values($1,$2,$3)',[runId,projectId,owner]);
  await db.query("insert into morpheuswire_production_runs(run_id,project_id,owner_user_id,status,context) values($1,$2,$3,'ready',$4)",[runId,projectId,owner,{review_policy:'automatic_clear'}]);
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,payload) values($1,$2,$3,'running',$4)",
    [jobId,projectId,owner,{ms_director:{run_id:runId,operation:'frames'}}]);
  await db.query("insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 hour')",[projectId,fence,jobId]);
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,status,category,job_id,target_id,provider_request_id,
    request_digest,maximum_micro_usd,tariff_snapshot,diagnostic_manifests,purpose)
    values($1,$2,'submitted','agent',$3,'frame:observer','original-request',$4,2600000,$5,$6,'normal')`,
    [attemptId,runId,jobId,'d'.repeat(64),{provider:'xai',model:'test',operation:'responses'},[reference]]);
  const args=[runId,owner,attemptId,jobId,fence,1];
  const step=(action,observation={})=>rpc('provider_recovery_step',[...args,action,observation]);
  const first=(await db.query('select clock_timestamp() t')).rows[0].t;
  const observation={provider_request_id:'original-request',request_digest:'d'.repeat(64),first_unavailable_at:first,diagnostic_reference:reference};
  return {projectId,runId,jobId,attemptId,args,step,observation,reference};
}

test('cold recovery keeps its deadline, suppresses early checks, and projects expiry through replacement authorization',async()=>{
  const f=await recoveryFixture();
  const window=await f.step('unavailable',f.observation);
  assert.equal(window.status,'waiting'); assert.equal(window.check_count,1);
  assert.ok(new Date(window.next_check_at)>new Date(window.last_checked_at));
  assert.equal((await f.step('claim')).check_allowed,false);
  await project();
  let span=(await db.query('select * from morpheuswire_execution_spans where id=$1',[f.attemptId])).rows[0];
  assert.equal(span.status,'waiting'); assert.equal(span.wait_kind,'provider_response');
  assert.equal(span.wait_target,'original-request'); assert.ok(span.next_action_at); assert.ok(span.timeout_at);
  const newFence=randomUUID();
  await db.query('update morpheuswire_project_execution_fences set lease_token=$2,fence_version=2 where project_id=$1',[f.projectId,newFence]);
  await assert.rejects(f.step('claim'),/production_stale_fence/);
  f.args[4]=newFence; f.args[5]=2;
  const restored=await f.step('claim');
  assert.equal(restored.first_unavailable_at,window.first_unavailable_at); assert.equal(restored.expires_at,window.expires_at);
  assert.equal(restored.check_allowed,false);
  // Synthetic clock advancement in the isolated SQL fixture, never production.
  await db.query("update morpheuswire_provider_recovery set first_unavailable_at=now()-interval '11 minutes',expires_at=now()-interval '1 minute',next_check_at=now()-interval '1 minute' where attempt_id=$1",[f.attemptId]);
  const due=await f.step('claim'); assert.equal(due.check_allowed,true);
  const expired=await f.step('unavailable',{...f.observation,first_unavailable_at:due.first_unavailable_at,
    check_token:due.check_token,failure_class:'provider_response_unavailable'});
  assert.equal(expired.status,'response_unavailable'); assert.equal(expired.next_check_at,null);
  assert.equal((await f.step('claim')).check_allowed,false);
  await db.query("update morpheuswire_pipeline_jobs set status='error',result=$2 where id=$1",[f.jobId,{status:'needs_input',stage:'frames',diagnostic_reference:f.reference}]);
  await project();
  span=(await db.query('select * from morpheuswire_execution_spans where id=$1',[f.attemptId])).rows[0];
  assert.equal(span.status,'blocked'); assert.equal(span.metadata.replacement_status,'replacement_required');
  assert.equal(span.reason_code,'provider_response_unavailable'); assert.equal(span.time_accuracy,'exact');
  const agent=(await db.query('select * from morpheuswire_execution_spans where id=$1',[span.parent_span_id])).rows[0];
  assert.equal(agent.status,'blocked');
  let diagnostic=(await db.query('select * from morpheuswire_run_diagnostics where production_run_id=$1',[f.runId])).rows[0];
  assert.equal(diagnostic.status,'blocked'); assert.equal(diagnostic.snapshot.recovery.action_required,'authorize_replacement');
  const root=(await db.query('select * from morpheuswire_execution_spans where trace_id=$1 and parent_span_id is null',[f.runId])).rows[0];
  assert.equal(root.status,'blocked'); assert.ok(root.ended_at);
  const transitions=(await db.query("select to_state from morpheuswire_state_transitions where trace_id=$1 and entity_id=$2 order by created_at,sequence",[f.runId,f.attemptId])).rows;
  assert.ok(transitions.some(x=>x.to_state==='response_unavailable')); assert.ok(transitions.some(x=>x.to_state==='replacement_required'));
  const replacementId=randomUUID();
  const originalBefore=(await db.query('select * from morpheuswire_production_attempts where id=$1',[f.attemptId])).rows[0];
  await db.query(`insert into morpheuswire_reasoning_replacements(authorization_id,run_id,original_attempt_id,replacement_attempt_id,original_provider_request_id,original_request_digest,original_maximum_micro_usd,proof_reference) values($1,$2,$3,$4,'original-request',$5,2600000,$6)`,
    [randomUUID(),f.runId,f.attemptId,replacementId,'d'.repeat(64),f.reference]);
  await project();
  const originalAfter=(await db.query('select * from morpheuswire_production_attempts where id=$1',[f.attemptId])).rows[0];
  assert.deepEqual(originalAfter,originalBefore);
  span=(await db.query('select * from morpheuswire_execution_spans where id=$1',[f.attemptId])).rows[0];
  assert.equal(span.status,'complete'); assert.equal(span.metadata.superseded,true);
  assert.equal(span.provider_request_id,'original-request'); assert.equal(span.metadata.financial_state,'unresolved');
  assert.equal(span.metadata.replacement_attempt_id,replacementId);
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,status,category,job_id,target_id,tariff_snapshot,purpose)
    values($1,$2,'reserved','agent',$3,'frame:observer',$4,'normal')`,[replacementId,f.runId,f.jobId,{provider:'xai',model:'test',operation:'responses'}]);
  await project();
  const replacement=(await db.query('select * from morpheuswire_execution_spans where id=$1',[replacementId])).rows[0];
  assert.equal(replacement.metadata.original_attempt_id,f.attemptId); assert.notEqual(replacement.id,span.id);
  assert.equal(replacement.parent_span_id,span.parent_span_id);
  assert.equal((await db.query("select count(*)::int n from morpheuswire_execution_spans where trace_id=$1 and actor_type='agent'",[f.runId])).rows[0].n,1);
  // Replaying the original event must not overwrite the current logical agent.
  await rpc('project_attempt_trace',[f.attemptId,false]);
  assert.equal((await db.query('select status from morpheuswire_execution_spans where id=$1',[span.parent_span_id])).rows[0].status,'pending');
  await db.query("update morpheuswire_production_attempts set status='complete',actual_micro_usd=1,provider_request_id='replacement-request' where id=$1",[replacementId]);
  await project();
  assert.equal((await db.query('select status from morpheuswire_execution_spans where id=$1',[span.parent_span_id])).rows[0].status,'complete');
  const rerun=randomUUID();
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,status,category,job_id,target_id,tariff_snapshot,purpose)
    values($1,$2,'reserved','agent',$3,'frame:observer',$4,'semantic_replan')`,[rerun,f.runId,f.jobId,{provider:'xai',model:'test',operation:'responses'}]);
  await project();
  assert.notEqual((await db.query('select parent_span_id from morpheuswire_execution_spans where id=$1',[rerun])).rows[0].parent_span_id,span.parent_span_id);
  assert.equal((await db.query('select provider_request_id from morpheuswire_execution_spans where id=$1',[span.id])).rows[0].provider_request_id,'original-request');
});

test('root/job finalization and automatic anomalies use authoritative outcomes without changing them',async()=>{
  const f=await recoveryFixture();
  await db.query("update morpheuswire_production_attempts set provider_request_id=null where id=$1",[f.attemptId]);
  await project();
  assert.ok((await db.query("select 1 from morpheuswire_observability_anomalies where trace_id=$1 and reason_code='submitted_provider_request_id_missing' and resolved_at is null",[f.runId])).rows.length);
  await db.query("update morpheuswire_production_runs set status='closed' where run_id=$1",[f.runId]);
  await db.query("update morpheuswire_pipeline_jobs set status='canceled' where id=$1",[f.jobId]);
  await project();
  const roots=(await db.query("select status,ended_at from morpheuswire_execution_spans where trace_id=$1 and (parent_span_id is null or actor_type='worker')",[f.runId])).rows;
  assert.equal(roots.length,2); assert.ok(roots.every(x=>x.status==='canceled'&&x.ended_at));
  const before=(await db.query('select * from morpheuswire_production_attempts where id=$1',[f.attemptId])).rows[0];
  await rpc('refresh_run_diagnostic',[f.projectId,owner,f.runId]);
  assert.deepEqual((await db.query('select * from morpheuswire_production_attempts where id=$1',[f.attemptId])).rows[0],before);
});

test('invariants detect conflicting recovery, liability, completion and evidence without repairing authority',async()=>{
  const f=await recoveryFixture();
  await f.step('unavailable',f.observation);
  await project();
  const replacement=randomUUID();
  await db.query(`insert into morpheuswire_reasoning_replacements(authorization_id,run_id,original_attempt_id,replacement_attempt_id,original_provider_request_id,original_request_digest,original_maximum_micro_usd,proof_reference) values($1,$2,$3,$4,'wrong-request',$5,999,$6)`,
    [randomUUID(),f.runId,f.attemptId,replacement,'wrong-digest',f.reference]);
  // A different recovery remains active so a completed diagnostic is contradictory.
  const second=randomUUID();
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,status,category,provider_request_id,maximum_micro_usd)
    values($1,$2,'submitted','image','second-request',1)`,[second,f.runId]);
  await db.query(`insert into morpheuswire_provider_recovery(attempt_id,trace_id,project_id,owner_user_id,provider_request_id,
    status,first_unavailable_at,last_checked_at,next_check_at,expires_at,check_count,diagnostic_reference)
    values($1,$2,$3,$4,'second-request','waiting',now(),now(),now()+interval '2 minutes',now()+interval '10 minutes',1,$5)`,
    [second,f.runId,f.projectId,owner,f.reference]);
  await db.query("update morpheuswire_production_attempts set status='canceled' where id=$1",[f.attemptId]);
  await db.query("update morpheuswire_execution_spans set status='complete',ended_at=null where trace_id=$1 and parent_span_id is null",[f.runId]);
  await db.query("update morpheuswire_execution_spans set status='running' where id=$1",[f.attemptId]);
  await db.query("update morpheuswire_run_diagnostics set status='complete' where production_run_id=$1",[f.runId]);
  const before=(await db.query('select * from morpheuswire_production_attempts where run_id=$1 order by id',[f.runId])).rows;
  assert.ok(await rpc('check_execution_invariants',[f.runId])>=6);
  const anomalies=(await db.query('select reason_code,severity from morpheuswire_observability_anomalies where trace_id=$1 and resolved_at is null',[f.runId])).rows;
  for(const code of ['provider_recovery_attempt_state_mismatch','replacement_original_identity_mismatch',
    'replacement_original_liability_overwritten','complete_span_missing_end_time','complete_root_has_active_children','complete_diagnostic_has_active_recovery']){
    assert.ok(anomalies.some(x=>x.reason_code===code),code);
  }
  assert.equal(anomalies.find(x=>x.reason_code==='replacement_original_liability_overwritten').severity,'critical');
  assert.deepEqual((await db.query('select * from morpheuswire_production_attempts where run_id=$1 order by id',[f.runId])).rows,before);
  const event=(await db.query('select id from morpheuswire_execution_outbox where production_run_id=$1 limit 1',[f.runId])).rows[0];
  await assert.rejects(db.query('update morpheuswire_execution_outbox set reason_reference=$2 where id=$1',[event.id,{artifact_id:randomUUID()}]),/execution_outbox_evidence_immutable/);
});

test('reconciliation catches lost recovery and replacement events without an attempt update',async()=>{
  const f=await recoveryFixture();
  await project();
  const attemptBefore=(await db.query('select * from morpheuswire_production_attempts where id=$1',[f.attemptId])).rows[0];
  // Simulate enqueue failure, then restore it before the independent sweep.
  await db.exec('alter table morpheuswire_provider_recovery disable trigger execution_projection_outbox');
  try { await f.step('unavailable',f.observation); }
  finally { await db.exec('alter table morpheuswire_provider_recovery enable trigger execution_projection_outbox'); }
  assert.ok(await rpc('reconcile_execution_projection',[10])>=1);
  await project();
  assert.equal((await db.query('select status from morpheuswire_execution_spans where id=$1',[f.attemptId])).rows[0].status,'waiting');
  const replacement=randomUUID();
  await db.exec('alter table morpheuswire_reasoning_replacements disable trigger execution_projection_outbox');
  try {
    await db.query(`insert into morpheuswire_reasoning_replacements(authorization_id,run_id,original_attempt_id,replacement_attempt_id,
      original_provider_request_id,original_request_digest,original_maximum_micro_usd,proof_reference)
      values($1,$2,$3,$4,'original-request',$5,2600000,$6)`,[randomUUID(),f.runId,f.attemptId,replacement,'d'.repeat(64),f.reference]);
  } finally { await db.exec('alter table morpheuswire_reasoning_replacements enable trigger execution_projection_outbox'); }
  assert.ok(await rpc('reconcile_execution_projection',[10])>=1);
  await project();
  assert.equal((await db.query('select metadata from morpheuswire_execution_spans where id=$1',[f.attemptId])).rows[0].metadata.replacement_attempt_id,replacement);
  assert.deepEqual((await db.query('select * from morpheuswire_production_attempts where id=$1',[f.attemptId])).rows[0],attemptBefore);
  assert.equal(await rpc('reconcile_execution_projection',[10]),0);
});

test('delayed projection preserves authoritative occurrence time and immutable event evidence',async()=>{
  const f=await recoveryFixture();
  const occurred='2026-09-10T12:30:00.000Z';
  await db.query("update morpheuswire_production_attempts set status='complete',actual_micro_usd=1,created_at=$2::timestamptz-interval '2 seconds',updated_at=$2 where id=$1",[f.attemptId,occurred]);
  const event=(await db.query("select * from morpheuswire_execution_outbox where entity_id=$1 and to_state='complete'",[f.attemptId])).rows[0];
  await project();
  const transition=(await db.query('select * from morpheuswire_state_transitions where id=$1',[event.id])).rows[0];
  assert.equal(new Date(transition.occurred_at).toISOString(),occurred);
  assert.ok(new Date(transition.observed_at)>new Date(transition.occurred_at));
  const provider=(await db.query('select * from morpheuswire_execution_spans where id=$1',[f.attemptId])).rows[0];
  const agent=(await db.query('select * from morpheuswire_execution_spans where id=$1',[provider.parent_span_id])).rows[0];
  for(const span of [provider,agent]){
    assert.equal(new Date(span.ended_at).toISOString(),occurred);
    assert.equal(new Date(span.started_at).toISOString(),'2026-09-10T12:29:58.000Z');
    assert.equal(span.time_accuracy,'exact');
  }
  await assert.rejects(db.query('update morpheuswire_execution_outbox set occurred_at=now() where id=$1',[event.id]),/execution_outbox_evidence_immutable/);
});

test('projection retry is bounded and a successful export finalizes root and job',async()=>{
  const f=await recoveryFixture();
  await db.query("update morpheuswire_production_attempts set status='complete',actual_micro_usd=1,outcome='delivered' where id=$1",[f.attemptId]);
  const assembly={artifact_id:randomUUID(),sha256:'e'.repeat(64),durable_uri:'supabase://project-assets/'+f.projectId+'/assembly'};
  await db.query("update morpheuswire_pipeline_jobs set status='complete',job_key='video_generation',payload=$2,result=$3,started_at=clock_timestamp()-interval '2 seconds',completed_at=clock_timestamp() where id=$1",
    [f.jobId,{ms_director:{run_id:f.runId,operation:'clips'}},{status:'complete',stage:'clips',assembly_reference:assembly}]);
  await project();
  const root=(await db.query('select * from morpheuswire_execution_spans where trace_id=$1 and parent_span_id is null',[f.runId])).rows[0];
  assert.equal(root.status,'complete'); assert.ok(root.ended_at); assert.deepEqual(root.output_reference,assembly);
  const sourceJob=(await db.query('select started_at,completed_at from morpheuswire_pipeline_jobs where id=$1',[f.jobId])).rows[0];
  assert.equal(new Date(root.ended_at).getTime(),new Date(sourceJob.completed_at).getTime());
  assert.equal(root.time_accuracy,'exact');
  const spans=(await db.query("select status from morpheuswire_execution_spans where trace_id=$1 and actor_type='worker'",[f.runId])).rows;
  assert.ok(spans.every(x=>x.status==='complete'));
  const count=(await db.query('select count(*)::int n from morpheuswire_execution_spans where trace_id=$1',[f.runId])).rows[0].n;
  assert.equal((await rpc('project_execution_outbox',[100])).projected,0);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_execution_spans where trace_id=$1',[f.runId])).rows[0].n,count);
  // Induce an identity projection error in synthetic source data, then exhaust
  // five attempts. Accounting is unchanged and the event is visibly parked.
  const broken=randomUUID();
  await db.query("insert into morpheuswire_production_attempts(id,run_id,status,category,job_id,target_id) values($1,$2,'submitted','image',$3,'bad')",
    [broken,f.runId,(await db.query("select id from morpheuswire_pipeline_jobs where project_id='other' limit 1")).rows[0].id]);
  for(let i=0;i<5;i++){
    await db.query('update morpheuswire_execution_outbox set next_attempt_at=now() where entity_id=$1',[broken]);
    assert.ok((await rpc('project_execution_outbox',[100])).failed>=1);
  }
  assert.equal((await rpc('project_execution_outbox',[100])).failed,0);
  const parked=(await db.query('select projection_attempts,error_code,projected_at from morpheuswire_execution_outbox where entity_id=$1',[broken])).rows[0];
  assert.equal(parked.projection_attempts,5); assert.ok(parked.error_code); assert.equal(parked.projected_at,null);
  const anomaly=(await db.query("select severity,details from morpheuswire_observability_anomalies where trace_id=$1 and reason_code='execution_projection_parked' and resolved_at is null",[f.runId])).rows[0];
  assert.equal(anomaly.severity,'critical'); assert.equal(anomaly.details.source_entity_id,broken);
  assert.equal(anomaly.details.projection_attempts,5);
  assert.equal((await db.query('select status from morpheuswire_production_attempts where id=$1',[broken])).rows[0].status,'submitted');
});

test('two recovery transitions in one transaction retain ordered immutable snapshots after commit',async()=>{
  const f=await recoveryFixture();
  const first=new Date(Date.now()-12*60*1000).toISOString();
  await db.exec('begin');
  const saved=await f.step('unavailable',{...f.observation,first_unavailable_at:first,failure_class:'provider_response_unavailable'});
  assert.equal(saved.status,'response_unavailable');
  await db.exec('commit');
  const events=(await db.query("select * from morpheuswire_execution_outbox where entity_type='provider_recovery' and entity_id=$1 order by sequence",[f.attemptId])).rows;
  assert.deepEqual(events.map(e=>[e.from_state,e.to_state]),[[null,'waiting'],['waiting','response_unavailable']]);
  assert.ok(events[0].sequence<events[1].sequence);
  assert.ok(events[0].facts.next_check_at);assert.equal(events[1].facts.next_check_at,null);
  assert.deepEqual(events[0].reason_reference,f.reference);assert.deepEqual(events[1].reason_reference,f.reference);
  for(let i=0;i<30;i++) await project();
  const transitions=(await db.query("select * from morpheuswire_state_transitions where entity_type='provider_recovery' and entity_id=$1 order by source_sequence",[f.attemptId])).rows;
  assert.deepEqual(transitions.map(e=>[e.from_state,e.to_state]),[[null,'waiting'],['waiting','response_unavailable']]);
  assert.deepEqual(transitions.map(e=>e.reason_reference),events.map(e=>e.reason_reference));
  assert.deepEqual(transitions.map(e=>e.source_sequence),events.map(e=>e.sequence));
  assert.deepEqual(transitions.map(e=>e.occurred_at),events.map(e=>e.occurred_at));
});

test('delayed projection preserves execution A while replacement and current diagnostic record B',async()=>{
  const f=await recoveryFixture();
  // Fixture already submitted without attribution: that unknown must stay unknown.
  await db.query("update morpheuswire_pipeline_jobs set payload=payload||$2 where id=$1",[f.jobId,
    {dispatch_revision:'build-a',worker_build_revision:'build-a',web_build_revision:'web-a'}]);
  const original=randomUUID(), replacement=randomUUID();
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,job_id,status,category,target_id,purpose,maximum_micro_usd,provider_request_id)
    values($1,$2,$3,'submitted','agent','frame:observer','normal',100,'request-a')`,[original,f.runId,f.jobId]);
  // Reclaim BEFORE any projector runs. Joining the current job here would lie.
  await db.query("update morpheuswire_pipeline_jobs set payload=payload||$2 where id=$1",[f.jobId,{worker_build_revision:'build-b'}]);
  await db.query(`insert into morpheuswire_reasoning_replacements(authorization_id,run_id,original_attempt_id,replacement_attempt_id,
    original_provider_request_id,original_maximum_micro_usd) values($1,$2,$3,$4,'request-a',100)`,[randomUUID(),f.runId,original,replacement]);
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,job_id,status,category,target_id,purpose,maximum_micro_usd,provider_request_id)
    values($1,$2,$3,'submitted','agent','frame:observer','contract_repair',100,'request-b')`,[replacement,f.runId,f.jobId]);
  await rpc('project_attempt_trace',[replacement,false]);
  await rpc('project_attempt_trace',[original,false]);
  await rpc('project_attempt_trace',[f.attemptId,false]);
  const spans=(await db.query('select * from morpheuswire_execution_spans where id=any($1::uuid[])',[[original,replacement,f.attemptId]])).rows;
  const a=spans.find(s=>s.id===original), b=spans.find(s=>s.id===replacement);
  assert.equal(a.worker_build_revision,'build-a'); assert.equal(b.worker_build_revision,'build-b');
  assert.equal(a.metadata.execution_build_revision,'build-a');
  assert.equal(a.parent_span_id,b.parent_span_id);
  assert.equal((await db.query('select worker_build_revision from morpheuswire_execution_spans where id=$1',[a.parent_span_id])).rows[0].worker_build_revision,'build-a');
  assert.equal(spans.find(s=>s.id===f.attemptId).worker_build_revision,null);
  await db.query("update morpheuswire_pipeline_jobs set payload=payload||$2 where id=$1",[f.jobId,{worker_build_revision:'build-c'}]);
  await rpc('project_attempt_trace',[original,false]);
  assert.equal((await db.query('select worker_build_revision from morpheuswire_execution_spans where id=$1',[original])).rows[0].worker_build_revision,'build-a');
  const diagnostic=await rpc('refresh_run_diagnostic',[f.projectId,owner,f.runId]);
  assert.deepEqual(diagnostic.snapshot.builds,{dispatch_revision:'build-a',worker_build_revision:'build-c',web_build_revision:'web-a'});
  assert.equal(diagnostic.snapshot.build_alignment,'execution_revision_mismatch');
  await db.query("update morpheuswire_pipeline_jobs set payload=payload||$2 where id=$1",[f.jobId,{worker_build_revision:'build-a'}]);
  assert.equal((await rpc('refresh_run_diagnostic',[f.projectId,owner,f.runId])).snapshot.build_alignment,'aligned');
  await db.query("update morpheuswire_pipeline_jobs set payload=payload||$2 where id=$1",[f.jobId,{worker_build_revision:null}]);
  assert.equal((await rpc('refresh_run_diagnostic',[f.projectId,owner,f.runId])).snapshot.build_alignment,'attribution_unknown');
  await rpc('check_execution_invariants',[f.runId]);
  assert.ok((await db.query("select 1 from morpheuswire_observability_anomalies where entity_id=$1 and reason_code='native_execution_build_missing' and resolved_at is null",[f.attemptId])).rows.length);
  assert.equal(a.provider_request_id,'request-a'); assert.equal(a.metadata.financial_state,'unresolved');
});

test('historical unknown builds are exempt and never filled from a later claim',async()=>{
  const f=await recoveryFixture();
  await rpc('project_attempt_trace',[f.attemptId,true]);
  await db.query("update morpheuswire_pipeline_jobs set payload=payload||$2 where id=$1",[f.jobId,{worker_build_revision:'later-build'}]);
  await rpc('project_attempt_trace',[f.attemptId,false]);
  await rpc('check_execution_invariants',[f.runId]);
  const span=(await db.query('select * from morpheuswire_execution_spans where id=$1',[f.attemptId])).rows[0];
  assert.equal(span.worker_build_revision,null); assert.equal(span.metadata.historical_projection,true);
  assert.equal((await db.query("select 1 from morpheuswire_observability_anomalies where entity_id=$1 and reason_code='native_execution_build_missing' and resolved_at is null",[f.attemptId])).rows.length,0);
});


test('structured rejection survives final diagnostic without changing authoritative state',async()=>{
  const {runId:run,jobId:job,projectId}=await recoveryFixture();
  const cause={status:'needs_input',stage:'prepare',reason:'production_input_required',
    reason_code:'storyatom_assignment_changed', requires_user_input:false,
    source_error:{system:'story_atom',code:'ASSIGNMENT_CHANGED',pointer:'/result/coverage_revision'},
    runtime_classification:{code:'storyatom_assignment_changed',class:'contract_validation',
      requires_user_input:false,repairability:'deterministic_server_repair'},
    repair_classification:'contract_repair',diagnostic_reference:{artifact_id:randomUUID()}};
  await db.query("update morpheuswire_pipeline_jobs set status='error',payload=$2 where id=$1",
    [job,{ms_director:{run_id:run,operation:'prepare'},ms_director_result:cause}]);
  const authority=async()=>({
    jobs:(await db.query('select * from morpheuswire_pipeline_jobs where id=$1',[job])).rows,
    run:(await db.query('select * from morpheuswire_production_runs where run_id=$1',[run])).rows,
    budget:(await db.query('select * from morpheuswire_production_budgets where id=$1',[run])).rows,
    attempts:(await db.query('select * from morpheuswire_production_attempts where run_id=$1 order by id',[run])).rows,
  });
  const before=await authority();
  const diagnostic=await rpc('refresh_run_diagnostic',[projectId,owner,run]);
  assert.equal(diagnostic.reason_code,cause.reason_code);
  for(const key of ['source_error','runtime_classification','requires_user_input','repair_classification','diagnostic_reference'])
    assert.deepEqual(diagnostic.snapshot[key],cause[key]);
  assert.equal(diagnostic.snapshot.execution_state,'blocked');
  assert.deepEqual(await authority(),before);
  await db.query("update morpheuswire_pipeline_jobs set status='running' where id=$1",[job]);
  const resumed=await rpc('refresh_run_diagnostic',[projectId,owner,run]);
  assert.equal(resumed.snapshot.source_error,null);
  assert.equal(resumed.snapshot.runtime_classification,null);
  assert.equal(resumed.reason_code,'execution_running');
});
