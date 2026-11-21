// Run journal: one JSON file per pregraph run (<dir>/<run_id>.json), so a run that did not finish survives an op restart and
// resumes under the same run_id. The file is the run state shown by pregraphView, plus `checkpoint`: the map of durable
// step keys (studio/resume contract). Never stored: the source text, the abort controller and the launch function.
// The Supabase journal (createSupabaseRunJournal, studio/state-supabase.mjs) keeps the same snapshot in studio_pregraph_runs.
import { readdirSync, readFileSync } from 'node:fs';
import { open, rename, unlink, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';

const NEVER_STORED = ['source', 'stop', 'launch'];
export const RUN_ID_RE = /^pg_[0-9a-f-]+$/;
/** Statuses a person can resume from (the same run, same id). */
export const RESUMABLE = new Set(['interrupted', 'failed', 'stopped', 'blocked']);

/**
 * Whether `person` may resume `state` now. Returns null when allowed, else the error code: 'not_found' (not theirs or unknown),
 * 'pregraph_already_running' (they already have an active run) or 'not_resumable' (the status is not in RESUMABLE).
 */
export function canResume(state, person, active) {
  if (!state || state.user !== person?.id) return 'not_found';
  if (active) return 'pregraph_already_running';
  if (!RESUMABLE.has(state.status)) return 'not_resumable';
  return null;
}

/**
 * The run with this id: the in-memory one, else the journal's copy (put back in `runs` so every route sees the same state), or
 * undefined. The server sweeps runs finished over an hour ago from memory, but a chat card keeps its run id for good: without
 * this its read answers 404 and a finished build shows as not finished.
 */
export async function findRun(runs, journal, id) {
  if (runs.has(id)) return runs.get(id);
  if (!RUN_ID_RE.test(String(id)) || typeof journal?.get !== 'function') return undefined;
  const state = await journal.get(id);
  if (!state) return undefined;
  // A concurrent read may have put it back while this one waited: keep the first, so both hold the same object.
  if (!runs.has(id)) runs.set(id, state);
  return runs.get(id);
}

/** Writes text to a unique tmp file, flushes it, then renames it over `file`; a failed write leaves no tmp file behind. */
async function writeAtomic(file, text) {
  const tmp = `${file}.${randomUUID()}.tmp`;
  try {
    const handle = await open(tmp, 'w');
    try { await handle.writeFile(text); await handle.sync(); } finally { await handle.close(); }
    await rename(tmp, file);
  } catch (error) {
    await unlink(tmp).catch(() => {});
    throw error;
  }
}

/** The state as it is stored: a plain copy without the source, the abort controller and the launch function. */
export function storedCopy(state) {
  const kept = { ...state };
  for (const key of NEVER_STORED) delete kept[key];
  return kept;
}

/** A loaded run: one that was 'running' when the op stopped becomes 'interrupted' with resumable: true. */
export function reviveLoaded(state) {
  if (state.status === 'running') { state.status = 'interrupted'; state.resumable = true; }
  return state;
}

/** checkpointFor(state) -> { get(key), set(key, value) }; set() stores plain JSON in state.checkpoint and resolves once save() has. */
export function checkpointView(state, save) {
  return {
    get(key) {
      const map = state.checkpoint ?? {};
      return Object.hasOwn(map, key) ? structuredClone(map[key]) : undefined;
    },
    async set(key, value) {
      if (value === undefined) throw new TypeError('checkpoint_value_required');
      const plain = JSON.parse(JSON.stringify(value));   // Map and Set must be converted by the caller; this keeps only plain JSON
      state.checkpoint = { ...(state.checkpoint ?? {}), [key]: plain };
      await save(state);
    },
  };
}

/** The run id check both journals apply before anything is written. */
export function assertRunId(state) {
  if (!state?.id || !RUN_ID_RE.test(state.id)) throw new TypeError('invalid_run_id');
}

/**
 * createRunJournal({ dir }) -> { save(state), load(), checkpointFor(state) }.
 * save(state) resolves once the file is on disk; saves run in call order, so the last state wins.
 * load() reads every journal in dir (synchronous); a run that was 'running' when the op stopped becomes 'interrupted' with resumable: true.
 * checkpointFor(state) -> { get(key), set(key, value) }: set() stores a plain-JSON value and resolves once it is durable.
 */
export function createRunJournal({ dir }) {
  let chain = Promise.resolve();
  const fileOf = id => path.join(dir, `${id}.json`);

  const snapshot = state => JSON.stringify(storedCopy(state), null, 2) + '\n';

  const save = state => {
    assertRunId(state);
    const text = snapshot(state);   // taken now: the file holds the state as of this call
    const write = chain.then(async () => { await mkdir(dir, { recursive: true }); await writeAtomic(fileOf(state.id), text); });
    chain = write.catch(() => {});
    return write;
  };

  const load = () => {
    let names;
    try { names = readdirSync(dir); } catch (error) { if (error.code === 'ENOENT') return []; throw error; }
    const states = [];
    for (const name of names) {
      if (!name.endsWith('.json')) continue;
      let state;
      try { state = JSON.parse(readFileSync(path.join(dir, name), 'utf8')); } catch { continue; }   // unreadable file: skipped
      if (!state?.id) continue;
      states.push(reviveLoaded(state));
    }
    return states;
  };

  // One run by id, or null: a run the server swept from memory (finished over an hour ago) is still on disk.
  const get = async id => {
    if (!RUN_ID_RE.test(String(id))) return null;
    let state;
    try { state = JSON.parse(readFileSync(fileOf(id), 'utf8')); } catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return null; throw error; }
    return state?.id === id ? reviveLoaded(state) : null;
  };

  // Whether this person ever ran a build on this project: the journal outlives the sweep from memory.
  const triedBuild = async (user, project) => load().some(s => s.user === user && s.project === project);

  return { save, load, get, triedBuild, checkpointFor: state => checkpointView(state, save) };
}

/** Calls fn at most once per ms: a call inside the window is run when the window closes, so the last call is never lost. */
export function throttle(fn, ms) {
  let last = -Infinity, timer = null;
  return () => {
    if (timer) return;
    const wait = last + ms - Date.now();
    if (wait <= 0) { last = Date.now(); fn(); return; }
    timer = setTimeout(() => { timer = null; last = Date.now(); fn(); }, wait);
    timer.unref?.();
  };
}
