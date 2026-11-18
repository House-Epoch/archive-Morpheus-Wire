/**
 * T-20 canary fence/rollback tests. Hosted qualification requires an explicit
 * opt-in. Historical media receipt inspection verifies artifact integrity only.
 */
import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import postgres from 'postgres';

import {
  DEFAULT_POLICY_FLAGS,
  createEffectGateway,
  evaluateEffectPolicy,
  fetchLatestPolicySnapshot,
  insertPolicySnapshot,
  createProjectProviderGateway,
} from '../src/policy/index.mjs';
import { upsertUserConnection } from '../src/security/byo-vault.mjs';
import { createVaultCredentialResolver } from '../src/adapters/media.mjs';
import {
  BACKUP_DIR,
  loadCredentialsInMemory,
  querySupabaseManagementApi,
  readSupabaseCliTokenInMemory,
} from '../scripts/r0-r3-cutover.mjs';

import { RUNTIME_ROOT, PORTAL_ROOT } from './support/portal.mjs';

function loadMediaModule(...segments) {
  const repoPath = path.join(RUNTIME_ROOT, '..', 'morpheus-media', ...segments);
  const abs = fs.existsSync(repoPath)
    ? repoPath
    : path.join(PORTAL_ROOT, 'Worktrees', 'morpheus-v2-morpheus-media', ...segments);
  return import(pathToFileURL(abs).href);
}

const LOCAL_DB_CONFIG = {
  host: process.env.MORPHEUS_PG_HOST || '127.0.0.1',
  port: Number(process.env.MORPHEUS_PG_PORT || 56322),
  database: process.env.MORPHEUS_PG_DATABASE || 'postgres',
  username: process.env.MORPHEUS_PG_USER || 'postgres',
  password: process.env.PGPASSWORD || 'postgres',
  connect_timeout: 10,
};

const MW_REF = 'kvxxkubbdhexasypmvil';
const MW_POOLER_HOST = 'aws-0-us-west-1.pooler.supabase.com';
const SPATIAL_REF = 'iozeexkqizcefbaxrdyl';
const R0_MANIFEST_PATH = path.join(BACKUP_DIR, 'R0-MANIFEST.json');
const EXPERIMENTS_DIR = process.env.MORPHEUS_HISTORICAL_QUAL_DIR ||
  path.join(PORTAL_ROOT, 'domains', 'business', 'Projects', 'MorpheusWire', 'Experiments', '2026-11-17-t20-canary-live-qual');

const SEEDED_OWNER_AUTH_ID = '00000000-0000-4000-8000-000000000001';
const SEEDED_PROJECT_ID = 'proj_r3_staging_baseline';

const CANARY_PROJECT_ID = 'proj_t20_canary_01';
const CONTROL_PROJECT_ID = 'proj_t20_control_01';
const USER_CANARY = '33333333-3333-4333-8333-333333333333';
const USER_LIVE = '44444444-4444-4444-8444-444444444444';

const RUN_HOSTED_QUALIFICATION = process.env.MORPHEUS_RUN_HOSTED_QUALIFICATION === '1';

const LIVE_ALL_FLAGS = Object.freeze({
  CANDIDATE_ENGINE_ENABLED: true,
  DARK_LAUNCH: false,
  STORY_ATOM_TWO_STEP_ENABLED: true,
  CALLMESH_ENGINE_ENABLED: true,
  AGENT_SESSION_EXECUTION_ENABLED: true,
  CANDIDATE_PREVIEW_ENABLED: true,
  SHADOW_REPLAY_ENABLED: true,
  CANDIDATE_EMERGENCY_STOP: false,
});

function makePolicyCtx(mode = 'authoritative', overrides = {}) {
  return {
    lane: 'candidate',
    mode,
    contractsCompatible: true,
    desiredRoute: 'candidate',
    domainActiveImplementation: 'candidate',
    pinnedAuthorityEpoch: 2,
    domainActiveEpoch: 2,
    claimedWorkerFence: 10,
    currentWorkerFence: 10,
    claimedWorker: 't20-canary-worker',
    currentWorker: 't20-canary-worker',
    actorAuthorized: true,
    providerAuthorized: true,
    storeClass: mode === 'authoritative' ? 'authoritative' : 'sandbox',
    providerTransport: mode === 'authoritative' ? 'gateway' : 'fixture',
    ...overrides,
  };
}

async function setRoleAndJwt(tx, roleName, subUuid) {
  await tx.unsafe(`SET LOCAL ROLE ${roleName}`);
  const claimsJson = JSON.stringify({ sub: subUuid, role: 'authenticated' });
  await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
}

async function cleanupT20Rows(conn) {
  if (!conn) return;
  const projList = [CANARY_PROJECT_ID, CONTROL_PROJECT_ID];
  await conn`DELETE FROM media_private.domain_effect_permits WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM media_private.domain_outbox WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM media_private.domain_command_receipts WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM media_private.domain_write_fences WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM media_private.assets WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM story_private.cards WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM story_private.domain_write_fences WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM story_private.projects WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM runtime_private.test_credit_guard WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM runtime_private.policy_snapshots WHERE project_id = ANY(${projList}) OR project_id LIKE 't20_%'`;
  await conn`DELETE FROM studio_private.user_connections WHERE owner_auth_id IN (${USER_CANARY}::uuid, ${USER_LIVE}::uuid)`;
}

async function restoreHostedFailClosed(hostedConn) {
  if (!hostedConn) return;
  await cleanupT20Rows(hostedConn);
  const seeded = await fetchLatestPolicySnapshot(hostedConn, {
    projectId: SEEDED_PROJECT_ID,
    ownerAuthId: SEEDED_OWNER_AUTH_ID,
  });
  if (
    !seeded ||
    seeded.flags.DARK_LAUNCH !== true ||
    seeded.flags.CANDIDATE_EMERGENCY_STOP !== true ||
    seeded.flags.CANDIDATE_ENGINE_ENABLED !== false
  ) {
    await insertPolicySnapshot(hostedConn, {
      snapshotId: `ps_r3_restore_${Date.now()}`,
      projectId: SEEDED_PROJECT_ID,
      ownerAuthId: SEEDED_OWNER_AUTH_ID,
      policyRevision: (seeded?.policyRevision ?? 1) + 1,
      flags: DEFAULT_POLICY_FLAGS,
      executionMode: 'shadow',
    });
  }
}

function startLocalSseMcpServer() {
  const state = {
    requests: [],
    jobs: new Map(),
  };

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const raw = Buffer.concat(chunks).toString('utf8');
    const body = raw ? JSON.parse(raw) : null;

    if (req.method === 'GET' && url.pathname === '/mcp') {
      res.writeHead(405);
      res.end();
      return;
    }
    if (req.method === 'POST' && url.pathname === '/mcp') {
      const accept = String(req.headers.accept || '');
      const protoVer = String(req.headers['mcp-protocol-version'] || '');
      const toolName = body?.params?.name;
      const args = body?.params?.arguments ?? {};
      state.requests.push({ toolName, args, accept, protoVer });

      if (!accept.includes('text/event-stream') || (body.method !== 'initialize' && protoVer !== '2025-06-18')) {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'missing_streamable_http_headers' }));
        return;
      }

      const sendSse = (rpcPayload) => {
        res.writeHead(200, { 'Content-Type': 'text/event-stream' });
        res.end(`event: message\ndata: ${JSON.stringify(rpcPayload)}\n\n`);
      };
      if (body.method === 'initialize') {
        sendSse({ jsonrpc: '2.0', id: body.id, result: {
          protocolVersion: '2025-06-18',
          capabilities: { tools: {} },
          serverInfo: { name: 'recording-higgsfield', version: '1.0.0' },
        } });
        return;
      }
      if (body.method === 'notifications/initialized') {
        res.writeHead(202);
        res.end();
        return;
      }

      if (toolName === 'media_import_url') {
        sendSse({
          jsonrpc: '2.0',
          id: body.id,
          result: {
            content: [{
              type: 'text',
              text: JSON.stringify({ media_id: 'hfp_abcdef0123456789abcdef0123456789', type: args.type || 'image' }),
            }],
          },
        });
        return;
      }

      if (toolName === 'generate_image' || toolName === 'generate_audio' || toolName === 'generate_video') {
        const jobId = `mcp_${toolName}_${crypto.randomUUID().slice(0, 8)}`;
        state.jobs.set(jobId, { jobId, toolName, status: 'completed' });
        sendSse({
          jsonrpc: '2.0',
          id: body.id,
          result: { content: [{ type: 'text', text: JSON.stringify({ job_id: jobId, status: 'queued' }) }] },
        });
        return;
      }

      if (toolName === 'jobs_wait') {
        const j = args.jobs?.[0] ?? {};
        const rec = state.jobs.get(j.job_id);
        sendSse({
          jsonrpc: '2.0',
          id: body.id,
          result: {
            content: [{
              type: 'text',
              text: JSON.stringify({
                jobs: [{
                  index: 0,
                  job_id: j.job_id,
                  status: rec ? rec.status : 'not_found',
                  results: rec ? [{ url: `${state.baseUrl}/mcp-out/${j.job_id}.bin`, mime_type: 'application/octet-stream' }] : [],
                }],
              }),
            }],
          },
        });
        return;
      }
    }

    res.writeHead(404);
    res.end();
  });

  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      state.baseUrl = `http://127.0.0.1:${addr.port}`;
      resolve({
        state,
        mcpUrl: `${state.baseUrl}/mcp`,
        close: () => new Promise((r) => server.close(r)),
      });
    });
  });
}

async function runCanaryQualificationOnDb(conn, envLabel, { isHosted = false } = {}) {
  await cleanupT20Rows(conn);

  try {
    // 1. Keep global/other projects fail-closed (DARK_LAUNCH=true)
    const controlSnap = await insertPolicySnapshot(conn, {
      snapshotId: `ps_${envLabel}_control_${Date.now()}`,
      projectId: CONTROL_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      policyRevision: 1,
      flags: DEFAULT_POLICY_FLAGS,
      executionMode: 'offline',
    });
    const controlEval = evaluateEffectPolicy({
      pinnedSnapshot: controlSnap,
      liveSnapshot: controlSnap,
      context: makePolicyCtx('authoritative'),
      effectKind: 'providerCall',
      nowMs: Date.now(),
    });
    assert.equal(controlEval.allowed, false, `${envLabel}: control project must remain fail-closed`);
    assert.equal(controlEval.wireContract.policySnapshot.DARK_LAUNCH, true);

    if (isHosted) {
      const seeded = await fetchLatestPolicySnapshot(conn, {
        projectId: SEEDED_PROJECT_ID,
        ownerAuthId: SEEDED_OWNER_AUTH_ID,
      });
      assert.ok(seeded, 'Hosted seeded baseline snapshot must exist');
      assert.equal(seeded.flags.DARK_LAUNCH, true);
      assert.equal(seeded.flags.CANDIDATE_EMERGENCY_STOP, true);
      assert.equal(seeded.flags.CANDIDATE_ENGINE_ENABLED, false);
    }

    // 2. Enroll dedicated canary cohort proj_t20_canary_01 (DARK_LAUNCH=false, CANDIDATE_ENGINE_ENABLED=true, fence epoch E=1->E=2)
    await conn.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_CANARY);
      await tx`
        INSERT INTO story_private.projects (project_id, owner_auth_id, title)
        VALUES (${CANARY_PROJECT_ID}, ${USER_CANARY}::uuid, 'T20 Canary Cohort Project')
      `;
      await tx`
        INSERT INTO story_private.domain_write_fences (
          project_id, owner_auth_id, boundary_id, active_implementation, store_generation, epoch, lifecycle_state
        ) VALUES (
          ${CANARY_PROJECT_ID}, ${USER_CANARY}::uuid, 'story', 'candidate', 1, 2, 'active'
        )
      `;
    });

    await conn.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_media_app', USER_CANARY);
      await tx`
        INSERT INTO media_private.domain_write_fences (
          project_id, owner_auth_id, boundary_id, active_implementation, store_generation, epoch, lifecycle_state
        ) VALUES (
          ${CANARY_PROJECT_ID}, ${USER_CANARY}::uuid, 'media.dispatch', 'candidate', 1, 1, 'active'
        )
      `;
      // Bump epoch E=1 -> E=2
      await tx`
        UPDATE media_private.domain_write_fences
        SET epoch = 2, updated_at = now()
        WHERE project_id = ${CANARY_PROJECT_ID} AND boundary_id = 'media.dispatch'
      `;
      await assert.rejects(
        () => tx.savepoint((sp) => sp`SELECT media_private.assert_domain_writer_epoch(${CANARY_PROJECT_ID}, 'media.dispatch', 'candidate', 1)`),
        (err) => err.code === '40001',
        `${envLabel}: E=1 must reject as stale after bump to E=2`,
      );
      await tx`SELECT media_private.assert_domain_writer_epoch(${CANARY_PROJECT_ID}, 'media.dispatch', 'candidate', 2)`;
    });

    const snapE2 = await insertPolicySnapshot(conn, {
      snapshotId: `ps_${envLabel}_canary_e2_${Date.now()}`,
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      policyRevision: 1,
      flags: LIVE_ALL_FLAGS,
      executionMode: 'authoritative',
    });
    const pinnedE2 = await fetchLatestPolicySnapshot(conn, { projectId: CANARY_PROJECT_ID, ownerAuthId: USER_CANARY });
    assert.equal(pinnedE2.snapshotId, snapE2.snapshotId);

    const canaryEval = evaluateEffectPolicy({
      pinnedSnapshot: pinnedE2,
      liveSnapshot: pinnedE2,
      context: makePolicyCtx('authoritative'),
      effectKind: 'providerCall',
      nowMs: Date.now(),
    });
    assert.equal(canaryEval.allowed, true, `${envLabel}: canary cohort must be admitted`);
    assert.equal(canaryEval.wireContract.policySnapshot.CANARY_ENABLED, true);

    // 3. T39: Multi-worker pause-before-send race on media_private.domain_effect_permits
    const gateway = createEffectGateway({ sql: conn });
    let worker1OutboundCalls = 0;
    let worker2OutboundCalls = 0;
    let worker2Res = null;

    const worker1Res = await gateway.authorizeAndStartEffect({
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      boundaryId: 'media.dispatch',
      jobId: `job_t39_w1_${envLabel}`,
      requestId: `req_t39_w1_${envLabel}`,
      callerImpl: 'candidate',
      expectedEpoch: 2,
      dispatcherGen: 10,
      pinnedSnapshot: pinnedE2,
      context: makePolicyCtx('authoritative', { pinnedAuthorityEpoch: 2, domainActiveEpoch: 2 }),
      onBeforeDispatch: async () => {
        // Concurrent emergency stop + fence epoch bump E=2 -> E=3
        await insertPolicySnapshot(conn, {
          snapshotId: `ps_${envLabel}_canary_stop_${Date.now()}`,
          projectId: CANARY_PROJECT_ID,
          ownerAuthId: USER_CANARY,
          policyRevision: 2,
          flags: { ...LIVE_ALL_FLAGS, CANDIDATE_EMERGENCY_STOP: true },
          executionMode: 'authoritative',
        });
        await conn.begin(async (tx) => {
          await setRoleAndJwt(tx, 'role_media_app', USER_CANARY);
          await tx`
            UPDATE media_private.domain_write_fences
            SET epoch = 3, updated_at = now()
            WHERE project_id = ${CANARY_PROJECT_ID} AND boundary_id = 'media.dispatch'
          `;
        });
        worker2Res = await gateway.authorizeAndStartEffect({
          projectId: CANARY_PROJECT_ID,
          ownerAuthId: USER_CANARY,
          boundaryId: 'media.dispatch',
          jobId: `job_t39_w2_${envLabel}`,
          requestId: `req_t39_w2_${envLabel}`,
          callerImpl: 'candidate',
          expectedEpoch: 2,
          dispatcherGen: 10,
          pinnedSnapshot: pinnedE2,
          context: makePolicyCtx('authoritative', { pinnedAuthorityEpoch: 2, domainActiveEpoch: 2 }),
          executeOutboundEffect: async () => {
            worker2OutboundCalls += 1;
            return { providerRequestId: 'never' };
          },
        });
      },
      executeOutboundEffect: async () => {
        worker1OutboundCalls += 1;
        return { providerRequestId: 'never' };
      },
    });

    assert.equal(worker1Res.allowed, false);
    assert.equal(worker1Res.status, 'revoked_unsent');
    assert.equal(worker1OutboundCalls, 0, `${envLabel}: unsent permit revoked before outbound HTTP`);
    assert.equal(worker2Res.allowed, false);
    assert.equal(worker2OutboundCalls, 0, `${envLabel}: concurrent worker 2 denied with zero sends`);

    // Verify already-dispatched in-flight permit transitions to dispatch_uncertain & reconciles cleanly
    await insertPolicySnapshot(conn, {
      snapshotId: `ps_${envLabel}_canary_e3_${Date.now()}`,
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      policyRevision: 3,
      flags: LIVE_ALL_FLAGS,
      executionMode: 'authoritative',
    });
    const pinnedE3 = await fetchLatestPolicySnapshot(conn, { projectId: CANARY_PROJECT_ID, ownerAuthId: USER_CANARY });
    let inflightCalls = 0;
    const inflightRes = await gateway.authorizeAndStartEffect({
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      boundaryId: 'media.dispatch',
      jobId: `job_t39_inflight_${envLabel}`,
      requestId: `req_t39_inflight_${envLabel}`,
      callerImpl: 'candidate',
      expectedEpoch: 3,
      dispatcherGen: 11,
      pinnedSnapshot: pinnedE3,
      context: makePolicyCtx('authoritative', { pinnedAuthorityEpoch: 3, domainActiveEpoch: 3 }),
      executeOutboundEffect: async () => {
        inflightCalls += 1;
        throw new Error('simulated_network_drop_after_send');
      },
    });
    assert.equal(inflightCalls, 1);
    assert.equal(inflightRes.status, 'dispatch_uncertain');
    assert.equal(inflightRes.permit.status, 'dispatch_uncertain');

    const reconciled = await gateway.reconcileUncertainPermit({
      ownerAuthId: USER_CANARY,
      permitId: inflightRes.permit.permit_id,
      resolvedStatus: 'submitted',
    });
    assert.equal(reconciled.status, 'submitted');

    // 4. T37: Forward data-preserving rollback (E=3 -> E=4 retains accepted canary cards & assets)
    const cardId = `card_t20_${envLabel}`;
    const assetId = `ast_t20_${envLabel}`;
    await conn.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_CANARY);
      await tx`
        UPDATE story_private.domain_write_fences
        SET epoch = 3, updated_at = now()
        WHERE project_id = ${CANARY_PROJECT_ID} AND boundary_id = 'story'
      `;
      await tx`SELECT story_private.assert_domain_writer_epoch(${CANARY_PROJECT_ID}, 'story', 'candidate', 3)`;
      await tx`
        INSERT INTO story_private.cards (card_id, project_id, card_type, natural_key, facets, authorship, revision)
        VALUES (${cardId}, ${CANARY_PROJECT_ID}, 'scene', 'canary_scene_1', '{"title":"Canary Scene"}'::jsonb, 'authored', 1)
      `;
    });
    await conn.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_media_app', USER_CANARY);
      await tx`SELECT media_private.assert_domain_writer_epoch(${CANARY_PROJECT_ID}, 'media.dispatch', 'candidate', 3)`;
      await tx`
        INSERT INTO media_private.assets (asset_id, project_id, owner_auth_id, asset_role, bucket_id, object_path, sha256, mime_type, byte_size)
        VALUES (${assetId}, ${CANARY_PROJECT_ID}, ${USER_CANARY}::uuid, 'CleanOriginal', 'morpheus-assets', ${`${CANARY_PROJECT_ID}/canary.png`}, ${'a'.repeat(64)}, 'image/png', 1024)
      `;
    });

    // Roll forward E=3 -> E=4 to v2_primary + fail-closed policy
    await conn.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_story_app', USER_CANARY);
      await tx`
        UPDATE story_private.domain_write_fences
        SET active_implementation = 'v2_primary', epoch = 4, updated_at = now()
        WHERE project_id = ${CANARY_PROJECT_ID} AND boundary_id = 'story'
      `;
      await assert.rejects(
        () => tx.savepoint((sp) => sp`SELECT story_private.assert_domain_writer_epoch(${CANARY_PROJECT_ID}, 'story', 'candidate', 3)`),
        (err) => err.code === '40001',
      );
      await tx`SELECT story_private.assert_domain_writer_epoch(${CANARY_PROJECT_ID}, 'story', 'v2_primary', 4)`;
      const retainedCards = await tx`SELECT card_id, facets FROM story_private.cards WHERE project_id = ${CANARY_PROJECT_ID}`;
      assert.equal(retainedCards.length, 1);
      assert.equal(retainedCards[0].card_id, cardId);
    });
    await conn.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_media_app', USER_CANARY);
      await tx`
        UPDATE media_private.domain_write_fences
        SET active_implementation = 'v2_primary', epoch = 4, updated_at = now()
        WHERE project_id = ${CANARY_PROJECT_ID} AND boundary_id = 'media.dispatch'
      `;
      const retainedAssets = await tx`SELECT asset_id, sha256 FROM media_private.assets WHERE project_id = ${CANARY_PROJECT_ID}`;
      assert.equal(retainedAssets.length, 1);
      assert.equal(retainedAssets[0].asset_id, assetId);
    });
    await insertPolicySnapshot(conn, {
      snapshotId: `ps_${envLabel}_rollback_e4_${Date.now()}`,
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      policyRevision: 4,
      flags: DEFAULT_POLICY_FLAGS,
      executionMode: 'offline',
    });

    // 5. T40: <2000ms live emergency-stop cutoff
    await conn.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_media_app', USER_CANARY);
      await tx`
        UPDATE media_private.domain_write_fences
        SET active_implementation = 'candidate', epoch = 5, updated_at = now()
        WHERE project_id = ${CANARY_PROJECT_ID} AND boundary_id = 'media.dispatch'
      `;
    });
    await insertPolicySnapshot(conn, {
      snapshotId: `ps_${envLabel}_t40_arm_${Date.now()}`,
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      policyRevision: 5,
      flags: LIVE_ALL_FLAGS,
      executionMode: 'authoritative',
    });
    const pinnedT40 = await fetchLatestPolicySnapshot(conn, { projectId: CANARY_PROJECT_ID, ownerAuthId: USER_CANARY });

    // Seed an issued permit in dispatcherGen 12
    await conn.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_media_app', USER_CANARY);
      await tx`
        INSERT INTO media_private.domain_effect_permits (
          permit_id, project_id, owner_auth_id, boundary_id, job_id, attempt_id, owner_epoch, dispatcher_gen, request_id, status
        ) VALUES (
          ${crypto.randomUUID()}::uuid, ${CANARY_PROJECT_ID}, ${USER_CANARY}::uuid, 'media.dispatch',
          ${`job_t40_${envLabel}`}, ${crypto.randomUUID()}::uuid, 5, 12, ${`req_t40_${envLabel}`}, 'issued'
        )
      `;
    });

    const t0 = performance.now();
    await insertPolicySnapshot(conn, {
      snapshotId: `ps_${envLabel}_t40_stop_${Date.now()}`,
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      policyRevision: 6,
      flags: { ...LIVE_ALL_FLAGS, CANDIDATE_EMERGENCY_STOP: true },
      executionMode: 'authoritative',
    });
    const quiesceReport = await gateway.quiesceDispatcherGeneration({
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      boundaryId: 'media.dispatch',
      dispatcherGen: 12,
    });
    const deniedAfterStop = await gateway.authorizeAndStartEffect({
      projectId: CANARY_PROJECT_ID,
      ownerAuthId: USER_CANARY,
      boundaryId: 'media.dispatch',
      jobId: `job_t40_blocked_${envLabel}`,
      requestId: `req_t40_blocked_${envLabel}`,
      callerImpl: 'candidate',
      expectedEpoch: 5,
      dispatcherGen: 13,
      pinnedSnapshot: pinnedT40,
      context: makePolicyCtx('authoritative', { pinnedAuthorityEpoch: 5, domainActiveEpoch: 5 }),
      executeOutboundEffect: async () => ({ providerRequestId: 'never' }),
    });
    const emergencyStopLatencyMs = Math.round(performance.now() - t0);

    assert.equal(quiesceReport.quiesced, true);
    assert.equal(quiesceReport.revokedCount, 1);
    assert.equal(quiesceReport.barrierSatisfied, true);
    assert.equal(deniedAfterStop.allowed, false);
    assert.equal(deniedAfterStop.denialCode, 'emergency_stop');
    assert.ok(
      emergencyStopLatencyMs < 2000,
      `${envLabel}: T40 emergency-stop cutoff exceeded 2000ms (${emergencyStopLatencyMs}ms)`,
    );

    return {
      env: envLabel,
      emergencyStopLatencyMs,
      quiescedRevoked: quiesceReport.revokedCount,
    };
  } finally {
    if (isHosted) {
      await restoreHostedFailClosed(conn);
    } else {
      await cleanupT20Rows(conn);
    }
  }
}

describe('Wave 5 T-20: Canary Cohort, T39 Permit Race, T37 Rollback, T40 Emergency Stop & Bounded Live Higgsfield Qualification', () => {
  let localSql;
  let hostedSql;
  let mcpServer;

  before(async () => {
    localSql = postgres(LOCAL_DB_CONFIG);
    const [{ ok: okLocal }] = await localSql`SELECT 1 AS ok`;
    assert.equal(okLocal, 1);

    if (RUN_HOSTED_QUALIFICATION) {
      const creds = loadCredentialsInMemory();
      hostedSql = postgres({
        host: MW_POOLER_HOST,
        port: 5432,
        database: 'postgres',
        username: `postgres.${MW_REF}`,
        password: creds.mwDbPassword,
        ssl: 'require',
        connect_timeout: 15,
        max: 1,
      });
      const [{ ok: okHosted }] = await hostedSql`SELECT 1 AS ok`;
      assert.equal(okHosted, 1);
    }

    mcpServer = await startLocalSseMcpServer();
  });

  after(async () => {
    if (mcpServer) await mcpServer.close().catch(() => {});
    await cleanupT20Rows(localSql).catch(() => {});
    await restoreHostedFailClosed(hostedSql).catch(() => {});
    if (localSql) await localSql.end({ timeout: 2 }).catch(() => {});
    if (hostedSql) await hostedSql.end({ timeout: 2 }).catch(() => {});
  });

  it('Part A.1: Configured local Postgres canary cohort, T39 permit race, T37 rollback & T40 <2000ms emergency stop', async () => {
    const res = await runCanaryQualificationOnDb(localSql, 'local', { isHosted: false });
    assert.ok(res.emergencyStopLatencyMs < 2000);
  });

  it('Part A.2: Hosted kvxxkubbdhexasypmvil canary cohort, T39 permit race, T37 rollback, T40 <2000ms stop & mandatory fail-closed restore', { skip: !RUN_HOSTED_QUALIFICATION }, async () => {
    const res = await runCanaryQualificationOnDb(hostedSql, 'hosted', { isHosted: true });
    assert.ok(res.emergencyStopLatencyMs < 2000);

    // Explicit post-test hosted fail-closed parity check
    const postHosted = await fetchLatestPolicySnapshot(hostedSql, {
      projectId: SEEDED_PROJECT_ID,
      ownerAuthId: SEEDED_OWNER_AUTH_ID,
    });
    assert.ok(postHosted, 'Hosted baseline snapshot must remain intact');
    assert.equal(postHosted.flags.DARK_LAUNCH, true);
    assert.equal(postHosted.flags.CANDIDATE_EMERGENCY_STOP, true);
    assert.equal(postHosted.flags.CANDIDATE_ENGINE_ENABLED, false);
  });

  it('Part A.3: SpatialLang (iozeexkqizcefbaxrdyl) remains 100% untouched (20 tables) & hosted kvxxkubbdhexasypmvil has zero leftover t20 rows', { skip: !RUN_HOSTED_QUALIFICATION }, async () => {
    assert.ok(fs.existsSync(R0_MANIFEST_PATH), 'R0-MANIFEST.json must exist');
    const r0 = JSON.parse(fs.readFileSync(R0_MANIFEST_PATH, 'utf8'));
    assert.equal(r0.r0_verified, true);
    assert.equal(r0.spatiallang.mutated, false);

    const token = readSupabaseCliTokenInMemory();
    const tables = await querySupabaseManagementApi(
      SPATIAL_REF,
      token,
      `SELECT table_name FROM information_schema.tables
       WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
       ORDER BY table_name;`,
    );
    assert.equal(tables.length, 20);
    assert.deepEqual(
      tables.map((t) => t.table_name),
      Object.keys(r0.spatiallang.row_counts).sort(),
    );

    const leftoverHosted = await hostedSql`
      SELECT count(*)::int AS cnt FROM runtime_private.policy_snapshots
      WHERE project_id IN (${CANARY_PROJECT_ID}, ${CONTROL_PROJECT_ID})
    `;
    assert.equal(leftoverHosted[0].cnt, 0);
  });

  it('Part B.1: Local StreamableHTTP SSE MCP connector conformance (generate_image, generate_audio, generate_video, media_import_url, jobs_wait)', async () => {
    const { createHiggsfieldProviderPort, createMediaStore } = await loadMediaModule('src', 'v2', 'index.mjs');
    // Studio-shaped composition: provider calls only through Runtime's permit gateway.
    const b1Project = `t20_b1_${crypto.randomUUID().slice(0, 8)}`;
    const b1Store = createMediaStore({ sql: localSql, callerImpl: 'candidate' });
    await b1Store.ensureWriteFence({ projectId: b1Project, ownerAuthId: USER_LIVE, principalId: USER_LIVE }, { epoch: 1, storeGeneration: 1 });
    await insertPolicySnapshot(localSql, {
      projectId: b1Project, ownerAuthId: USER_LIVE, policyRevision: 1, executionMode: 'authoritative',
      flags: { ...DEFAULT_POLICY_FLAGS, CANDIDATE_ENGINE_ENABLED: true, DARK_LAUNCH: false, CANDIDATE_EMERGENCY_STOP: false },
    });
    const b1Gateway = createProjectProviderGateway({
      sql: localSql,
      readGrant: (e) => b1Store.getWriteContext({ ownerAuthId: e.ownerAuthId, principalId: e.ownerAuthId, projectId: e.projectId }),
    });
    const masterKey = crypto.randomBytes(32).toString('hex');
    const dummyToken = 'oauth_connector_local_sse_token_001';

    await localSql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_studio_app', USER_LIVE);
      await upsertUserConnection(tx, {
        ownerAuthId: USER_LIVE,
        provider: 'higgsfield_connector',
        authMode: 'oauth_connector',
        plaintextSecret: dummyToken,
        masterKey,
      });
    });

    const provider = createHiggsfieldProviderPort({
      resolveCredential: createVaultCredentialResolver({ sql: localSql, masterKey }),
      connectorMcpUrl: mcpServer.mcpUrl,
      runProviderEffect: (entry) => b1Gateway({ ...entry, projectId: b1Project }),
    });

    const imgSub = await provider.submitJob({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_connector' },
      requestId: 'req_sse_img',
      modelId: 'nano_banana_2_1',
      kind: 'image',
      payload: { prompt: 'Studio portrait', aspect_ratio: '16:9' },
    });
    assert.equal(imgSub.status, 'submitted');

    const ttsSub = await provider.submitJob({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_connector' },
      requestId: 'req_sse_tts',
      modelId: 'text2speech_v2',
      kind: 'tts',
      payload: { text: 'Hold the gate until dawn.', voice_type: 'preset', voice_id: 'preset_warm' },
    });
    assert.equal(ttsSub.status, 'submitted');
    const ttsReq = mcpServer.state.requests.find((r) => r.toolName === 'generate_audio');
    assert.ok(ttsReq, 'TTS on connector MUST call generate_audio');
    assert.equal(ttsReq.args.params.model, 'text2speech_v2');
    assert.equal(ttsReq.args.params.variant, 'elevenlabs');
    assert.equal(ttsReq.args.params.voice_type, 'preset');

    const vidSub = await provider.submitJob({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_connector' },
      requestId: 'req_sse_vid',
      modelId: 'seedance_2_5',
      kind: 'video',
      payload: { prompt: 'Rain falls across the courtyard', duration: 4 },
    });
    assert.equal(vidSub.status, 'submitted');

    const impRes = await provider.importMediaUrl({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_connector' },
      url: 'https://assets.example.com/ref.png',
      type: 'image',
    });
    // The Media owner closed the connector URL-import surface; it must refuse rather than fetch.
    assert.equal(impRes.status, 'rejected');
    assert.equal(impRes.code, 'unsupported_connector_import_surface');
    const b1Permits = await localSql`SELECT status FROM media_private.domain_effect_permits WHERE project_id = ${b1Project}`;
    assert.deepEqual(b1Permits.map((r) => r.status).sort(), ['submitted', 'submitted', 'submitted']);
    await localSql`DELETE FROM media_private.domain_effect_permits WHERE project_id = ${b1Project}`;
    await localSql`DELETE FROM media_private.domain_write_fences WHERE project_id = ${b1Project}`;
    await localSql`DELETE FROM runtime_private.policy_snapshots WHERE project_id = ${b1Project}`;

    const pollRes = await provider.pollJob({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_connector' },
      providerJobId: ttsSub.providerJobId,
    });
    assert.equal(pollRes.status, 'completed');
    assert.equal(pollRes.terminal, true);
  });

});

it('Checks the historical provider sample artifact hashes', async () => {
  const receiptsPath = path.join(EXPERIMENTS_DIR, 'receipts.json');
  const receipts = JSON.parse(await fsp.readFile(receiptsPath, 'utf8'));
  assert.ok(Array.isArray(receipts.artifacts) && receipts.artifacts.length > 0);
  for (const artifact of receipts.artifacts) {
    const bytes = await fsp.readFile(path.join(EXPERIMENTS_DIR, artifact.relative_path));
    assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'), artifact.sha256);
  }
});
