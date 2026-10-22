// Store selection. Two modes, one set of tools; only storage differs:
//   cloud  - Supabase when SUPABASE_URL + SUPABASE_SECRET_KEY are set
//   local  - project-folder files when SA_LOCAL_DIR is set (or SA_MODE=local with SA_PROJECT_DIR)
//   memory - neither (tests)
import path from 'node:path';
import { createMemoryStore } from './memory.mjs';
import { createSupabaseStore } from './supabase.mjs';
import { createLocalStore } from './local.mjs';
export { TABLES } from './tables.mjs';
export { createMemoryStore, createSupabaseStore, createLocalStore };

export function localDirOf(env = process.env) {
  if (env.SA_LOCAL_DIR) return path.resolve(env.SA_LOCAL_DIR);
  if (env.SA_MODE === 'local' && env.SA_PROJECT_DIR) return path.join(path.resolve(env.SA_PROJECT_DIR), '.morpheus', 'storyatom');
  return null;
}

export function createStore(env = process.env) {
  if (env.SUPABASE_URL && env.SUPABASE_SECRET_KEY) return createSupabaseStore({ url: env.SUPABASE_URL, key: env.SUPABASE_SECRET_KEY });
  return createMemoryStore();
}

/** Async open that also covers local mode (the local store loads its files before serving). */
export async function openStore(env = process.env) {
  const dir = localDirOf(env);
  if (dir) return createLocalStore({ dir });
  return createStore(env);
}
