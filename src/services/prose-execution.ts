/**
 * PROSE EXECUTION PIPELINE
 *
 * Three execution paths from outline blocks to prose:
 *
 * PATH A — LITE LLM (default for outline blocks):
 *   The Chronograph anchor provides enough structural context that Grok
 *   can expand an outline block into prose.
 *   Flow: outline block text + adjacent thread blocks + parallel blocks
 *   + context chain + style anchor → Grok → Staging Area
 *
 * PATH B — HEAVY LLM (Shift+Click):
 *   Same flow but uses Claude Opus 4.6 for higher narrative quality
 *   or complex character voice work.
 *
 * PATH C — MANUAL WRITING:
 *   Script View opens with empty scene. Outline block text appears
 *   as faded watermark/ghost text for reference.
 *
 * Context Assembly:
 * 1. The outline block's text (the anchor)
 * 2. Adjacent outline blocks from SAME thread (before/after episodes)
 * 3. Other thread blocks at SAME episode column (parallel storylines)
 * 4. Context chain (CP3→CP2→CP1 summaries)
 * 5. Style anchor: last 3-5 user-written beats for tone matching
 */

import { routeModel, Operation } from './model-router.js';
import { db } from '../db/index.js';
import { eq, and, inArray, asc, desc } from 'drizzle-orm';
import { points } from '../db/schema.js';
import { outlineBlocks, beats } from '../db/schema-v2.js';

// ============================================================
// TYPES
// ============================================================

export interface ExecutionContext {
  /** The anchor outline block */
  anchor: {
    id: string;
    blockText: string;
    threadId: string;
    targetPointId: string;
  };
  /** Adjacent blocks from the same thread (previous/next episodes) */
  adjacentBlocks: Array<{
    blockText: string;
    position: 'before' | 'after';
    episodeTitle?: string;
  }>;
  /** Parallel blocks at the same episode from other threads */
  parallelBlocks: Array<{
    blockText: string;
    threadName: string;
    threadColor: string;
  }>;
  /** Context chain summaries (CP3 → CP2 → CP1) */
  contextChain: {
    seriesSummary?: string;
    seasonSummary?: string;
    episodeSummary?: string;
  };
  /** Style anchor: recent user-written beats for tone matching */
  styleAnchor: string[];
}

export interface ExecutionResult {
  prose: string;
  model: string;
  provider: 'anthropic' | 'xai';
  tokensUsed?: number;
}

// ============================================================
// CONTEXT ASSEMBLY
// ============================================================

/**
 * Assemble the full context payload for prose execution.
 * This is the key architectural insight: good structure makes cheap execution viable.
 */
export async function assembleContext(blockId: string): Promise<ExecutionContext> {
  // 1. Load the anchor block
  const [anchor] = await db
    .select()
    .from(outlineBlocks)
    .where(eq(outlineBlocks.id, blockId))
    .limit(1);

  if (!anchor) throw new Error(`Outline block ${blockId} not found`);

  // 2. Load adjacent blocks from same thread (sorted by target point ordinal)
  const sameThreadBlocks = await db
    .select({
      id: outlineBlocks.id,
      blockText: outlineBlocks.blockText,
      targetPointId: outlineBlocks.targetPointId,
      sortOrder: outlineBlocks.sortOrder,
    })
    .from(outlineBlocks)
    .where(
      and(
        eq(outlineBlocks.threadId, anchor.threadId),
        eq(outlineBlocks.status, 'outline'),
      )
    );

  // Load point ordinals to determine before/after
  const pointIds = [...new Set(sameThreadBlocks.map(b => b.targetPointId))];
  const relatedPoints = pointIds.length > 0
    ? await db
        .select({ id: points.id, ordinal: points.ordinal, title: points.title })
        .from(points)
        .where(inArray(points.id, pointIds))
    : [];

  const pointOrdinalMap = new Map(relatedPoints.map(p => [p.id, p.ordinal ?? 0]));
  const pointTitleMap = new Map(relatedPoints.map(p => [p.id, p.title ?? '']));
  const anchorOrdinal = pointOrdinalMap.get(anchor.targetPointId) ?? 0;

  const adjacentBlocks = sameThreadBlocks
    .filter(b => b.id !== anchor.id)
    .map(b => ({
      blockText: b.blockText,
      position: (pointOrdinalMap.get(b.targetPointId) ?? 0) < anchorOrdinal
        ? 'before' as const
        : 'after' as const,
      episodeTitle: pointTitleMap.get(b.targetPointId),
    }))
    .sort((a, b) => {
      // Before blocks in reverse order (closest first), after blocks in order
      if (a.position === 'before' && b.position === 'before') return -1;
      if (a.position === 'after' && b.position === 'after') return 1;
      return a.position === 'before' ? -1 : 1;
    })
    .slice(0, 4); // Max 2 before + 2 after

  // 3. Load parallel blocks at the same episode from other threads
  const parallelBlockRows = await db
    .select({
      blockText: outlineBlocks.blockText,
      threadId: outlineBlocks.threadId,
    })
    .from(outlineBlocks)
    .where(
      and(
        eq(outlineBlocks.targetPointId, anchor.targetPointId),
      )
    );

  const parallelBlocks = parallelBlockRows
    .filter(b => b.threadId !== anchor.threadId)
    .map(b => ({
      blockText: b.blockText,
      threadName: '', // TODO: resolve from threads table
      threadColor: '',
    }));

  // 4. Context chain — load CP1 → CP2 → CP3 summaries
  const contextChain = await loadContextChain(anchor.targetPointId);

  // 5. Style anchor — last 3-5 user-written beats from this thread
  const styleAnchor = await loadStyleAnchor(anchor.threadId, anchor.targetPointId);

  return {
    anchor: {
      id: anchor.id,
      blockText: anchor.blockText,
      threadId: anchor.threadId,
      targetPointId: anchor.targetPointId,
    },
    adjacentBlocks,
    parallelBlocks,
    contextChain,
    styleAnchor,
  };
}

// ============================================================
// PROSE EXECUTION
// ============================================================

/**
 * Execute prose generation from an outline block.
 *
 * @param blockId - The outline block to expand
 * @param forceHeavy - Whether to use Heavy LLM (Shift+Click override)
 * @returns Generated prose and metadata
 */
export async function executeProse(
  blockId: string,
  forceHeavy: boolean = false,
): Promise<ExecutionResult> {
  // 1. Assemble context
  const context = await assembleContext(blockId);

  // 2. Route to correct model
  const { provider, model } = routeModel(
    Operation.PROSE_FROM_OUTLINE,
    { forceHeavy },
  );

  // 3. Build the prompt
  const prompt = buildExecutionPrompt(context);

  // 4. Call LLM
  let prose: string;
  if (provider === 'xai') {
    prose = await callGrok(model, prompt);
  } else {
    prose = await callAnthropic(model, prompt);
  }

  return { prose, model, provider };
}

// ============================================================
// PROMPT BUILDER
// ============================================================

function buildExecutionPrompt(context: ExecutionContext): string {
  const sections: string[] = [];

  // Context chain (broadest → narrowest)
  if (context.contextChain.seriesSummary) {
    sections.push(`SERIES CONTEXT:\n${context.contextChain.seriesSummary}`);
  }
  if (context.contextChain.seasonSummary) {
    sections.push(`SEASON CONTEXT:\n${context.contextChain.seasonSummary}`);
  }
  if (context.contextChain.episodeSummary) {
    sections.push(`EPISODE CONTEXT:\n${context.contextChain.episodeSummary}`);
  }

  // Adjacent thread blocks (narrative momentum)
  const beforeBlocks = context.adjacentBlocks.filter(b => b.position === 'before');
  const afterBlocks = context.adjacentBlocks.filter(b => b.position === 'after');

  if (beforeBlocks.length > 0) {
    sections.push(`PREVIOUS THREAD PROGRESS:\n${beforeBlocks.map(b =>
      `[${b.episodeTitle || 'Previous'}] ${b.blockText}`
    ).join('\n')}`);
  }

  if (afterBlocks.length > 0) {
    sections.push(`UPCOMING THREAD DIRECTION:\n${afterBlocks.map(b =>
      `[${b.episodeTitle || 'Next'}] ${b.blockText}`
    ).join('\n')}`);
  }

  // Parallel blocks (what else is happening in this episode)
  if (context.parallelBlocks.length > 0) {
    sections.push(`PARALLEL STORYLINES IN THIS EPISODE:\n${context.parallelBlocks.map(b =>
      `[${b.threadName || 'Thread'}] ${b.blockText}`
    ).join('\n')}`);
  }

  // Style anchor
  if (context.styleAnchor.length > 0) {
    sections.push(`WRITING STYLE REFERENCE (match this tone):\n${context.styleAnchor.join('\n')}`);
  }

  // The anchor (main instruction)
  sections.push(`OUTLINE TO EXPAND:\n${context.anchor.blockText}`);

  return `You are expanding an outline block into narrative prose for a story.

${sections.join('\n\n---\n\n')}

---

Write the full prose scene based on the outline above. Match the writing style of the reference samples.
Include character actions, dialogue, and sensory details.
The prose should be vivid, specific, and advance the narrative naturally.
Do not include meta-commentary or notes — output only the prose scene.`;
}

// ============================================================
// HELPERS
// ============================================================

async function loadContextChain(targetPointId: string): Promise<{
  seriesSummary?: string;
  seasonSummary?: string;
  episodeSummary?: string;
}> {
  try {
    // Walk up the point hierarchy: GP1 → CP1 → CP2 → CP3
    const [cp1] = await db
      .select({ id: points.id, summary: points.summary, parentId: points.parentId })
      .from(points)
      .where(eq(points.id, targetPointId))
      .limit(1);

    if (!cp1) return {};

    const result: { seriesSummary?: string; seasonSummary?: string; episodeSummary?: string } = {};
    result.episodeSummary = cp1.summary ?? undefined;

    if (cp1.parentId) {
      const [cp2] = await db
        .select({ id: points.id, summary: points.summary, parentId: points.parentId })
        .from(points)
        .where(eq(points.id, cp1.parentId))
        .limit(1);

      if (cp2) {
        result.seasonSummary = cp2.summary ?? undefined;

        if (cp2.parentId) {
          const [cp3] = await db
            .select({ summary: points.summary })
            .from(points)
            .where(eq(points.id, cp2.parentId))
            .limit(1);

          if (cp3) {
            result.seriesSummary = cp3.summary ?? undefined;
          }
        }
      }
    }

    return result;
  } catch {
    return {};
  }
}

async function loadStyleAnchor(threadId: string, targetPointId: string): Promise<string[]> {
  try {
    // Get recent user-written beats from this thread's scenes
    const recentBeats = await db
      .select({ proseSpan: beats.proseSpan })
      .from(beats)
      .where(
        and(
          eq(beats.beatOrigin, 'user'),
          eq(beats.isConfirmed, true),
        )
      )
      .orderBy(desc(beats.createdAt))
      .limit(5);

    return recentBeats
      .map(b => b.proseSpan)
      .filter((s): s is string => !!s);
  } catch {
    return [];
  }
}

// ============================================================
// LLM CALLERS
// ============================================================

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
      temperature: 0.7,
      max_tokens: 4000,
    }),
  });

  if (!response.ok) throw new Error(`Grok error: ${response.status}`);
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
    max_tokens: 4000,
    messages: [{ role: 'user', content: prompt }],
  });

  const textBlock = response.content.find(b => b.type === 'text');
  return textBlock?.text || '';
}
