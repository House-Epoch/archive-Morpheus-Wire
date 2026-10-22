// IN-MEMORY STORE - same contract as the Supabase store (see tables.mjs); used by tests and local runs.
import { keyCols, pickKey, visibleRow } from './tables.mjs';

const UPDATED_AT = new Set(['sa_projects', 'sa_nodes', 'sa_workspaces', 'sa_runs']);   // tables with an updated_at column
const clone = v => (v === undefined ? v : structuredClone(v));
const matches = (row, where = {}) => Object.entries(where).every(([c, v]) => Array.isArray(v) ? v.includes(row[c]) : row[c] === v);

export function createMemoryStore() {
  const tables = new Map();
  let identity = 0;
  const tableOf = t => { keyCols(t); if (!tables.has(t)) tables.set(t, new Map()); return tables.get(t); };
  const k = (t, key) => JSON.stringify(keyCols(t).map(c => key[c]));

  return {
    kind: 'memory',
    async insert(table, row) {
      const rows = tableOf(table), now = new Date().toISOString();
      const r = table === 'sh_observations' ? { at: now, ...clone(row) } : { created_at: now, ...clone(row) };
      if (table === 'sh_observations' && r.id === undefined) r.id = ++identity;
      if (UPDATED_AT.has(table)) r.updated_at ??= now;
      const key = k(table, r);
      if (rows.has(key)) throw new Error('CONFLICT');
      rows.set(key, r);
      return clone(r);
    },
    async get(table, key, {includeRetired=false}={}) {
      const row=tableOf(table).get(k(table,key))??null;
      return clone(row&&visibleRow(table,row,includeRetired)?row:null);
    },
    async list(table, where = {}, { order, limit, columns, includeRetired=false } = {}) {
      if (columns && (table!=='sa_sources' || !Array.isArray(columns) || !columns.length || columns.some(c=>typeof c!=='string'||!/^[a-z_][a-z0-9_]*$/.test(c)))) throw new Error('STORE_INVALID_COLUMNS');
      let out = [...tableOf(table).values()].filter(r => matches(r, where)&&visibleRow(table,r,includeRetired));
      if (order) {
        const [col, dir = 'asc'] = order.split('.');
        out.sort((a, b) => (a[col] < b[col] ? -1 : a[col] > b[col] ? 1 : 0) * (dir === 'desc' ? -1 : 1));
      }
      if (limit) out = out.slice(0, limit);
      return out.map(row=>clone(columns ? Object.fromEntries(columns.map(c=>[c,row[c]])) : row));
    },
    async update(table, key, patch, match = {}) {
      const rows = tableOf(table), id = k(table, key), cur = rows.get(id);
      if (!cur || !matches(cur, match)) return null;
      const next = { ...cur, ...clone(patch), ...pickKey(table, cur) };
      if (UPDATED_AT.has(table)) next.updated_at = patch.updated_at ?? new Date().toISOString();
      rows.set(id, next);
      return clone(next);
    },
    async remove(table, where) {
      const rows = tableOf(table); let n = 0;
      for (const [id, r] of rows) if (matches(r, where)) { rows.delete(id); n++; }
      return n;
    },
  };
}

