import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, describe, it } from 'node:test';
import zlib from 'node:zlib';

import { scanForForbiddenByoOrWalletFields } from '@morpheus/contracts';
import {
  ApiSpendTracker,
  buildGuidedHarnessQueue,
  createApiSpendTracker,
  createRuntimeDispatcher,
  createV2ProjectStore,
  detectEnvByoStatus,
  estimateVideoQualityTable,
  evaluateHarnessSubmission,
  extractIntakeScript,
  resolveEnvByoSecret,
  startHttpServer,
  synthesizeEngineMadeCards,
} from '../src/index.mjs';

const OWNER_A = '11111111-1111-4111-8111-111111111111';
const tempDirs = [];

after(() => {
  for (const d of tempDirs) {
    fs.rmSync(d, { recursive: true, force: true });
  }
});

/**
 * Builds a minimal valid PKZIP (.docx) archive in memory with `word/document.xml`.
 */
function buildSyntheticDocxBuffer(paragraphs) {
  const xmlBody = paragraphs
    .map((p) => `<w:p><w:r><w:t>${p.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</w:t></w:r></w:p>`)
    .join('');
  const documentXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${xmlBody}</w:body></w:document>`;
  const nameBuf = Buffer.from('word/document.xml', 'utf8');
  const rawData = Buffer.from(documentXml, 'utf8');
  const compressed = zlib.deflateRawSync(rawData);

  const lfh = Buffer.alloc(30 + nameBuf.length);
  lfh.writeUInt32LE(0x04034b50, 0);
  lfh.writeUInt16LE(20, 4);
  lfh.writeUInt16LE(0, 6);
  lfh.writeUInt16LE(8, 8);
  lfh.writeUInt32LE(0, 14);
  lfh.writeUInt32LE(compressed.length, 18);
  lfh.writeUInt32LE(rawData.length, 22);
  lfh.writeUInt16LE(nameBuf.length, 26);
  lfh.writeUInt16LE(0, 28);
  nameBuf.copy(lfh, 30);

  const cdOffset = lfh.length + compressed.length;
  const cdh = Buffer.alloc(46 + nameBuf.length);
  cdh.writeUInt32LE(0x02014b50, 0);
  cdh.writeUInt16LE(20, 4);
  cdh.writeUInt16LE(20, 6);
  cdh.writeUInt16LE(0, 8);
  cdh.writeUInt16LE(8, 10);
  cdh.writeUInt32LE(0, 16);
  cdh.writeUInt32LE(compressed.length, 20);
  cdh.writeUInt32LE(rawData.length, 24);
  cdh.writeUInt16LE(nameBuf.length, 28);
  cdh.writeUInt16LE(0, 30);
  cdh.writeUInt16LE(0, 32);
  cdh.writeUInt32LE(0, 42);
  nameBuf.copy(cdh, 46);

  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(1, 8);
  eocd.writeUInt16LE(1, 10);
  eocd.writeUInt32LE(cdh.length, 12);
  eocd.writeUInt32LE(cdOffset, 16);

  return Buffer.concat([lfh, compressed, cdh, eocd]);
}

/**
 * Builds a minimal valid PDF buffer containing a FlateDecode BT..ET text stream.
 */
function buildSyntheticPdfBuffer(lines) {
  const streamText = `BT /F1 12 Tf 72 720 Td ${lines.map((l) => `(${l}) Tj T*`).join(' ')} ET`;
  const compressed = zlib.deflateSync(Buffer.from(streamText, 'latin1'));
  const header = Buffer.from('%PDF-1.4\n1 0 obj\n<< /Length ' + compressed.length + ' /Filter /FlateDecode >>\nstream\n', 'latin1');
  const footer = Buffer.from('\nendstream\nendobj\n%%EOF\n', 'latin1');
  return Buffer.concat([header, compressed, footer]);
}

describe('Morpheus Runtime v2 Concierge: Guided Harness, Engine-Made Cards, Intake, Spend Cap & HTTP Routes', () => {
  it('builds Guided Harness ready/pending queues and holds out-of-order submissions with prerequisite_notice', () => {
    const emptyState = { projectId: 'proj_guided_1', medium: 'film_cut' };
    const q0 = buildGuidedHarnessQueue(emptyState);
    assert.equal(q0.stage, 'story');
    assert.equal(q0.ready.length, 1);
    assert.equal(q0.ready[0].stage, 'story');
    assert.ok(q0.pending.length >= 4);
    assert.ok(q0.prerequisite_notices.length >= 4);

    // Out-of-order production submission is kept as pending, never discarded
    const ooo = evaluateHarnessSubmission(emptyState, { stage: 'production', cardType: 'clip' });
    assert.equal(ooo.ok, false);
    assert.equal(ooo.status, 'pending');
    assert.equal(ooo.kept, true);
    assert.equal(ooo.prerequisite_notice.contract, 'runtime.prerequisite_notice/1');
    assert.ok(ooo.prerequisite_notice.missingDependencies.includes('story'));
    assert.ok(ooo.prerequisite_notice.missingDependencies.includes('spatial_previs'));
    assert.ok(ooo.prerequisite_notice.orderedActionPlan.length >= 3);

    // Progress through story -> cards -> spatial -> references -> production -> delivery
    const fullState = {
      projectId: 'proj_guided_1',
      medium: 'film_cut',
      comprehended: true,
      timePoints: [{ tp_id: 'tp_0001', ordinal: 1, duration_seconds: 4 }],
      lexicon: [
        { entity_id: 'ent_01J00000000000000000000001', canonical_name: 'mara', entity_class: 'character' },
        { entity_id: 'ent_01J00000000000000000000002', canonical_name: 'courtyard', entity_class: 'location' },
      ],
      cards: [{ card: 'character_sheet', name: 'mara_sheet', approved: true }],
      references: [{ entityId: 'mara', approved: true }],
      spatial: {
        checkReport: {
          completedStages: ['static', 'sampled_state', 'rendered'],
          checks: [{ checkId: 'zero_dead_frames', stage: 'rendered', result: 'passed' }],
        },
        locationGrid: { assetId: 'grid_1', actor_free: true },
      },
      videoQualityGate: { approved: true, resolution: '480p' },
      production: { outputs: [{ id: 'clip_1', status: 'approved' }] },
      deliveries: [{ deliveryId: 'del_1', status: 'complete' }],
    };
    const qDone = buildGuidedHarnessQueue(fullState);
    assert.equal(qDone.completed.length, 6);
    assert.equal(qDone.ready.length, 0);
    assert.equal(qDone.pending.length, 0);
  });

  it('extracts .docx and .pdf scripts cleanly (pure Node + pluggable pdfExtractor hook) and synthesizes Engine-Made Cards', async () => {
    const docxBuf = buildSyntheticDocxBuffer([
      'INT. RAINY ALLEY - NIGHT',
      'Mara steps under the sodium lamp holding the brass key.',
    ]);
    const docxRes = await extractIntakeScript({
      fileName: 'InterKnotted-Sample.docx',
      contentBase64: docxBuf.toString('base64'),
    });
    assert.equal(docxRes.format, 'docx');
    assert.match(docxRes.text, /RAINY ALLEY/);
    assert.match(docxRes.text, /brass key/);

    const pdfBuf = buildSyntheticPdfBuffer([
      'EXT. ORCHID GREENHOUSE - DAWN',
      'Iris inspects the glass pane quietly.',
    ]);
    const pdfRes = await extractIntakeScript({
      fileName: 'Orchids-Gambit.pdf',
      buffer: pdfBuf,
    });
    assert.equal(pdfRes.format, 'pdf');
    assert.match(pdfRes.text, /ORCHID GREENHOUSE/);
    assert.match(pdfRes.text, /glass pane/);

    const customPdfRes = await extractIntakeScript({
      fileName: 'Custom.pdf',
      buffer: Buffer.from('%PDF-1.4\n', 'latin1'),
      pdfExtractor: async () => 'Hook extracted scene text.',
    });
    assert.equal(customPdfRes.text, 'Hook extracted scene text.');

    const synthesized = synthesizeEngineMadeCards({
      projectId: 'proj_synth_1',
      medium: 'film_cut',
      lexicon: [
        { entity_id: 'ent_01J00000000000000000000001', canonical_name: 'Mara', entity_class: 'character' },
        { entity_id: 'ent_01J00000000000000000000002', canonical_name: 'Brass Key', entity_class: 'prop' },
        { entity_id: 'ent_01J00000000000000000000003', canonical_name: 'Rainy Alley', entity_class: 'location' },
      ],
      timePoints: [
        { tp_id: 'tp_0001', duration_seconds: 4 },
        { tp_id: 'tp_0002', duration_seconds: 6 },
      ],
      progressions: [{ subject: 'Mara', name: 'soaked_coat', tp_id: 'tp_0002' }],
      scenes: [{ sceneId: 'scene_01', title: 'Alley Entrance', location: 'Rainy Alley' }],
      cards: [{ card: 'character_sheet', name: 'mara_sheet', notes: ['keep silver earring'], approved: true }],
    });

    assert.equal(synthesized.countsByType.character_sheet, 1);
    assert.equal(synthesized.countsByType.state_reference, 2); // baseline + soaked_coat progression
    assert.equal(synthesized.countsByType.prop_reference, 1);
    assert.equal(synthesized.countsByType.location_reference, 1);
    assert.equal(synthesized.countsByType.virtual_set, 1);
    assert.equal(synthesized.countsByType.clip, 2);
    const maraSheet = synthesized.cards.find((c) => c.name === 'mara_sheet');
    assert.deepEqual(maraSheet.notes, ['keep silver earring']);
    assert.equal(maraSheet.approved, true);
    assert.ok(synthesized.inverse_links['@rainy_alley_loc_ref'].includes('shot_001'));
  });

  it('enforces One Human Gate Video Quality Table, the separate qualification-only tracker, and OPENAI_API / OPENAI_API_KEY detection', () => {
    const table = estimateVideoQualityTable({
      projectId: 'proj_vq',
      shotDurations: [4, 6],
      remainingUsd: 20.0,
    });
    assert.equal(table.duration_seconds, 10);
    assert.equal(table.rows.length, 3);
    assert.equal(table.rows[0].resolution, '480p');
    assert.equal(table.rows[0].credits_per_second, 3);
    assert.equal(table.rows[0].total_credits, 30);
    assert.equal(table.rows[0].estimated_usd, 1.5);
    assert.equal(scanForForbiddenByoOrWalletFields(table).valid, true);

    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-spend-'));
    tempDirs.push(tmpDir);
    const persistPath = path.join(tmpDir, 'spend-ledger.json');

    const tracker1 = createApiSpendTracker({ usdCap: 20.0, persistPath });
    tracker1.record({ provider: 'anthropic', model: 'claude-sonnet', operation: 'comprehend', usd: 2.5, projectId: 'p1' });
    tracker1.record({ provider: 'openai_api_key', model: 'gpt-4o', operation: 'review', usd: 3.5, projectId: 'p1' });
    tracker1.record({ provider: 'higgsfield_api_key', model: 'seedance_2_5', operation: 'video', usd: 12.0, projectId: 'p1' });

    // Reload from persistent file and verify remaining budget & fail-closed $20.00 ceiling
    const tracker2 = new ApiSpendTracker({ usdCap: 20.0, persistPath });
    const summary = tracker2.getLedgerSummary();
    assert.equal(summary.usd_cap, 20.0);
    assert.equal(summary.spent_usd, 18.0);
    assert.equal(summary.remaining_usd, 2.0);
    assert.equal(summary.by_provider.anthropic, 2.5);
    assert.equal(summary.by_provider.openai, 3.5);
    assert.equal(summary.by_provider.higgsfield, 12.0);
    assert.equal(scanForForbiddenByoOrWalletFields(summary).valid, true);

    assert.throws(
      () => tracker2.record({ provider: 'higgsfield', model: 'seedance_2_5', operation: 'video', usd: 2.01, projectId: 'p1' }),
      (err) => err.code === 'budget_cap_exceeded',
    );

    // Env BYO mapping supporting OPENAI_API alongside OPENAI_API_KEY with keyHintLast4 only
    const fakeEnv = {
      OPENAI_API: 'sk-synthetic-test-only-9876',
      ANTHROPIC_API_KEY: 'sk-ant-synthetic-test-4321',
      HIGGSFIELD_API_KEY: 'hf_synthetic_test_2468',
    };
    const detected = detectEnvByoStatus(fakeEnv);
    const openaiDet = detected.find((d) => d.spendProvider === 'openai');
    assert.equal(openaiDet.connected, true);
    assert.equal(openaiDet.envVarMatched, 'OPENAI_API');
    assert.equal(openaiDet.keyHintLast4, '9876');
    assert.equal(JSON.stringify(detected).includes('sk-synthetic'), false);
    assert.equal(resolveEnvByoSecret('openai', fakeEnv).envVar, 'OPENAI_API');
  });

  it('serves all /v2/* and /studio-api/v2/* routes end-to-end with 3D gate, human video gate, owner ports and custom routes', async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-http-v2-'));
    tempDirs.push(tmpDir);

    const projectStore = createV2ProjectStore({ persistDir: path.join(tmpDir, 'projects') });

    const v2Ports = {
      story: {
        comprehend: async ({ projectId }) => {
          const result = {
          projectId,
          comprehended: true,
          lexicon: [
            { entity_id: 'ent_01J00000000000000000000001', canonical_name: 'Mara', entity_class: 'character' },
            { entity_id: 'ent_01J00000000000000000000002', canonical_name: 'Alley', entity_class: 'location' },
          ],
          timePoints: [{ tp_id: 'tp_0001', ordinal: 1, duration_seconds: 4, duration_source: 'model_estimate', timeAnchorMode: 'opus_context', action_summary: 'Mara enters alley.' }],
          scenes: [{ sceneId: 'scene_01', title: 'Alley', location: 'Alley', tpIds: ['tp_0001'] }],
          };
          projectStore.saveProject(projectId, { ...projectStore.getProject(projectId), ...result });
          return result;
        },
        patchTimePoint: async ({ projectId, payload }) => ({ projectId, patch: payload.patch }),
      },
      spatial: {
        buildPrevis: async ({ projectId }) => ({
          projectId,
          worldBundle: { contract: 'spatial.world_bundle/2', bundleId: 'wb_1', bundleRevision: 1 },
          checkReport: {
            contract: 'spatial.check_report/1',
            reportId: 'chk_1',
            sceneRevision: 1,
            policyVersion: '2.0.0',
            completedStages: ['static', 'sampled_state', 'rendered'],
            checks: [{ checkId: 'zero_dead_frames', stage: 'rendered', result: 'passed' }],
          },
          locationGrid: { assetId: 'grid_alley_01', actor_free: true },
          blockingStills: [{ shotId: 'shot_001', assetId: 'still_001' }],
          previsMp4s: [{ shotId: 'shot_001', assetId: 'previs_001' }],
          mediaAssets: { grid_alley_01: { mimeType: 'application/json', label: 'Actor-Free 3D Grid' } },
        }),
        patchScene: async ({ projectId, payload }) => ({ projectId, patched: true, patch: payload }),
        checkScene: async ({ projectId }) => ({ projectId, status: 'passed' }),
        renderCapture: async ({ projectId }) => ({ projectId, rendered: true, assetId: 'previs_001' }),
      },
      media: {
        prepareReferences: async ({ projectId }) => ({
          projectId,
          styleSheet: { assetId: 'style_01', banner: 'STYLE REFERENCE - DO NOT USE' },
          references: [{ entityId: 'mara', role: 'character_sheet', approved: true, assetId: 'ref_mara_01' }],
        }),
        restampReference: async ({ projectId, payload }) => ({ projectId, restamped: true, label: payload.label }),
        compileShot: async ({ projectId, payload }) => ({
          contract: 'media.shot_packet/1',
          projectId,
          shotId: payload.shotId ?? 'shot_001',
          sevenPartPrompt: { camera: 'Medium tracking', composition: 'Rule of thirds', grade: 'Cool sodium night' },
        }),
        dispatchGeneration: async ({ projectId, payload }) => ({
          dispatched: true,
          projectId,
          jobId: 'job_sim_01',
          resolution: payload.resolution ?? '480p',
          paidApiSpend: 0,
        }),
        applyComicBalloonPatch: async ({ projectId, payload }) => ({ projectId, applied: true, patch: payload }),
        buildFlipbook: async ({ projectId }) => ({ projectId, flipbook_id: 'fb_01', aspect_ratio: '2:3', pages: [] }),
      },
      skills: {
        validateOrthogonality: async ({ projectId }) => ({
          projectId,
          alerts: [{
            contract: 'contract.conflict_alert/1',
            alertId: 'alt_01',
            whereToFix: { primaryCardId: 'card_1', primaryCardType: 'state', primaryFacet: 'wear' },
            howToFix: 'Move garment name to Wardrobe',
            suggestedPatches: [{ operation: 'patch', cardId: 'card_1', facet: 'wear', suggestedValueHint: 'soaked' }],
          }],
        }),
        applyPatch: async ({ projectId, payload }) => ({ projectId, applied: true, patch: payload }),
      },
    };

    const dispatcher = createRuntimeDispatcher({ v2Ports, projectStore });
    const srv = await startHttpServer({
      dispatcher,
      v2Ports,
      authenticateRequest: (request) => request.headers.authorization === 'Bearer synthetic-owner'
        ? { ownerAuthId: OWNER_A, principalId: OWNER_A, projectId: 'proj_e2e_v2' }
        : null,
      customRoutes: [
        {
          method: 'GET',
          pattern: '/v2/custom/ping',
          handler: async ({ replyJson }) => {
            replyJson(200, { ok: true, dynamicRoute: true });
          },
        },
      ],
    });

    const headers = {
      'content-type': 'application/json',
      authorization: 'Bearer synthetic-owner',
    };

    try {
      // Unauthenticated request rejected with 401
      const unauth = await fetch(`${srv.baseUrl}/v2/connections`);
      assert.equal(unauth.status, 401);

      // Dynamic customRoute works cleanly
      const ping = await fetch(`${srv.baseUrl}/v2/custom/ping`, { headers });
      assert.equal(ping.status, 200);
      assert.equal((await ping.json()).dynamicRoute, true);

      // BYO Connections via /studio-api/v2/connections (zero plaintext reflection)
      const synthSecret = 'hf_synthetic_supersecret_9911';
      const putConn = await fetch(`${srv.baseUrl}/studio-api/v2/connections`, {
        method: 'PUT',
        headers,
        body: JSON.stringify({ provider: 'higgsfield_api_key', auth_mode: 'api_key', plaintext_secret: synthSecret }),
      });
      assert.equal(putConn.status, 200);
      const putConnJson = await putConn.json();
      assert.equal(putConnJson.connection.keyHintLast4, '9911');
      assert.equal(JSON.stringify(putConnJson).includes(synthSecret), false);

      const getConn = await fetch(`${srv.baseUrl}/v2/connections`, { headers });
      assert.equal(getConn.status, 200);
      const getConnJson = await getConn.json();
      assert.equal(getConnJson.connections.length, 1);
      assert.equal(Object.hasOwn(getConnJson, 'envDetected'), false);

      const verifyConn = await fetch(`${srv.baseUrl}/v2/connections/higgsfield_api_key/verify`, {
        method: 'POST',
        headers,
        body: JSON.stringify({}),
      });
      assert.equal(verifyConn.status, 200);
      assert.equal((await verifyConn.json()).verified, true);

      // Cross-project token scope enforcement on /v2/projects/:id/*
      const crossProj = await fetch(`${srv.baseUrl}/v2/projects/proj_other/overview`, {
        headers: { ...headers, 'x-morpheus-project-id': 'proj_e2e_v2' },
      });
      assert.equal(crossProj.status, 403);
      assert.equal((await crossProj.json()).error.code, 'cross_project_denied');

      const projectId = 'proj_e2e_v2';

      // Hard 3D Gate blocks video compile/dispatch BEFORE SpatialLang build
      const earlyDispatch = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/production/dispatch`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ kind: 'clip', resolution: '480p', durationSeconds: 4 }),
      });
      assert.equal(earlyDispatch.status, 412);
      assert.equal((await earlyDispatch.json()).error.code, 'missing_spatial_previs_grounding');

      // 1. Story Intake + Comprehend + Patch TimePoint
      const intake = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/story/intake`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          fileName: 'InterKnotted.docx',
          contentBase64: buildSyntheticDocxBuffer(['Mara runs into the alley.']).toString('base64'),
        }),
      });
      assert.equal(intake.status, 200);

      const comp = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/story/comprehend`, {
        method: 'POST',
        headers,
        body: JSON.stringify({}),
      });
      assert.equal(comp.status, 200);

      const patchTp = await fetch(`${srv.baseUrl}/v2/story/patch-time-point`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          operation: 'story.patchTimePoint',
          projectId,
          tpId: 'tp_0001',
          patch: { duration_seconds: 5, duration_source: 'user_edit', timeAnchorMode: 'opus_context' },
        }),
      });
      assert.equal(patchTp.status, 200);

      // 2. Starter Cards + Overview
      const starter = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/cards/starter`, {
        method: 'POST',
        headers,
        body: JSON.stringify({}),
      });
      assert.equal(starter.status, 200);
      assert.ok((await starter.json()).totalCards >= 4);

      // 3. SpatialLang 3D Build & Media asset read
      const spatialBuild = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/spatial/build`, {
        method: 'POST',
        headers,
        body: JSON.stringify({}),
      });
      assert.equal(spatialBuild.status, 200);

      const spatialMedia = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/spatial/media/grid_alley_01`, { headers });
      assert.equal(spatialMedia.status, 200);

      // 4. References Prepare + Orthogonality Validate + Patch
      const prepRefs = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/references/prepare`, {
        method: 'POST',
        headers,
        body: JSON.stringify({}),
      });
      assert.equal(prepRefs.status, 200);

      const valOrtho = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/references/validate-cards`, {
        method: 'POST',
        headers,
        body: JSON.stringify({}),
      });
      assert.equal(valOrtho.status, 200);
      assert.equal((await valOrtho.json()).alerts.length, 1);

      // 5. Production: Compile succeeds now, but Dispatch blocked by One Human Gate (`video_quality_gate_required`)
      const compileShot = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/production/compile-shot`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ shotId: 'shot_001', kind: 'clip' }),
      });
      assert.equal(compileShot.status, 200);

      const gateBlocked = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/production/dispatch`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ kind: 'clip', resolution: '480p', durationSeconds: 4 }),
      });
      assert.equal(gateBlocked.status, 412);
      assert.equal((await gateBlocked.json()).error.code, 'video_quality_gate_required');

      // Estimate & Approve Video Quality Gate
      const est = await fetch(`${srv.baseUrl}/v2/production/video-quality/estimate`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ projectId, durationSeconds: 4 }),
      });
      assert.equal(est.status, 200);
      const estJson = await est.json();
      assert.equal(estJson.rows[0].total_credits, 12);

      const approve = await fetch(`${srv.baseUrl}/v2/production/video-quality/approve`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ projectId, resolution: '480p', durationSeconds: 4 }),
      });
      assert.equal(approve.status, 200);
      const approveJson = await approve.json();
      assert.ok(approveJson.approval_token);

      // Mismatched resolution or exceeded duration fails closed at One Human Gate
      const wrongRes = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/production/dispatch`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          kind: 'clip',
          resolution: '720p',
          durationSeconds: 4,
          approval_token: approveJson.approval_token,
        }),
      });
      assert.equal(wrongRes.status, 412);
      assert.equal((await wrongRes.json()).error.code, 'video_quality_gate_required');

      // Dispatch now succeeds with valid approval_token
      const dispatchOk = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/production/dispatch`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          kind: 'clip',
          resolution: '480p',
          durationSeconds: 4,
          approval_token: approveJson.approval_token,
          estimatedUsd: 0.6,
        }),
      });
      assert.equal(dispatchOk.status, 200);
      assert.equal((await dispatchOk.json()).dispatched, true);

      // Product routes expose no spend ledger.
      const spendOver = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/spend/record`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ provider: 'higgsfield', model: 'seedance_2_5', usd: 20.01 }),
      });
      assert.equal(spendOver.status, 404);

      // Comic balloon patch & Delivery scorecard & Overview
      const balloon = await fetch(`${srv.baseUrl}/v2/media/comic-balloon-patch`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          contract: 'media.comic_balloon_patch/1',
          patch_id: 'patch_1',
          projectId,
          outputWorkspaceId: 'ws_1',
          page_shot_id: 'page_1',
          balloon_bbox: { x: 10, y: 10, width: 100, height: 50 },
          infill_mode: 'clean_infill',
          normalized_text: 'Stay back!',
          font_spec: { family: 'Inter', size_px: 16, color: '#111111' },
          contrast_ok: true,
        }),
      });
      assert.equal(balloon.status, 200);

      const overview = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/overview`, { headers });
      assert.equal(overview.status, 200);
      const ovJson = await overview.json();
      assert.equal(Object.hasOwn(ovJson, 'usdCap'), false);
      assert.ok(ovJson.queue.completed.length >= 2);

      const delivery = await fetch(`${srv.baseUrl}/v2/projects/${projectId}/delivery`, { headers });
      assert.equal(delivery.status, 200);
      const delJson = await delivery.json();
      assert.equal(delJson.contract, 'media.delivery_scorecard/1');
      assert.equal(delJson.scorecard.measured_review_status, 'not_run');

      // Revoke BYO connection via DELETE /v2/connections/:provider
      const delConn = await fetch(`${srv.baseUrl}/v2/connections/higgsfield_api_key`, {
        method: 'DELETE',
        headers,
      });
      assert.equal(delConn.status, 200);
      const delConnJson = await delConn.json();
      assert.equal(delConnJson.removed, true);
      assert.equal(delConnJson.connected, false);
      assert.equal(delConnJson.keyHintLast4, null);
    } finally {
      await srv.close();
    }
  });
});
