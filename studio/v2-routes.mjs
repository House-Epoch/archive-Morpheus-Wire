import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import express from 'express';
import { buildVideoQualityTable } from './v2-store.mjs';
import { loadSiblingAdapters } from './v2-adapters.mjs';

function sanitizeResponsePayload(obj) {
  if (obj === null || obj === undefined) return obj;
  if (Array.isArray(obj)) return obj.map(sanitizeResponsePayload);
  if (typeof obj === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(obj)) {
      if (
        k === 'plaintext_secret' ||
        k === 'plaintextSecret' ||
        k === 'api_key' ||
        k === 'apiKey' ||
        k === 'secret' ||
        k === 'ciphertext_b64' ||
        k === 'iv_b64' ||
        k === 'auth_tag_b64' ||
        k === 'wallet' ||
        k === 'wallet_balance'
      ) {
        continue;
      }
      out[k] = sanitizeResponsePayload(v);
    }
    return out;
  }
  return obj;
}

/**
 * Creates the Morpheus v2 Express Router mounted at both `/v2` and `/studio-api/v2`.
 * Handles all 6-destination Studio endpoints, BYO connections, SpatialLang 3D Previs,
 * Orthogonal Cards, 7-Part Shot Compiler, One Human Gate Video Quality, Comic Patch,
 * Voiced Flipbook MP4, $20 Spend Ledger, and Delivery Scorecard.
 */
export function createV2Router({
  v2Store, personFor, canonicalProjectId, assetSigningKey = randomBytes(32), now = Date.now,
}) {
  const projectForRequest = new WeakMap();
  const principalForRequest = new WeakMap();
  const assetSegment = /^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$/;
  const signatureFor = (projectId, assetId, expiresAt, principalId) => createHmac('sha256', assetSigningKey)
    .update(JSON.stringify(['studio-asset-v3', projectId, assetId, expiresAt, principalId]))
    .digest('base64url');

  function signAssetUrls(value, prefix, projectId, expiresAt, principalId) {
    if (typeof value === 'string' && value.startsWith(prefix)) {
      const assetId = value.slice(prefix.length);
      if (assetSegment.test(assetId) && !assetId.includes('..')) {
        return value + '?expires=' + expiresAt + '&principal=' + encodeURIComponent(principalId) + '&signature=' + signatureFor(projectId, assetId, expiresAt, principalId);
      }
    }
    if (Array.isArray(value)) return value.map((item) => signAssetUrls(item, prefix, projectId, expiresAt, principalId));
    if (value && typeof value === 'object') {
      return Object.fromEntries(Object.entries(value).map(
        ([key, item]) => [key, signAssetUrls(item, prefix, projectId, expiresAt, principalId)],
      ));
    }
    return value;
  }

  function hasAssetGrant(req) {
    const { expires, signature, principal } = req.query;
    if (typeof principal !== 'string' || !principal || principal.length > 200
      || typeof expires !== 'string' || !/^\d{1,12}$/.test(expires)
      || typeof signature !== 'string' || !/^[a-zA-Z0-9_-]{43}$/.test(signature)) return false;
    const expiry = Number(expires);
    if (expiry <= Math.floor(now() / 1000)) return false;
    const expected = signatureFor(req.params.id, req.params.assetId, expiry, principal);
    return timingSafeEqual(Buffer.from(signature), Buffer.from(expected)) ? principal : null;
  }

  const router = express.Router();
  router.use(express.json({ limit: '30mb' }));

  const wrap = (handler) => async (req, res) => {
    const json = res.json.bind(res);
    res.json = (value) => {
      const projectId = projectForRequest.get(req);
      if (!projectId || res.statusCode >= 400) return json(value);
      const prefix = '/studio-api/v2/projects/' + encodeURIComponent(projectId) + '/assets/';
      res.set('Cache-Control', 'private, no-store');
      return json(signAssetUrls(value, prefix, projectId, Math.floor(now() / 1000) + 300, principalForRequest.get(req)));
    };
    try {
      await handler(req, res);
    } catch (err) {
      const status = Number(err?.status) || 500;
      const body = {
        error: err?.code || err?.message || 'v2_error',
        message: err?.message || 'Request failed',
        ...(err?.missing ? { missing: err.missing } : {}),
        ...(err?.remediation ? { remediation: err.remediation } : {}),
      };
      if (!res.headersSent) res.status(status).json(sanitizeResponsePayload(body));
    }
  };

  const resolveProject = async (req, person, rawId) => {
    const id = typeof rawId === 'string' ? rawId.trim() : '';
    if (!id) throw Object.assign(new Error('project_required'), { status: 400 });
    if (typeof canonicalProjectId !== 'function') {
      throw Object.assign(new Error('project_access_unavailable'), { status: 503 });
    }
    const projectId = await canonicalProjectId(person, id);
    if (typeof projectId !== 'string' || !assetSegment.test(projectId)) {
      throw Object.assign(new Error('project_not_found'), { status: 404 });
    }
    projectForRequest.set(req, projectId);
    principalForRequest.set(req, person.id);
    return projectId;
  };

  // Capabilities & sibling adapter health
  router.get('/capabilities', wrap(async (_req, res) => {
    const adapters = await loadSiblingAdapters();
    res.json({
      ok: true,
      contract: 'studio.v2_composition/1',
      adapters: {
        contracts: Boolean(adapters.contracts),
        runtime: Boolean(adapters.runtime),
        skills: Boolean(adapters.skills),
        media: Boolean(adapters.mediaV2),
        storyAtom: Boolean(adapters.storyComp),
        spatialLang: Boolean(adapters.spatialNode),
      },
    });
  }));

  // ---------------- BYO Connections Vault ----------------
  router.get('/connections', wrap(async (req, res) => {
    const person = await personFor(req);
    res.json(sanitizeResponsePayload(await v2Store.listConnections(person.id)));
  }));

  for (const method of ['put', 'post']) {
    router[method]('/connections', wrap(async (req, res) => {
      const person = await personFor(req);
      const out = await v2Store.setConnection(person.id, req.body || {});
      res.json(sanitizeResponsePayload(out));
    }));
  }

  router.delete('/connections/:provider', wrap(async (req, res) => {
    const person = await personFor(req);
    res.json(sanitizeResponsePayload(await v2Store.removeConnection(person.id, req.params.provider)));
  }));

  router.post('/connections/:provider/verify', wrap(async (req, res) => {
    const person = await personFor(req);
    res.json(sanitizeResponsePayload(await v2Store.verifyConnection(person.id, req.params.provider)));
  }));

  // ---------------- Overview / Guided Harness / Starter Cards / Spend ----------------
  router.get('/projects/:id/overview', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    const ov = await v2Store.buildOverviewPayload(projectId, person.id);
    if (!ov) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload(ov));
  }));

  for (const suffix of ['/projects/:id/cards/starter', '/projects/:id/cards/synthesize']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(req, person, req.params.id);
      const out = await v2Store.synthesizeStarterCards(projectId);
      res.json(sanitizeResponsePayload(out));
    }));
  }

  // ---------------- Story Intake, Two-Step Comprehension, Time-Points ----------------
  router.post('/projects/:id/story/intake', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.intakeStory(projectId, req.body || {}, person.id)));
  }));

  router.post('/story/intake', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.intakeStory(projectId, req.body || {}, person.id)));
  }));

  router.post('/projects/:id/story/comprehend', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.comprehendStory(projectId, req.body || {}, person.id)));
  }));

  router.post('/story/comprehend', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.comprehendStory(projectId, req.body || {}, person.id)));
  }));

  router.post('/story/patch-time-point', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.patchTimePoint(projectId, req.body || {}, person.id)));
  }));

  router.post('/projects/:id/story/presentation-plan', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.savePresentationPlan(projectId, req.body || {}, person.id)));
  }));

  router.post('/projects/:id/story/adopt', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.adoptStoryProposal(projectId, req.body || {}, person.id)));
  }));

  router.get('/voices/higgsfield', wrap(async (req, res) => {
    const person = await personFor(req);
    const cursor = typeof req.query.cursor === 'string' ? req.query.cursor : undefined;
    res.json(sanitizeResponsePayload(await v2Store.listHiggsfieldVoices(person.id, cursor)));
  }));

  router.post('/projects/:id/story/audio-first', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    const result = await v2Store.generateAudioFirst(projectId, req.body || {}, person.id);
    res.status(result.status === 'in_progress' ? 202 : 200).json(sanitizeResponsePayload(result));
  }));

  for (const suffix of ['/projects/:id/story/supplied-audio', '/story/supplied-audio']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(req, person, req.params.id ?? req.body?.projectId);
      res.json(sanitizeResponsePayload(await v2Store.uploadSuppliedAudio(projectId, req.body || {}, person.id)));
    }));
  }

  // ---------------- SpatialLang 3D Previs ----------------
  router.get('/projects/:id/spatial/state', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    const ov = await v2Store.buildOverviewPayload(projectId);
    if (!ov) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload(ov.spatial));
  }));

  router.post('/projects/:id/spatial/build', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.buildSpatialPrevis(projectId, req.body || {}, person.id)));
  }));

  router.post('/spatial/build-previs', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.buildSpatialPrevis(projectId, req.body || {}, person.id)));
  }));

  router.post('/projects/:id/spatial/patch', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.patchSpatialScene(projectId, req.body || {}, person.id)));
  }));

  router.post('/spatial/patch-scene', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.patchSpatialScene(projectId, req.body || {}, person.id)));
  }));

  router.post('/projects/:id/spatial/check', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.checkSpatialScene(projectId, req.body || {}, person.id)));
  }));

  router.post('/spatial/check-scene', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.checkSpatialScene(projectId, req.body || {}, person.id)));
  }));

  router.post('/projects/:id/spatial/render', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.renderSpatialCaptures(projectId, {}, person.id)));
  }));

  router.post('/spatial/render-capture', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.renderSpatialCaptures(projectId, {}, person.id)));
  }));

  // ---------------- References & Orthogonal Cards ----------------
  router.get('/projects/:id/references', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    const ov = await v2Store.buildOverviewPayload(projectId);
    if (!ov) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload({ references: ov.references, cards: ov.cards }));
  }));

  router.post('/projects/:id/references/style-collage', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.buildStyleCollage(projectId)));
  }));

  router.post('/projects/:id/references/exif-restamp', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.exifRestampReference(projectId, req.body || {})));
  }));

  router.post('/references/restamp', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.exifRestampReference(projectId, req.body || {})));
  }));

  router.post('/projects/:id/references/validate-cards', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.validateCards(projectId, req.body?.cards ?? null)));
  }));

  router.post('/references/validate-orthogonality', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.validateCards(projectId, req.body?.cards ?? null)));
  }));

  router.post('/projects/:id/references/apply-patch', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.applyCardPatch(projectId, req.body || {})));
  }));

  router.post('/references/apply-patch', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.applyCardPatch(projectId, req.body || {})));
  }));

  // ---------------- Production: Video Quality Gate, 7-Part Compile, Generate, Comic, Flipbook ----------------
  router.get('/projects/:id/production', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    const ov = await v2Store.buildOverviewPayload(projectId);
    if (!ov) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload(ov.production));
  }));

  router.post('/production/video-quality/estimate', wrap(async (req, res) => {
    await personFor(req);
    const duration = Number(req.body?.durationSeconds ?? req.body?.duration_seconds) || 5;
    const resolution = String(req.body?.resolution || '720p');
    res.json({ rows: buildVideoQualityTable(duration, resolution) });
  }));

  for (const suffix of ['/projects/:id/production/video-gate', '/production/video-quality/approve']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(req, person, req.params.id ?? req.body?.projectId);
      res.json(sanitizeResponsePayload(await v2Store.approveVideoGate(projectId, req.body || {})));
    }));
  }

  for (const suffix of ['/projects/:id/production/compile-shot', '/production/compile-shot']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(req, person, req.params.id ?? req.body?.projectId);
      res.json(sanitizeResponsePayload(await v2Store.compileShotPacket(projectId, req.body || {}, person.id)));
    }));
  }

  for (const suffix of ['/projects/:id/production/generate', '/production/dispatch']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(req, person, req.params.id ?? req.body?.projectId);
      const out = await v2Store.dispatchGeneration(projectId, req.body || {}, person.id);
      const statusCode = out?.status === 'in_progress' || out?.generation?.status === 'in_progress' ? 202 : 200;
      res.status(statusCode).json(sanitizeResponsePayload(out));
    }));
  }

  for (const suffix of ['/projects/:id/production/poll', '/production/poll']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(req, person, req.params.id ?? req.body?.projectId);
      const out = await v2Store.pollGenerationJob(projectId, req.body || {}, person.id);
      const statusCode = out?.status === 'in_progress' || out?.generation?.status === 'in_progress' ? 202 : 200;
      res.status(statusCode).json(sanitizeResponsePayload(out));
    }));
  }

  router.post('/media/comic-balloon-patch', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.applyComicBalloonPatch({ ...req.body, projectId })));
  }));

  for (const suffix of ['/projects/:id/production/flipbook', '/media/comic-flipbook']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(req, person, req.params.id ?? req.body?.projectId);
      res.json(sanitizeResponsePayload(await v2Store.buildVoicedFlipbook(projectId, req.body || {})));
    }));
  }

  // ---------------- Delivery Scorecard ----------------
  router.get('/projects/:id/delivery', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    const deliv = await v2Store.buildDeliveryScorecard(projectId);
    if (!deliv) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload(deliv));
  }));

  // ---------------- Project Asset Binary Serving (PNG / MP4 / WAV) ----------------
  // A fresh link for an existing asset (PLAN-022 IA: an expired media URL refreshes its capability through the asset ID, never
  // through a new generation). Signed-in access only; the asset must exist for this project.
  router.get('/projects/:id/assets/:assetId/url', wrap(async (req, res) => {
    if (!assetSegment.test(req.params.assetId) || req.params.assetId.includes('..')) {
      return res.status(404).json({ error: 'asset_not_found' });
    }
    const person = await personFor(req);
    const projectId = await resolveProject(req, person, req.params.id);
    const asset = await v2Store.readAsset(projectId, req.params.assetId, person.id);
    if (!asset) return res.status(404).json({ error: 'asset_not_found' });
    res.json({ assetId: req.params.assetId, url: '/studio-api/v2/projects/' + encodeURIComponent(projectId) + '/assets/' + req.params.assetId });
  }));

  router.get('/projects/:id/assets/:assetId', wrap(async (req, res) => {
    if (!assetSegment.test(req.params.assetId) || req.params.assetId.includes('..')) {
      return res.status(404).json({ error: 'asset_not_found' });
    }
    const grantPrincipal = hasAssetGrant(req);
    const person = grantPrincipal ? null : await personFor(req);
    const projectId = grantPrincipal ? req.params.id : await resolveProject(req, person, req.params.id);
    const asset = await v2Store.readAsset(projectId, req.params.assetId, grantPrincipal || person.id);
    if (!asset) return res.status(404).json({ error: 'asset_not_found' });
    res.set({
      'Content-Type': asset.contentType,
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
    });
    res.send(asset.bytes);
  }));

  return router;
}
