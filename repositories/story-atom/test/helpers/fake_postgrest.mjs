// A tiny PostgREST stand-in (fetch-compatible) so the Supabase store is tested end to end without a live DB.
import { TABLES } from '../../service/sa/store/tables.mjs';

function parseFilter(raw) {
  if (raw === 'is.null') return v => v === null || v === undefined;
  if (raw.startsWith('eq.')) { const want = raw.slice(3); return v => v !== null && v !== undefined && String(v) === want; }
  if (raw.startsWith('in.(') && raw.endsWith(')')) {
    const items = [...raw.slice(4, -1).matchAll(/"((?:[^"\\]|\\.)*)"/g)].map(m => m[1].replace(/\\(.)/g, '$1'));
    return v => items.includes(String(v));
  }
  throw new Error('fake postgrest: unsupported filter ' + raw);
}

export function createFakePostgrest() {
  const db = new Map(Object.keys(TABLES).map(t => [t, []]));
  const calls = [];
  let identity = 0;
  async function fetchImpl(url, init = {}) {
    const u = new URL(url), table = u.pathname.split('/').at(-1), method = init.method || 'GET';
    calls.push({ method, url: u, headers: init.headers || {} });
    // body undefined -> null body (lets 201/204 replies carry no body, as PostgREST does with return=minimal)
    const reply = (status, body) => new Response(body === undefined ? null : JSON.stringify(body), { status });
    if (!init.headers?.apikey) return reply(401, { message: 'no apikey' });
    if (!db.has(table)) return reply(404, { message: 'no table' });
    const rows = db.get(table), filters = [];
    const minimal = /return=minimal/.test(init.headers?.Prefer ?? '');
    const onConflict = u.searchParams.get('on_conflict');
    let order = null, limit = null, offset = 0;
    for (const [k, v] of u.searchParams) {
      if (k === 'select' || k === 'on_conflict' || k === 'columns') continue;
      if (k === 'order') { order = v; continue; }
      if (k === 'offset') { offset = Number(v); continue; }
      if (k === 'limit') { limit = Number(v); continue; }
      filters.push([k, parseFilter(v)]);
    }
    const hit = r => filters.every(([c, f]) => f(r[c]));
    if (method === 'POST') {
      const parsed = JSON.parse(init.body);
      const pk = TABLES[table];
      const incoming = (Array.isArray(parsed) ? parsed : [parsed]).map(x => {
        const row = { ...x };
        if (table === 'sh_observations') row.id ??= ++identity;
        return row;
      });
      if (onConflict) {
        // upsert: replace the existing row with the same key, else append
        const keyCols = onConflict.split(',');
        for (const row of incoming) {
          const i = rows.findIndex(r => keyCols.every(c => r[c] === row[c]));
          if (i >= 0) rows[i] = row; else rows.push(row);
        }
      } else {
        if (incoming.some(row => rows.some(r => pk.every(c => r[c] === row[c])))) return reply(409, { code: '23505', message: 'duplicate key' });
        rows.push(...incoming);
      }
      return minimal ? reply(201) : reply(201, incoming);
    }
    if (method === 'GET') {
      let out = rows.filter(hit);
      if (order) out = [...out].sort((a,b) => { for (const part of order.split(',')) { const [c,d]=part.split('.'); const n=(a[c]<b[c]?-1:a[c]>b[c]?1:0)*(d==='desc'?-1:1); if(n)return n; } return 0; });
      out = out.slice(offset);
      if (limit) out = out.slice(0, limit);
      return reply(200, out);
    }
    if (method === 'PATCH') {
      const patch = JSON.parse(init.body), out = [];
      for (const r of rows.filter(hit)) { Object.assign(r, patch); out.push({ ...r }); }
      return minimal ? reply(204) : reply(200, out);
    }
    if (method === 'DELETE') {
      const gone = rows.filter(hit); db.set(table, rows.filter(r => !hit(r)));
      return minimal ? reply(204) : reply(200, gone);
    }
    return reply(405, { message: 'method' });
  }
  return { fetchImpl, calls, db };
}
