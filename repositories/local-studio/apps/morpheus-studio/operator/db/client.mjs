// The Studio's one Supabase data client (service role, server only). Every Supabase-backed store takes it from here:
//   studioBackend(env)     -> 'supabase' when SUPABASE_URL and SUPABASE_SECRET_KEY are set and STUDIO_STORE is not 'file'; else 'file'
//   studioClient(env)      -> the supabase-js service-role client when the backend is supabase; null otherwise (memoised)
//   createRest({ client }) -> { select, count, insert, update, rpc }, the call shapes the money adapters use (db/money.mjs)
// The publishable-key client that verifies a person's session stays in server.mjs (auth only, never data).
// The key is read from env here and never logged. Errors carry .status and .code; the key never appears in them.

// Local Studio (STUDIO_LOCAL=1) never loads @supabase/supabase-js: it is not installed there and no path in local mode reaches it.
// Cloud: loaded as before; a load failure is kept and thrown by studioClient (the only user), so pure helpers (createRest) still import.
let createClient = null, loadError = null;
if (process.env.STUDIO_LOCAL !== '1') {
  try { ({ createClient } = await import('@supabase/supabase-js')); } catch (error) { loadError = error; }
}

/** Which backend: Supabase when SUPABASE_URL and SUPABASE_SECRET_KEY are set and STUDIO_STORE is not 'file'; otherwise 'file'. Local mode is always 'file' here (its sqlite store is passed in by the server). */
export function studioBackend(env = {}) {
  if (env.STUDIO_LOCAL === '1' || env.STUDIO_STORE === 'file') return 'file';
  return env.SUPABASE_URL && env.SUPABASE_SECRET_KEY ? 'supabase' : 'file';
}

let memo = null;
/** The service-role client for this process, created once per URL and key. Null on the file backend. */
export function studioClient(env = {}) {
  if (studioBackend(env) !== 'supabase') return null;
  if (!createClient) throw loadError ?? new Error('supabase_unavailable_in_local_mode');
  if (!memo || memo.url !== env.SUPABASE_URL || memo.key !== env.SUPABASE_SECRET_KEY) {
    const client = createClient(env.SUPABASE_URL, env.SUPABASE_SECRET_KEY, { auth: { persistSession: false, autoRefreshToken: false } });
    memo = { url: env.SUPABASE_URL, key: env.SUPABASE_SECRET_KEY, client };
  }
  return memo.client;
}

// A function's own RAISE message is passed on as .detail only when it is a bare snake_case code (see money.mjs).
const CODE = /^[a-z_]{1,60}$/;
const fail = (status, code, detail) => Object.assign(new Error(code), { status, code, ...(detail ? { detail } : {}) });

/** Runs one query. A network failure is store_unavailable; a store error is store_error, except a RAISE code (a 400). */
async function run(query) {
  let res;
  try { res = await query; }
  catch { throw fail(503, 'store_unavailable'); }
  const { error } = res;
  if (error) {
    const detail = typeof error.message === 'string' && CODE.test(error.message) ? error.message : null;
    if (detail) throw fail(400, detail, detail);
    throw fail(503, 'store_error');
  }
  return res;
}

// Equality and >= filters, as PostgREST reads them: { eq: { col: value }, gte: { col: value } }.
const where = (query, { eq = {}, gte = {} } = {}) => {
  let q = query;
  for (const [col, v] of Object.entries(eq)) q = q.eq(col, v);
  for (const [col, v] of Object.entries(gte)) q = q.gte(col, v);
  return q;
};

/**
 * The rest-style adapter over the supabase-js client.
 *   select(table, { eq, gte, order: 'col.desc', limit, columns }) -> rows
 *   count(table, { eq, gte }) -> number
 *   insert(table, rows, { onConflict, ignoreDuplicates }) -> rows (onConflict upserts)
 *   update(table, { eq }, patch) -> rows
 *   rpc(fn, args) -> value (null when the function returns null)
 */
export function createRest({ client }) {
  if (!client) throw fail(503, 'store_unavailable');
  return {
    async select(table, { eq, gte, order, limit, columns = '*' } = {}) {
      let q = where(client.from(table).select(columns), { eq, gte });
      if (order) {
        const [column, dir] = order.split('.');
        q = q.order(column, { ascending: dir !== 'desc' });
      }
      if (limit !== undefined) q = q.limit(limit);
      return (await run(q)).data ?? [];
    },
    async count(table, { eq, gte } = {}) {
      const { count } = await run(where(client.from(table).select('id', { count: 'exact', head: true }), { eq, gte }));
      if (!Number.isFinite(count)) throw fail(503, 'store_error');
      return count;
    },
    async insert(table, rows, { onConflict, ignoreDuplicates = false } = {}) {
      const q = onConflict
        ? client.from(table).upsert(rows, { onConflict, ignoreDuplicates })
        : client.from(table).insert(rows);
      return (await run(q)).data ?? [];
    },
    async update(table, { eq }, patch) {
      return (await run(where(client.from(table).update(patch), { eq }).select())).data ?? [];
    },
    async rpc(fn, args = {}) {
      return (await run(client.rpc(fn, args))).data ?? null;
    },
  };
}
