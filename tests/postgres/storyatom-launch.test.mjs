import { after, before, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { PGlite } from '@electric-sql/pglite';
import { pgcrypto } from '@electric-sql/pglite/contrib/pgcrypto';

let db;
const migrationFile = '20260930024756_storyatom_launch_intents.sql';
const guardMigrationFile = '20261004014454_storyatom_launch_contract_null_guards.sql';
const publicationMigrationFile = '20261004031120_storyatom_atomic_initial_queue.sql';

before(async () => {
  db = await PGlite.create({ extensions: { pgcrypto } });
  await db.exec(`
    create schema extensions;
    create extension pgcrypto with schema extensions;
    create role anon; create role authenticated; create role service_role;
    create schema auth;
    create table auth.users(id uuid primary key);
    create table public.user_projects(
      id text primary key, owner_user_id uuid, manifest_summary jsonb, concept jsonb
    );
    create table public.morpheuswire_project_assets(
      id uuid primary key, project_id text, logical_path text, storage_bucket text,
      storage_object_path text, checksum_sha256 text, byte_size bigint, asset_kind text
    );
    create table public.morpheuswire_pipeline_jobs(
      id uuid primary key default gen_random_uuid(), project_id text, owner_user_id uuid,
      owner_email text, job_key text, status text, progress integer default 0,
      message text default '', active_phase integer, target_phase integer,
      cancel_requested boolean default false, payload jsonb default '{}'::jsonb,
      result jsonb default '{}'::jsonb, worker_name text, claimed_by text,
      attempt_count integer default 0, next_eligible_at timestamptz,
      expected_authoring_revision text, project_fence_token uuid,
      project_fence_version bigint, started_at timestamptz, completed_at timestamptz,
      updated_at timestamptz default now(), unique(project_id,job_key)
    );
    create table public.morpheuswire_project_execution_fences(
      project_id text primary key, status text, lease_token uuid,
      fence_version bigint, owner_job_id uuid, owner_worker_name text,
      expires_at timestamptz
    );
    grant usage on schema public, auth, extensions to service_role;
    grant select, insert, update on all tables in schema public, auth to service_role;
  `);
  await db.exec(await readFile(new URL(`../../supabase/migrations/${migrationFile}`, import.meta.url), 'utf8'));
  await db.exec(await readFile(new URL(`../../supabase/migrations/${guardMigrationFile}`, import.meta.url), 'utf8'));
  await db.exec(await readFile(new URL(`../../supabase/migrations/${publicationMigrationFile}`, import.meta.url), 'utf8'));
  await db.exec('set role service_role');
});

after(async () => db.close());

async function setup({ ready = true } = {}) {
  const project = `project_${randomUUID()}`;
  const owner = randomUUID();
  const job = randomUUID();
  const request = randomUUID();
  const fence = randomUUID();
  const input = {
    name: 'Evidence Project',
    description: '',
    creativityLevel: 'balanced',
    projectScopes: ['film'],
    beatBudget: 'auto',
    frameBudget: null,
    mediaStyle: null,
    seedFile: { name: 'story_seed.txt', sha256: 'a'.repeat(64), byteSize: 12 },
  };
  const paths = [
    ['project_manifest.json', 'b'.repeat(64), 45, 'project_file'],
    ['source_files/onboarding_config.json', 'c'.repeat(64), 90, 'source_file'],
    ['source_files/story_seed.txt', 'a'.repeat(64), 12, 'source_file'],
  ];
  const assets = [];
  for (const [logicalPath, sha256, byteSize, assetKind] of paths) {
    const assetId = randomUUID();
    const bucket = 'project-assets';
    const objectPath = `${owner}/${project}/${logicalPath}`;
    assets.push({ logicalPath, assetId, bucket, objectPath, sha256, byteSize });
    await db.query(
      `insert into public.morpheuswire_project_assets
       (id,project_id,logical_path,storage_bucket,storage_object_path,checksum_sha256,byte_size,asset_kind)
       values ($1,$2,$3,$4,$5,$6,$7,$8)`,
      [assetId, project, logicalPath, bucket, objectPath, sha256, byteSize, assetKind],
    );
  }
  const creationContract = {
    version: 'morpheus.project_creation/v1',
    requestId: 'create-request-1',
    requestFingerprint: 'd'.repeat(64),
    inputs: input,
    state: ready ? 'ready' : 'creating',
    confirmedAssets: assets,
  };
  await db.query('insert into auth.users values ($1)', [owner]);
  await db.query(
    'insert into public.user_projects(id,owner_user_id,manifest_summary,concept) values ($1,$2,$3,$4)',
    [project, owner, { creationContract }, { sourceText: 'A durable story premise.' }],
  );
  const create = () => db.query(
    'select * from public.create_morpheuswire_storyatom_launch_intent($1,$2,$3)',
    [project, owner, request],
  ).then(result => result.rows[0] || null);
  return { project, owner, job, request, fence, assets, create };
}

async function claim(f, { worker = 'worker-a', token = f.fence, version = 1 } = {}) {
  return db.query(
    `select * from public.claim_morpheuswire_storyatom_launch_intent($1,$2,$3,$4,$5,$6)`,
    [f.intent.id, f.project, f.job, worker, token, version],
  ).then(result => result.rows[0] || null);
}

async function authorize(f, { worker = 'worker-a', token = f.fence, version = 1 } = {}) {
  return db.query(
    `select * from public.authorize_morpheuswire_storyatom_invocation($1,$2,$3,$4,$5,$6)`,
    [f.intent.id, f.project, f.job, worker, token, version],
  ).then(result => result.rows[0] || null);
}

async function installClaim(f, { worker = 'worker-a', token = f.fence, version = 1 } = {}) {
  await db.query(`insert into public.morpheuswire_pipeline_jobs
    (id,project_id,owner_user_id,job_key,status,worker_name,project_fence_token,project_fence_version)
    values ($1,$2,$3,$4,$5,$6,$7,$8)`,
    [f.job, f.project, f.owner, 'atom_outline', 'running', worker, token, version]);
  await db.query(
    `insert into public.morpheuswire_project_execution_fences
     values ($1,'held',$2,$3,$4,$5,now()+interval '1 hour')`,
    [f.project, token, version, f.job, worker],
  );
}

function launchPayload(f, correlation = 'first-correlation') {
  return { storyatom_launch_intent_id: f.intent.id, phaseNumbers: [1],
    skeletonOnly: true, cancelRequested: false, worker_origin: 'railway-prod',
    dispatch_revision: 'build-a', correlation_id: correlation };
}

async function publish(f, { payload = launchPayload(f), owner = f.owner,
  request = f.request, intent = f.intent.id } = {}) {
  return db.query(`select * from public.publish_morpheuswire_initial_storyatom_job(
    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10)`,
  [f.project, owner, request, intent, payload, 'Queued: Atom Outline', 0, 0,
    'owner@example.test', null]).then(result => result.rows[0]);
}

test('ready durable project creates an immutable revision-bound intent and retry returns that row', async () => {
  const f = await setup();
  const first = await f.create();
  const retry = await f.create();
  assert.ok(first.id);
  assert.equal(first.id, retry.id);
  assert.equal(first.contract_version, 'morpheus.storyatom_launch/v1');
  assert.match(first.input_revision, /^[a-f0-9]{64}$/);
  assert.deepEqual(first.confirmed_assets, f.assets);
  assert.deepEqual(first.launch_inputs, {
    jobKey: 'atom_outline', operation: 'atom_outline', targetPhase: 1, skeletonOnly: true,
  });
  await assert.rejects(
    db.query("update public.morpheuswire_storyatom_launch_intents set launch_inputs='{}' where id=$1", [first.id]),
    /storyatom_launch_intent_immutable/,
  );
});

test('same launch key cannot silently bind to a changed durable input revision', async () => {
  const f = await setup();
  const first = await f.create();
  await db.query('update public.user_projects set concept=$2 where id=$1',
    [f.project, { sourceText: 'A changed premise.' }]);
  await assert.rejects(f.create(), /storyatom_launch_idempotency_conflict/);
  const rows = await db.query('select id,input_revision from public.morpheuswire_storyatom_launch_intents where id=$1',
    [first.id]);
  assert.equal(rows.rows[0].input_revision, first.input_revision);
});

test('creating projects, wrong owners, and changed asset identities cannot produce intents', async () => {
  const notReady = await setup({ ready: false });
  await assert.rejects(notReady.create(), /storyatom_launch_project_not_ready/);

  const wrongOwner = await setup();
  await assert.rejects(
    db.query('select * from public.create_morpheuswire_storyatom_launch_intent($1,$2,$3)',
      [wrongOwner.project, randomUUID(), wrongOwner.request]),
    /storyatom_launch_owner_or_project_mismatch/,
  );

  const mismatch = await setup();
  mismatch.intent = await mismatch.create();
  await installClaim(mismatch);
  assert.equal((await claim(mismatch)).state, 'claimed');
  await db.query('update public.morpheuswire_project_assets set storage_object_path=$1 where id=$2',
    ['wrong/object', mismatch.assets[0].assetId]);
  await assert.rejects(authorize(mismatch), /storyatom_launch_stale_inputs/);
});

test('missing or nullable receipt fields cannot authorize a launch from otherwise valid assets', async () => {
  for (const field of ['creationContract', 'version', 'state', 'confirmedAssets']) {
    for (const value of ['missing', 'null']) {
      const f = await setup();
      const result = await db.query('select manifest_summary from public.user_projects where id=$1',
        [f.project]);
      const summary = result.rows[0].manifest_summary;
      const target = field === 'creationContract' ? summary : summary.creationContract;
      if (value === 'missing') delete target[field];
      else target[field] = null;
      await db.query('update public.user_projects set manifest_summary=$2 where id=$1',
        [f.project, summary]);
      await assert.rejects(f.create(), /storyatom_launch_project_not_ready/, `${field}: ${value}`);
      const intents = await db.query(
        'select count(*)::integer as count from public.morpheuswire_storyatom_launch_intents where project_id=$1',
        [f.project]);
      assert.equal(intents.rows[0].count, 0);
    }
  }
});

test('anonymous and authenticated callers cannot create or claim service-owned launch authority', async () => {
  const f = await setup();
  f.intent = await f.create();
  await installClaim(f);
  for (const role of ['anon', 'authenticated']) {
    await db.exec(`set role ${role}`);
    try {
      await assert.rejects(f.create(), /permission denied/);
      await assert.rejects(claim(f), /permission denied/);
      await assert.rejects(authorize(f), /permission denied/);
      await assert.rejects(publish(f), /permission denied/);
      await assert.rejects(db.query('select id from public.morpheuswire_storyatom_launch_intents'),
        /permission denied/);
    } finally {
      await db.exec('set role service_role');
    }
  }
});

test('two concurrent claims for one intent yield exactly one winner', async () => {
  const f = await setup();
  f.intent = await f.create();
  await installClaim(f);
  const results = await Promise.all([claim(f), claim(f)]);
  const winners = results.filter(Boolean);
  assert.equal(winners.length, 1);
  assert.equal(winners[0].state, 'claimed');
  const unauthorized = await authorize(f);
  assert.equal(unauthorized.state, 'invocation_authorized');
  assert.equal(await authorize(f), null);
});

test('stale project inputs are rejected at claim and again before invocation', async () => {
  const beforeClaim = await setup();
  beforeClaim.intent = await beforeClaim.create();
  await installClaim(beforeClaim);
  await db.query('update public.user_projects set concept=$2 where id=$1',
    [beforeClaim.project, { sourceText: 'Changed before claim.' }]);
  await assert.rejects(claim(beforeClaim), /storyatom_launch_stale_inputs/);

  const beforeInvoke = await setup();
  beforeInvoke.intent = await beforeInvoke.create();
  await installClaim(beforeInvoke);
  assert.equal((await claim(beforeInvoke)).state, 'claimed');
  await db.query('update public.user_projects set concept=$2 where id=$1',
    [beforeInvoke.project, { sourceText: 'Changed after claim.' }]);
  await assert.rejects(authorize(beforeInvoke), /storyatom_launch_stale_inputs/);
});

test('asset identities changing after intent creation reject invocation authorization', async () => {
  const f = await setup();
  f.intent = await f.create();
  await installClaim(f);
  assert.equal((await claim(f)).state, 'claimed');
  await db.query('update public.morpheuswire_project_assets set checksum_sha256=$1 where id=$2',
    ['e'.repeat(64), f.assets[2].assetId]);
  await assert.rejects(authorize(f), /storyatom_launch_stale_inputs/);
});

test('a newer project fence reclaims the same durable intent and rejects the old worker', async () => {
  const f = await setup();
  f.intent = await f.create();
  await installClaim(f);
  assert.equal((await claim(f)).state, 'claimed');
  const nextToken = randomUUID();
  await db.query(
    `update public.morpheuswire_pipeline_jobs
       set worker_name='worker-b', project_fence_token=$1, project_fence_version=2
     where id=$2`, [nextToken, f.job],
  );
  await db.query(
    `update public.morpheuswire_project_execution_fences
       set lease_token=$1, fence_version=2, owner_worker_name='worker-b', expires_at=now()+interval '1 hour'
     where project_id=$2`, [nextToken, f.project],
  );
  assert.equal(await authorize(f), null);
  const replacement = await claim(f, { worker: 'worker-b', token: nextToken, version: 2 });
  assert.equal(replacement.state, 'claimed');
  assert.equal(replacement.claim_fence_version, 2);
  assert.equal((await authorize(f, { worker: 'worker-b', token: nextToken, version: 2 })).state,
    'invocation_authorized');
});

test('invocation authorization is terminal and cannot be reclaimed by a replacement fence', async () => {
  const f = await setup();
  f.intent = await f.create();
  await installClaim(f);
  assert.equal((await claim(f)).state, 'claimed');
  assert.equal((await authorize(f)).state, 'invocation_authorized');
  const nextToken = randomUUID();
  await db.query(
    `update public.morpheuswire_pipeline_jobs
       set worker_name='worker-b', project_fence_token=$1, project_fence_version=2
     where id=$2`, [nextToken, f.job],
  );
  await db.query(
    `update public.morpheuswire_project_execution_fences
       set lease_token=$1, fence_version=2, owner_worker_name='worker-b', expires_at=now()+interval '1 hour'
     where project_id=$2`, [nextToken, f.project],
  );
  assert.equal(await claim(f, { worker: 'worker-b', token: nextToken, version: 2 }), null);
  const row = await db.query('select state from public.morpheuswire_storyatom_launch_intents where id=$1',
    [f.intent.id]);
  assert.equal(row.rows[0].state, 'invocation_authorized');
});

test('initial publication is one queue write; a lost ACK replays its exact payload and attempts', async () => {
  const f = await setup();
  f.intent = await f.create();
  const first = await publish(f);
  assert.equal(first.outcome, 'published');
  assert.equal(first.job.payload.storyatom_launch_intent_id, f.intent.id);
  await db.query(`update public.morpheuswire_pipeline_jobs set attempt_count=2 where id=$1`,
    [first.job.id]);
  const replay = await publish(f, { payload: launchPayload(f, 'new-correlation') });
  assert.equal(replay.outcome, 'replayed');
  assert.equal(replay.job.id, first.job.id);
  assert.equal(replay.job.attempt_count, 2);
  assert.equal(replay.job.payload.correlation_id, 'first-correlation');
  assert.equal(replay.job.updated_at, first.job.updated_at);
});

test('concurrent initial publishers produce one row and replay the winner', async () => {
  const f = await setup();
  f.intent = await f.create();
  const [left, right] = await Promise.all([
    publish(f), publish(f, { payload: launchPayload(f, 'racing-correlation') }),
  ]);
  assert.deepEqual([left.outcome, right.outcome].sort(), ['published', 'replayed']);
  assert.equal(left.job.id, right.job.id);
  const rows = await db.query(`select count(*)::integer as count from public.morpheuswire_pipeline_jobs
    where project_id=$1 and job_key='atom_outline'`, [f.project]);
  assert.equal(rows.rows[0].count, 1);
});

test('stale accepted read cannot republish after claim or terminal invocation', async () => {
  const f = await setup();
  f.intent = await f.create();
  const first = await publish(f);
  await db.query(`update public.morpheuswire_pipeline_jobs set status='running',
    worker_name='worker-a', project_fence_token=$1, project_fence_version=1 where id=$2`,
    [f.fence, first.job.id]);
  f.job = first.job.id;
  await db.query(`insert into public.morpheuswire_project_execution_fences
    values ($1,'held',$2,1,$3,'worker-a',now()+interval '1 hour')`,
    [f.project, f.fence, f.job]);
  assert.equal((await claim(f)).state, 'claimed');
  const afterClaim = await publish(f, { payload: launchPayload(f, 'late-web') });
  assert.equal(afterClaim.outcome, 'worker_owned');
  assert.equal(afterClaim.job.status, 'running');
  assert.equal(afterClaim.job.payload.correlation_id, 'first-correlation');
  assert.equal((await authorize(f)).state, 'invocation_authorized');
  await db.query(`update public.morpheuswire_pipeline_jobs set status='complete',
    completed_at=now(), project_fence_token=null, project_fence_version=null where id=$1`, [f.job]);
  const terminal = await publish(f, { payload: launchPayload(f, 'after-complete') });
  assert.equal(terminal.outcome, 'worker_owned');
  assert.equal(terminal.job.status, 'complete');
  assert.equal(terminal.job.payload.correlation_id, 'first-correlation');
});

test('only an unclaimed error can be repaired; stop and wrong authority cannot publish', async () => {
  const f = await setup();
  f.intent = await f.create();
  const first = await publish(f);
  await db.query(`update public.morpheuswire_pipeline_jobs set status='error',
    completed_at=now() where id=$1`, [first.job.id]);
  const repaired = await publish(f, { payload: launchPayload(f, 'repair') });
  assert.equal(repaired.outcome, 'published');
  assert.equal(repaired.job.payload.correlation_id, 'repair');
  await db.query(`update public.morpheuswire_pipeline_jobs set status='error',
    cancel_requested=true where id=$1`, [first.job.id]);
  assert.equal((await publish(f)).outcome, 'blocked');
  const still = await db.query(`select status,cancel_requested from public.morpheuswire_pipeline_jobs
    where id=$1`, [first.job.id]);
  assert.equal(still.rows[0].status, 'error');
  assert.equal(still.rows[0].cancel_requested, true);
  await db.query(`update public.morpheuswire_pipeline_jobs set status='queued',
    cancel_requested=false, payload=payload || '{"dead_lettered":true}'::jsonb where id=$1`,
  [first.job.id]);
  const deadLettered = await publish(f);
  assert.equal(deadLettered.outcome, 'blocked');
  assert.equal(deadLettered.job.payload.dead_lettered, true);
  await assert.rejects(publish(f, { owner: randomUUID() }), /owner_mismatch/);
  await assert.rejects(publish(f, { request: randomUUID() }), /intent_mismatch/);
});
