import { and, eq, lt, type InferSelectModel } from 'drizzle-orm';
import { db } from '../db/index.js';
import { jobs } from '../db/schema.js';

export const STALE_RUNNING_JOB_MS = 20 * 60 * 1000;

type JobRecord = InferSelectModel<typeof jobs>;

function buildStaleFailureMessage(job: JobRecord): string {
  const stage = job.stage ?? 'processing';
  const timeoutMinutes = Math.round(STALE_RUNNING_JOB_MS / 60000);
  return `Pipeline stalled during ${stage} and was marked failed after ${timeoutMinutes} minutes without progress`;
}

async function markJobFailed(
  job: JobRecord,
  message: string,
  extraResult: Record<string, unknown> = {},
): Promise<JobRecord> {
  const existingResult = (job.result as Record<string, unknown> | null) ?? {};

  const [updatedJob] = await db
    .update(jobs)
    .set({
      status: 'failed',
      error: job.error ?? message,
      result: {
        ...existingResult,
        ...extraResult,
      },
      updatedAt: new Date(),
    })
    .where(and(eq(jobs.id, job.id), eq(jobs.status, 'running')))
    .returning();

  return updatedJob ?? job;
}

export async function failStaleJobIfNeeded(job: JobRecord): Promise<JobRecord> {
  if (job.status !== 'running') {
    return job;
  }

  const updatedAtMs = new Date(job.updatedAt).getTime();
  if (!Number.isFinite(updatedAtMs) || Date.now() - updatedAtMs < STALE_RUNNING_JOB_MS) {
    return job;
  }

  const staleMessage = buildStaleFailureMessage(job);
  return markJobFailed(job, staleMessage, {
    staleRecovery: true,
    staleStage: job.stage ?? null,
    staleUpdatedAt: new Date(job.updatedAt).toISOString(),
    staleMessage,
  });
}

export async function failAllStaleRunningJobs(): Promise<number> {
  const staleBefore = new Date(Date.now() - STALE_RUNNING_JOB_MS);
  const staleJobs = await db
    .select()
    .from(jobs)
    .where(and(eq(jobs.status, 'running'), lt(jobs.updatedAt, staleBefore)));

  let failedCount = 0;
  for (const job of staleJobs) {
    const updatedJob = await failStaleJobIfNeeded(job);
    if (updatedJob.status === 'failed') {
      failedCount += 1;
    }
  }

  return failedCount;
}

export async function failOrphanedRunningJobs(activeJobIds: Set<string>): Promise<number> {
  const runningJobs = await db
    .select()
    .from(jobs)
    .where(eq(jobs.status, 'running'));

  let failedCount = 0;
  for (const job of runningJobs) {
    if (activeJobIds.has(job.id)) {
      continue;
    }

    const orphanedMessage = `Pipeline worker restart left job orphaned during ${job.stage ?? 'processing'}; marked failed for retry`;
    const updatedJob = await markJobFailed(job, orphanedMessage, {
      orphanedRecovery: true,
      orphanedStage: job.stage ?? null,
      orphanedRecoveredAt: new Date().toISOString(),
      orphanedMessage,
    });
    if (updatedJob.status === 'failed') {
      failedCount += 1;
    }
  }

  return failedCount;
}
