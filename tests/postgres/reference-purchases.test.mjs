// Actual forward SQL in isolated PGlite. Historical dependencies are fixtures;
// this is not the joined checkpoint-policy/production migration proof.
import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID, createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
let db;
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_usage_jobs(id uuid primary key,pipeline_job_id uuid,project_id text,user_id uuid,status text);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,status text,
      cancel_requested boolean,job_key text,expected_authoring_revision text,project_fence_token uuid,project_fence_version bigint,
      payload jsonb default '{"checkpoint_publication_contract":"v1"}');
    create table morpheuswire_checkpoint_publication_policy(gate text primary key,enabled boolean default false);
    insert into morpheuswire_checkpoint_publication_policy values('references',false);
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,
      fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_media_item_charges(id uuid primary key,stage text,project_id text,user_id uuid,
      usage_job_id uuid,input_hash text,item_id text,status text,lease_token uuid,pipeline_job_id text,metadata jsonb,
      provider text,model text,attempt_count int,provider_request_id text,actual_cost_usd numeric);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_api_call_logs(project_id text,provider text,api_name text,metadata jsonb);
    create table morpheuswire_token_usage(id uuid primary key,billing_item_id uuid,provider text,model text,metadata jsonb,cost numeric);
    create function morpheuswire_assert_checkpoint_media_authority(text,uuid,text,text,jsonb) returns void
      language plpgsql as $$ begin if $5->>'approved' is distinct from 'true' then raise exception 'authority_stale'; end if; end $$;
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  // Preserve the real predecessor row type. Do not invent a binding revision
  // column that can hide a PL/pgSQL runtime error in the joined schema.
  const predecessor=await readFile(new URL('../../supabase/migrations/20261004040209_bounded_checkpoint_approval_authority.sql',import.meta.url),'utf8');
  for(const table of ['morpheuswire_checkpoint_commands','morpheuswire_checkpoint_bindings','morpheuswire_checkpoint_publications']){
    const ddl=predecessor.match(new RegExp('create table public\\.'+table+' \\([\\s\\S]*?\\n\\);'));
    assert.ok(ddl,'canonical predecessor table '+table);
    await db.exec(ddl[0]);
  }
  await db.exec('grant select on morpheuswire_checkpoint_commands,morpheuswire_checkpoint_bindings,morpheuswire_checkpoint_publications to service_role');
  await db.exec(await readFile(new URL('../../supabase/migrations/20261004072000_reference_media_purchase_journal.sql',import.meta.url),'utf8'));
  await db.exec('set role service_role');
});
after(async()=>db.close());

async function fixture(){
  const project=randomUUID(),owner=randomUUID(),job=randomUUID(),fence=randomUUID(),charge=randomUUID(),usage=randomUUID(),lease=randomUUID();
  const hex=createHash('md5').update(charge+':primary').digest('hex');
  const id=[hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
  const paid='paid'+charge.replaceAll('-','');
  const data={project_id:project,owner_user_id:owner,billing_item_id:charge,usage_job_id:usage,lease_token:lease,
    source_revision:'revision-1',input_hash:'a'.repeat(64),fence_token:fence,fence_version:1,
    provider:'replicate',model:'google/nano-banana-2-lite',request_digest:'b'.repeat(64)};
  await db.query('insert into auth.users values($1)',[owner]);
  await db.query('insert into user_projects values($1,$2)',[project,owner]);
  await db.query("insert into morpheuswire_pipeline_jobs values($1,$2,$3,'running',false,'reference_build','revision-1',$4,1)",[job,project,owner,fence]);
  await db.query("insert into morpheuswire_usage_jobs values($1,$2,$3,$4,'running')",[usage,job,project,owner]);
  await db.query("insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 hour')",[project,fence,job]);
  await db.query(`insert into morpheuswire_media_item_charges values($1,'references',$2,$3,$4,$5,'reference:cast:hero',
    'reserved',$6,$7,$8,'replicate','google/nano-banana-2-lite',1,null,null)`,
    [charge,project,owner,usage,data.input_hash,lease,project+':reference_build',{authoring_revision:'revision-1',fence_token:fence,approved:true}]);
  async function asset(role,sha='b'.repeat(64)){
    const assetId=randomUUID(),key=project+'/ms/'+assetId;
    await db.query("insert into morpheuswire_project_assets values($1,$2,'ms_artifact',$3,10,'assets',$4,'application/json',$5)",
      [assetId,project,sha,key,{namespace:'reference-purchases',role}]);
    return {artifact_id:assetId,sha256:sha,media_type:'application/json',durable_uri:'supabase://assets/'+key};
  }
  data.request_reference=await asset('manifest');
  const invoke=(operation='prepare',overrides={})=>db.query('select morpheuswire_reference_purchase($1,$2,$3) result',
    [id,operation,{...data,...overrides}]).then(r=>r.rows[0].result);
  const transport={transport_job_id:job,transport_fence_token:fence,transport_fence_version:1};
  const begin=async()=>{await invoke();return invoke('begin');};
  const receipt=async(identity=paid)=>invoke('receipt',{...transport,provider_request_id:identity});
  const complete=async()=>{await begin();await receipt();return invoke('response',{...transport,provider_request_id:paid,
    response_reference:await asset('observation','c'.repeat(64)),response_status:'succeeded'});};
  return {project,owner,job,fence,charge,usage,lease,id,paid,data,invoke,transport,asset,begin,receipt,complete};
}

test('stable primary slot admits exactly one provider POST winner',async()=>{
  const f=await fixture(); await f.invoke();
  const winners=await Promise.all([f.invoke('begin'),f.invoke('begin')]);
  assert.equal(winners.filter(x=>x.may_submit).length,1);
  assert.equal((await f.invoke('read')).state,'submitting');
});
test('no arbitrary slot or replacement UUID',async()=>{
  const f=await fixture();
  await assert.rejects(db.query('select morpheuswire_reference_purchase($1,$2,$3)',[randomUUID(),'prepare',f.data]),/slot_identity_conflict/);
});
test('late original receipt and raw response survive Stop and fence expiry',async()=>{
  const f=await fixture();await f.begin();
  await db.query("update morpheuswire_pipeline_jobs set status='canceled',cancel_requested=true where id=$1",[f.job]);
  await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 hour' where project_id=$1",[f.project]);
  const paid=await f.receipt();assert.equal(paid.provider_request_id,f.paid);
  const response=await f.asset('observation','c'.repeat(64));
  assert.equal((await f.invoke('response',{...f.transport,provider_request_id:f.paid,response_reference:response,response_status:'succeeded'})).state,'response_received');
  assert.equal((await f.invoke('read')).response_reference.artifact_id,response.artifact_id);
});
test('lost receipt acknowledgement replay retains exact ID and rejects conflicting ID',async()=>{
  const f=await fixture();await f.begin();await f.receipt();
  assert.equal((await f.receipt()).provider_request_id,f.paid);
  await assert.rejects(f.receipt('paid2'),/receipt_conflict/);
  assert.equal((await f.invoke('begin')).may_submit,false);
});
test('unknown acknowledgement never regains submission permission',async()=>{
  const f=await fixture();await f.begin();
  assert.equal((await f.invoke('unknown',f.transport)).state,'reconciliation_required');
  assert.equal((await f.invoke('begin')).may_submit,false);
  assert.equal((await f.receipt()).state,'submitted');
});
test('same-call read survives source drift but prepare changed body/model/source conflicts',async()=>{
  const f=await fixture();await f.complete();
  await db.query("update morpheuswire_pipeline_jobs set expected_authoring_revision='revision-2' where id=$1",[f.job]);
  assert.equal((await f.invoke('read',{source_revision:'revision-2'})).provider_request_id,f.paid);
  for(const changed of [{source_revision:'revision-2'},{request_digest:'d'.repeat(64)},{model:'google/nano-banana-pro'},{input_hash:'e'.repeat(64)}])
    await assert.rejects(f.invoke('prepare',changed),/original_request_conflict/);
});
test('admission binds real References item, usage, job, owner, lease and current fence',async()=>{
  for(const overrides of [{owner_user_id:randomUUID()},{lease_token:randomUUID()},{usage_job_id:randomUUID()},
    {fence_token:randomUUID()},{source_revision:'drift'},{input_hash:'d'.repeat(64)},{model:'google/nano-banana-pro'}]){
    const f=await fixture();await assert.rejects(f.invoke('prepare',overrides),/reference_purchase_/);
  }
});
test('wrong original transport cannot save late facts',async()=>{
  const f=await fixture();await f.begin();
  await assert.rejects(f.invoke('receipt',{...f.transport,transport_job_id:randomUUID(),provider_request_id:'paid1'}),/original_transport_required/);
});
test('legacy ambiguous attempt and retired/re-reserved charge cannot become a new journal',async()=>{
  const f=await fixture();
  await db.query("insert into morpheuswire_api_call_logs values($1,'replicate','predictions.intent',$2)",[f.project,{billing_item_id:f.charge}]);
  await assert.rejects(f.invoke(),/legacy_outcome_requires_reconciliation/);
  const g=await fixture();await db.query('update morpheuswire_media_item_charges set attempt_count=2 where id=$1',[g.charge]);
  await assert.rejects(g.invoke(),/legacy_outcome_requires_reconciliation/);
});
test('only exact immutable request/response artifacts are accepted',async()=>{
  const f=await fixture();await assert.rejects(f.invoke('prepare',{request_reference:await f.asset('observation')}),/request_artifact_required/);
  await f.begin();await f.receipt();
  await assert.rejects(f.invoke('response',{...f.transport,provider_request_id:f.paid,response_reference:await f.asset('manifest'),response_status:'succeeded'}),/response_artifact_required/);
});
test('References observed-cost insert dedupes recovery and rejects invented identity',async()=>{
  const f=await fixture();await f.complete();
  const cost=(prediction=f.paid,amount=.039)=>db.query('insert into morpheuswire_token_usage values($1,$2,$3,$4,$5,$6)',
    [randomUUID(),f.charge,'replicate',f.data.model,{reference_purchase_id:f.id,prediction_id:prediction},amount]);
  await cost();await assert.rejects(cost(),/duplicate key/);await assert.rejects(cost(f.paid,.15),/duplicate key/);
  await assert.rejects(cost('invented'),/cost_identity_required/);
  await assert.rejects(db.query("update morpheuswire_token_usage set cost=.15 where billing_item_id=$1",[f.charge]),/observed_cost_conflict/);
  await assert.rejects(db.query("update morpheuswire_token_usage set metadata='{}' where billing_item_id=$1",[f.charge]),/observed_cost_conflict/);
  assert.equal((await db.query('select count(*)::int n from morpheuswire_token_usage where billing_item_id=$1',[f.charge])).rows[0].n,1);
});
test('anon/authenticated cannot invoke or mutate the journal; service role has no direct write',async()=>{
  const f=await fixture();
  for(const role of ['anon','authenticated']){
    await db.exec('set role '+role);
    await assert.rejects(f.invoke(),/permission denied/);
    await assert.rejects(db.query('select * from morpheuswire_reference_purchases'),/permission denied/);
    await db.exec('set role service_role');
  }
  await f.invoke();
  await assert.rejects(db.query("update morpheuswire_reference_purchases set state='prepared' where id=$1",[f.id]),/permission denied/);
});

test('settled recovery RPC rejects malformed/duplicate identities and preserves closed policy',async()=>{
  const f=await fixture();
  const claim={job_id:f.job,project_id:f.project,owner_id:f.owner,fence_token:f.fence,
    fence_version:'1',input_revision:f.data.source_revision};
  const recovery=(ids=[f.charge],usage=f.usage)=>db.query(
    'select morpheuswire_validate_reference_recovery_claim($1,$2,$3::uuid[])',[claim,usage,ids]);
  await assert.rejects(recovery([]),/identity_required/);
  await assert.rejects(recovery([f.charge,f.charge]),/identity_required/);
  await assert.rejects(recovery(),/policy_closed/);
  for(const role of ['anon','authenticated']){
    await db.exec('set role '+role);
    await assert.rejects(recovery(),/permission denied/);
    await db.exec('set role service_role');
  }
  assert.equal((await db.query("select enabled from morpheuswire_checkpoint_publication_policy where gate='references'")).rows[0].enabled,false);
});
