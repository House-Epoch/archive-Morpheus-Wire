/**
 * CONTEXT CHAIN — Tiered Invalidation Service
 *
 * Pre-computed cached summaries at each hierarchy level (GP1, CP1, CP2, CP3).
 *
 * Tiered invalidation:
 * - GP1 + CP1: regen IMMEDIATELY on change (Lite LLM / Grok)
 * - CP2 + CP3: flag stale (isStaleSince = NOW()), only regen on next LLM call
 *
 * Bubble-up rules:
 *   GP1 changes → CP1 immediate regen, CP2+CP3 flagged stale
 *   CP1 changes → CP2+CP3 flagged stale
 */

import { eq, and, asc, isNull } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  points, contextChainCache,
} from '../db/schema.js';
import { routeModel, Operation } from './model-router.js';
import { chat as callGrokChat } from '../api/grok.js';

// ============================================================
// TYPES
// ============================================================

export type ScopeLevel = 'gp1' | 'cp1' | 'cp2' | 'cp3';

export interface ContextChain {
  gp1Summary: string | null;
  cp1Summary: string | null;
  cp2Summary: string | null;
  cp3Summary: string | null;
}

export interface ContextChainStatus {
  gp1: { fresh: boolean; staleSince: Date | null };
  cp1: { fresh: boolean; staleSince: Date | null };
  cp2: { fresh: boolean; staleSince: Date | null };
  cp3: { fresh: boolean; staleSince: Date | null };
}

/** Maps coarseLevel → ScopeLevel for coarse points */
const COARSE_LEVEL_MAP: Record<number, ScopeLevel> = {
  1: 'cp1',
  2: 'cp2',
  3: 'cp3',
};

/** Ordered from lowest to highest */
const SCOPE_ORDER: ScopeLevel[] = ['gp1', 'cp1', 'cp2', 'cp3'];

/** Levels that get immediate regeneration */
const IMMEDIATE_LEVELS: Set<ScopeLevel> = new Set(['gp1', 'cp1']);

// ============================================================
// INVALIDATION
// ============================================================

/**
 * Invalidate the context chain starting from a given level for a point.
 *
 * For GP1 and CP1: immediately regenerate the summary via Lite LLM.
 * For CP2 and CP3: just set isStaleSince = NOW() — deferred regen.
 *
 * Also bubbles up: invalidating GP1 triggers CP1 immediate regen + CP2/CP3 stale.
 * Invalidating CP1 triggers CP2/CP3 stale.
 */
export async function invalidateContextChain(
  pointId: string,
  level: ScopeLevel,
): Promise<void> {
  // Walk ancestors to map each ancestor to its scope level
  const ancestors = await getAncestorChain(pointId);

  // Build a map: scopeLevel → pointId for the full chain
  const levelPointMap = buildLevelPointMap(pointId, ancestors);

  // Determine which levels need action (the changed level + all parents above it)
  const changedIndex = SCOPE_ORDER.indexOf(level);
  const levelsToInvalidate = SCOPE_ORDER.slice(changedIndex);

  for (const scopeLevel of levelsToInvalidate) {
    const targetPointId = levelPointMap[scopeLevel];
    if (!targetPointId) continue;

    if (IMMEDIATE_LEVELS.has(scopeLevel)) {
      // GP1 or CP1: immediate regeneration
      await regenerateSummary(targetPointId);
    } else {
      // CP2 or CP3: flag stale (deferred)
      await flagStale(targetPointId, scopeLevel);
    }
  }
}

/**
 * Flag a cache entry as stale without regenerating.
 */
async function flagStale(pointId: string, scopeLevel: ScopeLevel): Promise<void> {
  const now = new Date();

  // Check if cache entry exists
  const existing = await db.select()
    .from(contextChainCache)
    .where(and(
      eq(contextChainCache.scopePointId, pointId),
      eq(contextChainCache.scopeLevel, scopeLevel),
    ))
    .limit(1);

  if (existing.length > 0) {
    await db.update(contextChainCache)
      .set({ isFresh: false, isStaleSince: now })
      .where(eq(contextChainCache.id, existing[0].id));
  } else {
    // Create a stale placeholder entry
    await db.insert(contextChainCache).values({
      scopeLevel,
      scopePointId: pointId,
      payload: { summary: null },
      isFresh: false,
      isStaleSince: now,
      tokenCount: 0,
    });
  }

  // Also update the point's own summary cache flag
  await db.update(points)
    .set({ isSummaryCacheFresh: false })
    .where(eq(points.id, pointId));
}

// ============================================================
// CONTEXT CHAIN RETRIEVAL
// ============================================================

/**
 * Get the full context chain for a point, walking up the hierarchy.
 *
 * At each level: if the cache is fresh, use the cached summary.
 * If stale AND this is being called for LLM context assembly (deferred regen),
 * regenerate now, clear the stale flag, and return the fresh summary.
 */
export async function getContextChain(
  pointId: string,
  regenIfStale: boolean = true,
): Promise<ContextChain> {
  const ancestors = await getAncestorChain(pointId);
  const levelPointMap = buildLevelPointMap(pointId, ancestors);

  const chain: ContextChain = {
    gp1Summary: null,
    cp1Summary: null,
    cp2Summary: null,
    cp3Summary: null,
  };

  const levelKeys: Array<{ level: ScopeLevel; key: keyof ContextChain }> = [
    { level: 'gp1', key: 'gp1Summary' },
    { level: 'cp1', key: 'cp1Summary' },
    { level: 'cp2', key: 'cp2Summary' },
    { level: 'cp3', key: 'cp3Summary' },
  ];

  for (const { level, key } of levelKeys) {
    const targetPointId = levelPointMap[level];
    if (!targetPointId) continue;

    // Check cache
    const cached = await db.select()
      .from(contextChainCache)
      .where(and(
        eq(contextChainCache.scopePointId, targetPointId),
        eq(contextChainCache.scopeLevel, level),
      ))
      .limit(1);

    if (cached.length > 0 && cached[0].isFresh) {
      // Fresh cache — use it
      const payload = cached[0].payload as Record<string, unknown>;
      chain[key] = (payload?.summary as string) || null;
    } else if (cached.length > 0 && !cached[0].isFresh && regenIfStale) {
      // Stale + caller wants regen (LLM context assembly)
      await regenerateSummary(targetPointId);
      // Re-read the now-fresh cache
      const refreshed = await db.select()
        .from(contextChainCache)
        .where(and(
          eq(contextChainCache.scopePointId, targetPointId),
          eq(contextChainCache.scopeLevel, level),
        ))
        .limit(1);
      if (refreshed.length > 0) {
        const payload = refreshed[0].payload as Record<string, unknown>;
        chain[key] = (payload?.summary as string) || null;
      }
    } else {
      // No cache or stale without regen — fall back to point's own summary
      const [point] = await db.select()
        .from(points)
        .where(eq(points.id, targetPointId))
        .limit(1);
      chain[key] = point?.cachedSummary || point?.summary || null;
    }
  }

  return chain;
}

/**
 * Get the stale/fresh status for each level of the context chain.
 */
export async function getContextChainStatus(
  pointId: string,
): Promise<ContextChainStatus> {
  const ancestors = await getAncestorChain(pointId);
  const levelPointMap = buildLevelPointMap(pointId, ancestors);

  const status: ContextChainStatus = {
    gp1: { fresh: true, staleSince: null },
    cp1: { fresh: true, staleSince: null },
    cp2: { fresh: true, staleSince: null },
    cp3: { fresh: true, staleSince: null },
  };

  for (const level of SCOPE_ORDER) {
    const targetPointId = levelPointMap[level];
    if (!targetPointId) continue;

    const cached = await db.select()
      .from(contextChainCache)
      .where(and(
        eq(contextChainCache.scopePointId, targetPointId),
        eq(contextChainCache.scopeLevel, level),
      ))
      .limit(1);

    if (cached.length > 0) {
      status[level] = {
        fresh: cached[0].isFresh,
        staleSince: cached[0].isStaleSince,
      };
    }
    // If no cache entry exists, it's treated as fresh (never generated)
  }

  return status;
}

// ============================================================
// SUMMARY REGENERATION
// ============================================================

/**
 * Regenerate the cached summary for a given point.
 *
 * Loads all child points' summaries, calls the appropriate LLM
 * (via model router), and updates the cache record.
 */
export async function regenerateSummary(pointId: string): Promise<void> {
  const [point] = await db.select()
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);

  if (!point) return;

  // Determine scope level
  const scopeLevel = getPointScopeLevel(point);
  if (!scopeLevel) return;

  // Load child summaries
  const children = await db.select()
    .from(points)
    .where(eq(points.parentId, pointId))
    .orderBy(asc(points.ordinal));

  const childSummaries = children
    .map((c) => c.cachedSummary || c.summary || c.title || '')
    .filter(Boolean);

  if (childSummaries.length === 0 && !point.prose && !point.summary) {
    // Nothing to summarize
    return;
  }

  // Determine model based on scope level
  const operation = IMMEDIATE_LEVELS.has(scopeLevel)
    ? Operation.GP1_CP1_SUMMARY
    : Operation.CP2_CP3_SUMMARY;
  const { provider, model } = routeModel(operation);

  // Build the summarization prompt
  const pointLabel = point.title || `Point ${pointId.slice(0, 8)}`;
  const prompt = buildSummaryPrompt(pointLabel, scopeLevel, childSummaries, point.prose);

  let summary: string;

  try {
    if (provider === 'xai') {
      const response = await callGrokChat(
        [
          { role: 'system', content: SUMMARIZER_SYSTEM_PROMPT },
          { role: 'user', content: prompt },
        ],
        { temperature: 0.2, maxTokens: 1024 },
      );
      summary = response.content;
    } else {
      // Anthropic (Heavy path)
      const Anthropic = (await import('@anthropic-ai/sdk')).default;
      const client = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });
      const response = await client.messages.create({
        model,
        max_tokens: 1024,
        messages: [
          { role: 'user', content: `${SUMMARIZER_SYSTEM_PROMPT}\n\n${prompt}` },
        ],
      });
      const textBlock = response.content.find((b) => b.type === 'text');
      summary = textBlock?.text || '';
    }
  } catch (err) {
    console.error(`[ContextChain] Summary regen failed for ${pointId}:`, err);
    return;
  }

  if (!summary) return;

  const now = new Date();

  // Upsert the cache entry
  const existing = await db.select()
    .from(contextChainCache)
    .where(and(
      eq(contextChainCache.scopePointId, pointId),
      eq(contextChainCache.scopeLevel, scopeLevel),
    ))
    .limit(1);

  if (existing.length > 0) {
    await db.update(contextChainCache)
      .set({
        payload: { summary },
        isFresh: true,
        isStaleSince: null,
        tokenCount: Math.ceil(summary.length / 4), // rough estimate
        generatedAt: now,
      })
      .where(eq(contextChainCache.id, existing[0].id));
  } else {
    await db.insert(contextChainCache).values({
      scopeLevel,
      scopePointId: pointId,
      payload: { summary },
      isFresh: true,
      isStaleSince: null,
      tokenCount: Math.ceil(summary.length / 4),
      generatedAt: now,
    });
  }

  // Also update the point's own cached summary fields
  await db.update(points)
    .set({
      cachedSummary: summary,
      cachedSummaryAt: now,
      isSummaryCacheFresh: true,
    })
    .where(eq(points.id, pointId));
}

// ============================================================
// SCENE EDIT HOOK
// ============================================================

/**
 * Called after a scene's prose is saved.
 * Triggers the invalidation cascade starting from GP1.
 *
 * GP1: immediate regen (summarize scene prose)
 * CP1: immediate regen (resummarize from children)
 * CP2, CP3: flag stale (deferred)
 */
export async function onSceneEdit(scenePointId: string): Promise<void> {
  await invalidateContextChain(scenePointId, 'gp1');
}

// ============================================================
// HELPERS
// ============================================================

/**
 * Walk up the hierarchy from a point to the root, returning all ancestors
 * ordered from root (CP3) down to the given point.
 */
async function getAncestorChain(pointId: string): Promise<any[]> {
  const ancestors: any[] = [];
  let currentId: string | null = pointId;

  while (currentId) {
    const [point] = await db.select()
      .from(points)
      .where(eq(points.id, currentId))
      .limit(1);
    if (!point) break;
    ancestors.unshift(point); // Prepend so root is first
    currentId = point.parentId;
  }

  return ancestors;
}

/**
 * Build a map of scopeLevel → pointId from the ancestor chain.
 */
function buildLevelPointMap(
  pointId: string,
  ancestors: any[],
): Partial<Record<ScopeLevel, string>> {
  const map: Partial<Record<ScopeLevel, string>> = {};

  for (const ancestor of ancestors) {
    if (ancestor.pointClass === 'grain' && ancestor.grainLevel === 1) {
      map.gp1 = ancestor.id;
    } else if (ancestor.pointClass === 'coarse' && ancestor.coarseLevel != null) {
      const level = COARSE_LEVEL_MAP[ancestor.coarseLevel];
      if (level) map[level] = ancestor.id;
    }
  }

  return map;
}

/**
 * Determine the scope level of a point from its class/level fields.
 */
function getPointScopeLevel(point: any): ScopeLevel | null {
  if (point.pointClass === 'grain' && point.grainLevel === 1) return 'gp1';
  if (point.pointClass === 'coarse' && point.coarseLevel != null) {
    return COARSE_LEVEL_MAP[point.coarseLevel] || null;
  }
  return null;
}

// ============================================================
// PROMPTS
// ============================================================

const SUMMARIZER_SYSTEM_PROMPT = `You are a narrative summarizer for a story planning tool.
Given child summaries (or scene prose), produce a concise summary that captures the key narrative beats,
character developments, and plot progression. Be specific but brief.
Output ONLY the summary text — no preamble, no markdown formatting.`;

function buildSummaryPrompt(
  pointLabel: string,
  scopeLevel: ScopeLevel,
  childSummaries: string[],
  prose: string | null,
): string {
  const levelName = {
    gp1: 'Scene (GP1)',
    cp1: 'Episode/Sequence (CP1)',
    cp2: 'Season/Act (CP2)',
    cp3: 'Series/Feature (CP3)',
  }[scopeLevel];

  if (scopeLevel === 'gp1' && prose) {
    return `Summarize this scene's prose into a concise 2-3 sentence summary.

SCENE: ${pointLabel}
LEVEL: ${levelName}

PROSE:
${prose}

SUMMARY:`;
  }

  return `Summarize the following child sections into a concise summary for the parent container.

PARENT: ${pointLabel}
LEVEL: ${levelName}
CHILD COUNT: ${childSummaries.length}

CHILD SUMMARIES:
${childSummaries.map((s, i) => `${i + 1}. ${s}`).join('\n')}

SUMMARY:`;
}
