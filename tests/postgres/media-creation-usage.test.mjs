// Actual production migrations on PostgreSQL (PGlite), synthetic historical
// rows only. No provider calls, cloud bytes or real credit debit is claimed.
import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db, coreBefore, legacy;
const owner=randomUUID(), other=randomUUID(), sha='a'.repeat(64);
const revision={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',
  catalog_revision:'catalog-v1',board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:1000000,repair_hold_micro_usd:0,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:1,upper_frames:6};
async function rpc(name,args) {
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) as result`,args)).rows[0].result;
}
async function migration(file) {
  await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,job_key text,status text,payload jsonb);
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,team_id uuid,pipeline_job_id uuid,
      status text,run_id text,created_at timestamptz default now(),job_type text default 'pipeline_run',
      started_at timestamptz default now()-interval '2 hours',completed_at timestamptz default now()+interval '1 hour');
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),metadata jsonb,
      billing_item_id uuid,estimated_cost_usd numeric,rate_card_estimate_usd numeric);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb,created_at timestamptz default now());
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_media_execution_authorizations(id uuid primary key, actor_id uuid,project_id text,stage text,status text,authoring_revision text,metadata jsonb);
    create table morpheuswire_media_item_charges(id uuid primary key,authorization_id uuid,user_id uuid,project_id text,item_id text,
      input_hash text,provider text,model text,stage text,status text,lease_token uuid,max_cost_usd numeric,actual_cost_usd numeric,
      metadata jsonb,provider_request_id text,artifact_content_hash text,usage_job_id uuid,updated_at timestamptz default now());
    create table morpheuswire_credit_transactions(id uuid primary key,user_id uuid,reference_id uuid,credits integer,metadata jsonb);
    create table morpheuswire_wallets(user_id uuid primary key,balance_credits integer);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;
    -- Model the hosted default-ACL trap, rather than relying on clean defaults.
    alter default privileges in schema public grant all on tables to service_role;
    alter default privileges in schema public grant execute on functions to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query('insert into morpheuswire_wallets values ($1,999)',[owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql',
    '20260905151500_ms_attempt_diagnostics.sql','20260905160000_ms_clip_acceptance.sql',
    '20260905181000_ms_media_wallet_bindings.sql','20260905183000_ms_paid_recovery_claim.sql',
    '20260905190000_ms_media_contract_acceptance.sql','20260907040000_ms_media_usage_attribution.sql']) await migration(file);
  coreBefore=await coreDefinitions();
  await migration('20260907041000_ms_original_media_usage_lineage.sql');
  await db.exec('set role service_role');
  legacy=await historical();
  await db.exec('reset role');
  await db.exec('alter table morpheuswire_pipeline_jobs add column cancel_requested boolean default false');
  await migration('20260905184000_ms_owner_stop.sql');
  await migration('20260907042000_ms_media_creation_usage.sql');
  await db.exec('set role service_role');
});
after(async()=>{await db.close();});

async function coreDefinitions() {
  return (await db.query(`select proname,pg_get_function_identity_arguments(oid) args,pg_get_functiondef(oid) body,proacl
    from pg_proc where pronamespace='public'::regnamespace and proname in
    ('morpheuswire_begin_media_request','morpheuswire_begin_media_request_before_usage_guard',
     'morpheuswire_settle_media_request','morpheuswire_validate_paid_recovery_claim') order by proname,args`)).rows;
}

async function asset(project,role,provider=null) {
  const id=randomUUID(), mime=role==='frame'?'image/jpeg':role==='clip'?'video/mp4':'application/json';
  const key=project+'/ms/production/'+role+'/'+id+'/'+sha;
  const ref={artifact_id:id,sha256:sha,media_type:mime,durable_uri:'supabase://assets/'+key};
  await db.query(`insert into morpheuswire_project_assets(id,project_id,asset_kind,checksum_sha256,byte_size,storage_bucket,storage_object_path,content_type,metadata) values ($1,$2,'ms_artifact',$3,10,'assets',$4,$5,$6)`,
    [id,project,sha,key,mime,{role,namespace:'production',source_request_id:provider}]);
  return ref;
}
async function historical({category='image', submitted=true}={}) {
  const row={id:randomUUID(),attempt:randomUUID(),wallet:randomUUID(),token:randomUUID(),auth:randomUUID(),usage:randomUUID(),
    original:randomUUID(),recovery:randomUUID(),fence:randomUUID(),oldFence:randomUUID(),request:'provider-'+randomUUID()};
  row.project='attribution-'+row.id;row.category=category;
  row.generated=category==='video'?1000:0;
  row.stage=category==='image'?'frames':'clips';row.jobKey=category==='image'?'frame_generation':'video_generation';
  await db.query('insert into user_projects values ($1,$2)',[row.project,owner]);
  await db.query(`insert into morpheuswire_pipeline_jobs values ($1,$2,$3,$4,'running',$5),($6,$2,$3,$4,'queued',$5)`,
    [row.original,row.project,owner,row.jobKey,{ms_director:{run_id:row.id},ms_director_usage_job_id:row.usage},row.recovery]);
  // Existing, possibly closed original usage predates the paid attempt.
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id,created_at)
    values($1,$2,$3,$4,'failed',$5,now()-interval '1 hour')`,[row.usage,row.project,owner,row.original,row.jobKey]);
  await db.query(`insert into morpheuswire_project_execution_fences values ($1,'held',$2,1,$3,now()+interval '1 hour')`,
    [row.project,row.oldFence,row.original]);
  await rpc('create_production_budget',[row.id,row.project,owner,plan,revision]);
  const input=await asset(row.project,'manifest');
  const tariff={revision:'tariff-v1',provider:'replicate',model:'synthetic-media',operation:category,maximum_micro_usd:15000,
    meters:[{name:'output',maximum_quantity:1,micro_usd_per_unit:15000,units_per_price:1}]};
  await rpc('reserve_production_request',[row.id,owner,row.attempt,'target-1',category,false,sha,tariff,revision,15000,row.generated,'normal',input]);
  await db.query(`insert into morpheuswire_media_execution_authorizations values ($1,$2,$3,$4,'authorized','story-v1',$5)`,
    [row.auth,owner,row.project,row.stage,{mode:'ms.director',production_run_id:row.id,budget_revision:revision.budget_revision}]);
  await db.query(`insert into morpheuswire_media_item_charges(id,authorization_id,user_id,project_id,item_id,input_hash,
    provider,model,stage,status,lease_token,max_cost_usd,metadata) values($1,$2,$3,$4,'target-1',$5,
    'replicate','synthetic-media',$6,'reserved',$7,0.015,$8)`,
    [row.wallet,row.auth,owner,row.project,sha,row.stage,row.token,{mode:'ms.director',production_attempt_id:row.attempt,
      production_run_id:row.id,budget_revision:revision.budget_revision,authoring_revision:'story-v1'}]);
  await rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,row.token]);
  row.output=await asset(row.project,category==='image'?'frame':'clip',row.request);
  row.response=await asset(row.project,'observation');row.diagnostic=await asset(row.project,'observation');
  if(submitted) {
    // Reproduce the pre040000 null-attribution history through the unchanged
    // low-level request lifecycle, never the new guarded media POST entry.
    await rpc('begin_production_request',[row.id,owner,row.attempt,row.original,row.oldFence,1,sha]);
    await rpc('record_production_receipt',[row.id,owner,row.attempt,sha,row.request,
      {request_id:row.request,provider:'replicate',response_digest:sha}]);
    await rpc('record_production_response',[row.id,owner,row.attempt,sha,row.request,row.response]);
    await rpc('record_production_diagnostic',[row.id,owner,row.attempt,sha,row.diagnostic]);
    await rpc('record_media_contract',[row.id,owner,row.attempt,sha,row.output,row.diagnostic,[]]);
    await db.query(`update morpheuswire_media_item_charges set status='settled',actual_cost_usd=0.015,
      provider_request_id=$2,artifact_content_hash=$3,lease_token=null,metadata=metadata||$4::jsonb where id=$1`,
      [row.wallet,row.request,sha,{cloud_artifact:row.output,response_reference:row.response}]);
    await db.query('insert into morpheuswire_credit_transactions values ($1,$2,$3,-1,$4)',
      [randomUUID(),owner,row.wallet,{historical_settled_item:true,cost_usd:0.015}]);
    await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[row.original]);
    await db.query("update morpheuswire_pipeline_jobs set status='running' where id=$1",[row.recovery]);
    await db.query('update morpheuswire_project_execution_fences set lease_token=$2,fence_version=2,owner_job_id=$3 where project_id=$1',
      [row.project,row.fence,row.recovery]);
  }
  return row;
}
function args(row) {return [row.id,owner,row.attempt,row.original,row.usage,sha,row.request,
  row.output,row.diagnostic,row.response,row.recovery,row.fence,2];}
function settleArgs(row) {return [row.id,owner,row.attempt,15000,row.generated,row.output.artifact_id,
  {request_id:row.request,status:'succeeded',response_digest:sha,actual_micro_usd:15000,actual_generated_ms:row.generated},
  'observed_units_at_authorized_fee_inclusive_tariff',null];}
async function money(row) {
  return {wallet:(await db.query('select to_jsonb(t) as value from morpheuswire_media_item_charges t where id=$1',[row.wallet])).rows[0]?.value,
    credits:(await db.query('select * from morpheuswire_credit_transactions where reference_id=$1',[row.wallet])).rows,
    balance:(await db.query('select * from morpheuswire_wallets where user_id=$1',[owner])).rows[0],
    budget:(await db.query('select to_jsonb(t) as value from morpheuswire_production_budgets t where id=$1',[row.id])).rows[0]?.value,
    attempt:(await db.query('select to_jsonb(t) as value from morpheuswire_production_attempts t where id=$1',[row.attempt])).rows[0]?.value};
}
function withoutAttribution(row) {const value={...row};delete value.usage_job_id;delete value.updated_at;return value;}

async function fresh(category='image') {
  const row={id:randomUUID(),attempt:randomUUID(),wallet:randomUUID(),token:randomUUID(),auth:randomUUID(),usage:randomUUID(),
    original:randomUUID(),fence:randomUUID(),request:'provider-'+randomUUID(),category};
  row.project='creation-'+row.id;row.generated=category==='video'?1000:0;
  row.stage=category==='image'?'frames':'clips';row.jobKey=category==='image'?'frame_generation':'video_generation';
  await db.query('insert into user_projects values($1,$2)',[row.project,owner]);
  await db.query(`insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,payload) values($1,$2,$3,$4,'running',$5)`,
    [row.original,row.project,owner,row.jobKey,{ms_director:{run_id:row.id},ms_director_usage_job_id:row.usage}]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id,job_type,created_at,started_at,completed_at)
    values($1,$2,$3,$4,'running',$5,'pipeline_run',now()-interval '1 minute',now()-interval '1 minute',null)`,
    [row.usage,row.project,owner,row.original,row.jobKey]);
  await db.query(`insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 hour')`,
    [row.project,row.fence,row.original]);
  await rpc('create_production_budget',[row.id,row.project,owner,plan,revision]);
  row.input=await asset(row.project,'manifest');
  row.tariff={revision:'tariff-v1',provider:'replicate',model:'synthetic-media',operation:category,maximum_micro_usd:15000,
    meters:[{name:'output',maximum_quantity:1,micro_usd_per_unit:15000,units_per_price:1}]};
  row.reserve=[row.id,owner,row.attempt,'target-1',category,false,sha,row.tariff,revision,15000,row.generated,'normal',row.input,
    row.usage,row.original,row.fence,1];
  return row;
}
async function walletFor(row,usage=row.usage) {
  await db.query(`insert into morpheuswire_media_execution_authorizations values($1,$2,$3,$4,'authorized','story-v1',$5)`,
    [row.auth,owner,row.project,row.stage,{mode:'ms.director',production_run_id:row.id,budget_revision:revision.budget_revision}]);
  await db.query(`insert into morpheuswire_media_item_charges(id,authorization_id,user_id,project_id,item_id,input_hash,
    provider,model,stage,status,lease_token,max_cost_usd,metadata,usage_job_id) values($1,$2,$3,$4,'target-1',$5,
    'replicate','synthetic-media',$6,'reserved',$7,0.015,$8,$9)`,
    [row.wallet,row.auth,owner,row.project,sha,row.stage,row.token,{mode:'ms.director',production_attempt_id:row.attempt,
      production_run_id:row.id,budget_revision:revision.budget_revision,authoring_revision:'story-v1'},usage]);
  return rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,row.token]);
}
function beginArgs(row) {return [row.id,owner,row.attempt,row.original,row.fence,1,sha];}
async function creation(row) {
  return (await db.query('select to_jsonb(t) value from morpheuswire_media_creation_usages t where attempt_id=$1',[row.attempt])).rows[0]?.value;
}
async function switchUsage(row) {
  const next=randomUUID();
  await db.query("update morpheuswire_usage_jobs set status='interrupted',completed_at=clock_timestamp() where id=$1",[row.usage]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id,created_at,started_at,completed_at)
    values($1,$2,$3,$4,'running',$5,clock_timestamp(),clock_timestamp(),null)`,[next,row.project,owner,row.original,row.jobKey]);
  await db.query("update morpheuswire_pipeline_jobs set payload=payload||jsonb_build_object('ms_director_usage_job_id',$2::text) where id=$1",[row.original,next]);
  return next;
}

for(const category of ['image','video']) for(const interruption of ['reservation','wallet'])
  test(category+' binds usage at creation and survives same-job retry after '+interruption,async()=>{
    const row=await fresh(category),reserved=await rpc('reserve_media_request',row.reserve),proof=await creation(row);
    assert.equal(reserved.usage_job_id,row.usage);assert.equal(reserved.job_id,null);
    assert.equal(reserved.fence_token,null);assert.equal(reserved.fence_version,null);
    assert.equal(proof.usage_snapshot.id,row.usage);assert.equal(proof.original_fence_token,row.fence);
    if(interruption==='wallet') await walletFor(row);
    const next=await switchUsage(row),before=await money(row);
    await assert.rejects(rpc('reserve_media_request',row.reserve.map((v,i)=>i===13?next:v)),/creation_usage_conflict/);
    assert.deepEqual(await rpc('reserve_media_request',row.reserve),before.attempt);
    if(interruption==='reservation') await walletFor(row);
    const begun=await rpc('begin_media_request',beginArgs(row));assert.equal(begun.may_submit,true);
    assert.equal(begun.attempt.usage_job_id,row.usage);
    // A lost provider response cannot authorize another POST.
    assert.equal((await rpc('begin_media_request',beginArgs(row))).may_submit,false);
    assert.deepEqual(await creation(row),proof);
    assert.equal((await money(row)).wallet.usage_job_id,row.usage);
    assert.deepEqual((await money(row)).budget,before.budget);
  });

for(const change of ['owner','project','job','stage','type','finished','unstarted','future','payload','fence','stale','canceled'])
  test('creation rejects '+change+' without a budget hold, attempt, or journal',async()=>{
    const row=await fresh();
    if(change==='owner') row.reserve[1]=other;
    else if(change==='payload') await db.query("update morpheuswire_pipeline_jobs set payload=payload||jsonb_build_object('ms_director_usage_job_id',$2::text) where id=$1",[row.original,randomUUID()]);
    else if(change==='fence') row.reserve[15]=randomUUID();
    else if(change==='stale') await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 hour' where project_id=$1",[row.project]);
    else if(change==='canceled') await db.query("update morpheuswire_pipeline_jobs set status='cancel_requested' where id=$1",[row.original]);
    else {
      const changes={project:['project_id','foreign'],job:['pipeline_job_id',randomUUID()],stage:['run_id','production_prepare'],
        type:['job_type','provider_call'],finished:['status','succeeded'],unstarted:['started_at',null],future:['created_at','2099-01-01T00:00:00Z']};
      const [column,value]=changes[change];await db.query(`update morpheuswire_usage_jobs set ${column}=$2 where id=$1`,[row.usage,value]);
    }
    const before=await money(row);
    await assert.rejects(rpc('reserve_media_request',row.reserve),/production_/);
    assert.deepEqual(await money(row),before);assert.equal(await creation(row),undefined);
  });

test('generic reserve and direct media insert cannot bypass immutable creation authority',async()=>{
  const row=await fresh(),before=await money(row);
  await assert.rejects(rpc('reserve_production_request',row.reserve.slice(0,13)),/creation_usage_required/);
  await assert.rejects(rpc('reserve_production_attempt',row.reserve.slice(0,12)),/creation_usage_required/);
  await assert.rejects(db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,purpose,
    request_digest,tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,usage_job_id)
    values($1,$2,'target-1','image',false,'normal',$3,$4,$5,15000,0,$6)`,[row.attempt,row.id,sha,row.tariff,revision,row.usage]),/creation_usage_required/);
  assert.deepEqual(await money(row),before);
});

test('generic submission cannot bypass the wallet or active claim, and original usage cannot be rebound',async()=>{
  const row=await fresh();await rpc('reserve_media_request',row.reserve);
  await assert.rejects(rpc('begin_production_submission',beginArgs(row)),/creation_wallet_required/);
  await assert.rejects(db.query('update morpheuswire_production_attempts set usage_job_id=$2 where id=$1',[row.attempt,randomUUID()]),/creation_usage_immutable/);
  await walletFor(row);
  await assert.rejects(db.query('update morpheuswire_media_item_charges set usage_job_id=$2 where id=$1',[row.wallet,randomUUID()]),/original_usage_immutable/);
  await assert.rejects(db.query("update morpheuswire_media_item_charges set metadata=metadata-'production_attempt_id' where id=$1",[row.wallet]),/original_usage_immutable/);
  await db.query("update morpheuswire_pipeline_jobs set status='error' where id=$1",[row.original]);
  await assert.rejects(rpc('begin_production_submission',beginArgs(row)),/creation_claim_required/);
  assert.equal((await money(row)).attempt.status,'reserved');
});

test('wallet reservation cannot adopt the retry usage or change it after settlement',async()=>{
  const row=await fresh();await rpc('reserve_media_request',row.reserve);
  const next=await switchUsage(row);
  await assert.rejects(walletFor(row,next),/original_usage_immutable/);
  assert.equal((await money(row)).wallet,undefined);
  // Failed wallet INSERT leaves its separate test grant; no money moved.
  row.auth=randomUUID();
  await walletFor(row);
  await db.query("update morpheuswire_media_item_charges set status='settled',actual_cost_usd=0.015 where id=$1",[row.wallet]);
  await assert.rejects(db.query('update morpheuswire_media_item_charges set usage_job_id=$2 where id=$1',[row.wallet,next]),/original_usage_immutable/);
});

test('existing null-attribution history still uses041 without creating a birth journal',async()=>{
  const before=await money(legacy);
  assert.equal(await creation(legacy),undefined);
  const proof=await rpc('attribute_settled_media_usage',args(legacy));
  assert.equal(proof.usage_job_id,legacy.usage);assert.equal(await creation(legacy),undefined);
  assert.deepEqual((await money(legacy)).credits,before.credits);
  assert.deepEqual((await money(legacy)).budget,before.budget);
});

test('service can read creation provenance but no caller can insert or rewrite it directly',async()=>{
  for(const privilege of ['INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'])
    assert.equal((await db.query('select has_table_privilege($1,$2,$3) allowed',['service_role','morpheuswire_media_creation_usages',privilege])).rows[0].allowed,false);
  const fn='public.morpheuswire_reserve_media_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid,uuid,uuid,bigint)';
  for(const role of ['anon','authenticated']) {
    assert.equal((await db.query('select has_function_privilege($1,$2,$3) allowed',[role,fn,'EXECUTE'])).rows[0].allowed,false);
    assert.equal((await db.query('select has_table_privilege($1,$2,$3) allowed',[role,'morpheuswire_media_creation_usages','SELECT'])).rows[0].allowed,false);
  }
  for(const core of ['morpheuswire_begin_media_request_before_creation_usage','morpheuswire_begin_media_request_before_usage_guard'])
    assert.equal((await db.query('select has_function_privilege($1,$2,$3) allowed',['service_role','public.'+core+'(uuid,uuid,uuid,uuid,uuid,bigint,text)','EXECUTE'])).rows[0].allowed,false);
});

test('installed owner Stop cancels an unsubmitted creation while preserving original usage and exact no-POST proof',async()=>{
  const row=await fresh();await rpc('reserve_media_request',row.reserve);const proof=await creation(row);
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[row.original]);
  const stopped=await rpc('stop_unsubmitted_production',[row.id,owner,row.original,row.fence,1]);
  assert.deepEqual(stopped.canceled_attempt_ids,[row.attempt]);assert.equal(stopped.unresolved_attempts,0);
  const state=await money(row);
  assert.equal(state.attempt.usage_job_id,row.usage);assert.equal(state.attempt.job_id,null);
  assert.equal(state.attempt.fence_token,null);assert.equal(state.attempt.status,'canceled');
  assert.equal(state.attempt.stopped_before_submission.format,'ms.owner_stop_before_submission/v1');
  assert.equal(state.attempt.stopped_before_submission.fence_version,1);
  assert.equal(state.budget.held_micro_usd,0);assert.deepEqual(await creation(row),proof);
  await assert.rejects(rpc('begin_media_request',beginArgs(row)),/media_wallet_required/);
});

test('Stop and repeat begin after uncertain submission preserve original usage and every held unit',async()=>{
  const row=await fresh();await rpc('reserve_media_request',row.reserve);await walletFor(row);
  assert.equal((await rpc('begin_media_request',beginArgs(row))).may_submit,true);
  const before=await money(row);
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[row.original]);
  const stopped=await rpc('stop_unsubmitted_production',[row.id,owner,row.original,row.fence,1]);
  assert.deepEqual(stopped.canceled_attempt_ids,[]);assert.equal(stopped.unresolved_attempts,1);
  assert.equal((await rpc('begin_media_request',beginArgs(row))).may_submit,false);
  assert.deepEqual(await money(row),before);
});

test('fresh receipt settles against original creation usage after retry, exactly once, with no historical attribution',async()=>{
  const row=await fresh();await rpc('reserve_media_request',row.reserve);await walletFor(row);
  const proof=await creation(row);
  await switchUsage(row);
  await rpc('begin_media_request',beginArgs(row));
  await rpc('record_production_receipt',[row.id,owner,row.attempt,sha,row.request,{request_id:row.request,provider:'replicate',response_digest:sha}]);
  row.output=await asset(row.project,'frame',row.request);row.response=await asset(row.project,'observation');row.diagnostic=await asset(row.project,'observation');
  await rpc('record_production_response',[row.id,owner,row.attempt,sha,row.request,row.response]);
  await rpc('record_production_diagnostic',[row.id,owner,row.attempt,sha,row.diagnostic]);
  await rpc('record_media_contract',[row.id,owner,row.attempt,sha,row.output,row.diagnostic,[]]);
  // Synthetic already-settled invoice; this suite does not claim a real debit.
  await db.query(`update morpheuswire_media_item_charges set status='settled',actual_cost_usd=0.015,
    provider_request_id=$2,artifact_content_hash=$3,lease_token=null where id=$1`,[row.wallet,row.request,sha]);
  const wallet=(await money(row)).wallet;
  const result=await rpc('settle_media_request',settleArgs(row));
  assert.equal(result.status,'complete');assert.equal(result.usage_job_id,row.usage);
  const after=await money(row);
  assert.deepEqual(await rpc('settle_media_request',settleArgs(row)),result);
  assert.deepEqual(await money(row),after);assert.deepEqual(after.wallet,wallet);
  assert.equal(after.budget.held_micro_usd,0);assert.equal(after.budget.committed_micro_usd,15000);
  assert.deepEqual(await creation(row),proof);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_token_usage where id=$1 and usage_job_id=$2',[row.attempt,row.usage])).rows[0].n,1);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_media_usage_attributions where attempt_id=$1',[row.attempt])).rows[0].n,0);
});

test('late old worker cannot submit a newly bound attempt after fence replacement',async()=>{
  const row=await fresh();await rpc('reserve_media_request',row.reserve);await walletFor(row);
  await db.query('update morpheuswire_project_execution_fences set fence_version=2,lease_token=$2 where project_id=$1',[row.project,randomUUID()]);
  const before=await money(row);
  await assert.rejects(rpc('begin_media_request',beginArgs(row)),/stale_fence/);
  assert.deepEqual(await money(row),before);
});

test('ordinary agent reservation stays available but cannot be converted into unbound media',async()=>{
  const row=await fresh();
  const values=row.reserve.slice(0,12);values[4]='agent';values[10]=0;
  const result=await rpc('reserve_production_attempt',values);assert.equal(result.category,'agent');
  await assert.rejects(db.query("update morpheuswire_production_attempts set category='image' where id=$1",[row.attempt]),/creation_usage_required/);
});


