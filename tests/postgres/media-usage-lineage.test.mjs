// Actual production migrations on PostgreSQL (PGlite), synthetic historical
// rows only. No provider calls, cloud bytes or real credit debit is claimed.
import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db, coreBefore;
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
  return {wallet:(await db.query('select to_jsonb(t) as value from morpheuswire_media_item_charges t where id=$1',[row.wallet])).rows[0].value,
    credits:(await db.query('select * from morpheuswire_credit_transactions where reference_id=$1',[row.wallet])).rows,
    balance:(await db.query('select * from morpheuswire_wallets where user_id=$1',[owner])).rows[0],
    budget:(await db.query('select to_jsonb(t) as value from morpheuswire_production_budgets t where id=$1',[row.id])).rows[0].value,
    attempt:(await db.query('select to_jsonb(t) as value from morpheuswire_production_attempts t where id=$1',[row.attempt])).rows[0].value};
}
function withoutAttribution(row) {const value={...row};delete value.usage_job_id;delete value.updated_at;return value;}


async function retryHistory(category='image') {
  const row=await historical({category});
  row.previous=randomUUID();row.newUsage=randomUUID();
  await db.query("update morpheuswire_production_attempts set created_at='2026-09-06T09:46:16.948667Z' where id=$1",[row.attempt]);
  await db.query("update morpheuswire_project_assets set created_at='2026-09-06T09:47:55.446673Z' where id=$1",[row.response.artifact_id]);
  await db.query("update morpheuswire_usage_jobs set created_at='2026-09-06T09:42:24.753661Z',started_at='2026-09-06T09:42:24.690559Z',completed_at='2026-09-06T09:48:08.103078Z',status='succeeded' where id=$1",[row.usage]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id,created_at,started_at,completed_at)
    values($1,$2,$3,$4,'succeeded',$5,'2026-09-05T09:00:00Z','2026-09-05T09:00:00Z','2026-09-05T10:00:00Z'),
    ($6,$2,$3,$4,'succeeded',$5,'2026-09-06T10:37:37.388339Z','2026-09-06T10:37:37Z','2026-09-06T10:38:12.919832Z')`,
    [row.previous,row.project,owner,row.original,row.jobKey,row.newUsage]);
  // Exact real failure: same queue row, new payload usage, a fresh fence.
  await db.query("update morpheuswire_pipeline_jobs set status='running',payload=$2 where id=$1",
    [row.original,{ms_director:{run_id:row.id},ms_director_usage_job_id:row.newUsage}]);
  await db.query('update morpheuswire_project_execution_fences set owner_job_id=$2 where project_id=$1',[row.project,row.original]);
  row.recovery=row.original;
  return row;
}
const resolve=row=>rpc('resolve_original_media_usage',[row.id,owner,row.attempt]);
for(const category of ['image','video']) test(category+' selects the unique original lifetime after the same job payload is replaced',async()=>{
  const row=await retryHistory(category),before=await money(row);
  const usagesBefore=(await db.query('select to_jsonb(u) value from morpheuswire_usage_jobs u where pipeline_job_id=$1 order by id',[row.original])).rows;
  const resolved=await resolve(row);
  assert.equal(resolved.usage_job_id,row.usage);assert.equal(resolved.original_job_id,row.original);
  assert.deepEqual(await money(row),before);
  await assert.rejects(rpc('attribute_settled_media_usage',args(row).map((v,i)=>i===4?row.newUsage:v)),/usage_interval_conflict/);
  const proof=await rpc('attribute_settled_media_usage',args(row));
  assert.equal(proof.original_usage_snapshot.id,row.usage);
  assert.equal(proof.original_usage_snapshot.pipeline_job_id,row.original);
  assert.deepEqual(proof.before_attempt,before.attempt);assert.deepEqual(proof.before_wallet,before.wallet);
  assert.deepEqual((await money(row)).budget,before.budget);
  assert.equal((await rpc('settle_media_request',settleArgs(row))).status,'complete');
  await rpc('settle_media_request',settleArgs(row));
  assert.deepEqual(await rpc('attribute_settled_media_usage',args(row)),proof);
  const after=await money(row);
  assert.deepEqual(after.credits,before.credits);assert.deepEqual(after.balance,before.balance);
  assert.equal(after.budget.held_micro_usd,0);assert.equal(after.budget.committed_micro_usd,15000);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_token_usage where id=$1 and usage_job_id=$2',[row.attempt,row.usage])).rows[0].n,1);
  assert.deepEqual((await db.query('select to_jsonb(u) value from morpheuswire_usage_jobs u where pipeline_job_id=$1 order by id',[row.original])).rows,usagesBefore);
});

for(const change of ['overlap','same_start_overlap','wrong_owner','wrong_project','wrong_job','wrong_kind','wrong_stage',
  'created_after','started_after','ended_before','ended_before_response','missing_start','missing_end','queued','running_completed'])
  test('ambiguous or invalid usage lifetime '+change+' refuses without attribution or financial change',async()=>{
    const row=await retryHistory();
    if(change==='overlap'||change==='same_start_overlap') {
      await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id,job_type,created_at,started_at,completed_at)
        select $2,project_id,user_id,pipeline_job_id,status,run_id,job_type,created_at,
          started_at+($3::integer*interval '1 second'),completed_at from morpheuswire_usage_jobs where id=$1`,[row.usage,randomUUID(),change==='overlap'?1:0]);
    } else {
      const assignments={wrong_owner:['user_id',$=>other],wrong_project:['project_id',$=>'foreign'],wrong_job:['pipeline_job_id',$=>randomUUID()],
        wrong_kind:['job_type',$=>'provider_request'],wrong_stage:['run_id',$=>'production_prepare'],created_after:['created_at',$=>'2026-09-06T10:00:00Z'],
        started_after:['started_at',$=>'2026-09-06T10:00:00Z'],ended_before:['completed_at',$=>'2026-09-06T09:40:00Z'],
        ended_before_response:['completed_at',$=>'2026-09-06T09:47:00Z'],
        missing_start:['started_at',$=>null],missing_end:['completed_at',$=>null],queued:['status',$=>'queued'],running_completed:['status',$=>'running']};
      const [field,value]=assignments[change];await db.query(`update morpheuswire_usage_jobs set ${field}=$2 where id=$1`,[row.usage,value()]);
    }
    const before=await money(row);
    await assert.rejects(resolve(row),/interval_not_unique/);
    await assert.rejects(rpc('attribute_settled_media_usage',args(row)),/interval_not_unique/);
    assert.deepEqual(await money(row),before);
    assert.equal((await db.query('select count(*)::int n from morpheuswire_media_usage_attributions where attempt_id=$1',[row.attempt])).rows[0].n,0);
  });

test('an original running lifetime is eligible only when it has no completion and is unique',async()=>{
  const row=await retryHistory();
  await db.query("update morpheuswire_usage_jobs set status='running',completed_at=null where id=$1",[row.usage]);
  assert.equal((await resolve(row)).usage_job_id,row.usage);
  const proof=await rpc('attribute_settled_media_usage',args(row));assert.equal(proof.original_usage_snapshot.status,'running');
});

test('read resolver and attribution retain owner, exact provider, and fresh-fence refusal',async()=>{
  const row=await retryHistory(),before=await money(row);
  await assert.rejects(rpc('resolve_original_media_usage',[row.id,other,row.attempt]),/forbidden/);
  await assert.rejects(rpc('resolve_original_media_usage',[row.id,owner,randomUUID()]),/attempt_required/);
  for(const index of [6,11,12]) {
    const values=args(row);values[index]=index===6?'other-provider':index===11?randomUUID():99;
    await assert.rejects(rpc('attribute_settled_media_usage',values),/production_/);
  }
  assert.deepEqual(await money(row),before);
});

test('resolver cannot become browser execution or journal overwrite authority',async()=>{
  const fn='public.morpheuswire_resolve_original_media_usage(uuid,uuid,uuid)';
  for(const role of ['anon','authenticated'])
    assert.equal((await db.query('select has_function_privilege($1,$2,$3) allowed',[role,fn,'EXECUTE'])).rows[0].allowed,false);
  assert.equal((await db.query('select has_function_privilege($1,$2,$3) allowed',['service_role',fn,'EXECUTE'])).rows[0].allowed,true);
  for(const privilege of ['UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'])
    assert.equal((await db.query('select has_table_privilege($1,$2,$3) allowed',['service_role','morpheuswire_media_usage_attributions',privilege])).rows[0].allowed,false);
});

for(const running of [true,false]) test('a second execution overlapping only the reservation-to-response window refuses '+running,async()=>{
  const row=await retryHistory();
  if(running) await db.query("update morpheuswire_usage_jobs set status='running',completed_at=null where id=$1",[row.usage]);
  await db.query(`update morpheuswire_usage_jobs set created_at='2026-09-06T09:47:00Z',started_at='2026-09-06T09:47:00Z',
    completed_at='2026-09-06T09:48:00Z',status='succeeded' where id=$1`,[row.newUsage]);
  const before=await money(row);
  await assert.rejects(resolve(row),/interval_not_unique/);
  await assert.rejects(rpc('attribute_settled_media_usage',args(row)),/interval_not_unique/);
  assert.deepEqual(await money(row),before);
});

test('a second execution ending mid-window is ambiguous even when the chosen lifetime covers everything',async()=>{
  const row=await retryHistory();
  await db.query(`update morpheuswire_usage_jobs set created_at='2026-09-06T09:40:00Z',started_at='2026-09-06T09:40:00Z',
    completed_at='2026-09-06T09:47:00Z',status='succeeded' where id=$1`,[row.newUsage]);
  const before=await money(row);
  await assert.rejects(resolve(row),/interval_not_unique/);
  await assert.rejects(rpc('attribute_settled_media_usage',args(row)),/interval_not_unique/);
  assert.deepEqual(await money(row),before);
});

for(const change of ['project','hash','path','mime','role','namespace','empty','missing_time','before_reservation'])
  test('exact immutable response index '+change+' must match before choosing a usage lifetime',async()=>{
    const row=await retryHistory();
    const changes={project:["project_id=$2",'foreign'],hash:["checksum_sha256=$2",'b'.repeat(64)],
      path:["storage_object_path=$2",'foreign'],mime:["content_type=$2",'text/plain'],
      role:["metadata=jsonb_set(metadata,'{role}',to_jsonb($2::text))",'manifest'],
      namespace:["metadata=jsonb_set(metadata,'{namespace}',to_jsonb($2::text))",'foreign'],
      empty:["byte_size=$2",0],missing_time:["created_at=$2",null],before_reservation:["created_at=$2",'2026-09-06T09:40:00Z']};
    const [assignment,value]=changes[change];
    await db.query(`update morpheuswire_project_assets set ${assignment} where id=$1`,[row.response.artifact_id,value]);
    const before=await money(row);
    await assert.rejects(resolve(row),/response_required/);
    await assert.rejects(rpc('attribute_settled_media_usage',args(row)),/response_required/);
    assert.deepEqual(await money(row),before);
  });

test('a preexisting attribution with no additive snapshot remains exact and is never rewritten',async()=>{
  const row=await retryHistory(),before=await money(row);
  // Emulate a journal written by installed040000: its new nullable column has
  // never been populated. Existing provider and financial facts stay exact.
  await db.query(`insert into morpheuswire_media_usage_attributions(attempt_id,run_id,owner_user_id,original_job_id,usage_job_id,
    item_charge_id,request_digest,provider_request_id,output_reference,diagnostic_reference,response_reference,
    before_attempt,before_wallet,recovery_job_id,recovery_fence_version)
    values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$4,2)`,
    [row.attempt,row.id,owner,row.original,row.usage,row.wallet,sha,row.request,row.output,row.diagnostic,row.response,before.attempt,before.wallet]);
  await db.query('update morpheuswire_production_attempts set usage_job_id=$2 where id=$1',[row.attempt,row.usage]);
  await db.query('update morpheuswire_media_item_charges set usage_job_id=$2 where id=$1',[row.wallet,row.usage]);
  const attributed=await money(row);
  const proof=(await db.query('select to_jsonb(t) value from morpheuswire_media_usage_attributions t where attempt_id=$1',[row.attempt])).rows[0].value;
  assert.equal(proof.original_usage_snapshot,null);
  assert.deepEqual(await rpc('attribute_settled_media_usage',args(row)),proof);
  assert.deepEqual(await money(row),attributed);
  const wrong=args(row);wrong[4]=row.newUsage;
  await assert.rejects(rpc('attribute_settled_media_usage',wrong),/usage_interval_conflict/);
});

test('existing guarded/private begin, settlement and recovery claim definitions and grants remain unchanged',async()=>{
  assert.equal(coreBefore.length,4);
  assert.deepEqual(await coreDefinitions(),coreBefore);
});
