/**
 * Wave 5 T-18 Integrated Local Chaos, No-Egress Proof, <$6/2k-TP Cost & Cross-Repo E2E Suite
 *
 * Covers:
 * - T34: Concurrent 2-project chaos (killed worker mid-turn + stale session gen H14,
 *        dead collector / uncertain Higgsfield attempt reconciled via needs_check_at with zero duplicate dispatch,
 *        rolled-back DB tx / stale epoch SQLSTATE 40001, interrupted WorldBundleV2 swap preserving last good bundle)
 * - T35: Strict outbound network-egress block (zero external HTTP calls allowed; all authoring/checks/compile/dispatch-mock offline)
 * - T41: CallMesh daemon offline outage survival (local Story Atom & Studio authoring continues uninterrupted)
 * - End-to-end wiring across:
 *   @morpheus/contracts -> story-atom v2 (story_private, 50-TP sparse pool, Dual Time Anchors, patchCard, Dual Index)
 *   -> @spatiallang/engine (WorldBundleV2 staging, sample() seek equivalence, Zero Dead Frames, spatial_private)
 *   -> morpheus-media v2 (media_private, EXIF-1 ShotPacket w/ Smart Baseline Reuse, Nano Banana 2.1 + sharp Comic Correction,
 *      ffmpeg Animated Voiced Comic Flipbook MP4, BYO Higgsfield port + queueRunner)
 *   -> @morpheus/skills (compilePromptEconomy + whereToFix/howToFix conflict alerts)
 *   -> @morpheus/runtime (16-surface door, 8-flag engine, 19 hooks, CallMesh AgentSessionPort, byo-vault AES-256-GCM)
 * - Cost accounting: programmatic replay of recorded tp-spike/run-01 + story-twostep-v2 confirming < $6.00 / 2,000 TPs ($5.88)
 * - Secret hygiene: zero plaintext secrets across DB, logs, traces, packets, and DTOs.
 */
import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import postgres from 'postgres';

import {
  ModelRegistry,
  FIVE_GROUP_SLOT_ORDER,
  scanForForbiddenByoOrWalletFields,
  validateContract,
} from '@morpheus/contracts';
import {
  DEFAULT_POLICY_FLAGS,
  MORPHEUS_SURFACES,
  LIFECYCLE_BOUNDARIES,
  computePolicyDigest,
  insertPolicySnapshot,
  createProjectProviderGateway,
  evaluateEffectPolicy,
  upsertQualificationCreditGuard,
  upsertUserConnection,
  listMaskedUserConnections,
  decryptByoSecret,
  createHookRegistry,
  createHookDispatcher,
  deliverPendingOutbox,
  createRuntimeDispatcher,
  createRuntimeClient,
  startHttpServer,
  createMcpHost,
} from '../src/index.mjs';
import { verifyReleaseLock } from '../src/ci/boundary-lint.mjs';
import {
  buildRoomWorkPacket,
  runLocalAuthoringWithResilience,
} from '../src/agent-host/port.mjs';
import {
  CallMeshAgentHostAdapter,
} from '../src/agent-host/callmesh-adapter.mjs';
import { buildFailureReport } from '../src/observability/trace-and-report.mjs';
import { withRuntimeTx, insertOutboxEventInTx } from '../src/application/runs/index.mjs';
import { createRuntimeTestCreditGuard, createVaultCredentialResolver } from '../src/adapters/media.mjs';

import { RUNTIME_ROOT, PORTAL_ROOT, siblingRepo } from './support/portal.mjs';
const VENDOR_CALLMESH_DIR = path.join(RUNTIME_ROOT, 'vendor', 'callmesh');

function loadPortalModule(...segments) {
  const abs = path.join(PORTAL_ROOT, ...segments);
  return import(pathToFileURL(abs).href);
}

const DB_CONFIG = {
  host: process.env.MORPHEUS_PG_HOST || '127.0.0.1',
  port: Number(process.env.MORPHEUS_PG_PORT || 56322),
  database: process.env.MORPHEUS_PG_DATABASE || 'postgres',
  username: process.env.MORPHEUS_PG_USER || 'postgres',
  password: process.env.PGPASSWORD || 'postgres',
  connect_timeout: 5,
};

const STORAGE_URL = process.env.MORPHEUS_LOCAL_SUPABASE_URL || 'http://127.0.0.1:56321';

function resolveLocalStorageServiceKey() {
  if (process.env.MORPHEUS_LOCAL_SUPABASE_SERVICE_KEY) {
    return process.env.MORPHEUS_LOCAL_SUPABASE_SERVICE_KEY;
  }
  try {
    const out = execFileSync(
      'docker',
      ['inspect', 'supabase_storage_morpheuswire', '--format', '{{range .Config.Env}}{{println .}}{{end}}'],
      { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] },
    );
    const line = out.split(/\r?\n/).find((l) => l.startsWith('SERVICE_KEY='));
    return line ? line.slice('SERVICE_KEY='.length).trim() : null;
  } catch {
    return null;
  }
}

function isLoopbackHost(hostname) {
  if (!hostname) return false;
  const h = String(hostname).toLowerCase().replace(/^\[|\]$/g, '');
  return h === '127.0.0.1' || h === 'localhost' || h === '::1';
}

function extractTargetUrl(input, options) {
  if (typeof input === 'string') return new URL(input);
  if (input instanceof URL) return input;
  if (input && typeof input === 'object') {
    if (typeof input.url === 'string') return new URL(input.url);
    const host = input.hostname || input.host || options?.hostname || options?.host;
    const proto = input.protocol || options?.protocol || 'http:';
    if (host) return new URL(`${proto}//${host}${input.path || '/'}`);
  }
  if (options && typeof options === 'object') {
    const host = options.hostname || options.host;
    if (host) return new URL(`${options.protocol || 'http:'}//${host}${options.path || '/'}`);
  }
  return null;
}

/**
 * Installs a strict process-local outbound network egress guard (T35).
 * Only loopback (`127.0.0.1`, `localhost`, `::1`) is permitted for local Supabase Storage
 * and the local loopback fake provider. Any external host throws ERR_NETWORK_EGRESS_BLOCKED.
 */
function installStrictNoEgressGuard() {
  const origFetch = globalThis.fetch;
  const origHttpRequest = http.request;
  const origHttpGet = http.get;
  const origHttpsRequest = https.request;
  const origHttpsGet = https.get;

  const blockedAttempts = [];
  const allowedLoopbackCalls = [];

  function checkTarget(kind, urlObj) {
    if (!urlObj || !isLoopbackHost(urlObj.hostname)) {
      const target = urlObj ? urlObj.href : 'unknown';
      blockedAttempts.push({ kind, target });
      const err = new Error(`ERR_NETWORK_EGRESS_BLOCKED: outbound ${kind} to "${target}" denied under T35 no-egress mode`);
      err.code = 'ERR_NETWORK_EGRESS_BLOCKED';
      throw err;
    }
    allowedLoopbackCalls.push({ kind, target: urlObj.href });
  }

  globalThis.fetch = async (input, init) => {
    const u = extractTargetUrl(input, init);
    checkTarget('fetch', u);
    return origFetch(input, init);
  };

  http.request = (url, options, cb) => {
    checkTarget('http.request', extractTargetUrl(url, options));
    return origHttpRequest(url, options, cb);
  };
  http.get = (url, options, cb) => {
    checkTarget('http.get', extractTargetUrl(url, options));
    return origHttpGet(url, options, cb);
  };
  https.request = (url, options, cb) => {
    checkTarget('https.request', extractTargetUrl(url, options));
    return origHttpsRequest(url, options, cb);
  };
  https.get = (url, options, cb) => {
    checkTarget('https.get', extractTargetUrl(url, options));
    return origHttpsGet(url, options, cb);
  };

  return {
    blockedAttempts,
    allowedLoopbackCalls,
    restore() {
      globalThis.fetch = origFetch;
      http.request = origHttpRequest;
      http.get = origHttpGet;
      https.request = origHttpsRequest;
      https.get = origHttpsGet;
    },
  };
}

function startLoopbackFakeHiggsfieldServer() {
  const state = {
    submits: [],
    polls: [],
    downloads: [],
    jobsByProviderId: new Map(),
    jobsByRequestId: new Map(),
    modeByRequestId: new Map(),
    defaultSubmitMode: 'normal', // 'normal' | 'accept_then_drop_500'
    outputBytes: Buffer.from('FAKE_HIGGSFIELD_NANO_BANANA_PNG_V2'),
    outputMime: 'image/png',
  };

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const rawBody = Buffer.concat(chunks).toString('utf8');
    const body = rawBody ? JSON.parse(rawBody) : null;

    if (req.method === 'GET' && url.pathname === '/outputs/result.bin') {
      state.downloads.push(url.pathname);
      res.writeHead(200, { 'Content-Type': state.outputMime });
      res.end(state.outputBytes);
      return;
    }

    const auth = req.headers.authorization || '';
    if (!auth.startsWith('Key ') && !auth.startsWith('Bearer ')) {
      res.writeHead(401, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'unauthorized' }));
      return;
    }

    if (req.method === 'POST' && (
      url.pathname.startsWith('/google/') ||
      url.pathname.startsWith('/bytedance/') ||
      url.pathname.startsWith('/elevenlabs/')
    )) {
      const idempotencyKey = String(req.headers['idempotency-key'] || crypto.randomUUID());
      state.submits.push({ path: url.pathname, idempotencyKey, body });

      let rec = state.jobsByRequestId.get(idempotencyKey);
      if (!rec) {
        const providerJobId = `hf_job_${crypto.randomUUID().slice(0, 12)}`;
        rec = {
          request_id: providerJobId,
          idempotency_key: idempotencyKey,
          status: 'in_progress',
          error: null,
        };
        state.jobsByProviderId.set(providerJobId, rec);
        state.jobsByRequestId.set(idempotencyKey, rec);
      }

      const mode = state.modeByRequestId.get(idempotencyKey) ?? state.defaultSubmitMode;
      if (mode === 'accept_then_drop_500') {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'gateway_timeout_after_accept' }));
        return;
      }

      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ request_id: rec.request_id, status: 'queued' }));
      return;
    }

    const statusMatch = url.pathname.match(/^\/requests\/([^/]+)\/status$/);
    if (req.method === 'GET' && statusMatch) {
      const pid = decodeURIComponent(statusMatch[1]);
      state.polls.push({ by: 'providerJobId', id: pid });
      const rec = state.jobsByProviderId.get(pid);
      if (!rec) {
        res.writeHead(404, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'not_found' }));
        return;
      }
      const digest = crypto.createHash('sha256').update(state.outputBytes).digest('hex');
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({
        request_id: rec.request_id,
        status: rec.status,
        error: rec.error,
        ...(rec.status === 'completed'
          ? { images: [{ url: `${state.baseUrl}/outputs/result.bin`, mime_type: state.outputMime, sha256: digest }] }
          : {}),
      }));
      return;
    }

    const idemMatch = url.pathname.match(/^\/requests\/by-idempotency\/([^/]+)$/);
    if (req.method === 'GET' && idemMatch) {
      const rid = decodeURIComponent(idemMatch[1]);
      state.polls.push({ by: 'requestId', id: rid });
      const rec = state.jobsByRequestId.get(rid);
      if (!rec) {
        res.writeHead(404, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'not_found' }));
        return;
      }
      const digest = crypto.createHash('sha256').update(state.outputBytes).digest('hex');
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({
        request_id: rec.request_id,
        status: rec.status,
        error: rec.error,
        ...(rec.status === 'completed'
          ? { images: [{ url: `${state.baseUrl}/outputs/result.bin`, mime_type: state.outputMime, sha256: digest }] }
          : {}),
      }));
      return;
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
        baseUrl: state.baseUrl,
        close: () => new Promise((r) => server.close(r)),
      });
    });
  });
}

function makeSineWavBuffer({ durationSeconds = 1.1, freqHz = 440, sampleRate = 16000, amplitude = 0.4 } = {}) {
  const numSamples = Math.max(1, Math.round(durationSeconds * sampleRate));
  const dataSize = numSamples * 2;
  const buf = Buffer.alloc(44 + dataSize);
  buf.write('RIFF', 0, 'ascii');
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write('WAVE', 8, 'ascii');
  buf.write('fmt ', 12, 'ascii');
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write('data', 36, 'ascii');
  buf.writeUInt32LE(dataSize, 40);
  for (let i = 0; i < numSamples; i += 1) {
    const sample = Math.sin((2 * Math.PI * freqHz * i) / sampleRate) * amplitude;
    buf.writeInt16LE(Math.round(sample * 32767), 44 + i * 2);
  }
  return buf;
}

function makeSpatialScope(id, w, d, extra = {}) {
  return {
    id,
    tag: 'Scope',
    title: id,
    parent: id.split('/').slice(0, -1).join('/') || null,
    w,
    d,
    heightZ: 3,
    unit: '1m',
    baseBiome: 'URBAN_CORE',
    status: 'ACTIVE',
    regions: [],
    worldEdges: [],
    zones: [],
    routes: [],
    frames: [],
    stickers: [],
    actors: [],
    lights: [],
    ...extra,
  };
}

function buildSpatialBundleV2({ bundleId, bundleRevision, beatDurationSeconds, assetBytes, heroEntityId, computeJcsDigest }) {
  const assetSha = crypto.createHash('sha256').update(assetBytes).digest('hex');
  const d1 = Number((beatDurationSeconds * 0.45).toFixed(3));
  const d2 = Number((beatDurationSeconds - d1).toFixed(3));
  const totalDur = Number((d1 + d2).toFixed(3));
  const scopes = {
    '/world': makeSpatialScope('/world', 40, 40, {
      tag: 'World',
      parent: null,
      frames: [
        {
          id: 'alley_slot',
          x: 8,
          y: 8,
          w: 16,
          d: 16,
          heightZ: 3,
          fill: 'stone_flagstone',
          stroke: 'none',
          enclosure: 'outdoor_deck',
          foundation: 'flatten_terrace',
          childScope: '/world/alley',
        },
      ],
    }),
    '/world/alley': makeSpatialScope('/world/alley', 16, 16, {
      stickers: [
        { id: 'lantern_prop', type: 'CUSTOM', x: 5, y: 5, w: 0.4, d: 0.4, h: 0.5, facing: 'S', layer: 'L4' },
      ],
      lights: [
        { id: 'cam_main', type: 'CAMERA_VIEW', x: 8, y: 14, z: 1.7, elevationZ: 1.7, yaw: 0, pitch: -8, fov: 55 },
      ],
    }),
  };

  const sceneJsx = [
    `<Scene id="alley_beat" at="/world/alley" duration={${totalDur}} fps={24}>`,
    '  <Cast>',
    '    <Actor id="lyra" name="Lyra" at={[2, 4]} facing="E" />',
    '  </Cast>',
    '  <Set>',
    '    <Env timeOfDay={21} />',
    '  </Set>',
    `  <Beat t={0} duration={${d1}} tpId="tp_0001" label="Enter">`,
    '    <Shot camera="#cam_main" />',
    `    <Walk actor="lyra" to={[6, 4]} end={${d1}} />`,
    `    <Move ref="#lantern_prop" to={[4.5, 4.5]} t={0} dur={${d1}} />`,
    '  </Beat>',
    `  <Beat t={${d1}} duration={${d2}} tpId="tp_0002" label="Inspect">`,
    '    <Shot type="medium" on="lyra" push={0.12} orbit={15} />',
    `    <Walk actor="lyra" to={[9, 6]} end={${totalDur}} />`,
    '  </Beat>',
    '</Scene>',
  ].join('\n');

  const assetManifest = [
    {
      logicalName: 'models/standin.glb',
      sha256: assetSha,
      mimeType: 'model/gltf-binary',
      byteLength: assetBytes.byteLength,
    },
  ];
  const entityBindings = [
    {
      localInstanceId: 'lyra',
      opaqueEntityRef: heroEntityId || 'ent_01JH8X9Z2B4C5D6E7F8G9H0J1K',
      representationRevision: 1,
    },
  ];
  const scenes = { alley_beat: sceneJsx };
  const sceneLanguageVersion = '2.0.0';
  const contentDigest = computeJcsDigest({
    bundleId,
    bundleRevision,
    units: 'meters',
    sceneLanguageVersion,
    assetManifest,
    entityBindings,
    scopes,
    scenes,
    cameraRigs: [],
  });

  const payload = {
    contract: 'spatial.world_bundle/2',
    version: 2,
    bundleId,
    bundleRevision,
    contentDigest,
    units: 'meters',
    handedness: 'right_handed_y_up',
    colorSpace: 'srgb',
    timebase: { kind: 'seconds' },
    sceneLanguageVersion,
    assetManifest,
    entityBindings,
    activeScopeId: '/world/alley',
    scopeStack: ['/world', '/world/alley'],
    scopes,
    scopePrompts: [],
    scenes,
    cameraRigs: [],
  };

  return { payload, scopes, sceneJsx };
}

const TEST_PREFIX = `w5chaos_${crypto.randomUUID().slice(0, 8)}`;
const USER_A = '55555555-5555-4555-8555-555555555551';
const USER_B = '66666666-6666-4666-8666-666666666662';
const PROJ_A = `${TEST_PREFIX}_proj_a`;
const PROJ_B = `${TEST_PREFIX}_proj_b`;
const MASTER_KEY = crypto.randomBytes(32);
const SYNTHETIC_SECRET_A = 'hf_chaos_secret_tenantA_9911';
const SYNTHETIC_SECRET_B = 'hf_chaos_secret_tenantB_8822';

let sql;
let storyMod;
let storyStoreMod;
let mediaMod;
let mediaExifMod;
let mediaShotMod;
let mediaComicMod;
let mediaFlipbookMod;
let mediaPerceivableMod;
let spatialEngineMod;
let spatialHostMod;
let skillsMod;
let sharpMod;
let fakeHiggsfield;
let egressGuard;
let tempWorkDir;
let storyStore;
let capturedLogs = [];

describe('Wave 5 T-18: Local Integrated Chaos, No-Egress Proof, <$6/2k-TP & Cross-Repo E2E', () => {
  before(async () => {
    egressGuard = installStrictNoEgressGuard();
    sql = postgres(DB_CONFIG);
    const [{ ok }] = await sql`SELECT 1 AS ok`;
    assert.equal(ok, 1);

    tempWorkDir = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-w5-chaos-'));
    fakeHiggsfield = await startLoopbackFakeHiggsfieldServer();

    const storyAtomBase = path.relative(PORTAL_ROOT, siblingRepo('story-atom', 'src', 'v2-store'));
    const mediaBase = path.relative(PORTAL_ROOT, siblingRepo('morpheus-media', 'src', 'v2'));
    const spatialBase = fsSync.existsSync(path.join(siblingRepo('SpatialLang'), 'dist', 'engine', 'index.js'))
      ? path.relative(PORTAL_ROOT, siblingRepo('SpatialLang'))
      : path.join('Worktrees', 'morpheus-v2-spatiallang');

    const [
      sComp,
      sStore,
      mCore,
      mExif,
      mShot,
      mComic,
      mFlip,
      mPerc,
      spEng,
      spHost,
      sk,
      sh,
    ] = await Promise.all([
      loadPortalModule(storyAtomBase, 'src', 'v2-comprehension', 'index.mjs'),
      loadPortalModule(storyAtomBase, 'src', 'v2-store', 'index.mjs'),
      loadPortalModule(mediaBase, 'src', 'v2', 'index.mjs'),
      loadPortalModule(mediaBase, 'src', 'v2', 'references', 'exif-and-stapling.mjs'),
      loadPortalModule(mediaBase, 'src', 'v2', 'shot-packet', 'compiler.mjs'),
      loadPortalModule(mediaBase, 'src', 'v2', 'assembly', 'comic-correction.mjs'),
      loadPortalModule(mediaBase, 'src', 'v2', 'assembly', 'comic-flipbook.mjs'),
      loadPortalModule(mediaBase, 'src', 'v2', 'validators', 'perceivable.mjs'),
      loadPortalModule(spatialBase, 'dist', 'engine', 'index.js'),
      loadPortalModule(spatialBase, 'dist', 'hosts', 'node', 'index.js'),
      loadPortalModule(path.relative(PORTAL_ROOT, siblingRepo('morpheus-skills', 'src')), 'src', 'index.mjs'),
      loadPortalModule(mediaBase, 'node_modules', 'sharp', 'lib', 'index.js'),
    ]);

    storyMod = sComp;
    storyStoreMod = sStore;
    mediaMod = mCore;
    mediaExifMod = mExif;
    mediaShotMod = mShot;
    mediaComicMod = mComic;
    mediaFlipbookMod = mFlip;
    mediaPerceivableMod = mPerc;
    spatialEngineMod = spEng;
    spatialHostMod = spHost;
    skillsMod = sk;
    sharpMod = sh.default || sh;

    storyStore = storyStoreMod.createStoryV2Store({ sql });
  });

  after(async () => {
    if (egressGuard) egressGuard.restore();
    if (fakeHiggsfield) await fakeHiggsfield.close();
    if (sql) {
      await sql`DELETE FROM studio_private.user_connections WHERE owner_auth_id IN (${USER_A}::uuid, ${USER_B}::uuid)`;
      await sql`DELETE FROM studio_private.conversations WHERE project_id LIKE ${TEST_PREFIX + '%'}`;

      await sql`DELETE FROM media_private.domain_effect_permits WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.domain_inbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.domain_command_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.job_attempts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.retry_episodes WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.jobs WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.shot_packets WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.assets WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;

      await sql`DELETE FROM spatial_private.capture_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM spatial_private.check_reports WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM spatial_private.staged_scenes WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM spatial_private.world_bundles WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM spatial_private.worlds WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM spatial_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM spatial_private.domain_command_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM spatial_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;

      await sql`DELETE FROM story_private.advisory_notices WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM story_private.domain_inbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM story_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM story_private.domain_command_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM story_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM story_private.projects WHERE project_id LIKE ${TEST_PREFIX + '%'}`;

      await sql`DELETE FROM runtime_private.handoff_traces WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.handoffs WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.checkpoints WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.agent_sessions WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.attempts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.steps WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.runs WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.hook_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.outbox_delivery_cursors WHERE owner_auth_id IN (${USER_A}::uuid, ${USER_B}::uuid)`;
      await sql`DELETE FROM runtime_private.test_credit_guard WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.policy_snapshots WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql.end();
    }
    if (tempWorkDir) {
      await fs.rm(tempWorkDir, { recursive: true, force: true });
    }
  });

  it('T35 & Release Lock: enforces strict no-egress guard (blocking external HTTP) and verifies pinned release lock', async () => {
    const lockCheck = verifyReleaseLock({
      contractsModule: await import('@morpheus/contracts'),
      contractsDir: siblingRepo('morpheus-contracts', 'package.json'),
      runtimeDir: RUNTIME_ROOT,
    });
    assert.equal(lockCheck.valid, true);
    assert.equal(ModelRegistry.provider, 'higgsfield');

    // Attempt external outbound HTTP calls to Anthropic, Higgsfield, and hosted Supabase -> MUST throw ERR_NETWORK_EGRESS_BLOCKED
    await assert.rejects(
      () => globalThis.fetch('https://api.anthropic.com/v1/messages'),
      (err) => err.code === 'ERR_NETWORK_EGRESS_BLOCKED',
    );
    await assert.rejects(
      () => globalThis.fetch('https://platform.higgsfield.ai/google/nano-banana-2.1'),
      (err) => err.code === 'ERR_NETWORK_EGRESS_BLOCKED',
    );
    await assert.rejects(
      () => globalThis.fetch('https://kvxxkubbdhexasypmvil.supabase.co/rest/v1/'),
      (err) => err.code === 'ERR_NETWORK_EGRESS_BLOCKED',
    );
    assert.equal(egressGuard.blockedAttempts.length, 3);
  });

  it('Concurrent 2-Tenant E2E Pipeline + T34 Faults + T41 CallMesh Outage + <$6/2k-TP Cost + Zero Secret Leaks', async () => {
    // -----------------------------------------------------------------------
    // 1. Provision isolated BYO Vault secrets (AES-256-GCM) for Tenant A & Tenant B
    // -----------------------------------------------------------------------
    const [connA, connB] = await Promise.all([
      sql.begin(async (tx) => {
        await tx.unsafe('SET LOCAL ROLE role_studio_app');
        await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: USER_A, role: 'authenticated' })}, true)`;
        return upsertUserConnection(tx, {
          ownerAuthId: USER_A,
          provider: 'higgsfield_api_key',
          authMode: 'api_key',
          plaintextSecret: SYNTHETIC_SECRET_A,
          masterKey: MASTER_KEY,
        });
      }),
      sql.begin(async (tx) => {
        await tx.unsafe('SET LOCAL ROLE role_studio_app');
        await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: USER_B, role: 'authenticated' })}, true)`;
        return upsertUserConnection(tx, {
          ownerAuthId: USER_B,
          provider: 'higgsfield_api_key',
          authMode: 'api_key',
          plaintextSecret: SYNTHETIC_SECRET_B,
          masterKey: MASTER_KEY,
        });
      }),
    ]);
    assert.equal(connA.keyHintLast4, '9911');
    assert.equal(connB.keyHintLast4, '8822');

    // Cross-tenant vault isolation check: User B cannot read User A's masked row or decrypt with wrong AAD
    const userBReadsA = await sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_studio_app');
      await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: USER_B, role: 'authenticated' })}, true)`;
      return listMaskedUserConnections(tx, USER_A);
    });
    assert.equal(userBReadsA.length, 0);

    const rawVaultA = await sql`
      SELECT ciphertext_b64, iv_b64, auth_tag_b64 FROM studio_private.user_connections
      WHERE owner_auth_id = ${USER_A}::uuid AND provider = 'higgsfield_api_key'
    `;
    assert.throws(() =>
      decryptByoSecret({
        ciphertextB64: rawVaultA[0].ciphertext_b64,
        ivB64: rawVaultA[0].iv_b64,
        authTagB64: rawVaultA[0].auth_tag_b64,
        masterKey: MASTER_KEY,
        ownerAuthId: USER_B,
        provider: 'higgsfield_api_key',
      }),
    );

    // -----------------------------------------------------------------------
    // 2. Programmatic <$6 / 2,000-TP Cost Accounting (tp-spike/run-01 + story-twostep-v2)
    // -----------------------------------------------------------------------
    const spikeAnalysisPath = path.join(
      PORTAL_ROOT,
      'domains',
      'business',
      'Projects',
      'MorpheusWire',
      'Experiments',
      '2026-11-17-tp-pool-density-spike',
      'run-01',
      'analysis.json',
    );
    const spikeAnalysis = JSON.parse(fsSync.readFileSync(spikeAnalysisPath, 'utf8'));
    const costProjection = storyMod.estimateTwoStep2000TpCost({ poolSize: 50, outTokensPerTp: 105.2 });
    assert.equal(costProjection.poolSize, 50);
    assert.equal(costProjection.step2Calls, 40);
    assert.equal(Number(costProjection.totalUsd2000Tp.toFixed(2)), 5.88);
    assert.equal(costProjection.under6Usd, true);
    assert.ok(spikeAnalysis.pool_b_50tp?.projected_2000_tp_cost_usd_sparse <= 6.0 || costProjection.totalUsd2000Tp < 6.0);

    // -----------------------------------------------------------------------
    // 3. Boot 2 Concurrent Tenant Projects: Story Atom v2 -> SpatialLang -> Skills -> Media v2 -> Runtime
    // -----------------------------------------------------------------------
    const storageKey = resolveLocalStorageServiceKey();
    const fsAssetStore = mediaMod.createLocalParityFsAssetStore({
      rootDir: path.join(tempWorkDir, 'parity-fs-buckets'),
    });
    const supabaseAssetStore = storageKey
      ? mediaMod.createAssetStore({
          backend: 'local-parity-storage',
          supabaseUrl: STORAGE_URL,
          serviceKey: storageKey,
        })
      : null;

    // Seed qualification <= 300 credit guard & 8-flag policy snapshots for both tenants
    for (const [proj, usr] of [[PROJ_A, USER_A], [PROJ_B, USER_B]]) {
      await upsertQualificationCreditGuard(sql, {
        guardId: `guard_${proj}`,
        harnessName: 'wave5_t18_chaos',
        projectId: proj,
        ownerAuthId: usr,
        maxTestCredits: 300,
        usedTestCredits: 0,
      });
      await insertPolicySnapshot(sql, {
        projectId: proj,
        ownerAuthId: usr,
        policyRevision: 1,
        executionMode: 'authoritative',
        flags: {
          ...DEFAULT_POLICY_FLAGS,
          CANDIDATE_ENGINE_ENABLED: true,
          CANDIDATE_EMERGENCY_STOP: false,
          DARK_LAUNCH: false,
          STORY_ATOM_TWO_STEP_ENABLED: true,
          AGENT_SESSION_EXECUTION_ENABLED: true,
        },
      });
    }

    // Initialize runtime 16-surface door + 19 hooks + media store + vault resolver
    const registry = createHookRegistry();
    assert.equal(MORPHEUS_SURFACES.length, 16);
    assert.equal(LIFECYCLE_BOUNDARIES.length, 19);
    const hookDispatcher = createHookDispatcher({ registry, sql });
    const dispatcher = createRuntimeDispatcher({ sql, masterKey: MASTER_KEY, hookRegistry: registry, hookDispatcher });

    const accountSelectionPort = {
      async getSelectedHiggsfieldConnection({ ownerAuthId }) {
        return sql.begin(async (tx) => {
          await tx.unsafe('SET LOCAL ROLE role_studio_app');
          await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: ownerAuthId, role: 'authenticated' })}, true)`;
          const rows = await listMaskedUserConnections(tx, ownerAuthId);
          const first = rows[0];
          if (!first) return null;
          return {
            connection_id: `conn_${ownerAuthId.slice(0, 8)}`,
            owner_auth_id: ownerAuthId,
            provider: first.provider,
            auth_mode: 'api_key',
            key_hint_last4: first.keyHintLast4,
            status: first.status,
          };
        });
      },
    };
    // Studio-shaped composition (cloud-studio/studio/v2-media-host.mjs): the Media owner runs as the
    // candidate implementation and every provider call passes Runtime's permit gateway.
    const mediaStore = mediaMod.createMediaStore({ sql, accountSelectionPort, callerImpl: 'candidate' });
    const credentialResolver = createVaultCredentialResolver({ sql, masterKey: MASTER_KEY });
    const providerGateway = createProjectProviderGateway({
      sql,
      readGrant: (entry) => mediaStore.getWriteContext({ ownerAuthId: entry.ownerAuthId, principalId: entry.ownerAuthId, projectId: entry.projectId }),
    });
    const projectOfOwner = new Map([[USER_A, PROJ_A], [USER_B, PROJ_B]]);
    const providerPort = mediaMod.createHiggsfieldProviderPort({
      resolveCredential: credentialResolver,
      apiBaseUrl: fakeHiggsfield.baseUrl,
      log: (ev) => capturedLogs.push(ev),
      runProviderEffect: (entry) => providerGateway({ ...entry, projectId: projectOfOwner.get(entry.ownerAuthId) }),
    });

    async function makePortraitExif6Fixture() {
      const markerSvg = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="100%" height="100%" fill="#00ff44"/></svg>');
      return sharpMod({
        create: { width: 480, height: 320, channels: 3, background: '#1c2b4a' },
      })
        .composite([{ input: markerSvg, left: 0, top: 0 }])
        .withMetadata({ orientation: 6 })
        .jpeg({ quality: 92 })
        .toBuffer();
    }

    async function makeComicPanelPng(bg = '#1a233a') {
      return sharpMod({
        create: { width: 400, height: 600, channels: 3, background: bg },
      })
        .composite([
          {
            input: Buffer.from(
              '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600">' +
              '<rect x="24" y="24" width="240" height="90" rx="14" fill="#ffffff" stroke="#111111" stroke-width="3"/>' +
              '<rect x="30" y="470" width="340" height="80" rx="8" fill="#1a233a" stroke="#ffffff" stroke-width="2"/>' +
              '</svg>',
            ),
            left: 0,
            top: 0,
          },
        ])
        .png()
        .toBuffer();
    }

    async function runTenantWorkflow({ projectId, ownerAuthId, heroName, lineText, flipbookBg }) {
      // 3a. Story Atom v2: Create Project + 50-TP Two-Step Comprehension (offline fake invokers) + Dual Time Anchors
      await storyStore.createProject({
        projectId,
        ownerAuthId,
        title: `Chaos Project ${heroName}`,
      });

      const scriptText = [
        `INT. RAINY ALLEY - NIGHT`,
        `${heroName} steps under the brass streetlamp and inspects the sealed envelope.`,
        `${heroName}: "${lineText}"`,
        `${heroName} raises the lantern and checks the courtyard gate.`,
      ].join('\n');

      const sliced = storyMod.sliceSourceToTimePoints(scriptText, { sourceId: `src_${projectId}` });
      const pools = storyMod.buildStep2Pools(sliced.slices, { poolSize: 50, margin: 2 });
      assert.equal(pools.length, 1);

      const twoStepRes = await storyMod.runTwoStepComprehension({
        projectId,
        sourceId: `src_${projectId}`,
        slicesResult: sliced,
        poolSize: 50,
        margin: 2,
        policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: true },
        invokeStep1: async () => ({
          parsed: {
            entities: [
              { slug: heroName.toLowerCase(), name: heroName, cls: 'character', aliases: [], appearance: 'raincoat', first_tp: 'tp_0001' },
              { slug: 'rainy_alley', name: 'Rainy Alley', cls: 'location', aliases: [], appearance: 'wet cobblestones', first_tp: 'tp_0001' },
            ],
            known_facts: [
              { subj: heroName.toLowerCase(), pred: 'carries', obj: 'lantern', scope: 'time_local', unc: 'none', tps: ['tp_0001'] },
            ],
          },
          receipt: { usage: { input_tokens: 100, cache_creation_input_tokens: 400, output_tokens: 120 } },
        }),
        invokeStep2: async ({ pool }) => ({
          parsed: {
            phase: 'time_graph',
            time_points: pool.coreTpIds.map((tpId, i) => ({
              tp: Number.parseInt(tpId.slice(3), 10),
              d: 2.1,
              s: 'seq_01:c',
              ...(i === 0 ? { l: 'e2', p: ['e1'] } : {}),
              a: `${heroName} moves through the alley.`,
              ...(i === 0 ? { dlg: [['e1', 'p', 'u_01', 'k', 'k', lineText]] } : {}),
            })),
          },
          receipt: { usage: { input_tokens: 50, cache_read_input_tokens: 400, output_tokens: 180 } },
        }),
      });
      assert.equal(twoStepRes.status, 'completed');
      assert.equal(twoStepRes.timePoints[0].timeAnchorMode, 'opus_context');

      const heroEntityId = twoStepRes.frozenBundle.lexicon.entities[0].entityId;
      assert.ok(storyStoreMod.isEntityUlid(heroEntityId));

      // Apply Dual Time Anchors (opus_context -> audio_first_tts)
      const anchored = await storyMod.resolveTimeAnchors({
        timePoints: twoStepRes.timePoints,
        timeAnchorMode: 'audio_first_tts',
        ttsSynthesize: async (tp) => ({
          audio_anchor_asset_id: `tts_${projectId}_${tp.tp_id}`,
          duration_seconds: tp.tp_id === 'tp_0001' ? 2.65 : 1.95,
          modelId: 'text2speech_v2',
          provider: 'higgsfield',
        }),
      });
      assert.equal(anchored.audioLockedBeforeVisuals, true);

      // Persist source, Class Lexicon entity, TimePoints, Dual-Index cards & Wardrobe-vs-State conflict into story_private
      await storyStore.upsertSource({
        projectId,
        ownerAuthId,
        requestId: `src_req_${projectId}`,
        sourceId: `src_${projectId}`,
        sourceSha256: sliced.source_sha256,
        assetId: `ast_src_${projectId}`,
      });
      await storyStore.upsertClassLexiconEntity({
        projectId,
        ownerAuthId,
        requestId: `ent_req_${projectId}`,
        entityId: heroEntityId,
        canonicalName: heroName.toLowerCase(),
        displayLabel: heroName,
        entityClass: 'character',
        baseAppearance: 'dark raincoat',
        evidenceTps: ['tp_0001'],
      });
      await storyStore.upsertTimePoints({
        projectId,
        ownerAuthId,
        requestId: `tps_req_${projectId}`,
        sourceId: `src_${projectId}`,
        timePoints: anchored.timePoints.map((tp) => ({
          ...tp,
          source_text: sliced.slices.find((s) => s.tp_id === tp.tp_id)?.text || '',
        })),
      });

      // An audio-locked TP keeps its measured duration: a bare user edit is refused by the owner.
      await assert.rejects(
        storyStore.patchTimePoint({
          projectId,
          ownerAuthId,
          requestId: `tp_patch_locked_${projectId}`,
          sourceId: `src_${projectId}`,
          tpId: 'tp_0001',
          expectedRevision: 1,
          patch: { duration_seconds: 3.1, duration_source: 'user_edit' },
        }),
        (err) => err.code === 'invalid_audio_anchor',
      );
      // Patch TP duration mutably (story.patchTimePoint) after explicitly releasing the audio anchor.
      const patchedTp = await storyStore.patchTimePoint({
        projectId,
        ownerAuthId,
        requestId: `tp_patch_${projectId}`,
        sourceId: `src_${projectId}`,
        tpId: 'tp_0001',
        expectedRevision: 1,
        patch: { timeAnchorMode: 'opus_context', audio_anchor_asset_id: null, duration_seconds: 3.1, duration_source: 'user_edit' },
      });
      assert.equal(patchedTp.timePoint.durationSeconds, 3.1);

      // Dual Link Index + Wardrobe-vs-State conflict alert via story.patchCard
      await storyStore.patchCard({
        projectId,
        ownerAuthId,
        requestId: `ward_req_${projectId}`,
        operation: 'create',
        targetId: `card_ward_${projectId}`,
        cardType: 'wardrobe',
        naturalKey: `@wardrobe:${heroName.toLowerCase()}_coat`,
        facets: { entityId: heroEntityId, garmentSummary: 'sleeveless vest over tunic' },
      });
      const statePatch = await storyStore.patchCard({
        projectId,
        ownerAuthId,
        requestId: `state_req_${projectId}`,
        operation: 'create',
        targetId: `card_state_${projectId}`,
        cardType: 'state',
        naturalKey: `@state:${heroName.toLowerCase()}_damaged`,
        facets: { entityId: heroEntityId, wardrobeCardId: `card_ward_${projectId}`, wearTags: ['sleeve_tear'] },
      });
      assert.ok(statePatch.conflictAlerts.length >= 1, 'Expected nonblocking Wardrobe-vs-State advisory');

      const readPort = storyStore.createStoryReadPort();
      const dualRes = await readPort.resolveLinks({
        projectId,
        ownerAuthId,
        references: [
          { kind: 'entity', ref: heroEntityId },
          { kind: 'card', ref: `@wardrobe:${heroName.toLowerCase()}_coat` },
        ],
      });
      assert.equal(dualRes.valid, true, JSON.stringify(dualRes.errors));

      // -----------------------------------------------------------------------
      // 3b. SpatialLang (@spatiallang/engine): WorldBundleV2 staging + sample() seek + Zero Dead Frames + spatial_private
      // -----------------------------------------------------------------------
      const spatialWs = path.join(tempWorkDir, `spatial_${projectId}`);
      await fs.mkdir(spatialWs, { recursive: true });
      const standinBytes = Buffer.from('FAKE_GLB_STANDIN_BYTES_V2');
      const standinSha = spatialEngineMod.sha256Hex(standinBytes);
      const bundleV1 = buildSpatialBundleV2({
        bundleId: `bnd_${projectId}`,
        bundleRevision: 1,
        beatDurationSeconds: patchedTp.timePoint.durationSeconds,
        assetBytes: standinBytes,
        heroEntityId,
        computeJcsDigest: spatialEngineMod.computeJcsDigest,
      });

      const stagedV1 = await spatialHostMod.stageAndCommitWorldBundle({
        workspaceRoot: spatialWs,
        bundle: bundleV1.payload,
        attachments: [{ logicalName: 'models/standin.glb', bytes: standinBytes }],
      });
      assert.equal(stagedV1.ok, true, JSON.stringify(stagedV1));
      assert.equal(stagedV1.pointer.bundleRevision, 1);

      const spEngine = spatialEngineMod.createSpatialEngine();
      const compiled = await spEngine.compile(
        {
          contract: 'spatial.scene_request/1',
          requestId: `sp_comp_${projectId}`,
          bundleId: bundleV1.payload.bundleId,
          bundleRevision: 1,
          sceneId: 'alley_beat',
          scopes: bundleV1.scopes,
          scenes: { alley_beat: bundleV1.sceneJsx },
          assetManifest: bundleV1.payload.assetManifest,
        },
        {
          has: (n) => n === 'models/standin.glb',
          resolve: (n) => (n === 'models/standin.glb'
            ? { logicalName: n, sha256: standinSha, mimeType: 'model/gltf-binary', byteLength: standinBytes.byteLength }
            : null),
        },
      );
      assert.equal(compiled.ok, true);

      // Motionmaxxing seek-equivalence invariant: forward vs reverse vs shuffled sample(handle, t)
      const times = [0.25, 0.9, 1.85, 2.75];
      const forward = times.map((t) => spEngine.sample(compiled.handle, { seconds: t }));
      const reversed = [...times].reverse().map((t) => spEngine.sample(compiled.handle, { seconds: t })).reverse();
      assert.deepEqual(forward, reversed);

      const spatialReport = spEngine.check(compiled.handle, {
        deadFrameWindowMs: 200,
        fpsMeasured: 24,
        renderedFrameCount: 72,
      });
      const zdfDiag = spatialEngineMod.getCheckReportDiagnostics(spatialReport);
      assert.equal(zdfDiag.zeroDeadFrames.passed, true);

      // Persist into spatial_private
      await sql`
        INSERT INTO spatial_private.domain_write_fences (
          project_id, owner_auth_id, boundary_id, active_implementation, store_generation, epoch, lifecycle_state
        ) VALUES (
          ${projectId}, ${ownerAuthId}::uuid, 'spatial', 'v2_primary', 1, 1, 'active'
        )
      `;
      const spStore = new spatialHostMod.SpatialPrivateStore(sql);
      const spCtx = { projectId, ownerAuthId, principalId: ownerAuthId, expectedEpoch: 1 };
      await spStore.upsertWorld(spCtx, { worldId: `wld_${projectId}`, title: `Alley ${heroName}` });
      await spStore.commitBundleAndScene(spCtx, {
        requestId: `sp_commit_${projectId}`,
        worldId: `wld_${projectId}`,
        bundle: bundleV1.payload,
        stagedSceneId: `scn_${projectId}`,
        tpSpan: anchored.timePoints.map((t) => t.tp_id),
        scenePayload: { sceneId: 'alley_beat', durationSeconds: patchedTp.timePoint.durationSeconds },
      });
      await spStore.recordCheckReport(spCtx, {
        worldId: `wld_${projectId}`,
        stagedSceneId: `scn_${projectId}`,
        report: spatialReport,
      });

      // -----------------------------------------------------------------------
      // 3c. @morpheus/skills: 5-block Prompt Economy + whereToFix/howToFix Conflict Alert
      // -----------------------------------------------------------------------
      const compiledSkill = skillsMod.compilePromptEconomy({
        role: { layer: 'worker', description: `Compile visual shot for ${heroName}` },
        contract: {
          contractId: 'media.shot_packet/1',
          objective: `Compose active directing brief for ${heroName}`,
          tools: [
            { name: 'media.prepareShot', scope: 'job' },
            { name: 'story.context.read', scope: 'job' },
          ],
        },
        boundary: [
          'Read only job-scoped context.',
          'Never emit internal database IDs or unleased dispatch calls.',
        ],
        inputs: {
          styleSheetApproved: true,
          sceneLabel: 'Rainy Alley',
        },
        output: 'Return shot directing cues only.',
        shotProse: `${heroName} pauses beneath a flickering lantern in rain.`,
        entityRefs: [
          {
            entityId: heroEntityId,
            name: heroName,
            entityKind: 'character',
            hasStateChange: false,
            referenceType: 'Character sheet',
          },
        ],
      });
      assert.equal(compiledSkill.ok, true, JSON.stringify(compiledSkill.errors));
      assert.deepEqual(Object.keys(compiledSkill.blocks), ['ROLE', 'CONTRACT', 'BOUNDARY', 'INPUTS', 'OUTPUT']);

      const conflictAlerts = skillsMod.detectPromptAndWardrobeConflicts({
        wardrobeCards: [
          { cardId: `card_ward_${projectId}`, entityId: heroEntityId, garment: 'sleeveless vest' },
        ],
        stateCards: [
          { cardId: `card_state_${projectId}`, entityId: heroEntityId, wardrobeCardId: `card_ward_${projectId}`, wear: ['sleeve_tear'] },
        ],
      });
      assert.equal(conflictAlerts.length, 1);
      assert.equal(conflictAlerts[0].blocking, false);
      assert.ok(conflictAlerts[0].whereToFix.primaryCardId);
      assert.ok(conflictAlerts[0].howToFix);

      // -----------------------------------------------------------------------
      // 3d. morpheus-media v2: EXIF-1 ShotPacket + Comic Correction + Voiced Flipbook MP4 + Storage/DB Queue
      // -----------------------------------------------------------------------
      const rawExif6 = await makePortraitExif6Fixture();
      const normalized = await mediaExifMod.normalizeOrientedCanvas(rawExif6);
      assert.equal(normalized.orientation, 1);
      assert.equal(normalized.width, 320);
      assert.equal(normalized.height, 480);

      const stapledChar = await mediaExifMod.stampIdentityLabel(normalized.bytes, {
        label: heroName,
        entityId: heroEntityId,
      });
      assert.equal(mediaExifMod.verifyScaledLabelLegibility({
        sourceWidth: stapledChar.width,
        sourceHeight: stapledChar.height,
        fontSizePx: stapledChar.transformSpec.fontSizePx,
      }).fontLegible, true);

      const styleDeriv = await mediaExifMod.createDeliveryDerivative({
        cleanOriginalBytes: normalized.bytes,
        staplingPolicy: 'center_yellow_style_exclusion',
      });
      assert.equal(styleDeriv.orientation, 1);

      const shotCompiled = await mediaShotMod.compileShotPacket({
        projectId,
        outputWorkspaceId: `ws_${projectId}`,
        shotId: `shot_${projectId}`,
        medium: 'film_cut',
        presentationPlanRevision: 1,
        method: 'reference_guided',
        timeAnchorMode: 'supplied_audio',
        timePoints: [{
          tp_id: 'tp_0001',
          ordinal: 1,
          duration_seconds: patchedTp.timePoint.durationSeconds,
          action_summary: `${heroName} checks the lantern.`,
          dialogue: [{ speaker_entity_id: heroEntityId, delivery_mode: 'physically_spoken', text: lineText }],
        }],
        suppliedAudioAnchors: {
          tp_0001: {
            audio_anchor_asset_id: `tts_${projectId}_tp_0001`,
            duration_seconds: patchedTp.timePoint.durationSeconds,
            url: `https://assets.local/tts_${projectId}_tp_0001.mp3`,
          },
        },
        references: [
          {
            role: 'style_sheet',
            assetId: `ast_style_${projectId}`,
            cleanOriginalSha256: normalized.sha256,
            derivativeSha256: styleDeriv.derivativeSha256,
            exifOrientation: 1,
            displayLabel: 'Noir Ink',
          },
          {
            role: 'character_sheet',
            assetId: `ast_char_${projectId}`,
            cleanOriginalSha256: normalized.sha256,
            derivativeSha256: stapledChar.derivativeSha256,
            exifOrientation: 1,
            displayLabel: heroName,
          },
        ],
        entityBindings: [
          { entityId: heroEntityId, displayLabel: heroName, entityKind: 'character', hasStateChange: false, referenceRoleUsed: 'character_sheet' },
        ],
        actionProse: `${heroName} steps under the wet awning and raises her lantern.`,
      });
      assert.equal(shotCompiled.structuralValidation.passed, true);
      assert.equal(shotCompiled.providerRequest.modelId, 'seedance_2_5');
      assert.equal(shotCompiled.shotPacket.orderedSlots.at(-1).role, 'style_sheet');
      assert.equal(FIVE_GROUP_SLOT_ORDER.style_sheet, 5);

      // Smart Baseline Reuse guard: altered state MUST reject fallback to unaltered character_sheet
      await assert.rejects(
        () =>
          mediaShotMod.compileShotPacket({
            projectId,
            outputWorkspaceId: `ws_${projectId}`,
            shotId: `shot_bad_${projectId}`,
            medium: 'film_cut',
            presentationPlanRevision: 1,
            method: 'reference_guided',
            timeAnchorMode: 'opus_context',
            timePoints: [{
              tp_id: 'tp_0001',
              ordinal: 1,
              duration_seconds: 2.0,
              action_summary: `${heroName} wears torn sleeve.`,
              dialogue: [],
            }],
            references: [
              {
                role: 'character_sheet',
                assetId: `ast_char_${projectId}`,
                cleanOriginalSha256: normalized.sha256,
                derivativeSha256: stapledChar.derivativeSha256,
                exifOrientation: 1,
                displayLabel: heroName,
              },
              {
                role: 'style_sheet',
                assetId: `ast_style_${projectId}`,
                cleanOriginalSha256: normalized.sha256,
                derivativeSha256: styleDeriv.derivativeSha256,
                exifOrientation: 1,
                displayLabel: 'Noir Ink',
              },
            ],
            entityBindings: [
              { entityId: heroEntityId, displayLabel: heroName, entityKind: 'character', hasStateChange: true, referenceRoleUsed: 'character_sheet' },
            ],
            actionProse: `${heroName} steps under the wet awning.`,
          }),
        (err) => err.code === 'missing_state_reference' && Array.isArray(err.conflictAlerts) && err.conflictAlerts.length === 1,
      );

      // Graphical Comic Correction Layer (Nano Banana 2.1 artwork preserved, crisp SVG lettering via sharp)
      const comicArtPng = await makeComicPanelPng(flipbookBg);
      const comicInspection = mediaComicMod.inspectComicPage({
        expectedDialogues: [{
          balloon_id: 'b1',
          balloon_bbox: { x: 24, y: 24, width: 240, height: 90, unit: 'px' },
          text: lineText,
          balloon_type: 'speech',
          reading_order: 0,
          speaker_entity_id: heroEntityId,
          font_spec: { family: 'Arial', size_px: 16, color: '#111111' },
        }],
        ocrObservations: [{ balloon_id: 'b1', text: 'G@RBL3D' }],
      });
      assert.equal(comicInspection.needsCorrection, true);

      const correctedComic = await mediaComicMod.applyComicCorrectionLayer({
        imageBytes: comicArtPng,
        projectId,
        outputWorkspaceId: `ws_comic_${projectId}`,
        pageShotId: `pg_01_${projectId}`,
        findings: comicInspection.findings,
      });
      assert.equal(correctedComic.perceivableReceipt.status, 'passed');

      // Animated Voiced Comic Flipbook MP4 via local ffmpeg
      const wavAudio = makeSineWavBuffer({ durationSeconds: 1.1 });
      const flipPageBytes = await sharpMod(correctedComic.compositedBytes).resize(480, 720).png().toBuffer();
      const flipMp4 = await mediaFlipbookMod.renderComicFlipbookMp4({
        flipbookId: `flip_${projectId}`,
        projectId,
        outputWorkspaceId: `ws_comic_${projectId}`,
        timeAnchorMode: 'audio_first_tts',
        width: 480,
        height: 720,
        pages: [{
          page_shot_id: `pg_01_${projectId}`,
          page_number: 1,
          tp_span: ['tp_0001', 'tp_0001'],
          duration_seconds: 1.1,
          clean_art_asset_id: `ast_comic_clean_${projectId}`,
          composited_asset_id: `ast_comic_comp_${projectId}`,
          balloon_patch_ids: correctedComic.patches.map((p) => p.patch_id),
          audio_anchor_asset_id: `tts_${projectId}_tp_0001`,
          imageBytes: flipPageBytes,
          audio_segments: [{
            segment_id: 'seg_1',
            audio_asset_id: `tts_${projectId}_tp_0001`,
            speaker_entity_id: heroEntityId,
            text: lineText,
            start_seconds: 0.0,
            end_seconds: 1.05,
            audioBytes: wavAudio,
          }],
        }],
      });
      assert.ok(flipMp4.mp4Bytes.byteLength > 1000);
      assert.equal(flipMp4.perceivableReceipt.status, 'passed');
      assert.ok(flipMp4.probe.streams.some((s) => s.codec_type === 'video'));
      assert.ok(flipMp4.probe.streams.some((s) => s.codec_type === 'audio'));

      // AssetStore parity (FS + local Supabase Storage 56321 if available)
      await fsAssetStore.putObject({
        bucket: 'morpheus-deliveries',
        objectPath: `${projectId}/flipbook.mp4`,
        bytes: flipMp4.mp4Bytes,
        mimeType: 'video/mp4',
        assetRole: 'DeliveryDerivative',
        expectedSha256: flipMp4.mp4Sha256,
      });
      if (supabaseAssetStore) {
        await supabaseAssetStore.putObject({
          bucket: 'morpheus-deliveries',
          objectPath: `${projectId}/flipbook.mp4`,
          bytes: flipMp4.mp4Bytes,
          mimeType: 'video/mp4',
          assetRole: 'DeliveryDerivative',
          expectedSha256: flipMp4.mp4Sha256,
        });
        const verifiedObj = await supabaseAssetStore.verifyAndLink({
          assetId: `ast_flip_${projectId}`,
          projectId,
          bucket: 'morpheus-deliveries',
          objectPath: `${projectId}/flipbook.mp4`,
          expectedSha256: flipMp4.mp4Sha256,
          mimeType: 'video/mp4',
        });
        assert.equal(verifiedObj.sha256, flipMp4.mp4Sha256);
      }

      // Media Store + Queue Runner (Nano Banana 2.1 job)
      const mediaCtx = { projectId, ownerAuthId, principalId: ownerAuthId, expectedEpoch: 1 };
      await mediaStore.ensureWriteFence(mediaCtx, { activeImplementation: 'candidate', epoch: 1 });
      const shotPacketId = `pkt_${projectId}`;
      await mediaStore.putShotPacket(mediaCtx, {
        requestId: `put_pkt_${projectId}`,
        shotPacketId,
        outputWorkspaceId: shotCompiled.shotPacket.outputWorkspaceId,
        shotId: shotCompiled.shotPacket.shotId,
        presentationPlanRevision: shotCompiled.shotPacket.presentationPlanRevision,
        method: shotCompiled.shotPacket.method,
        tpSpan: shotCompiled.shotPacket.tpSpan,
        derivedDurationSeconds: shotCompiled.shotPacket.duration_seconds,
        timingMode: 'audio_driven',
        styleDigest: shotCompiled.styleDigest,
        orderedSlots: shotCompiled.shotPacket.orderedSlots,
        compiledPromptText: shotCompiled.shotPacket.compiledPromptText,
        dependencyDigest: shotCompiled.shotPacket.dependencyDigest,
      });
      await mediaStore.createJob(mediaCtx, {
        requestId: `create_job_${projectId}`,
        jobId: `job_video_${projectId}`,
        modelId: 'seedance_2_5',
        kind: 'video',
        medium: 'film_cut',
        shotPacketId,
        inputFingerprint: shotCompiled.shotPacket.dependencyDigest,
      });

      const runner = mediaMod.createQueueRunner({
        store: mediaStore,
        assetStore: fsAssetStore,
        provider: providerPort,
        resolveJobPayload: async () => ({ prompt: 'Queue recording fixture', duration: 4 }),
        testCreditGuard: createRuntimeTestCreditGuard(sql),
      });

      const tick1 = await runner.tick(mediaCtx, {
        allowNewDispatch: true,
        allowReconcileAndCollect: true,
        qualificationGuardId: `guard_${projectId}`,
        creditCostPerJob: 2,
      });
      assert.equal(tick1.dispatched, 1, JSON.stringify(tick1));

      return { heroEntityId, spatialWs, bundleV1, spStore, spCtx, mediaCtx, runner };
    }

    // Run Tenant A and Tenant B concurrently!
    const [tenantA, tenantB] = await Promise.all([
      runTenantWorkflow({
        projectId: PROJ_A,
        ownerAuthId: USER_A,
        heroName: 'Lyra',
        lineText: 'Hold the lantern steady.',
        flipbookBg: '#1a233a',
      }),
      runTenantWorkflow({
        projectId: PROJ_B,
        ownerAuthId: USER_B,
        heroName: 'Kael',
        lineText: 'Someone crossed the gate.',
        flipbookBg: '#2b1c2e',
      }),
    ]);

    // Cross-tenant isolation proof across story_private & spatial_private
    const crossRead = await storyStore.createStoryReadPort().getContextPacket({
      projectId: PROJ_A,
      ownerAuthId: USER_B,
    });
    assert.equal(crossRead.entities.length, 0);
    assert.equal(crossRead.cards.length, 0);

    // Complete Tenant B's active media job cleanly
    const jobBAttempt = (await sql`
      SELECT provider_job_id FROM media_private.job_attempts WHERE project_id = ${PROJ_B} LIMIT 1
    `)[0];
    fakeHiggsfield.state.jobsByProviderId.get(jobBAttempt.provider_job_id).status = 'completed';
    const tickB = await tenantB.runner.tick(tenantB.mediaCtx, {
      allowNewDispatch: false,
      allowReconcileAndCollect: true,
    });
    assert.equal(tickB.collected, 1);

    // -----------------------------------------------------------------------
    // 4. T34 FAULT INJECTIONS (all 5 fault classes against real Postgres & storage)
    // -----------------------------------------------------------------------

    // FAULT 4a: Killed worker mid-turn + stale session resume rejection (H14) via HTTP/SDK runtime door
    // The public door trusts only a verified bearer; spoofed identity headers are rejected.
    const fixtureBearer = `w5_bearer_${crypto.randomUUID()}`;
    const httpSrv = await startHttpServer({
      dispatcher,
      authenticateRequest: (req) => (req.headers.authorization === `Bearer ${fixtureBearer}`
        ? { ownerAuthId: USER_A, principalId: USER_A, projectId: PROJ_A }
        : null),
    });
    try {
      const sdkA = createRuntimeClient({
        baseUrl: httpSrv.baseUrl,
        defaultProjectId: PROJ_A,
        authContext: { ownerAuthId: USER_A, principalId: USER_A, projectId: PROJ_A, bearerToken: fixtureBearer },
      });
      const step1Id = `step_${crypto.randomUUID()}`;
      const runStarted = await sdkA.runs.start({
        objective: 'Chaos handoff survival',
        mode: 'offline',
        steps: [{ stepId: step1Id, operation: 'story.patchCard', ordinal: 1 }],
      });
      assert.equal(runStarted.outcome, 'applied');
      const runId = runStarted.data.run.runId;

      const sess1 = `sess_w1_${crypto.randomUUID().slice(0, 8)}`;
      const sess2 = `sess_w2_${crypto.randomUUID().slice(0, 8)}`;
      await sdkA.agents.attachSession({ runId, sessionId: sess1, agentName: 'worker-1', hostGeneration: 1 });
      const chk = await sdkA.agents.checkpoint({
        runId,
        stepId: step1Id,
        sessionId: sess1,
        expectedGeneration: 1,
        acceptedReceiptRefs: ['rcpt_1'],
        readSet: [{ id: 'card_1', facet: 'summary', revision: 1 }],
        pendingUncertainEffects: [{ requestId: 'eff_u1', jobId: `job_video_${PROJ_A}` }],
      });
      assert.equal(chk.outcome, 'applied');

      // Handoff to replacement worker (generation 2) after Worker 1 dies
      const handoff = await sdkA.agents.handoff({
        runId,
        stepId: step1Id,
        fromSessionId: sess1,
        toSessionId: sess2,
        fromAgent: 'worker-1',
        toAgent: 'worker-2',
        toRole: 'worker',
        expectedFromGeneration: 1,
        checkpointId: chk.data.checkpoint.checkpointId,
        objective: 'Resume after worker-1 crash',
      });
      assert.equal(handoff.outcome, 'applied');
      assert.equal(handoff.data.replacementSession.generation, 2);

      // Late stale write from killed Worker 1 (gen=1) MUST be rejected
      const staleCheckpoint = await sdkA.agents.checkpoint({
        runId,
        stepId: step1Id,
        sessionId: sess1,
        expectedGeneration: 1,
        acceptedReceiptRefs: ['rcpt_stale'],
      });
      assert.equal(staleCheckpoint.outcome, 'conflict');
      assert.equal(staleCheckpoint.error.code, 'stale_session_generation');

      // Cross-project read via MCP host must fail closed
      const mcp = createMcpHost({
        dispatcher,
        authContext: { ownerAuthId: USER_B, principalId: USER_B, projectId: PROJ_B },
      });
      const mcpCross = await mcp.handleRpcMessage({
        jsonrpc: '2.0',
        id: 99,
        method: 'tools/call',
        params: {
          name: 'run.read',
          arguments: { projectId: PROJ_A, payload: { runId } },
        },
      });
      assert.equal(mcpCross.result.structuredContent.outcome, 'blocked');
      assert.equal(mcpCross.result.structuredContent.error.code, 'cross_project_denied');
    } finally {
      await httpSrv.close();
    }

    // FAULT 4b: Dead collector / uncertain provider attempt reconciled via needs_check_at (NO duplicate dispatch)
    // First test OTel / outbox collector outage recovery
    // Public writes deliver inline, so commit one owner event that the dead collector must hold.
    const { event: collectorEvent } = await withRuntimeTx(sql, USER_A, (tx) => insertOutboxEventInTx(tx, {
      projectId: PROJ_A, ownerAuthId: USER_A, aggregateId: 'collector_outage', eventType: 'fixture.collector_outage', payload: { runId: 'collector_outage' },
    }));
    let failOnce = true;
    const deferredOutbox = await deliverPendingOutbox({
      sql,
      hookDispatcher,
      projectId: PROJ_A,
      ownerAuthId: USER_A,
      consumerName: `${TEST_PREFIX}_collector`,
      maxAttempts: 1,
      deliverFn: async () => {
        if (failOnce) {
          failOnce = false;
          throw new Error('OTel collector dead');
        }
      },
    });
    assert.ok(deferredOutbox.pendingCount >= 1, JSON.stringify(deferredOutbox));
    assert.ok(deferredOutbox.deferred.some((d) => d.eventId === collectorEvent.eventId && d.committedPreserved));
    const recoveredOutbox = await deliverPendingOutbox({
      sql,
      hookDispatcher,
      projectId: PROJ_A,
      ownerAuthId: USER_A,
      consumerName: `${TEST_PREFIX}_collector`,
    });
    assert.equal(recoveredOutbox.pendingCount, 0);

    // Second: provider accepts request then drops HTTP 500 -> attempt enters dispatch_uncertain + needs_check_at
    const uncertainJobId = `job_uncertain_${PROJ_A}`;
    await mediaStore.createJob(tenantA.mediaCtx, {
      requestId: `create_${uncertainJobId}`,
      jobId: uncertainJobId,
      modelId: 'seedance_2_5',
      kind: 'video',
      medium: 'film_cut',
      inputFingerprint: `fp_${uncertainJobId}`,
    });
    fakeHiggsfield.state.defaultSubmitMode = 'accept_then_drop_500';
    const submitsBeforeUncertain = fakeHiggsfield.state.submits.length;

    const uncertainTick = await tenantA.runner.tick(tenantA.mediaCtx, {
      allowNewDispatch: true,
      allowReconcileAndCollect: false,
      qualificationGuardId: `guard_${PROJ_A}`,
      creditCostPerJob: 2,
    });
    const submitsAfterDrop = fakeHiggsfield.state.submits.length;
    assert.equal(submitsAfterDrop, submitsBeforeUncertain + 1, JSON.stringify(uncertainTick).slice(0, 1500));

    const [uncertainAttempt] = await sql`
      SELECT attempt_id, status, needs_check_at, uncertainty_reason
      FROM media_private.job_attempts
      WHERE project_id = ${PROJ_A} AND job_id = ${uncertainJobId}
    `;
    assert.equal(uncertainAttempt.status, 'dispatch_uncertain');
    assert.ok(uncertainAttempt.needs_check_at !== null, 'needs_check_at must be persisted');
    assert.ok(uncertainAttempt.uncertainty_reason);

    // Reconcile while provider finishes job (allowNewDispatch=false) -> ZERO duplicate submit!
    fakeHiggsfield.state.defaultSubmitMode = 'normal';
    const submitIdemKey = `submit_${uncertainAttempt.attempt_id}`;
    fakeHiggsfield.state.jobsByRequestId.get(submitIdemKey).status = 'completed';
    const jobAFirst = (await sql`
      SELECT provider_job_id FROM media_private.job_attempts
      WHERE project_id = ${PROJ_A} AND job_id = ${`job_video_${PROJ_A}`}
    `)[0];
    fakeHiggsfield.state.jobsByProviderId.get(jobAFirst.provider_job_id).status = 'completed';

    // Also simulate Story Atom temporarily offline during collect -> collected_unlinked, then recover!
    let storyOnline = false;
    const unlinkedRunner = mediaMod.createQueueRunner({
      store: mediaStore,
      assetStore: fsAssetStore,
      provider: providerPort,
      storyLinkPort: {
        isAvailable: () => storyOnline,
        linkMediaAsset: async () => ({ linked: true }),
      },
    });
    const tickReconcile = await unlinkedRunner.tick(tenantA.mediaCtx, {
      allowNewDispatch: false,
      allowReconcileAndCollect: true,
    });
    assert.equal(fakeHiggsfield.state.submits.length, submitsAfterDrop, 'Zero duplicate dispatch allowed on reconcile');
    assert.equal(tickReconcile.reconciledUncertain, 1);
    assert.equal(tickReconcile.collectedUnlinked, 2);

    storyOnline = true;
    const tickRelink = await unlinkedRunner.tick(tenantA.mediaCtx, {
      allowNewDispatch: false,
      allowReconcileAndCollect: true,
    });
    assert.equal(tickRelink.linksRecovered, 2);

    // FAULT 4c: Rolled-back DB tx / stale authority epoch (SQLSTATE 40001)
    await storyStore.advanceWriteFence({
      projectId: PROJ_A,
      ownerAuthId: USER_A,
      boundaryId: 'story.commit',
      activeImplementation: 'candidate',
      nextEpoch: 2,
    });
    const outboxBeforeStale = await sql`
      SELECT count(*)::int AS cnt FROM story_private.domain_outbox WHERE project_id = ${PROJ_A}
    `;
    await assert.rejects(
      () =>
        storyStore.patchCard({
          projectId: PROJ_A,
          ownerAuthId: USER_A,
          requestId: `stale_epoch_req_${PROJ_A}`,
          operation: 'create',
          targetId: `card_stale_${PROJ_A}`,
          cardType: 'event',
          facets: { summary: 'Must roll back' },
          expectedEpoch: 1, // stale!
        }),
      (err) => err.pgCode === '40001' || /stale_authority_epoch/.test(err.message),
    );
    const outboxAfterStale = await sql`
      SELECT count(*)::int AS cnt FROM story_private.domain_outbox WHERE project_id = ${PROJ_A}
    `;
    assert.equal(outboxAfterStale[0].cnt, outboxBeforeStale[0].cnt, 'Stale 40001 transaction must roll back completely');

    // FAULT 4d: Interrupted WorldBundleV2 swap preserves prior good bundle untouched
    const standinBytes = Buffer.from('FAKE_GLB_STANDIN_BYTES_V2');
    const bundleV2 = buildSpatialBundleV2({
      bundleId: `bnd_${PROJ_A}`,
      bundleRevision: 2,
      beatDurationSeconds: 4.5,
      assetBytes: standinBytes,
      heroEntityId: tenantA.heroEntityId,
      computeJcsDigest: spatialEngineMod.computeJcsDigest,
    });
    const priorPointer = spatialHostMod.readCurrentBundlePointer(tenantA.spatialWs);
    assert.equal(priorPointer.bundleRevision, 1);

    const interruptedSwap = await spatialHostMod.stageAndCommitWorldBundle({
      workspaceRoot: tenantA.spatialWs,
      bundle: bundleV2.payload,
      attachments: [{ logicalName: 'models/standin.glb', bytes: standinBytes }],
      onStageBoundary: async (boundary) => {
        if (boundary === 'before_swap') {
          throw new Error('Simulated power loss before atomic pointer swap');
        }
      },
    });
    assert.equal(interruptedSwap.ok, false);
    assert.equal(interruptedSwap.preservedPriorPointer, true);
    const afterFaultPointer = spatialHostMod.readCurrentBundlePointer(tenantA.spatialWs);
    assert.deepEqual(afterFaultPointer, priorPointer);

    // FAULT 4e: CallMesh offline outage (T41) — local Story Atom authoring survives uninterrupted
    const offlineCallmesh = new CallMeshAgentHostAdapter({
      vendorDir: VENDOR_CALLMESH_DIR,
      defaultPolicyFlags: {
        ...DEFAULT_POLICY_FLAGS,
        CANDIDATE_ENGINE_ENABLED: true,
        DARK_LAUNCH: false,
        CANDIDATE_EMERGENCY_STOP: false,
        CALLMESH_ENGINE_ENABLED: true,
        AGENT_SESSION_EXECUTION_ENABLED: true,
      },
      probeDaemon: async () => {
        throw new Error('ECONNREFUSED callmesh daemon offline');
      },
    });
    const packet = buildRoomWorkPacket({
      projectId: PROJ_A,
      roomId: `room_${PROJ_A}`,
      runId: `run_cm_${PROJ_A}`,
      role: 'worker',
      objective: 'Continue local story authoring during CallMesh outage',
      allowedOperations: ['story.patchCard'],
      higgsfieldApiKey: SYNTHETIC_SECRET_A,
      byoConnectionHandle: {
        connection_id: 'conn_a',
        owner_auth_id: USER_A,
        provider: 'higgsfield_api_key',
        key_hint_last4: '9911',
        status: 'connected',
      },
    });
    assert.equal(JSON.stringify(packet).includes(SYNTHETIC_SECRET_A), false);

    await offlineCallmesh.prepare({
      sessionId: `sess_cm_${PROJ_A}`,
      projectId: PROJ_A,
      runId: `run_cm_${PROJ_A}`,
      tool: 'claude',
      workPacket: packet,
    });
    const cmTurn = await offlineCallmesh.startTurn({
      sessionId: `sess_cm_${PROJ_A}`,
      operationKey: 'op_cm_1',
      workPacket: packet,
      prompt: 'Ping remote room',
    });
    assert.equal(cmTurn.ok, false);
    assert.equal(cmTurn.outcome, 'engine_unavailable');

    const localAuthoringRes = await runLocalAuthoringWithResilience(
      async ({ engineStatus }) => {
        assert.equal(engineStatus.available, false);
        assert.equal(engineStatus.mode, 'offline_degraded');
        return storyStore.patchCard({
          projectId: PROJ_A,
          ownerAuthId: USER_A,
          requestId: `offline_author_${PROJ_A}`,
          operation: 'create',
          targetId: `card_offline_${PROJ_A}`,
          cardType: 'event',
          callerImpl: 'candidate',
          expectedEpoch: 2,
          facets: { summary: 'Local edit committed while CallMesh offline' },
        });
      },
      { sessionPort: offlineCallmesh },
    );
    assert.equal(localAuthoringRes.ok, true);
    assert.equal(localAuthoringRes.localAuthoringCompleted, true);
    assert.equal(localAuthoringRes.result.card.facets.summary, 'Local edit committed while CallMesh offline');

    // -----------------------------------------------------------------------
    // 5. Secret & Wallet Hygiene Sweep across ALL DB tables, logs, failure reports, & packets
    // -----------------------------------------------------------------------
    const reportSample = buildFailureReport({
      stage: 'media.dispatch',
      boundary: 'media.dispatch',
      code: 'simulated_fault',
      expected: 'ok',
      observed: `failed with token ${SYNTHETIC_SECRET_A}`,
    });
    assert.equal(JSON.stringify(reportSample).includes(SYNTHETIC_SECRET_A), false);

    const dbSweepRows = await Promise.all([
      sql`SELECT * FROM studio_private.user_connections WHERE owner_auth_id IN (${USER_A}::uuid, ${USER_B}::uuid)`,
      sql`SELECT * FROM story_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`,
      sql`SELECT * FROM story_private.domain_command_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`,
      sql`SELECT * FROM media_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`,
      sql`SELECT * FROM media_private.jobs WHERE project_id LIKE ${TEST_PREFIX + '%'}`,
      sql`SELECT * FROM runtime_private.runs WHERE project_id LIKE ${TEST_PREFIX + '%'}`,
      sql`SELECT * FROM runtime_private.checkpoints WHERE project_id LIKE ${TEST_PREFIX + '%'}`,
      sql`SELECT * FROM runtime_private.hook_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`,
    ]);
    const activePolicyFlags = { ...DEFAULT_POLICY_FLAGS, CANDIDATE_ENGINE_ENABLED: true, CANDIDATE_EMERGENCY_STOP: false, DARK_LAUNCH: false };
    const activeSnap = {
      policyRevision: 1,
      executionMode: 'authoritative',
      createdAtMs: Date.now(),
      flags: activePolicyFlags,
      policyDigest: computePolicyDigest({
        policyRevision: 1,
        executionMode: 'authoritative',
        flags: activePolicyFlags,
      }),
    };
    const policyEval = evaluateEffectPolicy({
      pinnedSnapshot: activeSnap,
      liveSnapshot: activeSnap,
      context: {
        lane: 'candidate',
        mode: 'authoritative',
        contractsCompatible: true,
        actorAuthorized: true,
        desiredRoute: 'candidate',
        domainActiveImplementation: 'candidate',
        pinnedAuthorityEpoch: 2,
        domainActiveEpoch: 2,
        claimedWorkerFence: 1,
        currentWorkerFence: 1,
        claimedWorker: 'worker-1',
        currentWorker: 'worker-1',
        storeClass: 'authoritative',
        providerTransport: 'gateway',
      },
    });
    assert.equal(policyEval.allowed, true, JSON.stringify(policyEval));

    const serializedSweep = JSON.stringify({
      dbSweepRows,
      capturedLogs,
      packet,
      reportSample,
      policyEval,
    });

    assert.equal(serializedSweep.includes(SYNTHETIC_SECRET_A), false, 'Plaintext secret A leaked');
    assert.equal(serializedSweep.includes(SYNTHETIC_SECRET_B), false, 'Plaintext secret B leaked');
    assert.equal(scanForForbiddenByoOrWalletFields(packet).valid, true);
    assert.equal(egressGuard.blockedAttempts.length, 3, 'Zero unblocked external HTTP egress allowed');
  });

  it('T43: verifies conformance/13-repo-transfer-ledger.json closes all 13 external repos with existing implementation files', () => {
    const ledgerPath = path.join(RUNTIME_ROOT, 'conformance', '13-repo-transfer-ledger.json');
    const ledger = JSON.parse(fsSync.readFileSync(ledgerPath, 'utf8'));
    assert.equal(ledger.conformanceGate, 'T43');
    assert.equal(ledger.summary.totalExternalRepositories, 13);
    assert.equal(ledger.summary.closedRepositories, 13);
    assert.equal(ledger.repositories.length, 13);

    const spatialLedgerDir = fsSync.existsSync(path.join(PORTAL_ROOT, 'Repos', 'SpatialLang', 'src', 'engine'))
      ? path.join(PORTAL_ROOT, 'Repos', 'SpatialLang')
      : path.join(PORTAL_ROOT, 'Worktrees', 'morpheus-v2-spatiallang');
    const repoDirs = {
      'morpheus-contracts': siblingRepo('morpheus-contracts', 'package.json'),
      'morpheus-skills': siblingRepo('morpheus-skills', 'package.json'),
      'morpheus-runtime': RUNTIME_ROOT,
      'story-atom': siblingRepo('story-atom', 'package.json'),
      SpatialLang: spatialLedgerDir,
      'morpheus-media': siblingRepo('morpheus-media', 'package.json'),
      'cloud-studio': siblingRepo('cloud-studio', 'package.json'),
    };

    for (const entry of ledger.repositories) {
      assert.equal(entry.status, 'implemented_and_verified', `${entry.repoId} must be implemented_and_verified`);
      assert.ok(entry.sourceRevision && entry.sourceRevision.length === 40, `${entry.repoId} sourceRevision SHA`);
      assert.ok(entry.implementations.length >= 1, `${entry.repoId} implementations`);
      assert.ok(entry.testReceipts.length >= 1, `${entry.repoId} testReceipts`);
      assert.ok(entry.explicitOmissions.length >= 1, `${entry.repoId} explicitOmissions`);
      for (const impl of entry.implementations) {
        const baseDir = repoDirs[impl.repo];
        assert.ok(baseDir, `Unknown repo ${impl.repo} in ${entry.repoId}`);
        for (const relFile of impl.files) {
          const abs = path.join(baseDir, relFile);
          assert.equal(fsSync.existsSync(abs), true, `Missing implementation file ${impl.repo}/${relFile} cited by ${entry.repoId}`);
        }
      }
    }
  });
});
