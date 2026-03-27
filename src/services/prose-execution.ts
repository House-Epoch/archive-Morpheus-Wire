/**
 * PROSE EXECUTION PIPELINE
 *
 * Three execution paths from outline blocks to prose:
 *
 * PATH A - LITE LLM (default for outline blocks):
 *   The Chronograph anchor provides enough structural context that Grok
 *   can expand an outline block into prose.
 *
 * PATH B - HEAVY LLM (Shift+Click):
 *   Same flow but uses Claude Opus 4.6 for higher narrative quality
 *   or complex character voice work.
 *
 * PATH C - MANUAL WRITING:
 *   Script View opens with empty scene. Outline block text appears
 *   as faded watermark/ghost text for reference.
 */

import { and, eq, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import { narrativeThreads, points } from '../db/schema.js';
import { outlineBlocks } from '../db/schema-v2.js';
import {
  assembleNarrativeContextPacket,
} from './context-packets.js';
import { routeModel, Operation } from './model-router.js';
import {
  buildExecutionPrompt,
  type ExecutionPromptContext,
} from './prose-prompt-builder.js';

export interface ExecutionContext extends ExecutionPromptContext {}

export interface ExecutionResult {
  prose: string;
  model: string;
  provider: 'anthropic' | 'xai';
  tokensUsed?: number;
}

export async function assembleContext(blockId: string): Promise<ExecutionContext> {
  const [anchor] = await db
    .select()
    .from(outlineBlocks)
    .where(eq(outlineBlocks.id, blockId))
    .limit(1);

  if (!anchor) throw new Error(`Outline block ${blockId} not found`);

  const sameThreadBlocks = await db
    .select({
      id: outlineBlocks.id,
      blockText: outlineBlocks.blockText,
      targetPointId: outlineBlocks.targetPointId,
      sortOrder: outlineBlocks.sortOrder,
    })
    .from(outlineBlocks)
    .where(and(
      eq(outlineBlocks.threadId, anchor.threadId),
      eq(outlineBlocks.status, 'outline'),
    ));

  const pointIds = [...new Set(sameThreadBlocks.map((block) => block.targetPointId))];
  const relatedPoints = pointIds.length > 0
    ? await db
        .select({ id: points.id, ordinal: points.ordinal, title: points.title })
        .from(points)
        .where(inArray(points.id, pointIds))
    : [];

  const pointOrdinalMap = new Map(relatedPoints.map((point) => [point.id, point.ordinal ?? 0]));
  const pointTitleMap = new Map(relatedPoints.map((point) => [point.id, point.title ?? '']));
  const anchorOrdinal = pointOrdinalMap.get(anchor.targetPointId) ?? 0;

  const adjacentBlocks = sameThreadBlocks
    .filter((block) => block.id !== anchor.id)
    .map((block) => ({
      blockText: block.blockText,
      position: (pointOrdinalMap.get(block.targetPointId) ?? 0) < anchorOrdinal
        ? 'before' as const
        : 'after' as const,
      episodeTitle: pointTitleMap.get(block.targetPointId),
    }))
    .sort((left, right) => {
      if (left.position === 'before' && right.position === 'before') return -1;
      if (left.position === 'after' && right.position === 'after') return 1;
      return left.position === 'before' ? -1 : 1;
    })
    .slice(0, 4);

  const parallelBlockRows = await db
    .select({
      blockText: outlineBlocks.blockText,
      threadId: outlineBlocks.threadId,
    })
    .from(outlineBlocks)
    .where(eq(outlineBlocks.targetPointId, anchor.targetPointId));

  const parallelThreadIds = [...new Set(parallelBlockRows.map((block) => block.threadId))];
  const parallelThreads = parallelThreadIds.length > 0
    ? await db
        .select({
          id: narrativeThreads.id,
          name: narrativeThreads.name,
          color: narrativeThreads.color,
        })
        .from(narrativeThreads)
        .where(inArray(narrativeThreads.id, parallelThreadIds))
    : [];
  const threadMeta = new Map(parallelThreads.map((thread) => [thread.id, thread]));

  const parallelBlocks = parallelBlockRows
    .filter((block) => block.threadId !== anchor.threadId)
    .map((block) => ({
      blockText: block.blockText,
      threadName: threadMeta.get(block.threadId)?.name ?? 'Thread',
      threadColor: threadMeta.get(block.threadId)?.color ?? '',
    }));

  const contextPacket = await assembleNarrativeContextPacket({
    pointId: anchor.targetPointId,
    focusThreadId: anchor.threadId,
  });

  return {
    anchor: {
      id: anchor.id,
      blockText: anchor.blockText,
      threadId: anchor.threadId,
      targetPointId: anchor.targetPointId,
    },
    adjacentBlocks,
    parallelBlocks,
    contextPacket,
  };
}

export async function executeProse(
  blockId: string,
  forceHeavy: boolean = false,
): Promise<ExecutionResult> {
  const context = await assembleContext(blockId);
  const { provider, model } = routeModel(
    Operation.PROSE_FROM_OUTLINE,
    { forceHeavy },
  );
  const prompt = buildExecutionPrompt(context);

  const prose = provider === 'xai'
    ? await callGrok(model, prompt)
    : await callAnthropic(model, prompt);

  return { prose, model, provider };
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

  const textBlock = response.content.find((block) => block.type === 'text');
  return textBlock?.text || '';
}
