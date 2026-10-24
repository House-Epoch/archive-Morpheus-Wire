// Store selection: Supabase when SUPABASE_URL + SUPABASE_SECRET_KEY are set, otherwise in-memory.
import { createMemoryStore } from './memory.mjs';
import { createSupabaseStore } from './supabase.mjs';
import { createCommitStore } from './commit.mjs';
export { TABLES } from './tables.mjs';
export { createMemoryStore, createSupabaseStore, createCommitStore };

export function createStore(env = process.env) {
  const base = env.SUPABASE_URL && env.SUPABASE_SECRET_KEY
    ? createSupabaseStore({ url: env.SUPABASE_URL, key: env.SUPABASE_SECRET_KEY })
    : createMemoryStore();
  if ((env.SA_COMMIT_SAVE || '1') === '1')
    return createCommitStore({
      base,
      // SA_COMMIT_SAVE_INCLUDE (optional regex): only these projects use commit saving, so two instances on one database
      // never apply each other's records at start-up.
      enabled: p => !(env.SA_COMMIT_SAVE_EXCLUDE && new RegExp(env.SA_COMMIT_SAVE_EXCLUDE).test(p))
        && !(env.SA_COMMIT_SAVE_INCLUDE && !new RegExp(env.SA_COMMIT_SAVE_INCLUDE).test(p)),
      log: rec => console.error(JSON.stringify(rec)),
    });
  return base;
}
