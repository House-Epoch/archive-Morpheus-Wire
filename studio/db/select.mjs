// Which store the Studio uses. Supabase when SUPABASE_URL and SUPABASE_SECRET_KEY are set and STUDIO_STORE is not 'file';
// the file store otherwise (local tests and dev). Returns the name only; the key itself is never read out or logged here.
export function studioBackend(env = process.env) {
  if (env.STUDIO_STORE === 'file') return 'file';
  return env.SUPABASE_URL && env.SUPABASE_SECRET_KEY ? 'supabase' : 'file';
}
