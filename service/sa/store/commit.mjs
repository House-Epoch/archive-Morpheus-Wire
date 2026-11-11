// COMMIT STORE - directive 23 (SA_COMMIT_SAVE=1). Wraps the base store (Supabase or memory).
// Project rows are served from one in-memory copy per project (loaded once at first touch). A write tool call
// runs as one transaction on that copy; its net delta is stored as ONE sa_runs row (kind 'graph_commit', job 0)
// before the call returns. A per-project applier then writes the delta to the project tables and marks the
// record job 1. recover() applies every stored-but-unapplied record at start-up.
import { AsyncLocalStorage } from 'node:async_hooks';
import { isDeepStrictEqual } from 'node:util';
import { keyCols, visibleRow } from './tables.mjs';
import { createMemoryStore, compareValues } from './memory.mjs';
import { runId } from '../ids.mjs';

const REVISION = 'sa_graph_revisions';
const APPLY_ORDER = ['sa_projects', 'sa_sources', 'sa_time_points', 'sa_nodes', 'sa_edges', 'sa_node_versions', 'sa_workspaces', 'sa_flags'];
const LOAD_TABLES = APPLY_ORDER.filter(t => t !== 'sa_projects');
const PROJECT_TABLES = new Set([...APPLY_ORDER, REVISION]);
const ALL = Symbol('all');
const als = new AsyncLocalStorage();
const isCurrentTransaction = (ctx, projectId) => ctx?.project_id === projectId && ctx.entry?.active === ctx.tx;

const idCol = t => (t === 'sa_projects' ? 'id' : 'project_id');
const keyString = (t, row) => JSON.stringify(keyCols(t).map(c => row[c]));
const keyObject = (t, ks) => { const v = JSON.parse(ks); return Object.fromEntries(keyCols(t).map((c, i) => [c, v[i]])); };
const affectedOf = v => (v === undefined ? ALL : Array.isArray(v) ? new Set(v) : new Set([v]));
const errText = e => String(e?.message || e);
// Log fields of a failure: supabase.mjs puts the HTTP status and the database's own message on its STORE_ERROR errors.
const errFields = e => ({ error: errText(e), status: e?.status ?? null, detail: e?.detail ?? null });

// Same validation errors as memory.mjs / supabase.mjs.
function checkOptions(table, o) {
  if (o.limit !== undefined && (!Number.isInteger(o.limit) || o.limit < 0)) throw new Error('STORE_INVALID_LIMIT');
  if (o.columns && (table !== 'sa_sources' || !Array.isArray(o.columns) || !o.columns.length
    || o.columns.some(c => typeof c !== 'string' || !/^[a-z_][a-z0-9_]*$/.test(c)))) throw new Error('STORE_INVALID_COLUMNS');
}

// Caller's order ("col.asc,col.desc"), then the key columns ascending (as supabase.mjs appends them).
function orderSpec(table, order) {
  const spec = (order || '').split(',').filter(Boolean).map(part => {
    const [col, dir = 'asc'] = part.split('.');
    return { col, dir: dir === 'desc' ? -1 : 1 };
  });
  for (const c of keyCols(table)) if (!spec.some(s => s.col === c)) spec.push({ col: c, dir: 1 });
  return spec;
}

function sortRows(table, rows, order) {
  const spec = orderSpec(table, order);
  return rows.slice().sort((a, b) => {
    for (const { col, dir } of spec) {
      const n = compareValues(a[col], b[col]) * dir;
      if (n) return n;
    }
    return 0;
  });
}

function finalize(table, rows, o) {
  let out = rows.filter(r => visibleRow(table, r, !!o.includeRetired));
  out = sortRows(table, out, o.order);
  if (o.limit !== undefined) out = out.slice(0, o.limit);
  if (o.columns) return out.map(r => Object.fromEntries(o.columns.map(c => [c, r[c]])));
  return out;
}

// Applies one batch of durable records to the base tables: upserts in table order, deletes in reverse, then mark job 1.
async function applyRecords(base, recs) {
  const merged = new Map();
  let ops = 0;
  for (const rec of recs) for (const op of rec.ops) {
    ops++;
    if (op.t === REVISION) continue;
    merged.set(op.t + '\n' + keyString(op.t, op.k), op);   // last op per key wins
  }
  const upserts = new Map(APPLY_ORDER.map(t => [t, []]));
  const removes = new Map(APPLY_ORDER.map(t => [t, []]));
  for (const op of merged.values()) (op.r ? upserts : removes).get(op.t).push(op.r ?? op.k);
  for (const t of APPLY_ORDER) if (upserts.get(t).length) await base.bulkUpsert(t, upserts.get(t));
  for (const t of [...APPLY_ORDER].reverse()) if (removes.get(t).length) await base.bulkRemove(t, removes.get(t));
  await base.updateWhere('sa_runs', { id: recs.map(r => r.id) }, { job: 1, finished_at: new Date().toISOString() });
  return { ops };
}

// retryDelayMs(attempt): the wait before the applier tries a failed batch again (default 1 s, 2 s, 4 s ... 30 s).
export function createCommitStore({ base, enabled = () => true, log = () => {}, idleMs = 30 * 60 * 1000,
  retryDelayMs = attempt => Math.min(30000, 1000 * 2 ** attempt) }) {
  const copies = new Map();       // project id -> Promise<entry>; entry = { store, active, epoch }
  const proj = new Map();         // project id -> { queue, writing, pending, applying, seq, epoch, failure, applyError }
  const tails = new Map();        // project id -> mutex tail
  const held = new Map();         // project id -> lock holders + waiters (a project is idle only when absent)
  const lastUsed = new Map();     // project id -> time of its last transaction (or of its load)
  const lastRevision = new Map(); // project id -> highest revision this process has committed
  const inBase = new Map();       // project id -> true once its sa_projects row is known to exist in base (FK for commit records)
  const totals = { commits: 0, groups: 0, applied: 0 };
  const isOn = p => typeof p === 'string' && enabled(p);
  let sweeper = null;

  const stateOf = p => {
    let st = proj.get(p);
    if (!st) proj.set(p, st = { queue: [], writing: null, pending: [], applying: null, seq: 0, epoch: 0, failure: null, applyError: null, applyWake: null });
    return st;
  };

  // One mutex per project. acquire() resolves to the release function.
  function acquire(p) {
    const prev = tails.get(p) ?? Promise.resolve();
    let release;
    const mine = new Promise(resolve => { release = resolve; });
    tails.set(p, prev.then(() => mine));
    held.set(p, (held.get(p) ?? 0) + 1);
    let done = false;
    return prev.then(() => () => {
      if (done) return;
      done = true;
      const n = held.get(p) - 1;
      if (n) held.set(p, n); else held.delete(p);
      release();
    });
  }

  const keyOf = (t, ks) => keyObject(t, ks);

  function newEntry() {
    const entry = { store: null, active: null, epoch: 0 };
    entry.store = createMemoryStore({
      onChange: (t, ks, before) => {
        const tx = entry.active;
        if (!tx) return;
        const id = t + '\n' + ks;
        if (!tx.touched.has(id)) tx.touched.set(id, { t, ks, key: keyOf(t, ks), before });
      },
    });
    return entry;
  }

  // Waits until the project has no queued/running durable write and no running applier.
  async function settle(p) {
    const st = proj.get(p);
    if (!st) return;
    while (st.writing || st.applying) await (st.writing || st.applying);
  }

  async function loadCopy(p) {
    for (;;) {
      await settle(p);
      const st = stateOf(p);
      const startEpoch = st.epoch;
      const entry = newEntry();
      const now = new Date().toISOString();
      const pr = await base.get('sa_projects', { id: p }, { includeRetired: true });
      if (pr) { inBase.set(p, true); entry.store._put('sa_projects', keyString('sa_projects', pr), pr); }
      for (const t of LOAD_TABLES) {
        for (const row of await base.list(t, { project_id: p }, { includeRetired: true })) entry.store._put(t, keyString(t, row), row);
      }
      const rev = (await base.list(REVISION, { project_id: p }))[0];
      const revision = Math.max(rev?.revision ?? 0, lastRevision.get(p) ?? 0);
      entry.store._put(REVISION, keyString(REVISION, { project_id: p }),
        { ...(rev ?? {}), project_id: p, revision, updated_at: rev?.updated_at ?? now });
      if (st.epoch === startEpoch) { entry.epoch = st.epoch; return entry; }
    }
  }

  function ensureLoaded(p) {
    let pr = copies.get(p);
    if (!pr) {
      pr = loadCopy(p).catch(error => { if (copies.get(p) === pr) copies.delete(p); throw error; });
      copies.set(p, pr);
      lastUsed.set(p, Date.now());
      if (!sweeper) { sweeper = setInterval(evictIdle, Math.min(idleMs, 60000)); sweeper.unref?.(); }
    }
    return pr;
  }

  // The loaded memory copy of p, or null when none is loaded (or its load failed). Never starts a load.
  async function loadedCopy(p) {
    const pr = copies.get(p);
    if (!pr) return null;
    try { return await pr; } catch { return null; }
  }

  // Drops the copy of every project with no transaction for idleMs and no lock holder, queued write or applier.
  // lastRevision is kept: the base never stores revisions, so a reload would restart them at 0.
  function evictIdle() {
    const cutoff = Date.now() - idleMs;
    for (const p of [...copies.keys()]) {
      if ((lastUsed.get(p) ?? 0) > cutoff || held.has(p)) continue;
      const st = proj.get(p);
      if (st && (st.writing || st.applying || st.queue.length || st.pending.length)) continue;
      copies.delete(p);
      tails.delete(p);
      lastUsed.delete(p);
      proj.delete(p);
      log({ event: 'commit_store_evicted', project_id: p });
    }
  }

  // Net delta of a transaction: final raw row per touched key, only where it differs from the before-image.
  async function delta(entry, tx) {
    const ops = [];
    for (const t of tx.touched.values()) {
      if (t.t === REVISION) continue;
      const cur = (await entry.store.get(t.t, t.key, { includeRetired: true })) ?? null;
      if (!isDeepStrictEqual(t.before ?? null, cur)) ops.push({ t: t.t, k: t.key, r: cur });
    }
    return ops;
  }

  function undo(entry, tx) {
    for (const t of tx.touched.values()) entry.store._put(t.t, t.ks, t.before);
  }

  async function insertRun(record) {
    for (let attempt = 0; ; attempt++) {
      const id = runId();
      try { await base.insert('sa_runs', { id, ...record }); return id; }
      catch (error) { if (error.message !== 'CONFLICT' || attempt >= 5) throw error; }
    }
  }

  // Commit records are internal: run reads never see them (only an explicit kind 'graph_commit' read does).
  const isGraph = row => row?.kind === 'graph_commit';
  async function getRun(key, opts) {
    const row = await base.get('sa_runs', key, opts);
    return isGraph(row) ? null : row ?? null;
  }
  async function listRuns(where, opts) {
    if (where?.kind === 'graph_commit') return base.list('sa_runs', where, opts);
    checkOptions('sa_runs', opts ?? {});
    const { limit, ...rest } = opts ?? {};
    const rows = (await base.list('sa_runs', where, rest)).filter(r => !isGraph(r));
    return limit === undefined ? rows : rows.slice(0, limit);
  }

  // Durable writer: takes everything queued, stores it as one sa_runs row (group commit).
  function enqueue(p, st, epoch, seq, ops) {
    return new Promise((resolve, reject) => {
      if (epoch !== st.epoch) return reject(st.failure ?? new Error('COMMIT_STORE_RESET'));
      st.queue.push({ epoch, seq, ops, resolve, reject });
      if (!st.writing) st.writing = writeLoop(p, st);
    });
  }

  async function writeLoop(p, st) {
    while (st.queue.length) await writeBatch(p, st, st.queue.splice(0));
    st.writing = null;
  }

  // sa_runs.project_id is a foreign key to sa_projects: the project row must be in base before its commit record is inserted.
  // The row comes from this batch when it has one (and is upserted now), else from one base read when not yet known.
  async function ensureProjectRow(p, ops) {
    if (inBase.get(p)) return;
    let row = null;
    for (const op of ops) if (op.t === 'sa_projects' && op.r && op.r.id === p) row = op.r;
    if (row) await base.bulkUpsert('sa_projects', [row]);
    else row = await base.get('sa_projects', { id: p }, { includeRetired: true });
    if (row) inBase.set(p, true);
  }

  async function writeBatch(p, st, batch) {
    const live = [];
    for (const item of batch) {
      if (item.epoch === st.epoch) live.push(item);
      else item.reject(st.failure ?? new Error('COMMIT_STORE_RESET'));
    }
    if (!live.length) return;
    const record = {
      project_id: p, kind: 'graph_commit', status: 'done', job: 0, jobs: live.length,
      result: { project_id: p, seq_from: live[0].seq, seq_to: live[live.length - 1].seq, ops: live.flatMap(i => i.ops) },
      error: null, finished_at: null,
    };
    let id;
    try {
      await ensureProjectRow(p, record.result.ops);
      id = await insertRun(record);
    } catch (error) {
      // Later commits were built on this one: drop the copy, reject this batch and everything queued after it.
      st.failure = error;
      st.epoch++;
      copies.delete(p);
      for (const item of live) item.reject(error);
      log({ event: 'commit_store_failed', project_id: p, ...errFields(error) });
      return;
    }
    totals.groups++;
    totals.commits += live.length;
    for (const item of live) item.resolve();
    st.pending.push({ id, ops: record.result.ops, n: live.length });
    if (!st.applying) st.applying = applyLoop(p, st);
  }

  async function applyLoop(p, st) {
    while (st.pending.length) await applyWithRetry(p, st, st.pending.splice(0));
    st.applying = null;
  }

  // The applier's last failure of a project, kept until a batch applies: why its save is stuck, and since when.
  function noteApplyError(st, error) {
    st.applyError = { detail: error?.detail ?? errText(error), status: error?.status ?? null,
      attempts: (st.applyError?.attempts ?? 0) + 1, since: st.applyError?.since ?? new Date().toISOString() };
  }
  const applyErrorOf = p => { const e = proj.get(p)?.applyError; return e ? { apply_error: { ...e } } : {}; };

  async function applyWithRetry(p, st, recs) {
    const ops = recs.reduce((n, r) => n + r.ops.length, 0);
    for (let attempt = 0; ; attempt++) {
      const t0 = Date.now();
      try {
        await applyRecords(base, recs);
        totals.applied += recs.length;
        st.applyError = null;
        log({ event: 'commit_applied', project_id: p, records: recs.length, ops, ms: Date.now() - t0 });
        return;
      } catch (error) {
        noteApplyError(st, error);
        log({ event: 'commit_apply_failed', project_id: p, attempt, ...errFields(error) });
        // Interruptible backoff: recoverProject() wakes this wait so an agent retry lands now, not in 30 s.
        await new Promise(resolve => {
          const timer = setTimeout(() => { st.applyWake = null; resolve(); }, retryDelayMs(attempt));
          timer.unref?.();
          st.applyWake = () => { clearTimeout(timer); st.applyWake = null; resolve(); };
        });
      }
    }
  }

  // One transaction on project p: fn runs against the memory copy; the delta is durable before this resolves.
  async function runTx(p, fn) {
    const release = await acquire(p);
    let durable = null, result;
    try {
      const entry = await ensureLoaded(p);
      lastUsed.set(p, Date.now());
      const st = stateOf(p);
      const tx = { touched: new Map() };
      let ops;
      entry.active = tx;
      try {
        result = await als.run({ project_id: p, entry, tx }, fn);
        ops = await delta(entry, tx);
      } catch (error) {
        undo(entry, tx);
        throw error;
      } finally {
        entry.active = null;
      }
      if (ops.length) {
        const seq = ++st.seq;
        const rev = await entry.store.get(REVISION, { project_id: p });
        const revision = (rev?.revision ?? 0) + 1;
        entry.store._put(REVISION, keyString(REVISION, { project_id: p }),
          { ...(rev ?? {}), project_id: p, revision, updated_at: new Date().toISOString() });
        lastRevision.set(p, revision);
        durable = enqueue(p, st, entry.epoch, seq, ops);   // synchronous push, so queue order = seq order
      }
    } finally {
      release();
    }
    if (durable) {
      await durable;
      try { api.onCommit?.(p); } catch { /* listeners never fail a commit */ }
    }
    return result;
  }

  async function writeProject(p, op) {
    const ctx = als.getStore();
    if (isCurrentTransaction(ctx, p)) return op(ctx.entry);
    return runTx(p, () => op(als.getStore().entry));
  }

  async function readProject(p, fn) {
    const ctx = als.getStore();
    if (isCurrentTransaction(ctx, p)) return fn(ctx.entry);
    const release = await acquire(p);
    try { return await fn(await ensureLoaded(p)); }
    finally { release(); }
  }

  // Base write that can touch loaded projects: wait for them to settle, write, then drop their copies.
  async function baseWrite(table, affected, op) {
    const ctx = als.getStore();
    const targets = [...copies.keys()].filter(p => affected === ALL || affected.has(p)).sort();
    if (ctx && targets.includes(ctx.project_id)) throw new Error('COMMIT_STORE_BASE_WRITE_IN_TRANSACTION');
    const releases = [];
    try {
      for (const p of targets) releases.push(await acquire(p));
      for (const p of targets) await settle(p);
      const out = await op();
      for (const p of targets) copies.delete(p);
      if (targets.length) log({ event: 'commit_store_base_write', table, projects: targets });
      return out;
    } finally {
      releases.forEach(r => r());
    }
  }

  // Reads with no single project id (or an array): base rows, with every loaded project replaced by its memory rows.
  async function overlayList(table, where, o) {
    const idc = idCol(table), pv = where[idc], ctx = als.getStore();
    const cands = [...copies.keys()].filter(p => pv === undefined || (Array.isArray(pv) ? pv.includes(p) : pv === p)).sort();
    const releases = [];
    try {
      // Outside a transaction every candidate is locked. Inside one, other projects are NOT locked (two transactions
      // that each read the other's project would deadlock): their loaded copies are read as they are.
      if (!ctx) for (const p of cands) releases.push(await acquire(p));
      const rows = await base.list(table, where, { includeRetired: true });
      const mem = [], used = new Set();
      for (const p of cands) {
        let entry;
        if (ctx?.project_id === p) entry = ctx.entry;
        else if (ctx) entry = await loadedCopy(p);
        else entry = await ensureLoaded(p);
        if (!entry) continue;   // load failed: keep this project's base rows
        used.add(p);
        mem.push(...await entry.store.list(table, where, { includeRetired: true }));
      }
      return finalize(table, [...rows.filter(r => !used.has(r[idc])), ...mem], o);
    } finally {
      releases.forEach(r => r());
    }
  }

  // Owner of project p without loading it: from the memory copy when one is loaded, else from the base row.
  async function projectMetadata(p) {
    if (typeof p !== 'string') return null;
    const entry = await loadedCopy(p);
    return entry ? entry.store.get('sa_projects', { id: p }) : base.get('sa_projects', { id: p });
  }
  const ownerOf = async p => (await projectMetadata(p))?.owner_id ?? null;

  // Bulk upsert / remove: rows of enabled projects go to memory transactions, the rest to base.
  async function bulkWrite(table, rows, method) {
    if (!rows.length) return 0;
    const idc = idCol(table), groups = new Map(), rest = [];
    for (const r of rows) {
      const p = r?.[idc];
      if (isOn(p)) { if (!groups.has(p)) groups.set(p, []); groups.get(p).push(r); }
      else rest.push(r);
    }
    let n = 0;
    for (const [p, g] of groups) n += await writeProject(p, e => e.store[method](table, g));
    if (rest.length) {
      const affected = rest.some(r => r?.[idc] === undefined) ? ALL : new Set(rest.map(r => r[idc]));
      n += await baseWrite(table, affected, () => base[method](table, rest));
    }
    return n;
  }

  const api = {
    kind: 'commit',
    commit: true,
    onCommit: null,

    // agent: Roxy. Lifecycle operations must not journal into the graph they erase.
    async lifecycle(p, fn) {
      if (isCurrentTransaction(als.getStore(), p)) throw new Error('LIFECYCLE_IN_GRAPH_TRANSACTION');
      const release = await acquire(p);
      try {
        await settle(p);
        return await fn(base);
      } finally {
        copies.delete(p);
        inBase.delete(p);
        release();
      }
    },

    // True while a durable write of project p is queued or its records are still being applied to the base tables.
    busy(p) {
      const st = proj.get(p);
      return !!st && !!(st.writing || st.applying || st.queue.length || st.pending.length);
    },

    async transaction(p, fn) {
      if (!isOn(p)) return fn();
      if (isCurrentTransaction(als.getStore(), p)) return fn();
      return runTx(p, fn);
    },

    async insert(table, row) {
      if (!PROJECT_TABLES.has(table)) return base.insert(table, row);
      const p = row?.[idCol(table)];
      if (isOn(p)) return writeProject(p, e => e.store.insert(table, row));
      return baseWrite(table, affectedOf(p), () => base.insert(table, row));
    },

    async get(table, key, opts) {
      if (table === 'sa_runs') return getRun(key, opts);
      if (!PROJECT_TABLES.has(table)) return base.get(table, key, opts);
      const p = key?.[idCol(table)];
      if (isOn(p)) return readProject(p, e => e.store.get(table, key, opts));
      return base.get(table, key, opts);
    },

    async list(table, where = {}, opts = {}) {
      if (table === 'sa_runs') return listRuns(where, opts);
      if (!PROJECT_TABLES.has(table)) return base.list(table, where, opts);
      const o = opts ?? {};
      checkOptions(table, o);
      if (o.limit === 0) return [];
      const p = where?.[idCol(table)];
      if (typeof p === 'string') {
        if (!enabled(p)) return base.list(table, where, opts);
        // filter, sort and limit on references, then copy only what is returned (a copy of every row per read made
        // each read O(table) in clones)
        // a limited read is filtered, ordered and cut in the memory copy (same order as finalize: key columns break ties);
        // the visibility is the caller's, so retired rows do not take up slots of the limit
        const refs = o.limit === undefined ? { includeRetired: true }
          : { includeRetired: !!o.includeRetired, limit: o.limit, order: orderSpec(table, o.order).map(x => `${x.col}.${x.dir < 0 ? 'desc' : 'asc'}`).join(',') };
        return readProject(p, async e => structuredClone(finalize(table, e.store._refs(table, where, refs), o)));
      }
      return overlayList(table, where, o);
    },

    async update(table, key, patch, match) {
      if (!PROJECT_TABLES.has(table)) return base.update(table, key, patch, match);
      const p = key?.[idCol(table)];
      if (isOn(p)) return writeProject(p, e => e.store.update(table, key, patch, match));
      return base.update(table, key, patch, match);
    },

    async remove(table, where) {
      if (!PROJECT_TABLES.has(table)) return base.remove(table, where);
      const p = where?.[idCol(table)];
      if (isOn(p)) return writeProject(p, e => e.store.remove(table, where));
      return baseWrite(table, affectedOf(p), () => base.remove(table, where));
    },

    async updateWhere(table, where, patch) {
      if (!PROJECT_TABLES.has(table)) return base.updateWhere(table, where, patch);
      if (!where || !Object.keys(where).length) throw new Error('STORE_UPDATE_NEEDS_FILTER');
      const p = where[idCol(table)];
      if (isOn(p)) return writeProject(p, e => e.store.updateWhere(table, where, patch));
      return baseWrite(table, affectedOf(p), () => base.updateWhere(table, where, patch));
    },

    async bulkUpsert(table, rows) {
      if (!PROJECT_TABLES.has(table)) return base.bulkUpsert(table, rows);
      return bulkWrite(table, rows, 'bulkUpsert');
    },

    async bulkRemove(table, keys) {
      if (!PROJECT_TABLES.has(table)) return base.bulkRemove(table, keys);
      return bulkWrite(table, keys, 'bulkRemove');
    },

    // Start-up: apply every stored graph_commit record that is not applied yet, in creation order.
    async recover() {
      const rows = await base.list('sa_runs', { kind: 'graph_commit', job: 0 }, { order: 'created_at.asc' });
      rows.sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : 0)
        || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
      const groups = new Map();
      let ops = 0;
      for (const row of rows) {
        const p = row.project_id ?? row.result?.project_id;
        if (!enabled(p)) continue;   // another instance's project (SA_COMMIT_SAVE_INCLUDE / _EXCLUDE)
        if (!groups.has(p)) groups.set(p, []);
        groups.get(p).push({ id: row.id, ops: row.result?.ops ?? [] });
        ops += row.result?.ops?.length ?? 0;
      }
      const records = [...groups.values()].reduce((n, r) => n + r.length, 0);
      // One project that cannot apply must not stop the others: it goes on the ordinary retry loop, so it heals once the cause is fixed.
      const failed = [];
      for (const [p, recs] of groups) {
        try {
          await applyRecords(base, recs);
          copies.delete(p);
          log({ event: 'commit_recovered', project_id: p, records: recs.length });
        } catch (error) {
          failed.push(p);
          log({ event: 'commit_recover_project_failed', project_id: p, records: recs.length, ...errFields(error) });
          const st = stateOf(p);
          noteApplyError(st, error);
          st.pending.push(...recs.map(r => ({ id: r.id, ops: r.ops, n: 1 })));
          if (!st.applying) st.applying = applyLoop(p, st);
        }
      }
      return { records, projects: groups.size, ops, failed };
    },

    /**
     * Agent-callable save recovery for ONE project (audit B4): the at-runtime counterpart of recover().
     * Durable graph_commit rows with no applier loop in this process (written by another instance, or left
     * behind a restart this process never recovered) would otherwise sit at job 0 forever - readback could
     * only report them pending. This applies them once, now. When this process already has the project in
     * flight it never double-applies: it wakes a sleeping retry instead and says so. A failed attempt joins
     * the ordinary retry loop, exactly as a failed start-up recover() does.
     */
    async recoverProject(p) {
      if (!isOn(p)) return { project_id: p, outcome: 'commit_store_off', records: 0 };
      const release = await acquire(p);
      try {
        const st = proj.get(p);
        if (st && (st.writing || st.applying || st.queue.length || st.pending.length)) {
          const woken = typeof st.applyWake === 'function';
          if (woken) st.applyWake();
          const rows = await base.list('sa_runs', { project_id: p, kind: 'graph_commit', job: 0 });
          return { project_id: p, outcome: 'already_retrying', woken, records: rows.length, ...applyErrorOf(p) };
        }
        const rows = await base.list('sa_runs', { project_id: p, kind: 'graph_commit', job: 0 }, { order: 'created_at.asc' });
        rows.sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : 0)
          || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
        if (!rows.length) return { project_id: p, outcome: 'nothing_pending', records: 0 };
        const recs = rows.map(row => ({ id: row.id, ops: row.result?.ops ?? [] }));
        try {
          const { ops } = await applyRecords(base, recs);
          copies.delete(p);
          const done = proj.get(p);
          if (done) done.applyError = null;
          log({ event: 'commit_project_recovered', project_id: p, records: recs.length, ops });
          return { project_id: p, outcome: 'applied', records: recs.length, ops };
        } catch (error) {
          const failed = stateOf(p);
          noteApplyError(failed, error);
          failed.pending.push(...recs.map(r => ({ id: r.id, ops: r.ops, n: 1 })));
          if (!failed.applying) failed.applying = applyLoop(p, failed);
          log({ event: 'commit_project_recover_failed', project_id: p, records: recs.length, ...errFields(error) });
          return { project_id: p, outcome: 'still_pending', records: recs.length, ...applyErrorOf(p) };
        }
      } finally {
        release();
      }
    },

    // Resolves when every queued commit of every project is durable and applied.
    async flush() {
      for (;;) {
        const ps = new Set([...copies.keys(), ...proj.keys()]);
        for (const p of ps) (await acquire(p))();   // let in-flight transactions finish and enqueue
        const busy = [...ps].filter(p => { const st = proj.get(p); return st && (st.writing || st.applying); });
        if (!busy.length) return;
        await Promise.all(busy.map(settle));
      }
    },

    // Read the backing tables, not the per-project memory copy. This is the
    // read-after-write receipt used by graph completion status.
    async canonicalGraphReadback(p, { waitMs = 8000 } = {}) {
      if (!isOn(p)) return canonicalCounts(base, p);
      const release = await acquire(p);
      try {
        let timer;
        const applied = await Promise.race([
          settle(p).then(() => true, () => false),
          new Promise(resolve => { timer = setTimeout(() => resolve(false), Math.max(0, waitMs)); }),
        ]).finally(() => clearTimeout(timer));
        // apply_error (only while the applier is failing): {detail, status, attempts, since} of its last failure
        if (!applied || this.busy(p)) return { status: 'pending', pending_commits: (await base.list('sa_runs', { project_id: p, kind: 'graph_commit', job: 0 })).length, counts: null, ...applyErrorOf(p) };
        const pending = await base.list('sa_runs', { project_id: p, kind: 'graph_commit', job: 0 });
        if (pending.length) return { status: 'pending', pending_commits: pending.length, counts: null, ...applyErrorOf(p) };
        return canonicalCounts(base, p);
      } finally {
        release();
      }
    },

    ownerOf,
    projectMetadata,

    stats() {
      return { loaded: [...copies.keys()], commits: totals.commits, groups: totals.groups, applied: totals.applied,
        apply_errors: Object.fromEntries([...proj].filter(([, st]) => st.applyError).map(([p, st]) => [p, { ...st.applyError }])) };
    },
  };

  // Every other base method (e.g. verifyLegacySdkToken) is forwarded, bound to the base.
  for (const k of Object.keys(base)) {
    if (k in api || typeof base[k] !== 'function') continue;
    api[k] = (...args) => base[k](...args);
  }
  return api;
}

async function canonicalCounts(base, projectId) {
  const [nodes, edges, timePoints, sources] = await Promise.all([
    base.list('sa_nodes', { project_id: projectId }),
    base.list('sa_edges', { project_id: projectId }),
    base.list('sa_time_points', { project_id: projectId }),
    base.list('sa_sources', { project_id: projectId }),
  ]);
  const counts = { nodes: nodes.length, edges: edges.length, time_points: timePoints.length, sources: sources.length };
  return { status: counts.nodes > 0 ? 'saved' : 'empty', pending_commits: 0, counts };
}
