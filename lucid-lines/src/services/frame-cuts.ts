/**
 * frame-cuts.ts — Frame Cut generation service (◈SBD-FC)
 *
 * Frame cuts are camera-angle edits of a beat shot (◈SBD-BS) — not independent
 * images. The beat shot is the source image; frames are compositional variants
 * (angle, crop, framing) generated via Replicate img2img (◈SBD-REP).
 *
 * DO NOT modify src/services/image-generator.ts.
 * DO NOT touch /src/context_engine/ (◈OTC-2).
 */

import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { frameCuts, beatShots } from '../db/schema.js';
import { runPrediction } from './replicate-client.js';
import { uploadGeneratedImage } from './image-storage.js';

const DEFAULT_IMG2IMG_MODEL = 'stability-ai/stable-diffusion-img2img';

export type FrameCut = typeof frameCuts.$inferSelect;

/** Download file from URL and return as Buffer */
async function downloadBuffer(url: string): Promise<Buffer> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Failed to download from ${url}: ${res.status}`);
  return Buffer.from(await res.arrayBuffer());
}

/**
 * Generate a frame cut variant of a beat shot.
 * Fetches the beat shot's imageUrl as the source image, then calls Replicate
 * with an img2img model to produce the camera-angle variant.
 */
export async function generateFrameCut(
  beatShotId: string,
  framePointId: string | null,
  cameraDirection: string,
  model?: string,
): Promise<FrameCut> {
  // Fetch source beat shot — must have a completed imageUrl
  const [beatShot] = await db
    .select({ imageUrl: beatShots.imageUrl })
    .from(beatShots)
    .where(eq(beatShots.id, beatShotId))
    .limit(1);

  if (!beatShot) {
    throw new Error(`Beat shot not found: ${beatShotId}`);
  }
  if (!beatShot.imageUrl) {
    throw new Error(`Beat shot ${beatShotId} has no imageUrl — generate the beat shot first`);
  }

  const modelId = model ?? DEFAULT_IMG2IMG_MODEL;
  const prompt = `Camera direction: ${cameraDirection}. Apply this framing to the scene.`;

  // Insert record in pending state
  const [record] = await db
    .insert(frameCuts)
    .values({
      beatShotId,
      framePointId: framePointId ?? undefined,
      cameraDirection,
      prompt,
      status: 'pending',
    })
    .returning();

  // Mark generating before Replicate call
  await db
    .update(frameCuts)
    .set({ status: 'generating' })
    .where(eq(frameCuts.id, record.id));

  try {
    const result = await runPrediction(modelId, {
      image: beatShot.imageUrl,
      prompt,
    });

    const imageUrl = Array.isArray(result.output)
      ? result.output[0] ?? null
      : typeof result.output === 'string'
        ? result.output
        : null;

    if (result.status === 'succeeded' && imageUrl) {
      // Download from Replicate CDN and re-upload to Supabase for persistence
      const imageBuffer = await downloadBuffer(imageUrl);
      const persistentUrl = await uploadGeneratedImage(beatShotId, record.id, imageBuffer);
      const [updated] = await db
        .update(frameCuts)
        .set({ status: 'complete', imageUrl: persistentUrl })
        .where(eq(frameCuts.id, record.id))
        .returning();
      return updated;
    }

    const [updated] = await db
      .update(frameCuts)
      .set({ status: 'error' })
      .where(eq(frameCuts.id, record.id))
      .returning();
    return updated;
  } catch (err) {
    await db
      .update(frameCuts)
      .set({ status: 'error' })
      .where(eq(frameCuts.id, record.id));
    throw err;
  }
}

/** Return all frame cuts for a given beat shot. */
export async function getFrameCuts(beatShotId: string): Promise<FrameCut[]> {
  return db.select().from(frameCuts).where(eq(frameCuts.beatShotId, beatShotId));
}

/** Delete a frame cut record by id. */
export async function deleteFrameCut(id: string): Promise<void> {
  await db.delete(frameCuts).where(eq(frameCuts.id, id));
}
