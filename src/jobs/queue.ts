import { Queue, Worker, type Job as BullJob } from 'bullmq';
import { handleBootstrap } from './bootstrap.js';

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

export const BOOTSTRAP_QUEUE = 'bootstrap';

let bootstrapQueue: Queue | null = null;

export function getBootstrapQueue(): Queue {
  if (!bootstrapQueue) {
    bootstrapQueue = new Queue(BOOTSTRAP_QUEUE, {
      connection: getRedisOpts(),
      defaultJobOptions: {
        removeOnComplete: { count: 100 },
        removeOnFail: { count: 50 },
        attempts: 3,
        backoff: { type: 'exponential', delay: 2000 },
      },
    });
  }
  return bootstrapQueue;
}

let bootstrapWorker: Worker | null = null;

export function startWorkers(): void {
  bootstrapWorker = new Worker(
    BOOTSTRAP_QUEUE,
    async (job: BullJob) => {
      return handleBootstrap(job);
    },
    {
      connection: getRedisOpts(),
      concurrency: 2,
    },
  );

  bootstrapWorker.on('completed', (job) => {
    console.log(`[Worker] Job ${job.id} completed`);
  });

  bootstrapWorker.on('failed', (job, err) => {
    console.error(`[Worker] Job ${job?.id} failed:`, err.message);
  });

  console.log('[Worker] Bootstrap worker started');
}

export async function shutdownWorkers(): Promise<void> {
  if (bootstrapWorker) {
    await bootstrapWorker.close();
  }
  if (bootstrapQueue) {
    await bootstrapQueue.close();
  }
}
