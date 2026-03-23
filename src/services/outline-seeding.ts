/**
 * OUTLINE SEEDING SERVICE (Master Spec §26)
 *
 * When story-projection detects a thread_gap, this service auto-creates
 * suggested outline blocks to fill the gap.
 *
 * Suggested blocks:
 *   - status = 'suggested' (dashed/translucent card on Chronograph)
 *   - linked back to the projectionResult that spawned them
 *   - Writer can accept (converts to 'outline') or dismiss
 *
 * Uses Lite LLM (Grok) to generate blockText suggestions.
 */

import { eq, and, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  outlineBlocks,
  narrativeThreads,
  points,
} from '../db/schema.js';
import { projectionResults } from '../db/schema-v2.js';
import { routeModel, Operation } from './model-router.js';

// ============================================================
// TYPES
// ============================================================

export interface SeededBlock {
  projectionResultId: string;
  outlineBlockId: string;
  threadId: string;
  targetPointId: string;
  blockText: string;
}

export interface SeedingRunResult {
  sourceId: string;
  seededCount: number;
  blocks: SeededBlock[];
}

// ============================================================
// MAIN ENTRY POINT
// ============================================================

/**
 * For all thread_gap projection results in a source, generate
 * suggested outline blocks to fill the gaps.
 */
export async function runOutlineSeeding(sourceId: string): Promise<SeedingRunResult> {
  // 1. Get all non-dismissed thread_gap results that haven't already seeded a block
  const gapResults = await db
    .select()
    .from(projectionResults)
    .where(
      and(
        eq(projectionResults.sourceId, sourceId),
        eq(projectionResults.analysisType, 'thread_gap'),
        eq(projectionResults.isDismissed, false),
      ),
    );

  // Filter out results that already have a seeded block
  const unseeded = gapResults.filter((r) => !r.seededBlockId);

  if (unseeded.length === 0) {
    return { sourceId, seededCount: 0, blocks: [] };
  }

  const { provider, model } = routeModel(Operation.OUTLINE_SEEDING);
  const seededBlocks: SeededBlock[] = [];

  for (const gapResult of unseeded) {
    try {
      const payload = gapResult.payload as Record<string, any>;
      const { threadId, gapStartPointId, gapEndPointId } = payload;

      if (!threadId || !gapStartPointId) continue;

      // Get thread info for context
      const [thread] = await db
        .select({ name: narrativeThreads.name, description: narrativeThreads.description })
        .from(narrativeThreads)
        .where(eq(narrativeThreads.id, threadId))
        .limit(1);

      if (!thread) continue;

      // Get the gap episodes (points between gapStart and gapEnd)
      const gapEpisodes = await getGapEpisodes(sourceId, gapStartPointId, gapEndPointId);
      if (gapEpisodes.length === 0) continue;

      // Get surrounding context — blocks before and after the gap
      const surroundingContext = await getSurroundingContext(threadId, sourceId, gapStartPointId, gapEndPointId);

      // Generate a suggested block for the first gap episode
      // (seeding one block per gap, not flooding)
      const targetEpisode = gapEpisodes[0];
      const prompt = buildSeedPrompt(
        thread.name,
        thread.description,
        targetEpisode.title,
        surroundingContext,
      );

      const rawResponse = await callLLM(provider, model, prompt);
      const blockText = parseSeedResponse(rawResponse);

      if (!blockText) continue;

      // Insert the suggested outline block
      const [newBlock] = await db
        .insert(outlineBlocks)
        .values({
          threadId,
          targetPointId: targetEpisode.id,
          blockText,
          tensionTarget: 0.5,
          sortOrder: 0,
          status: 'suggested',
          projectionResultId: gapResult.id,
          sourceId,
        })
        .returning({ id: outlineBlocks.id });

      // Link the projection result back to the seeded block
      await db
        .update(projectionResults)
        .set({ seededBlockId: newBlock.id })
        .where(eq(projectionResults.id, gapResult.id));

      seededBlocks.push({
        projectionResultId: gapResult.id,
        outlineBlockId: newBlock.id,
        threadId,
        targetPointId: targetEpisode.id,
        blockText,
      });
    } catch (err) {
      console.error(`[OutlineSeeding] Failed for gap result ${gapResult.id}:`, err);
    }
  }

  return {
    sourceId,
    seededCount: seededBlocks.length,
    blocks: seededBlocks,
  };
}

// ============================================================
// ACCEPT / DISMISS
// ============================================================

/**
 * Accept a suggested block — converts status from 'suggested' to 'outline'.
 */
export async function acceptSuggestedBlock(blockId: string): Promise<void> {
  await db
    .update(outlineBlocks)
    .set({
      status: 'outline',
      projectionResultId: null,
      updatedAt: new Date(),
    })
    .where(
      and(
        eq(outlineBlocks.id, blockId),
        eq(outlineBlocks.status, 'suggested'),
      ),
    );
}

/**
 * Dismiss a projection result. Also deletes the seeded block if one exists.
 */
export async function dismissProjectionResult(resultId: string): Promise<void> {
  // Get the result to find linked block
  const [result] = await db
    .select({ seededBlockId: projectionResults.seededBlockId })
    .from(projectionResults)
    .where(eq(projectionResults.id, resultId))
    .limit(1);

  // Delete seeded block if it exists and is still suggested
  if (result?.seededBlockId) {
    await db
      .delete(outlineBlocks)
      .where(
        and(
          eq(outlineBlocks.id, result.seededBlockId),
          eq(outlineBlocks.status, 'suggested'),
        ),
      );
  }

  // Mark result as dismissed
  await db
    .update(projectionResults)
    .set({ isDismissed: true, seededBlockId: null })
    .where(eq(projectionResults.id, resultId));
}

// ============================================================
// HELPERS
// ============================================================

async function getGapEpisodes(
  sourceId: string,
  gapStartPointId: string,
  gapEndPointId: string,
): Promise<{ id: string; title: string | null; ordinal: number | null }[]> {
  // Get ordinals for the gap boundaries
  const [startPoint] = await db
    .select({ ordinal: points.ordinal })
    .from(points)
    .where(eq(points.id, gapStartPointId))
    .limit(1);

  const [endPoint] = await db
    .select({ ordinal: points.ordinal })
    .from(points)
    .where(eq(points.id, gapEndPointId))
    .limit(1);

  if (!startPoint?.ordinal || !endPoint?.ordinal) return [];

  // Get all CP1 episodes in the gap range
  const episodes = await db
    .select({ id: points.id, title: points.title, ordinal: points.ordinal })
    .from(points)
    .where(
      and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'coarse'),
        eq(points.coarseLevel, 1),
      ),
    )
    .orderBy(points.ordinal);

  return episodes.filter(
    (ep) =>
      ep.ordinal != null &&
      ep.ordinal >= startPoint.ordinal! &&
      ep.ordinal <= endPoint.ordinal!,
  );
}

async function getSurroundingContext(
  threadId: string,
  sourceId: string,
  gapStartPointId: string,
  gapEndPointId: string,
): Promise<string> {
  // Get the outline blocks for this thread, ordered by target point ordinal
  const blocks = await db
    .select({
      blockText: outlineBlocks.blockText,
      targetPointId: outlineBlocks.targetPointId,
      status: outlineBlocks.status,
    })
    .from(outlineBlocks)
    .where(
      and(
        eq(outlineBlocks.threadId, threadId),
        eq(outlineBlocks.sourceId, sourceId),
      ),
    );

  if (blocks.length === 0) return 'No existing blocks for this thread.';

  // Get point ordinals for sorting
  const pointIds = blocks.map((b) => b.targetPointId);
  const pointInfo = await db
    .select({ id: points.id, ordinal: points.ordinal, title: points.title })
    .from(points)
    .where(inArray(points.id, pointIds));

  const ordinalMap = new Map(pointInfo.map((p) => [p.id, p]));

  const sorted = blocks
    .map((b) => ({
      ...b,
      ordinal: ordinalMap.get(b.targetPointId)?.ordinal ?? 0,
      episodeTitle: ordinalMap.get(b.targetPointId)?.title ?? 'Unknown',
    }))
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0));

  return sorted
    .map((b) => `[EP${b.ordinal} - ${b.episodeTitle}] (${b.status}): ${b.blockText.slice(0, 200)}`)
    .join('\n');
}

// ============================================================
// PROMPT BUILDER
// ============================================================

function buildSeedPrompt(
  threadName: string,
  threadDescription: string | null,
  episodeTitle: string | null,
  surroundingContext: string,
): string {
  return `You are a story outliner. A narrative thread has a gap (missing coverage) at an episode. Generate a brief outline block suggestion to fill this gap.

THREAD: "${threadName}"
${threadDescription ? `DESCRIPTION: ${threadDescription}` : ''}
TARGET EPISODE: ${episodeTitle || 'Untitled Episode'}

EXISTING BLOCKS FOR THIS THREAD (for continuity):
${surroundingContext.slice(0, 3000)}

Write a concise 1-3 sentence outline describing what could happen for this thread at this episode. The suggestion should:
- Maintain continuity with surrounding blocks
- Advance the thread's narrative arc
- Be specific enough to be useful but flexible enough for the writer to adapt

Respond with ONLY the outline text, no JSON wrapper or extra formatting.`;
}

// ============================================================
// RESPONSE PARSER
// ============================================================

function parseSeedResponse(response: string): string | null {
  const text = response.trim();
  if (!text || text.length < 10) return null;
  // Strip any accidental JSON wrapping
  if (text.startsWith('{') || text.startsWith('"')) {
    try {
      const parsed = JSON.parse(text);
      if (typeof parsed === 'string') return parsed;
      if (parsed.blockText) return String(parsed.blockText);
      if (parsed.text) return String(parsed.text);
    } catch {
      // Not JSON, use as-is
    }
  }
  return text.slice(0, 1000);
}

// ============================================================
// LLM CALLERS
// ============================================================

async function callLLM(
  provider: 'anthropic' | 'xai',
  model: string,
  prompt: string,
): Promise<string> {
  if (provider === 'xai') {
    return callGrok(model, prompt);
  }
  return callAnthropic(model, prompt);
}

async function callGrok(model: string, prompt: string): Promise<string> {
  const apiKey = process.env.XAI_API_KEY || process.env.GROK_API_KEY;
  if (!apiKey) throw new Error('XAI_API_KEY not configured');

  const response = await fetch('https://api.x.ai/v1/chat/completions', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      model,
      messages: [{ role: 'user', content: prompt }],
      temperature: 0.5,
      max_tokens: 500,
    }),
  });

  if (!response.ok) {
    throw new Error(`Grok API error: ${response.status} ${response.statusText}`);
  }

  const data = await response.json() as any;
  return data.choices?.[0]?.message?.content || '';
}

async function callAnthropic(model: string, prompt: string): Promise<string> {
  const apiKey = process.env.ANTHROPIC_API_KEY;
  if (!apiKey) throw new Error('ANTHROPIC_API_KEY not configured');

  const Anthropic = (await import('@anthropic-ai/sdk')).default;
  const client = new Anthropic({ apiKey });

  const response = await client.messages.create({
    model,
    max_tokens: 500,
    messages: [{ role: 'user', content: prompt }],
  });

  const block = response.content[0];
  return block.type === 'text' ? block.text : '';
}
