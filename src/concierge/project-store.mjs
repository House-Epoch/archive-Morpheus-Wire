import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

function createEmptyProjectState(projectId) {
  return {
    projectId,
    medium: 'film_cut',
    comprehended: false,
    sources: [],
    lexicon: [],
    timePoints: [],
    scenes: [],
    shots: [],
    progressions: [],
    cards: [],
    inverse_links: {},
    references: [],
    styleSheet: null,
    conflictAlerts: [],
    spatial: {
      worldBundle: null,
      checkReport: null,
      locationGrid: null,
      blockingStills: [],
      previsMp4s: [],
      mediaAssets: {},
    },
    videoQualityGate: null,
    production: {
      compiledShots: [],
      outputs: [],
      balloonPatches: [],
      flipbook: null,
    },
    deliveries: [],
    pendingSubmissions: [],
    updatedAt: new Date().toISOString(),
  };
}

/**
 * Creates a lightweight, project-scoped v2 concierge state store (in-memory with optional
 * atomic JSON file persistence). Host applications may inject a Postgres-backed `storePort`
 * implementing `getProject(projectId)` and `saveProject(projectId, state)`.
 */
export function createV2ProjectStore({ persistDir = null } = {}) {
  const map = new Map();
  const resolvedDir = persistDir ? path.resolve(persistDir) : null;

  function filePathFor(projectId) {
    if (!resolvedDir) return null;
    const safe = String(projectId).replace(/[^a-zA-Z0-9._-]/g, '_');
    return path.join(resolvedDir, `${safe}.json`);
  }

  function getProject(projectId) {
    const id = String(projectId || 'proj_default');
    if (map.has(id)) return map.get(id);

    const fp = filePathFor(id);
    if (fp && fs.existsSync(fp)) {
      try {
        const parsed = JSON.parse(fs.readFileSync(fp, 'utf8'));
        map.set(id, parsed);
        return parsed;
      } catch {
        // Fall through to fresh state
      }
    }

    const fresh = createEmptyProjectState(id);
    map.set(id, fresh);
    return fresh;
  }

  function saveProject(projectId, nextState) {
    const id = String(projectId || 'proj_default');
    const updated = {
      ...nextState,
      projectId: id,
      updatedAt: new Date().toISOString(),
    };
    map.set(id, updated);

    const fp = filePathFor(id);
    if (fp) {
      fs.mkdirSync(path.dirname(fp), { recursive: true });
      const tmp = `${fp}.tmp-${process.pid}-${crypto.randomUUID().slice(0, 6)}`;
      fs.writeFileSync(tmp, JSON.stringify(updated, null, 2), 'utf8');
      fs.renameSync(tmp, fp);
    }
    return updated;
  }

  return {
    getProject,
    saveProject,
  };
}

/**
 * Evaluates hard 3D SpatialLang previs grounding before storyboard/video packet compilation or dispatch.
 */
export function checkSpatialPrevisGrounding(projectState = {}) {
  const spatial = projectState?.spatial ?? {};
  const checkReport = spatial.checkReport ?? projectState?.checkReport ?? null;
  const locationGrid = spatial.locationGrid ?? projectState?.locationGrid ?? null;
  const completedStages = Array.isArray(checkReport?.completedStages) ? checkReport.completedStages : [];
  const hasStages = ['static', 'sampled_state', 'rendered'].every((s) => completedStages.includes(s));
  const anyFailed = Array.isArray(checkReport?.checks) && checkReport.checks.some((c) => c.result === 'failed');

  if (!checkReport || !hasStages || anyFailed || !locationGrid) {
    return {
      ok: false,
      code: 'missing_spatial_previs_grounding',
      message: 'Hard 3D gate: storyboard and video generation require a passing 3-stage SpatialLang CheckReport (static, sampled_state, rendered) and actor-free 3D Location Grid.',
      remediation: {
        action: 'Run SpatialLang 3D Previs build and 3-stage check before compiling or dispatching video/storyboard shots.',
        route: `/v2/projects/${encodeURIComponent(projectState?.projectId ?? 'proj_default')}/spatial/build`,
      },
    };
  }

  return { ok: true };
}

/**
 * Builds the Delivery Scorecard (Quality / Accuracy / Completion) + redacted spend summary.
 */
export function buildDeliveryScorecard(projectState = {}, spendSummary = null) {
  const projectId = projectState?.projectId ?? 'proj_default';
  const deliveries = Array.isArray(projectState?.deliveries) ? projectState.deliveries : [];
  const outputs = Array.isArray(projectState?.production?.outputs) ? projectState.production.outputs : [];
  const checkReport = projectState?.spatial?.checkReport ?? null;
  const alerts = Array.isArray(projectState?.conflictAlerts) ? projectState.conflictAlerts : [];
  const openAlerts = alerts.filter((a) => !a.resolved);

  const stagesDone = Array.isArray(checkReport?.completedStages) ? checkReport.completedStages.length : 0;
  const approvedOutputs = outputs.filter((o) => o.status === 'approved').length;
  const totalOutputs = outputs.length;
  const dialogueGaps = deliveries.reduce((acc, d) => acc + Number(d.dialogueGapCount ?? 0), 0);

  const qualityScore = Math.max(0, Math.min(100, Math.round(
    (stagesDone >= 3 ? 50 : stagesDone * 15) +
    (openAlerts.length === 0 ? 30 : Math.max(0, 30 - openAlerts.length * 10)) +
    (dialogueGaps === 0 ? 20 : 5),
  )));
  const accuracyScore = Math.max(0, Math.min(100, Math.round(
    (projectState?.comprehended ? 40 : 10) +
    (stagesDone >= 3 ? 40 : stagesDone * 10) +
    (openAlerts.length === 0 ? 20 : 0),
  )));
  const completionPct = totalOutputs > 0
    ? Math.round((approvedOutputs / totalOutputs) * 100)
    : deliveries.length > 0
      ? 100
      : 0;

  return {
    contract: 'media.delivery_scorecard/1',
    projectId,
    status: deliveries.some((d) => d.status === 'delivered_with_gaps') || dialogueGaps > 0
      ? 'delivered_with_gaps'
      : deliveries.length > 0 || approvedOutputs > 0
        ? 'complete'
        : 'in_progress',
    scorecard: {
      quality: qualityScore,
      accuracy: accuracyScore,
      completion: completionPct,
      spatial_stages_completed: stagesDone,
      open_conflict_alerts: openAlerts.length,
      dialogue_gaps: dialogueGaps,
      approved_outputs: approvedOutputs,
      total_outputs: totalOutputs,
    },
    deliverables: deliveries,
    spend_receipt: spendSummary
      ? {
          usd_cap: spendSummary.usd_cap,
          spent_usd: spendSummary.spent_usd,
          remaining_usd: spendSummary.remaining_usd,
          by_provider: spendSummary.by_provider,
          entry_count: spendSummary.entry_count,
        }
      : null,
  };
}
