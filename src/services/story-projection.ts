/**
 * STORY PROJECTION SERVICE (Master Spec §26)
 *
 * SQL-based gap/pacing analysis — NO LLM calls.
 *
 * Four analysis types:
 *   1. thread_gap: threads with 2+ episode skip
 *   2. unfulfilled_promise: CP2-level promise with no CP1 content
 *   3. pacing_domination: 3+ blocks by one thread in same episode
 *   4. thread_convergence: shared entities across threads
 *
 * Pure SQL aggregation queries using Drizzle.
 * Writes results to projectionResults table.
 */

import { eq, and, sql, ne, gt, isNull, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  points,
  narrativeThreads,
  sceneTags,
  sceneEntityPresence,
  outlineBlocks,
} from '../db/schema.js';
import { projectionResults } from '../db/schema-v2.js';

// ============================================================
// TYPES
// ============================================================

export type AnalysisType =
  | 'thread_gap'
  | 'unfulfilled_promise'
  | 'pacing_domination'
  | 'thread_convergence';

export interface ProjectionResult {
  analysisType: AnalysisType;
  payload: Record<string, unknown>;
}

export interface ProjectionRunResult {
  sourceId: string;
  newResults: number;
  byType: Record<AnalysisType, number>;
}

// ============================================================
// MAIN ENTRY POINT
// ============================================================

/**
 * Run all four projection analyses for a source.
 * Clears non-dismissed previous results, then inserts fresh ones.
 */
export async function runStoryProjection(sourceId: string): Promise<ProjectionRunResult> {
  // Clear previous non-dismissed results so we don't duplicate
  await db
    .delete(projectionResults)
    .where(
      and(
        eq(projectionResults.sourceId, sourceId),
        eq(projectionResults.isDismissed, false),
      ),
    );

  const allResults: ProjectionResult[] = [];

  // Run all four analyses
  const [gaps, promises, dominations, convergences] = await Promise.all([
    detectThreadGaps(sourceId),
    detectUnfulfilledPromises(sourceId),
    detectPacingDomination(sourceId),
    detectThreadConvergence(sourceId),
  ]);

  allResults.push(...gaps, ...promises, ...dominations, ...convergences);

  // Batch insert all results
  if (allResults.length > 0) {
    await db.insert(projectionResults).values(
      allResults.map((r) => ({
        sourceId,
        analysisType: r.analysisType as any,
        payload: r.payload,
      })),
    );
  }

  const byType: Record<AnalysisType, number> = {
    thread_gap: gaps.length,
    unfulfilled_promise: promises.length,
    pacing_domination: dominations.length,
    thread_convergence: convergences.length,
  };

  return { sourceId, newResults: allResults.length, byType };
}

// ============================================================
// 1. THREAD GAP — threads absent for 2+ consecutive episodes
// ============================================================

async function detectThreadGaps(sourceId: string): Promise<ProjectionResult[]> {
  // Get all CP1 episodes ordered by ordinal
  const episodes = await db
    .select({ id: points.id, ordinal: points.ordinal, title: points.title })
    .from(points)
    .where(
      and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'coarse'),
        eq(points.coarseLevel, 1),
      ),
    )
    .orderBy(points.ordinal);

  if (episodes.length < 3) return [];

  // Get all threads for this source
  const threads = await db
    .select({ id: narrativeThreads.id, name: narrativeThreads.name })
    .from(narrativeThreads)
    .where(eq(narrativeThreads.sourceId, sourceId));

  if (threads.length === 0) return [];

  // For each thread, find which episodes have outline blocks
  const results: ProjectionResult[] = [];

  for (const thread of threads) {
    const threadBlocks = await db
      .select({ targetPointId: outlineBlocks.targetPointId })
      .from(outlineBlocks)
      .where(
        and(
          eq(outlineBlocks.threadId, thread.id),
          eq(outlineBlocks.sourceId, sourceId),
          ne(outlineBlocks.status, 'suggested'),
        ),
      );

    const activeEpisodeIds = new Set(threadBlocks.map((b) => b.targetPointId));

    // Walk episodes and find gaps of 2+
    let gapStart: number | null = null;
    let gapStartId: string | null = null;

    for (let i = 0; i < episodes.length; i++) {
      const ep = episodes[i];
      if (!activeEpisodeIds.has(ep.id)) {
        if (gapStart === null) {
          gapStart = i;
          gapStartId = ep.id;
        }
      } else {
        if (gapStart !== null && (i - gapStart) >= 2) {
          results.push({
            analysisType: 'thread_gap',
            payload: {
              threadId: thread.id,
              threadName: thread.name,
              gapStartPointId: gapStartId,
              gapEndPointId: episodes[i - 1].id,
              gapLength: i - gapStart,
              severity: i - gapStart >= 4 ? 'high' : 'medium',
            },
          });
        }
        gapStart = null;
        gapStartId = null;
      }
    }

    // Check trailing gap
    if (gapStart !== null && (episodes.length - gapStart) >= 2) {
      results.push({
        analysisType: 'thread_gap',
        payload: {
          threadId: thread.id,
          threadName: thread.name,
          gapStartPointId: gapStartId,
          gapEndPointId: episodes[episodes.length - 1].id,
          gapLength: episodes.length - gapStart,
          severity: (episodes.length - gapStart) >= 4 ? 'high' : 'medium',
        },
      });
    }
  }

  return results;
}

// ============================================================
// 2. UNFULFILLED PROMISE — CP2 summary with no matching CP1 content
// ============================================================

async function detectUnfulfilledPromises(sourceId: string): Promise<ProjectionResult[]> {
  // Get CP2 points with summaries
  const cp2Points = await db
    .select({
      id: points.id,
      title: points.title,
      summary: points.summary,
    })
    .from(points)
    .where(
      and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'coarse'),
        eq(points.coarseLevel, 2),
      ),
    );

  const results: ProjectionResult[] = [];

  for (const cp2 of cp2Points) {
    if (!cp2.summary) continue;

    // Check if this CP2 has any CP1 children
    const cp1Children = await db
      .select({ id: points.id })
      .from(points)
      .where(
        and(
          eq(points.parentId, cp2.id),
          eq(points.pointClass, 'coarse'),
          eq(points.coarseLevel, 1),
        ),
      )
      .limit(1);

    // If CP2 has a summary but no CP1 children, it is an unfulfilled promise
    if (cp1Children.length === 0) {
      results.push({
        analysisType: 'unfulfilled_promise',
        payload: {
          cp2PointId: cp2.id,
          promise: cp2.summary.slice(0, 500),
          cp2Title: cp2.title,
          fulfilled: false,
        },
      });
    }
  }

  return results;
}

// ============================================================
// 3. PACING DOMINATION — 3+ blocks by one thread in same episode
// ============================================================

async function detectPacingDomination(sourceId: string): Promise<ProjectionResult[]> {
  // Count outline blocks per thread per episode (target point)
  const blockCounts = await db
    .select({
      targetPointId: outlineBlocks.targetPointId,
      threadId: outlineBlocks.threadId,
      blockCount: sql<number>`COUNT(*)`.as('block_count'),
    })
    .from(outlineBlocks)
    .where(
      and(
        eq(outlineBlocks.sourceId, sourceId),
        ne(outlineBlocks.status, 'suggested'),
      ),
    )
    .groupBy(outlineBlocks.targetPointId, outlineBlocks.threadId)
    .having(sql`COUNT(*) >= 3`);

  const results: ProjectionResult[] = [];

  for (const row of blockCounts) {
    // Lookup thread name for payload
    const [thread] = await db
      .select({ name: narrativeThreads.name })
      .from(narrativeThreads)
      .where(eq(narrativeThreads.id, row.threadId))
      .limit(1);

    results.push({
      analysisType: 'pacing_domination',
      payload: {
        episodePointId: row.targetPointId,
        dominantThreadId: row.threadId,
        dominantThreadName: thread?.name || 'Unknown',
        blockCount: Number(row.blockCount),
      },
    });
  }

  return results;
}

// ============================================================
// 4. THREAD CONVERGENCE — shared entities across threads in episode
// ============================================================

async function detectThreadConvergence(sourceId: string): Promise<ProjectionResult[]> {
  // Get all CP1 episodes
  const episodes = await db
    .select({ id: points.id })
    .from(points)
    .where(
      and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'coarse'),
        eq(points.coarseLevel, 1),
      ),
    );

  if (episodes.length === 0) return [];

  const results: ProjectionResult[] = [];

  for (const episode of episodes) {
    // Get GP1 scenes in this episode
    const scenes = await db
      .select({ id: points.id })
      .from(points)
      .where(
        and(
          eq(points.parentId, episode.id),
          eq(points.pointClass, 'grain'),
        ),
      );

    if (scenes.length === 0) continue;
    const sceneIds = scenes.map((s) => s.id);

    // Get thread → entity mapping for this episode's scenes
    const taggedScenes = await db
      .select({
        threadId: sceneTags.threadId,
        pointId: sceneTags.pointId,
      })
      .from(sceneTags)
      .where(inArray(sceneTags.pointId, sceneIds));

    if (taggedScenes.length === 0) continue;

    // Get entities per scene
    const presences = await db
      .select({
        pointId: sceneEntityPresence.pointId,
        entityId: sceneEntityPresence.entityId,
      })
      .from(sceneEntityPresence)
      .where(inArray(sceneEntityPresence.pointId, sceneIds));

    // Map thread -> set of entities
    const threadEntities = new Map<string, Set<string>>();
    const sceneToThreads = new Map<string, string[]>();

    for (const ts of taggedScenes) {
      if (!sceneToThreads.has(ts.pointId)) sceneToThreads.set(ts.pointId, []);
      sceneToThreads.get(ts.pointId)!.push(ts.threadId);
    }

    for (const p of presences) {
      const threadsForScene = sceneToThreads.get(p.pointId) || [];
      for (const tid of threadsForScene) {
        if (!threadEntities.has(tid)) threadEntities.set(tid, new Set());
        threadEntities.get(tid)!.add(p.entityId);
      }
    }

    // Find thread pairs that share entities
    const threadIds = [...threadEntities.keys()];
    for (let i = 0; i < threadIds.length; i++) {
      for (let j = i + 1; j < threadIds.length; j++) {
        const setA = threadEntities.get(threadIds[i])!;
        const setB = threadEntities.get(threadIds[j])!;
        const shared = [...setA].filter((e) => setB.has(e));

        if (shared.length > 0) {
          results.push({
            analysisType: 'thread_convergence',
            payload: {
              threadAId: threadIds[i],
              threadBId: threadIds[j],
              episodePointId: episode.id,
              sharedEntityIds: shared,
              sharedCount: shared.length,
            },
          });
        }
      }
    }
  }

  return results;
}
