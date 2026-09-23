// Exercise the deployed generated-media current-pointer guard against the
// actual forward migrations using an isolated PGlite database.
import {after,before,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db;
const run=randomUUID(), oldId=randomUUID(), newId=randomUUID(), job=randomUUID();

async function migration(file) {
  await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
}

before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create table morpheuswire_production_budgets(id uuid primary key);
    create table morpheuswire_pipeline_jobs(id uuid primary key);
    create table morpheuswire_production_frame_slots(run_id uuid,frame_id text,accepted_take_id uuid,
      generated_media_id uuid,intent_sha256 text,primary key(run_id,frame_id));
    create table morpheuswire_production_clip_slots(run_id uuid,clip_id text,accepted_take_id uuid,
      generated_media_id uuid,intent_sha256 text,primary key(run_id,clip_id));
    create table morpheuswire_production_frame_acceptances(id uuid,run_id uuid,frame_id text,
      predecessor_take_id uuid,record jsonb,job_id uuid,fence_token uuid,fence_version bigint,created_at timestamptz);
    create table morpheuswire_production_clip_acceptances(id uuid,run_id uuid,clip_id text,
      predecessor_take_id uuid,record jsonb,job_id uuid,fence_token uuid,fence_version bigint,created_at timestamptz);
    grant usage on schema public to service_role;`);
  await migration('20260922150000_ms_generated_media_facts.sql');
  await migration('20260922203000_ms_fence_generated_media_current.sql');
  await db.query('insert into morpheuswire_production_budgets values ($1)',[run]);
  await db.query('insert into morpheuswire_pipeline_jobs values ($1)',[job]);
  await db.query(`insert into morpheuswire_production_frame_slots
    (run_id,frame_id,intent_sha256) values ($1,'frame-1',$2)`,[run,'a'.repeat(64)]);
  for (const id of [oldId,newId]) {
    await db.query(`insert into morpheuswire_production_generated_media
      (id,run_id,target_kind,target_id,intent_sha256,operation,input_reference,direction_reference,
       artifact_reference,provider_receipt,record,job_id,fence_token,fence_version)
      values ($1,$2,'frame','frame-1',$3,'generate','{}','{}','{}','{}','{}',$4,$5,1)`,
      [id,run,'a'.repeat(64),job,randomUUID()]);
  }
  await db.query(`update morpheuswire_production_frame_slots set generated_media_id=$2
    where run_id=$1 and frame_id='frame-1'`,[run,newId]);
});

after(async()=>db?.close());

test('replaying an old generated-media identity cannot move the current pointer backwards',async()=>{
  await db.query(`insert into morpheuswire_production_generated_media_current
    (run_id,target_kind,target_id,generated_media_id) values ($1,'frame','frame-1',$2)`,[run,newId]);
  await assert.rejects(db.query(`insert into morpheuswire_production_generated_media_current
    (run_id,target_kind,target_id,generated_media_id) values ($1,'frame','frame-1',$2)
    on conflict (run_id,target_kind,target_id) do update
      set generated_media_id=excluded.generated_media_id,updated_at=now()`,[run,oldId]),
    /generated_media_current_target_changed/);
  const current=await db.query(`select generated_media_id from morpheuswire_production_generated_media_current
    where run_id=$1 and target_kind='frame' and target_id='frame-1'`,[run]);
  assert.equal(current.rows[0].generated_media_id,newId);
});
