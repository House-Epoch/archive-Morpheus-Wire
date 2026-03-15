import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { jobs } from '../db/schema.js';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface PipelineLogEntry {
  timestamp: string;
  jobId: string;
  stage: string;
  level: 'info' | 'warn' | 'error' | 'debug';
  message: string;
  durationMs?: number;
  data?: Record<string, unknown>;
}

// ─── In-Memory Ring Buffer ────────────────────────────────────────────────────

const MAX_ENTRIES_PER_JOB = 500;
const MAX_JOBS = 20;

/** jobId → log entries */
const jobLogStore = new Map<string, PipelineLogEntry[]>();
/** LRU order of job IDs (oldest first) */
const recentJobIds: string[] = [];

function ensureJobSlot(jobId: string): void {
  if (!jobLogStore.has(jobId)) {
    jobLogStore.set(jobId, []);
    recentJobIds.push(jobId);
    // Evict oldest jobs when over the limit
    while (recentJobIds.length > MAX_JOBS) {
      const oldest = recentJobIds.shift();
      if (oldest) jobLogStore.delete(oldest);
    }
  }
}

function appendEntry(jobId: string, entry: PipelineLogEntry): void {
  ensureJobSlot(jobId);
  const entries = jobLogStore.get(jobId)!;
  entries.push(entry);
  if (entries.length > MAX_ENTRIES_PER_JOB) {
    entries.splice(0, entries.length - MAX_ENTRIES_PER_JOB);
  }
}

// ─── PipelineLogger ───────────────────────────────────────────────────────────

export class PipelineLogger {
  private readonly jobId: string;
  private readonly timers = new Map<string, number>();

  constructor(jobId: string) {
    this.jobId = jobId;
    ensureJobSlot(jobId);
    console.log(`[PipelineLogger] Initialized for job=${jobId}`);
  }

  private add(
    stage: string,
    level: PipelineLogEntry['level'],
    message: string,
    data?: Record<string, unknown>,
    durationMs?: number,
  ): void {
    const entry: PipelineLogEntry = {
      timestamp: new Date().toISOString(),
      jobId: this.jobId,
      stage,
      level,
      message,
      ...(durationMs !== undefined ? { durationMs } : {}),
      ...(data && Object.keys(data).length > 0 ? { data } : {}),
    };
    appendEntry(this.jobId, entry);
    // Mirror to stdout at appropriate level
    const prefix = `[Pipeline:${stage}]`;
    if (level === 'error') {
      console.error(`${prefix} ${message}`, data ?? '');
    } else if (level === 'warn') {
      console.warn(`${prefix} ${message}`, data ?? '');
    } else {
      console.log(`${prefix} ${message}`, data ?? '');
    }
  }

  info(stage: string, message: string, data?: Record<string, unknown>): void {
    this.add(stage, 'info', message, data);
  }

  warn(stage: string, message: string, data?: Record<string, unknown>): void {
    this.add(stage, 'warn', message, data);
  }

  error(
    stage: string,
    message: string,
    error?: Error,
    data?: Record<string, unknown>,
  ): void {
    const errorData: Record<string, unknown> = {
      ...(error
        ? {
            errorMessage: error.message,
            errorStack: error.stack ? error.stack.slice(0, 3000) : undefined,
          }
        : {}),
      ...(data ?? {}),
    };
    this.add(stage, 'error', message, errorData);
  }

  debug(stage: string, message: string, data?: Record<string, unknown>): void {
    this.add(stage, 'debug', message, data);
  }

  startTimer(stage: string): void {
    this.timers.set(stage, Date.now());
  }

  endTimer(stage: string): number {
    const start = this.timers.get(stage);
    const ms = start !== undefined ? Date.now() - start : 0;
    this.timers.delete(stage);
    return ms;
  }

  getEntries(): PipelineLogEntry[] {
    return jobLogStore.get(this.jobId) ?? [];
  }

  /**
   * Merge current log entries into job.result in DB.
   * Preserves existing result fields (stage, message, etc.) and upserts the log array.
   */
  async flush(): Promise<void> {
    try {
      const entries = this.getEntries();
      const [current] = await db
        .select({ result: jobs.result })
        .from(jobs)
        .where(eq(jobs.id, this.jobId))
        .limit(1);

      const existingResult = (current?.result as Record<string, unknown>) ?? {};
      await db
        .update(jobs)
        .set({
          result: { ...existingResult, log: entries },
          updatedAt: new Date(),
        })
        .where(eq(jobs.id, this.jobId));
    } catch (flushErr) {
      // Never let flush errors surface — just log them
      console.error(`[PipelineLogger] flush() failed for job=${this.jobId}:`, flushErr);
    }
  }
}

// ─── Global Accessors ─────────────────────────────────────────────────────────

export function getJobLogs(jobId: string): PipelineLogEntry[] {
  return jobLogStore.get(jobId) ?? [];
}

export function getAllRecentLogs(): PipelineLogEntry[] {
  const all: PipelineLogEntry[] = [];
  for (const entries of jobLogStore.values()) {
    all.push(...entries);
  }
  // Sort ascending by timestamp, return last 500
  return all
    .sort((a, b) => a.timestamp.localeCompare(b.timestamp))
    .slice(-500);
}
