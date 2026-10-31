// Private graph-engine access. These functions are not MCP operations.
// Keep ownership, ingestion recovery, current-run exclusion and submission semantics in one implementation.
import { appendFileSync } from 'node:fs';
import { ownedProject } from './projects.mjs';
import { listRuns, isLive, interruptRun } from './runs.mjs';
import { issueJob, submitJob } from './pass.mjs';
import { withContinuation } from './continuation.mjs';

/** Read the canonical build cursor for an owned project, excluding only this engine run. */
export async function readBuildJob(ctx, user, project_id) {
  const { store, pregraphRunId } = ctx;
  if (!user) throw new Error('UNAUTHORIZED');
  project_id = (await ownedProject(store, user, project_id)).id;
  let runs = await listRuns(store, project_id);
  // A 'running' row this process is not running (a restart cut it off) never holds the loop: it is marked interrupted,
  // so a build asking next gets the project's real state instead of "running" forever.
  let swept = false;
  for (const r of runs) if (r.status === 'running' && !isLive(r.run) && await interruptRun(store, r)) swept = true;
  if (swept) runs = await listRuns(store, project_id);
  const running = runs.find(r => r.status === 'running' && r.run !== pregraphRunId && !r.kind.startsWith('graph_note_') && r.kind !== 'enrichment');   // graph notes and enrichment run beside the loop
  if (running) return withContinuation({ project_id, status: 'running', run: running.run, job: running.job, jobs: running.jobs, poll_after_ms: 1500 });
  const latestIngest = runs.find(r => r.kind === 'ingest_source');
  if (latestIngest?.status === 'failed') return withContinuation({ project_id, done: false, stage: 'ingest_failed', job: null, run: latestIngest.run, error: latestIngest.error, recovery: latestIngest.recovery });
  return issueJob(store, project_id);
}

/** Save engine-produced forms through the existing validated, idempotent graph writer. */
export async function submitBuildForms(ctx, user, a) {
  const { store } = ctx;
  if (!user) throw new Error('UNAUTHORIZED');
  a = { ...a, project_id: (await ownedProject(store, user, a.project_id)).id };
  const t0 = Date.now();
  const result = await submitJob(store, { project_id: a.project_id, job: a.job, forms: a.forms, written_by: user, all_windows: a.all_windows === true, ...(Array.isArray(a.batch_time_points) ? { batch_time_points: a.batch_time_points } : {}) });
  if (process.env.SA_RECORD_SUBMITS) {   // proof recorder: one JSON line per submit; never throws
    try {
      appendFileSync(process.env.SA_RECORD_SUBMITS, JSON.stringify({ at: new Date().toISOString(), project_id: a.project_id, job: a.job, ms: Date.now() - t0, accepted: result?.accepted, forms: a.forms }) + '\n');
    } catch { /* recorder must never break a submit */ }
  }
  return result;
}

