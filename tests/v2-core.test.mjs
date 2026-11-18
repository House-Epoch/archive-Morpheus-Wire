import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import postgres from 'postgres';

import {
  validateContract,
  scanForForbiddenByoOrWalletFields,
} from '@morpheus/contracts';
import { upsertUserConnection } from '@morpheus/runtime/security/byo-vault';
import { upsertQualificationCreditGuard } from '@morpheus/runtime/policy';
import { createRuntimeTestCreditGuard, createVaultCredentialResolver } from '@morpheus/runtime/adapters/media';

import {
  createMediaStore,
  withMediaRoleTx,
  createAssetStore,
  sha256Hex,
  createHiggsfieldProviderPort,
  createQueueRunner,
} from '@morpheus/media/v2';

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

const USER_A = 'aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa';
const USER_B = 'bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb';
const MASTER_KEY_HEX = crypto.randomBytes(32).toString('hex');
const TEST_PREFIX = `mv2_${crypto.randomUUID().slice(0, 8)}`;

function startFakeHiggsfieldServer() {
  const state = {
    submits: [],
    polls: [],
    downloads: [],
    estimates: [],
    uploads: [],
    uploadPutHeadersSeen: [],
    mcpHeadersSeen: [],
    jobsByProviderId: new Map(),
    jobsByRequestId: new Map(),
    nextSubmitMode: 'normal', // 'normal' | 'accept_then_drop_500' | 'fail_on_poll'
    simulateRestModelNotFound: false,
    sseMode: false,
    authHeadersSeen: [],
    outputBytes: Buffer.from('FAKE_HIGGSFIELD_PNG_BYTES_V2'),
    outputMime: 'image/png',
  };

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const rawBuf = Buffer.concat(chunks);
    const rawBody = rawBuf.toString('utf8');

    if (req.method === 'PUT' && url.pathname.startsWith('/presigned-upload/')) {
      state.uploadPutHeadersSeen.push({ ...req.headers });
      state.uploads.push({ path: url.pathname, bytes: rawBuf, contentType: req.headers['content-type'] });
      res.writeHead(200);
      res.end();
      return;
    }

    const body = rawBody ? JSON.parse(rawBody) : null;

    if (req.method === 'GET' && url.pathname === '/outputs/result.bin') {
      state.downloads.push(url.pathname);
      res.writeHead(200, { 'Content-Type': state.outputMime });
      res.end(state.outputBytes);
      return;
    }

    const auth = req.headers.authorization || '';
    state.authHeadersSeen.push(auth);
    if (!auth.startsWith('Key ') && !auth.startsWith('Bearer ')) {
      res.writeHead(401, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'unauthorized' }));
      return;
    }

    // Platform API: generate-upload-url
    if (req.method === 'POST' && url.pathname === '/files/generate-upload-url') {
      const id = crypto.randomUUID().slice(0, 8);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({
        upload_url: `${state.baseUrl}/presigned-upload/${id}`,
        public_url: `${state.baseUrl}/public-files/${id}`,
        upload_headers: {
          'x-custom-upload': 'ok',
          Authorization: 'Bearer must_not_forward',
        },
      }));
      return;
    }

    // Platform API: estimate
    if (req.method === 'POST' && url.pathname.startsWith('/estimate/')) {
      state.estimates.push({ path: url.pathname, body });
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ credits: 12, endpoint: url.pathname.replace(/^\/estimate\//, '') }));
      return;
    }

    // Platform API: submit (including explicit diagnostic marketing-studio/image/flare)
    if (req.method === 'POST' && (
      url.pathname.startsWith('/google/') ||
      url.pathname.startsWith('/bytedance/') ||
      url.pathname.startsWith('/elevenlabs/') ||
      url.pathname.startsWith('/marketing-studio/')
    )) {
      if (state.simulateRestModelNotFound && (url.pathname.startsWith('/google/') || url.pathname.startsWith('/elevenlabs/'))) {
        res.writeHead(404, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ detail: 'model_not_found' }));
        return;
      }

      const idempotencyKey = req.headers['idempotency-key'] || crypto.randomUUID();
      state.submits.push({ path: url.pathname, idempotencyKey, body, authType: auth.split(' ')[0] });
      const providerJobId = `job_${crypto.randomUUID().slice(0, 12)}`;
      const rec = {
        request_id: providerJobId,
        idempotency_key: idempotencyKey,
        status: state.nextSubmitMode === 'fail_on_poll' ? 'failed' : 'in_progress',
        error: state.nextSubmitMode === 'fail_on_poll' ? 'synthetic_generation_failed' : null,
      };
      state.jobsByProviderId.set(providerJobId, rec);
      state.jobsByRequestId.set(idempotencyKey, rec);

      if (state.nextSubmitMode === 'accept_then_drop_500') {
        // Accepted on provider side, but response dropped as 500
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'gateway_timeout_after_accept' }));
        return;
      }

      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ request_id: providerJobId, status: 'queued' }));
      return;
    }

    // Platform API: poll by providerJobId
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
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({
        request_id: rec.request_id,
        status: rec.status,
        error: rec.error,
        ...(rec.status === 'completed'
          ? { images: [{ url: `${state.baseUrl}/outputs/result.bin`, mime_type: state.outputMime, sha256: sha256Hex(state.outputBytes) }] }
          : {}),
      }));
      return;
    }

    // Platform API: poll by requestId / idempotency key (accept-then-lost reconciliation)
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
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({
        request_id: rec.request_id,
        status: rec.status,
        error: rec.error,
        ...(rec.status === 'completed'
          ? { images: [{ url: `${state.baseUrl}/outputs/result.bin`, mime_type: state.outputMime, sha256: sha256Hex(state.outputBytes) }] }
          : {}),
      }));
      return;
    }

    // Connector MCP endpoint
    if (req.method === 'GET' && url.pathname === '/mcp') {
      res.writeHead(405);
      res.end();
      return;
    }
    if (req.method === 'POST' && url.pathname === '/mcp') {
      state.mcpHeadersSeen.push({
        accept: req.headers.accept,
        protocolVersion: req.headers['mcp-protocol-version'],
      });
      const toolName = body?.params?.name;
      const args = body?.params?.arguments ?? {};
      const sendMcp = (rpcPayload) => {
        if (state.sseMode) {
          res.writeHead(200, { 'Content-Type': 'text/event-stream' });
          res.end(`event: message\ndata: ${JSON.stringify(rpcPayload)}\n\n`);
        } else {
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify(rpcPayload));
        }
      };
      if (body.method === 'initialize') {
        sendMcp({
          jsonrpc: '2.0', id: body.id,
          result: {
            protocolVersion: '2025-06-18', capabilities: { tools: {} },
            serverInfo: { name: 'recording-higgsfield', version: '1.0.0' },
          },
        });
        return;
      }
      if (body.method === 'notifications/initialized') {
        res.writeHead(202);
        res.end();
        return;
      }
      if (toolName === 'media_upload') {
        assert.equal(args.filename, 'reference.wav');
        assert.equal(args.method, 'upload_url');
        sendMcp({ jsonrpc: '2.0', id: body.id, result: { content: [], structuredContent: {
          uploads: [{
            media_id: 'hf_audio_fixture',
            method: 'PUT',
            content_type: args.content_type,
            upload_url: `${state.baseUrl}/presigned-upload/hf_audio_fixture`,
          }],
        } } });
        return;
      }
      if (toolName === 'media_confirm') {
        assert.deepEqual(args, { media_id: 'hf_audio_fixture', type: 'audio' });
        assert.equal(state.uploads.at(-1)?.path, '/presigned-upload/hf_audio_fixture');
        sendMcp({ jsonrpc: '2.0', id: body.id, result: { content: [], structuredContent: {
          results: [{ media_id: args.media_id, status: 'confirmed', type: args.type }],
        } } });
        return;
      }

      if (toolName === 'media_import_url') {
        state.submits.push({ path: `/mcp/${toolName}`, body: args, authType: auth.split(' ')[0] });
        sendMcp({
          jsonrpc: '2.0',
          id: body.id,
          result: { content: [{ type: 'text', text: JSON.stringify({ media_id: 'hfp_0123456789abcdef0123456789abcdef', type: args.type || 'image' }) }] },
        });
        return;
      }

      if (toolName === 'generate_image' || toolName === 'generate_video' || toolName === 'generate_audio') {
        const rid = args.request_id || crypto.randomUUID();
        const providerJobId = `mcpjob_${crypto.randomUUID().slice(0, 10)}`;
        state.submits.push({ path: `/mcp/${toolName}`, idempotencyKey: rid, body: args.params, authType: auth.split(' ')[0] });
        const type = toolName === 'generate_audio' ? 'audio' : toolName.split('_')[1];
        const rec = { request_id: providerJobId, idempotency_key: rid, status: 'in_progress', error: null, type };
        state.jobsByProviderId.set(providerJobId, rec);
        state.jobsByRequestId.set(rid, rec);
        sendMcp({
          jsonrpc: '2.0',
          id: body.id,
          result: { content: [], structuredContent: {
            results: [{ id: providerJobId, model: args.params.model, status: 'queued', params: args.params }],
          } },
        });
        return;
      }
      if (toolName === 'jobs_wait') {
        const j = args.jobs?.[0] ?? {};
        const rec = state.jobsByProviderId.get(j.job_id) ?? state.jobsByRequestId.get(j.request_id);
        const payload = rec
          ? {
              jobs: [{
                index: 0,
                job_id: rec.request_id,
                status: rec.status,
                ...(rec.status === 'completed'
                  ? { type: rec.type, result_url: `${state.baseUrl}/outputs/result.bin` }
                  : {}),
              }],
            }
          : { jobs: [{ index: 0, job_id: j.job_id, status: 'not_found' }] };
        sendMcp({
          jsonrpc: '2.0',
          id: body.id,
          result: { content: [{ type: 'text', text: JSON.stringify(payload) }] },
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
        baseUrl: state.baseUrl,
        mcpUrl: `${state.baseUrl}/mcp`,
        close: () => new Promise((r) => server.close(r)),
      });
    });
  });
}

describe('Morpheus Media v2 Core Isolation, AssetStore, Higgsfield BYO & Split Queue', () => {
  let sql;
  let fakeHf;
  let tempRoot;
  let storageServiceKey;

  before(async () => {
    sql = postgres(DB_CONFIG);
    const [{ ok }] = await sql`SELECT 1 AS ok`;
    assert.equal(ok, 1);

    fakeHf = await startFakeHiggsfieldServer();
    tempRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-media-v2-'));
    storageServiceKey = resolveLocalStorageServiceKey();

    // Seed BYO encrypted connections in studio_private.user_connections via @morpheus/runtime BYO vault
    await sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_studio_app');
      await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: USER_A, role: 'authenticated' })}, true)`;
      await upsertUserConnection(tx, {
        ownerAuthId: USER_A,
        provider: 'higgsfield_api_key',
        authMode: 'api_key',
        plaintextSecret: 'hf_test_secret_user_a_9988',
        masterKey: MASTER_KEY_HEX,
      });
      await upsertUserConnection(tx, {
        ownerAuthId: USER_A,
        provider: 'higgsfield_connector',
        authMode: 'oauth_connector',
        plaintextSecret: 'oauth_connector_token_user_a_7766',
        masterKey: MASTER_KEY_HEX,
      });
    });
  });

  after(async () => {
    if (fakeHf) await fakeHf.close();
    if (tempRoot) await fs.rm(tempRoot, { recursive: true, force: true }).catch(() => {});
    if (sql) {
      await sql`DELETE FROM media_private.domain_effect_permits WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.domain_inbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.domain_command_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.retry_episodes WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.job_attempts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.jobs WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.shot_packets WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM media_private.assets WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM runtime_private.test_credit_guard WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
      await sql`DELETE FROM studio_private.user_connections WHERE owner_auth_id IN (${USER_A}::uuid, ${USER_B}::uuid)`;
      await sql.end();
    }
  });

  it('verifies package.json boundary cleanliness & zero cross-schema SQL in src/v2/*', async () => {
    const pkg = JSON.parse(await fs.readFile(new URL('../package.json', import.meta.url), 'utf8'));
    assert.equal(pkg.scripts['sync-sdk-core'], undefined);
    assert.ok(pkg.exports['./v2']);
    assert.equal(pkg.dependencies['@morpheus/contracts'], 'file:../morpheus-contracts');
    assert.equal(pkg.dependencies['@morpheus/runtime'], undefined);

    const storeSrc = await fs.readFile(new URL('../src/v2/media-store.mjs', import.meta.url), 'utf8');
    assert.doesNotMatch(storeSrc, /sa_users|studio_prefs|story_private\.|studio_private\.|runtime_private\.|STAGE2_SA_ROOT|replicate/i);
  });

  it('enforces media_private epoch fencing, JCS idempotency, single-winner lease, inbox quarantine & RLS', async () => {
    const projectId = `${TEST_PREFIX}_p_store`;
    const accountPort = {
      async getSelectedHiggsfieldConnection({ ownerAuthId }) {
        return {
          connection_id: crypto.randomUUID(),
          owner_auth_id: ownerAuthId,
          provider: 'higgsfield_api_key',
          auth_mode: 'api_key',
          status: 'connected',
          key_hint_last4: '9988',
        };
      },
    };
    const store = createMediaStore({ sql, accountSelectionPort: accountPort });
    const ctx = { ownerAuthId: USER_A, projectId, expectedEpoch: 1 };

    // Missing fence fails closed
    await assert.rejects(
      () => store.createJob(ctx, {
        requestId: 'req_no_fence',
        jobId: `${TEST_PREFIX}_j0`,
        modelId: 'nano_banana_2_1',
        kind: 'image',
        medium: 'storyboard',
        inputFingerprint: sha256Hex('fp0'),
      }),
      (e) => e.code === 'fence_missing',
    );

    await store.ensureWriteFence(ctx, { activeImplementation: 'v2_primary', epoch: 1 });

    // Stale epoch fails closed
    await assert.rejects(
      () => store.createJob({ ...ctx, expectedEpoch: 99 }, {
        requestId: 'req_stale',
        jobId: `${TEST_PREFIX}_j0`,
        modelId: 'nano_banana_2_1',
        kind: 'image',
        medium: 'storyboard',
        inputFingerprint: sha256Hex('fp0'),
      }),
      (e) => e.code === 'stale_authority_epoch',
    );

    // Create job + JCS idempotent replay vs 409 conflict
    const jobId = `${TEST_PREFIX}_j1`;
    const fp = sha256Hex('fp1');
    const created1 = await store.createJob(ctx, {
      requestId: 'req_create_j1',
      jobId,
      modelId: 'nano_banana_2_1',
      kind: 'image',
      medium: 'storyboard',
      inputFingerprint: fp,
    });
    assert.equal(created1.replayed, false);

    const createdReplay = await store.createJob(ctx, {
      requestId: 'req_create_j1',
      inputFingerprint: fp,
      medium: 'storyboard',
      kind: 'image',
      modelId: 'nano_banana_2_1',
      jobId,
    });
    assert.equal(createdReplay.replayed, true);

    await assert.rejects(
      () => store.createJob(ctx, {
        requestId: 'req_create_j1',
        jobId,
        modelId: 'nano_banana_2_1',
        kind: 'image',
        medium: 'comic_book', // altered payload!
        inputFingerprint: fp,
      }),
      (e) => e.code === 'idempotency_conflict' && e.status === 409,
    );

    // T16: Multi-worker lease race -> single winner
    const [r1, r2] = await Promise.allSettled([
      store.claimJobAttempt(ctx, { requestId: 'claim_race_1', jobId }),
      store.claimJobAttempt(ctx, { requestId: 'claim_race_2', jobId }),
    ]);
    const fulfilled = [r1, r2].filter((r) => r.status === 'fulfilled');
    const rejected = [r1, r2].filter((r) => r.status === 'rejected');
    assert.equal(fulfilled.length, 1);
    assert.equal(rejected.length, 1);
    assert.equal(rejected[0].reason.code, 'attempt_lease_conflict');

    // T16: Inbox idempotent replay & conflicting digest quarantine
    const evId = crypto.randomUUID();
    const in1 = await store.recordInboxEvent(ctx, {
      producerDomain: 'story-atom',
      eventId: evId,
      payload: { tp_id: 'tp_0001', duration_seconds: 4 },
    });
    assert.equal(in1.outcome, 'applied');

    const in2 = await store.recordInboxEvent(ctx, {
      producerDomain: 'story-atom',
      eventId: evId,
      payload: { duration_seconds: 4, tp_id: 'tp_0001' },
    });
    assert.equal(in2.outcome, 'duplicate_replayed');

    const in3 = await store.recordInboxEvent(ctx, {
      producerDomain: 'story-atom',
      eventId: evId,
      payload: { tp_id: 'tp_0001', duration_seconds: 99 },
    });
    assert.equal(in3.outcome, 'quarantined_conflict');
    assert.equal(in3.row.status, 'quarantined_conflict');

    // RLS: User B cannot read User A's job
    const userBRead = await store.getJobState({ ownerAuthId: USER_B, projectId }, jobId);
    assert.equal(userBRead, null);

    // AccountSelectionPort leaking wallet/secret field fails closed
    const badStore = createMediaStore({
      sql,
      accountSelectionPort: {
        async getSelectedHiggsfieldConnection() {
          return { provider: 'higgsfield_api_key', status: 'connected', credit_balance: 500 };
        },
      },
    });
    await assert.rejects(
      () => badStore.resolveSelectedHiggsfieldConnection(ctx),
      (e) => e.code === 'forbidden_byo_or_wallet_field',
    );
  });

  it('T15: enforces AssetStorePort parity across local-parity-fs & local-parity-storage (4 buckets, SHA-256, signed URLs, CleanOriginal immutability, path traversal)', async () => {
    const fsNow = { t: 1_700_000_000_000 };
    const fsStore = createAssetStore({
      backend: 'local-parity-fs',
      rootDir: path.join(tempRoot, 'buckets'),
      now: () => fsNow.t,
    });

    const backends = [fsStore];
    if (storageServiceKey) {
      backends.push(
        createAssetStore({
          backend: 'local-parity-storage',
          supabaseUrl: STORAGE_URL,
          serviceKey: storageServiceKey,
        }),
      );
    }

    for (const aStore of backends) {
      const projectId = `${TEST_PREFIX}_p_storage_${aStore.backend}`;
      const cleanBytes = Buffer.from('CLEAN_ORIGINAL_IMAGE_BYTES_' + aStore.backend);
      const cleanSha = sha256Hex(cleanBytes);
      const cleanPath = `${projectId}/refs/clean_char.png`;

      // Path traversal denied
      await assert.rejects(
        () => aStore.putObject({ bucket: 'morpheus-assets', objectPath: '../etc/passwd', bytes: cleanBytes }),
        (e) => e.code === 'path_traversal_denied',
      );
      await assert.rejects(
        () => aStore.putObject({ bucket: 'morpheus-assets', objectPath: '/abs/path.png', bytes: cleanBytes }),
        (e) => e.code === 'path_traversal_denied',
      );

      // Shadow bucket isolation
      await assert.rejects(
        () => aStore.putObject({ bucket: 'morpheus-shadow', objectPath: cleanPath, bytes: cleanBytes, isShadowMode: false }),
        (e) => e.code === 'shadow_bucket_isolation_violation',
      );
      await assert.rejects(
        () => aStore.putObject({ bucket: 'morpheus-assets', objectPath: cleanPath, bytes: cleanBytes, isShadowMode: true }),
        (e) => e.code === 'shadow_bucket_isolation_violation',
      );

      // CleanOriginal upload, SHA-256 verification before linked, and immutability
      await aStore.putObject({
        bucket: 'morpheus-assets',
        objectPath: cleanPath,
        bytes: cleanBytes,
        mimeType: 'image/png',
        assetRole: 'CleanOriginal',
        expectedSha256: cleanSha,
      });

      const linkedReceipt = await aStore.verifyAndLink({
        assetId: `ast_clean_${aStore.backend}`,
        projectId,
        bucket: 'morpheus-assets',
        objectPath: cleanPath,
        expectedSha256: cleanSha,
        mimeType: 'image/png',
      });
      assert.equal(linkedReceipt.status, 'linked');

      // Mismatched SHA-256 quarantines before linked
      await assert.rejects(
        () => aStore.verifyAndLink({
          assetId: `ast_bad_${aStore.backend}`,
          projectId,
          bucket: 'morpheus-assets',
          objectPath: cleanPath,
          expectedSha256: sha256Hex('WRONG_BYTES'),
          mimeType: 'image/png',
        }),
        (e) => e.code === 'sha256_mismatch' && e.receipt?.status === 'quarantined',
      );

      // CleanOriginal cannot be overwritten
      await assert.rejects(
        () => aStore.putObject({
          bucket: 'morpheus-assets',
          objectPath: cleanPath,
          bytes: Buffer.from('MUTATED_BYTES'),
          mimeType: 'image/png',
          assetRole: 'CleanOriginal',
        }),
        (e) => e.code === 'clean_original_immutable',
      );

      // Orphan intent adoption
      const orphanPath = `${projectId}/sources/orphan.txt`;
      const orphanBytes = Buffer.from('ORPHAN_SCRIPT_SOURCE_' + aStore.backend);
      await aStore.putObject({
        bucket: 'morpheus-sources',
        objectPath: orphanPath,
        bytes: orphanBytes,
        mimeType: 'text/plain',
        assetRole: 'SourceUpload',
      });
      const adopted = await aStore.adoptOrphanIntent({
        assetId: `ast_orphan_${aStore.backend}`,
        projectId,
        bucket: 'morpheus-sources',
        objectPath: orphanPath,
        expectedSha256: sha256Hex(orphanBytes),
        mimeType: 'text/plain',
      });
      assert.equal(adopted.adopted, true);
      assert.equal(adopted.receipt.status, 'linked');

      // Signed expiring URL works before expiry
      const signed = await aStore.createSignedUrl({
        bucket: 'morpheus-assets',
        objectPath: cleanPath,
        expiresInSeconds: 60,
      });
      const fetched = await aStore.fetchSignedObject(signed.signedUrl);
      assert.equal(fetched.sha256, cleanSha);

      // Test remaining buckets (morpheus-deliveries, morpheus-shadow)
      const delivBytes = Buffer.from('FINAL_DELIVERY_' + aStore.backend);
      await aStore.putObject({
        bucket: 'morpheus-deliveries',
        objectPath: `${projectId}/final.mp4`,
        bytes: delivBytes,
        mimeType: 'video/mp4',
        assetRole: 'FinalDelivery',
      });
      await aStore.putObject({
        bucket: 'morpheus-shadow',
        objectPath: `${projectId}/shadow.png`,
        bytes: delivBytes,
        mimeType: 'image/png',
        assetRole: 'ShadowArtifact',
        isShadowMode: true,
      });
    }

    // Verify local-parity-fs symlink rejection & signed URL expiry
    const linkTarget = path.join(tempRoot, 'outside-secret.txt');
    await fs.writeFile(linkTarget, 'OUTSIDE');
    const symlinkPath = path.join(tempRoot, 'buckets', 'morpheus-assets', 'escape-link.txt');
    let symlinkCreated = false;
    try {
      await fs.symlink(linkTarget, symlinkPath);
      symlinkCreated = true;
    } catch {
      // On Windows without Developer Mode, file symlinks may need elevation; skip symlink test if OS denies creation
    }
    if (symlinkCreated) {
      await assert.rejects(
        () => fsStore.getObject({ bucket: 'morpheus-assets', objectPath: 'escape-link.txt' }),
        (e) => e.code === 'symlink_denied',
      );
    }

    const shortSigned = await fsStore.createSignedUrl({
      bucket: 'morpheus-assets',
      objectPath: `${TEST_PREFIX}_p_storage_local-parity-fs/refs/clean_char.png`,
      expiresInSeconds: 5,
    });
    fsNow.t += 6000;
    await assert.rejects(
      () => fsStore.fetchSignedObject(shortSigned.signedUrl),
      (e) => e.code === 'signed_url_expired',
    );
  });

  it('enforces 100% BYO Higgsfield-Only MediaProviderPort using @morpheus/runtime BYO vault without leaking secrets', async () => {
    const logs = [];
    const resolveCredential = createVaultCredentialResolver({ sql, masterKey: MASTER_KEY_HEX });
    const provider = createHiggsfieldProviderPort({
      // This queue-only admitted fake transport never leaves the loopback fixture.
      runProviderEffect: async ({ send }) => ({ allowed: true, response: await send(), permitId: 'fixture-permit' }),
      resolveCredential,
      apiBaseUrl: fakeHf.baseUrl,
      connectorMcpUrl: fakeHf.mcpUrl,
      log: (ev) => logs.push(ev),
    });

    // Rejects Replicate & non-canonical models
    const repCheck = provider.validateRequest({ provider: 'replicate', modelId: 'nano_banana_2_1', kind: 'image' });
    assert.equal(repCheck.valid, false);
    assert.equal(repCheck.code, 'retired_provider_replicate');

    const badModelCheck = provider.validateRequest({ provider: 'higgsfield', modelId: 'seedream_5_flash', kind: 'image' });
    assert.equal(badModelCheck.valid, false);
    assert.equal(badModelCheck.code, 'unsupported_model');

    // Submit Nano Banana 2.1 on the owner's connector.
    const imgSub = await provider.submitJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_connector' },
      requestId: `req_img_${TEST_PREFIX}`,
      modelId: 'nano_banana_2_1',
      kind: 'image',
      payload: { prompt: 'Wide shot of sunlit studio desk', aspect_ratio: '2:3' },
    });
    assert.equal(imgSub.status, 'submitted');
    assert.equal(imgSub.keyHintLast4, '7766');
    assert.equal(fakeHf.state.submits.at(-1).body.resolution, '4k');

    // Submit with OAuth connector + Seedance 2.5 + audio_references
    const vidSub = await provider.submitJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_connector' },
      requestId: `req_vid_${TEST_PREFIX}`,
      modelId: 'seedance_2_5',
      kind: 'video',
      payload: {
        prompt: 'Actor turns toward window as rain falls',
        duration: 6,
        image_references: ['hf_image_1', 'hf_image_2'],
        video_references: ['hf_video_1'],
        audio_references: ['hf_audio_1'],
      },
    });
    assert.equal(vidSub.status, 'submitted');
    assert.equal(vidSub.keyHintLast4, '7766');
    assert.equal(fakeHf.state.submits.at(-1).body.mode, 'omni_reference');
    // The public MCP connector uses canonical media roles (9f72dc2); the
    // REST field names (image_references/...) stay internal to the port.
    assert.deepEqual(fakeHf.state.submits.at(-1).body.medias, [
      { role: 'image', value: 'hf_image_1' },
      { role: 'image', value: 'hf_image_2' },
      { role: 'video', value: 'hf_video_1' },
      { role: 'audio', value: 'hf_audio_1' },
    ]);

    // Submit TTS voice-first (text2speech_v2)
    const ttsSub = await provider.submitJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_connector' },
      requestId: `req_tts_${TEST_PREFIX}`,
      modelId: 'text2speech_v2',
      kind: 'tts',
      payload: { text: 'We leave before dawn.', voice_type: 'preset', voice_id: 'narrator_warm' },
    });
    assert.equal(ttsSub.status, 'submitted');

    // Verify zero secrets in receipts or logs
    const serialized = JSON.stringify({ imgSub, vidSub, ttsSub, logs });
    assert.doesNotMatch(serialized, /hf_test_secret_user_a_9988|oauth_connector_token_user_a_7766/);
    assert.equal(scanForForbiddenByoOrWalletFields({ imgSub, vidSub, ttsSub, logs }).valid, true);
  });

  it('enforces Higgsfield two-surface wire contracts: SSE MCP generate_audio/media_import_url, additionalProperties-clean Seedance REST, uploadMedia, 404->connector, estimateEndpoint & submitRestDiagnosticImage', async () => {
    const resolveCredential = createVaultCredentialResolver({ sql, masterKey: MASTER_KEY_HEX });
    const provider = createHiggsfieldProviderPort({
      // This queue-only admitted fake transport never leaves the loopback fixture.
      runProviderEffect: async ({ send }) => ({ allowed: true, response: await send(), permitId: 'fixture-permit' }),
      resolveCredential,
      apiBaseUrl: fakeHf.baseUrl,
      connectorMcpUrl: fakeHf.mcpUrl,
    });

    // 1. SSE MCP Connector: generate_audio for text2speech_v2 + required MCP headers + media_import_url
    fakeHf.state.sseMode = true;
    const prevMcpHeadersLen = fakeHf.state.mcpHeadersSeen.length;
    const mcpTts = await provider.submitJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_connector' },
      requestId: `req_mcp_tts_${TEST_PREFIX}`,
      modelId: 'text2speech_v2',
      kind: 'tts',
      payload: { text: 'Hold the gate until dawn.', voice_type: 'preset', voice_id: 'narrator_warm' },
    });
    assert.equal(mcpTts.status, 'submitted');
    const lastMcpSubmit = fakeHf.state.submits.at(-1);
    assert.equal(lastMcpSubmit.path, '/mcp/generate_audio');
    assert.equal(lastMcpSubmit.body.model, 'text2speech_v2');
    assert.equal(lastMcpSubmit.body.variant, 'elevenlabs');
    assert.equal(lastMcpSubmit.body.voice_type, 'preset');
    assert.equal(lastMcpSubmit.body.prompt, 'Hold the gate until dawn.');
    assert.equal(lastMcpSubmit.body.text, undefined);
    assert.ok(fakeHf.state.mcpHeadersSeen.length >= prevMcpHeadersLen + 3);
    assert.equal(fakeHf.state.mcpHeadersSeen.at(-1).accept, 'application/json, text/event-stream');
    assert.equal(fakeHf.state.mcpHeadersSeen.at(-1).protocolVersion, '2025-06-18');

    // Poll SSE jobs_wait
    fakeHf.state.jobsByProviderId.get(mcpTts.providerJobId).status = 'completed';
    const mcpPoll = await provider.pollJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_connector' },
      providerJobId: mcpTts.providerJobId,
    });
    assert.equal(mcpPoll.status, 'completed');
    assert.equal(mcpPoll.terminal, true);
    assert.equal(mcpPoll.outputs[0].mimeType, 'audio/mpeg');

    // Connector media_import_url
    const impRes = await provider.importMediaUrl({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_connector' },
      url: 'https://assets.example.com/char_ref.png',
      type: 'image',
    });
    // URL import through the connector is a closed diagnostic surface (9f72dc2):
    // owned bytes are staged with uploadMedia instead, so import never sends.
    assert.equal(impRes.status, 'rejected');
    assert.equal(impRes.code, 'unsupported_connector_import_surface');
    const connectorBytes = Buffer.from('fixture audio');
    const connectorUpload = await provider.uploadMedia({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_connector' },
      bytes: connectorBytes,
      contentType: 'audio/wav',
    });
    assert.equal(connectorUpload.mediaId, 'hf_audio_fixture');
    assert.deepEqual(fakeHf.state.uploads.at(-1).bytes, connectorBytes);
    assert.equal(fakeHf.state.uploadPutHeadersSeen.at(-1).authorization, undefined);
    fakeHf.state.sseMode = false;

    // 2. REST uploadMedia strips Authorization on presigned PUT
    const upRes = await provider.uploadMedia({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_api_key' },
      bytes: Buffer.from('PNG_UPLOAD_BYTES'),
      contentType: 'image/png',
    });
    assert.match(upRes.public_url, /\/public-files\//);
    assert.equal(upRes.content_type, 'image/png');
    assert.equal(upRes.size, 16);
    assert.equal(fakeHf.state.uploadPutHeadersSeen.at(-1).authorization, undefined);
    assert.equal(fakeHf.state.uploadPutHeadersSeen.at(-1)['x-custom-upload'], 'ok');

    // 3. Seedance 2.5 REST reference-to-video enforces additionalProperties: false (no model, no audio_references)
    const fullPrompt = `${'Camera pushes in through rain. '.repeat(80)} Exact final line: stay here.`;
    const restSeedanceRef = await provider.submitJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `req_rest_vid_ref_${TEST_PREFIX}`,
      modelId: 'seedance_2_5',
      kind: 'video',
      payload: {
        prompt: fullPrompt,
        duration: 4,
        resolution: '480p',
        aspect_ratio: '16:9',
        bitrate_mode: 'standard',
        generate_audio: true,
        image_references: [upRes.public_url],
        audio_references: ['https://signed.local/voice.wav'],
      },
    });
    assert.equal(restSeedanceRef.status, 'submitted');
    const refSubmit = fakeHf.state.submits.at(-1);
    assert.equal(refSubmit.path, '/bytedance/seedance-2.5/reference-to-video');
    assert.equal(refSubmit.body.model, undefined);
    assert.equal(refSubmit.body.audio_references, undefined);
    assert.equal(refSubmit.body.prompt, fullPrompt);
    assert.deepEqual(refSubmit.body.image_urls, [upRes.public_url]);
    assert.deepEqual(refSubmit.body.audio_urls, ['https://signed.local/voice.wav']);
    assert.deepEqual(
      Object.keys(refSubmit.body).sort(),
      ['aspect_ratio', 'audio_urls', 'bitrate_mode', 'duration', 'generate_audio', 'image_urls', 'prompt', 'resolution'],
    );

    // Zero references -> routes to text-to-video
    const restSeedanceT2v = await provider.submitJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `req_rest_vid_t2v_${TEST_PREFIX}`,
      modelId: 'seedance_2_5',
      kind: 'video',
      payload: {
        prompt: 'Wide establishing harbor shot at sunrise',
        duration: 4,
        resolution: '480p',
      },
    });
    assert.equal(restSeedanceT2v.status, 'submitted');
    const t2vSubmit = fakeHf.state.submits.at(-1);
    assert.equal(t2vSubmit.path, '/bytedance/seedance-2.5/text-to-video');
    assert.equal(t2vSubmit.body.model, undefined);

    // 4. Unsupported routes fail before a transport call.
    const submitsBeforeUnavailable = fakeHf.state.submits.length;
    const rejNano = await provider.submitJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `req_404_nano_${TEST_PREFIX}`,
      modelId: 'nano_banana_2_1',
      kind: 'image',
      payload: { prompt: 'Portrait test' },
    });
    assert.equal(rejNano.status, 'rejected');
    assert.equal(rejNano.code, 'model_requires_higgsfield_connector');
    assert.equal(rejNano.retryable, false);

    const rejTts = await provider.submitJob({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `req_404_tts_${TEST_PREFIX}`,
      modelId: 'text2speech_v2',
      kind: 'tts',
      payload: { text: 'Test line' },
    });
    assert.equal(rejTts.status, 'rejected');
    assert.equal(rejTts.code, 'model_requires_higgsfield_connector');
    assert.equal(rejTts.retryable, false);
    assert.equal(fakeHf.state.submits.length, submitsBeforeUnavailable);

    // 5. estimateEndpoint + submitRestDiagnosticImage (no model field, enhance_prompt: false)
    const est = await provider.estimateEndpoint({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_api_key' },
      endpoint: 'bytedance/seedance-2.5/reference-to-video',
      body: { duration: 4, resolution: '480p' },
    });
    assert.equal(est.ok, true);
    assert.equal(est.data.credits, 12);

    const submitsBeforeDiag = fakeHf.state.submits.length;
    const diagImg = await provider.submitRestDiagnosticImage({
      ownerAuthId: USER_A,
      connection: { provider: 'higgsfield_api_key' },
      requestId: `req_diag_${TEST_PREFIX}`,
      body: {
        prompt: 'Character turnaround sheet',
        resolution: '1k',
        aspect_ratio: '16:9',
        quality: 'low',
        image_urls: [upRes.public_url],
      },
    });
    // The diagnostic Flare route is outside the locked model registry
    // (9f72dc2): it must refuse before any transport call.
    assert.equal(diagImg.status, 'rejected');
    assert.equal(diagImg.code, 'diagnostic_model_not_in_registry');
    assert.equal(fakeHf.state.submits.length, submitsBeforeDiag);
  });

  it('T22: split queue collects in-flight jobs while allowNewDispatch=false pauses new submits', async () => {
    const projectId = `${TEST_PREFIX}_p_split`;
    const accountPort = {
      async getSelectedHiggsfieldConnection({ ownerAuthId }) {
        return {
          connection_id: crypto.randomUUID(),
          owner_auth_id: ownerAuthId,
          provider: 'higgsfield_api_key',
          auth_mode: 'api_key',
          status: 'connected',
          key_hint_last4: '9988',
        };
      },
    };
    const store = createMediaStore({ sql, accountSelectionPort: accountPort });
    const assetStore = createAssetStore({ backend: 'local-parity-fs', rootDir: path.join(tempRoot, 'split-buckets') });
    const provider = createHiggsfieldProviderPort({
      // This queue-only admitted fake transport never leaves the loopback fixture.
      runProviderEffect: async ({ send }) => ({ allowed: true, response: await send(), permitId: 'fixture-permit' }),
      resolveCredential: createVaultCredentialResolver({ sql, masterKey: MASTER_KEY_HEX }),
      apiBaseUrl: fakeHf.baseUrl,
      connectorMcpUrl: fakeHf.mcpUrl,
    });
    const linked = [];
    const runner = createQueueRunner({
      store,
      assetStore,
      provider,
      resolveJobPayload: async () => ({ prompt: 'Queue recording fixture', duration: 4 }),
      storyLinkPort: { linkMediaAsset: async (args) => linked.push(args) },
    });

    const ctx = { ownerAuthId: USER_A, projectId, expectedEpoch: 1 };
    await store.ensureWriteFence(ctx);

    // Job 1 dispatched while allowNewDispatch=true
    const j1 = `${TEST_PREFIX}_split_j1`;
    await store.createJob(ctx, {
      requestId: `create_${j1}`,
      jobId: j1,
      modelId: 'seedance_2_5',
      kind: 'video',
      medium: 'film_cut',
      inputFingerprint: sha256Hex(j1),
    });
    const submitsWithoutPacket = fakeHf.state.submits.length;
    const blocked = await runner.tick(ctx, { allowNewDispatch: true, resolveJobPayload: null });
    assert.equal(blocked.blockedMissingPayload, 1);
    assert.equal(fakeHf.state.submits.length, submitsWithoutPacket);
    assert.equal((await store.getJobState(ctx, j1)).attempts.length, 0);

    const t1 = await runner.tick(ctx, { allowNewDispatch: true, allowReconcileAndCollect: true });
    assert.equal(t1.dispatched, 1);

    // Mark j1 completed on fake Higgsfield, enqueue j2, then flip allowNewDispatch=false (emergency stop!)
    const j1State = await store.getJobState(ctx, j1);
    const pid = j1State.attempts[0].provider_job_id;
    fakeHf.state.jobsByProviderId.get(pid).status = 'completed';

    const j2 = `${TEST_PREFIX}_split_j2`;
    await store.createJob(ctx, {
      requestId: `create_${j2}`,
      jobId: j2,
      modelId: 'seedance_2_5',
      kind: 'video',
      medium: 'film_cut',
      inputFingerprint: sha256Hex(j2),
    });

    const submitsBefore = fakeHf.state.submits.length;
    const t2 = await runner.tick(ctx, { allowNewDispatch: false, allowReconcileAndCollect: true });
    assert.equal(t2.collected, 1, 'In-flight job must collect while new dispatch is paused');
    assert.equal(t2.blockedNewDispatches, 1, 'Queued job j2 must stay held');
    assert.equal(fakeHf.state.submits.length, submitsBefore, 'Zero new submits when allowNewDispatch=false');
    assert.equal(linked.length, 1);
  });

  it('T31 & T21: reconciles accept-then-lost by requestId without duplicate dispatch, persists needs_check_at, enforces RetryEpisode (1+2->gave_up), enforces test_credit_guard <= 300, and recovers collected_unlinked outbox', async () => {
    const projectId = `${TEST_PREFIX}_p_machinery`;
    const accountPort = {
      async getSelectedHiggsfieldConnection({ ownerAuthId }) {
        return {
          connection_id: crypto.randomUUID(),
          owner_auth_id: ownerAuthId,
          provider: 'higgsfield_api_key',
          auth_mode: 'api_key',
          status: 'connected',
          key_hint_last4: '9988',
        };
      },
    };
    const store = createMediaStore({ sql, accountSelectionPort: accountPort });
    const assetStore = createAssetStore({ backend: 'local-parity-fs', rootDir: path.join(tempRoot, 'machinery-buckets') });
    const provider = createHiggsfieldProviderPort({
      // This queue-only admitted fake transport never leaves the loopback fixture.
      runProviderEffect: async ({ send }) => ({ allowed: true, response: await send(), permitId: 'fixture-permit' }),
      resolveCredential: createVaultCredentialResolver({ sql, masterKey: MASTER_KEY_HEX }),
      apiBaseUrl: fakeHf.baseUrl,
      connectorMcpUrl: fakeHf.mcpUrl,
    });
    const testCreditGuard = createRuntimeTestCreditGuard(sql);

    let storyOnline = false;
    const storyLinks = [];
    const clock = { now: new Date('2026-11-17T06:00:00Z') };

    const runner = createQueueRunner({
      store,
      assetStore,
      provider,
      resolveJobPayload: async () => ({ prompt: 'Queue recording fixture', duration: 4 }),
      testCreditGuard,
      needsCheckThresholdMs: 15 * 60 * 1000,
      now: () => clock.now,
      storyLinkPort: {
        isAvailable: () => storyOnline,
        linkMediaAsset: async (args) => {
          if (!storyOnline) throw new Error('story_atom_offline');
          storyLinks.push(args);
        },
      },
    });

    const ctx = { ownerAuthId: USER_A, projectId, expectedEpoch: 1 };
    await store.ensureWriteFence(ctx);

    // Seed qualification guard (max 3 credits <= 300)
    const guardId = `${TEST_PREFIX}_guard`;
    await upsertQualificationCreditGuard(sql, {
      guardId,
      harnessName: 'v2-core-test',
      projectId,
      ownerAuthId: USER_A,
      maxTestCredits: 3,
      usedTestCredits: 0,
    });

    // 1) Accept-then-lost 500 -> dispatch_uncertain + persisted needs_check_at -> reconcile by requestId -> collected_unlinked while Story offline -> recover when Story online
    const jUnc = `${TEST_PREFIX}_unc_j1`;
    await store.createJob(ctx, {
      requestId: `create_${jUnc}`,
      jobId: jUnc,
      modelId: 'seedance_2_5',
      kind: 'video',
      medium: 'comic_book',
      inputFingerprint: sha256Hex(jUnc),
    });

    fakeHf.state.nextSubmitMode = 'accept_then_drop_500';
    const submitsBeforeUnc = fakeHf.state.submits.length;
    const tUnc = await runner.tick(ctx, { qualificationGuardId: guardId, creditCostPerJob: 1 });
    assert.equal(tUnc.dispatchUncertain, 1);
    assert.equal(fakeHf.state.submits.length, submitsBeforeUnc + 1);

    let uncState = await store.getJobState(ctx, jUnc);
    assert.equal(uncState.attempts[0].status, 'dispatch_uncertain');
    assert.ok(uncState.attempts[0].needs_check_at);
    assert.equal(uncState.attempts[0].uncertainty_reason, 'higgsfield_http_500');

    // Reconcile while still in_progress -> adopts provider_job_id with ZERO duplicate submit
    fakeHf.state.nextSubmitMode = 'normal';
    const tRec1 = await runner.tick(ctx, { allowNewDispatch: false });
    assert.equal(tRec1.reconciledUncertain, 1);
    assert.equal(fakeHf.state.submits.length, submitsBeforeUnc + 1, 'Zero duplicate dispatch during reconcile');

    uncState = await store.getJobState(ctx, jUnc);
    assert.equal(uncState.attempts[0].status, 'submitted');
    assert.ok(uncState.attempts[0].provider_job_id);

    // Advance clock >15m while still in_progress -> persists needs_check_at on active attempt
    clock.now = new Date(new Date(uncState.attempts[0].created_at).getTime() + 16 * 60 * 1000);
    const tStalePoll = await runner.tick(ctx, { allowNewDispatch: false });
    assert.equal(tStalePoll.needsCheckFlagged, 1);
    uncState = await store.getJobState(ctx, jUnc);
    assert.ok(uncState.attempts[0].needs_check_at, 'needs_check_at persisted in Postgres');
    assert.equal(uncState.attempts[0].uncertainty_reason, 'exceeded_15m_polling_threshold');

    // Complete job while Story Atom is offline -> T21 collected_unlinked (assets saved, outbox pending)
    fakeHf.state.jobsByProviderId.get(uncState.attempts[0].provider_job_id).status = 'completed';
    const tCollectOffline = await runner.tick(ctx, { allowNewDispatch: false });
    assert.equal(tCollectOffline.collectedUnlinked, 1);
    uncState = await store.getJobState(ctx, jUnc);
    assert.equal(uncState.job.status, 'collected_unlinked');
    const savedAssets = await withMediaRoleTx(sql, ctx, (tx) => tx`
      SELECT * FROM media_private.assets WHERE project_id = ${projectId}
    `);
    assert.equal(savedAssets.length, 1);

    // Bring Story Atom back online -> outbox link recovers and job moves to completed
    storyOnline = true;
    const tRecover = await runner.tick(ctx, { allowNewDispatch: false });
    assert.equal(tRecover.linksRecovered, 1);
    assert.equal(storyLinks.length, 1);
    uncState = await store.getJobState(ctx, jUnc);
    assert.equal(uncState.job.status, 'completed');

    // 2) RetryEpisode cumulative attempt cap (1 initial + 2 max retries -> gave_up + shotMaterials) & test_credit_guard cap
    // Guard currently has 1 used out of 3 max -> 2 remaining credits!
    const jRetry = `${TEST_PREFIX}_retry_j2`;
    const spId = `${TEST_PREFIX}_sp_1`;
    await store.putShotPacket(ctx, {
      requestId: `sp_${spId}`,
      shotPacketId: spId,
      outputWorkspaceId: 'ws_1',
      shotId: 'shot_1',
      styleDigest: sha256Hex('style1'),
      compiledPromptText: 'Close-up in moody workshop light',
      dependencyDigest: sha256Hex('dep1'),
    });
    await store.createJob(ctx, {
      requestId: `create_${jRetry}`,
      jobId: jRetry,
      modelId: 'seedance_2_5',
      kind: 'video',
      medium: 'film_cut',
      shotPacketId: spId,
      inputFingerprint: sha256Hex(jRetry),
    });

    fakeHf.state.nextSubmitMode = 'fail_on_poll';
    // Attempt 1 (uses credit 2/3) -> fails -> retry_queued (retriesUsed=1)
    await runner.tick(ctx, { qualificationGuardId: guardId, creditCostPerJob: 1 });
    await runner.tick(ctx, { allowNewDispatch: false });
    let retryState = await store.getJobState(ctx, jRetry);
    assert.equal(retryState.retryEpisode.attempt_count, 1);
    assert.equal(retryState.job.status, 'retry_queued');

    // Attempt 2 (uses credit 3/3) -> fails -> retry_queued (retriesUsed=2)
    await runner.tick(ctx, { qualificationGuardId: guardId, creditCostPerJob: 1 });
    await runner.tick(ctx, { allowNewDispatch: false });
    retryState = await store.getJobState(ctx, jRetry);
    assert.equal(retryState.retryEpisode.attempt_count, 2);
    assert.equal(retryState.job.status, 'retry_queued');

    // Attempt 3 with credit guard exhausted -> blocked before submit!
    const tCapBlocked = await runner.tick(ctx, { qualificationGuardId: guardId, creditCostPerJob: 1 });
    assert.equal(tCapBlocked.creditGuardBlocked, 1);
    assert.equal(tCapBlocked.creditGuardReason, 'qualification_credit_cap_exceeded');

    // Allow attempt 3 (without guard cap) -> fails -> gave_up + complete shotMaterials bundle, same model
    await runner.tick(ctx, { qualificationGuardId: null });
    const tGaveUp = await runner.tick(ctx, { allowNewDispatch: false });
    assert.equal(tGaveUp.gaveUpJobs.length, 1);
    assert.equal(tGaveUp.gaveUpJobs[0].modelId, 'seedance_2_5');
    assert.equal(tGaveUp.gaveUpJobs[0].attempts.length, 3);
    assert.equal(tGaveUp.gaveUpJobs[0].compiledPromptText, 'Close-up in moody workshop light');

    retryState = await store.getJobState(ctx, jRetry);
    assert.equal(retryState.job.status, 'gave_up');
    assert.equal(retryState.retryEpisode.status, 'gave_up');
  });
});
