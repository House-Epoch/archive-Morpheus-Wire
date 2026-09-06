// Actual PostgreSQL migration/current pointers in PGlite; synthetic records.
import {before,after,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
let db;
const owner=randomUUID(),other=randomUUID(),job=randomUUID(),fence=randomUUID();
const revision={story_revision:'s1',coverage_revision:'c1',look_revision:'l1',catalog_revision:'e1',
  board_revision:'board1',capability_revision:'cap1',budget_revision:'budget1',branch_id:'main'};
const plan={budget_revision:'budget1',tariff_revision:'t1',authorized_micro_usd:1000,repair_hold_micro_usd:0,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:1,upper_frames:6};
async function rpc(name,args){return (await db.query(`select morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;}
async function asset(role){
  const id=randomUUID(),key='test-project/'+id,sha='a'.repeat(64);
  await db.query('insert into morpheuswire_project_assets values ($1,$2,$3,$4,10,$5,$6,$7,$8)',
    [id,'test-project','ms_artifact',sha,'assets',key,'application/json',{role}]);
  return {artifact_id:id,sha256:sha,media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,status text);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query("insert into user_projects values ('test-project',$1)",[owner]);
  await db.query("insert into morpheuswire_pipeline_jobs values ($1,'test-project',$2,'running')",[job,owner]);
  await db.query("insert into morpheuswire_project_execution_fences values ('test-project','held',$1,1,$2,now()+interval '1 hour')",[fence,job]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
      '20260905160000_ms_clip_acceptance.sql','20260905170000_ms_production_runs.sql','20260905182000_ms_output_snapshot.sql',
      '20260905183000_ms_paid_recovery_claim.sql'])
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
  await db.exec('set role service_role');
});
after(async()=>db.close());
test('owner-only active output has no implicit run and new lanes can be registered',async()=>{
  assert.equal(await rpc('production_output_snapshot',['test-project',owner]),null);
  await assert.rejects(rpc('production_output_snapshot',['test-project',other]),/project_forbidden/);
  const run=randomUUID(),reference=await asset('manifest');
  const context={format:'ms.director_runtime/v1',mode:'ms.director',run_id:run,project_id:'test-project',
    authoring_revision:'a1',revision_stamp:revision,review_policy:'human_every_frame',refs:{},prerequisites:['coverage']};
  await rpc('create_production_run',[run,'test-project',owner,plan,context,reference]);
  const output=await rpc('production_output_snapshot',['test-project',owner]);
  assert.equal(output.run.run_id,run);assert.deepEqual(output.frames,[]);assert.deepEqual(output.clips,[]);
  assert.equal(output.frame_lane,null);assert.equal(output.clip_lane,null);
  for(const name of ['production_board_snapshot','production_clip_snapshot']){
    const state=await rpc(name,[run,owner]);assert.equal(state.lane,null);assert.deepEqual(state.slots,[]);
  }
  const coverage=await asset('intent'),slots=[1,2].map(n=>({frame_id:'frame-'+n,scene_id:'scene-1',intent_sha256:'a'.repeat(64)}));
  await rpc('register_frame_lane',[run,owner,revision,coverage,slots,'human_every_frame',job,fence,1]);
  const registered=await rpc('production_output_snapshot',['test-project',owner]);
  assert.deepEqual(registered.frames.map(row=>row.frame_id),['frame-1','frame-2']);
  assert.ok(registered.frames.every(row=>row.accepted_take_id===null&&row.acceptance===null));
  assert.equal((await rpc('validate_paid_recovery_claim',[run,owner,job,fence,1])).valid,true);
  await assert.rejects(rpc('validate_paid_recovery_claim',[run,owner,job,fence,2]),/stale_fence/);
  await assert.rejects(rpc('validate_paid_recovery_claim',[run,other,job,fence,1]),/run_forbidden/);
  await db.query("update morpheuswire_production_runs set status='closed' where run_id=$1",[run]);
  assert.equal(await rpc('production_output_snapshot',['test-project',owner]),null);
  // Closing a run prevents new work, but its bought output is still retrievable.
  assert.equal((await rpc('validate_paid_recovery_claim',[run,owner,job,fence,1])).valid,true);
});
