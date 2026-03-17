/**
 * action-video.ts — Action Video generation service (◈SBD-VP)
 *
 * Generates on-demand video for GP3/Action frame components via Replicate API (◈SBD-REP).
 * The Action component's content IS the prompt — no transformation layer.
 * An optional beatShotImageUrl can be passed as a reference frame for the video model.
 *
 * Called from /src/routes/action-videos.ts.
 * image-generator.ts and /src/context_engine/ are NOT touched here (◈OTC-2).
 */

import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { actionVideos } from '../db/schema.js';
import { runPrediction } from './replicate-client.js';

const DEFAULT_VIDEO_MODEL = 'minimax/video-01';

export type ActionVideo = typeof actionVideos.$inferSelect;

/**
 * Create an actionVideo record, run Replicate prediction, and update the record
 * with the result. Returns the final record (complete or error).
 *
 * @param frameComponentId  ID of the GP3/Action frameComponent (prompt source)
 * @param actionText        The action component's content — used directly as the prompt
 * @param beatShotImageUrl  Optional reference image URL from a beatShot record
 * @param beatShotId        Optional FK to beatShots for record linkage
 * @param model             Optional Replicate model override
 */
export async function generateActionVideo(
  frameComponentId: string,
  actionText: string,
  beatShotImageUrl?: string,
  beatShotId?: string,
  model?: string,
): Promise<ActionVideo> {
  const modelId = model ?? DEFAULT_VIDEO_MODEL;

  // Create record in pending state
  const [record] = await db
    .insert(actionVideos)
    .values({
      frameComponentId,
      beatShotId: beatShotId ?? null,
      prompt: actionText,
      modelId,
      status: 'pending',
    })
    .returning();

  // Mark generating before Replicate call
  await db
    .update(actionVideos)
    .set({ status: 'generating' })
    .where(eq(actionVideos.id, record.id));

  try {
    const input: Record<string, unknown> = { prompt: actionText };
    if (beatShotImageUrl) {
      input.first_frame_image = beatShotImageUrl;
    }

    const result = await runPrediction(modelId, input);

    const videoUrl = Array.isArray(result.output)
      ? (result.output[0] ?? null)
      : typeof result.output === 'string'
        ? result.output
        : null;

    const durationSec =
      result.metrics?.predict_time != null ? String(result.metrics.predict_time) : null;

    if (result.status === 'succeeded' && videoUrl) {
      const [updated] = await db
        .update(actionVideos)
        .set({ status: 'complete', videoUrl, durationSec })
        .where(eq(actionVideos.id, record.id))
        .returning();
      return updated;
    }

    const [updated] = await db
      .update(actionVideos)
      .set({ status: 'error' })
      .where(eq(actionVideos.id, record.id))
      .returning();
    return updated;
  } catch (err) {
    await db
      .update(actionVideos)
      .set({ status: 'error' })
      .where(eq(actionVideos.id, record.id));
    throw err;
  }
}

/** Return all action videos for a given frameComponent. */
export async function getActionVideos(frameComponentId: string): Promise<ActionVideo[]> {
  return db.select().from(actionVideos).where(eq(actionVideos.frameComponentId, frameComponentId));
}

/** Delete an action video record by id. */
export async function deleteActionVideo(id: string): Promise<void> {
  await db.delete(actionVideos).where(eq(actionVideos.id, id));
}
