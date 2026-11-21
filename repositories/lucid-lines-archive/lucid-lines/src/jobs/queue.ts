import { Queue, Worker, type Job as BullJob } from 'bullmq';
import { handleBootstrap, handleBootstrapPhase1, handleBootstrapPhase2, handleRerun } from './bootstrap.js';
import { failAllStaleRunningJobs, failOrphanedRunningJobs } from './stale-jobs.js';

const JOB_TIMEOUT_MS = 15 * 60 * 1000;
type BootstrapJobName = 'bootstrap-phase1' | 'bootstrap-phase2' | 'rerun';
type BootstrapJobData = { jobId: string } & Record<string, unknown>;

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

export const BOOTSTRAP_QUEUE = process.env.NODE_ENV === 'production' ? 'bootstrap' : 'bootstrap-dev';

function useInlineBootstrapJobs(): boolean {
  return process.env.NODE_ENV !== 'production' && process.env.LUCID_INLINE_JOBS !== '0';
}

async function runWithJobTimeout<T>(task: () => Promise<T>, timeoutMs = JOB_TIMEOUT_MS): Promise<T> {
  return await Promise.race([
    task(),
    new Promise<never>((_, reject) => {
      setTimeout(() => reject(new Error(`Bootstrap job timed out after ${timeoutMs}ms`)), timeoutMs);
    }),
  ]);
}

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

async function dispatchBootstrapJob(name: BootstrapJobName, job: BullJob): Promise<unknown> {
  switch (name) {
    case 'bootstrap-phase1':
      return runWithJobTimeout(() => handleBootstrapPhase1(job));
    case 'bootstrap-phase2':
      return runWithJobTimeout(() => handleBootstrapPhase2(job));
    case 'rerun':
      return runWithJobTimeout(() => handleRerun(job));
    default:
      return runWithJobTimeout(() => handleBootstrap(job));
  }
}

function createInlineJob(name: BootstrapJobName, data: BootstrapJobData): BullJob {
  return {
    id: data.jobId,
    name,
    data,
    async updateProgress() {},
  } as unknown as BullJob;
}

function scheduleInlineBootstrapJob(name: BootstrapJobName, data: BootstrapJobData): void {
  setImmediate(() => {
    const inlineJob = createInlineJob(name, data);
    void dispatchBootstrapJob(name, inlineJob).catch((err) => {
      console.error(`[InlineWorker] Job ${data.jobId} failed:`, err);
    });
  });
}

export async function enqueueBootstrapJob(name: BootstrapJobName, data: BootstrapJobData): Promise<void> {
  if (useInlineBootstrapJobs()) {
    scheduleInlineBootstrapJob(name, data);
    return;
  }

  await getBootstrapQueue().add(name, data);
}

export function startWorkers(): void {
  if (useInlineBootstrapJobs()) {
    void failAllStaleRunningJobs()
      .then((failedCount) => {
        if (failedCount > 0) {
          console.warn(`[InlineWorker] Marked ${failedCount} stale running job(s) as failed during startup recovery`);
        }
      })
      .catch((err) => {
        console.error('[InlineWorker] Failed stale job recovery:', err);
      });

    console.log('[InlineWorker] Inline bootstrap jobs enabled; skipping BullMQ worker startup');
    return;
  }

  bootstrapWorker = new Worker(
    BOOTSTRAP_QUEUE,
    async (job: BullJob) => {
      console.log(`[Worker] Processing job name="${job.name}" id="${job.id}"`);
      return dispatchBootstrapJob(job.name as BootstrapJobName, job);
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

  const queue = getBootstrapQueue();
  void queue.getJobs(['active', 'waiting', 'delayed', 'prioritized'], 0, 1000, false)
    .then((activeJobs) => new Set(
      activeJobs
        .map((job) => typeof job.data?.jobId === 'string' ? job.data.jobId : null)
        .filter((jobId): jobId is string => jobId !== null),
    ))
    .then((activeJobIds) => failOrphanedRunningJobs(activeJobIds))
    .then((failedCount) => {
      if (failedCount > 0) {
        console.warn(`[Worker] Marked ${failedCount} orphaned running job(s) as failed during startup recovery`);
      }
    })
    .catch((err) => {
      console.error('[Worker] Failed orphaned job recovery:', err);
    });

  void failAllStaleRunningJobs()
    .then((failedCount) => {
      if (failedCount > 0) {
        console.warn(`[Worker] Marked ${failedCount} stale running job(s) as failed during startup recovery`);
      }
    })
    .catch((err) => {
      console.error('[Worker] Failed stale job recovery:', err);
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
