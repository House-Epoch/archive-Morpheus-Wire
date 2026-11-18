import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { deflateRawSync } from 'node:zlib';
import { createV2CompositionStore } from '../studio/v2-store.mjs';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STUDIO_ROOT = path.resolve(__dirname, '..');
const EDGE_PATH = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';

/**
 * Builds a minimal valid uncompressed/deflated .docx zip buffer in memory for intake testing.
 */
function buildMinimalDocxBuffer(textContent) {
  const docXml =
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">` +
    `<w:body><w:p><w:r><w:t>${textContent.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</w:t></w:r></w:p></w:body>` +
    `</w:document>`;
  const contentTypesXml =
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">` +
    `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>` +
    `<Default Extension="xml" ContentType="application/xml"/>` +
    `<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>` +
    `</Types>`;
  const relsXml =
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
    `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>` +
    `</Relationships>`;

  const entries = [
    { name: '[Content_Types].xml', data: Buffer.from(contentTypesXml, 'utf8') },
    { name: '_rels/.rels', data: Buffer.from(relsXml, 'utf8') },
    { name: 'word/document.xml', data: Buffer.from(docXml, 'utf8') },
  ];

  // CRC32 helper
  const crcTable = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    crcTable[n] = c >>> 0;
  }
  const crc32 = (buf) => {
    let c = 0xffffffff;
    for (let i = 0; i < buf.length; i += 1) c = crcTable[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  };

  const localParts = [];
  const centralParts = [];
  let offset = 0;

  for (const ent of entries) {
    const nameBuf = Buffer.from(ent.name, 'utf8');
    const compressed = deflateRawSync(ent.data);
    const crc = crc32(ent.data);

    const localHeader = Buffer.alloc(30 + nameBuf.length);
    localHeader.writeUInt32LE(0x04034b50, 0);
    localHeader.writeUInt16LE(20, 4);
    localHeader.writeUInt16LE(0, 6);
    localHeader.writeUInt16LE(8, 8);
    localHeader.writeUInt16LE(0, 10);
    localHeader.writeUInt16LE(0, 12);
    localHeader.writeUInt32LE(crc, 14);
    localHeader.writeUInt32LE(compressed.length, 18);
    localHeader.writeUInt32LE(ent.data.length, 22);
    localHeader.writeUInt16LE(nameBuf.length, 26);
    localHeader.writeUInt16LE(0, 28);
    nameBuf.copy(localHeader, 30);

    const centralHeader = Buffer.alloc(46 + nameBuf.length);
    centralHeader.writeUInt32LE(0x02014b50, 0);
    centralHeader.writeUInt16LE(20, 4);
    centralHeader.writeUInt16LE(20, 6);
    centralHeader.writeUInt16LE(0, 8);
    centralHeader.writeUInt16LE(8, 10);
    centralHeader.writeUInt16LE(0, 12);
    centralHeader.writeUInt16LE(0, 14);
    centralHeader.writeUInt32LE(crc, 16);
    centralHeader.writeUInt32LE(compressed.length, 20);
    centralHeader.writeUInt32LE(ent.data.length, 24);
    centralHeader.writeUInt16LE(nameBuf.length, 28);
    centralHeader.writeUInt16LE(0, 30);
    centralHeader.writeUInt16LE(0, 32);
    centralHeader.writeUInt16LE(0, 34);
    centralHeader.writeUInt16LE(0, 36);
    centralHeader.writeUInt32LE(0, 38);
    centralHeader.writeUInt32LE(offset, 42);
    nameBuf.copy(centralHeader, 46);

    localParts.push(localHeader, compressed);
    centralParts.push(centralHeader);
    offset += localHeader.length + compressed.length;
  }

  const centralDir = Buffer.concat(centralParts);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(0, 4);
  eocd.writeUInt16LE(0, 6);
  eocd.writeUInt16LE(entries.length, 8);
  eocd.writeUInt16LE(entries.length, 10);
  eocd.writeUInt32LE(centralDir.length, 12);
  eocd.writeUInt32LE(offset, 16);
  eocd.writeUInt16LE(0, 20);

  return Buffer.concat([...localParts, centralDir, eocd]);
}

async function startColdStudioServer({ disablePg = false } = {}) {
  const port = 4300 + Math.floor(Math.random() * 500);
  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-cold-studio-'));

  const proc = spawn(process.execPath, ['studio/server.mjs'], {
    cwd: STUDIO_ROOT,
    env: {
      PATH: process.env.PATH,
      ...(process.env.STUDIO_DIST_DIR ? { STUDIO_DIST_DIR: process.env.STUDIO_DIST_DIR } : {}),
      STUDIO_PORT: String(port),
      FILE_DIR: tempDir,
      STUDIO_COLD_LOCAL: '1',
      STUDIO_DEV_NO_AUTH: '1',
      // A fixed, synthetic host vault key for the disposable cold profile (the vault refuses writes without one).
      MORPHEUS_VAULT_MASTER_KEY: '0'.repeat(64),
      STUDIO_STORE: 'file',
      ...(disablePg ? { MORPHEUS_LOCAL_PG_URL: 'off', LOCAL_DATABASE_URL: 'off' } : {}),
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  let stdout = '';
  let stderr = '';
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`Server start timeout:\n${stdout}\n${stderr}`)), 20000);
    proc.stdout.on('data', (chunk) => {
      stdout += String(chunk);
      if (stdout.includes('"studio":"listening"')) {
        clearTimeout(timer);
        resolve();
      }
    });
    proc.stderr.on('data', (chunk) => { stderr += String(chunk); });
    proc.on('exit', (code) => {
      clearTimeout(timer);
      reject(new Error(`Server exited ${code}:\n${stdout}\n${stderr}`));
    });
  });

  return {
    origin: `http://127.0.0.1:${port}`,
    tempDir,
    stop: async () => {
      if (proc.exitCode === null) proc.kill();
      await new Promise((r) => setTimeout(r, 200));
      fs.rmSync(tempDir, { recursive: true, force: true });
    },
  };
}

test('Cold studio/server.mjs HTTP API + Hard 3D Gate + .docx Intake + write-only Connections + authored order + asset refresh ($0 spend)', async () => {
  const srv = await startColdStudioServer();
  try {
    // 1. Cold project creation
    const madeRes = await fetch(`${srv.origin}/studio-api/projects`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Orchid Cold Test' }),
    });
    assert.equal(madeRes.status, 200);
    const made = await madeRes.json();
    assert.ok(made.project_id.startsWith('project_'));

    // 2. Hard 3D Gate rejects compile before SpatialLang 3D previs
    const blockedRes = await fetch(`${srv.origin}/v2/projects/${made.project_id}/production/compile-shot`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ medium: 'film_cut' }),
    });
    assert.equal(blockedRes.status, 422);
    const blockedBody = await blockedRes.json();
    assert.equal(blockedBody.error, 'missing_spatial_previs_grounding');

    // 3. .docx intake extraction via mammoth
    const docxBytes = buildMinimalDocxBuffer('EXT. CANAL QUAY - DAWN\nLIN (20s) holds a folded orchid letter.');
    const intakeRes = await fetch(`${srv.origin}/studio-api/v2/projects/${made.project_id}/story/intake`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        fileName: 'Orchids-Gambit.docx',
        contentBase64: docxBytes.toString('base64'),
      }),
    });
    assert.equal(intakeRes.status, 200);
    const intake = await intakeRes.json();
    assert.equal(intake.format, 'docx');
    assert.match(intake.excerpt, /CANAL QUAY/);

    // 4. BYO Connections write-only with zero secret reflection
    const fakeSecret = 'sk-ant-test-cold-secret-9876';
    const putConnRes = await fetch(`${srv.origin}/studio-api/v2/connections`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        provider: 'anthropic_api_key',
        auth_mode: 'api_key',
        plaintext_secret: fakeSecret,
        label: 'Cold Test Claude',
      }),
    });
    assert.equal(putConnRes.status, 200);
    const putConnText = await putConnRes.text();
    assert.equal(putConnText.includes(fakeSecret), false, 'Plaintext secret must NEVER reflect in HTTP response');
    const putConn = JSON.parse(putConnText);
    assert.equal(putConn.connection.keyHintLast4, '9876'); // spec masked shape {provider, connected, keyHintLast4, status}

    const verifyRes = await fetch(`${srv.origin}/studio-api/v2/connections/anthropic_api_key/verify`, {
      method: 'POST',
    });
    assert.equal(verifyRes.status, 200);
    const verified = await verifyRes.json();
    assert.equal(verified.verified, true);

    // 5. No credit-budget gate: PLAN-022 removes Studio spend caps, so the old ledger route is gone.
    const capRes = await fetch(`${srv.origin}/v2/projects/${made.project_id}/spend/record`, { method: 'POST' });
    assert.equal(capRes.status, 404);

    // 6. Authored output order needs the story's shots: a cold project without them is refused, never silently empty.
    const planRes = await fetch(`${srv.origin}/studio-api/v2/projects/${made.project_id}/story/presentation-plan`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ outputWorkspaceId: made.outputs?.[0]?.id ?? 'ws_missing', order: ['tp_0001'] }),
    });
    assert.equal(planRes.status, made.outputs?.[0]?.id ? 422 : 404);

    // 7. A media link refreshes through its asset id; an unknown asset is 404, never a new generation
    const refreshRes = await fetch(`${srv.origin}/studio-api/v2/projects/${made.project_id}/assets/missing.png/url`);
    assert.equal(refreshRes.status, 404);
  } finally {
    await fetch(`${srv.origin}/studio-api/v2/connections/anthropic_api_key`, { method: 'DELETE' }).catch(() => {});
    await srv.stop();
  }
});

test('Real headless msedge.exe drives all 6 Studio destinations end-to-end against cold studio/server.mjs ($0 spend)', async () => {
  assert.equal(fs.existsSync(EDGE_PATH), true, `Expected Edge at ${EDGE_PATH}`);
  assert.equal(fs.existsSync(path.join(process.env.STUDIO_DIST_DIR ? path.resolve(process.env.STUDIO_DIST_DIR) : path.join(STUDIO_ROOT, 'dist'), 'index.html')), true, 'Run npm run build before E2E');

  const srv = await startColdStudioServer({ disablePg: true });
  const browser = await chromium.launch({
    executablePath: EDGE_PATH,
    headless: true,
    args: ['--no-sandbox', '--disable-gpu-sandbox'],
  });

  try {
    const context = await browser.newContext({ viewport: { width: 1360, height: 860 } });
    const page = await context.newPage();

    const consoleErrors = [];
    const pageErrors = [];
    const externalRequests = [];
    const failedLocalRequests = [];

    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    page.on('pageerror', (err) => pageErrors.push(String(err)));
    page.on('request', (req) => {
      const url = req.url();
      if (!url.startsWith(srv.origin) && !url.startsWith('data:') && !url.startsWith('blob:')) {
        externalRequests.push(url);
      }
    });
    page.on('response', (res) => {
      if (res.url().startsWith(srv.origin) && res.status() >= 400) {
        failedLocalRequests.push(`${res.status()} ${res.url()}`);
      }
    });

    // Cold browser navigation straight to #/studio (NO addInitScript!)
    await page.goto(`${srv.origin}/#/studio`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-testid="studio-shelf"]');
    await page.waitForSelector('[data-testid="tape-project_lantern"]');
    await page.click('[data-testid="tape-project_lantern"]');

    // 1. OVERVIEW: the spec destinations, the context path, the next step from real queue state
    await page.waitForSelector('[data-testid="dest-view-overview"]');
    const tabs = await page.$$eval('[role="tab"][id^="dest-tab-"]', (els) => els.map((e) => e.textContent));
    assert.deepEqual(tabs, ['Overview', 'Story', 'Scenes', 'References', 'Production', 'Delivery']);
    await page.waitForSelector('[data-testid="overview-guided-harness"]');
    assert.equal(await page.locator('[data-testid="overview-spend-tracker"]').count(), 0, 'No credit-budget chrome in Studio');

    // 2. STORY: graph lens, then List (beats with editable lengths) and Timeline (authored order saved to the server)
    await page.click('[data-testid="dest-tab-story"]');
    await page.waitForSelector('.sa-graph-navigator canvas', { state: 'visible' });
    await page.click('[data-testid="lens-list"]');
    await page.waitForSelector('[data-testid="tp-row-tp_0001"]');
    await page.click('[data-testid="lens-timeline"]');
    await page.waitForSelector('[data-testid="timeline-item-tp_0002"]');
    await page.click('[data-testid="timeline-up-tp_0002"]');
    await page.click('[data-testid="timeline-save"]');
    await page.waitForFunction(() => /Order 1/.test(document.querySelector('[data-testid="timeline-plan-revision"]')?.textContent || ''));
    const overview = await (await page.request.get(`${srv.origin}/studio-api/v2/projects/project_lantern/overview`)).json();
    const plans = Object.values(overview.presentation_plans ?? {});
    assert.equal(plans.length, 1);
    assert.deepEqual(plans[0].items.map((i) => i.tpSpan[0]).slice(0, 2), ['tp_0002', 'tp_0001']);

    // 3. SCENES: roster and staging; the camera can be directed in words, and an unconnected 3D engine says so
    await page.click('[data-testid="dest-tab-scenes"]');
    await page.waitForSelector('[data-testid="dest-view-scenes"]');
    await page.waitForSelector('[data-testid="scenes-staging"]');
    await page.waitForSelector('[data-testid="previs-direct"]');

    // 4. REFERENCES
    await page.click('[data-testid="dest-tab-references"]');
    await page.waitForSelector('[data-testid="dest-view-references"]');

    // 5. PRODUCTION: Edit and Shots for the selected output
    await page.click('[data-testid="dest-tab-production"]');
    await page.waitForSelector('[data-testid="output-strip"]');
    await page.click('[data-testid="output-view-shots"]');
    await page.waitForSelector('[data-testid="dest-view-shots"]');

    // 6. DELIVERY: scorecard and the flipbook player
    await page.click('[data-testid="dest-tab-delivery"]');
    await page.waitForSelector('[data-testid="dest-view-delivery"]');
    await page.waitForSelector('[data-testid="delivery-scorecard"]');

    assert.deepEqual(externalRequests, [], `Zero external network requests allowed: ${externalRequests.join(', ')}`);
    assert.deepEqual(failedLocalRequests, [], `Unexpected local HTTP errors: ${failedLocalRequests.join(', ')}`);
    assert.deepEqual(pageErrors, [], `Uncaught page errors: ${pageErrors.join(' | ')}`);
    assert.deepEqual(consoleErrors, [], `Console errors: ${consoleErrors.join(' | ')}`);
  } finally {
    await browser.close();
    await srv.stop();
  }
});

test('Async Higgsfield job persistence + /production/poll resume without double-charge + non-Lantern story prompt derivation ($0 spend)', async () => {
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-async-poll-'));
  let submitCount = 0;
  let pollCount = 0;
  const stubJobId = '01a1ea19-d2bf-75d3-8ff2-4072cf7ac057';

  const store = createV2CompositionStore({
    dataDir,
    higgsfieldPortFactory: () => ({
      async uploadMedia() {
        return { public_url: 'https://cdn.example.invalid/mock-ref.bin' };
      },
      async submitJob() {
        submitCount += 1;
        return { status: 'submitted', providerJobId: stubJobId };
      },
      async submitRestDiagnosticImage() {
        submitCount += 1;
        return { status: 'submitted', providerJobId: `img_${stubJobId}` };
      },
      async pollJob({ providerJobId }) {
        pollCount += 1;
        if (pollCount === 1) {
          return { status: 'in_progress', providerJobId, terminal: false, outputs: [] };
        }
        return {
          status: 'completed',
          providerJobId,
          terminal: true,
          outputs: [{ url: 'https://cdn.example.invalid/out.mp4', mimeType: 'video/mp4' }],
        };
      },
      async downloadOutput() {
        return { bytes: Buffer.from('00000018667479706d703432', 'hex'), mimeType: 'video/mp4' };
      },
    }),
  });

  try {
    // 1. Non-Lantern project (InterKnotted High Forest) must have ZERO harbor/pier/lantern leakage
    const made = await store.createProject('InterKnotted High Forest');
    await store.intakeStory(made.project_id, {
      fileName: 'InterKnotted.docx',
      text: 'EXT. HIGH FOREST - DAWN\nELENA\nKeep your eyes on the canopy ridge.',
    });
    await store.comprehendStory(made.project_id, { mode: 'deterministic' });
    const cardRes = await store.synthesizeStarterCards(made.project_id);
    const cardsJson = JSON.stringify(cardRes.cards).toLowerCase();
    assert.equal(/harbor|pier|salt mist|lighthouse|lantern|sea wind|sea spray|foghorn/.test(cardsJson), false, `Starter cards leaked Lantern wording: ${cardsJson}`);

    await store.buildSpatialPrevis(made.project_id);
    await store.renderSpatialCaptures(made.project_id);
    await store.approveVideoGate(made.project_id, { resolution: '480p', duration_seconds: 4 });

    const packet = await store.compileShotPacket(made.project_id, { medium: 'film_cut', continuityMode: 'starts' });
    const promptLower = packet.assembled_prompt.toLowerCase();
    assert.equal(/harbor|pier|salt mist|coastal|lantern/.test(promptLower), false, `Shot prompt leaked Lantern wording: ${packet.assembled_prompt}`);
    assert.match(packet.assembled_prompt, /High Forest/i);
    assert.match(packet.assembled_prompt, /Keep your eyes on the canopy ridge/);

    // 2. Async live dispatch persists in_progress BEFORE terminal & charges 0 USD until completion
    const subOut = await store.dispatchGeneration(made.project_id, {
      kind: 'video',
      dryRun: false,
      live: true,
      async: true,
      requestId: 'req_interknotted_vid_1',
    });
    assert.equal(submitCount, 1);
    assert.equal(subOut.status, 'in_progress');
    assert.equal(subOut.generation.provider_job_id, stubJobId);
    assert.equal(subOut.generation.spend_recorded, false);
    assert.equal(subOut.spend.spent_usd, 0);

    // 3. First poll: still in_progress, still 0 USD recorded
    const p1 = await store.pollGenerationJob(made.project_id, { providerJobId: stubJobId, waitMs: 0 });
    assert.equal(p1.status, 'in_progress');
    assert.equal(p1.spend.spent_usd, 0);

    // 4. Second poll: completed, MP4 saved, 12 cr / $0.18 recorded ONCE
    const p2 = await store.pollGenerationJob(made.project_id, { providerJobId: stubJobId, waitMs: 0 });
    assert.equal(p2.status, 'completed');
    assert.ok(p2.generation.url && p2.generation.url.endsWith('.mp4'));
    assert.equal(p2.generation.spend_recorded, true);
    assert.equal(p2.spend.spent_usd, 0.18);
    assert.equal(p2.spend.credits_by_provider.higgsfield, 12);

    // 5. Duplicate poll & duplicate requestId dispatch MUST be idempotent (zero double-submit, zero double-spend)
    const p3 = await store.pollGenerationJob(made.project_id, { providerJobId: stubJobId, waitMs: 0 });
    const dupSub = await store.dispatchGeneration(made.project_id, {
      kind: 'video',
      dryRun: false,
      live: true,
      requestId: 'req_interknotted_vid_1',
    });
    assert.equal(submitCount, 1);
    assert.equal(p3.spend.spent_usd, 0.18);
    assert.equal(dupSub.spend.spent_usd, 0.18);
    assert.equal(dupSub.spend.credits_by_provider.higgsfield, 12);
  } finally {
    fs.rmSync(dataDir, { recursive: true, force: true });
  }
});
