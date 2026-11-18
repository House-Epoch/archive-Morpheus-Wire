// Runtime permits closure: the Studio-shaped composition of the Media owner's
// Higgsfield provider port with Runtime's project provider gateway, against a
// real disposable Postgres. Every outbound provider call must hold a
// media_private.domain_effect_permits row issued under the live owner fence and
// a fresh policy snapshot; every denial must leave the provider untouched.
import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import http from 'node:http';
import postgres from 'postgres';

import { createProjectProviderGateway, insertPolicySnapshot } from '../src/policy/index.mjs';
import { createVaultCredentialResolver } from '../src/adapters/media.mjs';
import { upsertUserConnection } from '../src/security/byo-vault.mjs';
import { siblingRepo, importFrom } from './support/portal.mjs';

const DB_CONFIG = {
  host: process.env.MORPHEUS_PG_HOST || '127.0.0.1',
  port: Number(process.env.MORPHEUS_PG_PORT || 56322),
  database: process.env.MORPHEUS_PG_DATABASE || 'postgres',
  username: process.env.MORPHEUS_PG_USER || 'postgres',
  password: process.env.PGPASSWORD || 'postgres',
  connect_timeout: 5,
};

const LIVE_FLAGS = Object.freeze({
  CANDIDATE_ENGINE_ENABLED: true,
  DARK_LAUNCH: false,
  STORY_ATOM_TWO_STEP_ENABLED: true,
  CALLMESH_ENGINE_ENABLED: true,
  AGENT_SESSION_EXECUTION_ENABLED: true,
  CANDIDATE_PREVIEW_ENABLED: true,
  SHADOW_REPLAY_ENABLED: true,
  CANDIDATE_EMERGENCY_STOP: false,
});

const PREFIX = `permitcomp_${crypto.randomUUID().slice(0, 8)}`;
const OWNER = crypto.randomUUID();
const SECRET = `hf_key_${crypto.randomBytes(12).toString('hex')}`;
const VIDEO = { modelId: 'seedance_2_5', kind: 'video', payload: { prompt: 'Rain crosses the courtyard', duration: 4 } };

function startFakeProvider() {
  const state = { submits: [], mode: 'normal' };
  const server = http.createServer(async (req, res) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    state.submits.push({ path: req.url, auth: req.headers.authorization, idempotencyKey: req.headers['idempotency-key'] });
    if (state.mode === 'fail_500') {
      res.writeHead(502, { 'Content-Type': 'application/json' });
      res.end('{"error":"upstream"}');
      return;
    }
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ request_id: `hfreq_${state.submits.length}`, status: 'queued' }));
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => {
    resolve({ state, baseUrl: `http://127.0.0.1:${server.address().port}`, close: () => new Promise((r) => server.close(r)) });
  }));
}

describe('Runtime permits x Media owner provider port (Studio durable composition)', () => {
  let sql, media, fake, masterKey;

  before(async () => {
    sql = postgres(DB_CONFIG);
    media = await importFrom(siblingRepo('morpheus-media', 'src', 'v2'), 'src', 'v2', 'index.mjs');
    fake = await startFakeProvider();
    masterKey = crypto.randomBytes(32).toString('hex');
    await sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_studio_app');
      await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: OWNER, role: 'authenticated' })}, true)`;
      await upsertUserConnection(tx, { ownerAuthId: OWNER, provider: 'higgsfield_api_key', authMode: 'api_key', plaintextSecret: SECRET, masterKey });
    });
  });

  after(async () => {
    await fake?.close();
    if (!sql) return;
    await sql`DELETE FROM media_private.domain_effect_permits WHERE project_id LIKE ${PREFIX + '%'}`;
    await sql`DELETE FROM media_private.domain_write_fences WHERE project_id LIKE ${PREFIX + '%'}`;
    await sql`DELETE FROM runtime_private.policy_snapshots WHERE project_id LIKE ${PREFIX + '%'}`;
    await sql`DELETE FROM studio_private.user_connections WHERE owner_auth_id = ${OWNER}::uuid`;
    await sql.end();
  });

  // Mirrors cloud-studio/studio/v2-media-host.mjs: the owner grant comes from the
  // Media store's live fence; the project binds per call.
  async function compose(projectId, { flags = LIVE_FLAGS, mode = 'authoritative', snapshot = true, fence = true, callerImpl = 'candidate' } = {}) {
    // Studio's default MORPHEUS_MEDIA_IMPLEMENTATION is 'candidate'.
    const store = media.createMediaStore({ sql, callerImpl });
    const ctx = { projectId, ownerAuthId: OWNER, principalId: OWNER };
    if (fence) await store.ensureWriteFence(ctx, { epoch: 1, storeGeneration: 1 });
    if (snapshot) await insertPolicySnapshot(sql, { projectId, ownerAuthId: OWNER, policyRevision: 1, flags, executionMode: mode });
    const gateway = createProjectProviderGateway({
      sql,
      readGrant: (entry) => store.getWriteContext({ ownerAuthId: entry.ownerAuthId, principalId: entry.ownerAuthId, projectId: entry.projectId }),
    });
    const port = media.createHiggsfieldProviderPort({
      resolveCredential: createVaultCredentialResolver({ sql, masterKey }),
      apiBaseUrl: fake.baseUrl,
      runProviderEffect: (entry) => gateway({ ...entry, projectId, jobId: `job_${entry.requestId}` }),
    });
    return { store, ctx, port };
  }

  const submit = (port, requestId) => port.submitJob({ ownerAuthId: OWNER, connection: { provider: 'higgsfield_api_key' }, requestId, ...VIDEO });
  const permits = (projectId) => sql`SELECT status, boundary_id, owner_epoch, dispatcher_gen FROM media_private.domain_effect_permits WHERE project_id = ${projectId} ORDER BY created_at`;

  it('admits a fenced, policy-fresh submit: one permit reaches submitted and exactly one provider call is made with the vault key', async () => {
    const projectId = `${PREFIX}_ok`;
    const { port } = await compose(projectId);
    const before = fake.state.submits.length;
    const res = await submit(port, 'req_ok_1');
    assert.equal(res.status, 'submitted', JSON.stringify(res));
    assert.match(res.providerJobId, /^hfreq_/);
    assert.ok(res.permitId);
    assert.equal(fake.state.submits.length - before, 1);
    assert.equal(fake.state.submits.at(-1).auth, `Key ${SECRET}`);
    const rows = await permits(projectId);
    assert.deepEqual(rows.map((r) => [r.status, r.boundary_id, Number(r.owner_epoch), Number(r.dispatcher_gen)]), [['submitted', 'media.primary', 1, 1]]);
  });

  it('denies without an enrolled policy snapshot and never reaches the provider', async () => {
    const projectId = `${PREFIX}_nosnap`;
    const { port } = await compose(projectId, { snapshot: false });
    const before = fake.state.submits.length;
    const res = await submit(port, 'req_nosnap');
    assert.equal(res.status, 'rejected');
    assert.equal(res.code, 'provider_dispatch_not_enrolled');
    assert.equal(fake.state.submits.length, before);
    assert.equal((await permits(projectId)).length, 0);
  });

  it('denies under CANDIDATE_EMERGENCY_STOP and under DARK_LAUNCH without any outbound call', async () => {
    for (const [name, flags] of [['estop', { ...LIVE_FLAGS, CANDIDATE_EMERGENCY_STOP: true }], ['dark', { ...LIVE_FLAGS, DARK_LAUNCH: true }]]) {
      const projectId = `${PREFIX}_${name}`;
      const { port } = await compose(projectId, { flags });
      const before = fake.state.submits.length;
      const res = await submit(port, `req_${name}`);
      assert.equal(res.status, 'rejected', `${name}: ${JSON.stringify(res)}`);
      assert.ok(res.code && res.code !== 'runtime_effect_gateway_unavailable', `${name}: ${res.code}`);
      assert.equal(fake.state.submits.length, before, `${name} must not reach the provider`);
      for (const row of await permits(projectId)) assert.notEqual(row.status, 'submitted');
    }
  });

  it('denies when the Media owner fence is missing or retired, before any permit or outbound call', async () => {
    const missing = `${PREFIX}_nofence`;
    const a = await compose(missing, { fence: false });
    const before = fake.state.submits.length;
    const r1 = await submit(a.port, 'req_nofence');
    assert.equal(r1.status, 'rejected');
    assert.equal(r1.code, 'provider_dispatch_admission_unavailable');

    const retired = `${PREFIX}_retired`;
    const b = await compose(retired);
    await b.store.ensureWriteFence(b.ctx, { activeImplementation: 'v2_primary', epoch: 2, storeGeneration: 2 });
    const r2 = await submit(b.port, 'req_retired');
    assert.equal(r2.status, 'rejected');
    assert.equal(r2.code, 'stale_authority_epoch');
    assert.equal(fake.state.submits.length, before);
    assert.equal((await permits(missing)).length + (await permits(retired)).length, 0);
  });

  it('a 5xx provider answer leaves the permit dispatch_uncertain and is never retried by the gateway', async () => {
    const projectId = `${PREFIX}_uncertain`;
    const { port } = await compose(projectId);
    fake.state.mode = 'fail_500';
    try {
      const before = fake.state.submits.length;
      const res = await submit(port, 'req_uncertain');
      assert.equal(res.status, 'dispatch_uncertain', JSON.stringify(res));
      assert.equal(typeof res.uncertaintyReason, 'string', 'owner must receive a reconcile reason it can persist');
      assert.equal(fake.state.submits.length - before, 1);
      assert.deepEqual((await permits(projectId)).map((r) => r.status), ['dispatch_uncertain']);
    } finally {
      fake.state.mode = 'normal';
    }
  });

  it('two projects of one owner stay isolated: a stop on one does not block the other', async () => {
    const stopped = `${PREFIX}_iso_stop`;
    const live = `${PREFIX}_iso_live`;
    const s = await compose(stopped, { flags: { ...LIVE_FLAGS, CANDIDATE_EMERGENCY_STOP: true } });
    const l = await compose(live);
    const [rs, rl] = await Promise.all([submit(s.port, 'req_iso_s'), submit(l.port, 'req_iso_l')]);
    assert.equal(rs.status, 'rejected');
    assert.equal(rl.status, 'submitted', JSON.stringify(rl));
    assert.equal((await permits(stopped)).filter((r) => r.status === 'submitted').length, 0);
    assert.deepEqual((await permits(live)).map((r) => r.status), ['submitted']);
  });

  it('a non-candidate owner (MORPHEUS_MEDIA_IMPLEMENTATION=v2_primary) is denied with an explicit lane code, not a generic policy failure', async () => {
    const projectId = `${PREFIX}_v2primary`;
    const { port } = await compose(projectId, { callerImpl: 'v2_primary' });
    const before = fake.state.submits.length;
    const res = await submit(port, 'req_v2primary');
    assert.equal(res.status, 'rejected');
    assert.equal(res.code, 'provider_dispatch_requires_candidate_owner');
    assert.equal(fake.state.submits.length, before);
    assert.equal((await permits(projectId)).length, 0);
  });

  it('a transport failure after send started is reported as dispatch_uncertain with a reason, permit retained', async () => {
    const projectId = `${PREFIX}_transport`;
    const store = media.createMediaStore({ sql, callerImpl: 'candidate' });
    const ctx = { projectId, ownerAuthId: OWNER, principalId: OWNER };
    await store.ensureWriteFence(ctx, { epoch: 1, storeGeneration: 1 });
    await insertPolicySnapshot(sql, { projectId, ownerAuthId: OWNER, policyRevision: 1, flags: LIVE_FLAGS, executionMode: 'authoritative' });
    const gateway = createProjectProviderGateway({ sql, readGrant: (e) => store.getWriteContext({ ownerAuthId: e.ownerAuthId, principalId: e.ownerAuthId, projectId: e.projectId }) });
    let calls = 0;
    const port = media.createHiggsfieldProviderPort({
      resolveCredential: createVaultCredentialResolver({ sql, masterKey }),
      apiBaseUrl: fake.baseUrl,
      fetchImpl: async () => { calls++; throw new TypeError('socket hang up'); },
      runProviderEffect: (entry) => gateway({ ...entry, projectId, jobId: `job_${entry.requestId}` }),
    });
    const res = await submit(port, 'req_transport');
    assert.equal(res.status, 'dispatch_uncertain', JSON.stringify(res));
    assert.equal(typeof res.uncertaintyReason, 'string');
    assert.equal(calls, 1);
    assert.deepEqual((await permits(projectId)).map((r) => r.status), ['dispatch_uncertain']);
  });
});
