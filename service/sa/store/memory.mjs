// IN-MEMORY STORE - same contract as the Supabase store (see tables.mjs); used by tests and local runs.
import { keyCols, pickKey, visibleRow } from './tables.mjs';

const UPDATED_AT = new Set(['sa_projects', 'sa_nodes', 'sa_workspaces', 'sa_runs']);   // tables with an updated_at column
const clone = v => (v === undefined ? v : structuredClone(v));
const matches = (row, where = {}) => Object.entries(where).every(([c, v]) => Array.isArray(v) ? v.includes(row[c]) : row[c] === v);

// Optional change hook: onChange(table, keyString, beforeRow|null, afterRow|null), called synchronously per affected row.
export function createMemoryStore({ onChange } = {}) {
  const tables = new Map();
  let identity = 0;
  const tableOf = t => { keyCols(t); if (!tables.has(t)) tables.set(t, new Map()); return tables.get(t); };
  const k = (t, key) => JSON.stringify(keyCols(t).map(c => key[c]));
  const notify = (t, id, before, after) => { if (onChange) onChange(t, id, clone(before) ?? null, clone(after) ?? null); };
  // Row for upsert: copy of the given row; created_at / at / id / updated_at only when missing.
  const withDefaults = (table, row, now) => {
    const r = clone(row);
    if (table === 'sh_observations') { r.at ??= now; r.id ??= ++identity; } else r.created_at ??= now;
    if (UPDATED_AT.has(table)) r.updated_at ??= now;
    return r;
  };

  // Rows matching where, by reference (no copy): filter, sort, limit. list() copies what it returns; the commit store uses
  // this so a read that keeps a few rows of a large table (e.g. the newest flag) does not copy all of them first.
  const refsOf = (table, where, { order, limit, includeRetired = false } = {}) => {
    let out = [...tableOf(table).values()].filter(r => matches(r, where) && visibleRow(table, r, includeRetired));
    if (order) {
      const [col, dir = 'asc'] = order.split('.');
      out.sort((a, b) => (a[col] < b[col] ? -1 : a[col] > b[col] ? 1 : 0) * (dir === 'desc' ? -1 : 1));
    }
    if (limit) out = out.slice(0, limit);
    return out;
  };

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
      notify(table, key, null, r);
      return clone(r);
    },
    async get(table, key, {includeRetired=false}={}) {
      const row=tableOf(table).get(k(table,key))??null;
      return clone(row&&visibleRow(table,row,includeRetired)?row:null);
    },
    async list(table, where = {}, { order, limit, columns, includeRetired=false } = {}) {
      if (columns && (table!=='sa_sources' || !Array.isArray(columns) || !columns.length || columns.some(c=>typeof c!=='string'||!/^[a-z_][a-z0-9_]*$/.test(c)))) throw new Error('STORE_INVALID_COLUMNS');
      return refsOf(table, where, { order, limit, includeRetired }).map(row=>clone(columns ? Object.fromEntries(columns.map(c=>[c,row[c]])) : row));
    },
    async update(table, key, patch, match = {}) {
      const rows = tableOf(table), id = k(table, key), cur = rows.get(id);
      if (!cur || !matches(cur, match)) return null;
      const next = { ...cur, ...clone(patch), ...pickKey(table, cur) };
      if (UPDATED_AT.has(table)) next.updated_at = patch.updated_at ?? new Date().toISOString();
      rows.set(id, next);
      notify(table, id, cur, next);
      return clone(next);
    },
    async remove(table, where) {
      const rows = tableOf(table); let n = 0;
      for (const [id, r] of rows) if (matches(r, where)) { rows.delete(id); n++; notify(table, id, r, null); }
      return n;
    },
    // Replace each row by key (whole row). Never throws CONFLICT. Returns the row count.
    async bulkUpsert(table, rows) {
      if (!rows.length) return 0;
      const store = tableOf(table), now = new Date().toISOString();
      for (const row of rows) {
        const r = withDefaults(table, row, now), id = k(table, r);
        const before = store.get(id) ?? null;
        store.set(id, r);
        notify(table, id, before, r);
      }
      return rows.length;
    },
    // Delete each listed key that exists. Returns the number of rows removed (no HTTP requests in memory).
    async bulkRemove(table, keys) {
      if (!keys.length) return 0;
      const store = tableOf(table); let n = 0;
      for (const key of keys) {
        const id = k(table, key), before = store.get(id);
        if (!before) continue;
        store.delete(id); n++;
        notify(table, id, before, null);
      }
      return n;
    },
    // Patch every row matching where (same rules as update()). An empty where is refused, as in the Supabase store.
    async updateWhere(table, where, patch) {
      if (!where || !Object.keys(where).length) throw new Error('STORE_UPDATE_NEEDS_FILTER');
      const store = tableOf(table);
      for (const [id, cur] of store) {
        if (!matches(cur, where)) continue;
        const next = { ...cur, ...clone(patch), ...pickKey(table, cur) };
        if (UPDATED_AT.has(table)) next.updated_at = patch.updated_at ?? new Date().toISOString();
        store.set(id, next);
        notify(table, id, cur, next);
      }
    },
    // Raw set (row) or delete (null) by keyString. No defaults, no onChange. Used for undo and loading.
    _put(table, keyString, row) {
      const store = tableOf(table);
      if (row === null || row === undefined) store.delete(keyString);
      else store.set(keyString, clone(row));
    },
    // Live rows matching where (same rules as list), by reference: the caller must not mutate them or keep them past its call.
    _refs(table, where = {}, opts = {}) {
      return refsOf(table, where, opts);
    },
    // Clones of every raw row of the table, unfiltered (retired rows included).
    _rows(table) {
      return [...tableOf(table).values()].map(r => clone(r));
    },
  };
}
