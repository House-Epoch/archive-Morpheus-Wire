/**
 * Board Generator — storyboard frame generation pipeline.
 *
 * Generates storyboard images for grain points (GP1/GP2) using:
 *   - nano_banana_2: glyph-prompted with entity refs (max 3 image_input)
 *   - flux_2_pro: natural language with entity refs (max 8 input_images) + optional draft img2img
 *
 * Two entry points:
 *   generateBoardFrame()  — single point
 *   generateBoardRun()    — batch run for all points in a source
 */

import { eq, and, inArray } from 'drizzle-orm';
import { logger } from '../lib/logger.js';
import { db } from '../db/index.js';
import {
  points,
  sources,
  boardRuns,
} from '../db/schema.js';
import { buildBoardPrompt } from './board-prompt-builder.js';
import { resolveReferencesForPoint } from './reference-resolver.js';
import { callNanoBanana2, callFlux2Pro, type ReplicateResult } from './replicate.js';
import { loadImageAsDataUri } from './image-generator.js';
import { uploadReferenceImage } from './image-storage.js';

// ═══════════════════════════════════════════════════════════════════════
// TYPES
// ═══════════════════════════════════════════════════════════════════════

export type BoardModel = 'flux_2_pro' | 'nano_banana_2';
export type BoardMode = 'draft' | 'final' | 'regen';

export interface BoardGenOptions {
  model: BoardModel;
  mode: BoardMode;
  aspectRatio?: string;
}

export interface BoardFrameResult {
  success: boolean;
  imageUrl: string | null;
  error: string | null;
}

// ═══════════════════════════════════════════════════════════════════════
// generateBoardFrame — single point
// ═══════════════════════════════════════════════════════════════════════

export async function generateBoardFrame(
  pointId: string,
  options: BoardGenOptions,
): Promise<BoardFrameResult> {
  const { model, mode, aspectRatio = '16:9' } = options;

  try {
    // 1. Load point to get sourceId + projectId
    const [point] = await db
      .select()
      .from(points)
      .where(eq(points.id, pointId))
      .limit(1);
    if (!point) return { success: false, imageUrl: null, error: `Point not found: ${pointId}` };

    const [src] = await db
      .select({ projectId: sources.projectId })
      .from(sources)
      .where(eq(sources.id, point.sourceId))
      .limit(1);
    if (!src) return { success: false, imageUrl: null, error: `Source not found for point: ${pointId}` };

    const projectId = src.projectId;

    // 2. Build prompt
    const boardPrompt = await buildBoardPrompt(pointId);

    // 3. Resolve entity reference images
    const refs = await resolveReferencesForPoint(pointId);
    const refUrls = refs
      .filter((r) => r.source !== 'none' && r.imageUrl)
      .map((r) => r.imageUrl);

    // 4. Load reference images as data URIs
    const imageInputs: string[] = [];
    const maxRefs = model === 'flux_2_pro' ? 8 : 3;

    for (const url of refUrls.slice(0, maxRefs)) {
      try {
        const uri = await loadImageAsDataUri(url);
        imageInputs.push(uri);
      } catch {
        // Skip unreachable reference images
      }
    }

    // 5. If final mode and point has a draft image, load it as scene reference (img2img)
    if (mode === 'final' && point.draftImageUrl) {
      try {
        const draftUri = await loadImageAsDataUri(point.draftImageUrl);
        // For flux_2_pro, draft goes into input_images alongside entity refs
        // For nano_banana_2, draft goes into image_input alongside entity refs
        if (imageInputs.length < maxRefs) {
          imageInputs.unshift(draftUri); // Draft first as primary reference
        }
      } catch {
        // Draft image unavailable — proceed without it
      }
    }

    // 6. Call the appropriate model
    let result: ReplicateResult;

    if (model === 'nano_banana_2') {
      result = await callNanoBanana2(boardPrompt.prompt, imageInputs, aspectRatio);
    } else {
      // flux_2_pro
      result = await callFlux2Pro(boardPrompt.prompt, imageInputs, aspectRatio);
    }

    if (!result.success || !result.outputUrl) {
      return { success: false, imageUrl: null, error: result.error ?? 'No output URL returned' };
    }

    // 7. Download and upload to Supabase
    const imgResp = await fetch(result.outputUrl, { signal: AbortSignal.timeout(60_000) });
    if (!imgResp.ok) {
      return { success: false, imageUrl: null, error: `Failed to download generated image: HTTP ${imgResp.status}` };
    }

    const imgBuffer = Buffer.from(await imgResp.arrayBuffer());
    const mimeType = imgResp.headers.get('content-type') ?? 'image/png';
    const contextKey = `board_${pointId}`;
    const supabaseUrl = await uploadReferenceImage(point.sourceId, contextKey, imgBuffer, mimeType);

    // 8. Update point record
    const updateFields: Record<string, unknown> = {
      boardModel: model,
      boardGeneratedAt: new Date(),
    };

    if (mode === 'draft') {
      updateFields.draftImageUrl = supabaseUrl;
    } else {
      updateFields.boardImageUrl = supabaseUrl;
    }

    await db
      .update(points)
      .set(updateFields)
      .where(eq(points.id, pointId));

    return { success: true, imageUrl: supabaseUrl, error: null };
  } catch (err) {
    return {
      success: false,
      imageUrl: null,
      error: err instanceof Error ? err.message : String(err),
    };
  }
}

// ═══════════════════════════════════════════════════════════════════════
// generateBoardRun — batch run for a source
// ═══════════════════════════════════════════════════════════════════════

export async function generateBoardRun(runId: string): Promise<void> {
  // 1. Load the board_run record
  const [run] = await db
    .select()
    .from(boardRuns)
    .where(eq(boardRuns.id, runId))
    .limit(1);

  if (!run) throw new Error(`Board run not found: ${runId}`);

  // 2. Get all grain points for the source
  const config = (run.config ?? {}) as Record<string, unknown>;
  const grainLevels = Array.isArray(config.grainLevels)
    ? (config.grainLevels as number[])
    : [1, 2]; // Default: GP1 + GP2

  const grainPoints = await db
    .select({ id: points.id })
    .from(points)
    .where(
      and(
        eq(points.sourceId, run.sourceId),
        eq(points.pointClass, 'grain'),
        inArray(points.grainLevel, grainLevels),
      ),
    );

  // 3. Update run status to 'running'
  await db
    .update(boardRuns)
    .set({
      status: 'running',
      totalFrames: grainPoints.length,
      startedAt: new Date(),
    })
    .where(eq(boardRuns.id, runId));

  const options: BoardGenOptions = {
    model: run.model as BoardModel,
    mode: run.mode as BoardMode,
    aspectRatio: (config.aspectRatio as string) ?? '16:9',
  };

  let completedFrames = 0;
  let failedFrames = 0;

  // 4. Process each point sequentially (image gen is expensive)
  for (const gp of grainPoints) {
    const result = await generateBoardFrame(gp.id, options);

    if (result.success) {
      completedFrames++;
    } else {
      failedFrames++;
      logger.error({ pointId: gp.id, error: result.error }, '[BoardRun] Frame failed');
    }

    // Update progress
    await db
      .update(boardRuns)
      .set({ completedFrames, failedFrames })
      .where(eq(boardRuns.id, runId));
  }

  // 5. Mark run complete
  const finalStatus = failedFrames === grainPoints.length ? 'failed' : 'complete';

  await db
    .update(boardRuns)
    .set({
      status: finalStatus,
      completedAt: new Date(),
    })
    .where(eq(boardRuns.id, runId));

  logger.info(
    { runId, status: finalStatus, completedFrames, totalFrames: grainPoints.length, failedFrames },
    '[BoardRun] Run complete',
  );
}
