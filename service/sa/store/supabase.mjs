import { createHash } from 'node:crypto';
// SUPABASE STORE - same contract as memory.mjs, over the PostgREST API (`/rest/v1`) with plain fetch.
// Uses SUPABASE_URL + SUPABASE_SECRET_KEY (07 shared variables). Never logs or returns the key.
import { keyCols, visibleRow } from './tables.mjs';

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
      signal: AbortSignal.timeout(15000),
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
    async get(table, key, {includeRetired=false}={}) {
      const p = filterParams(keyWhere(table, key)); p.set('select', '*'); p.set('limit', '1');
      const rows = await call('GET', table, p);
      return rows[0]&&visibleRow(table,rows[0],includeRetired)?rows[0]:null;
    },
    async list(table, where = {}, { order, limit, columns, includeRetired=false } = {}) {
      if (limit !== undefined && (!Number.isInteger(limit) || limit < 0)) throw new Error('STORE_INVALID_LIMIT');
      if (limit === 0) return [];
      if (columns && (table!=='sa_sources' || !Array.isArray(columns) || !columns.length || columns.some(c=>typeof c!=='string'||!/^[a-z_][a-z0-9_]*$/.test(c)))) throw new Error('STORE_INVALID_COLUMNS');
      const p = filterParams(where); p.set('select', columns ? columns.join(',') : '*');
      const ordering = (order || '').split(',').filter(Boolean);
      for (const col of keyCols(table)) if (!ordering.some(x => x.split('.')[0] === col)) ordering.push(col + '.asc');
      p.set('order', ordering.join(','));
      const rows = []; let scanned=0;
      // PostgREST may cap below our requested page size. Advance by rows actually received,
      // and only stop on an empty page or the caller's explicit limit.
      while (limit === undefined || rows.length < limit) {
        p.set('limit', String(Math.min(500, limit === undefined ? 500 : limit - rows.length)));
        p.set('offset', String(scanned));
        const page = await call('GET', table, p);
        if (!page.length) break;
        scanned+=page.length;
        rows.push(...page.filter(row=>visibleRow(table,row,includeRetired)));
      }
      return rows;
    },
    async verifyLegacySdkToken(token, resource) {
      const res = await fetchImpl(base + 'rpc/mwcp_token_context', {
        method:'POST', signal:AbortSignal.timeout(10000),
        headers:{...auth,'Content-Type':'application/json',Accept:'application/json'},
        body:JSON.stringify({p_hash:createHash('sha256').update(token).digest('hex'),p_resource:resource}),
      });
      if (!res.ok) {
        if ([400,401,403].includes(res.status)) return {active:false};
        throw new Error('STORE_ERROR');
      }
      const c=await res.json();
      // The legacy SQL function checks expiry/revocation but does not enforce its resource argument.
      // Bind it here, before any identity can reach a graph handler.
      if(c.resource !== resource || !c.sa_user_id || !Array.isArray(c.scopes)) return {active:false};
      const users=await call('GET','sa_users',filterParams({id:c.sa_user_id,auth_user_id:c.owner}));
      if(users.length!==1) return {active:false};
      return {active:true,user_id:c.sa_user_id,scopes:c.scopes,client_id:c.client_id,token_kind:'legacy_sdk'};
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

