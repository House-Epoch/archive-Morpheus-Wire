// Actual production migrations on PostgreSQL (PGlite), synthetic historical
// rows only. No provider calls, cloud bytes or real credit debit is claimed.
import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db;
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
      status text,run_id text,created_at timestamptz default now());
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),metadata jsonb,
      billing_item_id uuid,estimated_cost_usd numeric,rate_card_estimate_usd numeric);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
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
  await db.exec('set role service_role');
});
after(async()=>{await db.close();});

async function asset(project,role,provider=null) {
  const id=randomUUID(), mime=role==='frame'?'image/jpeg':role==='clip'?'video/mp4':'application/json';
  const key=project+'/ms/production/'+role+'/'+id+'/'+sha;
  const ref={artifact_id:id,sha256:sha,media_type:mime,durable_uri:'supabase://assets/'+key};
  await db.query(`insert into morpheuswire_project_assets values ($1,$2,'ms_artifact',$3,10,'assets',$4,$5,$6)`,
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
  return {wallet:(await db.query('select to_jsonb(t) as value from morpheuswire_media_item_charges t where id=$1',[row.wallet])).rows[0].value,
    credits:(await db.query('select * from morpheuswire_credit_transactions where reference_id=$1',[row.wallet])).rows,
    balance:(await db.query('select * from morpheuswire_wallets where user_id=$1',[owner])).rows[0],
    budget:(await db.query('select to_jsonb(t) as value from morpheuswire_production_budgets t where id=$1',[row.id])).rows[0].value,
    attempt:(await db.query('select to_jsonb(t) as value from morpheuswire_production_attempts t where id=$1',[row.attempt])).rows[0].value};
}
function withoutAttribution(row) {const value={...row};delete value.usage_job_id;delete value.updated_at;return value;}

for(const category of ['image','video']) test(category+' missing original usage is attributed once, then settles once without another debit',async()=>{
  const row=await historical({category}),before=await money(row);
  assert.equal(before.wallet.usage_job_id,null);assert.equal(before.attempt.usage_job_id,null);
  await assert.rejects(rpc('settle_media_request',settleArgs(row)),/usage_attribution_required/);
  const proof=await rpc('attribute_settled_media_usage',args(row));
  const attributed=await money(row);
  assert.equal(attributed.wallet.usage_job_id,row.usage);assert.equal(attributed.attempt.usage_job_id,row.usage);
  assert.deepEqual(proof.before_attempt,before.attempt);assert.deepEqual(proof.before_wallet,before.wallet);
  assert.deepEqual(withoutAttribution(attributed.wallet),withoutAttribution(before.wallet));
  assert.deepEqual(withoutAttribution(attributed.attempt),withoutAttribution(before.attempt));
  assert.deepEqual(attributed.budget,before.budget);assert.deepEqual(attributed.credits,before.credits);
  assert.deepEqual(attributed.balance,before.balance);
  assert.equal((await rpc('settle_media_request',settleArgs(row))).status,'complete');
  await rpc('settle_media_request',settleArgs(row));
  assert.deepEqual(await rpc('attribute_settled_media_usage',args(row)),proof);
  const after=await money(row);
  assert.deepEqual(after.credits,before.credits);assert.deepEqual(after.balance,before.balance);
  assert.equal(after.budget.held_micro_usd,0);assert.equal(after.budget.committed_micro_usd,15000);
  const usage=(await db.query('select * from morpheuswire_token_usage where id=$1',[row.attempt])).rows;
  assert.equal(usage.length,1);assert.equal(usage[0].usage_job_id,row.usage);assert.equal(usage[0].billing_item_id,row.wallet);
  assert.equal(usage[0].request_id,row.request);assert.equal(Number(usage[0].estimated_cost_usd),0.015);
  assert.equal((await db.query('select count(*)::integer as n from morpheuswire_media_usage_attributions where attempt_id=$1',[row.attempt])).rows[0].n,1);
});

for(const fault of ['owner','run','original_job','usage','provider','output','diagnostic','response','recovery_job','fence','version'])
  test('foreign '+fault+' cannot mutate original usage, wallet, budget or credit history',async()=>{
    const row=await historical(),before=await money(row),changed=args(row);
    const index={owner:1,run:0,original_job:3,usage:4,provider:6,output:7,diagnostic:8,response:9,recovery_job:10,fence:11,version:12}[fault];
    changed[index]=['output','diagnostic','response'].includes(fault)?{...changed[index],artifact_id:randomUUID()}:
      fault==='provider'?'other-provider-id':fault==='version'?3:fault==='owner'?other:randomUUID();
    await assert.rejects(rpc('attribute_settled_media_usage',changed),/production_/);
    assert.deepEqual(await money(row),before);
    assert.equal((await db.query('select count(*)::integer as n from morpheuswire_media_usage_attributions where attempt_id=$1',[row.attempt])).rows[0].n,0);
  });

for(const fault of ['usage_created_late','closed_usage_other_stage','wallet_already_attributed','attempt_already_attributed',
  'wallet_wrong_mode','wallet_wrong_budget','output_wrong_provider','recovery_wrong_run','missing_contract'])
  test('historical attribution refuses '+fault,async()=>{
    const row=await historical();
    if(fault==='usage_created_late') await db.query("update morpheuswire_usage_jobs set created_at=now()+interval '1 hour' where id=$1",[row.usage]);
    if(fault==='closed_usage_other_stage') await db.query("update morpheuswire_usage_jobs set run_id='video_generation' where id=$1",[row.usage]);
    if(fault==='wallet_already_attributed') await db.query('update morpheuswire_media_item_charges set usage_job_id=$2 where id=$1',[row.wallet,row.usage]);
    if(fault==='attempt_already_attributed') await db.query('update morpheuswire_production_attempts set usage_job_id=$2 where id=$1',[row.attempt,row.usage]);
    if(fault==='wallet_wrong_mode'||fault==='wallet_wrong_budget') await db.query('update morpheuswire_media_item_charges set metadata=metadata||$2::jsonb where id=$1',
      [row.wallet,fault==='wallet_wrong_mode'?{mode:'legacy'}:{budget_revision:'other'}]);
    if(fault==='output_wrong_provider') await db.query('update morpheuswire_project_assets set metadata=metadata||$2::jsonb where id=$1',[row.output.artifact_id,{source_request_id:'other'}]);
    if(fault==='recovery_wrong_run') await db.query('update morpheuswire_pipeline_jobs set payload=$2 where id=$1',[row.recovery,{ms_director:{run_id:randomUUID()}}]);
    if(fault==='missing_contract') {
      await db.exec('reset role');await db.query('delete from morpheuswire_media_contract_checks where attempt_id=$1',[row.attempt]);await db.exec('set role service_role');
    }
    const before=await money(row);
    await assert.rejects(rpc('attribute_settled_media_usage',args(row)),/production_/);
    assert.deepEqual(await money(row),before);
  });

test('new POST edge refuses null usage and permits only the exact original job usage',async()=>{
  const row=await historical({submitted:false});
  const begin=[row.id,owner,row.attempt,row.original,row.oldFence,1,sha];
  await assert.rejects(rpc('begin_media_request',begin),/usage_required_before_submission/);
  assert.equal((await money(row)).attempt.status,'reserved');
  await db.query('update morpheuswire_media_item_charges set usage_job_id=$2 where id=$1',[row.wallet,row.usage]);
  assert.equal((await rpc('begin_media_request',begin)).may_submit,true);
  assert.equal((await rpc('begin_media_request',begin)).may_submit,false);
  assert.equal((await money(row)).attempt.provider_request_id,null);
});

test('hosted default grants cannot expose journal mutation, browser RPC or old POST bypass',async()=>{
  const table='public.morpheuswire_media_usage_attributions';
  for(const permission of ['UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'])
    assert.equal((await db.query('select has_table_privilege($1,$2,$3) as allowed',['service_role',table,permission])).rows[0].allowed,false);
  for(const permission of ['SELECT','INSERT'])
    assert.equal((await db.query('select has_table_privilege($1,$2,$3) as allowed',['service_role',table,permission])).rows[0].allowed,true);
  const repair='public.morpheuswire_attribute_settled_media_usage(uuid,uuid,uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,uuid,bigint)';
  const original='public.morpheuswire_begin_media_request_before_usage_guard(uuid,uuid,uuid,uuid,uuid,bigint,text)';
  for(const role of ['anon','authenticated']) {
    assert.equal((await db.query('select has_function_privilege($1,$2,$3) as allowed',[role,repair,'EXECUTE'])).rows[0].allowed,false);
    assert.equal((await db.query('select has_table_privilege($1,$2,$3) as allowed',[role,table,'SELECT'])).rows[0].allowed,false);
  }
  assert.equal((await db.query('select has_function_privilege($1,$2,$3) as allowed',['service_role',original,'EXECUTE'])).rows[0].allowed,false);
  const row=await historical({submitted:false});
  await assert.rejects(rpc('begin_media_request_before_usage_guard',[row.id,owner,row.attempt,row.original,row.oldFence,1,sha]),/permission denied/);
});
