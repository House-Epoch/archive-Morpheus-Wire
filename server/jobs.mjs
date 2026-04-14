import { env } from './env.mjs';
import { buildPageResult } from './pagination.mjs';
import { supabaseAdmin } from './supabase.mjs';

export const JOB_TYPES = {
  contactRequestCreated: 'contact_request_created',
  betaSignupCreated: 'beta_signup_created',
};

export function serializeJob(job) {
  return {
    id: job.id,
    jobType: job.job_type,
    jobGroup: job.job_group ?? '',
    status: job.status,
    sourceTable: job.source_table ?? '',
    sourceId: job.source_id ?? null,
    priority: job.priority,
    attempts: job.attempts,
    maxAttempts: job.max_attempts,
    runAfter: job.run_after,
    lockedBy: job.locked_by ?? null,
    lockedAt: job.locked_at ?? null,
    lastError: job.last_error ?? null,
    createdAt: job.created_at,
    updatedAt: job.updated_at,
    finishedAt: job.finished_at ?? null,
    payload: job.payload ?? {},
    result: job.result ?? null,
  };
}

export async function enqueueJob({
  jobType,
  payload = {},
  jobGroup = 'default',
  sourceTable = null,
  sourceId = null,
  priority = 100,
  maxAttempts = 3,
  runAfter = null,
}) {
  const { data, error } = await supabaseAdmin
    .from('job_queue')
    .insert({
      job_type: jobType,
      job_group: jobGroup,
      source_table: sourceTable,
      source_id: sourceId,
      payload,
      priority,
      max_attempts: maxAttempts,
      run_after: runAfter,
    })
    .select('*')
    .single();

  if (error || !data) {
    throw new Error(error?.message ?? 'Unable to enqueue job.');
  }

  return serializeJob(data);
}

export async function listJobs({ page, pageSize, status = null, jobType = null }) {
  const from = (page - 1) * pageSize;
  const to = from + pageSize - 1;
  let query = supabaseAdmin
    .from('job_queue')
    .select('*', { count: 'exact' })
    .order('created_at', { ascending: false })
    .range(from, to);

  if (status) {
    query = query.eq('status', status);
  }
  if (jobType) {
    query = query.eq('job_type', jobType);
  }

  const { data, error, count } = await query;
  if (error) {
    throw new Error(`Unable to load jobs: ${error.message}`);
  }

  return buildPageResult((data ?? []).map(serializeJob), page, pageSize, count ?? 0);
}

export async function requeueStaleJobs() {
  const { data, error } = await supabaseAdmin.rpc('requeue_stale_job_queue', {
    p_stale_seconds: env.workerStaleJobSeconds,
  });

  if (error) {
    throw new Error(`Unable to requeue stale jobs: ${error.message}`);
  }

  return data ?? 0;
}

export async function claimJobs(limit = env.workerBatchSize) {
  const { data, error } = await supabaseAdmin.rpc('claim_job_queue', {
    p_limit: limit,
    p_worker_id: env.workerName,
    p_job_types: null,
  });

  if (error) {
    throw new Error(`Unable to claim jobs: ${error.message}`);
  }

  return (data ?? []).map(serializeJob);
}

export async function markJobCompleted(jobId, result = {}) {
  const { error } = await supabaseAdmin
    .from('job_queue')
    .update({
      status: 'completed',
      result,
      finished_at: new Date().toISOString(),
      locked_by: null,
      locked_at: null,
      last_error: null,
    })
    .eq('id', jobId);

  if (error) {
    throw new Error(`Unable to complete job ${jobId}: ${error.message}`);
  }
}

function computeRetryDelaySeconds(attempts) {
  return Math.min(300, 2 ** Math.max(1, attempts));
}

export async function markJobFailed(job, errorMessage) {
  const shouldRetry = job.attempts < job.maxAttempts;
  const nextRunAt = shouldRetry
    ? new Date(Date.now() + computeRetryDelaySeconds(job.attempts) * 1000).toISOString()
    : null;

  const { error } = await supabaseAdmin
    .from('job_queue')
    .update({
      status: shouldRetry ? 'queued' : 'failed',
      run_after: nextRunAt,
      locked_by: null,
      locked_at: null,
      last_error: errorMessage,
      finished_at: shouldRetry ? null : new Date().toISOString(),
    })
    .eq('id', job.id);

  if (error) {
    throw new Error(`Unable to update failed job ${job.id}: ${error.message}`);
  }
}

export async function pruneOperationalData() {
  const rateLimitCutoff = new Date(Date.now() - 7 * 24 * 60 * 60 * 1000).toISOString();
  const finishedJobCutoff = new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString();

  const [{ error: rateLimitError }, { error: jobError }] = await Promise.all([
    supabaseAdmin.from('api_rate_limits').delete().lt('window_started_at', rateLimitCutoff),
    supabaseAdmin
      .from('job_queue')
      .delete()
      .in('status', ['completed', 'failed'])
      .lt('updated_at', finishedJobCutoff),
  ]);

  if (rateLimitError) {
    throw new Error(`Unable to prune rate-limit data: ${rateLimitError.message}`);
  }
  if (jobError) {
    throw new Error(`Unable to prune finished jobs: ${jobError.message}`);
  }
}
