// Actual append migration against synthetic settled rows. No cloud financial
// mutation or independent-session contention is claimed by this SQL test.
import {before,after,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db;
const owner=randomUUID(),other=randomUUID(),sha='a'.repeat(64);
const tables=['morpheuswire_production_budgets','morpheuswire_production_attempts',
  'morpheuswire_media_item_charges','morpheuswire_token_usage'];
async function rpc(name,args){
  if(name==='append_provider_cost_adjustment') args=[args[0],args[1],JSON.stringify(args[2])];
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) as result`,args)).rows[0].result;
}
async function asset(role,content){
  const checksum=content?createHash('sha256').update(content).digest('hex'):sha;
  const id=randomUUID(),key=`test-project/ms/production/${role}/${id}/${checksum}`;
  await db.query(`insert into morpheuswire_project_assets values($1,'test-project','ms_artifact',$2,10,'assets',$3,'application/json',$4)`,
    [id,checksum,key,{namespace:'production',role}]);
  return {artifact_id:id,sha256:checksum,media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon;create role authenticated;create role service_role;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_media_item_charges(id uuid primary key,user_id uuid,project_id text,item_id text,
      input_hash text,provider text,model text,stage text,status text,actual_cost_usd numeric,settled_credits numeric,
      provider_request_id text,usage_job_id uuid);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,billing_item_id uuid,project_id text,user_id uuid,
      request_id text,estimated_cost_usd numeric,provider_cost_ticks bigint,provider_reported_cost_usd numeric,metadata jsonb);
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,
      fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  await db.query("insert into user_projects values('test-project',$1)",[owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905150000_ms_attempt_manifests.sql',
    '20260905151500_ms_attempt_diagnostics.sql'])
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
  await db.exec('alter table morpheuswire_production_attempts add column media_wallet jsonb;');
  await db.exec(await readFile(new URL('../../supabase/migrations/20260906210000_ms_provider_cost_adjustments.sql',import.meta.url),'utf8'));
  await db.exec('set role service_role');
});
after(async()=>{await db.close();});

async function fixture(){
  const run=randomUUID(),attempt=randomUUID(),wallet=randomUUID(),usage=randomUUID(),prediction='prediction-'+randomUUID();
  const request=await asset('manifest'),response=await asset('observation'),proof=await asset('manifest');
  const tariff={provider:'replicate',model:'bytedance/seedance-2.5',fees_and_taxes_included:true,
    fixed_micro_usd:0,surcharge_basis_points:0,additional_max_micro_usd:null,
    meters:[{name:'generated_ms',micro_usd_per_unit:102800,units_per_price:1000},
      {name:'input_images',micro_usd_per_unit:0,units_per_price:1}]};
  await db.query(`insert into morpheuswire_production_budgets(id,project_id,owner_user_id,plan,revision_stamp,
    committed_micro_usd,held_micro_usd,normal_committed_micro_usd,state,counters)
    values($1,'test-project',$2,'{}','{}',417780,123,417780,'billing_discrepancy','{"generated_video_ms_cap":4064}')`,[run,owner]);
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
    revision_stamp,maximum_micro_usd,generated_ms,status,provider_request_id,actual_micro_usd,actual_generated_ms,outcome,
    response_manifest,input_manifest,media_wallet,diagnostic_manifests)
    values($1,$2,'canary-1','video',false,$3,$4,'{}',411200,4000,'complete',$5,417780,4064,'delivered',$6,$7,$8,$9)`,
    [attempt,run,sha,tariff,prediction,response,request,{item_charge_id:wallet},[{reason:'duration discrepancy retained'}]]);
  await db.query(`insert into morpheuswire_media_item_charges values($1,$2,'test-project','canary-1',$3,'replicate',
    'bytedance/seedance-2.5','clips','settled',0.417780,12,$4,$5)`,[wallet,owner,sha,prediction,usage]);
  await db.query(`insert into morpheuswire_token_usage values($1,$2,$3,'test-project',$4,$5,0.417780,null,null,$6)`,
    [attempt,usage,wallet,owner,prediction,{cost_basis:'observed_units_at_authorized_fee_inclusive_tariff'}]);
  const rows=[];
  for(let i=0;i<tables.length;i++) rows.push((await db.query(`select to_jsonb(t) as row from ${tables[i]} t where id=$1`,
    [[run,attempt,wallet,attempt][i]])).rows[0].row);
  const proposal={format:'ms.provider_cost_adjustment/v1',adjustment_id:randomUUID(),run_id:run,attempt_id:attempt,
    owner_user_id:owner,project_id:'test-project',provider_request_id:prediction,
    response_reference:response,request_reference:request,billing_proof_reference:proof,
    billing_config_sha256:'b'.repeat(64),billing_metric:'video_output_duration_seconds',provider_quantity:'4',unit_micro_usd:102800,
    original_micro_usd:417780,corrected_micro_usd:411200,adjustment_micro_usd:-6580,settled_credits:12,wallet_credit_adjustment:0,
    basis:'provider_metric_at_original_authorized_fee_inclusive_tariff',preserve_media_discrepancy:true,
    original:{attempt:rows[1],wallet:rows[2],usage:rows[3]}};
  const proposalRef=await asset('manifest',JSON.stringify(proposal));
  return {run,attempt,wallet,proposal,proposalRef,rows,args:[owner,proposalRef,proposal]};
}

test('append once and project effective cost without rewriting paid history or discrepancy',async()=>{
  const row=await fixture();
  assert.equal((await rpc('append_provider_cost_adjustment',row.args)).appended,true);
  assert.equal((await rpc('append_provider_cost_adjustment',row.args)).appended,false);
  for(let i=0;i<tables.length;i++) assert.deepEqual((await db.query(`select to_jsonb(t) as row from ${tables[i]} t where id=$1`,
    [[row.run,row.attempt,row.wallet,row.attempt][i]])).rows[0].row,row.rows[i]);
  const total=await rpc('provider_cost_totals',[row.run,owner]);
  assert.equal(total.original_committed_micro_usd,417780);assert.equal(total.effective_committed_micro_usd,411200);
  assert.equal(total.adjustment_micro_usd,-6580);assert.equal(total.held_micro_usd,123);
  assert.equal(total.state,'billing_discrepancy');assert.equal(total.wallet_credit_adjustment,0);
  assert.equal(total.spending_authority_changed,false);
});

test('different owner, project or proof identity cannot append',async()=>{
  const row=await fixture();
  const otherProposal={...row.proposal,owner_user_id:other};
  await assert.rejects(rpc('append_provider_cost_adjustment',[other,await asset('manifest',JSON.stringify(otherProposal)),otherProposal]),/forbidden/);
  const otherProject={...row.proposal,project_id:'other-project'};
  await assert.rejects(rpc('append_provider_cost_adjustment',[owner,await asset('manifest',JSON.stringify(otherProject)),otherProject]),/forbidden/);
  await assert.rejects(rpc('append_provider_cost_adjustment',[owner,{...row.proposalRef,sha256:'c'.repeat(64)},row.proposal]),/reviewed_bytes_conflict/);
  await assert.rejects(rpc('provider_cost_totals',[row.run,other]),/forbidden/);
});

test('changed receipt, wallet or usage is refused under the original row locks',async()=>{
  for(const [table,column,value] of [['morpheuswire_production_attempts','provider_request_id','changed'],
    ['morpheuswire_media_item_charges','provider_request_id','changed'],['morpheuswire_token_usage','request_id','changed']]){
    const row=await fixture();const id=table.includes('item_charges')?row.wallet:row.attempt;
    await db.query(`update ${table} set ${column}=$2 where id=$1`,[id,value]);
    await assert.rejects(rpc('append_provider_cost_adjustment',row.args),/original_.*_conflict/);
  }
});

test('replay cannot change correction key, config hash or evidence',async()=>{
  const row=await fixture();await rpc('append_provider_cost_adjustment',row.args);
  for(const patch of [{adjustment_id:randomUUID()},{billing_config_sha256:'c'.repeat(64)}]){
    const changed={...row.proposal,...patch};
    await assert.rejects(rpc('append_provider_cost_adjustment',[owner,await asset('manifest',JSON.stringify(changed)),changed]),/replay_conflict/);
  }
});

test('no credit mint, duplicate cost reduction, altered metric arithmetic or warning clearing',async()=>{
  const row=await fixture();
  for(const patch of [{wallet_credit_adjustment:1},{preserve_media_discrepancy:false},
    {corrected_micro_usd:410000,adjustment_micro_usd:-7780},{settled_credits:11}]){
    const changed={...row.proposal,...patch};
    await assert.rejects(rpc('append_provider_cost_adjustment',[owner,await asset('manifest',JSON.stringify(changed)),changed]),
      /contract_invalid|tariff_conflict|amount_conflict/);
  }
  assert.equal((await db.query('select count(*)::int as n from morpheuswire_provider_cost_adjustments where attempt_id=$1',[row.attempt])).rows[0].n,0);
});

test('paired arithmetic or config mutation cannot reuse the reviewed immutable proposal',async()=>{
  const row=await fixture();
  for(const patch of [{provider_quantity:'3.95',corrected_micro_usd:406060,adjustment_micro_usd:-11720},
    {billing_config_sha256:'c'.repeat(64)}])
    await assert.rejects(rpc('append_provider_cost_adjustment',[owner,row.proposalRef,{...row.proposal,...patch}]),/reviewed_bytes_conflict/);
  assert.equal((await db.query('select count(*)::int as n from morpheuswire_provider_cost_adjustments where attempt_id=$1',[row.attempt])).rows[0].n,0);
});

test('service cannot bypass append validation with direct insert/update/delete',async()=>{
  const row=await fixture();await rpc('append_provider_cost_adjustment',row.args);
  await assert.rejects(db.query('delete from morpheuswire_provider_cost_adjustments where attempt_id=$1',[row.attempt]),/permission denied/);
  await assert.rejects(db.query('update morpheuswire_provider_cost_adjustments set adjustment_micro_usd=-1 where attempt_id=$1',[row.attempt]),/permission denied/);
  await assert.rejects(db.exec('insert into morpheuswire_provider_cost_adjustments default values'),/permission denied/);
  await db.exec('reset role');
  try {await assert.rejects(db.query('delete from morpheuswire_provider_cost_adjustments where attempt_id=$1',[row.attempt]),/immutable/);}
  finally {await db.exec('set role service_role');}
});

test('append and totals RPCs remain unavailable to browser roles',async()=>{
  for(const role of ['anon','authenticated']){
    const row=await fixture();await db.exec('set role '+role);
    try {await assert.rejects(rpc('append_provider_cost_adjustment',row.args),/permission denied/);
      await assert.rejects(rpc('provider_cost_totals',[row.run,owner]),/permission denied/);}
    finally {await db.exec('set role service_role');}
  }
});
