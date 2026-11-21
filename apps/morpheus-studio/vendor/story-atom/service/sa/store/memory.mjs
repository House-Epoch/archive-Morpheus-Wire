// IN-MEMORY STORE - same contract as the Supabase store (see tables.mjs); used by tests and local runs.
import { keyCols, pickKey, visibleRow } from './tables.mjs';

const UPDATED_AT = new Set(['sa_projects', 'sa_nodes', 'sa_workspaces', 'sa_runs', 'sa_provider_tasks']);   // tables with an updated_at column
const clone = v => (v === undefined ? v : structuredClone(v));
const matches = (row, where = {}) => Object.entries(where).every(([c, v]) => Array.isArray(v) ? v.includes(row[c]) : row[c] === v);

// SECONDARY INDEXES. A query whose where has equalities (project_id, kind, node, status, id: [..] ...) reads only the rows
// of its buckets, not the whole table; an ordered read with a small limit (the newest flag) reads the head of a bucket's
// sorted list. An index is built on the first query that needs it and kept current by every write (put / del), so a save
// that runs a few queries per node stays linear in the rows it touches. Output order is unchanged: ties keep table order.
const PRIM = v => v === null || typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean';
const indexable = v => PRIM(v) || (Array.isArray(v) && v.every(PRIM));
const valKey = v => (v === null ? 'null' : typeof v) + ':' + String(v);
const tupleOf = vals => vals.map(valKey).join('\u0001');
const MAX_COMBOS = 256;   // an array filter wider than this scans the table instead of looking up each value

// Postgres-like ordering (the Supabase contract): NULL is the largest value (last on asc, first on desc); numbers numeric;
// booleans as numbers; everything else by code unit.
export function compareValues(a, b) {
  const an = a === null || a === undefined, bn = b === null || b === undefined;
  if (an || bn) return an && bn ? 0 : an ? 1 : -1;
  if (typeof a === 'boolean') a = Number(a);
  if (typeof b === 'boolean') b = Number(b);
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  const x = String(a), y = String(b);
  return x < y ? -1 : x > y ? 1 : 0;
}

// rows ordered by specs ([{col, dir}], dir 1 or -1), then by table order (pos) so ties keep the order of the table
const rowOrder = (S, specs) => (a, b) => {
  const ra = S.rows.get(a), rb = S.rows.get(b);
  for (const { col, dir } of specs) {
    const n = compareValues(ra[col], rb[col]) * dir;
    if (n) return n;
  }
  return S.pos.get(a) - S.pos.get(b);
};

// Optional change hook: onChange(table, keyString, beforeRow|null, afterRow|null), called synchronously per affected row.
// identity: the last sh_observations id already used (a store reloaded from a file, see file.mjs, continues after it).
export function createMemoryStore({ onChange, identity: lastIdentity = 0 } = {}) {
  const tables = new Map();
  let identity = lastIdentity, nextPos = 0;
  // the table state: rows (keyString -> row), pos (keyString -> insertion order), idx (column set -> index)
  const stateOf = t => {
    keyCols(t);
    let S = tables.get(t);
    if (!S) tables.set(t, S = { rows: new Map(), pos: new Map(), idx: new Map() });
    return S;
  };
  const k = (t, key) => JSON.stringify(keyCols(t).map(c => key[c]));
  const notify = (t, id, before, after) => { if (onChange) onChange(t, id, clone(before) ?? null, clone(after) ?? null); };
  // Row for upsert: copy of the given row; created_at / at / id / updated_at only when missing.
  const withDefaults = (table, row, now) => {
    const r = clone(row);
    if (table === 'sh_observations') { r.at ??= now; r.id ??= ++identity; } else r.created_at ??= now;
    if (UPDATED_AT.has(table)) r.updated_at ??= now;
    return r;
  };

  // index maintenance. unindex runs before the row changes (it reads the old row); index runs after (the new row is in place).
  // A bucket's sorted list: { name, specs, types, ids } kept in order, or false when an order column is not all strings or
  // all numbers in the bucket (then the bucket is read by a full sort instead).
  function indexRow(S, id, row) {
    for (const ix of S.idx.values()) {
      const t = tupleOf(ix.cols.map(c => row[c]));
      let b = ix.buckets.get(t);
      if (!b) ix.buckets.set(t, b = { ids: new Set(), sorted: new Map() });
      b.ids.add(id);
      for (const [, s] of b.sorted) {
        if (!s) continue;
        if (s.specs.some(sp => typeof row[sp.col] !== s.types.get(sp.col))) { b.sorted.set(s.name, false); continue; }
        insertSorted(S, s.ids, id, s.specs);
      }
    }
  }
  function unindexRow(S, id, row) {
    for (const ix of S.idx.values()) {
      const t = tupleOf(ix.cols.map(c => row[c])), b = ix.buckets.get(t);
      if (!b) continue;
      b.ids.delete(id);
      for (const [, s] of b.sorted) if (s) removeSorted(S, s.ids, id, s.specs);
      if (!b.ids.size) ix.buckets.delete(t);
    }
  }
  function insertSorted(S, arr, id, specs) {
    const cmp = rowOrder(S, specs);
    let lo = 0, hi = arr.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (cmp(arr[mid], id) < 0) lo = mid + 1; else hi = mid; }
    arr.splice(lo, 0, id);
  }
  function removeSorted(S, arr, id, specs) {
    const cmp = rowOrder(S, specs);
    let lo = 0, hi = arr.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (cmp(arr[mid], id) < 0) lo = mid + 1; else hi = mid; }
    if (arr[lo] === id) arr.splice(lo, 1); else arr.splice(arr.indexOf(id), 1);
  }
  // the sorted list of one bucket for one order, built on first use
  function sortedFor(S, b, specs) {
    const name = specs.map(sp => `${sp.col}.${sp.dir}`).join(',');
    if (!b.sorted.has(name)) {
      const types = new Map();
      let fits = true;
      for (const { col } of specs) {
        const set = new Set([...b.ids].map(id => typeof S.rows.get(id)[col]));
        const t = [...set][0];
        if (set.size > 1 || (t !== 'string' && t !== 'number')) fits = false;
        types.set(col, t);
      }
      b.sorted.set(name, fits ? { name, specs, types, ids: [...b.ids].sort(rowOrder(S, specs)) } : false);
    }
    return b.sorted.get(name);
  }

  const put = (table, id, row) => {
    const S = stateOf(table), prev = S.rows.get(id);
    if (prev) unindexRow(S, id, prev);
    else S.pos.set(id, nextPos++);
    S.rows.set(id, row);
    indexRow(S, id, row);
  };
  const del = (table, id) => {
    const S = stateOf(table), prev = S.rows.get(id);
    if (prev === undefined) return;
    unindexRow(S, id, prev);
    S.rows.delete(id);
    S.pos.delete(id);
  };

  // the index on these columns, built from the table the first time it is asked for
  function indexFor(S, cols) {
    const name = cols.join('\u0001');
    let ix = S.idx.get(name);
    if (!ix) {
      ix = { cols, buckets: new Map(), spec: new Map() };
      S.idx.set(name, ix);
      for (const [id, row] of S.rows) {
        const t = tupleOf(cols.map(c => row[c]));
        let b = ix.buckets.get(t);
        if (!b) ix.buckets.set(t, b = { ids: new Set(), sorted: new Map() });
        b.ids.add(id);
      }
    }
    return ix;
  }

  // ids that can match where: the buckets of its equality columns (all rows when there is none to use)
  function candidateIds(S, where) {
    const cols = Object.keys(where).filter(c => indexable(where[c])).sort();
    if (!cols.length) return S.rows.keys();
    const lists = cols.map(c => (Array.isArray(where[c]) ? where[c] : [where[c]]));
    if (lists.reduce((n, l) => n * l.length, 1) > MAX_COMBOS) return S.rows.keys();
    const ix = indexFor(S, cols), out = new Set();
    const pick = (i, vals) => {
      if (i === cols.length) { const b = ix.buckets.get(tupleOf(vals)); for (const id of b?.ids ?? []) out.add(id); return; }
      for (const v of lists[i]) pick(i + 1, [...vals, v]);
    };
    pick(0, []);
    return out;
  }

  // Rows matching where, by reference (no copy): filter, sort, limit. list() copies what it returns; the commit store uses
  // this so a read that keeps a few rows of a large table (e.g. the newest flag) does not copy all of them first.
  const refsOf = (table, where, { order, limit, includeRetired = false } = {}) => {
    const S = stateOf(table);
    const spec = order ? order.split(',').map(p => { const [col, dir = 'asc'] = p.split('.'); return { col, dir: dir === 'desc' ? -1 : 1 }; }) : [];
    const cmp = (a, b) => {
      for (const { col, dir } of spec) {
        const n = compareValues(a.row[col], b.row[col]) * dir;
        if (n) return n;
      }
      return a.at - b.at;
    };
    const visible = row => matches(row, where) && visibleRow(table, row, includeRetired);
    // fast path: a small limit and every where entry a scalar: the head of the bucket's sorted list
    const cols = Object.keys(where).sort();
    if (limit && limit < 64 && cols.every(c => PRIM(where[c]))) {
      const b = cols.length ? indexFor(S, cols).buckets.get(tupleOf(cols.map(c => where[c]))) : undefined;
      if (!b && cols.length) return [];
      const s = b ? sortedFor(S, b, spec) : null;
      if (s) {
        const out = [];
        for (const id of s.ids) { const row = S.rows.get(id); if (visible(row)) { out.push(row); if (out.length === limit) break; } }
        return out;
      }
    }
    const pos = S.pos, top = [], all = [];
    for (const id of candidateIds(S, where)) {
      const row = S.rows.get(id);
      if (!row || !visible(row)) continue;
      const item = { row, at: pos.get(id) };
      if (limit && limit < 64) {
        let i = top.length;
        while (i > 0 && cmp(item, top[i - 1]) < 0) i--;
        if (i < limit) { top.splice(i, 0, item); if (top.length > limit) top.pop(); }
      } else all.push(item);
    }
    const out = limit && limit < 64 ? top : all.sort(cmp);
    const res = out.map(x => x.row);
    return limit ? res.slice(0, limit) : res;
  };

  return {
    kind: 'memory',
    async insert(table, row) {
      const S = stateOf(table), now = new Date().toISOString();
      const r = table === 'sh_observations' ? { at: now, ...clone(row) } : { created_at: now, ...clone(row) };
      if (table === 'sh_observations' && r.id === undefined) r.id = ++identity;
      if (UPDATED_AT.has(table)) r.updated_at ??= now;
      const key = k(table, r);
      if (S.rows.has(key)) throw new Error('CONFLICT');
      put(table, key, r);
      notify(table, key, null, r);
      return clone(r);
    },
    async get(table, key, {includeRetired=false}={}) {
      const row=stateOf(table).rows.get(k(table,key))??null;
      return clone(row&&visibleRow(table,row,includeRetired)?row:null);
    },
    async list(table, where = {}, { order, limit, columns, includeRetired=false } = {}) {
      if (columns && (table!=='sa_sources' || !Array.isArray(columns) || !columns.length || columns.some(c=>typeof c!=='string'||!/^[a-z_][a-z0-9_]*$/.test(c)))) throw new Error('STORE_INVALID_COLUMNS');
      return refsOf(table, where, { order, limit, includeRetired }).map(row=>clone(columns ? Object.fromEntries(columns.map(c=>[c,row[c]])) : row));
    },
    async update(table, key, patch, match = {}) {
      const S = stateOf(table), id = k(table, key), cur = S.rows.get(id);
      if (!cur || !matches(cur, match)) return null;
      const next = { ...cur, ...clone(patch), ...pickKey(table, cur) };
      if (UPDATED_AT.has(table)) next.updated_at = patch.updated_at ?? new Date().toISOString();
      put(table, id, next);
      notify(table, id, cur, next);
      return clone(next);
    },
    async remove(table, where) {
      const S = stateOf(table); let n = 0;
      for (const id of [...S.rows.keys()]) {
        const r = S.rows.get(id);
        if (matches(r, where)) { del(table, id); n++; notify(table, id, r, null); }
      }
      return n;
    },
    // Replace each row by key (whole row). Never throws CONFLICT. Returns the row count.
    async bulkUpsert(table, rows) {
      if (!rows.length) return 0;
      const S = stateOf(table), now = new Date().toISOString();
      for (const row of rows) {
        const r = withDefaults(table, row, now), id = k(table, r);
        const before = S.rows.get(id) ?? null;
        put(table, id, r);
        notify(table, id, before, r);
      }
      return rows.length;
    },
    // Delete each listed key that exists. Returns the number of rows removed (no HTTP requests in memory).
    async bulkRemove(table, keys) {
      if (!keys.length) return 0;
      const S = stateOf(table); let n = 0;
      for (const key of keys) {
        const id = k(table, key), before = S.rows.get(id);
        if (!before) continue;
        del(table, id); n++;
        notify(table, id, before, null);
      }
      return n;
    },
    // Patch every row matching where (same rules as update()). An empty where is refused, as in the Supabase store.
    async updateWhere(table, where, patch) {
      if (!where || !Object.keys(where).length) throw new Error('STORE_UPDATE_NEEDS_FILTER');
      const S = stateOf(table);
      for (const id of [...candidateIds(S, where)]) {
        const cur = S.rows.get(id);
        if (!cur || !matches(cur, where)) continue;
        const next = { ...cur, ...clone(patch), ...pickKey(table, cur) };
        if (UPDATED_AT.has(table)) next.updated_at = patch.updated_at ?? new Date().toISOString();
        put(table, id, next);
        notify(table, id, cur, next);
      }
    },
    // Raw set (row) or delete (null) by keyString. No defaults, no onChange. Used for undo and loading.
    _put(table, keyString, row) {
      if (row === null || row === undefined) del(table, keyString);
      else put(table, keyString, clone(row));
    },
    // Live rows matching where (same rules as list), by reference: the caller must not mutate them or keep them past its call.
    _refs(table, where = {}, opts = {}) {
      return refsOf(table, where, opts);
    },
    // Clones of every raw row of the table, unfiltered (retired rows included).
    _rows(table) {
      return [...stateOf(table).rows.values()].map(r => clone(r));
    },
    // [keyString, row] of every raw row of the table in table order, by reference: the caller must not mutate them or
    // write to the store while iterating.
    _entries(table) {
      return stateOf(table).rows.entries();
    },
    // The last sh_observations id handed out (the next insert without an id gets this + 1).
    _identity() {
      return identity;
    },
  };
}
