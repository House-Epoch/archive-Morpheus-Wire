import type { ProductionReview, ProductionRun, ProductionDiagnostic } from '../services/api';

export const PRODUCTION_STATE_POLL_MS = 15_000;
export const PRODUCTION_PREVIEW_REFRESH_MS = 4 * 60_000;

function stable(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stable).join(',')}]`;
  if (value && typeof value === 'object') return `{${Object.entries(value).sort(([a], [b]) => a.localeCompare(b))
    .map(([key, item]) => `${JSON.stringify(key)}:${stable(item)}`).join(',')}}`;
  return JSON.stringify(value) ?? 'null';
}

/** Access URLs are deliberately excluded: the immutable reviewed content owns notes. */
export function productionReviewIdentity(review: ProductionReview | undefined): string {
  return review ? stable({ id: review.id, run_id: review.run_id, stage: review.stage, target_id: review.target_id,
    revision_stamp: review.revision_stamp, candidate_reference: review.candidate_reference }) : '';
}

export function productionStateIdentity(value: {
  run: ProductionRun; budget: Record<string, unknown>; reviews: ProductionReview[];
  diagnostic?: ProductionDiagnostic | null; latest_job?: unknown; next_stage?: unknown; execution?: unknown;
}): string {
  return stable({ run: value.run, budget: value.budget, diagnostic: value.diagnostic ?? null,
    latest_job: value.latest_job ?? null, next_stage: value.next_stage, execution: value.execution,
    reviews: value.reviews.map(review => ({ identity: productionReviewIdentity(review), current: review.current,
      decision: review.decision, reviewer: review.reviewer_user_id, reason: review.reason })) });
}
