// SQL spend-authorization dual path. Not Studio UX, not a hosted migration proof.
import { before, after, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { PGlite } from '@electric-sql/pglite';

let db;
const owner = randomUUID();
const revision = { budget_revision: 'budget-v1', story_revision: 'story-v1', branch_id: 'branch-v1' };
const legacy = {
  budget_revision: 'budget-v1', tariff_revision: 'tariff-v1',
  authorized_micro_usd: 5000, repair_hold_micro_usd: 250,
  image_attempt_cap: 40, video_attempt_cap: 20, agent_call_cap: 30,
  generated_video_ms_cap: 12000, delivered_video_ms_cap: 8000,
  per_image_attempt_cap: 4, per_clip_attempt_cap: 3,
  contract_repair_call_cap: 2, semantic_replan_cap: 2, upper_frames: 24,
  scene_allocations: [{ scene_id: 'scene-a' }, { scene_id: 'scene-b' }],
};
// The identical fixture is minted by Python and validated at the vendor boundary.
const current = JSON.parse(await readFile(new URL('../fixtures/spend-authorization.json', import.meta.url), 'utf8'));

async function assertPlan(plan, stamp = revision) {
  return db.query('select public.morpheuswire_assert_production_plan($1,$2)', [plan, stamp]);
}

function asNumber(value) {
  return Number(value);
}

before(async () => {
  db = await PGlite.create();
  await db.exec(`
    create role anon; create role authenticated; create role service_role;
    create schema auth;
    create table auth.users(id uuid primary key);
    create table public.user_projects(id text primary key, owner_user_id uuid);
    create table public.morpheuswire_pipeline_jobs(id uuid primary key);
    create table public.morpheuswire_project_assets(id uuid primary key, project_id text,
      asset_kind text, checksum_sha256 text, byte_size bigint, storage_bucket text, storage_object_path text);
    create table public.morpheuswire_outbox_events(id uuid default gen_random_uuid(), run_id uuid,
      stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table public.morpheuswire_project_execution_fences(project_id text primary key,status text,
      lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;
  `);
  await db.query('insert into auth.users values ($1)', [owner]);
  await db.query('insert into user_projects values ($1,$2)', ['test-project', owner]);
  const dir = new URL('../../supabase/migrations/', import.meta.url);
  await db.exec(await readFile(new URL('20260905120000_ms_production_budget.sql', dir), 'utf8'));
  await db.exec(await readFile(new URL('20260911070000_ms_spend_plan_classification.sql', dir), 'utf8'));
  await db.exec(await readFile(new URL('20260911180000_ms_current_spend_repair_contract.sql', dir), 'utf8'));
  await db.exec(await readFile(new URL('20260913052829_align_current_spend_duration_contract.sql', dir), 'utf8'));
  await db.exec('set role service_role');
});
after(async () => { if (db) await db.close(); });

test('valid current spend authorization uses the current branch', async () => {
  await assertPlan(current);
  const id = randomUUID();
  await db.query('select public.morpheuswire_create_production_budget($1,$2,$3,$4,$5)',
    [id, 'test-project', owner, current, revision]);
  assert.equal(asNumber((await db.query(
    "select public.morpheuswire_plan_repair_hold(plan) hold from morpheuswire_production_budgets where id=$1",
    [id])).rows[0].hold), 0);
});

test('valid legacy BudgetPlan remains readable through compatibility helpers', async () => {
  await assertPlan(legacy);
  const ids = (await db.query('select public.morpheuswire_authorization_scene_ids($1) ids', [legacy])).rows[0].ids;
  assert.deepEqual([...ids], ['scene-a', 'scene-b']);
  assert.equal(asNumber((await db.query(
    "select public.morpheuswire_plan_max_attempts($1,'image','normal') n", [legacy])).rows[0].n), 4);
  assert.equal(asNumber((await db.query(
    "select public.morpheuswire_plan_max_attempts($1,'video','normal') n", [legacy])).rows[0].n), 3);
  assert.equal(asNumber((await db.query(
    "select public.morpheuswire_plan_video_ms_fuse($1) n", [legacy])).rows[0].n), 12000);
  assert.equal(asNumber((await db.query(
    "select public.morpheuswire_plan_repair_hold($1) n", [legacy])).rows[0].n), 250);
  const id = randomUUID();
  await db.query('select public.morpheuswire_create_production_budget($1,$2,$3,$4,$5)',
    [id, 'test-project', owner, legacy, revision]);
  assert.equal(asNumber((await db.query(
    'select public.morpheuswire_plan_repair_hold(plan) n from morpheuswire_production_budgets where id=$1',
    [id])).rows[0].n), 250);
});

test('missing and malformed plans fail closed with classified errors', async () => {
  await assert.rejects(assertPlan(null), /production_plan_missing/);
  await assert.rejects(assertPlan({}), /production_plan_missing/);
  await assert.rejects(assertPlan({ format: 'ms.unknown/v0' }), /production_plan_unsupported_format/);
  await assert.rejects(assertPlan({ ...current, scene_ids: [] }), /production_plan_current_invalid/);
  await assert.rejects(assertPlan({ ...current, scene_allocations: [{ scene_id: 'scene-a' }] }),
    /production_plan_current_invalid/);
  await assert.rejects(assertPlan({ ...legacy, repair_hold_micro_usd: 9000 }), /production_plan_legacy_invalid/);
  await assert.rejects(assertPlan({ ...legacy, per_image_attempt_cap: 'nope' }), /production_plan_legacy_invalid/);
  const incomplete = { budget_revision: 'budget-v1', authorized_micro_usd: 1 };
  await assert.rejects(assertPlan(incomplete), /production_plan_legacy_invalid/);
});

test('current plans reject hybrid legacy fields and non-canonical max_attempts', async () => {
  await assert.rejects(assertPlan({ ...current, repair_hold_micro_usd: 500000 }),
    /production_plan_current_invalid/);
  await assert.rejects(assertPlan({ ...current, max_attempts: 999 }), /production_plan_current_invalid/);
  assert.equal(asNumber((await db.query(
    "select public.morpheuswire_plan_max_attempts($1,'agent','contract_repair') n", [current])).rows[0].n), 4);
});

for (const field of ['authorized_micro_usd','max_attempts','runaway_request_fuse','generated_video_ms_fuse','delivered_video_ms_fuse']) {
  test(`current numeric contract rejects missing, wrong type, negative and overflowing ${field}`, async () => {
    for (const invalid of [undefined, null, '4', true, -1, 1.5, 1e30, '9223372036854775808']) {
      const plan = {...current, [field]: invalid};
      if (invalid === undefined) delete plan[field];
      await assert.rejects(assertPlan(plan), /production_plan_current_invalid/);
    }
  });
}
test('duration fuses permit explicit zero and preserve the exact current video limit', async () => {
  await assertPlan({...current, generated_video_ms_fuse: 0, delivered_video_ms_fuse: 0});
  assert.equal(Number((await db.query('select morpheuswire_plan_video_ms_fuse($1) n', [current])).rows[0].n), current.generated_video_ms_fuse);
});
