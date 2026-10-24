import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runBinding } from './binding.mjs';
import { runStage2Mode } from '../stage2-modes.mjs';
import { loadDefs } from './schema.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
await loadDefs();

const CONFIG = { provider: 'test', repairModel: 'm-test', repairEffort: 'low', repairMaxTokens: 1000 };

// ---- in-memory Story Atom (same shape as binding.test.mjs): story_atom_graph + story_atom_change, versions enforced
function fakeSA({ tps, nodes, parents = {} }) {
  const st = {
    tps: tps.map((text, i) => ({ id: `time_point_${String(i + 1).padStart(4, '0')}`, order: i + 1, text })),
    nodes: new Map(), parents: { ...parents }, semantic: [], counter: 100,
  };
  for (const n of nodes) st.nodes.set(n.id, { version: 1, description: '', fields: {}, ...n });
  const calls = [];
  const snapshot = () => ({
    time_points: st.tps.map(t => ({ ...t })), nodes: [...st.nodes.values()].map(n => ({ ...n, fields: { ...n.fields } })),
    parents: structuredClone(st.parents), semantic: structuredClone(st.semantic), counts: {},
  });
  const client = {
    async call(name, args) {
      calls.push({ name, args: structuredClone(args) });
      if (name === 'story_atom_graph') return { structuredContent: snapshot() };
      if (name !== 'story_atom_change') throw new Error('unexpected tool ' + name);
      const rejected = [], bumped = new Set();
      const versions = new Map([...st.nodes].map(([id, n]) => [id, n.version]));
      let written = 0;
      for (const [kind, entries] of Object.entries(args.forms)) {
        if (/retire|delete/.test(kind)) { rejected.push({ kind, reason: 'forbidden' }); continue; }
        for (const e of entries) {
          if (kind === 'time_point') { const t = st.tps.find(x => x.id === e.time_point); if (t) { t.time_of_day = e.time_of_day; written++; } else rejected.push(e); continue; }
          if (kind === 'semantic_relation') {
            const n = st.nodes.get(e.node), target = st.nodes.get(e.target);
            if (!n || !target || e.expected_version !== versions.get(e.node)) { rejected.push({ ...e, reason: 'version' }); continue; }
            if (e.relation === 'same_as' && n.kind !== target.kind) { rejected.push({ ...e, reason: 'kind' }); continue; }
            st.semantic.push({ node: e.node, relation: e.relation, target: e.target, time_points: e.time_points, ...(e.position ? { position: e.position } : {}) });
            written++; bumped.add(e.node); continue;
          }
          if (e.node) {
            const n = st.nodes.get(e.node);
            if (!n || e.expected_version !== n.version) { rejected.push({ ...e, reason: 'version' }); continue; }
            if (e.born_from) st.parents[e.node] = e.born_from;
            if (e.worn_by) n.fields.worn_by = e.worn_by;
            if (e.parent !== undefined) n.fields.parent = e.parent;
            if (e.notes) n.fields.notes = [n.fields.notes, e.notes].filter(Boolean).join('\n');
            n.version++; written++; continue;
          }
          const id = `n_${++st.counter}`;
          st.nodes.set(id, { id, kind, name: e.name, version: 1, description: e.description ?? '', fields: {}, time_points: e.time_points ?? [] });
          written++;
        }
      }
      for (const id of bumped) st.nodes.get(id).version++;
      return { structuredContent: { written, rejected } };
    },
  };
  return { st, client, calls };
}
const changeCalls = sa => sa.calls.filter(c => c.name === 'story_atom_change').length;

// the call type is the prefix of the prompt_cache_key (callType_tier1hash_tier2hash)
function typeOf(cacheKey) {
  const callType = cacheKey.replace(/_[0-9a-f]{8}_[0-9a-f]{8}$/, '');
  const m = /^binding_(tiebreak|reconcile)_(.+)$/.exec(callType);
  return m ? `${m[1]}:${m[2]}` : callType.replace(/^binding_/, '');
}

/** Fake ask: respond({type, body}) returns the JSON answer. log holds one entry per model call. */
function fakeAsk(respond) {
  const log = [];
  const ask = async ({ messages, cacheKey }) => {
    const type = typeOf(cacheKey);
    const content = messages.at(-1).content;
    let body = { text: content };
    try { body = JSON.parse(content); } catch { /* plain text */ }
    log.push({ type });
    const out = respond({ type, body });
    return { text: JSON.stringify(out ?? {}), input: 10, output: 5, reasoning: 1, cached: 4, format: 'json_schema', cache_key: cacheKey };
  };
  return { ask, log, count: t => log.filter(l => l.type === t).length };
}

/**
 * In-memory checkpoint: a Map behind get/set. Values are stored as JSON text (as the file journal does) and read back parsed.
 * onSet(key) runs after each set, for the call table.
 */
function memCheckpoint(init = new Map(), onSet = () => {}) {
  const store = new Map([...init].map(([k, v]) => [k, JSON.stringify(v)]));
  const log = [];
  return {
    store, log,
    get: k => (store.has(k) ? JSON.parse(store.get(k)) : undefined),
    async set(k, v) { store.set(k, JSON.stringify(v)); log.push(k); onSet(k); },
  };
}

function run(sa, ask, checkpoint, extra = {}) {
  const records = [], reports = [];
  const ctx = {
    client: sa.client, project: 'p1', ask, checkpoint,
    config: { ...CONFIG, bindingDoubled: false, bindingPasses: 2, ...extra },
    record: async r => { records.push(r); }, report: r => { reports.push(r); },
  };
  return { ctx, records, reports, go: () => runBinding(ctx) };
}

const grp = (canonical, members) => ({ canonical, members, evidence: [], why: 'test' });
const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
const baseTps = [
  'INT. JULIE APARTMENT - NIGHT. JUL looks at her PHONE.',
  'JUL: Hello. She wears a RED COAT.',
  'IE: How are',
  'JULIE: you? EVAN (V.O.): I am late.',
  'EVAN MERCER enters the APARTMENT. HER RED COAT drips.',
  'EVAN grabs the JULIE\'S PHONE.',
  'LATER THAT NIGHT. They talk.',
  'Morning arrives. The kitchen glows.',
];

function scenario() {
  return fakeSA({
    tps: baseTps,
    nodes: [
      { id: 'c1', kind: 'characters', name: 'JUL', time_points: [t(0), t(1)] },
      { id: 'c2', kind: 'characters', name: 'IE', time_points: [t(2)] },
      { id: 'c3', kind: 'characters', name: 'JULIE MERCER', time_points: [t(3)] },
      { id: 'c4', kind: 'characters', name: 'EVAN', time_points: [t(3), t(5)] },
      { id: 'c5', kind: 'characters', name: 'MERCER', time_points: [t(4)] },
      { id: 'l1', kind: 'locations', name: 'INT. JULIE APARTMENT - NIGHT', time_points: [t(0)] },
      { id: 'l2', kind: 'locations', name: 'APARTMENT', time_points: [t(4)] },
      { id: 'p1', kind: 'props', name: 'PHONE', time_points: [t(0)] },
      { id: 'p2', kind: 'props', name: "JULIE'S PHONE", time_points: [t(5)] },
      { id: 'tod1', kind: 'time_of_day', name: 'NIGHT', time_points: [t(0)] },
      { id: 'tod2', kind: 'time_of_day', name: 'LATER THAT NIGHT', time_points: [t(6)] },
      { id: 'd1', kind: 'dialogue', name: 'Hello', time_points: [t(1)] },
      { id: 'd2', kind: 'dialogue', name: 'How are', time_points: [t(2)] },
      { id: 'd3', kind: 'dialogue', name: 'you?', time_points: [t(3)] },
      { id: 'd4', kind: 'dialogue', name: 'I am late.', time_points: [t(3)] },
      { id: 'a1', kind: 'action', name: 'JUL looks at her PHONE', time_points: [t(0)] },
      { id: 'a2', kind: 'action', name: 'EVAN grabs the phone', time_points: [t(5)] },
      { id: 'w1', kind: 'wardrobe', name: 'RED COAT', time_points: [t(1)] },
      { id: 'w2', kind: 'wardrobe', name: 'HER RED COAT', time_points: [t(4)] },
    ],
  });
}

function fullRespond({ type }) {
  switch (type) {
    case 'characters': return { groups: [grp('JULIE MERCER', ['c1', 'c2', 'c3'])] };
    case 'locations': return { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])] };
    case 'props': return { groups: [grp("JULIE'S PHONE", ['p1', 'p2'])] };
    case 'time_of_day': return {
      changes: [{ from: 'time_point_0001', reading: 'night', evidence: 'NIGHT' }, { from: 'time_point_0008', reading: 'morning', evidence: 'Morning' }],
      groups: [grp('LATER THAT NIGHT', ['tod1', 'tod2'])],
    };
    case 'dialogue': return {
      lines: [{ node: 'd1', speaker: 'c1' }, { node: 'd2', speaker: 'c2' }, { node: 'd3', speaker: 'c3' }, { node: 'd4', speaker: 'c4', off_screen: true }, { node: 'd1', speaker: 'zzz' }],
      continuations: [{ members: ['d2', 'd3'] }],
    };
    case 'action': return {
      actions: [{ node: 'a1', done_by: ['c1'], involves: ['p1'] }, { node: 'a2', done_by: ['c4', 'ghost'], involves: ['p2'] }],
      continuations: [],
    };
    case 'wardrobe': return { wardrobe: [{ node: 'w1', worn_by: ['c1'] }, { node: 'w2', worn_by: ['c5'] }], groups: [grp('HER RED COAT', ['w1', 'w2'])] };
    case 'mentions_characters': case 'mentions_locations': return { mentions: [] };
    default: throw new Error('unexpected call ' + type);
  }
}

// the keys of a full run with two passes, in the order they are set
const passKeys = p => [
  `binding.p${p}.r1.answers`, `binding.p${p}.r1.w.characters`, `binding.p${p}.r1.w.personas`, `binding.p${p}.r1.w.locations`,
  `binding.p${p}.r1.w.props`, `binding.p${p}.r1.w.time_point`, `binding.p${p}.r1.w.time_of_day`, `binding.p${p}.r1.w.mentions_characters`,
  `binding.p${p}.r1.w.mentions_locations`, `binding.p${p}.r1.w.parents`, `binding.p${p}.r1.w.marked`, `binding.p${p}.r1.done`,
  `binding.p${p}.r2.answers`, `binding.p${p}.r2.w.levels`, `binding.p${p}.r2.w.semantic`, `binding.p${p}.r2.done`,
];
const FULL_KEYS = [...passKeys(1), ...passKeys(2), 'binding.done'];

/** Count table: one row per checkpoint key set or step skipped, with the model and story_atom_change calls made since the row before. */
function callTable(title, events) {
  const rows = []; let pm = 0, pc = 0;
  for (const e of events) {
    rows.push({ key: e.key, status: e.action, models: e.models - pm, changes: e.changes - pc });
    pm = e.models; pc = e.changes;
  }
  const lines = [`\n${title}`, `${'checkpoint key'.padEnd(36)} ${'status'.padEnd(8)} ${'model'.padStart(6)} ${'write'.padStart(6)}`];
  for (const r of rows) lines.push(`${r.key.padEnd(36)} ${r.status.padEnd(8)} ${String(r.models).padStart(6)} ${String(r.changes).padStart(6)}`);
  lines.push(`${'total'.padEnd(36)} ${''.padEnd(8)} ${String(pm).padStart(6)} ${String(pc).padStart(6)}`);
  console.log(lines.join('\n'));
  return { models: pm, changes: pc };
}

test('(a) full run with an in-memory checkpoint: every key is set in order, then binding.done', async () => {
  const sa = scenario(), a = fakeAsk(fullRespond), cp = memCheckpoint();
  const r = run(sa, a.ask, cp);
  const out = await r.go();
  assert.ok(out.round1 && out.round2);
  assert.deepEqual(cp.log, FULL_KEYS);
  assert.equal(r.records.filter(x => x.kind === 'binding_error').length, 0);
  console.log('\nkeys set by a full run, in order:\n  ' + cp.log.join('\n  '));
});

test('(b) a second run with that checkpoint makes 0 model calls and 0 story_atom_change calls', async () => {
  const sa = scenario(), a = fakeAsk(fullRespond), cp = memCheckpoint();
  await run(sa, a.ask, cp).go();
  const before = sa.calls.length, changesBefore = changeCalls(sa);
  const a2 = fakeAsk(fullRespond), r2 = run(sa, a2.ask, cp);
  const out = await r2.go();
  assert.equal(a2.log.length, 0, 'model calls');
  assert.equal(changeCalls(sa) - changesBefore, 0, 'story_atom_change calls');
  assert.equal(sa.calls.length, before, 'no tool call at all (the stage returns on binding.done)');
  assert.deepEqual(r2.reports.map(e => e.type), ['step_skipped', 'mvg']);
  assert.deepEqual(r2.reports[0], { type: 'step_skipped', key: 'binding.done' });
  assert.equal(out.mvg_ms, r2.reports[1].ms_total);
});

test('(c) checkpoint with p1 r1 answers and w.characters only: no model call for p1 r1, characters skipped, the other p1 r1 writes run, then p1 r2 and pass 2', async () => {
  // the answers of the full run above: the model answers of pass 1 round 1 on the same (pre-write) graph
  const full = await (async () => { const s = scenario(), a = fakeAsk(fullRespond), c = memCheckpoint(); await run(s, a.ask, c).go(); return c; })();
  const answers = full.get('binding.p1.r1.answers');
  const sa = scenario(), a = fakeAsk(fullRespond);
  const events = [];
  const cp = memCheckpoint(new Map([['binding.p1.r1.answers', answers], ['binding.p1.r1.w.characters', true]]),
    k => events.push({ key: k, action: 'set', models: a.log.length, changes: changeCalls(sa) }));
  const r = run(sa, a.ask, cp);
  const base = r.ctx.report;
  r.ctx.report = e => { if (e.type === 'step_skipped') events.push({ key: e.key, action: 'skipped', models: a.log.length, changes: changeCalls(sa) }); base(e); };
  await r.go();

  // model calls: pass 1 round 1 makes none (answers restored); pass 1 round 2 and pass 2 make the usual calls
  assert.equal(a.count('characters'), 1, 'characters: pass 2 only');
  assert.equal(a.count('locations'), 1, 'locations: pass 2 only');
  assert.equal(a.count('props'), 1, 'props: pass 2 only');
  assert.equal(a.count('time_of_day'), 1, 'time_of_day: pass 2 only');
  assert.equal(a.count('dialogue'), 2);
  assert.equal(a.count('action'), 2);
  assert.equal(a.count('wardrobe'), 2);
  assert.equal(a.log.length, 10);

  // the characters write is skipped; every other pass 1 round 1 write runs and is set; then the rest of the run
  assert.ok(r.reports.some(e => e.type === 'step_skipped' && e.key === 'binding.p1.r1.w.characters'));
  assert.ok(r.reports.some(e => e.type === 'step_skipped' && e.key === 'binding.p1.r1.answers'));
  assert.equal(r.reports.filter(e => e.type === 'step_skipped').length, 2);
  assert.deepEqual(cp.log, FULL_KEYS.filter(k => k !== 'binding.p1.r1.answers' && k !== 'binding.p1.r1.w.characters'));
  assert.equal(r.records.filter(x => x.kind === 'binding_error').length, 0);

  const table = callTable('(d) model-call and write-call counts, resume case (c): each row is a checkpoint key set or a step skipped', events);
  assert.equal(table.models, 10);
  assert.ok(table.changes > 0);
});

test('(d) the same counts for a full run from nothing (for comparison)', async () => {
  const sa = scenario(), a = fakeAsk(fullRespond), events = [];
  const cp = memCheckpoint(new Map(), k => events.push({ key: k, action: 'set', models: a.log.length, changes: changeCalls(sa) }));
  await run(sa, a.ask, cp).go();
  const table = callTable('(d) model-call and write-call counts, full run from nothing', events);
  assert.equal(table.models, 14);
});

test('no checkpoint: the run is the same as today (14 model calls for two passes, no skips)', async () => {
  const sa = scenario(), a = fakeAsk(fullRespond);
  const r = run(sa, a.ask, undefined);
  await r.go();
  assert.equal(a.log.length, 14);
  assert.equal(r.reports.filter(e => e.type === 'step_skipped').length, 0);
});

test('runStage2Mode forwards the checkpoint to runBinding', async () => {
  const sa = scenario(), a = fakeAsk(fullRespond), cp = memCheckpoint();
  const r = run(sa, a.ask, cp, { bindingPasses: 1 });
  await runStage2Mode({ ...r.ctx, mode: 'binding' });
  assert.deepEqual(cp.log, [...passKeys(1), 'binding.done']);
});

// the locations row's model call is logged through record; a failing record gives that row the guard fallback (stats.error)
function failLocationsCalls(r, times) {
  const base = r.ctx.record;
  let left = times;
  r.ctx.record = async rec => {
    if (left > 0 && rec.kind === 'model' && rec.stage === 'binding_1_locations') { left--; throw new Error('record down'); }
    return base(rec);
  };
}

test('(e1) a row that fails once then succeeds: the round completes in one run with exactly one extra call for that row', async () => {
  const sa = scenario(), a = fakeAsk(fullRespond), cp = memCheckpoint();
  const r = run(sa, a.ask, cp);
  failLocationsCalls(r, 1);
  const out = await r.go();
  assert.ok(out.round1 && out.round2);
  // locations: pass 1 twice (the failed try and its retry), pass 2 once. Every other row ran once per pass as usual.
  assert.equal(a.count('locations'), 3, 'locations: pass 1 failed try + retry, and pass 2');
  assert.equal(a.count('characters'), 2);
  assert.equal(a.count('props'), 2);
  assert.equal(a.count('time_of_day'), 2);
  assert.equal(a.log.length, 15, 'the 14 calls of a full run plus one extra');
  assert.equal(r.records.filter(x => x.kind === 'binding_error').length, 1, 'the failed try is recorded as an error');
  assert.equal(cp.get('binding.done') !== undefined, true);
  assert.ok(changeCalls(sa) > 0);
});

test('(e2) a row that always fails: the round throws after 1 + 2 calls for that row; the good rows are stored; resume reruns only that row', async () => {
  const sa = scenario(), a = fakeAsk(fullRespond), cp = memCheckpoint();
  // the locations row fails on every try of run 1
  const r = run(sa, a.ask, cp);
  failLocationsCalls(r, Infinity);
  await assert.rejects(r.go(), /binding round 1 \(pass 1\) incomplete: locs failed/);
  assert.equal(a.count('locations'), 3, 'run 1 made the locations call 1 + 2 retries, then stopped');
  assert.equal(a.count('characters'), 1, 'the other rows ran once, not again');
  assert.equal(changeCalls(sa), 0, 'the failed round wrote nothing');
  assert.equal(cp.get('binding.done'), undefined);
  assert.equal(cp.get('binding.p1.r1.done'), undefined);
  assert.deepEqual(Object.keys(cp.get('binding.p1.r1.answers')).sort(), ['charMentions', 'chars', 'locMentions', 'props', 'tod']);

  const a2 = fakeAsk(fullRespond), r2 = run(sa, a2.ask, cp);
  const out = await r2.go();
  assert.ok(out.round1 && out.round2);
  // pass 1 round 1: locations is the only missing row; the stored rows are reused. pass 2 and pass 1 round 2 run as usual.
  assert.equal(a2.count('locations'), 2, 'locations: pass 1 (missing row) and pass 2');
  assert.equal(a2.count('characters'), 1, 'characters: pass 2 only');
  assert.equal(a2.count('props'), 1, 'props: pass 2 only');
  assert.equal(a2.count('time_of_day'), 1, 'time_of_day: pass 2 only');
  assert.equal(a2.count('dialogue'), 2);
  assert.equal(a2.count('action'), 2);
  assert.equal(a2.count('wardrobe'), 2);
  assert.equal(a2.log.length, 11);
  assert.ok(r2.reports.some(e => e.type === 'step_skipped' && e.key === 'binding.p1.r1.answers' && e.rows.length === 5));
  assert.equal(r2.records.filter(x => x.kind === 'binding_error').length, 0);
  assert.equal(cp.get('binding.done') !== undefined, true);
});
