// SUPABASE STORE - same contract as memory.mjs, over the PostgREST API (`/rest/v1`) with plain fetch.
// Uses SUPABASE_URL + SUPABASE_SECRET_KEY (07 shared variables). Never logs or returns the key.
import { keyCols } from './tables.mjs';

const quote = v => `"${String(v).replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;
const scalar = v => (v === null ? 'is.null' : `eq.${v}`);
const inList = vs => `in.(${vs.map(quote).join(',')})`;

export function filterParams(where = {}) {
  const p = new URLSearchParams();
  for (const [col, v] of Object.entries(where)) {
    if (v === undefined) throw new Error('STORE_FILTER_UNDEFINED');
    p.append(col, Array.isArray(v) ? inList(v) : scalar(v));
  }
  return p;
}

export function createSupabaseStore({ url = process.env.SUPABASE_URL, key = process.env.SUPABASE_SECRET_KEY, fetchImpl = globalThis.fetch } = {}) {
  if (!url || !key) throw new Error('SUPABASE_NOT_CONFIGURED');
  const base = String(url).replace(/\/+$/, '') + '/rest/v1/';
  // new sb_secret_ keys go in `apikey` only; legacy JWT service keys also need the Bearer header
  const auth = { apikey: key, ...(String(key).startsWith('eyJ') ? { Authorization: `Bearer ${key}` } : {}) };

  async function call(method, table, params, body, prefer) {
    keyCols(table);
    const qs = params.toString();
    const res = await fetchImpl(base + table + (qs ? '?' + qs : ''), {
      method,
      headers: { ...auth, Accept: 'application/json', ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}), ...(prefer ? { Prefer: prefer } : {}) },
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    });
    const text = await res.text();
    const data = text ? JSON.parse(text) : null;
    if (res.status === 409 || data?.code === '23505') throw new Error('CONFLICT');
    if (!res.ok) throw Object.assign(new Error('STORE_ERROR'), { status: res.status, detail: data?.message || null });
    return data;
  }
  const keyWhere = (table, key) => Object.fromEntries(keyCols(table).map(c => [c, key[c]]));

  return {
    kind: 'supabase',
    async insert(table, row) {
      const rows = await call('POST', table, new URLSearchParams(), row, 'return=representation');
      return rows[0];
    },
    async get(table, key) {
      const p = filterParams(keyWhere(table, key)); p.set('select', '*'); p.set('limit', '1');
      const rows = await call('GET', table, p);
      return rows[0] ?? null;
    },
    async list(table, where = {}, { order, limit } = {}) {
      const p = filterParams(where); p.set('select', '*');
      if (order) p.set('order', order);
      if (limit) p.set('limit', String(limit));
      return call('GET', table, p);
    },
    async update(table, key, patch, match = {}) {
      const rows = await call('PATCH', table, filterParams({ ...match, ...keyWhere(table, key) }), patch, 'return=representation');
      return rows[0] ?? null;
    },
    async remove(table, where) {
      if (!where || !Object.keys(where).length) throw new Error('STORE_REMOVE_NEEDS_FILTER');
      const rows = await call('DELETE', table, filterParams(where), undefined, 'return=representation');
      return rows.length;
    },
  };
}
