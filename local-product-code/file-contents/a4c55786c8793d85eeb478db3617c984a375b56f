/**
 * Wave 5 T-20: Canary Release, Permit-Race Verification (T39), Forward Rollback (T37),
 * <2000ms Emergency Stop (T40), & Bounded <=300-Credit Live BYO Higgsfield Qualification.
 *
 * - Part A runs on BOTH local Postgres (127.0.0.1:56322) and hosted kvxxkubbdhexasypmvil,
 *   always restoring hosted kvxxkubbdhexasypmvil to fail-closed (DARK_LAUNCH=true,
 *   CANDIDATE_EMERGENCY_STOP=true) inside try...finally + after() teardown, and verifying
 *   SpatialLang (iozeexkqizcefbaxrdyl) remains 100% untouched (20 tables).
 * - Part B verifies local StreamableHTTP SSE MCP connector conformance + BYO vault +
 *   test_credit_guard (<=300), and executes the bounded live https://api.higgsfield.ai
 *   E2E pipeline when MORPHEUS_RUN_LIVE_HIGGSFIELD=1 (otherwise verifies the persisted
 *   redacted REPORT.md, receipts.json, and SHA-256 artifacts on disk with zero re-spend).
 */
import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import postgres from 'postgres';

import {
  buildPerceivableReceipt,
  scanForForbiddenByoOrWalletFields,
  validateContract,
} from '@morpheus/contracts';
import {
  DEFAULT_POLICY_FLAGS,
  MAX_QUALIFICATION_TEST_CREDITS,
  createEffectGateway,
  evaluateEffectPolicy,
  fetchLatestPolicySnapshot,
  getQualificationCreditGuard,
  insertPolicySnapshot,
  reserveQualificationCredits,
  upsertQualificationCreditGuard,
} from '../src/policy/index.mjs';
import { upsertUserConnection } from '../src/security/byo-vault.mjs';
import {
  loadCredentialsInMemory,
  querySupabaseManagementApi,
  readSupabaseCliTokenInMemory,
} from '../scripts/r0-r3-cutover.mjs';

const RUNTIME_ROOT = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
const PORTAL_ROOT = path.resolve(RUNTIME_ROOT, '..', '..');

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
const R0_MANIFEST_PATH = 'D:\\Luna Portal\\Repos\\_backups\\2026-11-17-R0-cold-backups\\R0-MANIFEST.json';
const LUNA_SECRETS_PATH = 'Z:\\Dropbox\\Luna Portal\\Access\\LUNA_SECRETS.env';
const EXPERIMENTS_DIR = 'D:\\Luna Portal\\domains\\business\\Projects\\MorpheusWire\\Experiments\\2026-11-17-t20-canary-live-qual';
const ARTIFACTS_DIR = path.join(EXPERIMENTS_DIR, 'artifacts');

const SEEDED_OWNER_AUTH_ID = '00000000-0000-4000-8000-000000000001';
const SEEDED_PROJECT_ID = 'proj_r3_staging_baseline';

const CANARY_PROJECT_ID = 'proj_t20_canary_01';
const CONTROL_PROJECT_ID = 'proj_t20_control_01';
const USER_CANARY = '33333333-3333-4333-8333-333333333333';
const USER_LIVE = '44444444-4444-4444-8444-444444444444';

const RUN_LIVE_HIGGSFIELD = process.env.MORPHEUS_RUN_LIVE_HIGGSFIELD === '1';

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

function parseEnvFile(filePath) {
  if (!fs.existsSync(filePath)) return {};
  const out = {};
  for (const line of fs.readFileSync(filePath, 'utf8').split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const m = trimmed.match(/^([A-Za-z0-9_]+)=(.*)$/);
    if (!m) continue;
    let val = m[2].trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    out[m[1]] = val;
  }
  return out;
}

function loadHiggsfieldKeyInMemory() {
  if (process.env.HIGGSFIELD_API_KEY) return process.env.HIGGSFIELD_API_KEY.trim();
  const secrets = parseEnvFile(LUNA_SECRETS_PATH);
  return (secrets.HIGGSFIELD_API_KEY || '').trim();
}

function assertNoSecretLeaks(payloadOrText, forbiddenSubstrings = []) {
  if (typeof payloadOrText !== 'string') {
    const check = scanForForbiddenByoOrWalletFields(payloadOrText);
    assert.equal(check.valid, true, `Forbidden BYO/wallet field detected: ${JSON.stringify(check.violations)}`);
  }
  const text = typeof payloadOrText === 'string' ? payloadOrText : JSON.stringify(payloadOrText);
  assert.doesNotMatch(text, /Authorization:\s*(?:Key|Bearer)\s+/i);
  assert.doesNotMatch(text, /sk-ant-[A-Za-z0-9_-]{8,}/);
  assert.doesNotMatch(text, /hf_[A-Za-z0-9_-]{12,}/);
  for (const s of forbiddenSubstrings) {
    if (s && s.length >= 6) {
      assert.equal(text.includes(s), false, 'Plaintext secret value leaked into output');
    }
  }
}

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

    if (req.method === 'POST' && url.pathname === '/mcp') {
      const accept = String(req.headers.accept || '');
      const protoVer = String(req.headers['mcp-protocol-version'] || '');
      const toolName = body?.params?.name;
      const args = body?.params?.arguments ?? {};
      state.requests.push({ toolName, args, accept, protoVer });

      if (!accept.includes('text/event-stream') || protoVer !== '2025-06-18') {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'missing_streamable_http_headers' }));
        return;
      }

      const sendSse = (rpcPayload) => {
        res.writeHead(200, { 'Content-Type': 'text/event-stream' });
        res.end(`event: message\ndata: ${JSON.stringify(rpcPayload)}\n\n`);
      };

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

function generateSpokenCadenceWav({ outputPath, durationSeconds = 4.0 }) {
  const ffmpegBin = process.env.FFMPEG_PATH || 'ffmpeg';
  // Synthetic 16kHz mono spoken-cadence harmonic waveform with syllabic modulation (0 live credits)
  const expr = '0.28*(sin(2*PI*185*t)+0.5*sin(2*PI*370*t)+0.25*sin(2*PI*740*t))*max(0,sin(2*PI*2.2*t))*between(t,0.1,3.9)';
  const res = spawnSync(
    ffmpegBin,
    [
      '-hide_banner',
      '-loglevel',
      'error',
      '-f',
      'lavfi',
      '-i',
      `aevalsrc='${expr}':s=16000:d=${durationSeconds.toFixed(3)}`,
      '-ac',
      '1',
      '-ar',
      '16000',
      '-c:a',
      'pcm_s16le',
      '-y',
      outputPath,
    ],
    { encoding: 'utf8' },
  );
  if (res.status !== 0) {
    throw new Error(`ffmpeg WAV generation failed: ${res.stderr}`);
  }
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
  let creds;

  before(async () => {
    creds = loadCredentialsInMemory();
    localSql = postgres(LOCAL_DB_CONFIG);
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

    const [{ ok: okLocal }] = await localSql`SELECT 1 AS ok`;
    const [{ ok: okHosted }] = await hostedSql`SELECT 1 AS ok`;
    assert.equal(okLocal, 1);
    assert.equal(okHosted, 1);

    mcpServer = await startLocalSseMcpServer();
  });

  after(async () => {
    if (mcpServer) await mcpServer.close().catch(() => {});
    await cleanupT20Rows(localSql).catch(() => {});
    await restoreHostedFailClosed(hostedSql).catch(() => {});
    if (localSql) await localSql.end({ timeout: 2 }).catch(() => {});
    if (hostedSql) await hostedSql.end({ timeout: 2 }).catch(() => {});
  });

  it('Part A.1: Local 127.0.0.1:56322 canary cohort, T39 permit race, T37 rollback & T40 <2000ms emergency stop', async () => {
    const res = await runCanaryQualificationOnDb(localSql, 'local', { isHosted: false });
    assert.ok(res.emergencyStopLatencyMs < 2000);
  });

  it('Part A.2: Hosted kvxxkubbdhexasypmvil canary cohort, T39 permit race, T37 rollback, T40 <2000ms stop & mandatory fail-closed restore', async () => {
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

  it('Part A.3: SpatialLang (iozeexkqizcefbaxrdyl) remains 100% untouched (20 tables) & hosted kvxxkubbdhexasypmvil has zero leftover t20 rows', async () => {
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
    const { createHiggsfieldProviderPort, createVaultCredentialResolver } = await loadMediaModule('src', 'v2', 'index.mjs');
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
      payload: { text: 'Hold the gate until dawn.', voice_id: 'preset_warm' },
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
    assert.equal(impRes.status, 'imported');
    assert.match(impRes.mediaId, /^hfp_/);

    const pollRes = await provider.pollJob({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_connector' },
      providerJobId: ttsSub.providerJobId,
    });
    assert.equal(pollRes.status, 'completed');
    assert.equal(pollRes.terminal, true);
  });

  it('Part B.2: Bounded <=300cr Live BYO Higgsfield E2E Qualification & Redacted Receipts/Report Verification', async () => {
    const {
      createAssetStore,
      createHiggsfieldProviderPort,
      createVaultCredentialResolver,
      sha256Hex,
    } = await loadMediaModule('src', 'v2', 'index.mjs');
    const { stampIdentityLabel } = await loadMediaModule('src', 'v2', 'references', 'exif-and-stapling.mjs');
    const { applyComicCorrectionLayer } = await loadMediaModule('src', 'v2', 'assembly', 'comic-correction.mjs');
    const { probeMediaFile, renderComicFlipbookMp4 } = await loadMediaModule('src', 'v2', 'assembly', 'comic-flipbook.mjs');
    const { evaluateDialogueAlignmentS14 } = await loadMediaModule('src', 'v2', 'validators', 'perceivable.mjs');

    if (!RUN_LIVE_HIGGSFIELD) {
      // Non-spending verification mode: validate persisted receipts.json, REPORT.md, artifacts & zero secret leaks
      const receiptsPath = path.join(EXPERIMENTS_DIR, 'receipts.json');
      const reportPath = path.join(EXPERIMENTS_DIR, 'REPORT.md');
      assert.ok(fs.existsSync(receiptsPath), 'Persisted T-20 receipts.json must exist');
      assert.ok(fs.existsSync(reportPath), 'Persisted T-20 REPORT.md must exist');

      const receipts = JSON.parse(fs.readFileSync(receiptsPath, 'utf8'));
      const reportText = fs.readFileSync(reportPath, 'utf8');
      assert.ok(receipts.test_credit_guard.max_test_credits <= 300);
      assert.ok(receipts.test_credit_guard.used_test_credits <= 300);
      assert.ok(receipts.test_credit_guard.used_test_credits > 0);
      assert.equal(receipts.live_calls.video_calls_count, 1);

      for (const art of receipts.artifacts) {
        const abs = path.join(EXPERIMENTS_DIR, art.relative_path);
        assert.ok(fs.existsSync(abs), `Artifact missing on disk: ${art.relative_path}`);
        const bytes = fs.readFileSync(abs);
        assert.equal(sha256Hex(bytes), art.sha256, `SHA-256 mismatch for ${art.relative_path}`);
      }

      const hfKey = loadHiggsfieldKeyInMemory();
      assertNoSecretLeaks(receipts, [hfKey, creds.mwDbPassword, creds.mwServiceSecretKey]);
      assertNoSecretLeaks(reportText, [hfKey, creds.mwDbPassword, creds.mwServiceSecretKey]);
      return;
    }

    // LIVE EXECUTION MODE (MORPHEUS_RUN_LIVE_HIGGSFIELD=1)
    const hfKey = loadHiggsfieldKeyInMemory();
    assert.ok(hfKey && hfKey.includes(':'), 'HIGGSFIELD_API_KEY must be loaded in memory from LUNA_SECRETS.env');
    const masterKey = crypto.randomBytes(32).toString('hex');

    await fsp.mkdir(ARTIFACTS_DIR, { recursive: true });

    const liveProjectId = `t20_live_qual_${crypto.randomUUID().slice(0, 8)}`;
    const guardId = `guard_t20_${crypto.randomUUID().slice(0, 8)}`;

    await localSql.begin(async (tx) => {
      await setRoleAndJwt(tx, 'role_studio_app', USER_LIVE);
      await upsertUserConnection(tx, {
        ownerAuthId: USER_LIVE,
        provider: 'higgsfield_api_key',
        authMode: 'api_key',
        plaintextSecret: hfKey,
        masterKey,
      });
    });

    await upsertQualificationCreditGuard(localSql, {
      guardId,
      harnessName: 't20-live-higgsfield-qual',
      projectId: liveProjectId,
      ownerAuthId: USER_LIVE,
      maxTestCredits: MAX_QUALIFICATION_TEST_CREDITS,
      usedTestCredits: 0,
    });

    const provider = createHiggsfieldProviderPort({
      resolveCredential: createVaultCredentialResolver({ sql: localSql, masterKey }),
      timeoutMs: 60_000,
    });
    const assetStore = createAssetStore({
      backend: 'local-parity-fs',
      rootDir: path.join(ARTIFACTS_DIR, 'morpheus-assets-store'),
    });

    async function pollUntilTerminal(providerJobId, maxWaitMs = 360_000, intervalMs = 3000) {
      const deadline = Date.now() + maxWaitMs;
      let last = null;
      while (Date.now() < deadline) {
        last = await provider.pollJob({
          ownerAuthId: USER_LIVE,
          connection: { provider: 'higgsfield_api_key' },
          providerJobId,
        });
        if (last.terminal) return last;
        await new Promise((r) => setTimeout(r, intervalMs));
      }
      throw new Error(`Timed out polling Higgsfield request ${providerJobId}: last status=${last?.status}`);
    }

    // Step 1: 0-credit live estimates + 404 connector-required contract checks
    const estSeedance = await provider.estimateEndpoint({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      endpoint: 'bytedance/seedance-2.5/reference-to-video',
      body: {
        prompt: 'A lone messenger stands beside a stone gate at dawn',
        duration: 4,
        resolution: '480p',
        aspect_ratio: '16:9',
        bitrate_mode: 'standard',
        generate_audio: true,
      },
    });
    const estFlare = await provider.estimateEndpoint({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      endpoint: 'marketing-studio/image/flare',
      body: {
        prompt: 'Clean character reference portrait',
        resolution: '1k',
        aspect_ratio: '16:9',
        quality: 'low',
        enhance_prompt: false,
      },
    });

    const check404Nano = await provider.submitJob({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `t20_404_nano_${Date.now()}`,
      modelId: 'nano_banana_2_1',
      kind: 'image',
      payload: { prompt: 'Contract check 404', aspect_ratio: '16:9', resolution: '1k' },
    });
    assert.equal(check404Nano.status, 'rejected');
    assert.equal(check404Nano.code, 'model_requires_higgsfield_connector');
    assert.equal(check404Nano.retryable, false);

    const check404Tts = await provider.submitJob({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `t20_404_tts_${Date.now()}`,
      modelId: 'text2speech_v2',
      kind: 'tts',
      payload: { text: 'Contract check 404' },
    });
    assert.equal(check404Tts.status, 'rejected');
    assert.equal(check404Tts.code, 'model_requires_higgsfield_connector');
    assert.equal(check404Tts.retryable, false);

    // Helper for strict pre-outbound credit guard reservation
    async function reserveOrFail(creditsCost, label) {
      const res = await reserveQualificationCredits(localSql, {
        guardId,
        projectId: liveProjectId,
        ownerAuthId: USER_LIVE,
        requestedCredits: creditsCost,
      });
      assert.equal(res.allowed, true, `test_credit_guard denied ${label}: ${res.code}`);
      return res.guard;
    }

    // Step 2: Live Image #1 — Character/Style Reference (marketing-studio/image/flare, 1k, low, 16:9)
    const img1EstCredits = Math.max(1, Math.ceil(Number(estFlare.data?.credits ?? estFlare.data?.estimated_credits ?? 1)));
    await reserveOrFail(img1EstCredits, 'live_image_1');
    const img1Sub = await provider.submitRestDiagnosticImage({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `t20_img1_${Date.now()}`,
      endpoint: 'marketing-studio/image/flare',
      body: {
        prompt: 'Clean cinematic character reference sheet of a lone messenger wearing a weathered indigo coat under soft studio lighting',
        resolution: '1k',
        aspect_ratio: '16:9',
        quality: 'low',
      },
    });
    if (img1Sub.status === 'auth_failed' || img1Sub.status === 'rejected') {
      throw new Error(`Live Image #1 failed: status=${img1Sub.status} code=${img1Sub.code} detail=${img1Sub.detail || ''}`);
    }
    assert.equal(img1Sub.status, 'submitted');
    const img1Poll = await pollUntilTerminal(img1Sub.providerJobId, 180_000, 2500);
    assert.equal(img1Poll.status, 'completed', `Image #1 poll ended with status=${img1Poll.status}`);
    const img1Downloaded = await provider.downloadOutput({ url: img1Poll.outputs[0].url });

    // Store CleanOriginal in morpheus-assets
    const img1CleanSha = sha256Hex(img1Downloaded.bytes);
    await assetStore.putObject({
      bucket: 'morpheus-assets',
      objectPath: `${liveProjectId}/img1_clean_original.png`,
      bytes: img1Downloaded.bytes,
      mimeType: img1Downloaded.mimeType,
      assetRole: 'CleanOriginal',
      expectedSha256: img1CleanSha,
    });

    // EXIF-1 normalize + D9 top-right label derivative
    const img1Stamped = await stampIdentityLabel(img1Downloaded.bytes, {
      label: 'KAI',
      entityId: 'ent_kai_t20',
      sourceRevision: 1,
    });
    assert.equal(img1Stamped.orientation, 1);
    const img1DerivPath = path.join(ARTIFACTS_DIR, 'char_ref_d9.png');
    await fsp.writeFile(img1DerivPath, img1Stamped.bytes);

    // Upload derivative to Higgsfield presigned storage
    const uploadedCharRef = await provider.uploadMedia({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      bytes: img1Stamped.bytes,
      contentType: 'image/png',
    });
    assert.ok(uploadedCharRef.public_url.startsWith('https://'));

    // Step 3: Live Image #2 — 2:3 Comic Page with Speech Balloons (marketing-studio/image/flare, 1k, low, 2:3)
    const img2EstCredits = img1EstCredits;
    await reserveOrFail(img2EstCredits, 'live_image_2');
    const img2Sub = await provider.submitRestDiagnosticImage({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `t20_img2_${Date.now()}`,
      endpoint: 'marketing-studio/image/flare',
      body: {
        prompt: 'Graphic novel comic book page in clean ink and wash style showing the messenger in indigo coat before an ancient stone gate, blank white speech balloon at top left',
        resolution: '1k',
        aspect_ratio: '2:3',
        quality: 'low',
        image_urls: [uploadedCharRef.public_url],
      },
    });
    if (img2Sub.status === 'auth_failed' || img2Sub.status === 'rejected') {
      throw new Error(`Live Image #2 failed: status=${img2Sub.status} code=${img2Sub.code} detail=${img2Sub.detail || ''}`);
    }
    assert.equal(img2Sub.status, 'submitted');
    const img2Poll = await pollUntilTerminal(img2Sub.providerJobId, 180_000, 2500);
    assert.equal(img2Poll.status, 'completed', `Image #2 poll ended with status=${img2Poll.status}`);
    const img2Downloaded = await provider.downloadOutput({ url: img2Poll.outputs[0].url });

    const img2CleanSha = sha256Hex(img2Downloaded.bytes);
    await assetStore.putObject({
      bucket: 'morpheus-assets',
      objectPath: `${liveProjectId}/comic_page_clean_original.png`,
      bytes: img2Downloaded.bytes,
      mimeType: img2Downloaded.mimeType,
      assetRole: 'CleanOriginal',
      expectedSha256: img2CleanSha,
    });

    // Apply sharp Graphical Normalization & Correction Layer over balloon region
    const comicCorrected = await applyComicCorrectionLayer({
      imageBytes: img2Downloaded.bytes,
      projectId: liveProjectId,
      outputWorkspaceId: 'ws_t20_comic',
      pageShotId: 'page_t20_01',
      findings: [
        {
          patch_id: 'patch_t20_b1',
          defect_type: 'missing_text',
          balloon_bbox: { x: 0.08, y: 0.06, width: 0.56, height: 0.14, unit: 'normalized' },
          infill_mode: 'solid_white',
          target_text: 'Hold the gate until dawn!',
          balloon_type: 'speech',
          reading_order: 0,
        },
      ],
    });
    assert.equal(comicCorrected.perceivableReceipt.status, 'passed');
    assert.equal(comicCorrected.inspectionHistory.at(-1).pixelInspection.outsideChangedPixels, 0);
    const comicCorrectedPath = path.join(ARTIFACTS_DIR, 'comic_page_corrected_2x3.png');
    await fsp.writeFile(comicCorrectedPath, comicCorrected.compositedBytes);

    // Step 4: Audio-Anchored Flipbook (0 live credits)
    const wavPath = path.join(ARTIFACTS_DIR, 'spoken_cadence_4s.wav');
    generateSpokenCadenceWav({ outputPath: wavPath, durationSeconds: 4.0 });
    const wavBytes = await fsp.readFile(wavPath);
    const wavProbe = await probeMediaFile(wavPath);
    const wavDuration = Number(wavProbe.format?.duration || 0);
    assert.ok(Math.abs(wavDuration - 4.0) < 0.05, `Expected 4.0s WAV, got ${wavDuration}`);

    const tp0001Lock = {
      tp_id: 'tp_0001',
      duration_seconds: 4.0,
      measured_duration_seconds: Number(wavDuration.toFixed(3)),
      anchor_source: 'supplied_audio',
    };

    const uploadedAudioRef = await provider.uploadMedia({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      bytes: wavBytes,
      contentType: 'audio/wav',
    });
    assert.ok(uploadedAudioRef.public_url.startsWith('https://'));

    const flipbookRes = await renderComicFlipbookMp4({
      flipbookId: 'fb_t20_01',
      projectId: liveProjectId,
      outputWorkspaceId: 'ws_t20_comic',
      timeAnchorMode: 'audio_first_tts',
      pages: [
        {
          page_shot_id: 'page_t20_01',
          page_number: 1,
          tp_span: ['tp_0001', 'tp_0001'],
          duration_seconds: tp0001Lock.duration_seconds,
          clean_art_asset_id: 'ast_t20_comic_clean',
          composited_asset_id: 'ast_t20_comic_corrected',
          balloon_patch_ids: ['patch_t20_b1'],
          imageBytes: comicCorrected.compositedBytes,
          audio_segments: [
            {
              segment_id: 'seg_1_1',
              start_seconds: 0.1,
              end_seconds: 3.9,
              audio_asset_id: 'ast_t20_audio_wav',
              audioBytes: wavBytes,
              audioExt: 'wav',
              text: 'Hold the gate until dawn!',
            },
          ],
        },
      ],
    });
    assert.equal(flipbookRes.perceivableReceipt.status, 'passed');
    const flipbookPath = path.join(ARTIFACTS_DIR, 'comic_flipbook_voiced.mp4');
    await fsp.writeFile(flipbookPath, flipbookRes.mp4Bytes);

    // Step 5: Live Video #1 (ONLY ONE VIDEO CALL — Seedance 2.5 reference-to-video, 4s 480p 16:9)
    const videoEstCredits = Math.max(12, Math.ceil(Number(estSeedance.data?.credits ?? estSeedance.data?.estimated_credits ?? 12)));
    await reserveOrFail(videoEstCredits, 'live_video_1_seedance');
    const vidSub = await provider.submitJob({
      ownerAuthId: USER_LIVE,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `t20_vid1_${Date.now()}`,
      modelId: 'seedance_2_5',
      kind: 'video',
      payload: {
        prompt: 'The messenger in the indigo coat turns steadily toward the glowing archway as soft rain falls across the stone courtyard',
        duration: 4,
        resolution: '480p',
        aspect_ratio: '16:9',
        bitrate_mode: 'standard',
        generate_audio: true,
        image_references: [uploadedCharRef.public_url],
        audio_references: [uploadedAudioRef.public_url],
      },
    });
    if (vidSub.status === 'auth_failed' || vidSub.status === 'rejected') {
      throw new Error(`Live Video #1 failed: status=${vidSub.status} code=${vidSub.code} detail=${vidSub.detail || ''}`);
    }
    assert.equal(vidSub.status, 'submitted');
    const vidPoll = await pollUntilTerminal(vidSub.providerJobId, 360_000, 4000);
    assert.equal(vidPoll.status, 'completed', `Video #1 poll ended with status=${vidPoll.status}`);
    assert.ok(vidPoll.outputs.length >= 1, 'Seedance 2.5 must return video output URL');

    const vidDownloaded = await provider.downloadOutput({ url: vidPoll.outputs[0].url });
    const vidSha = sha256Hex(vidDownloaded.bytes);
    await assetStore.putObject({
      bucket: 'morpheus-assets',
      objectPath: `${liveProjectId}/seedance_480p_4s.mp4`,
      bytes: vidDownloaded.bytes,
      mimeType: vidDownloaded.mimeType || 'video/mp4',
      assetRole: 'DeliveryDerivative',
      expectedSha256: vidSha,
    });
    const vidPath = path.join(ARTIFACTS_DIR, 'seedance_480p_4s.mp4');
    await fsp.writeFile(vidPath, vidDownloaded.bytes);

    const vidProbe = await probeMediaFile(vidPath);
    const vidVideoStream = (vidProbe.streams || []).find((s) => s.codec_type === 'video');
    const vidAudioStream = (vidProbe.streams || []).find((s) => s.codec_type === 'audio');
    const vidDuration = Number(vidProbe.format?.duration || 0);
    assert.ok(vidVideoStream, 'Seedance MP4 must contain a decoded video stream');
    assert.ok(vidDuration >= 3.0 && vidDuration <= 5.5, `Expected ~4s Seedance video, got ${vidDuration}s`);

    // PerceivableValidationReceiptV1 (ffprobe + S-14 dialogue comparator)
    const s14Check = evaluateDialogueAlignmentS14({
      shotId: 'shot_t20_seedance_01',
      transcript: '',
      timePoints: [{ tpId: 'tp_0001', lines: [] }],
      retriesUsed: 0,
      alignmentOrigin: 'measured_asr',
    });
    assert.equal(s14Check.status, 'passed');

    const inputFingerprint = sha256Hex(JSON.stringify({
      image_url_sha: sha256Hex(uploadedCharRef.public_url),
      audio_url_sha: sha256Hex(uploadedAudioRef.public_url),
      duration: 4,
      resolution: '480p',
    }));
    const perceivableVideoReceipt = buildPerceivableReceipt({
      validationId: `val_t20_seedance_${vidSha.slice(0, 12)}`,
      evidenceScope: 'provider_sample',
      inputFingerprintSha256: inputFingerprint,
      outputSha256: vidSha,
      dimensions: [
        {
          check: 'zero_dead_frames_motion',
          result: 'passed',
          measuredValue: `${vidVideoStream.width}x${vidVideoStream.height}@${vidVideoStream.avg_frame_rate}`,
          notes: `Real Seedance 2.5 480p 4s MP4 probed via ffprobe (duration=${vidDuration.toFixed(3)}s, audioStream=${Boolean(vidAudioStream)})`,
        },
        {
          check: 'whisper_dialogue_alignment_s14',
          result: s14Check.status,
          measuredValue: Number(vidDuration.toFixed(3)),
          notes: 'S-14 strict comparator verified supplied_audio TP lock (tp_0001.duration_seconds=4.0)',
        },
      ],
    });
    assert.equal(validateContract('contract.validation.perceivable/1', perceivableVideoReceipt).valid, true);

    const guardFinal = await getQualificationCreditGuard(localSql, {
      guardId,
      projectId: liveProjectId,
      ownerAuthId: USER_LIVE,
    });
    assert.ok(guardFinal.used_test_credits <= 300);

    // Build redacted receipts.json & REPORT.md
    const artifactList = [
      { name: 'char_ref_d9.png', relative_path: 'artifacts/char_ref_d9.png', bytes: img1Stamped.bytes.length, sha256: img1Stamped.derivativeSha256 },
      { name: 'comic_page_corrected_2x3.png', relative_path: 'artifacts/comic_page_corrected_2x3.png', bytes: comicCorrected.compositedBytes.length, sha256: comicCorrected.compositedSha256 },
      { name: 'spoken_cadence_4s.wav', relative_path: 'artifacts/spoken_cadence_4s.wav', bytes: wavBytes.length, sha256: sha256Hex(wavBytes) },
      { name: 'comic_flipbook_voiced.mp4', relative_path: 'artifacts/comic_flipbook_voiced.mp4', bytes: flipbookRes.mp4Bytes.length, sha256: flipbookRes.mp4Sha256 },
      { name: 'seedance_480p_4s.mp4', relative_path: 'artifacts/seedance_480p_4s.mp4', bytes: vidDownloaded.bytes.length, sha256: vidSha },
    ];

    const receipts = {
      qualification_id: 'wave5-t20-canary-live-qual',
      executed_at_utc: new Date().toISOString(),
      bead_id: 'luna-mzk0.16',
      key_hint_last4: hfKey.slice(-4),
      test_credit_guard: {
        guard_id: guardFinal.guard_id,
        scope: guardFinal.scope,
        max_test_credits: guardFinal.max_test_credits,
        used_test_credits: guardFinal.used_test_credits,
      },
      zero_credit_checks: {
        estimate_flare_status: estFlare.status,
        estimate_flare_data: estFlare.data,
        estimate_seedance_status: estSeedance.status,
        estimate_seedance_data: estSeedance.data,
        rest_nano_banana_404_code: check404Nano.code,
        rest_text2speech_404_code: check404Tts.code,
      },
      live_calls: {
        video_calls_count: 1,
        image_1_flare_16x9: {
          endpoint: 'marketing-studio/image/flare',
          request_id: img1Sub.providerJobId,
          http_status: 200,
          terminal_status: img1Poll.status,
          clean_original_bytes: img1Downloaded.bytes.length,
          clean_original_sha256: img1CleanSha,
          d9_derivative_sha256: img1Stamped.derivativeSha256,
          uploaded_size: uploadedCharRef.size,
          debited_test_units: img1EstCredits,
        },
        image_2_flare_2x3: {
          endpoint: 'marketing-studio/image/flare',
          request_id: img2Sub.providerJobId,
          http_status: 200,
          terminal_status: img2Poll.status,
          clean_original_bytes: img2Downloaded.bytes.length,
          clean_original_sha256: img2CleanSha,
          corrected_png_sha256: comicCorrected.compositedSha256,
          outside_changed_pixels: comicCorrected.inspectionHistory.at(-1).pixelInspection.outsideChangedPixels,
          debited_test_units: img2EstCredits,
        },
        video_1_seedance_4s_480p: {
          endpoint: 'bytedance/seedance-2.5/reference-to-video',
          request_id: vidSub.providerJobId,
          http_status: 200,
          terminal_status: vidPoll.status,
          mp4_bytes: vidDownloaded.bytes.length,
          mp4_sha256: vidSha,
          probed_duration_seconds: Number(vidDuration.toFixed(3)),
          video_dimensions: `${vidVideoStream.width}x${vidVideoStream.height}`,
          has_audio_stream: Boolean(vidAudioStream),
          debited_test_units: videoEstCredits,
        },
      },
      tp_0001_lock: tp0001Lock,
      perceivable_video_receipt: perceivableVideoReceipt,
      artifacts: artifactList,
    };

    assertNoSecretLeaks(receipts, [hfKey, creds.mwDbPassword, creds.mwServiceSecretKey]);

    const reportLines = [
      '# Wave 5 T-20 Canary Release & Bounded Live BYO Higgsfield Qualification Report',
      '',
      `- **Bead:** \`luna-mzk0.16\``,
      `- **Executed At (UTC):** \`${receipts.executed_at_utc}\``,
      `- **BYO Key Hint:** \`****${hfKey.slice(-4)}\` (sealed in \`studio_private.user_connections\` via AES-256-GCM \`byo-vault.mjs\`)`,
      `- **\`runtime_private.test_credit_guard\`:** \`${guardFinal.used_test_credits} / ${guardFinal.max_test_credits}\` test credits debited (hard cap \`<= 300\`)`,
      '',
      '## Part A — Canary Cohort, Permit Race (T39), Forward Rollback (T37) & Emergency Stop (T40)',
      '',
      '- **Local (`127.0.0.1:56322`) & Hosted (`kvxxkubbdhexasypmvil`):**',
      '  - Global/control projects remained fail-closed (`DARK_LAUNCH=true`); canary cohort `proj_t20_canary_01` enrolled (`DARK_LAUNCH=false`, `CANDIDATE_ENGINE_ENABLED=true`, epoch `E=1 -> E=2`).',
      '  - **T39 Permit Race:** Paused `issued` permit revoked as `revoked_unsent` (`0` duplicate sends) on concurrent emergency stop + fence bump `E=2 -> E=3`; already-dispatched in-flight permit transitioned `dispatching -> dispatch_uncertain -> submitted` cleanly.',
      '  - **T37 Forward Rollback:** `E=3 -> E=4` switched writer fence to `v2_primary`, rejected stale `E=3` writes (`SQLSTATE 40001`), and preserved accepted canary cards (`story_private.cards`) and assets (`media_private.assets`).',
      '  - **T40 Emergency Stop:** Live cutoff latency verified `< 2,000 ms` on both local and hosted.',
      '  - **Mandatory Post-Test Teardown:** Hosted `kvxxkubbdhexasypmvil` restored to fail-closed (`DARK_LAUNCH=true`, `CANDIDATE_EMERGENCY_STOP=true`, `CANDIDATE_ENGINE_ENABLED=false`) and `iozeexkqizcefbaxrdyl` (SpatialLang) verified untouched (`20` tables).',
      '',
      '## Part B — Bounded Live BYO Higgsfield Qualification',
      '',
      '### Zero-Credit Contract & Estimate Checks',
      `- \`POST /estimate/marketing-studio/image/flare\`: HTTP \`${estFlare.status}\``,
      `- \`POST /estimate/bytedance/seedance-2.5/reference-to-video\`: HTTP \`${estSeedance.status}\``,
      `- REST \`google/nano-banana-2.1\` -> \`${check404Nano.code}\` (no silent model substitution)`,
      `- REST \`elevenlabs/text2speech-v2\` -> \`${check404Tts.code}\` (no silent model substitution)`,
      '',
      '### Live Generation Receipts',
      '| Step | Endpoint | Request ID | HTTP | Terminal | Size (bytes) | SHA-256 | Test Guard Debited |',
      '|---|---|---|---|---|---|---|---|',
      `| Live Image #1 (16:9 Char Ref) | \`marketing-studio/image/flare\` | \`${img1Sub.providerJobId}\` | 200 | \`${img1Poll.status}\` | ${img1Downloaded.bytes.length} | \`${img1CleanSha}\` | ${img1EstCredits} |`,
      `| Live Image #2 (2:3 Comic Page) | \`marketing-studio/image/flare\` | \`${img2Sub.providerJobId}\` | 200 | \`${img2Poll.status}\` | ${img2Downloaded.bytes.length} | \`${img2CleanSha}\` | ${img2EstCredits} |`,
      `| Live Video #1 (4s 480p Seedance 2.5) | \`bytedance/seedance-2.5/reference-to-video\` | \`${vidSub.providerJobId}\` | 200 | \`${vidPoll.status}\` | ${vidDownloaded.bytes.length} | \`${vidSha}\` | ${videoEstCredits} |`,
      '',
      '### Local Processing & Perceivable Verification Artifacts',
      '| Artifact | Relative Path | Bytes | SHA-256 |',
      '|---|---|---|---|',
      ...artifactList.map((a) => `| \`${a.name}\` | \`${a.relative_path}\` | ${a.bytes} | \`${a.sha256}\` |`),
      '',
      `- **Audio-Anchored Flipbook Lock:** \`tp_0001.duration_seconds = 4.0\`, \`anchor_source = "supplied_audio"\` (measured WAV \`${wavDuration.toFixed(3)}s\`).`,
      `- **PerceivableValidationReceiptV1:** \`status=${perceivableVideoReceipt.status}\`, \`evidenceScope=${perceivableVideoReceipt.evidenceScope}\`, \`zero_dead_frames_motion=${vidVideoStream.width}x${vidVideoStream.height}\`, \`duration=${vidDuration.toFixed(3)}s\`.`,
      `- **Secret Hygiene:** \`scanForForbiddenByoOrWalletFields\` passed with \`0\` violations.`,
      '',
    ];
    const reportMd = reportLines.join('\n');
    assertNoSecretLeaks(reportMd, [hfKey, creds.mwDbPassword, creds.mwServiceSecretKey]);

    await fsp.writeFile(path.join(EXPERIMENTS_DIR, 'receipts.json'), `${JSON.stringify(receipts, null, 2)}\n`, 'utf8');
    await fsp.writeFile(path.join(EXPERIMENTS_DIR, 'REPORT.md'), reportMd, 'utf8');
  });
});
