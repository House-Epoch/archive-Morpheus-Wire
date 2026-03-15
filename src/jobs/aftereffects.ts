/**
 * Pipeline Aftereffects — passive background tasks that fire after pipeline stages complete.
 *
 * These are fire-and-forget: they don't block pipeline completion and failures
 * are logged but never bubble up. Think of them as DB triggers at the app level.
 *
 * Current aftereffects:
 *   - summarizeUnsummarized(): Grok generates ≤30-token summaries for points missing them
 */

import { eq, and, isNull, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import { points } from '../db/schema.js';
import { chatJSON } from '../api/grok.js';

// ═══════════════════════════════════════════════════════════════════════
// POINT SUMMARIZER — batch Grok calls for ≤30-token summaries
// ═══════════════════════════════════════════════════════════════════════

const BATCH_SIZE = 15;

interface PointSummaryInput {
  id: string;
  title: string | null;
  prose: string | null;
  pointType: string | null;
  grainLevel: number | null;
}

interface SummaryResult {
  id: string;
  summary: string;
}

const SYSTEM_PROMPT = `You are a concise narrative summarizer. Given a list of scene/beat/frame descriptions from a screenplay or novel, produce a ≤30-token summary for each one.

Rules:
- Each summary must be ONE sentence, max 30 tokens
- Capture the core dramatic action or state change
- Use present tense
- No character counts, no metadata — just the narrative beat
- Return valid JSON: { "summaries": [{ "id": "...", "summary": "..." }, ...] }`;

/**
 * Fire-and-forget: find all points for a source that have no summary,
 * batch them to Grok, write summaries back to DB.
 *
 * Call this after pipeline completion — it won't throw, only logs errors.
 */
export async function summarizeUnsummarized(sourceId: string): Promise<void> {
  try {
    // Find points without summaries
    const unsummarized = await db
      .select({
        id: points.id,
        title: points.title,
        prose: points.prose,
        pointType: points.pointClass,
        grainLevel: points.grainLevel,
      })
      .from(points)
      .where(and(eq(points.sourceId, sourceId), isNull(points.summary)));

    if (unsummarized.length === 0) return;

    console.log(`[aftereffect:summarize] ${unsummarized.length} points need summaries for source ${sourceId}`);

    // Process in batches
    for (let i = 0; i < unsummarized.length; i += BATCH_SIZE) {
      const batch = unsummarized.slice(i, i + BATCH_SIZE);
      await summarizeBatch(batch);
    }

    console.log(`[aftereffect:summarize] Done — ${unsummarized.length} summaries written`);
  } catch (err) {
    console.error('[aftereffect:summarize] Failed (non-blocking):', err);
  }
}

async function summarizeBatch(batch: PointSummaryInput[]): Promise<void> {
  // Build the user prompt with point data
  const pointList = batch.map((p, idx) => {
    const text = p.prose
      ? p.prose.slice(0, 300) // cap input to save tokens
      : p.title ?? '(untitled)';
    const level = p.grainLevel === 1 ? 'Scene' : p.grainLevel === 2 ? 'Beat' : 'Frame';
    return `${idx + 1}. [${level}] id="${p.id}"\n${text}`;
  }).join('\n\n');

  const userPrompt = `Summarize each of these ${batch.length} narrative points in ≤30 tokens each:\n\n${pointList}`;

  try {
    const { data } = await chatJSON<{ summaries: SummaryResult[] }>(
      SYSTEM_PROMPT,
      userPrompt,
      { temperature: 0.2, maxTokens: 1024 },
    );

    if (!data.summaries || !Array.isArray(data.summaries)) {
      console.warn('[aftereffect:summarize] Unexpected response shape, skipping batch');
      return;
    }

    // Write summaries back to DB
    for (const result of data.summaries) {
      if (!result.id || !result.summary) continue;
      await db
        .update(points)
        .set({ summary: result.summary.slice(0, 500) })
        .where(eq(points.id, result.id));
    }
  } catch (err) {
    console.error(`[aftereffect:summarize] Batch failed (${batch.length} points):`, err);
  }
}

// ═══════════════════════════════════════════════════════════════════════
// AFTEREFFECT RUNNER — call after pipeline completion
// ═══════════════════════════════════════════════════════════════════════

/**
 * Run all aftereffects for a source. Fire-and-forget — never throws.
 * Call this at the end of pipeline stages that create/update points.
 */
export function runAftereffects(sourceId: string): void {
  // Intentionally not awaited — runs in background
  summarizeUnsummarized(sourceId).catch((err) => {
    console.error('[aftereffects] Uncaught error:', err);
  });
}
