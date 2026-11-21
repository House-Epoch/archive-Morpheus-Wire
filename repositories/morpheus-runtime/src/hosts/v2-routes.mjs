import crypto from 'node:crypto';
import {
  buildGuidedHarnessQueue,
  estimateVideoQualityTable,
} from '../concierge/index.mjs';

function makeCmd(projectId, operation, payload = {}, requestId = null) {
  const { projectId: bodyProject, requestId: bodyRequest, expectedRevision, readSet, limits, ...storyPayload } = payload;
  const isStory = operation.startsWith('story.');
  const {projectId: ignoredMediaProject,requestId: ignoredMediaRequest,...mediaPayload}=payload;
  return {
    contract: 'runtime.command/1',
    contractVersion: '1.0.0',
    requestId: requestId ?? `req_http_${crypto.randomUUID()}`,
    projectId,
    operation,
    payload: isStory ? storyPayload : operation.startsWith('media.') ? mediaPayload : payload,
    ...(isStory && expectedRevision !== undefined ? { expectedRevision } : {}),
    ...(isStory && readSet !== undefined ? { readSet } : {}),
    ...(isStory && limits !== undefined ? { limits } : {}),
  };
}

function resolveProjectId(urlProjectId, body, url, authContext) {
  if (urlProjectId) return urlProjectId;
  if (typeof body?.projectId === 'string' && body.projectId.trim()) return body.projectId.trim();
  const q = url.searchParams.get('projectId');
  if (q && q.trim()) return q.trim();
  return authContext.projectId ?? 'proj_default';
}

async function projectScopeDenied(authContext, projectId) {
  if (authContext.projectId) return authContext.projectId !== projectId;
  return !await authContext.authorizeProject?.(projectId);
}

function sendDispatchOutcome(sendJson, res, result, spanContext, outcomeToStatus) {
  if (result.outcome === 'blocked' || result.outcome === 'conflict' || result.outcome === 'failed') {
    const status = outcomeToStatus(result.outcome, result.error?.code);
    const body = {
      outcome: result.outcome,
      error: result.error,
      ...(result.data && typeof result.data === 'object' ? result.data : {}),
      result,
    };
    sendJson(res, status, body, spanContext);
    return true;
  }

  const dataObj = result.data && typeof result.data === 'object' && !Array.isArray(result.data)
    ? result.data
    : { value: result.data };
  const status = result.data?.status === 'pending' ? 202 : 200;
  sendJson(res, status, { outcome: result.outcome, ...dataObj, result }, spanContext);
  return true;
}

const POST_V2_TOP_ROUTES = Object.freeze({
  '/v2/story/intake': 'concierge.intakeScript',
  '/v2/story/comprehend': 'story.comprehend',
  '/v2/story/read-comprehension': 'story.readComprehension',
  '/v2/story/adopt-comprehension': 'story.adoptComprehension',
  '/v2/story/patch-card': 'story.patchCard',
  '/v2/story/patch-time-point': 'story.patchTimePoint',
  '/v2/spatial/build-previs': 'spatial.buildPrevis',
  '/v2/spatial/build': 'spatial.buildPrevis',
  '/v2/spatial/patch-scene': 'spatial.patchScene',
  '/v2/spatial/patch': 'spatial.patchScene',
  '/v2/spatial/check-scene': 'spatial.checkScene',
  '/v2/spatial/check': 'spatial.checkScene',
  '/v2/spatial/render-capture': 'spatial.renderCapture',
  '/v2/spatial/render': 'spatial.renderCapture',
  '/v2/references/prepare': 'references.prepare',
  '/v2/references/style-collage': 'references.prepare',
  '/v2/references/restamp': 'references.restamp',
  '/v2/references/exif-restamp': 'references.restamp',
  '/v2/references/validate-orthogonality': 'references.validateOrthogonality',
  '/v2/references/validate-cards': 'references.validateOrthogonality',
  '/v2/references/apply-patch': 'references.applyPatch',
  '/v2/production/video-quality/estimate': 'concierge.videoQualityEstimate',
  '/v2/production/video-quality/approve': 'concierge.videoQualityApprove',
  '/v2/production/compile-shot': 'media.compileShot',
  '/v2/production/dispatch': 'media.submitPrepared',
  '/v2/production/generate': 'media.submitPrepared',
  '/v2/story/audio-first':'media.generateAudioFirst',
  '/v2/story/supplied-audio':'media.attachSuppliedAudio',
  '/v2/production/read-job': 'media.readJob',
  '/v2/production/reconcile-job': 'media.reconcileJob',
  '/v2/media/comic-balloon-patch': 'media.comicBalloonPatch',
  '/v2/media/comic-flipbook': 'media.comicFlipbook',
  '/v2/production/flipbook': 'media.comicFlipbook',
});

const POST_V2_PROJECT_SUBROUTES = Object.freeze({
  'harness/queue': 'concierge.guidedQueue',
  'harness/submit': 'concierge.harnessSubmit',
  'cards/starter': 'concierge.synthesizeCards',
  'cards/synthesize': 'concierge.synthesizeCards',
  'story/intake': 'concierge.intakeScript',
  'story/comprehend': 'story.comprehend',
  'story/read-comprehension': 'story.readComprehension',
  'story/adopt-comprehension': 'story.adoptComprehension',
  'story/patch-card': 'story.patchCard',
  'story/patch-time-point': 'story.patchTimePoint',
  'spatial/build-previs': 'spatial.buildPrevis',
  'spatial/build': 'spatial.buildPrevis',
  'spatial/patch-scene': 'spatial.patchScene',
  'spatial/patch': 'spatial.patchScene',
  'spatial/check-scene': 'spatial.checkScene',
  'spatial/check': 'spatial.checkScene',
  'spatial/render-capture': 'spatial.renderCapture',
  'spatial/render': 'spatial.renderCapture',
  'references/prepare': 'references.prepare',
  'references/style-collage': 'references.prepare',
  'references/restamp': 'references.restamp',
  'references/exif-restamp': 'references.restamp',
  'references/validate-orthogonality': 'references.validateOrthogonality',
  'references/validate-cards': 'references.validateOrthogonality',
  'references/apply-patch': 'references.applyPatch',
  'production/video-quality/estimate': 'concierge.videoQualityEstimate',
  'production/video-quality/approve': 'concierge.videoQualityApprove',
  'production/compile-shot': 'media.compileShot',
  'production/dispatch': 'media.submitPrepared',
  'production/generate': 'media.submitPrepared',
  'story/audio-first':'media.generateAudioFirst',
  'story/supplied-audio':'media.attachSuppliedAudio',
  'production/read-job': 'media.readJob',
  'production/reconcile-job': 'media.reconcileJob',
  'media/comic-balloon-patch': 'media.comicBalloonPatch',
  'media/comic-flipbook': 'media.comicFlipbook',
  'production/flipbook': 'media.comicFlipbook',
  'delivery/scorecard': 'delivery.scorecard',
});

/**
 * Handles all `/v2/*` REST routes for the Morpheus Runtime HTTP control plane,
 * delegating every command through the single runtime dispatcher.
 */
export async function handleV2HttpRoute({
  req,
  res,
  method,
  pathname,
  url,
  authContext,
  dispatcher,
  v2Ports = {},
  readJsonBody,
  sendJson,
  outcomeToStatus,
  spanContext,
}) {
  if (!pathname.startsWith('/v2/')) return false;

  const v2Ctx = dispatcher?.v2Context ?? {};
  const projectStore = v2Ctx.projectStore ?? null;
  const activePorts = { ...(v2Ctx.v2Ports ?? {}), ...v2Ports };
  const scopedAuthContext = { ...authContext, v2Ports: activePorts };

  // 1. BYO Connections (`/v2/connections`)
  if (pathname === '/v2/connections' && method === 'GET') {
    const projectId = resolveProjectId(null, null, url, authContext);
    const listRes = await dispatcher.dispatch(makeCmd(projectId, 'connections.list', {}), scopedAuthContext);
    if (listRes.outcome !== 'applied') {
      return sendDispatchOutcome(sendJson, res, listRes, spanContext, outcomeToStatus);
    }
    sendJson(
      res,
      200,
      {
        outcome: 'applied',
        connections: listRes.data?.connections ?? [],
        result: listRes,
      },
      spanContext,
    );
    return true;
  }

  if (pathname === '/v2/connections' && (method === 'PUT' || method === 'POST')) {
    const body = await readJsonBody(req);
    const projectId = resolveProjectId(null, body, url, authContext);
    const payload = {
      provider: body.provider,
      authMode: body.authMode ?? body.auth_mode ?? null,
      plaintextSecret: body.plaintextSecret ?? body.plaintext_secret ?? null,
      cliCommandRef: body.cliCommandRef ?? body.cli_command_ref ?? null,
      ...(body.keyVersion !== undefined ? { keyVersion: body.keyVersion } : {}),
    };
    const setRes = await dispatcher.dispatch(
      makeCmd(projectId, 'connections.set', payload, body.requestId ?? null),
      scopedAuthContext,
    );
    if (setRes.outcome !== 'applied' && setRes.outcome !== 'unchanged') {
      return sendDispatchOutcome(sendJson, res, setRes, spanContext, outcomeToStatus);
    }
    const listRes = await dispatcher.dispatch(makeCmd(projectId, 'connections.list', {}), scopedAuthContext);
    sendJson(
      res,
      200,
      {
        outcome: setRes.outcome,
        connection: setRes.data,
        connections: listRes.data?.connections ?? [setRes.data],
        result: setRes,
      },
      spanContext,
    );
    return true;
  }

  const verifyConnMatch = /^\/v2\/connections\/([^/]+)\/verify$/.exec(pathname);
  if (verifyConnMatch && method === 'POST') {
    const body = await readJsonBody(req);
    const provider = decodeURIComponent(verifyConnMatch[1]);
    const projectId = resolveProjectId(null, body, url, authContext);
    const result = await dispatcher.dispatch(
      makeCmd(projectId, 'connections.verify', { provider }, body.requestId ?? null),
      scopedAuthContext,
    );
    return sendDispatchOutcome(sendJson, res, result, spanContext, outcomeToStatus);
  }

  const delConnMatch = /^\/v2\/connections\/([^/]+)$/.exec(pathname);
  if (delConnMatch && method === 'DELETE') {
    const provider = decodeURIComponent(delConnMatch[1]);
    const projectId = resolveProjectId(null, null, url, authContext);
    const result = await dispatcher.dispatch(
      makeCmd(projectId, 'connections.remove', { provider }),
      scopedAuthContext,
    );
    return sendDispatchOutcome(sendJson, res, result, spanContext, outcomeToStatus);
  }

  // 2. Top-level POST `/v2/...` shortcuts (including StudioRoom's `/v2/story/patch-time-point` & `/v2/media/comic-balloon-patch`)
  if (method === 'POST' && POST_V2_TOP_ROUTES[pathname]) {
    const body = await readJsonBody(req);
    const projectId = resolveProjectId(null, body, url, authContext);
    if (await projectScopeDenied(authContext, projectId)) {
      sendJson(res, 403, { error: { code: 'cross_project_denied', message: 'Token project scope mismatch' } }, spanContext);
      return true;
    }
    const operation = POST_V2_TOP_ROUTES[pathname];
    const result = await dispatcher.dispatch(
      makeCmd(projectId, operation, body, body.requestId ?? null),
      scopedAuthContext,
    );
    return sendDispatchOutcome(sendJson, res, result, spanContext, outcomeToStatus);
  }

  // 3. Project-scoped `/v2/projects/:projectId/...` routes
  const projMatch = /^\/v2\/projects\/([^/]+)\/(.+)$/.exec(pathname);
  if (!projMatch) return false;

  const projectId = decodeURIComponent(projMatch[1]);
  const subPath = projMatch[2];

  if (await projectScopeDenied(authContext, projectId)) {
    sendJson(res, 403, { error: { code: 'cross_project_denied', message: 'Token project scope mismatch' } }, spanContext);
    return true;
  }

  if (method === 'GET' && subPath === 'overview') {
    const state = projectStore ? projectStore.getProject(projectId) : { projectId };
    const queue = buildGuidedHarnessQueue(state);
    const connRes = await dispatcher.dispatch(makeCmd(projectId, 'connections.list', {}), scopedAuthContext);
    sendJson(
      res,
      200,
      {
        contract: 'runtime.project_overview/1',
        outcome: 'applied',
        projectId,
        queue,
        videoQualityGate: state.videoQualityGate ?? null,
        connections: connRes.data?.connections ?? [],
        stateSummary: {
          medium: state.medium ?? 'film_cut',
          sourceCount: state.sources?.length ?? 0,
          comprehended: Boolean(state.comprehended),
          timePointCount: state.timePoints?.length ?? 0,
          cardCount: state.cards?.length ?? 0,
          sceneCount: state.scenes?.length ?? 0,
          hasSpatialCheck: Boolean(state.spatial?.checkReport),
          hasLocationGrid: Boolean(state.spatial?.locationGrid),
          outputCount: state.production?.outputs?.length ?? 0,
          deliveryCount: state.deliveries?.length ?? 0,
        },
      },
      spanContext,
    );
    return true;
  }

  if (method === 'GET' && subPath === 'story') {
    if (typeof activePorts.story?.getState === 'function') {
      const storyState = await activePorts.story.getState({ projectId, ownerAuthId: authContext.ownerAuthId, context: { ownerAuthId: authContext.ownerAuthId, principalId: authContext.principalId ?? authContext.ownerAuthId, projectId } });
      sendJson(res, 200, { outcome: 'applied', projectId, ...storyState }, spanContext);
      return true;
    }
    const state = projectStore ? projectStore.getProject(projectId) : { projectId };
    sendJson(
      res,
      200,
      {
        outcome: 'applied',
        projectId,
        comprehended: Boolean(state.comprehended),
        sources: state.sources ?? [],
        lexicon: state.lexicon ?? [],
        timePoints: state.timePoints ?? [],
        scenes: state.scenes ?? [],
        cards: state.cards ?? [],
        progressions: state.progressions ?? [],
      },
      spanContext,
    );
    return true;
  }

  if (method === 'GET' && subPath === 'spatial/state') {
    if (typeof activePorts.spatial?.getState === 'function') {
      const spatialState = await activePorts.spatial.getState({ projectId, context: { ownerAuthId: authContext.ownerAuthId, principalId: authContext.principalId ?? authContext.ownerAuthId, projectId } });
      sendJson(res, 200, { outcome: 'applied', projectId, ...spatialState }, spanContext);
      return true;
    }
    const state = projectStore ? projectStore.getProject(projectId) : { projectId };
    sendJson(res, 200, { outcome: 'applied', projectId, ...(state.spatial ?? {}) }, spanContext);
    return true;
  }

  const spatialMediaMatch = /^spatial\/media\/([^/]+)$/.exec(subPath);
  if (method === 'GET' && spatialMediaMatch) {
    const assetId = decodeURIComponent(spatialMediaMatch[1]);
    let media = null;
    if (typeof activePorts.spatial?.getMedia === 'function') {
      media = await activePorts.spatial.getMedia({ projectId, assetId, context: { ownerAuthId: authContext.ownerAuthId, principalId: authContext.principalId ?? authContext.ownerAuthId, projectId } });
    } else if (projectStore) {
      media = projectStore.getProject(projectId)?.spatial?.mediaAssets?.[assetId] ?? null;
    }
    if (!media) {
      sendJson(res, 404, { error: { code: 'spatial_media_not_found', message: `Spatial media "${assetId}" not found` } }, spanContext);
      return true;
    }
    if (Buffer.isBuffer(media.buffer) && media.mimeType) {
      res.writeHead(200, { 'content-type': media.mimeType });
      res.end(media.buffer);
      return true;
    }
    sendJson(res, 200, { outcome: 'applied', projectId, assetId, ...media }, spanContext);
    return true;
  }

  if (method === 'GET' && subPath === 'references') {
    const state = projectStore ? projectStore.getProject(projectId) : { projectId };
    sendJson(
      res,
      200,
      {
        outcome: 'applied',
        projectId,
        styleSheet: state.styleSheet ?? null,
        references: state.references ?? [],
        cards: state.cards ?? [],
        conflictAlerts: state.conflictAlerts ?? [],
      },
      spanContext,
    );
    return true;
  }

  if (method === 'GET' && subPath === 'production') {
    const state = projectStore ? projectStore.getProject(projectId) : { projectId };
    const shotDurations = (state.timePoints ?? []).map((t) => Number(t.duration_seconds || 4));
    const videoQualityTable = estimateVideoQualityTable({
      projectId,
      shotDurations,
    });
    sendJson(
      res,
      200,
      {
        outcome: 'applied',
        projectId,
        videoQualityGate: state.videoQualityGate ?? null,
        videoQualityTable,
        compiledShots: state.production?.compiledShots ?? [],
        outputs: state.production?.outputs ?? [],
        balloonPatches: state.production?.balloonPatches ?? [],
        flipbook: state.production?.flipbook ?? null,
      },
      spanContext,
    );
    return true;
  }

  if (method === 'GET' && subPath === 'delivery') {
    const result = await dispatcher.dispatch(makeCmd(projectId, 'delivery.scorecard', {}), scopedAuthContext);
    return sendDispatchOutcome(sendJson, res, result, spanContext, outcomeToStatus);
  }

  if (method === 'POST' && subPath === 'production/video-gate') {
    const body = await readJsonBody(req);
    const op = body.resolution && body.approve !== false
      ? 'concierge.videoQualityApprove'
      : 'concierge.videoQualityEstimate';
    const result = await dispatcher.dispatch(
      makeCmd(projectId, op, body, body.requestId ?? null),
      scopedAuthContext,
    );
    return sendDispatchOutcome(sendJson, res, result, spanContext, outcomeToStatus);
  }

  if (method === 'POST' && POST_V2_PROJECT_SUBROUTES[subPath]) {
    const body = await readJsonBody(req);
    const op = POST_V2_PROJECT_SUBROUTES[subPath];
    const result = await dispatcher.dispatch(
      makeCmd(projectId, op, body, body.requestId ?? null),
      scopedAuthContext,
    );
    return sendDispatchOutcome(sendJson, res, result, spanContext, outcomeToStatus);
  }

  return false;
}
