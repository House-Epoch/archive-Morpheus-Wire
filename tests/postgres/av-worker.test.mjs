// Actual claim/dispatch SQL on PostgreSQL engine; synthetic rows, no paid/cloud proof.
import {before,after,beforeEach,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db;
const owner=randomUUID(), other=randomUUID();
const migration=new URL('../../supabase/migrations/20260907010000_ms_av_worker.sql',import.meta.url);
const hash=v=>createHash('sha256').update(v).digest('hex');
async function rpc(name,args) {
  const call=`public.${name}(${args.map((_,i)=>'$'+(i+1)).join(',')})`;
  const sql=name.startsWith('claim_')?`select to_jsonb(value) as result from ${call} value`:`select ${call} as result`;
  return (await db.query(sql,args)).rows[0]?.result;
}
async function artifact(project,role='manifest',checksum='a'.repeat(64),mime='application/json') {
  const id=randomUUID(), path=`${project}/ms/production/${role}/${id}/${checksum}`;
  await db.query('insert into morpheuswire_project_assets values($1,$2,$3,$4,$5,$6,$7,$8,$9)',
    [id,project,'ms_artifact',checksum,10,'assets',path,mime,{role,namespace:'production'}]);
  return {artifact_id:id,sha256:checksum,media_type:mime,durable_uri:'supabase://assets/'+path};
}
async function source(changes={}) {
  const run=randomUUID(), audit=randomUUID(), media=randomUUID(), project='audit_'+audit.replaceAll('-','');
  const source=await artifact('source','clip','b'.repeat(64),'video/mp4');
  await db.query('insert into morpheuswire_production_budgets values($1,$2,$3)',[run,'source',owner]);
  await db.query("insert into morpheuswire_production_attempts(id,run_id,status,outcome,actual_micro_usd,artifact_id) values($1,$2,'complete','delivered',1,$3)",[media,run,source.artifact_id]);
  const selected={format:'ms.operator_av_selection/v1',source_project_id:'source',user_id:owner,source_run_id:run,
    clip_id:'clip-one',source_reference:source,candidate_reference:await artifact('source'),
    director_input_reference:await artifact('source'),direction_reference:await artifact('source','observation'),
    compiled_request_reference:await artifact('source'),media_attempt_id:media,image_references:[],
    audit_project_id:project,audit_run_id:audit,reason:'Synthetic exact operator approval, not a live dispatch.',
    recorded_at:new Date(Date.now()-1000).toISOString(),expires_at:new Date(Date.now()+3600000).toISOString(),
    maximum_micro_usd:6000000,operator_authorized:true,automatic_acceptance:false,...changes};
  const canonical=JSON.stringify(selected), reference=await artifact('source','manifest',hash(canonical));
  return {selected,canonical,reference};
}
async function dispatch(value, user=owner) {
  return rpc('morpheuswire_dispatch_av_audit',[user,value.reference,value.canonical,'new-build']);
}
const claim=(capabilities=[],origin='railway-prod',revision='new-build',worker='new-worker')=>
  rpc('claim_morpheuswire_pipeline_job_with_capabilities',[worker,origin,revision,capabilities]);

test('claim atomically records each executing build and retains original dispatch on rescue',async()=>{
  const audit=await dispatch(await source());
  const first=await claim(['operator_av_audit/v1']);
  assert.equal(first.id,audit.job_id);
  assert.equal(first.payload.worker_build_revision,'new-build');
  assert.equal(first.payload.dispatch_revision,'new-build');
  assert.equal(first.payload.last_worker_name,'new-worker'); assert.ok(first.payload.worker_build_claimed_at);
  assert.equal(first.payload.last_claim_at,undefined); // Do not reset Python reclaim backoff.
  await db.query("update morpheuswire_pipeline_jobs set updated_at=now()-interval '40 minutes',next_eligible_at=now()-interval '1 minute' where id=$1",[first.id]);
  await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 minute' where owner_job_id=$1",[first.id]);
  const same=await claim(['operator_av_audit/v1']);
  assert.equal(same.payload.worker_build_revision,'new-build');
  assert.equal(same.payload.dispatch_revision,'new-build');
  await db.query("update morpheuswire_pipeline_jobs set updated_at=now()-interval '40 minutes',next_eligible_at=now()-interval '1 minute' where id=$1",[first.id]);
  await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 minute' where owner_job_id=$1",[first.id]);
  const resumed=await claim(['operator_av_audit/v1'],'railway-prod','build-b','worker-b');
  assert.equal(resumed.id,first.id); assert.equal(resumed.payload.worker_build_revision,'build-b');
  assert.equal(resumed.payload.dispatch_revision,'new-build'); assert.equal(resumed.payload.worker_claim_kind,'stale_running');
});
before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema extensions; create extension "uuid-ossp" with schema extensions;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid,owner_email text not null,name text,concept jsonb,storage_prefix text);
    create table morpheuswire_projects(id text primary key,slug text,name text,owner_user_id uuid,storage_prefix text,metadata jsonb);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text references user_projects(id),owner_user_id uuid,
      job_key text,status text,progress integer,target_phase integer,cancel_requested boolean default false,
      payload jsonb default '{}',attempt_count integer default 0,next_eligible_at timestamptz,
      started_at timestamptz,created_at timestamptz default now(),updated_at timestamptz default now(),
      worker_name text,claimed_by text,project_fence_token uuid,project_fence_version bigint,project_fence_expires_at timestamptz,result jsonb);
    create table worker_health_signals(service_name text,version text,updated_at timestamptz);
    create table morpheuswire_project_execution_fences(project_id text primary key,fence_version bigint,lease_token uuid,
      owner_job_id uuid,owner_job_key text,owner_worker_name text,status text,acquired_at timestamptz,heartbeat_at timestamptz,
      expires_at timestamptz,released_at timestamptz,updated_at timestamptz);
    create table morpheuswire_production_budgets(id uuid primary key,project_id text,owner_user_id uuid);
    create table morpheuswire_production_attempts(id uuid primary key,run_id uuid,status text,outcome text,actual_micro_usd bigint,
      artifact_id uuid,provider_request_id text,response_manifest jsonb);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,byte_size bigint,
      storage_bucket text,storage_object_path text,content_type text,metadata jsonb);`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  await db.query("insert into user_projects(id,owner_user_id,owner_email) values('source',$1,'fixture@example.invalid')",[owner]);
  const av=await readFile(new URL('../../supabase/migrations/20260906230000_ms_av_observation_usage.sql',import.meta.url),'utf8');
  await db.exec(av.slice(av.indexOf('create function public.morpheuswire_av_require_reference'),av.indexOf('create function public.morpheuswire_reserve_av_observation')));
  await db.exec(await readFile(migration,'utf8'));
  const attribution=await readFile(new URL('../../supabase/migrations/20260912012559_preserve_provider_build_provenance.sql',import.meta.url),'utf8');
  await db.exec(attribution.slice(attribution.indexOf('CREATE OR REPLACE FUNCTION'),attribution.indexOf('create or replace function public.morpheuswire_enqueue_execution_projection')));
});
beforeEach(async()=>{
  await db.exec("reset role; update morpheuswire_pipeline_jobs set status='complete'; delete from morpheuswire_project_execution_fences;");
});
after(async()=>{await db.close();});

test('capability implementation preserves all prior claim logic except the one AV predicate',async()=>{
  const old=await readFile(new URL('../../supabase/migrations/20260902010000_claim_rpc_rescue_when_dispatching_deploy_is_gone.sql',import.meta.url),'utf8');
  let expected=old.slice(old.indexOf('CREATE OR REPLACE FUNCTION')).replaceAll('\r\n','\n');
  expected=expected.replace('public.claim_morpheuswire_pipeline_job(','public.claim_morpheuswire_pipeline_job_with_capabilities(')
    .replace('  p_worker_origin text DEFAULT NULL,\n  p_worker_revision text DEFAULT NULL','  p_worker_origin text,\n  p_worker_revision text,\n  p_capabilities text[]')
    .replace('  WHERE job.cancel_requested = false',"  WHERE job.cancel_requested = false\n    AND (job.job_key <> 'operator_av_audit' OR (p_worker_origin = 'railway-prod'\n      AND normalized_worker_revision <> 'dev' AND coalesce('operator_av_audit/v1' = ANY(p_capabilities), false)))");
  const current=(await readFile(migration,'utf8')).replaceAll('\r\n','\n');
  assert.ok(current.includes(expected));
});

test('dispatch is idempotent and creates one recognized queue row with no paid budget',async()=>{
  const value=await source(), first=await dispatch(value), second=await dispatch(value);
  assert.equal(first.job_id,second.job_id);
  assert.equal((await db.query('select count(*)::int as n from morpheuswire_pipeline_jobs where project_id=$1',[first.project_id])).rows[0].n,1);
  assert.equal((await db.query('select count(*)::int as n from morpheuswire_production_budgets where id=$1',[first.run_id])).rows[0].n,0);
  assert.equal((await db.query('select job_key from morpheuswire_pipeline_jobs where id=$1',[first.job_id])).rows[0].job_key,'operator_av_audit');
});

test('legacy and null-origin workers cannot claim the recognized AV job',async()=>{
  const audit=await dispatch(await source());
  assert.equal(await rpc('claim_morpheuswire_pipeline_job',['old-worker',null,'new-build']),undefined);
  assert.equal(await claim([],null),undefined);
  assert.equal(await claim(['unrelated'],null),undefined);
  assert.equal(await claim(['operator_av_audit/v1'],null),undefined);
  assert.equal(await claim(['operator_av_audit/v1'],'railway-prod','dev'),undefined);
  assert.equal(await claim(['operator_av_audit/v1'],'local-dev'),undefined);
  assert.equal((await claim(['operator_av_audit/v1'])).id,audit.job_id);
});

test('a capable worker cannot steal a live claim and fence/version validates exact identities',async()=>{
  const audit=await dispatch(await source()), first=await claim(['operator_av_audit/v1']);
  assert.equal(await claim(['operator_av_audit/v1'],'railway-prod','new-build','second-worker'),undefined);
  const args=[audit.run_id,owner,first.id,first.project_fence_token,first.project_fence_version];
  assert.equal((await rpc('morpheuswire_validate_av_audit_claim',args)).valid,true);
  await assert.rejects(rpc('morpheuswire_validate_av_audit_claim',[...args.slice(0,1),other,...args.slice(2)]),/claim_lost/);
  await assert.rejects(rpc('morpheuswire_validate_av_audit_claim',[...args.slice(0,3),randomUUID(),args[4]]),/claim_lost/);
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[first.id]);
  await assert.rejects(rpc('morpheuswire_validate_av_audit_claim',args),/claim_lost/);
});

test('ordinary jobs remain claimable by legacy API without AV capability',async()=>{
  await dispatch(await source());
  const job=randomUUID();
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,payload) values($1,'source',$2,'script_generation','queued',$3)",
    [job,owner,{worker_origin:'railway-prod',dispatch_revision:'new-build'}]);
  assert.equal((await rpc('claim_morpheuswire_pipeline_job',['old-worker',null,'new-build'])).id,job);
});

test('expired fence and stale worker recover the same AV queue/dispatch identity',async()=>{
  const audit=await dispatch(await source()), first=await claim(['operator_av_audit/v1']);
  await db.query("update morpheuswire_pipeline_jobs set updated_at=now()-interval '31 minutes',next_eligible_at=null where id=$1",[first.id]);
  await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=$1",[audit.project_id]);
  const recovered=await claim(['operator_av_audit/v1'],'railway-prod','later-build','fresh-worker');
  assert.equal(recovered.id,first.id); assert.ok(recovered.project_fence_version>first.project_fence_version);
  assert.notEqual(recovered.project_fence_token,first.project_fence_token);
  assert.equal((await rpc('morpheuswire_validate_av_audit_claim',[audit.run_id,owner,recovered.id,recovered.project_fence_token,recovered.project_fence_version])).valid,true);
});

test('cold control attachment is immutable and requires an owned live claim',async()=>{
  const audit=await dispatch(await source()), job=await claim(['operator_av_audit/v1']);
  const control=await artifact(audit.project_id), otherControl=await artifact(audit.project_id);
  const args=[audit.run_id,owner,job.id,job.project_fence_token,job.project_fence_version];
  assert.deepEqual(await rpc('morpheuswire_attach_av_audit_control',[...args,control]),control);
  assert.deepEqual(await rpc('morpheuswire_attach_av_audit_control',[...args,control]),control);
  await assert.rejects(rpc('morpheuswire_attach_av_audit_control',[...args,otherControl]),/control_immutable/);
});

for(const [name,changes] of [['missing permission',{operator_authorized:false}],['over cap',{maximum_micro_usd:6000001}],
  ['expired',{expires_at:'2025-01-01T00:00:00Z'}],['source run reused',{audit_run_id:null}],['unexpected field',{extra:true}]]) {
  test('dispatch refuses '+name+' before creating an audit project',async()=>{
    const value=await source(changes);
    if(name==='source run reused') {value.selected.audit_run_id=value.selected.source_run_id;value.canonical=JSON.stringify(value.selected);
      value.reference=await artifact('source','manifest',hash(value.canonical));}
    await assert.rejects(dispatch(value));
    assert.equal((await db.query('select count(*)::int n from user_projects where id=$1',[value.selected.audit_project_id])).rows[0].n,0);
  });
}

test('owner and canonical hash mismatches refuse dispatch',async()=>{
  const value=await source();
  await assert.rejects(dispatch(value,other),/selection_invalid|owner_required/);
  await assert.rejects(dispatch({...value,canonical:value.canonical+' '}),/selection_hash/);
});

test('dispatch rejects null, empty, dev and oversized build revisions atomically',async()=>{
  const value=await source();
  for(const revision of [null,'','dev','1234567890123']) {
    await assert.rejects(rpc('morpheuswire_dispatch_av_audit',[owner,value.reference,value.canonical,revision]),/selection_invalid/);
  }
  assert.equal((await db.query('select count(*)::int n from user_projects where id=$1',[value.selected.audit_project_id])).rows[0].n,0);
});

async function parkedPair() {
  const audit=await dispatch(await source()), job=await claim(['operator_av_audit/v1']);
  const control=await artifact(audit.project_id);
  await rpc('morpheuswire_attach_av_audit_control',[audit.run_id,owner,job.id,job.project_fence_token,job.project_fence_version,control]);
  await db.query("update morpheuswire_pipeline_jobs set status='error',result='{\"diagnostic\":\"original\"}' where id=$1",[job.id]);
  await db.query("update morpheuswire_project_execution_fences set status='released',expires_at=now() where project_id=$1",[audit.project_id]);
  for(const profile of ['gemini31_av_24fps_v1','whisper_diarization_120s_v1']) {
    await db.query(`insert into morpheuswire_production_attempts(id,run_id,status,provider_request_id)
      values(extensions.uuid_generate_v5($1,'ms.operator_av:'||$2),$1,'submitted',$2)`,[audit.run_id,profile]);
  }
  return {audit,job,control,args:[audit.run_id,owner,control,randomUUID(),'Retrieve exact existing provider IDs.']};
}

test('explicit resume requeues only the same known pair and exact replay cannot reset a live claim',async()=>{
  const {audit,job,args}=await parkedPair();
  await db.query('update morpheuswire_pipeline_jobs set attempt_count=5 where id=$1',[job.id]);
  const before=(await db.query('select to_jsonb(a) value from morpheuswire_production_attempts a where run_id=$1 order by id',[audit.run_id])).rows;
  const first=await rpc('morpheuswire_resume_av_audit',args);
  assert.deepEqual(first.prior_result,{diagnostic:'original'});
  assert.equal(first.prior_claim_count,5);
  const recovered=await claim(['operator_av_audit/v1']); assert.equal(recovered.id,job.id);
  assert.deepEqual(await rpc('morpheuswire_resume_av_audit',args),first);
  assert.equal((await db.query('select status from morpheuswire_pipeline_jobs where id=$1',[job.id])).rows[0].status,'running');
  assert.deepEqual((await db.query('select to_jsonb(a) value from morpheuswire_production_attempts a where run_id=$1 order by id',[audit.run_id])).rows,before);
  await assert.rejects(rpc('morpheuswire_resume_av_audit',[...args.slice(0,4),'Another reason']),/replay_conflict/);
});

test('an unrelated paid attempt is rejected at insertion before it can contaminate resume',async()=>{
  const {audit}=await parkedPair();
  await assert.rejects(db.query("insert into morpheuswire_production_attempts(id,run_id,status,provider_request_id) values($1,$2,'submitted','extra')",
    [randomUUID(),audit.run_id]),/av_audit_fixed_attempt_required/);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_production_attempts where run_id=$1',[audit.run_id])).rows[0].n,2);
});

for(const fault of ['unknown_id','reserved','missing_attempt','wrong_owner','changed_control','cancel','live_fence','queued']) {
  test('resume refuses '+fault+' without queue or paid fact mutation',async()=>{
    const {audit,job,args}=await parkedPair();
    if(fault==='unknown_id') await db.query("update morpheuswire_production_attempts set status='submitting',provider_request_id=null where run_id=$1",[audit.run_id]);
    if(fault==='reserved') await db.query("update morpheuswire_production_attempts set status='reserved',provider_request_id=null where run_id=$1",[audit.run_id]);
    if(fault==='missing_attempt') await db.query('delete from morpheuswire_production_attempts where id=(select id from morpheuswire_production_attempts where run_id=$1 limit 1)',[audit.run_id]);
    if(fault==='wrong_owner') args[1]=other;
    if(fault==='changed_control') args[2]=await artifact(audit.project_id);
    if(fault==='cancel') await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[job.id]);
    if(fault==='live_fence') await db.query("update morpheuswire_project_execution_fences set status='held',expires_at=now()+interval '1 minute' where project_id=$1",[audit.project_id]);
    if(fault==='queued') await db.query("update morpheuswire_pipeline_jobs set status='queued' where id=$1",[job.id]);
    const before=(await db.query('select to_jsonb(j) value from morpheuswire_pipeline_jobs j where id=$1',[job.id])).rows;
    await assert.rejects(rpc('morpheuswire_resume_av_audit',args),/av_resume_/);
    assert.deepEqual((await db.query('select to_jsonb(j) value from morpheuswire_pipeline_jobs j where id=$1',[job.id])).rows,before);
    assert.equal((await db.query('select count(*)::int n from morpheuswire_av_audit_resumptions where run_id=$1',[audit.run_id])).rows[0].n,0);
  });
}

test('browser roles cannot dispatch or claim capabilities; service cannot directly rewrite dispatch facts',async()=>{
  for(const role of ['anon','authenticated']) {
    await db.exec('set role '+role);
    await assert.rejects(rpc('claim_morpheuswire_pipeline_job_with_capabilities',['bad',null,null,['operator_av_audit/v1']]),/permission denied/);
    await assert.rejects(rpc('morpheuswire_dispatch_av_audit',[owner,{},'{}','new-build']),/permission denied/);
    await assert.rejects(rpc('morpheuswire_resume_av_audit',[randomUUID(),owner,{},randomUUID(),'No permission']),/permission denied/);
    await db.exec('reset role');
  }
  await db.exec('set role service_role');
  await assert.rejects(db.exec("update morpheuswire_av_audit_dispatches set selection='{}'"),/permission denied/);
  await db.exec('reset role');
});
