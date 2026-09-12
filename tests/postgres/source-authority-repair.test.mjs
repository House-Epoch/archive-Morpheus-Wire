import { before, after, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { PGlite } from '@electric-sql/pglite';

let db;
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,status text,cancel_requested boolean,payload jsonb);
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,logical_path text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb,updated_at timestamptz default now());
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.exec(`alter table morpheuswire_pipeline_jobs add column job_key text, add column updated_at timestamptz default now(),
    add column project_fence_token uuid,add column project_fence_version bigint,add column project_fence_expires_at timestamptz,
    add column progress integer,add column message text,add column result jsonb default '{}',add column worker_name text,
    add column claimed_by text,add column started_at timestamptz,add column completed_at timestamptz,add column attempt_count integer,
    add column next_eligible_at timestamptz;
    alter table morpheuswire_project_execution_fences add column owner_job_key text,add column owner_worker_name text,
    add column heartbeat_at timestamptz,add column released_at timestamptz,add column updated_at timestamptz;`);
  const fenceMigration=await readFile(new URL('../../supabase/migrations/20260817123000_storyatom_project_execution_fence.sql',import.meta.url),'utf8');
  const recovery=fenceMigration.slice(fenceMigration.indexOf('CREATE OR REPLACE FUNCTION public.recover_morpheuswire_stale_pipeline_claim('),
    fenceMigration.indexOf('CREATE OR REPLACE FUNCTION public.claim_morpheuswire_pipeline_job('));
  await db.exec(recovery);
  await db.exec(await readFile(new URL('../../supabase/migrations/20260905185000_ms_source_repair_checkpoint.sql',import.meta.url),'utf8'));
  await db.exec(await readFile(new URL('../../supabase/migrations/20260912151820_ms_source_authority_checkpoint.sql',import.meta.url),'utf8'));
  await db.exec('set role service_role');
});
after(async()=>db.close());

async function setup(){
  const project=randomUUID(),owner=randomUUID(),job=randomUUID(),fence=randomUUID(),repair=randomUUID();
  await db.query('insert into auth.users values ($1)',[owner]);
  await db.query('insert into user_projects values ($1,$2)',[project,owner]);
  async function asset(role,path,sha='b'.repeat(64),belongs=project){
    const id=randomUUID(),key=belongs+'/'+id,mime=role==='checkpoint'?'application/vnd.sqlite3':role==='source'?'text/plain':'application/json';
    await db.query('insert into morpheuswire_project_assets(id,project_id,logical_path,asset_kind,checksum_sha256,byte_size,storage_bucket,storage_object_path,content_type,metadata) values ($1,$2,$3,$4,$5,10,$6,$7,$8,$9)',
      [id,belongs,path,role==='old'?'project_file':'ms_artifact',sha,'assets',key,mime,{role}]);
    return {asset_id:id,logical_path:path,checksum_sha256:sha,storage_bucket:'assets',storage_object_path:key,byte_size:10,content_type:mime,
      reference:{artifact_id:id,sha256:sha,media_type:mime,durable_uri:'supabase://assets/'+key}};
  }
  const proposal=(await asset('manifest','ms/proposal')).reference,proof=(await asset('manifest','ms/proof')).reference;
  const before=[],after=[];
  for (const [suffix,role] of [['store.db','checkpoint'],['graph/project_graph.json','graph'],['intake/manifest.json','manifest'],['source/grid.json','manifest'],['source/grid.txt','source'],['source_files/source_index.json','manifest'],['source_files/onboarding_config.json','manifest']]){
    const old=await asset('old',suffix.startsWith('source_files/')?suffix:'story_atom/sandbox/'+suffix,'a'.repeat(64));
    const replacement=await asset(role,'ms/'+role);
    before.push(Object.fromEntries(['asset_id','logical_path','checksum_sha256','storage_bucket','storage_object_path'].map(key=>[key,old[key]])));
    after.push({...Object.fromEntries(['checksum_sha256','storage_bucket','storage_object_path','byte_size','content_type'].map(key=>[key,replacement[key]])),
      asset_id:old.asset_id,logical_path:old.logical_path,immutable_artifact_id:replacement.asset_id});
  }
  const inputs=[];
  for(const name of ['status.json','intake/raw/story.md','source_files/story.md']){
    const row=await asset('old',name.startsWith('source_files/')?name:'story_atom/sandbox/'+name);
    inputs.push(Object.fromEntries(['asset_id','logical_path','checksum_sha256','storage_bucket','storage_object_path'].map(key=>[key,row[key]])));
  }
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,cancel_requested,payload,job_key,project_fence_token,project_fence_version) values ($1,$2,$3,'running',false,$4,'repair',$5,1)",[job,project,owner,{source_extent_repair:{repair_id:repair,proposal_reference:proposal,source_inputs:inputs}},fence]);
  await db.query("insert into morpheuswire_project_execution_fences(project_id,status,lease_token,fence_version,owner_job_id,expires_at) values ($1,'held',$2,1,$3,now()+interval '1 hour')",[project,fence,job]);
  const args=[repair,project,owner,job,fence,1,before,after,proposal,proof,inputs];
  const invoke=(values=args)=>db.query(`select morpheuswire_publish_source_authority_repair(${values.map((_,i)=>'$'+(i+1)).join(',')}) result`,values).then(r=>r.rows[0].result);
  const pointers=()=>db.query(`select id,checksum_sha256 from morpheuswire_project_assets where id in (${before.map((_,i)=>'$'+(i+1)).join(',')}) order by id`,before.map(row=>row.asset_id)).then(r=>r.rows);
  return {args,invoke,pointers,before,after,project,owner,job,fence,asset};
}

test('all seven source-authority pointers publish atomically with immutable proposal/proof and replay',async()=>{
  const f=await setup(),result=await f.invoke();
  assert.deepEqual(result.before_assets,f.before);assert.deepEqual(result.after_assets,f.after);
  assert.deepEqual(result.proposal_reference,f.args[8]);assert.deepEqual(result.proof_reference,f.args[9]);
  assert.ok((await f.pointers()).every(row=>row.checksum_sha256==='b'.repeat(64)));
  assert.deepEqual(await f.invoke(),result);
});

test('stale and expired fences cannot publish any pointer',async()=>{
  const f=await setup(),before=await f.pointers();
  const bad=structuredClone(f.args);bad[5]=2;
  await assert.rejects(f.invoke(bad),/source_repair_stale_fence/);
  await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=$1",[f.project]);
  await assert.rejects(f.invoke(),/source_repair_stale_fence/);
  assert.deepEqual(await f.pointers(),before);
});

test('one current-pointer conflict refuses all seven updates and creates no repair receipt',async()=>{
  const f=await setup();
  await db.query('update morpheuswire_project_assets set checksum_sha256=$1 where id=$2',['c'.repeat(64),f.before[1].asset_id]);
  const current=await f.pointers();
  await assert.rejects(f.invoke(),/source_repair_pointer_conflict/);
  assert.deepEqual(await f.pointers(),current);
  assert.equal((await db.query('select count(*) n from morpheuswire_source_repairs where id=$1',[f.args[0]])).rows[0].n,0);
});

test('eighth path, wrong sandbox, unowned artifact and unauthenticated execution refuse publication',async()=>{
  const f=await setup(),before=await f.pointers();
  let bad=structuredClone(f.args);bad[6].push(bad[6][0]);
  await assert.rejects(f.invoke(bad),/source_repair_exact_paths_required/);
  bad=structuredClone(f.args);bad[6][1].logical_path='story_atom/other/graph/project_graph.json';
  await assert.rejects(f.invoke(bad),/source_repair_exact_paths_required|source_repair_pointer_conflict/);
  bad=structuredClone(f.args);bad[7][1].immutable_artifact_id=(await f.asset('graph','ms/foreign','b'.repeat(64),'other-project')).asset_id;
  await assert.rejects(f.invoke(bad),/source_repair_artifact_unavailable/);
  bad=structuredClone(f.args);bad[2]=randomUUID();
  await assert.rejects(f.invoke(bad),/source_repair_forbidden/);
  await db.exec('set role authenticated');
  await assert.rejects(f.invoke(),/permission denied/);
  await db.exec('set role service_role');
  assert.deepEqual(await f.pointers(),before);
});

test('another active job and mismatched approved proposal fail closed',async()=>{
  const f=await setup(),before=await f.pointers();
  const bad=structuredClone(f.args);bad[8]=f.args[9];
  await assert.rejects(f.invoke(bad),/source_repair_claim_unavailable/);
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,cancel_requested,payload) values ($1,$2,$3,'queued',false,'{}')",[randomUUID(),f.project,f.owner]);
  await assert.rejects(f.invoke(),/source_repair_active_job/);
  assert.deepEqual(await f.pointers(),before);
});

test('changed original source refuses all seven writes; dot sandbox paths are never accepted',async()=>{
  const f=await setup(),before=await f.pointers();
  await db.query('update morpheuswire_project_assets set checksum_sha256=$1 where id=$2',['c'.repeat(64),f.args[10][2].asset_id]);
  await assert.rejects(f.invoke(),/source_repair_source_pointer_conflict/);
  assert.deepEqual(await f.pointers(),before);
  const bad=structuredClone(f.args);bad[6][0].logical_path='story_atom/../store.db';
  await assert.rejects(f.invoke(bad),/source_repair_exact_paths_required/);
  assert.deepEqual(await f.pointers(),before);
});

test('recovery retains current owner Stop and requires the exact expired observed fence',async()=>{
  const f=await setup();
  const recover=(token=f.fence)=>db.query('select morpheuswire_recover_source_repair_claim($1,$2,$3,$4,$5,1) ok',
    [f.args[0],f.project,f.owner,f.job,token]).then(r=>r.rows[0].ok);
  assert.equal(await recover(),false);
  await db.query("update morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=$1",[f.project]);
  assert.equal(await recover(randomUUID()),false);
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[f.job]);
  assert.equal(await recover(),false);
  assert.equal((await db.query('select cancel_requested from morpheuswire_pipeline_jobs where id=$1',[f.job])).rows[0].cancel_requested,true);
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=false where id=$1',[f.job]);
  assert.equal(await recover(),true);
  assert.equal((await db.query('select status from morpheuswire_pipeline_jobs where id=$1',[f.job])).rows[0].status,'queued');
});

test('a conflict in each source authority pointer prevents every publication',async()=>{
  for(let index=0;index<7;index++){
    const f=await setup();
    await db.query('update morpheuswire_project_assets set checksum_sha256=$1 where id=$2',['c'.repeat(64),f.before[index].asset_id]);
    const before=await f.pointers();
    await assert.rejects(f.invoke(),/source_repair_pointer_conflict/);
    assert.deepEqual(await f.pointers(),before);
  }
});

test('wrong grid media type cannot be published as an authoritative source',async()=>{
  const f=await setup(),before=await f.pointers();
  const row=f.after.find(item=>item.logical_path.endsWith('/grid.txt'));
  row.content_type='application/json';
  await db.query('update morpheuswire_project_assets set content_type=$1 where id=$2',[row.content_type,row.immutable_artifact_id]);
  await assert.rejects(f.invoke(),/source_repair_artifact_unavailable/);
  assert.deepEqual(await f.pointers(),before);
});
