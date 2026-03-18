/**
 * Continuity Manager — Grok 4-1-Fast vision sweep
 *
 * Sends the current frame + up to 2 prior timeline frames to Grok vision.
 * Grok identifies continuity errors in the CURRENT frame relative to the priors.
 *
 * Issue types:
 *   - missing:       elements that should be present based on prior frames but are absent
 *   - extra:         elements that appear but shouldn't based on prior frames
 *   - alter:         elements present but visually different from prior frames
 *   - inconsistency: spatial, lighting, or temporal inconsistencies across frames
 */

import { db } from '../db/index.js';
import { beatShots, points, entities, pointEntityPresence, entityFields, entityImages } from '../db/schema.js';
import { eq, and, inArray, asc, lt, isNotNull, desc } from 'drizzle-orm';
import { chat } from '../api/grok.js';
import { loadImageAsDataUri } from './image-generator.js';
import type { ChatCompletionMessageParam, ChatCompletionContentPart } from 'openai/resources/chat/completions';

// ── Types ────────────────────────────────────────────────────────────────

export interface ContinuityIssue {
  type: 'remove' | 'alter' | 'missing' | 'extra' | 'spelling' | 'inconsistency';
  description: string;
  severity: 'low' | 'medium' | 'high';
  entity?: string;
  linkedFrames: string[];
}

export interface BeatContinuityReport {
  beatShotId: string;
  pointId: string;
  breadcrumb: string;
  label: string;
  imageUrl: string;
  /** Grok's continuity analysis summary */
  isaacDescription: string;
  /** Beat text we compared against */
  beatText: string;
  issues: ContinuityIssue[];
  score: number; // 0-10 continuity score
  /** Match ratio (0-1) — higher = better continuity */
  matchRatio: number;
}

export interface ContinuitySweepResult {
  sourceId: string;
  totalFrames: number;
  analyzedFrames: number;
  issues: ContinuityIssue[];
  reports: BeatContinuityReport[];
  summary: {
    removes: number;
    alters: number;
    missing: number;
    extra: number;
    spelling: number;
    avgScore: number;
    avgMatchRatio: number;
  };
}

// ── Grok continuity report shape (from JSON response) ───────────────────

interface GrokContinuityResponse {
  score: number;
  matchRatio: number;
  issues: Array<{
    type: 'missing' | 'extra' | 'alter' | 'inconsistency';
    description: string;
    severity: 'low' | 'medium' | 'high';
    element: string;
  }>;
  summary: string;
}

// ── Grok 4-1-Fast vision caller ─────────────────────────────────────────

const SYSTEM_PROMPT = `You are a storyboard continuity analyst. You are given a current frame and up to 2 prior frames from the same timeline. Analyze the CURRENT frame only — identify any continuity errors, differences, or inconsistencies compared to the prior frames. Focus on: character appearance (costume, hair, accessories), lighting/time of day, setting details, prop consistency, spatial relationships. Return JSON.`;

async function callGrokContinuity(
  currentImageUrl: string,
  priorImages: Array<{ imageUrl: string; label: string }>,
  beatContext: string,
): Promise<{ report: GrokContinuityResponse; rawSummary: string }> {
  // Load images as base64 data URIs
  const currentDataUri = await loadImageAsDataUri(currentImageUrl);
  const priorDataUris: Array<{ uri: string; label: string }> = [];
  for (const prior of priorImages) {
    try {
      const uri = await loadImageAsDataUri(prior.imageUrl);
      priorDataUris.push({ uri, label: prior.label });
    } catch (err) {
      console.warn(`[ContinuityManager] Failed to load prior image ${prior.label}:`, err);
    }
  }

  // Build vision content blocks
  const contentParts: ChatCompletionContentPart[] = [];

  for (let i = 0; i < priorDataUris.length; i++) {
    const prior = priorDataUris[i];
    contentParts.push({ type: 'image_url', image_url: { url: prior.uri } });
    contentParts.push({ type: 'text', text: `Prior Frame ${i + 1}: ${prior.label}` });
  }

  contentParts.push({ type: 'image_url', image_url: { url: currentDataUri } });
  contentParts.push({
    type: 'text',
    text: `Current Frame (ANALYZE THIS)\n\nBeat context: ${beatContext}\n\nAnalyze the current frame for continuity errors relative to the prior frames. Return JSON: { "score": number (0-10, 10=perfect), "matchRatio": number (0-1), "issues": [{ "type": "missing"|"extra"|"alter"|"inconsistency", "description": string, "severity": "low"|"medium"|"high", "element": string }], "summary": string }`,
  });

  const messages: ChatCompletionMessageParam[] = [
    { role: 'system', content: SYSTEM_PROMPT },
    { role: 'user', content: contentParts },
  ];

  const grokResp = await chat(messages, { temperature: 0.2, maxTokens: 2048, jsonMode: true });

  // Parse JSON response
  let parsed: GrokContinuityResponse;
  try {
    parsed = JSON.parse(grokResp.content) as GrokContinuityResponse;
  } catch {
    // Try stripping markdown fences
    const stripped = grokResp.content.replace(/^```(?:json)?\n?/, '').replace(/\n?```$/, '');
    parsed = JSON.parse(stripped) as GrokContinuityResponse;
  }

  // Clamp values
  parsed.score = Math.max(0, Math.min(10, parsed.score ?? 5));
  parsed.matchRatio = Math.max(0, Math.min(1, parsed.matchRatio ?? 0.5));

  return { report: parsed, rawSummary: parsed.summary ?? '' };
}

// ── Fetch prior beat shots by ordinal ────────────────────────────────────

async function getPriorShots(
  sourceId: string,
  currentOrdinal: number,
  limit = 2,
): Promise<Array<{ shotId: string; imageUrl: string; label: string; ordinal: number }>> {
  const rows = await db
    .select({
      shotId: beatShots.id,
      imageUrl: beatShots.imageUrl,
      ordinal: points.ordinal,
      breadcrumb: points.breadcrumb,
      title: points.title,
    })
    .from(beatShots)
    .innerJoin(points, eq(beatShots.pointId, points.id))
    .where(
      and(
        eq(beatShots.sourceId, sourceId),
        eq(beatShots.status, 'complete'),
        isNotNull(beatShots.imageUrl),
        lt(points.ordinal, currentOrdinal),
      ),
    )
    .orderBy(desc(points.ordinal))
    .limit(limit);

  // Reverse so they're in chronological order (earliest first)
  return rows
    .filter(r => r.imageUrl)
    .reverse()
    .map(r => ({
      shotId: r.shotId,
      imageUrl: r.imageUrl!,
      label: r.breadcrumb ?? r.title ?? `Ordinal ${r.ordinal}`,
      ordinal: r.ordinal ?? 0,
    }));
}

// ── Main sweep ───────────────────────────────────────────────────────────

export async function runContinuitySweep(
  sourceId: string,
  options?: { limit?: number; pointIds?: string[]; onProgress?: (current: number, total: number, beatLabel: string) => void },
): Promise<ContinuitySweepResult> {
  const onProgress = options?.onProgress;
  const frameLimit = options?.limit;
  const pointIdFilter = options?.pointIds;

  // 1. Load all complete beat shots (optionally filtered by pointIds)
  const conditions = [eq(beatShots.sourceId, sourceId), eq(beatShots.status, 'complete')];
  if (pointIdFilter && pointIdFilter.length > 0) {
    conditions.push(inArray(beatShots.pointId, pointIdFilter));
  }

  const shots = await db
    .select({
      shotId: beatShots.id,
      pointId: beatShots.pointId,
      imageUrl: beatShots.imageUrl,
      prompt: beatShots.prompt,
    })
    .from(beatShots)
    .where(and(...conditions))
    .orderBy(asc(beatShots.createdAt));

  if (shots.length === 0) {
    return {
      sourceId, totalFrames: 0, analyzedFrames: 0, issues: [], reports: [],
      summary: { removes: 0, alters: 0, missing: 0, extra: 0, spelling: 0, avgScore: 0, avgMatchRatio: 0 },
    };
  }

  // 2. Load point data
  const pointIds = [...new Set(shots.map(s => s.pointId))];
  const pointRows = await db
    .select({
      id: points.id, title: points.title, prose: points.prose,
      summary: points.summary, breadcrumb: points.breadcrumb,
      ordinal: points.ordinal, parentId: points.parentId,
    })
    .from(points)
    .where(inArray(points.id, pointIds))
    .orderBy(asc(points.ordinal));

  const pointMap = new Map(pointRows.map(p => [p.id, p]));

  // 3. Build ordered shot list
  const allOrderedShots = shots
    .map(s => {
      const pt = pointMap.get(s.pointId);
      return { ...s, point: pt, ordinal: pt?.ordinal ?? 0 };
    })
    .sort((a, b) => a.ordinal - b.ordinal);

  // Pick consecutive beats from same parent scene for meaningful continuity comparison
  let orderedShots = allOrderedShots;
  if (frameLimit && frameLimit < allOrderedShots.length) {
    let bestStart = 0;
    let bestRun = 0;
    for (let start = 0; start < allOrderedShots.length; start++) {
      const parentId = allOrderedShots[start].point?.parentId;
      if (!parentId) continue;
      let run = 1;
      while (
        start + run < allOrderedShots.length &&
        run < frameLimit &&
        allOrderedShots[start + run].point?.parentId === parentId
      ) {
        run++;
      }
      if (run > bestRun) { bestRun = run; bestStart = start; }
      if (run >= frameLimit) break;
    }
    orderedShots = allOrderedShots.slice(bestStart, bestStart + frameLimit);
    console.log(`[ContinuityManager] Sampled ${orderedShots.length} consecutive beats from scene (parent: ${orderedShots[0]?.point?.parentId})`);
  }
  console.log(`[ContinuityManager] Sweeping ${orderedShots.length}/${allOrderedShots.length} frames for source ${sourceId}`);

  // 4. Grok vision analysis
  const reports: BeatContinuityReport[] = [];
  const allIssues: ContinuityIssue[] = [];

  for (let i = 0; i < orderedShots.length; i++) {
    const shot = orderedShots[i];
    if (!shot.imageUrl || !shot.point) continue;

    const beatText = shot.point.prose ?? shot.point.summary ?? shot.point.title ?? '';
    const label = shot.point.breadcrumb ?? shot.point.title ?? `Beat ${i}`;
    onProgress?.(i + 1, orderedShots.length, label);

    try {
      // Find up to 2 prior shots by ordinal
      const priorShots = await getPriorShots(sourceId, shot.ordinal, 2);

      console.log(`[ContinuityManager] Frame ${i + 1}/${orderedShots.length}: ${label} (${priorShots.length} prior frames)`);

      const { report: grokReport, rawSummary } = await callGrokContinuity(
        shot.imageUrl,
        priorShots.map(p => ({ imageUrl: p.imageUrl, label: p.label })),
        beatText.slice(0, 600),
      );

      console.log(`[ContinuityManager]   Score: ${grokReport.score}/10 | Match: ${(grokReport.matchRatio * 100).toFixed(1)}% | Issues: ${grokReport.issues.length}`);

      // Convert Grok issues to ContinuityIssue format
      const issues: ContinuityIssue[] = grokReport.issues.map(gi => ({
        type: gi.type,
        description: gi.description,
        severity: gi.severity,
        entity: gi.element || undefined,
        linkedFrames: priorShots.map(p => p.shotId),
      }));

      reports.push({
        beatShotId: shot.shotId,
        pointId: shot.pointId,
        breadcrumb: shot.point.breadcrumb ?? '',
        label,
        imageUrl: shot.imageUrl,
        isaacDescription: rawSummary,
        beatText: beatText.slice(0, 300),
        issues,
        score: grokReport.score,
        matchRatio: grokReport.matchRatio,
      });

      allIssues.push(...issues);
    } catch (err) {
      console.error(`[ContinuityManager] Grok failed for ${label}:`, err);
      reports.push({
        beatShotId: shot.shotId,
        pointId: shot.pointId,
        breadcrumb: shot.point.breadcrumb ?? '',
        label,
        imageUrl: shot.imageUrl,
        isaacDescription: `ERROR: ${err instanceof Error ? err.message : 'Analysis failed'}`,
        beatText: beatText.slice(0, 300),
        issues: [],
        score: -1,
        matchRatio: 0,
      });
    }
  }

  // 5. Build summary
  const counts = { removes: 0, alters: 0, missing: 0, extra: 0, spelling: 0 };
  for (const issue of allIssues) {
    if (issue.type === 'remove') counts.removes++;
    else if (issue.type === 'alter') counts.alters++;
    else if (issue.type === 'missing') counts.missing++;
    else if (issue.type === 'extra') counts.extra++;
    else if (issue.type === 'spelling') counts.spelling++;
  }

  const validReports = reports.filter(r => r.score >= 0);
  const avgScore = validReports.length > 0 ? validReports.reduce((a, b) => a + b.score, 0) / validReports.length : 0;
  const avgMatchRatio = validReports.length > 0 ? validReports.reduce((a, b) => a + b.matchRatio, 0) / validReports.length : 0;

  return {
    sourceId,
    totalFrames: orderedShots.length,
    analyzedFrames: reports.length,
    issues: allIssues,
    reports,
    summary: {
      ...counts,
      avgScore: Math.round(avgScore * 10) / 10,
      avgMatchRatio: Math.round(avgMatchRatio * 1000) / 1000,
    },
  };
}

/**
 * Analyze a single beat shot for continuity issues.
 * Used for per-image async analysis in the detail panel.
 */
export async function runSingleBeatContinuity(
  beatShotId: string,
): Promise<BeatContinuityReport> {
  // Load the beat shot
  const [shot] = await db
    .select({
      shotId: beatShots.id,
      pointId: beatShots.pointId,
      imageUrl: beatShots.imageUrl,
      prompt: beatShots.prompt,
      sourceId: beatShots.sourceId,
    })
    .from(beatShots)
    .where(eq(beatShots.id, beatShotId))
    .limit(1);

  if (!shot || !shot.imageUrl) {
    throw new Error(`Beat shot ${beatShotId} not found or has no image`);
  }

  // Load point data
  const [pt] = await db
    .select({
      id: points.id, title: points.title, prose: points.prose,
      summary: points.summary, breadcrumb: points.breadcrumb,
      ordinal: points.ordinal, parentId: points.parentId,
    })
    .from(points)
    .where(eq(points.id, shot.pointId))
    .limit(1);

  if (!pt) throw new Error(`Point ${shot.pointId} not found`);

  const beatText = pt.prose ?? pt.summary ?? pt.title ?? '';
  const label = pt.breadcrumb ?? pt.title ?? 'Beat';

  // Find up to 2 prior shots by ordinal
  const currentOrdinal = pt.ordinal ?? 0;
  const priorShots = await getPriorShots(shot.sourceId, currentOrdinal, 2);

  console.log(`[ContinuityManager] Single-beat analysis: ${label} (${priorShots.length} prior frames)`);

  const { report: grokReport, rawSummary } = await callGrokContinuity(
    shot.imageUrl,
    priorShots.map(p => ({ imageUrl: p.imageUrl, label: p.label })),
    beatText.slice(0, 600),
  );

  const issues: ContinuityIssue[] = grokReport.issues.map(gi => ({
    type: gi.type,
    description: gi.description,
    severity: gi.severity,
    entity: gi.element || undefined,
    linkedFrames: priorShots.map(p => p.shotId),
  }));

  return {
    beatShotId: shot.shotId,
    pointId: shot.pointId,
    breadcrumb: pt.breadcrumb ?? '',
    label,
    imageUrl: shot.imageUrl,
    isaacDescription: rawSummary,
    beatText: beatText.slice(0, 300),
    issues,
    score: grokReport.score,
    matchRatio: grokReport.matchRatio,
  };
}
