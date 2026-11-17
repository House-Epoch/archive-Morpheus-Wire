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
export function createV2Router({ v2Store, personFor, canonicalProjectId }) {
  const router = express.Router();
  router.use(express.json({ limit: '30mb' }));

  const wrap = (handler) => async (req, res) => {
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

  const resolveProject = async (person, rawId) => {
    const id = String(rawId || '').trim();
    if (!id) throw Object.assign(new Error('project_required'), { status: 400 });
    return canonicalProjectId ? await canonicalProjectId(person, id).catch(() => id) : id;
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
    const projectId = await resolveProject(person, req.params.id);
    const ov = await v2Store.buildOverviewPayload(projectId, person.id);
    if (!ov) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload(ov));
  }));

  router.get('/projects/:id/spend', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    const ov = await v2Store.buildOverviewPayload(projectId);
    if (!ov) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload(ov.spend));
  }));

  router.post('/projects/:id/spend/record', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    const spend = await v2Store.recordSpend(projectId, req.body || {});
    res.json(sanitizeResponsePayload({ spend }));
  }));

  for (const suffix of ['/projects/:id/cards/starter', '/projects/:id/cards/synthesize']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(person, req.params.id);
      const out = await v2Store.synthesizeStarterCards(projectId);
      res.json(sanitizeResponsePayload(out));
    }));
  }

  // ---------------- Story Intake, Two-Step Comprehension, Time-Points ----------------
  router.post('/projects/:id/story/intake', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.intakeStory(projectId, req.body || {})));
  }));

  router.post('/story/intake', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.intakeStory(projectId, req.body || {})));
  }));

  router.post('/projects/:id/story/comprehend', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.comprehendStory(projectId, req.body || {}, person.id)));
  }));

  router.post('/story/comprehend', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.comprehendStory(projectId, req.body || {}, person.id)));
  }));

  router.post('/story/patch-time-point', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.patchTimePoint(projectId, req.body || {})));
  }));

  router.post('/projects/:id/story/audio-first', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.generateAudioFirst(projectId, req.body || {}, person.id)));
  }));

  for (const suffix of ['/projects/:id/story/supplied-audio', '/story/supplied-audio']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(person, req.params.id ?? req.body?.projectId);
      res.json(sanitizeResponsePayload(await v2Store.uploadSuppliedAudio(projectId, req.body || {})));
    }));
  }

  // ---------------- SpatialLang 3D Previs ----------------
  router.get('/projects/:id/spatial/state', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    const ov = await v2Store.buildOverviewPayload(projectId);
    if (!ov) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload(ov.spatial));
  }));

  router.post('/projects/:id/spatial/build', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.buildSpatialPrevis(projectId)));
  }));

  router.post('/spatial/build-previs', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.buildSpatialPrevis(projectId)));
  }));

  router.post('/projects/:id/spatial/patch', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.patchSpatialScene(projectId, req.body || {})));
  }));

  router.post('/spatial/patch-scene', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.patchSpatialScene(projectId, req.body || {})));
  }));

  router.post('/projects/:id/spatial/check', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.checkSpatialScene(projectId, req.body || {})));
  }));

  router.post('/spatial/check-scene', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.checkSpatialScene(projectId, req.body || {})));
  }));

  router.post('/projects/:id/spatial/render', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.renderSpatialCaptures(projectId)));
  }));

  router.post('/spatial/render-capture', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.renderSpatialCaptures(projectId)));
  }));

  // ---------------- References & Orthogonal Cards ----------------
  router.get('/projects/:id/references', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    const ov = await v2Store.buildOverviewPayload(projectId);
    if (!ov) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload({ references: ov.references, cards: ov.cards }));
  }));

  router.post('/projects/:id/references/style-collage', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.buildStyleCollage(projectId)));
  }));

  router.post('/projects/:id/references/exif-restamp', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.exifRestampReference(projectId, req.body || {})));
  }));

  router.post('/references/restamp', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.exifRestampReference(projectId, req.body || {})));
  }));

  router.post('/projects/:id/references/validate-cards', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.validateCards(projectId, req.body?.cards ?? null)));
  }));

  router.post('/references/validate-orthogonality', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.validateCards(projectId, req.body?.cards ?? null)));
  }));

  router.post('/projects/:id/references/apply-patch', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    res.json(sanitizeResponsePayload(await v2Store.applyCardPatch(projectId, req.body || {})));
  }));

  router.post('/references/apply-patch', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.body?.projectId);
    res.json(sanitizeResponsePayload(await v2Store.applyCardPatch(projectId, req.body || {})));
  }));

  // ---------------- Production: Video Quality Gate, 7-Part Compile, Generate, Comic, Flipbook ----------------
  router.get('/projects/:id/production', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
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
      const projectId = await resolveProject(person, req.params.id ?? req.body?.projectId);
      res.json(sanitizeResponsePayload(await v2Store.approveVideoGate(projectId, req.body || {})));
    }));
  }

  for (const suffix of ['/projects/:id/production/compile-shot', '/production/compile-shot']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(person, req.params.id ?? req.body?.projectId);
      res.json(sanitizeResponsePayload(await v2Store.compileShotPacket(projectId, req.body || {})));
    }));
  }

  for (const suffix of ['/projects/:id/production/generate', '/production/dispatch']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(person, req.params.id ?? req.body?.projectId);
      const out = await v2Store.dispatchGeneration(projectId, req.body || {}, person.id);
      const statusCode = out?.status === 'in_progress' || out?.generation?.status === 'in_progress' ? 202 : 200;
      res.status(statusCode).json(sanitizeResponsePayload(out));
    }));
  }

  for (const suffix of ['/projects/:id/production/poll', '/production/poll']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(person, req.params.id ?? req.body?.projectId);
      const out = await v2Store.pollGenerationJob(projectId, req.body || {}, person.id);
      const statusCode = out?.status === 'in_progress' || out?.generation?.status === 'in_progress' ? 202 : 200;
      res.status(statusCode).json(sanitizeResponsePayload(out));
    }));
  }

  router.post('/media/comic-balloon-patch', wrap(async (req, res) => {
    await personFor(req);
    res.json(sanitizeResponsePayload(await v2Store.applyComicBalloonPatch(req.body || {})));
  }));

  for (const suffix of ['/projects/:id/production/flipbook', '/media/comic-flipbook']) {
    router.post(suffix, wrap(async (req, res) => {
      const person = await personFor(req);
      const projectId = await resolveProject(person, req.params.id ?? req.body?.projectId);
      res.json(sanitizeResponsePayload(await v2Store.buildVoicedFlipbook(projectId, req.body || {})));
    }));
  }

  // ---------------- Delivery Scorecard ----------------
  router.get('/projects/:id/delivery', wrap(async (req, res) => {
    const person = await personFor(req);
    const projectId = await resolveProject(person, req.params.id);
    const deliv = await v2Store.buildDeliveryScorecard(projectId);
    if (!deliv) return res.status(404).json({ error: 'not_found' });
    res.json(sanitizeResponsePayload(deliv));
  }));

  // ---------------- Project Asset Binary Serving (PNG / MP4 / WAV) ----------------
  router.get('/projects/:id/assets/:assetId', wrap(async (req, res) => {
    // Allow img/video tags (browser doesn't attach Bearer header on <img src>/<video src>) in cold local loopback mode,
    // or verify auth if authorization header is provided.
    if (req.get('authorization')) {
      await personFor(req);
    }
    const asset = await v2Store.readAsset(req.params.id, req.params.assetId);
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
