// Store selection: Supabase when SUPABASE_URL + SUPABASE_SECRET_KEY are set, otherwise in-memory. A local run may keep the
// in-memory store in a file (SA_DEV_STORE_FILE, see file.mjs) so its data survives restarts.
import { createMemoryStore } from './memory.mjs';
import { createSupabaseStore } from './supabase.mjs';
import { createCommitStore } from './commit.mjs';
import { createFileStore } from './file.mjs';
export { TABLES } from './tables.mjs';
export { createMemoryStore, createSupabaseStore, createCommitStore, createFileStore };

export function createStore(env = process.env, { log = rec => console.error(JSON.stringify(rec)) } = {}) {
  const supabase = !!(env.SUPABASE_URL && env.SUPABASE_SECRET_KEY);
  // SA_DEV_STORE_FILE is local development only: refused next to a database or a SERVICE_TOKEN rather than ignored
  if (env.SA_DEV_STORE_FILE && supabase) throw new Error('SA_DEV_STORE_FILE_REFUSED: it keeps the local in-memory store; unset it when SUPABASE_URL and SUPABASE_SECRET_KEY are set');
  if (env.SA_DEV_STORE_FILE && env.SERVICE_TOKEN) throw new Error('SA_DEV_STORE_FILE_REFUSED: local development only, never with SERVICE_TOKEN set');
  const base = supabase
    ? createSupabaseStore({ url: env.SUPABASE_URL, key: env.SUPABASE_SECRET_KEY })
    : env.SA_DEV_STORE_FILE ? createFileStore({ file: env.SA_DEV_STORE_FILE, log }) : createMemoryStore();
  if ((env.SA_COMMIT_SAVE || '1') === '1')
    return createCommitStore({
      base,
      // SA_COMMIT_SAVE_INCLUDE (optional regex): only these projects use commit saving, so two instances on one database
      // never apply each other's records at start-up.
      enabled: p => !(env.SA_COMMIT_SAVE_EXCLUDE && new RegExp(env.SA_COMMIT_SAVE_EXCLUDE).test(p))
        && !(env.SA_COMMIT_SAVE_INCLUDE && !new RegExp(env.SA_COMMIT_SAVE_INCLUDE).test(p)),
      log,
    });
  return base;
}
