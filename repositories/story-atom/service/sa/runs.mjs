// BACKGROUND RUNS - DECIDED WITH NIK (long-running tools): ingest and any long job run in the background; the tool
// returns at once with a run id and the caller polls until done. Ported from the proven pregraph-test loop
// (branch test/cloud-pregraph-loop, merged into samo): start -> {run} immediately, progress as job/jobs,
// done flag on the status read, update events on one bus. State now lives in sa_runs instead of runs/*/state.json.
import { readableUploadError } from '../upload.mjs';
import { EventEmitter } from 'node:events';
import { runId } from './ids.mjs';
import { raiseFlag } from './flags.mjs';
import { addUpload, addSource, segmentSource } from './sources.mjs';
import { segmentSourceIntoTokenSlices } from './token-slicer.mjs';
import { getProject, reopenLivingStage } from './projects.mjs';

export const runEvents = new EventEmitter(); runEvents.setMaxListeners(100);
const inflight = new Map();
const runStage = new Map();
const runSteps = new Map();   // a run whose steps are not its kind's ENGINE_STEPS (the hybrid build) names them while it runs
export const setRunSteps = (id, steps) => { runSteps.set(id, [...steps]); };
const codeOf = e => (typeof e?.message === 'string' && /^[A-Z][A-Z0-9_]*$/.test(e.message) ? e.message : 'INTERNAL_ERROR');

export function ingestRecovery(row) {
  const conversion = new Set(['UNSUPPORTED_FILE_TYPE','FILE_TYPE_MISMATCH','UNSUPPORTED_FILE_ENCODING','DOCX_PARSE_FAILED','PDF_PARSE_FAILED','PDF_NO_EXTRACTABLE_TEXT','EMPTY_SOURCE','EMPTY_FILE']);
  const download = new Set(['FILE_DOWNLOAD_FAILED','FILE_DOWNLOAD_TIMEOUT','FILE_HOST_UNAVAILABLE','INVALID_FILE_URL','INVALID_FILE','NO_SUCH_SOURCE','SOURCE_PATH_DISABLED']);
  const sourceRetry = row.job === 0 && (conversion.has(row.error) || download.has(row.error));
  return {
    code: row.error,
    message: conversion.has(row.error) || download.has(row.error) ? readableUploadError(new Error(row.error)) : 'Source ingestion failed in storage or processing. Inspect saved state before retrying.',
    retry_source: sourceRetry,
    instructions: sourceRetry
      ? 'Keep this project_id. Convert the complete original source to UTF-8 .txt using an authorized host capability and upload it in file, or send the full extracted text via story_atom_add_source {project_id, text}. Preserve wording and order; never summarize or rename binary bytes. For download failures obtain a fresh attachment upload. If conversion is unavailable, request a .txt export. Then poll story_atom_next. Do not create another project or repeat the failed URL.'
      : 'Keep this project_id and report the error code. Inspect source and time-point state and repair the storage/processing failure before retrying. Do not change formats repeatedly or duplicate already stored source.',
  };
}

// Step names per graph-engine run kind, so a run reports its steps while it is still running. Kept here so run reads
// never load the engine. Phase 3 (Morpheus Wire Simplification Plan): the hybrid build is the only graph build — the
// literal below mirrors HYBRID_STEPS in hybrid/build.mjs (a test keeps them equal); the legacy timegraph_build and
// graphbinding_build kinds were retired with the legacy engine.
export const ENGINE_STEPS = Object.freeze({
  pregraph_build: ['roster', 'time_graph', 'grouped', 'culture_bind', 'enrich', 'l5', 'l6', 'staging', 'compile', 'write'],
  pregraph_recovery: ['roster', 'time_graph', 'grouped', 'culture_bind', 'enrich', 'l5', 'l6', 'staging', 'compile', 'write'],
  addsource_build: ['roster', 'time_graph', 'grouped', 'culture_bind', 'enrich', 'l5', 'l6', 'staging', 'compile', 'write'],
});
export function view(row) {
  return { run: row.id, kind: row.kind, project_id: row.project_id, status: row.status, job: row.job, jobs: row.jobs,
    ...(runStage.has(row.id) ? { stage: runStage.get(row.id) } : {}),
    done: row.status !== 'running', ...(row.result != null ? { result: row.result } : {}), ...(row.error ? { error: row.error } : {}),
    ...(['pregraph_build', 'pregraph_recovery', 'addsource_build'].includes(row.kind) ? {
      completion_scope: 'graph_workflow', steps: row.result?.steps ?? runSteps.get(row.id) ?? ENGINE_STEPS[row.kind],
      workflow_graph_status: row.status === 'running' ? 'running' : row.result?.workflow_graph_status ?? null,
      graph_status: row.status === 'running' ? 'running' : row.result?.graph_status ?? (row.status === 'failed' ? 'failed' : 'unknown'),
      ...(row.result?.graph_readback ? { graph_readback: row.result.graph_readback } : {}),
      ...(row.result?.persistence_error ? { persistence_error: row.result.persistence_error } : {}),
    } : {}),
    ...(row.kind.startsWith('graph_note_') ? { completion_scope: 'graph_note' } : {}),
    ...(row.kind === 'enrichment' ? { completion_scope: 'enrichment' } : {}),
    ...(row.kind === 'ingest_source' ? { completion_scope: 'ingestion', graph_status: 'not_checked',
      ...(row.status === 'failed' ? { recovery: ingestRecovery(row) } : {}) } : {}) };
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
  const progress = async (job, stage) => { if (stage) runStage.set(id, stage); const r = await store.update('sa_runs', { id }, { job }); runEvents.emit('update', { type: 'job-done', ...view(r) }); };
  const finish = async patch => { const r = await store.update('sa_runs', { id }, { ...patch, finished_at: new Date().toISOString() }); runEvents.emit('update', { type: 'run-finished', ...view(r) }); return r; };
  const task = (async () => {
    await new Promise(resolve => setImmediate(resolve));   // never run work inside the caller's request
    try {
      const result = await work({ progress, run: id });
      await finish({ status: 'done', result: result ?? null, ...(jobs ? { job: jobs } : {}) });
    } catch (e) {
      const code = codeOf(e);
      // The store itself may be what failed (Supabase down): the run must never take the process down with it.
      // What could not be written stays 'running' in sa_runs and the startup sweep marks it interrupted + flags it.
      try {
        await finish({ status: 'failed', error: code });
        if (project_id) await raiseFlag(store, { project_id, kind: e?.flagKind || 'run_failed', node: id, message: `${kind} run ${id} failed: ${code}` });
      } catch (storeError) {
        runEvents.emit('update', { type: 'run-store-error', run: id, kind, error: code, store_error: codeOf(storeError) });
      }
    }
  })().catch(() => {}).finally(() => { inflight.delete(id); runStage.delete(id); });
  inflight.set(id, task);
  return { run: id, status: 'running', done: false };
}

export async function readRun(store, id) {
  const row = await store.get('sa_runs', { id });
  if (!row) throw new Error('NO_SUCH_RUN');
  return view(row);
}
// extract_window rows are the extract stage's per-window staging (pass.mjs), not runs a caller started
export const listRuns = async (store, project_id) => (await store.list('sa_runs', { project_id }, { order: 'created_at.desc' })).filter(r => r.kind !== 'extract_window').map(view);

// True while this process runs the run's work. A row still 'running' in sa_runs that is not live here was cut off by a
// restart (or its final write failed): nothing will ever finish it.
export const isLive = id => inflight.has(id);

/** Marks one run that is not live here failed with RUN_INTERRUPTED and flags it; false when it already moved on. */
export async function interruptRun(store, row) {
  const r = await store.update('sa_runs', { id: row.id ?? row.run }, { status: 'failed', error: 'RUN_INTERRUPTED', finished_at: new Date().toISOString() }, { status: 'running' });
  if (!r) return false;
  if (r.project_id) await raiseFlag(store, { project_id: r.project_id, kind: 'run_interrupted', node: r.id,
    message: `${r.kind} run ${r.id} was interrupted (the service restarted or lost its store) and did not finish; start it again.` });
  runEvents.emit('update', { type: 'run-finished', ...view(r) });
  return true;
}

// STARTUP SWEEP: a run still 'running' that this process is not running was cut off by a restart (or its final write
// failed). Mark it failed with RUN_INTERRUPTED and flag it, so nothing waits on it forever. Returns the swept run ids.
export async function sweepInterruptedRuns(store) {
  const swept = [];
  for (const row of await store.list('sa_runs', { status: 'running' })) {
    if (isLive(row.id)) continue;
    if (await interruptRun(store, row)) swept.push(row.id);
  }
  return swept;
}

// for tests and graceful shutdown: resolves when the run's background work has finished
export const settled = id => inflight.get(id) ?? Promise.resolve();

// LONG TOOL: upload (or text) -> plain text in sa_sources -> 25-token punctuation-snapped time points. Returns the run id at once.
export function startIngest(store, { project_id, file, bytes, file_name, mime_type, text, created_by = null, after_time_point = null }, deps = {}) {
  return startBackgroundRun(store, { project_id, kind: 'ingest_source', jobs: 2, work: async ({ progress }) => {
    let source;
    try {
      source = text !== undefined ? await addSource(store, { project_id, text, created_by })
        : await addUpload(store, { project_id, file, bytes, file_name, mime_type, created_by }, deps);
    } catch (e) { throw Object.assign(e, { flagKind: 'source_rejected' }); }
    await progress(1);
    const tps = await segmentSourceIntoTokenSlices(store, project_id, source.id, { after_time_point });
    // new source after the living stage: born_from may be pending again until the living stage runs on it (rule 15)
    if (tps.length && (await getProject(store, project_id)).living_stage_completed_at) await reopenLivingStage(store, project_id);
    return { source_id: source.id, format: source.format, word_count: source.word_count, time_points: tps.length, first: tps[0] || null, last: tps.at(-1) || null };
  } });
}
