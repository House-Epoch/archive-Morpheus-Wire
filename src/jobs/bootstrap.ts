import type { Job as BullJob } from 'bullmq';
import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { jobs } from '../db/schema.js';
import type { BootstrapStage } from '../types/index.js';

interface BootstrapData {
  sourceId: string;
  jobId: string;
  projectId: string;
}

const STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'ingest', weight: 10 },
  { name: 'extract_entities', weight: 25 },
  { name: 'extract_points', weight: 25 },
  { name: 'world_context', weight: 15 },
  { name: 'threading', weight: 15 },
  { name: 'glyphing', weight: 10 },
];

async function updateJobProgress(
  jobId: string,
  progress: number,
  stage: BootstrapStage,
): Promise<void> {
  await db
    .update(jobs)
    .set({
      progress,
      result: { stage, message: `Running ${stage}...` },
      updatedAt: new Date(),
    })
    .where(eq(jobs.id, jobId));
}

export async function handleBootstrap(bullJob: BullJob<BootstrapData>): Promise<void> {
  const { sourceId, jobId, projectId } = bullJob.data;

  console.log(`[Bootstrap] Starting pipeline for source=${sourceId}, job=${jobId}`);

  await db
    .update(jobs)
    .set({ status: 'running', updatedAt: new Date() })
    .where(eq(jobs.id, jobId));

  let cumulativeProgress = 0;

  try {
    for (const stage of STAGES) {
      await updateJobProgress(jobId, cumulativeProgress, stage.name);
      await bullJob.updateProgress(cumulativeProgress);

      // --- Placeholder: each stage will be implemented in the next phase ---
      // For now, simulate work with a brief delay
      await new Promise((resolve) => setTimeout(resolve, 500));

      console.log(`[Bootstrap] Stage "${stage.name}" complete for source=${sourceId}`);
      cumulativeProgress += stage.weight;
    }

    // Mark complete
    await db
      .update(jobs)
      .set({
        status: 'completed',
        progress: 100,
        result: { stage: 'complete', message: 'Bootstrap pipeline finished' },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    await bullJob.updateProgress(100);
    console.log(`[Bootstrap] Pipeline complete for source=${sourceId}`);
  } catch (err) {
    const errorMessage = err instanceof Error ? err.message : String(err);

    await db
      .update(jobs)
      .set({
        status: 'failed',
        error: errorMessage,
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    throw err;
  }
}
