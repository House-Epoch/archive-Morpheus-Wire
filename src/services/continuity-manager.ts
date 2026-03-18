/**
 * Continuity Manager — Isaac 0.1 (Perceptron) vision sweep
 *
 * Two-pass architecture:
 *   Pass 1 — Isaac describes what it sees in each frame (pure vision, no beat context)
 *   Pass 2 — Code compares Isaac's description against beat text + entity list
 *            using keyword token overlap to compute distance-edged mismatch scores
 *
 * Issue types:
 *   - missing:  elements described in beat text but absent from Isaac's description
 *   - extra:    elements Isaac sees that aren't in the beat text
 *   - alter:    elements present but described differently (wrong costume, time of day, etc.)
 *   - spelling: visible text/signage in image that's misspelled or wrong
 *   - remove:   elements that shouldn't be there per the scene context
 */

import { db } from '../db/index.js';
import { beatShots, points, entities, pointEntityPresence, entityFields, entityImages } from '../db/schema.js';
import { eq, and, inArray, asc, desc } from 'drizzle-orm';

const ISAAC_URL = 'https://api.replicate.com/v1/models/perceptron-ai-inc/isaac-0.1/predictions';

// ── Types ────────────────────────────────────────────────────────────────

export interface ContinuityIssue {
  type: 'remove' | 'alter' | 'missing' | 'extra' | 'spelling';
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
  /** What Isaac sees in the image */
  isaacDescription: string;
  /** Beat text we compared against */
  beatText: string;
  issues: ContinuityIssue[];
  score: number; // 0-10 continuity score
  /** Token overlap ratio (0-1) — higher = better match */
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

// ── Isaac 0.1 caller ─────────────────────────────────────────────────────

async function callIsaac(imageUrl: string, prompt: string): Promise<string> {
  const token = process.env.REPLICATE_API_TOKEN;
  if (!token) throw new Error('REPLICATE_API_TOKEN not set');

  const resp = await fetch(ISAAC_URL, {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${token}`,
      'Content-Type': 'application/json',
      'Prefer': 'wait',
    },
    body: JSON.stringify({
      input: {
        image: imageUrl,
        prompt,
        response: 'text',
        max_new_tokens: 512,
      },
    }),
    signal: AbortSignal.timeout(120_000),
  });

  const data = await resp.json() as Record<string, unknown>;

  if (data.output) {
    const out = data.output as Record<string, unknown>;
    if (typeof out.text === 'string') return out.text;
    if (Array.isArray(data.output)) return data.output.join('');
    return String(data.output);
  }

  // Poll if still processing
  if (data.status === 'starting' || data.status === 'processing') {
    const pollUrl = (data.urls as Record<string, string>)?.get;
    if (pollUrl) {
      for (let i = 0; i < 30; i++) {
        await new Promise(r => setTimeout(r, 2000));
        const pollResp = await fetch(pollUrl, {
          headers: { 'Authorization': `Bearer ${token}` },
        });
        const pollData = await pollResp.json() as Record<string, unknown>;
        if (pollData.status === 'succeeded' && pollData.output) {
          const pOut = pollData.output as Record<string, unknown>;
          if (typeof pOut.text === 'string') return pOut.text;
          if (Array.isArray(pollData.output)) return pollData.output.join('');
          return String(pollData.output);
        }
        if (pollData.status === 'failed' || pollData.status === 'canceled') {
          throw new Error(`Isaac prediction ${pollData.status}: ${pollData.error ?? 'unknown'}`);
        }
      }
    }
  }

  throw new Error(`Isaac call failed: ${JSON.stringify(data).slice(0, 300)}`);
}

// ── Tokenizer — extract meaningful words ────────────────────────────────

const STOP_WORDS = new Set([
  'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
  'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could',
  'should', 'may', 'might', 'shall', 'can', 'to', 'of', 'in', 'for',
  'on', 'with', 'at', 'by', 'from', 'as', 'into', 'through', 'during',
  'before', 'after', 'above', 'below', 'between', 'and', 'but', 'or',
  'nor', 'not', 'so', 'yet', 'both', 'either', 'neither', 'each',
  'every', 'all', 'any', 'few', 'more', 'most', 'other', 'some', 'such',
  'no', 'only', 'own', 'same', 'than', 'too', 'very', 'just', 'also',
  'then', 'there', 'here', 'this', 'that', 'these', 'those', 'it', 'its',
  'he', 'she', 'they', 'we', 'you', 'i', 'me', 'him', 'her', 'us', 'them',
  'my', 'your', 'his', 'our', 'their', 'what', 'which', 'who', 'whom',
  'how', 'when', 'where', 'why', 'if', 'while', 'because', 'although',
  'image', 'scene', 'frame', 'shows', 'showing', 'visible', 'appears',
  'like', 'about', 'up', 'out', 'over', 'down',
]);

function tokenize(text: string): string[] {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9\s'-]/g, ' ')
    .split(/\s+/)
    .filter(w => w.length > 2 && !STOP_WORDS.has(w));
}

function uniqueTokens(text: string): Set<string> {
  return new Set(tokenize(text));
}

// ── Distance Edging — compare Isaac description vs beat text ────────────

interface DistanceResult {
  matchRatio: number;        // 0-1 — what fraction of beat tokens Isaac saw
  missingTokens: string[];   // beat tokens not in Isaac description
  extraTokens: string[];     // Isaac tokens not in beat text
  score: number;             // 0-10 derived from matchRatio
}

function computeDistance(
  isaacTokens: Set<string>,
  beatTokens: Set<string>,
  entityNames: string[],
): DistanceResult {
  if (beatTokens.size === 0) {
    return { matchRatio: 1, missingTokens: [], extraTokens: [], score: 10 };
  }

  // What beat expects that Isaac didn't see
  const missingTokens: string[] = [];
  for (const t of beatTokens) {
    if (!isaacTokens.has(t)) missingTokens.push(t);
  }

  // What Isaac sees that beat doesn't mention
  const extraTokens: string[] = [];
  for (const t of isaacTokens) {
    if (!beatTokens.has(t)) extraTokens.push(t);
  }

  const matchRatio = 1 - (missingTokens.length / beatTokens.size);
  const clampedRatio = Math.max(0, Math.min(1, matchRatio));

  // Score: base from matchRatio, penalty for missing entities
  let score = Math.round(clampedRatio * 10);
  const entityTokens = entityNames.map(n => n.toLowerCase());
  for (const eName of entityTokens) {
    if (!isaacTokens.has(eName) && beatTokens.has(eName)) {
      score = Math.max(0, score - 2); // Heavy penalty for missing characters
    }
  }

  return { matchRatio: clampedRatio, missingTokens, extraTokens, score };
}

// ── Build issues from distance analysis ─────────────────────────────────

function buildIssuesFromDistance(
  distance: DistanceResult,
  isaacDesc: string,
  beatText: string,
  entityNames: string[],
): ContinuityIssue[] {
  const issues: ContinuityIssue[] = [];
  const isaacLower = isaacDesc.toLowerCase();

  // Check each entity — is it visible in Isaac's description?
  for (const name of entityNames) {
    const nameLower = name.toLowerCase();
    if (!isaacLower.includes(nameLower)) {
      issues.push({
        type: 'missing',
        severity: 'high',
        description: `${name} should be in this scene but was not detected in the image`,
        entity: name,
        linkedFrames: [],
      });
    }
  }

  // Group missing tokens into semantic clusters
  const missingClusters = clusterTokens(distance.missingTokens, beatText);
  for (const cluster of missingClusters) {
    // Skip if it's an entity we already flagged
    if (entityNames.some(n => cluster.toLowerCase().includes(n.toLowerCase()))) continue;
    issues.push({
      type: 'missing',
      severity: distance.matchRatio < 0.3 ? 'high' : distance.matchRatio < 0.6 ? 'medium' : 'low',
      description: `Beat describes "${cluster}" but not detected in image`,
      linkedFrames: [],
    });
  }

  // Check for anachronistic/extra elements (only flag significant ones)
  const extraClusters = clusterTokens(distance.extraTokens, isaacDesc);
  for (const cluster of extraClusters) {
    // Only flag if it's a notable object/element, not generic description words
    if (cluster.split(' ').length >= 2 || /car|phone|laptop|computer|modern|screen|tv|television/i.test(cluster)) {
      issues.push({
        type: 'extra',
        severity: 'low',
        description: `Image contains "${cluster}" which is not in the beat description`,
        linkedFrames: [],
      });
    }
  }

  // Check for spelling issues in Isaac's response
  if (/sign|text|reads|written|lettering|banner|poster/i.test(isaacDesc)) {
    const signMatch = isaacDesc.match(/(?:sign|text|banner|poster).*?["']([^"']+)["']/i);
    if (signMatch) {
      issues.push({
        type: 'spelling',
        severity: 'medium',
        description: `Visible text in image: "${signMatch[1]}" — verify spelling`,
        linkedFrames: [],
      });
    }
  }

  return issues;
}

/** Group loose tokens back into phrases from the source text */
function clusterTokens(tokens: string[], sourceText: string): string[] {
  if (tokens.length === 0) return [];
  const sourceLower = sourceText.toLowerCase();
  const clusters: string[] = [];
  const used = new Set<string>();

  // Try to find 2-3 word phrases from the source text that contain these tokens
  const words = sourceLower.split(/\s+/);
  for (let i = 0; i < words.length - 1; i++) {
    const w1 = words[i].replace(/[^a-z]/g, '');
    const w2 = words[i + 1]?.replace(/[^a-z]/g, '') ?? '';
    const w3 = words[i + 2]?.replace(/[^a-z]/g, '') ?? '';

    if (tokens.includes(w1) && tokens.includes(w2) && !used.has(w1) && !used.has(w2)) {
      if (w3 && tokens.includes(w3) && !used.has(w3)) {
        clusters.push(`${w1} ${w2} ${w3}`);
        used.add(w1); used.add(w2); used.add(w3);
        i += 2;
      } else {
        clusters.push(`${w1} ${w2}`);
        used.add(w1); used.add(w2);
        i += 1;
      }
    }
  }

  // Remaining unclustered tokens
  for (const t of tokens) {
    if (!used.has(t) && t.length > 3) {
      clusters.push(t);
    }
  }

  // Limit to top 5 most relevant
  return clusters.slice(0, 5);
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

  // 3. Load entity presence
  const presenceRows = await db
    .select({
      pointId: pointEntityPresence.pointId,
      entityId: pointEntityPresence.entityId,
      entityType: pointEntityPresence.entityType,
    })
    .from(pointEntityPresence)
    .where(inArray(pointEntityPresence.pointId, pointIds));

  // 4. Load entity details
  const entityIds = [...new Set(presenceRows.map(p => p.entityId))];
  let entityMap = new Map<string, { name: string; type: string; appearance?: string }>();

  if (entityIds.length > 0) {
    const entityRows = await db
      .select({ id: entities.id, name: entities.name, entityType: entities.entityType })
      .from(entities)
      .where(inArray(entities.id, entityIds));

    const appearanceFields = await db
      .select({ entityId: entityFields.entityId, fieldName: entityFields.fieldName, fieldValue: entityFields.fieldValue })
      .from(entityFields)
      .where(and(
        inArray(entityFields.entityId, entityIds),
        inArray(entityFields.fieldName, ['appearance', 'physical_description', 'clothing', 'look']),
      ));

    const appearanceMap = new Map<string, string>();
    for (const f of appearanceFields) {
      const existing = appearanceMap.get(f.entityId) ?? '';
      appearanceMap.set(f.entityId, existing ? `${existing}; ${f.fieldValue}` : (f.fieldValue ?? ''));
    }

    entityMap = new Map(entityRows.map(e => [
      e.id,
      { name: e.name, type: e.entityType, appearance: appearanceMap.get(e.id) },
    ]));
  }

  // Build per-point entity lists
  const pointEntities = new Map<string, { name: string; type: string; appearance?: string }[]>();
  for (const p of presenceRows) {
    const entity = entityMap.get(p.entityId);
    if (!entity) continue;
    const list = pointEntities.get(p.pointId) ?? [];
    list.push(entity);
    pointEntities.set(p.pointId, list);
  }

  // 5. Build ordered shot list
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

  // 6. Two-pass analysis
  const reports: BeatContinuityReport[] = [];
  const allIssues: ContinuityIssue[] = [];

  for (let i = 0; i < orderedShots.length; i++) {
    const shot = orderedShots[i];
    if (!shot.imageUrl || !shot.point) continue;

    const beatText = shot.point.prose ?? shot.point.summary ?? shot.point.title ?? '';
    const entitiesForBeat = pointEntities.get(shot.pointId) ?? [];
    const entityNames = entitiesForBeat.map(e => e.name);
    const label = shot.point.breadcrumb ?? shot.point.title ?? `Beat ${i}`;
    onProgress?.(i + 1, orderedShots.length, label);

    try {
      // ── Pass 1: Ask Isaac to describe what it sees (no beat context) ──
      const descPrompt = 'Describe everything you see in this image in detail. Include all people, objects, setting, lighting, colors, clothing, text/signs, and any notable elements.';
      console.log(`[ContinuityManager] Frame ${i + 1}/${orderedShots.length}: ${label}`);
      console.log(`[ContinuityManager]   Entities expected: ${entityNames.join(', ') || '(none)'}`);

      const isaacDesc = await callIsaac(shot.imageUrl, descPrompt);
      console.log(`[ContinuityManager]   Isaac sees: ${isaacDesc.slice(0, 200)}...`);

      // ── Pass 2: Distance-edge comparison ──
      const isaacTokens = uniqueTokens(isaacDesc);
      const beatTokens = uniqueTokens(beatText);
      const distance = computeDistance(isaacTokens, beatTokens, entityNames);

      console.log(`[ContinuityManager]   Match ratio: ${(distance.matchRatio * 100).toFixed(1)}% | Score: ${distance.score}/10`);
      console.log(`[ContinuityManager]   Missing: [${distance.missingTokens.slice(0, 8).join(', ')}]`);
      console.log(`[ContinuityManager]   Extra: [${distance.extraTokens.slice(0, 8).join(', ')}]`);

      // Build structured issues from the distance analysis
      const issues = buildIssuesFromDistance(distance, isaacDesc, beatText, entityNames);

      // Tag linked frames
      for (const issue of issues) {
        if (i > 0 && orderedShots[i - 1].shotId) issue.linkedFrames.push(orderedShots[i - 1].shotId);
        if (i < orderedShots.length - 1 && orderedShots[i + 1].shotId) issue.linkedFrames.push(orderedShots[i + 1].shotId);
      }

      reports.push({
        beatShotId: shot.shotId,
        pointId: shot.pointId,
        breadcrumb: shot.point.breadcrumb ?? '',
        label,
        imageUrl: shot.imageUrl,
        isaacDescription: isaacDesc,
        beatText: beatText.slice(0, 300),
        issues,
        score: distance.score,
        matchRatio: distance.matchRatio,
      });

      allIssues.push(...issues);
    } catch (err) {
      console.error(`[ContinuityManager] Isaac failed for ${label}:`, err);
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

  // 7. Build summary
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

  // Load entity presence
  const presenceRows = await db
    .select({
      entityId: pointEntityPresence.entityId,
      entityType: pointEntityPresence.entityType,
    })
    .from(pointEntityPresence)
    .where(eq(pointEntityPresence.pointId, shot.pointId));

  const entityIds = presenceRows.map(p => p.entityId);
  let entityNames: string[] = [];

  if (entityIds.length > 0) {
    const entityRows = await db
      .select({ id: entities.id, name: entities.name })
      .from(entities)
      .where(inArray(entities.id, entityIds));
    entityNames = entityRows.map(e => e.name);
  }

  const beatText = pt.prose ?? pt.summary ?? pt.title ?? '';
  const label = pt.breadcrumb ?? pt.title ?? 'Beat';

  // Pass 1: Isaac describes the image
  const descPrompt = 'Describe everything you see in this image in detail. Include all people, objects, setting, lighting, colors, clothing, text/signs, and any notable elements.';
  console.log(`[ContinuityManager] Single-beat analysis: ${label}`);

  const isaacDesc = await callIsaac(shot.imageUrl, descPrompt);

  // Pass 2: Distance comparison
  const isaacTokens = uniqueTokens(isaacDesc);
  const beatTokens = uniqueTokens(beatText);
  const distance = computeDistance(isaacTokens, beatTokens, entityNames);
  const issues = buildIssuesFromDistance(distance, isaacDesc, beatText, entityNames);

  return {
    beatShotId: shot.shotId,
    pointId: shot.pointId,
    breadcrumb: pt.breadcrumb ?? '',
    label,
    imageUrl: shot.imageUrl,
    isaacDescription: isaacDesc,
    beatText: beatText.slice(0, 300),
    issues,
    score: distance.score,
    matchRatio: distance.matchRatio,
  };
}
