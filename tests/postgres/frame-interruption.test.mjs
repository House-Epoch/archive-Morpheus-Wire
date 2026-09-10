// Actual production SQL, synthetic input/index/provider facts. No live cloud or
// independent-session lock contention is claimed by this single-engine suite.
// Promise.all exercises duplicate service RPC callers, not browser debouncing.
import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db;
const owner=randomUUID(),sha='a'.repeat(64);
const stamp={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',catalog_revision:'catalog-v1',
  board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:1000000,repair_hold_micro_usd:0,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:1,upper_frames:3};
async function source(file) {return readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8');}
async function rpc(name,args,prefix='morpheuswire_') {
  return (await db.query(`select public.${prefix}${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon;create role authenticated;create role service_role bypassrls;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,job_key text,status text,payload jsonb);
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,team_id uuid,pipeline_job_id uuid,
      status text,run_id text,created_at timestamptz default now(),job_type text default 'pipeline_run',
      started_at timestamptz default now(),completed_at timestamptz);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,cached_input_tokens integer,
      reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),metadata jsonb,
      estimated_cost_usd numeric,rate_card_estimate_usd numeric);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,
      created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,
      fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_credit_wallets(user_id uuid primary key,balance_credits numeric,lifetime_spent numeric,updated_at timestamptz);
    create table morpheuswire_credit_transactions(id uuid primary key default gen_random_uuid(),user_id uuid,kind text,credits numeric,
      balance_after numeric,reference_id text,reference_kind text,tier_id text,api_markup_rate numeric,description text,metadata jsonb);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values($1)',[owner]);
  await db.query('insert into morpheuswire_credit_wallets values($1,1000,0,now())',[owner]);
  const economics=await source('20260811120000_post_paid_economics.sql');
  const offset=economics.indexOf('create or replace function public.morpheuswire_overdraft_floor()');
  await db.exec(economics.slice(offset,economics.indexOf('$$;',offset)+3));
  for(const file of ['20260821232535_per_item_media_billing.sql','20260905120000_ms_production_budget.sql',
    '20260905140000_ms_frame_acceptance.sql','20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql',
    '20260905151500_ms_attempt_diagnostics.sql','20260905160000_ms_clip_acceptance.sql','20260905181000_ms_media_wallet_bindings.sql',
    '20260905183000_ms_paid_recovery_claim.sql','20260905190000_ms_media_contract_acceptance.sql',
    '20260905200000_ms_reasoning_request_families.sql','20260907040000_ms_media_usage_attribution.sql',
    '20260907041000_ms_original_media_usage_lineage.sql','20260907042000_ms_media_creation_usage.sql']) await db.exec(await source(file));
  await db.exec('set role service_role');
});
after(async()=>{if(db) await db.close();});

async function asset(row,role) {
  const id=randomUUID(),mime=role==='frame'?'image/jpeg':'application/json';
  const key=row.project+'/ms/production/'+role+'/'+id+'/'+sha;
  await db.query(`insert into morpheuswire_project_assets values($1,$2,'ms_artifact',$3,10,'assets',$4,$5,$6)`,
    [id,row.project,sha,key,mime,{role,namespace:'production'}]);
  return {artifact_id:id,sha256:sha,media_type:mime,durable_uri:'supabase://assets/'+key};
}
async function fixture() {
  const row={id:randomUUID(),job:randomUUID(),fence:randomUUID(),version:1,usage:randomUUID(),attempt:randomUUID(),auth:randomUUID()};
  row.project='interruption-'+row.id;
  await db.query('insert into user_projects values($1,$2)',[row.project,owner]);
  await db.query(`insert into morpheuswire_pipeline_jobs values($1,$2,$3,'frame_generation','running',$4)`,
    [row.job,row.project,owner,{ms_director:{run_id:row.id},ms_director_usage_job_id:row.usage}]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id)
    values($1,$2,$3,$4,'running','frame_generation')`,[row.usage,row.project,owner,row.job]);
  await db.query(`insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 hour')`,
    [row.project,row.fence,row.job]);
  await rpc('create_production_budget',[row.id,row.project,owner,plan,stamp]);
  const coverage=await asset(row,'intent');
  await rpc('register_frame_lane',[row.id,owner,stamp,coverage,[1,2].map(n=>({frame_id:'frame-'+n,scene_id:'scene-1',intent_sha256:sha})),
    'human_every_frame',row.job,row.fence,row.version]);
  row.input=await asset(row,'manifest');
  row.tariff={revision:'tariff-v1',provider:'replicate',model:'synthetic-image',operation:'image',maximum_micro_usd:15000,
    meters:[{name:'output_images',maximum_quantity:1,micro_usd_per_unit:15000,units_per_price:1}]};
  await rpc('reserve_media_request',[row.id,owner,row.attempt,'frame-1','image',false,sha,row.tariff,stamp,15000,0,'normal',
    row.input,row.usage,row.job,row.fence,row.version]);
  const created=await recover(row);
  assert.equal(created.attempt.usage_job_id,row.usage);
  assert.equal(created.attempt.job_id,null);
  assert.equal(created.attempt.fence_token,null);
  row.creation=(await db.query('select * from morpheuswire_media_creation_usages where attempt_id=$1',[row.attempt])).rows[0];
  await db.query(`insert into morpheuswire_media_execution_authorizations(id,project_id,stage,actor_id,authoring_revision,idempotency_key,metadata)
    values($1,$2,'frames',$3,'story-v1',$4,$5)`,[row.auth,row.project,owner,row.id,
    {mode:'ms.director',production_run_id:row.id,budget_revision:stamp.budget_revision}]);
  row.reserve=[row.auth,owner,row.project+':frame_generation','frames','frame-1',sha,'replicate','synthetic-image',0.015,1,'synthetic',0,row.usage,
    {mode:'ms.director',production_run_id:row.id,production_attempt_id:row.attempt,budget_revision:stamp.budget_revision,authoring_revision:'story-v1'}];
  const wallet=await rpc('economy_reserve_media_item',row.reserve,'');
  assert.equal(wallet.transitioned,true);
  row.wallet=wallet.item_charge_id;row.token=wallet.lease_token;
  await rpc('bind_production_media_wallet',[row.id,owner,row.attempt,row.wallet,row.token]);
  return row;
}
function begin(row) {return rpc('begin_media_request',[row.id,owner,row.attempt,row.job,row.fence,row.version,sha]);}
async function recover(row,attempt=row.attempt) {return rpc('recover_production_attempt',[row.id,owner,attempt]);}
async function rotate(row) {
  row.fence=randomUUID();row.version++;
  await db.query('update morpheuswire_project_execution_fences set lease_token=$2,fence_version=$3 where project_id=$1',
    [row.project,row.fence,row.version]);
}
async function agent(row,target,{deferSettlement=false}={}) {
  const attempt=randomUUID(),input=await asset(row,'manifest'),output=await asset(row,'observation'),request=randomUUID();
  const tariff={revision:'tariff-v1',provider:'xai',model:'synthetic',operation:'responses',maximum_micro_usd:5,
    meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:5,units_per_price:1}]};
  await rpc('reserve_director_request',[row.id,owner,attempt,target,'agent',false,sha,tariff,stamp,5,0,'normal',input,row.activeUsage||row.usage]);
  await rpc('begin_director_request',[row.id,owner,attempt,row.job,row.fence,row.version,sha]);
  await rpc('record_production_receipt',[row.id,owner,attempt,sha,request,{request_id:request,provider:'xai',response_digest:sha}]);
  await rpc('record_production_response',[row.id,owner,attempt,sha,request,output]);
  const args=[row.id,owner,attempt,1,0,'delivered',output.artifact_id,
    {request_id:request,status:'succeeded',response_digest:sha,actual_micro_usd:1,actual_generated_ms:0},
    {cost_in_usd_ticks:10000,input_tokens:10,output_tokens:10}];
  // Lost settlement responses are replayed from the same identities.
  if(!deferSettlement) {
    await rpc('settle_director_request',args);await rpc('settle_director_request',args);
  }
  return {attempt,output,settlement:args};
}

test('lost submission identity retains the exact hold and every duplicate Resume refuses a second POST permission',async()=>{
  const row=await fixture();
  assert.equal((await begin(row)).may_submit,true);
  // The provider may have purchased a result, but no ID reached durable state.
  await rotate(row);
  const duplicate=await Promise.all(Array.from({length:8},()=>begin(row)));
  assert.equal(duplicate.filter(v=>v.may_submit).length,0);
  assert.equal((await recover(row)).action,'operator_reconciliation');
  assert.equal((await recover(row)).attempt.provider_request_id,null);
  const wallet=(await db.query('select * from morpheuswire_media_item_charges where id=$1',[row.wallet])).rows[0];
  assert.equal(wallet.status,'reserved');assert.equal(wallet.actual_cost_usd,null);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_credit_transactions where reference_id=$1',[row.wallet])).rows[0].n,1);
  assert.equal((await db.query('select held_micro_usd from morpheuswire_production_budgets where id=$1',[row.id])).rows[0].held_micro_usd,15000);
});

test('empty-worker RPC replay yields one wallet debit, one budget settlement, one accepted frame and the next ordered slot',async()=>{
  const row=await fixture(),old={...row};
  await rotate(row);
  await assert.rejects(begin(old),/stale_fence/);
  const director=await agent(row,'frame-1:director');
  const simultaneous=await Promise.all(Array.from({length:8},()=>begin(row)));
  assert.equal(simultaneous.filter(v=>v.may_submit).length,1);
  row.request='synthetic-provider-'+randomUUID();
  const receipt=[row.id,owner,row.attempt,sha,row.request,{request_id:row.request,provider:'replicate',response_digest:sha}];
  await rpc('record_production_receipt',receipt);await rpc('record_production_receipt',receipt);
  assert.equal((await recover(row)).attempt.provider_request_id,row.request);
  assert.equal((await begin(row)).may_submit,false);
  const output=await asset(row,'frame'),response=await asset(row,'observation'),diagnostic=await asset(row,'observation');
  await rpc('record_production_response',[row.id,owner,row.attempt,sha,row.request,response]);
  await rpc('record_production_diagnostic',[row.id,owner,row.attempt,sha,diagnostic]);
  await rpc('record_media_contract',[row.id,owner,row.attempt,sha,output,diagnostic,[]]);
  const settlement=[row.id,owner,row.attempt,15000,0,output.artifact_id,
    {request_id:row.request,status:'succeeded',response_digest:sha,actual_micro_usd:15000,actual_generated_ms:0},
    'observed_units_at_authorized_fee_inclusive_tariff',null];
  await assert.rejects(rpc('settle_media_request',settlement),/wallet_unsettled/);
  const walletArgs=[row.wallet,row.token,0.015,1,row.request,sha,{cloud_artifact:output,response_reference:response}];
  assert.equal((await rpc('economy_settle_media_item',walletArgs,'')).transitioned,true);
  // Pod death after wallet settlement: actual debit and response survive.
  await rotate(row);
  // A real Resume can reuse the queue ID with a new usage payload. The bought
  // image must settle under its creation-time usage, even when that job closed.
  row.activeUsage=randomUUID();
  await db.query("update morpheuswire_usage_jobs set status='failed',completed_at=now() where id=$1",[row.usage]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id)
    values($1,$2,$3,$4,'running','frame_generation')`,[row.activeUsage,row.project,owner,row.job]);
  await db.query("update morpheuswire_pipeline_jobs set payload=jsonb_set(payload,'{ms_director_usage_job_id}',to_jsonb($2::text)) where id=$1",
    [row.job,row.activeUsage]);
  assert.equal((await rpc('economy_settle_media_item',walletArgs,'')).reason,'already_settled');
  const settled=await Promise.all(Array.from({length:5},()=>rpc('settle_media_request',settlement)));
  assert.ok(settled.every(v=>v.status==='complete'));
  assert.equal((await rpc('economy_reserve_media_item',row.reserve,'')).reason,'already_settled');
  const observer=await agent(row,'frame-1:observer',{deferSettlement:true});
  await rotate(row);
  assert.equal((await recover(row,observer.attempt)).attempt.status,'submitted');
  const record={format:'morpheus.frame_acceptance/v1',intent_sha256:sha,operation:'generate',input:row.input,
    direction:director.output,observation:observer.output,artifact:output,director_attempt_id:director.attempt,
    image_attempt_id:row.attempt,observer_attempt_id:observer.attempt,
    review:{mode:'human',reason:'Synthetic explicit owner review',reviewer_user_id:owner}};
  const take=randomUUID(),args=[row.id,owner,take,'frame-1',stamp,'board-after-frame-1',null,record,row.job,row.fence,row.version];
  await assert.rejects(rpc('commit_frame_acceptance',args),/attempt_unsettled: observer/);
  assert.equal((await rpc('production_board_snapshot',[row.id,owner])).next_frame_id,'frame-1');
  await rpc('settle_director_request',observer.settlement);await rpc('settle_director_request',observer.settlement);
  assert.equal((await recover(row,observer.attempt)).attempt.artifact_id,observer.output.artifact_id);
  const committed=await Promise.all(Array.from({length:5},()=>rpc('commit_frame_acceptance',args)));
  assert.equal(committed.filter(v=>!v.replayed).length,1);
  await rotate(row);args[9]=row.fence;args[10]=row.version;
  assert.equal((await rpc('commit_frame_acceptance',args)).replayed,true);
  const snapshot=await rpc('production_board_snapshot',[row.id,owner]);
  assert.equal(snapshot.next_frame_id,'frame-2');
  assert.equal(snapshot.slots[0].accepted_take_id,take);assert.equal(snapshot.slots[1].accepted_take_id,null);
  assert.equal(snapshot.revision_stamp.board_revision,'board-after-frame-1');
  const accepted=(await db.query('select record from morpheuswire_production_frame_acceptances where id=$1',[take])).rows[0].record;
  assert.deepEqual(accepted.artifact,output);assert.deepEqual(accepted.observation,observer.output);
  const ledger=(await db.query('select * from morpheuswire_credit_transactions where reference_id=$1',[row.wallet])).rows;
  assert.equal(ledger.length,1);assert.equal(Number(ledger[0].credits),-1);
  const usage=(await db.query('select * from morpheuswire_token_usage where usage_job_id in ($1,$2)',[row.usage,row.activeUsage])).rows;
  assert.equal(usage.length,3);assert.equal(usage.filter(v=>v.billing_item_id===row.wallet).length,1);
  assert.equal(usage.find(v=>v.id===row.attempt).usage_job_id,row.usage);
  assert.equal(usage.find(v=>v.id===observer.attempt).usage_job_id,row.activeUsage);
  const budget=(await db.query('select * from morpheuswire_production_budgets where id=$1',[row.id])).rows[0];
  assert.equal(budget.held_micro_usd,0);assert.equal(budget.committed_micro_usd,15002);
  assert.deepEqual((await db.query('select * from morpheuswire_media_creation_usages where attempt_id=$1',[row.attempt])).rows[0],row.creation);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_production_frame_acceptances where run_id=$1',[row.id])).rows[0].n,1);
});
