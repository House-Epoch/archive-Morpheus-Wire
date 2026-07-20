import type { UsageJobEntry } from './economyApi';

/** Prefer settled/held charges; fall back to rate-card estimated credits. */
export function jobCredits(job: UsageJobEntry): number {
  if (job.hold_status === 'released') return 0;
  if (job.credits_charged != null && Number.isFinite(job.credits_charged)) {
    return Math.max(0, Number(job.credits_charged));
  }
  return Math.max(0, Number(job.estimated_credits) || 0);
}

/** Running credit total for one project from economy usage jobs. */
export function sumProjectCredits(
  jobs: UsageJobEntry[],
  projectId: string | null | undefined,
): number {
  const pid = String(projectId || '').trim();
  if (!pid) return 0;
  return jobs
    .filter((job) => String(job.project_id || '') === pid)
    .reduce((sum, job) => sum + jobCredits(job), 0);
}

export function formatCredits(value: number, fractionDigits = 2): string {
  if (!Number.isFinite(value)) return '0';
  return value.toLocaleString('en-US', {
    minimumFractionDigits: value < 10 && value % 1 !== 0 ? 2 : 0,
    maximumFractionDigits: fractionDigits,
  });
}
