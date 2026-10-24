// Run journal: one JSON file per pregraph run (<dir>/<run_id>.json), so a run that did not finish survives an op restart and
// resumes under the same run_id. The file is the run state shown by pregraphView, plus `checkpoint`: the map of durable
// step keys (studio/resume contract). Never stored: the source text, the abort controller and the launch function.
import { readdirSync, readFileSync } from 'node:fs';
import { open, rename, unlink, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';

const NEVER_STORED = ['source', 'stop', 'launch'];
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

/**
 * createRunJournal({ dir }) -> { save(state), load(), checkpointFor(state) }.
 * save(state) resolves once the file is on disk; saves run in call order, so the last state wins.
 * load() reads every journal in dir; a run that was 'running' when the op stopped becomes 'interrupted' with resumable: true.
 * checkpointFor(state) -> { get(key), set(key, value) }: set() stores a plain-JSON value and resolves once it is durable.
 */
export function createRunJournal({ dir }) {
  let chain = Promise.resolve();
  const fileOf = id => path.join(dir, `${id}.json`);

  const snapshot = state => {
    const kept = { ...state };
    for (const key of NEVER_STORED) delete kept[key];
    return JSON.stringify(kept, null, 2) + '\n';
  };

  const save = state => {
    if (!state?.id || !/^pg_[0-9a-f-]+$/.test(state.id)) throw new TypeError('invalid_run_id');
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
      if (state.status === 'running') { state.status = 'interrupted'; state.resumable = true; }
      states.push(state);
    }
    return states;
  };

  const checkpointFor = state => ({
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
  });

  return { save, load, checkpointFor };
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
