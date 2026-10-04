import {after, before, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db;
const currentRun=randomUUID(), historicalRun=randomUUID();

before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create table morpheuswire_production_budgets(id uuid primary key);
    create table morpheuswire_production_runs(run_id uuid primary key,context jsonb);
    create table morpheuswire_production_attempts(id uuid primary key);
    create table morpheuswire_media_item_charges(id uuid primary key);
    create table morpheuswire_pipeline_jobs(id uuid primary key);
    create table morpheuswire_production_director_moments(id uuid primary key);
    create table morpheuswire_production_clip_slots(run_id uuid,clip_id text);
    create table morpheuswire_production_generated_media(
      id uuid primary key,run_id uuid,target_kind text,target_id text,
      record jsonb,observation_reference jsonb);
    create function morpheuswire_validate_paid_recovery_claim(uuid,uuid,uuid,uuid,bigint)
      returns void language sql as 'select';
    create function morpheuswire_assert_production_artifact(text,jsonb,text)
      returns void language sql as 'select';
    create function morpheuswire_automatic_document(text,jsonb,text,text)
      returns jsonb language sql as 'select $2';
    create function morpheuswire_commit_selected_moment(uuid,uuid,uuid,uuid,jsonb,text,jsonb,uuid,uuid,bigint)
      returns jsonb language sql as 'select ''{}''::jsonb';
    create function morpheuswire_commit_generated_media(uuid,uuid,uuid,text,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint)
      returns jsonb language sql as 'select ''{}''::jsonb';`);
  await db.exec(await readFile(new URL('../../supabase/migrations/20261004023955_ms_observed_generated_media_gate.sql',import.meta.url),'utf8'));
  await db.query(`insert into morpheuswire_production_budgets(id) values ($1),($2)`,[currentRun,historicalRun]);
  await db.query(`insert into morpheuswire_production_runs(run_id,context) values
    ($1,'{"format":"ms.director_runtime/v1","mode":"ms.director"}'),
    ($2,'{"format":"historical"}')`,[currentRun,historicalRun]);
});

after(async()=>db?.close());

test('current generated media cannot be inserted without atomic observer acceptance',async()=>{
  for(const target_kind of ['frame','clip']) {
    await assert.rejects(db.query(`insert into morpheuswire_production_generated_media
      (id,run_id,target_kind,target_id,record,observation_reference)
      values ($1,$2,$3,'target','{}','{}')`,[randomUUID(),currentRun,target_kind]),
      /generated_media_observer_acceptance_required/);
  }
});

test('historical generated facts remain readable and are not rewritten',async()=>{
  const id=randomUUID();
  await db.query(`insert into morpheuswire_production_generated_media
    (id,run_id,target_kind,target_id,record,observation_reference)
    values ($1,$2,'frame','old','{}',null)`,[id,historicalRun]);
  const result=await db.query('select record from morpheuswire_production_generated_media where id=$1',[id]);
  assert.deepEqual(result.rows[0].record,{});
});
