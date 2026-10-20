// Store selection: Supabase when SUPABASE_URL + SUPABASE_SECRET_KEY are set, otherwise in-memory.
import { createMemoryStore } from './memory.mjs';
import { createSupabaseStore } from './supabase.mjs';
export { TABLES } from './tables.mjs';
export { createMemoryStore, createSupabaseStore };

export function createStore(env = process.env) {
  if (env.SUPABASE_URL && env.SUPABASE_SECRET_KEY) return createSupabaseStore({ url: env.SUPABASE_URL, key: env.SUPABASE_SECRET_KEY });
  return createMemoryStore();
}
