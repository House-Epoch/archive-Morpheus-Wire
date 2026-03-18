/**
 * Board Generation Worker — BullMQ worker for storyboard image generation.
 *
 * Queue: 'board-generation' (suffixed with -dev in non-production)
 * Job types:
 *   'board-run'    — generates all frames for a board_runs record
 *   'board-export' — exports boards to webp/png_zip/jpeg_zip/pdf/mp4
 *
 * Concurrency: 1 (image generation is expensive and rate-limited)
 */

import { Queue, Worker, type Job as BullJob } from 'bullmq';
import { logger } from '../lib/logger.js';
import { eq } from 'drizzle-orm';
import { generateBoardRun, generateBoardFrame } from '../services/board-generator.js';
import { exportBoards } from '../services/board-export.js';
import { db } from '../db/index.js';
import { jobs } from '../db/schema.js';

function getRedisOpts() {
  const url = process.env.REDIS_URL || 'redis://localhost:6379';
  const parsed = new URL(url);
  return {
    host: parsed.hostname,
    port: parseInt(parsed.port || '6379', 10),
    password: parsed.password || undefined,
    maxRetriesPerRequest: null,
  };
}

export const BOARD_QUEUE = process.env.NODE_ENV === 'production' ? 'board-generation' : 'board-generation-dev';

let boardQueue: Queue | null = null;
let boardWorker: Worker | null = null;

export function getBoardQueue(): Queue {
  if (!boardQueue) {
    boardQueue = new Queue(BOARD_QUEUE, {
      connection: getRedisOpts(),
      defaultJobOptions: {
        removeOnComplete: { count: 50 },
        removeOnFail: { count: 25 },
        attempts: 1, // No auto-retry for image gen (expensive)
      },
    });
  }
  return boardQueue;
}

export function startBoardWorker(): void {
  boardWorker = new Worker(
    BOARD_QUEUE,
    async (job: BullJob) => {
      logger.info({ jobName: job.name, jobId: job.id }, '[BoardWorker] Processing job');
      switch (job.name) {
        case 'board-run': {
          const runId = job.data.runId as string;
          if (!runId) throw new Error('board-run job missing runId');
          return generateBoardRun(runId);
        }
        case 'board-frame-regen': {
          const { pointId, model } = job.data;
          if (!pointId) throw new Error('board-frame-regen job missing pointId');
          return generateBoardFrame(pointId, { model: model ?? 'flux_2_pro', mode: 'regen' });
        }
        case 'board-export': {
          const { jobId, projectId, sourceId, format, resolution, quality, aspectRatio } = job.data;
          if (!jobId) throw new Error('board-export job missing jobId');

          await db
            .update(jobs)
            .set({ status: 'running', updatedAt: new Date() })
            .where(eq(jobs.id, jobId));

          try {
            const result = await exportBoards({ projectId, sourceId, format, resolution, quality, aspectRatio });
            await db
              .update(jobs)
              .set({ status: 'completed', result: { url: result.url }, updatedAt: new Date() })
              .where(eq(jobs.id, jobId));
          } catch (err) {
            await db
              .update(jobs)
              .set({ status: 'failed', error: (err as Error).message, updatedAt: new Date() })
              .where(eq(jobs.id, jobId));
            throw err;
          }
          return;
        }
        default:
          logger.warn({ jobName: job.name }, '[BoardWorker] Unknown job name');
      }
    },
    {
      connection: getRedisOpts(),
      concurrency: 1,
    },
  );

  boardWorker.on('completed', (job) => {
    logger.info({ jobId: job.id }, '[BoardWorker] Job completed');
  });

  boardWorker.on('failed', (job, err) => {
    logger.error({ jobId: job?.id, err: err.message }, '[BoardWorker] Job failed');
  });

  logger.info('[BoardWorker] Board generation worker started');
}

export async function shutdownBoardWorker(): Promise<void> {
  if (boardWorker) {
    await boardWorker.close();
  }
  if (boardQueue) {
    await boardQueue.close();
  }
}
