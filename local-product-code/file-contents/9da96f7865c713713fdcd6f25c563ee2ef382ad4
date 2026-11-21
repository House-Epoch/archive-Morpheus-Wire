// The memory store's indexed reads (equality buckets, sorted lists for a small ordered limit) against a plain scan of the
// same rows: random writes, then every query shape, with and without retired rows, checked after each batch of writes.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore, compareValues } from '../../service/sa/store/memory.mjs';
import { visibleRow } from '../../service/sa/store/tables.mjs';

// deterministic PRNG (mulberry32)
function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// the reference: every raw row in table order, filtered like list() and ordered like list() (ties keep table order)
function naive(store, table, where, { order, limit, includeRetired = false } = {}) {
  const spec = (order || '').split(',').filter(Boolean).map(p => { const [col, dir = 'asc'] = p.split('.'); return { col, dir: dir === 'desc' ? -1 : 1 }; });
  const matchesWhere = row => Object.entries(where).every(([c, v]) => (Array.isArray(v) ? v.includes(row[c]) : row[c] === v));
  let out = store._rows(table).filter(r => matchesWhere(r) && visibleRow(table, r, includeRetired));
  out = out.map((row, at) => ({ row, at })).sort((a, b) => {
    for (const { col, dir } of spec) {
      const n = compareValues(a.row[col], b.row[col]) * dir;
      if (n) return n;
    }
    return a.at - b.at;
  }).map(x => x.row);
  return limit ? out.slice(0, limit) : out;
}

const PROJECTS = ['p1', 'p2'], KINDS = ['a', 'b'], NODES = ['n1', 'n2', 'n3', null], STATUSES = ['open', 'resolved', 'dismissed'], MESSAGES = ['m1', 'm2', 'm3'];
const FLAG_QUERIES = [
  [{ project_id: 'p1' }, { order: 'id.desc', limit: 1 }],
  [{ project_id: 'p2' }, { order: 'id.desc', limit: 1 }],
  [{ project_id: 'p1' }, { order: 'id.desc', limit: 3 }],
  [{ project_id: 'p1', status: 'open' }, { order: 'id.asc' }],
  [{ project_id: 'p1', status: 'open', kind: 'a', node: null }, {}],
  [{ project_id: 'p2', kind: 'b', node: 'n1', status: 'open' }, { order: 'id.asc' }],
  [{ project_id: 'p1', kind: 'a', node: 'n2', status: 'dismissed' }, {}],
  [{ project_id: 'p1', status: ['open', 'dismissed'] }, { order: 'message.asc,id.desc', limit: 4 }],   // ties on message
  [{ project_id: 'p2', status: 'resolved' }, { order: 'message.desc', limit: 2 }],
  [{ project_id: 'p1' }, { order: 'status.asc,id.desc' }],
  [{ project_id: 'p1' }, { order: 'node.asc', limit: 5 }],                                             // null values
  [{ project_id: 'p1', kind: 'a' }, { order: 'id.desc', limit: 2, includeRetired: true }],
  [{ id: ['F00001', 'F00004', 'F00009'] }, { order: 'id.asc' }],
  [{ project_id: 'p1', node: 'n3' }, { order: 'id.desc', limit: 1 }],
  [{ kind: 'b' }, { order: 'id.desc', limit: 2 }],
];
const NODE_QUERIES = [
  [{ project_id: 'p1' }, { order: 'version.desc', limit: 2 }],
  [{ project_id: 'p1' }, { order: 'version.desc', limit: 2, includeRetired: true }],
  [{ project_id: 'p1', kind: 'characters' }, { order: 'name.asc' }],
  [{ project_id: 'p2', kind: 'characters' }, { order: 'version.asc', limit: 3 }],
];

test('indexed reads of the memory store match a plain scan through random writes', async () => {
  const r = rng(20261024);
  const store = createMemoryStore();
  let flagN = 0, nodeN = 0;
  const pick = xs => xs[Math.floor(r() * xs.length)];
  const check = async step => {
    for (const [where, o] of FLAG_QUERIES) {
      const got = await store.list('sa_flags', where, o);
      assert.deepEqual(got, naive(store, 'sa_flags', where, o), `step ${step}: sa_flags ${JSON.stringify(where)} ${JSON.stringify(o)}`);
    }
    for (const [where, o] of NODE_QUERIES) {
      const got = await store.list('sa_nodes', where, o);
      assert.deepEqual(got, naive(store, 'sa_nodes', where, o), `step ${step}: sa_nodes ${JSON.stringify(where)} ${JSON.stringify(o)}`);
    }
  };
  for (let step = 0; step < 300; step++) {
    const op = r();
    if (op < 0.35) {
      flagN++;
      await store.insert('sa_flags', { project_id: pick(PROJECTS), id: `F${String(flagN).padStart(5, '0')}`, source: 'system', kind: pick(KINDS),
        node: pick(NODES), message: pick(MESSAGES), status: pick(STATUSES), resolved_at: null });
    } else if (op < 0.5) {
      const rows = store._rows('sa_flags');
      if (rows.length) {
        const row = pick(rows);
        await store.update('sa_flags', { project_id: row.project_id, id: row.id }, { status: pick(STATUSES) }, r() < 0.5 ? { status: row.status } : {});
      }
    } else if (op < 0.6) {
      await store.updateWhere('sa_flags', { project_id: pick(PROJECTS), kind: pick(KINDS) }, { message: pick(MESSAGES) });
    } else if (op < 0.7) {
      const rows = store._rows('sa_flags');
      if (rows.length) await store.bulkRemove('sa_flags', [{ project_id: pick(rows).project_id, id: pick(rows).id }]);
    } else if (op < 0.75) {
      await store.remove('sa_flags', { project_id: pick(PROJECTS), status: 'dismissed', node: pick(NODES) });
    } else if (op < 0.85) {
      nodeN++;
      await store.bulkUpsert('sa_nodes', [{ project_id: pick(PROJECTS), id: `character_${nodeN}`, kind: pick(['characters', 'props']), name: pick(MESSAGES),
        version: Math.floor(r() * 5), fields: r() < 0.3 ? { _retired: true } : {} }]);
    } else {
      const rows = store._rows('sa_nodes');
      if (rows.length) {
        const row = pick(rows);
        await store.update('sa_nodes', { project_id: row.project_id, id: row.id }, { version: Math.floor(r() * 9) });
      }
    }
    if (step % 10 === 9) await check(step);
  }
  await check('end');
});
