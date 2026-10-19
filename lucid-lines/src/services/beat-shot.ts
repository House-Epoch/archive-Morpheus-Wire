/**
 * beat-shot.ts — Beat Shot generation service (◈SBD-BS)
 *
 * Generates on-demand images for GP2 beats via Replicate API (◈SBD-REP).
 * Called from /src/routes/beat-shots.ts when the user presses "Generate Beat Shot"
 * in Script View.
 *
 * image-generator.ts and /src/context_engine/ are NOT touched here.
 */

import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { beatShots } from '../db/schema.js';
import { runPrediction } from './replicate-client.js';
import { buildBeatShotPrompt, type BuildPromptParams } from './prompt-builder.js';
// analyzeGeneratedImage is now called on-demand via the /beat-shots/:id/analyze route
import { analyzeGeneratedImage } from './image-qa.js';

const DEFAULT_MODEL = 'black-forest-labs/flux-schnell';

export type BeatShot = typeof beatShots.$inferSelect;

/**
 * Create a beat shot record, run Replicate prediction, and update the record
 * with the result. Returns the final record (complete or error).
 *
 * @param pointId    FK to the points table (GP2 beat)
 * @param sourceId   FK to the sources table
 * @param prompt     Raw GP2 beat prose OR a pre-built image prompt.
 *                   If promptParams is supplied the value here is treated as
 *                   raw beat text and is run through buildBeatShotPrompt()
 *                   first.  If promptParams is omitted the string is used
 *                   directly, preserving backward-compatibility.
 * @param model      Replicate model id (defaults to flux-schnell)
 * @param promptParams  Optional enrichment params.  When provided, the prompt
 *                   argument is treated as raw beat prose and is processed by
 *                   buildBeatShotPrompt() before being sent to Replicate.
 *                   Callers that already hold a fully-formed prompt can omit
 *                   this argument to bypass the builder entirely.
 */
export async function generateBeatShot(
  pointId: string,
  sourceId: string,
  prompt: string,
  model?: string,
  promptParams?: Omit<BuildPromptParams, 'beatText' | 'pointId'>,
): Promise<BeatShot> {
  const modelId = model ?? DEFAULT_MODEL;

  // Run through the prompt builder when enrichment params are supplied.
  // When promptParams is absent the raw prompt string is used unchanged so
  // existing callers continue to work without modification.
  const finalPrompt: string = promptParams
    ? buildBeatShotPrompt({
        ...promptParams,
        beatText: prompt,
        pointId,
        mode: promptParams.mode ?? 'natural-language',
      })
    : prompt;

  // Create record in pending state
  const [record] = await db
    .insert(beatShots)
    .values({ pointId, sourceId, prompt: finalPrompt, modelId, status: 'pending' })
    .returning();

  // Mark generating before the Replicate call
  await db
    .update(beatShots)
    .set({ status: 'generating' })
    .where(eq(beatShots.id, record.id));

  try {
    const result = await runPrediction(modelId, { prompt: finalPrompt });

    const imageUrl = Array.isArray(result.output)
      ? result.output[0] ?? null
      : typeof result.output === 'string'
        ? result.output
        : null;

    if (result.status === 'succeeded' && imageUrl) {
      // Persist the complete record first so the UI gets the image immediately
      const [updated] = await db
        .update(beatShots)
        .set({ status: 'complete', imageUrl, replicateId: result.id })
        .where(eq(beatShots.id, record.id))
        .returning();

      // QA analysis is now triggered on-demand via POST /beat-shots/:id/analyze
      return updated;
    }

    const [updated] = await db
      .update(beatShots)
      .set({ status: 'error', replicateId: result.id })
      .where(eq(beatShots.id, record.id))
      .returning();
    return updated;
  } catch (err) {
    await db
      .update(beatShots)
      .set({ status: 'error' })
      .where(eq(beatShots.id, record.id));
    throw err;
  }
}

/** Return all beat shots for a given point (GP2 beat). */
export async function getBeatShot(pointId: string): Promise<BeatShot[]> {
  return db.select().from(beatShots).where(eq(beatShots.pointId, pointId));
}

/** Delete a beat shot record by id. */
export async function deleteBeatShot(id: string): Promise<void> {
  await db.delete(beatShots).where(eq(beatShots.id, id));
}
