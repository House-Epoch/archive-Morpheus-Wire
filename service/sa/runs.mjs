// BACKGROUND RUNS - DECIDED WITH NIK (long-running tools): ingest and any long job run in the background; the tool
// returns at once with a run id and the caller polls until done. Ported from the proven pregraph-test loop
// (branch test/cloud-pregraph-loop, merged into samo): start -> {run} immediately, progress as job/jobs,
// done flag on the status read, update events on one bus. State now lives in sa_runs instead of runs/*/state.json.
import { EventEmitter } from 'node:events';
import { runId } from './ids.mjs';
import { raiseFlag } from './flags.mjs';
import { addUpload, addSource, segmentSource } from './sources.mjs';

export const runEvents = new EventEmitter(); runEvents.setMaxListeners(100);
const inflight = new Map();
const codeOf = e => (typeof e?.message === 'string' && /^[A-Z][A-Z0-9_]*$/.test(e.message) ? e.message : 'INTERNAL_ERROR');

export function view(row) {
  return { run: row.id, kind: row.kind, project_id: row.project_id, status: row.status, job: row.job, jobs: row.jobs,
    done: row.status !== 'running', ...(row.result != null ? { result: row.result } : {}), ...(row.error ? { error: row.error } : {}) };
}

/**
 * Start `work` in the background and return {run, status: 'running'} without waiting for it.
 * work({progress}) may call progress(job) as it goes; its return value becomes the run result.
 * A failure marks the run failed and raises a flag (rule 3); err.flagKind picks the flag kind.
 */
export async function startBackgroundRun(store, { project_id = null, kind, jobs = null, work }) {
  let row;
  for (let attempt = 0; !row; attempt++) {
    try { row = await store.insert('sa_runs', { id: runId(), project_id, kind, status: 'running', job: 0, jobs, result: null, error: null, finished_at: null }); }
    catch (e) { if (e.message !== 'CONFLICT' || attempt > 5) throw e; }
  }
  const id = row.id;
  runEvents.emit('update', { type: 'run-start', ...view(row) });
  const progress = async job => { const r = await store.update('sa_runs', { id }, { job }); runEvents.emit('update', { type: 'job-done', ...view(r) }); };
  const finish = async patch => { const r = await store.update('sa_runs', { id }, { ...patch, finished_at: new Date().toISOString() }); runEvents.emit('update', { type: 'run-finished', ...view(r) }); return r; };
  const task = (async () => {
    await new Promise(resolve => setImmediate(resolve));   // never run work inside the caller's request
    try {
      const result = await work({ progress });
      await finish({ status: 'done', result: result ?? null, ...(jobs ? { job: jobs } : {}) });
    } catch (e) {
      const code = codeOf(e);
      await finish({ status: 'failed', error: code });
      if (project_id) await raiseFlag(store, { project_id, kind: e?.flagKind || 'run_failed', target: id, message: `${kind} run ${id} failed: ${code}` });
    }
  })().finally(() => inflight.delete(id));
  inflight.set(id, task);
  return { run: id, status: 'running', done: false };
}

export async function readRun(store, id) {
  const row = await store.get('sa_runs', { id });
  if (!row) throw new Error('NO_SUCH_RUN');
  return view(row);
}
export const listRuns = async (store, project_id) => (await store.list('sa_runs', { project_id }, { order: 'created_at.desc' })).map(view);

// for tests and graceful shutdown: resolves when the run's background work has finished
export const settled = id => inflight.get(id) ?? Promise.resolve();

// LONG TOOL: upload (or text) -> plain text in sa_sources -> 25-word time points. Returns the run id at once.
export function startIngest(store, { project_id, file, bytes, file_name, mime_type, text, created_by = null }, deps = {}) {
  return startBackgroundRun(store, { project_id, kind: 'ingest_source', jobs: 2, work: async ({ progress }) => {
    let source;
    try {
      source = text !== undefined ? await addSource(store, { project_id, text, created_by })
        : await addUpload(store, { project_id, file, bytes, file_name, mime_type, created_by }, deps);
    } catch (e) { throw Object.assign(e, { flagKind: 'source_rejected' }); }
    await progress(1);
    const tps = await segmentSource(store, project_id, source.id);
    return { source_id: source.id, format: source.format, word_count: source.word_count, time_points: tps.length, first: tps[0] || null, last: tps.at(-1) || null };
  } });
}
