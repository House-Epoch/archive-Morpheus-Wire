// Actual budget cancellation + worker migration, synthetic PostgreSQL-engine
// rows. These checks are not hosted contention, provider, or wallet evidence.
import {before,after,beforeEach,afterEach,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db;
const owner=randomUUID(), other=randomUUID();
const profiles=['gemini31_av_24fps_v1','whisper_diarization_120s_v1'];
const hash=v=>createHash('sha256').update(v).digest('hex');
const migration=name=>readFile(new URL('../../supabase/migrations/'+name,import.meta.url),'utf8');
async function rpc(name,args=[]) {
  const call=`public.${name}(${args.map((_,i)=>'$'+(i+1)).join(',')})`;
  return (await db.query(name.startsWith('claim_')?`select to_jsonb(v) result from ${call} v`:`select ${call} result`,args)).rows[0]?.result;
}
async function artifact(project,role='manifest',checksum='a'.repeat(64),mime='application/json') {
  const id=randomUUID(),path=`${project}/ms/production/${role}/${id}/${checksum}`;
  await db.query('insert into morpheuswire_project_assets values($1,$2,$3,$4,$5,$6,$7,$8,$9)',
    [id,project,'ms_artifact',checksum,10,'assets',path,mime,{role,namespace:'production'}]);
  return {artifact_id:id,sha256:checksum,media_type:mime,durable_uri:'supabase://assets/'+path};
}
async function budget(run,project,held=0,committed=0,count=0) {
  await db.query(`insert into morpheuswire_production_budgets(id,project_id,owner_user_id,plan,revision_stamp,
    held_micro_usd,normal_held_micro_usd,committed_micro_usd,counters) values($1,$2,$3,'{}','{}',$4,$4,$5,$6)`,
    [run,project,owner,held,committed,{agent_call_cap:count,generated_video_ms_cap:0}]);
}
async function attempt(run,id,status='reserved',maximum=5800000,extra={}) {
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status,provider_request_id,job_id,fence_token,
    fence_version,receipt,response_manifest,actual_micro_usd,artifact_id)
    values($1,$2,'audit:observer','agent',false,$3,'{}','{}',$4,0,$5,$6,$7,$8,$9,$10,$11,$12,$13)`,
    [id,run,'d'.repeat(64),maximum,status,extra.provider_request_id??null,extra.job_id??null,extra.fence_token??null,
      extra.fence_version??null,extra.receipt??null,extra.response_manifest??null,extra.actual_micro_usd??null,extra.artifact_id??null]);
}
async function setup({prepared=true}={}) {
  const sourceRun=randomUUID(),run=randomUUID(),project='audit_'+run.replaceAll('-','');
  await budget(sourceRun,'source');
  const source=await artifact('source','clip','b'.repeat(64),'video/mp4'),media=randomUUID();
  await attempt(sourceRun,media,'complete',1,{actual_micro_usd:1,artifact_id:source.artifact_id});
  await db.query("update morpheuswire_production_attempts set outcome='delivered' where id=$1",[media]);
  const selected={format:'ms.operator_av_selection/v1',source_project_id:'source',user_id:owner,source_run_id:sourceRun,
    clip_id:'clip-one',source_reference:source,candidate_reference:await artifact('source'),director_input_reference:await artifact('source'),
    direction_reference:await artifact('source','observation'),compiled_request_reference:await artifact('source'),media_attempt_id:media,
    image_references:[],audit_project_id:project,audit_run_id:run,reason:'Synthetic Stop proof only.',
    recorded_at:new Date(Date.now()-1000).toISOString(),expires_at:new Date(Date.now()+3600000).toISOString(),
    maximum_micro_usd:6000000,operator_authorized:true,automatic_acceptance:false};
  const canonical=JSON.stringify(selected),reference=await artifact('source','manifest',hash(canonical));
  const audit=await rpc('morpheuswire_dispatch_av_audit',[owner,reference,canonical,'new-build']);
  const job=await claim();
  assert.equal(job.id,audit.job_id);
  const ids=[];
  for(const profile of profiles) ids.push((await db.query("select extensions.uuid_generate_v5($1,'ms.operator_av:'||$2) id",[run,profile])).rows[0].id);
  const control=prepared?await artifact(project):null;
  if(control) await rpc('morpheuswire_attach_av_audit_control',[run,owner,job.id,job.project_fence_token,job.project_fence_version,control]);
  return {run,project,job,ids,control};
}
const claim=()=>rpc('claim_morpheuswire_pipeline_job_with_capabilities',['worker','railway-prod','new-build',['operator_av_audit/v1']]);
const sweep=()=>rpc('morpheuswire_reconcile_stopped_av_audits');
async function stop(audit,{expire=true}={}) {
  await db.query("update morpheuswire_pipeline_jobs set status='error',cancel_requested=true where id=$1",[audit.job.id]);
  if(expire) await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=$1",[audit.project]);
}
async function facts(run) {
  const result={};
  for(const [key,table,column] of [['attempts','morpheuswire_production_attempts','run_id'],['budget','morpheuswire_production_budgets','id'],
    ['proofs','morpheuswire_av_audit_cancellations','run_id'],['stops','morpheuswire_av_audit_stops','run_id']]) {
    result[key]=(await db.query(`select to_jsonb(t) value from ${table} t where ${column}=$1 order by to_jsonb(t)::text`,[run])).rows.map(r=>r.value);
  }
  return result;
}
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
    create table morpheuswire_credit_transactions(id uuid primary key default gen_random_uuid(),user_id uuid,kind text,credits numeric,
      balance_after numeric,reference_id text,reference_kind text,tier_id text,api_markup_rate numeric,description text,metadata jsonb);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,user_id uuid,estimated_cost_usd numeric);`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  await db.query("insert into user_projects(id,owner_user_id,owner_email) values('source',$1,'fixture@example.invalid')",[owner]);
  await db.query('insert into morpheuswire_credit_wallets values($1,1000,0,now())',[owner]);
  const economics=await migration('20260811120000_post_paid_economics.sql');
  const floorStart=economics.indexOf('create or replace function public.morpheuswire_overdraft_floor()');
  await db.exec(economics.slice(floorStart,economics.indexOf('$$;',floorStart)+3));
  await db.exec(await migration('20260825070346_incremental_usage_charges.sql'));
  await db.exec(await migration('20260905120000_ms_production_budget.sql'));
  await db.exec('alter table morpheuswire_production_attempts add column response_manifest jsonb,add column media_wallet jsonb;');
  const av=await migration('20260906230000_ms_av_observation_usage.sql');
  await db.exec(av.slice(av.indexOf('create function public.morpheuswire_av_require_reference'),av.indexOf('create function public.morpheuswire_reserve_av_observation')));
  await db.exec(await migration('20260907010000_ms_av_worker.sql'));
});
beforeEach(async()=>{await db.exec('begin');});
afterEach(async()=>{await db.exec('rollback');});
after(async()=>{await db.close();});

test('Stop before preparation records two absent slots without creating money rows; replay and generic Retry cannot authorize POST',async()=>{
  const a=await setup({prepared:false});await stop(a);
  assert.deepEqual((await sweep()).reconciled_run_ids,[a.run]);
  const before=await facts(a.run);
  assert.equal(before.attempts.length,0);assert.equal(before.budget.length,0);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_token_usage')).rows[0].n,0);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_credit_transactions')).rows[0].n,0);
  assert.equal(before.proofs.length,2);assert.ok(before.proofs.every(p=>p.kind==='never_reserved'&&p.original_attempt===null));
  assert.equal(before.stops[0].control_reference,null);assert.equal(before.stops[0].source_job.cancel_requested,true);
  assert.equal((await claim()).id,a.job.id);
  assert.deepEqual((await sweep()).reconciled_run_ids,[]);assert.deepEqual(await facts(a.run),before);
  await budget(a.run,a.project);
  await assert.rejects(attempt(a.run,a.ids[0]),/av_audit_stopped_no_new_submission/);
});

test('Stop releases exactly the two actual reserved budget holds and archives full before rows',async()=>{
  const a=await setup();await budget(a.run,a.project,6000000,0,2);
  await attempt(a.run,a.ids[0]);await attempt(a.run,a.ids[1],'reserved',200000);
  const before=await facts(a.run);await stop(a);await sweep();const after=await facts(a.run);
  assert.equal(after.budget[0].held_micro_usd,0);assert.equal(after.budget[0].normal_held_micro_usd,0);
  assert.equal(after.budget[0].counters.agent_call_cap,0);assert.equal(after.budget[0].committed_micro_usd,0);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_token_usage')).rows[0].n,0);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_credit_transactions')).rows[0].n,0);
  for(const id of a.ids) {
    assert.deepEqual(after.proofs.find(p=>p.attempt_id===id).original_attempt,before.attempts.find(p=>p.id===id));
    assert.equal(await rpc('morpheuswire_av_cancellation_matches',[a.run,id]),true);
  }
  await sweep();assert.deepEqual(await facts(a.run),after);
  await db.query("update morpheuswire_pipeline_jobs set status='running',cancel_requested=false where id=$1",[a.job.id]);
  await db.query("update morpheuswire_production_attempts set status='reserved' where id=$1",[a.ids[0]]);
  await assert.rejects(db.query("update morpheuswire_production_attempts set status='submitting' where id=$1",[a.ids[0]]),/stopped_no_new_submission/);
});

for(const state of ['submitted','submitting','complete']) test('Stop preserves '+state+' liability/receipt and cancels only the other unsubmitted slot',async()=>{
  const a=await setup();const complete=state==='complete';await budget(a.run,a.project,complete?200000:6000000,complete?42:0,2);
  await attempt(a.run,a.ids[0],state,5800000,{job_id:a.job.id,fence_token:a.job.project_fence_token,fence_version:a.job.project_fence_version,
    provider_request_id:state==='submitting'?null:'same-provider-id',receipt:state==='submitting'?null:{id:'same-provider-id'},
    response_manifest:complete?await artifact(a.project,'observation'):null,actual_micro_usd:complete?42:null});
  await attempt(a.run,a.ids[1],'reserved',200000);const original=(await facts(a.run)).attempts.find(p=>p.id===a.ids[0]);
  await stop(a);await sweep();const after=await facts(a.run);
  assert.deepEqual(after.attempts.find(p=>p.id===a.ids[0]),original);
  assert.equal(after.budget[0].held_micro_usd,complete?0:5800000);assert.equal(after.proofs.length,1);
  const job=await claim();assert.equal(job.id,a.job.id);
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[job.id]);
  await db.query("update morpheuswire_project_execution_fences set status='released' where project_id=$1",[a.project]);
  const args=[a.run,owner,a.control,randomUUID(),'Recover the same known request after Stop.'];
  if(state==='submitting') await assert.rejects(rpc('morpheuswire_resume_av_audit',args),/exact_known_pair_required/);
  else {await rpc('morpheuswire_resume_av_audit',args);assert.equal((await claim()).id,a.job.id);}
});

test('live fence blocks sweep, then exactly expired lease permits one cleanup and fresh same-job claim',async()=>{
  const a=await setup();await budget(a.run,a.project,5800000,0,1);await attempt(a.run,a.ids[0]);await stop(a,{expire:false});
  const before=await facts(a.run);assert.equal((await sweep()).skipped[0].reason,'live_execution');assert.deepEqual(await facts(a.run),before);
  await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=$1",[a.project]);
  await sweep();const recovered=await claim();assert.equal(recovered.id,a.job.id);
  assert.ok(recovered.project_fence_version>a.job.project_fence_version);assert.notEqual(recovered.project_fence_token,a.job.project_fence_token);
  await assert.rejects(rpc('morpheuswire_validate_av_audit_claim',[a.run,owner,a.job.id,a.job.project_fence_token,a.job.project_fence_version]),/claim_lost/);
});

test('a malformed reserved row with submission evidence is retained rather than released',async()=>{
  const a=await setup();await budget(a.run,a.project,5800000,0,1);await attempt(a.run,a.ids[0],'reserved',5800000,{receipt:{id:'uncertain'}});
  const before=(await facts(a.run)).attempts;await stop(a);await sweep();const after=await facts(a.run);
  assert.deepEqual(after.attempts,before);assert.equal(after.budget[0].held_micro_usd,5800000);
  assert.equal(after.proofs.length,1);assert.equal(after.proofs[0].attempt_id,a.ids[1]);
});

test('tampering with a canceled row invalidates its exact proof and prevents explicit resume',async()=>{
  const a=await setup();await budget(a.run,a.project,5800000,0,1);await attempt(a.run,a.ids[0]);await stop(a);await sweep();
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[a.job.id]);
  await db.query("update morpheuswire_production_attempts set request_digest=$2 where id=$1",[a.ids[0],'e'.repeat(64)]);
  assert.equal(await rpc('morpheuswire_av_cancellation_matches',[a.run,a.ids[0]]),false);
  await assert.rejects(rpc('morpheuswire_resume_av_audit',[a.run,owner,a.control,randomUUID(),'Must refuse changed proof.']),/exact_known_pair_required/);
});

test('actual incremental wallet RPC debits only the known partial total and cold replay is no_delta',async()=>{
  const a=await setup(),usage=randomUUID();await budget(a.run,a.project,200000,100000,2);
  await attempt(a.run,a.ids[0],'complete',5800000,{provider_request_id:'known-terminal',actual_micro_usd:100000,
    response_manifest:await artifact(a.project,'observation')});
  await attempt(a.run,a.ids[1],'reserved',200000);
  await db.query('insert into morpheuswire_token_usage values($1,$2,$3,$4,0.1)',[a.ids[0],usage,a.project,owner]);
  const knownBefore=(await facts(a.run)).attempts.find(p=>p.id===a.ids[0]);
  await stop(a);await sweep();
  assert.equal((await facts(a.run)).budget[0].held_micro_usd,0);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_token_usage')).rows[0].n,1);
  // The Python service tests independently exercise actual cost_router and
  // financial conversion. This fixture isolates the installed money RPC.
  const args=[owner,usage,a.project,3,'Synthetic known partial audit',{billable_usd:0.1},null,null];
  const first=await rpc('economy_apply_incremental_charge',args);
  assert.equal(first.transitioned,true);assert.equal(first.charged_credits,3);
  const second=await rpc('economy_apply_incremental_charge',args);
  assert.equal(second.transitioned,false);assert.equal(second.reason,'no_delta');
  const ledger=(await db.query('select * from morpheuswire_credit_transactions where reference_id=$1',[usage])).rows;
  assert.equal(ledger.length,1);assert.equal(Number(ledger[0].credits),-3);
  assert.equal(Number((await db.query('select balance_credits from morpheuswire_credit_wallets where user_id=$1',[owner])).rows[0].balance_credits),997);
  assert.deepEqual((await facts(a.run)).attempts.find(p=>p.id===a.ids[0]),knownBefore);
});

test('only bounded service sweep can reconcile; service cannot rewrite immutable Stop/proof rows',async()=>{
  const a=await setup({prepared:false});await stop(a);
  for(const invalid of [0,21,null]) {
    await db.exec('savepoint invalid');
    await assert.rejects(rpc('morpheuswire_reconcile_stopped_av_audits',[invalid]),/sweep_limit/);
    await db.exec('rollback to invalid');
  }
  for(const role of ['anon','authenticated']) {
    await db.exec('savepoint acl;set local role '+role);
    await assert.rejects(sweep(),/permission denied/);await db.exec('rollback to acl');
  }
  await db.exec('set local role service_role');await sweep();
  await db.exec('savepoint immutable');
  await assert.rejects(db.exec('delete from morpheuswire_av_audit_stops'),/permission denied/);await db.exec('rollback to immutable');
  await db.exec('savepoint proof');
  await assert.rejects(db.exec("update morpheuswire_av_audit_cancellations set kind='reserved_canceled'"),/permission denied/);await db.exec('rollback to proof');
});
