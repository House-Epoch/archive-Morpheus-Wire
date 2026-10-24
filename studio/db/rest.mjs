// Server-side PostgREST client for the Studio's Supabase tables and functions (service role only).
//   createRest({ url, key, fetchImpl }) -> { select, count, insert, update, rpc }
//   select(table, { eq, gte, order, limit, columns }) -> rows
//   count(table, { eq, gte }) -> number
//   insert(table, rows, { onConflict, ignoreDuplicates }) -> rows
//   update(table, { eq }, patch) -> rows
//   rpc(fn, args) -> value (PostgREST returns null for a null result)
// The key goes only into request headers. Errors carry .status and .code; the key and response bodies never appear in them.
// A function's own RAISE message is passed through as .detail only when it is a bare snake_case code (see money.mjs).
const CODE = /^[a-z_]{1,60}$/;

const fail = (status, code, detail) => Object.assign(new Error(code), { status, code, ...(detail ? { detail } : {}) });

export function createRest({ url, key, fetchImpl = fetch }) {
  if (!url || !key) throw fail(503, 'store_unavailable');
  const base = String(url).replace(/\/+$/, '') + '/rest/v1/';
  const headers = { apikey: key, Authorization: 'Bearer ' + key, 'Content-Type': 'application/json', Accept: 'application/json' };

  async function send(method, route, { query, body, prefer } = {}) {
    const qs = query && Object.keys(query).length ? '?' + new URLSearchParams(query).toString() : '';
    const init = { method, headers: { ...headers, ...(prefer ? { Prefer: prefer } : {}) }, signal: AbortSignal.timeout(20000) };
    if (body !== undefined) init.body = JSON.stringify(body);
    let res;
    try { res = await fetchImpl(base + route + qs, init); }
    catch { throw fail(503, 'store_unavailable'); }
    if (!res.ok) {
      // Only a function's own RAISE code (a bare snake_case word) is passed on; every other failure is a store error.
      const data = res.status < 500 ? await res.json().catch(() => ({})) : {};
      const detail = typeof data?.message === 'string' && CODE.test(data.message) ? data.message : null;
      if (detail) throw fail(400, detail, detail);
      throw fail(503, 'store_error');
    }
    const text = await res.text();
    return { rows: text ? JSON.parse(text) : null, range: res.headers?.get?.('content-range') || '' };
  }

  // PostgREST filter values: eq.<v>, gte.<v>. Values are strings or numbers.
  const filters = ({ eq = {}, gte = {} } = {}) => {
    const out = {};
    for (const [col, v] of Object.entries(eq)) out[col] = 'eq.' + v;
    for (const [col, v] of Object.entries(gte)) out[col] = 'gte.' + v;
    return out;
  };

  return {
    async select(table, { eq, gte, order, limit, columns = '*' } = {}) {
      const query = { select: columns, ...filters({ eq, gte }) };
      if (order) query.order = order;
      if (limit !== undefined) query.limit = String(limit);
      return (await send('GET', table, { query })).rows || [];
    },
    async count(table, { eq, gte } = {}) {
      const { range } = await send('GET', table, { query: { select: 'id', limit: '0', ...filters({ eq, gte }) }, prefer: 'count=exact' });
      const total = Number(String(range).split('/')[1]);
      if (!Number.isFinite(total)) throw fail(503, 'store_error');
      return total;
    },
    async insert(table, rows, { onConflict, ignoreDuplicates = false } = {}) {
      const query = onConflict ? { on_conflict: onConflict } : undefined;
      const resolution = ignoreDuplicates ? 'ignore-duplicates' : 'merge-duplicates';
      const prefer = onConflict ? `resolution=${resolution},return=representation` : 'return=representation';
      return (await send('POST', table, { query, body: rows, prefer })).rows || [];
    },
    async update(table, { eq }, patch) {
      return (await send('PATCH', table, { query: filters({ eq }), body: patch, prefer: 'return=representation' })).rows || [];
    },
    async rpc(fn, args = {}) {
      return (await send('POST', 'rpc/' + fn, { body: args })).rows ?? null;
    },
  };
}
