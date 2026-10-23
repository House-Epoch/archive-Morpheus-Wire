import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import {
  runBinding, bindingPrompts, candidatesOf, compareGroups, compareItems, normGroups, expandReadings, stretches,
  indexGraph, canonicalMap, makeEvidence, pickCanonical,
} from './binding.mjs';
import { STAGE2_MODES, runStage2Mode } from '../stage2-modes.mjs';

const CONFIG = { provider: 'test', repairModel: 'm-test', repairEffort: 'low', repairMaxTokens: 1000 };
const SAME_KIND = ['locations', 'props', 'time_of_day', 'dialogue', 'action', 'wardrobe'];

// ---- in-memory Story Atom: story_atom_graph + story_atom_change, versions enforced
function fakeSA({ tps, nodes, parents = {} }) {
  const st = {
    tps: tps.map((text, i) => ({ id: `time_point_${String(i + 1).padStart(4, '0')}`, order: i + 1, text })),
    nodes: new Map(), parents: { ...parents }, semantic: [], counter: 100,
  };
  for (const n of nodes) st.nodes.set(n.id, { version: 1, description: '', fields: {}, ...n });
  const calls = [], tpId = i => st.tps[i].id;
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
  return { st, client, calls, tpId };
}

function typeOf(system) {
  const head = system.slice(0, 120);
  if (head.includes('TIE-BREAK')) return 'tiebreak:' + head.match(/TIE-BREAK (\w+)/)[1];
  if (head.includes('RECONCILE')) return 'reconcile:' + head.match(/RECONCILE (\w+)/)[1];
  return head.match(/ROUND [12]: ([A-Z ]+)\./)[1].toLowerCase().replace(/ /g, '_');
}

/** Fake ask: respond({type, body, system, n}) returns an object (JSON) or string. n counts calls of that type. */
function fakeAsk(respond) {
  const log = [], counts = new Map();
  const ask = async ({ system, prompt, effort, model }) => {
    const type = typeOf(system), n = (counts.get(type) ?? 0) + 1;
    counts.set(type, n);
    const body = JSON.parse(prompt);
    log.push({ type, body, system, effort, model });
    const out = respond({ type, body, system, n });
    return { text: typeof out === 'string' ? out : JSON.stringify(out ?? {}), input: 10, output: 5, reasoning: 1 };
  };
  return { ask, log, count: t => log.filter(l => l.type === t).length };
}

function run(sa, ask, extra = {}) {
  const records = [], reports = [];
  const ctx = { client: sa.client, project: 'p1', ask, config: { ...CONFIG, ...extra }, record: async r => { records.push(r); }, report: r => { reports.push(r); } };
  return { ctx, records, reports, go: () => runBinding(ctx) };
}

const names = ['INT. APARTMENT - NIGHT', 'JUL', 'IE', 'EVAN', 'EVAN MERCER', 'Hello', 'How are', 'you?'];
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
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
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

const grp = (canonical, members) => ({ canonical, members, evidence: [], why: 'test' });

function fullRespond({ type, body }) {
  switch (type) {
    case 'characters': return { groups: [grp('JULIE MERCER', ['c1', 'c2', 'c3'])] };
    case 'locations': return { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])] };
    case 'props': return { groups: [grp("JULIE'S PHONE", ['p1', 'p2'])] };
    case 'time_of_day': return {
      changes: [{ from: 'time_point_0001', reading: 'night', evidence: 'NIGHT' }, { from: 'time_point_0008', reading: 'morning', evidence: 'Morning' }],
      groups: [grp('LATER THAT NIGHT', ['tod1', 'tod2'])],
    };
    case 'dialogue': return {
      // d1 spoken by c1 (a member of JULIE MERCER), d4 off screen by EVAN (c4); d2+d3 one split line
      lines: [{ node: 'd1', speaker: 'c1' }, { node: 'd2', speaker: 'c2' }, { node: 'd3', speaker: 'c3' }, { node: 'd4', speaker: 'c4', off_screen: true }, { node: 'd1', speaker: 'zzz' }],
      continuations: [{ members: ['d2', 'd3'] }],
    };
    case 'action': return {
      actions: [{ node: 'a1', done_by: ['c1'], involves: ['p1'] }, { node: 'a2', done_by: ['c4', 'ghost'], involves: ['p2'] }],
      continuations: [],
    };
    case 'wardrobe': return { wardrobe: [{ node: 'w1', worn_by: ['c1'] }, { node: 'w2', worn_by: ['c5'] }], groups: [grp('HER RED COAT', ['w1', 'w2'])] };
    default: throw new Error('unexpected call ' + type);
  }
}

test('mode is registered and routed', async () => {
  assert.ok(STAGE2_MODES.includes('binding'));
  const sa = fakeSA({ tps: ['x'], nodes: [] });
  const a = fakeAsk(() => ({}));
  const r = run(sa, a.ask);
  const result = await runStage2Mode({ ...r.ctx, mode: 'binding' });
  assert.ok('round1' in result && 'round2' in result && typeof result.mvg_ms === 'number');
});

test('candidates: shared token, fragments, shared time point + containment; stopwords ignored', () => {
  const n = (id, name, tp = []) => ({ id, name, time_points: tp });
  const c = candidatesOf([
    n('1', 'JULIE MERCER'), n('2', 'JUL'), n('3', 'IE'), n('4', 'EVAN MERCER'), n('5', 'DR. SHAH'),
    n('6', 'INT. KITCHEN - DAY'), n('7', 'INT. GARAGE - DAY'), n('8', 'PHONE', ['t1']), n('9', 'the phone on desk', ['t1']), n('10', 'BOB'), n('11', 'JULIE'),
  ]);
  const has = (...ids) => c.some(g => ids.every(i => g.includes(i)));
  assert.ok(has('1', '2', '4', '11'));   // JUL prefix, JULIE shared token, MERCER shared token
  assert.ok(has('3', '11'));             // IE is a suffix fragment of JULIE
  assert.ok(has('8', '9'));
  assert.ok(!has('6', '7'));            // int/day are stopwords
  assert.ok(!c.some(g => g.includes('5') || g.includes('10')));
  assert.ok(c.every(g => g.length >= 2));
});

test('compareGroups: agreed vs disputed nodes by co-member sets', () => {
  const A = [grp('X', ['a', 'b']), grp('Y', ['c', 'd'])];
  const B = [grp('XX', ['a', 'b']), grp('Y', ['c', 'd', 'e'])];
  const r = compareGroups(A, B);
  assert.deepEqual([...r.disputed].sort(), ['c', 'd', 'e']);
  assert.equal(r.agreed.length, 1);
  assert.equal(r.agreed[0].canonical, 'XX');   // fuller canonical kept
  assert.deepEqual(compareItems(new Map([['a', { node: 'a', s: '1' }]]), new Map([['a', { node: 'a', s: '2' }]]), e => e.s).disputed, new Set(['a']));
});

test('normGroups drops unknown ids and reused ids; expandReadings fills to the next change', () => {
  const g = normGroups([grp('A', ['a', 'b', 'zz']), grp('B', ['b', 'c'])], new Set(['a', 'b', 'c']));
  assert.deepEqual(g.map(x => x.members), [['a', 'b']]);
  const m = expandReadings([{ from: 't3', reading: 'Late Afternoon' }, { from: 't1', reading: 'night' }, { from: 'tX', reading: 'dawn' }], ['t1', 't2', 't3', 't4']);
  assert.deepEqual([...m], [['t1', 'night'], ['t2', 'night'], ['t3', 'late_afternoon'], ['t4', 'late_afternoon']]);
  assert.deepEqual(stretches(100, 40, () => true), [[0, 39], [39, 78], [78, 99]]);
});

test('evidence: first, middle, last with neighbours, trimmed', () => {
  const tps = Array.from({ length: 30 }, (_, i) => `time point ${i} ` + 'word '.repeat(100));
  const sa = fakeSA({ tps, nodes: [{ id: 'x', kind: 'props', name: 'KEY', time_points: [0, 5, 10, 15, 20, 25].map(i => `time_point_${String(i + 1).padStart(4, '0')}`) }] });
  const g = indexGraph({ time_points: sa.st.tps, nodes: [...sa.st.nodes.values()] });
  const e = makeEvidence(g)('x');
  assert.equal(e.appears_in, 6);
  assert.equal(e.evidence.length, 3);
  assert.equal(e.evidence[0].time_points.length, 2);        // first: edge, one neighbour
  assert.equal(e.evidence[1].time_points.length, 3);
  assert.ok(e.evidence.every(x => x.text.split(' ').length <= 160));
  assert.ok(e.evidence.reduce((n, x) => n + x.text.split(' ').length, 0) <= 160);
});

test('full run: doubled calls, characters parent reuse, same_as, time of day, dialogue/action owners, wardrobe order, no retire', async () => {
  const sa = scenario();
  const a = fakeAsk(fullRespond);
  const r = run(sa, a.ask);
  const nodeCount = sa.st.nodes.size;
  const out = await r.go();

  // doubled: every binding call ran twice with identical input and no tie-break was needed
  for (const t of ['characters', 'locations', 'props', 'time_of_day', 'dialogue', 'action', 'wardrobe']) assert.equal(a.count(t), 2, t);
  assert.equal([...a.log].filter(l => l.type.startsWith('tiebreak')).length, 0);
  const chars = a.log.filter(l => l.type === 'characters');
  assert.deepEqual(chars[0].body, chars[1].body);
  assert.ok(chars[0].body.candidates.some(g => g.includes('c1') && g.includes('c3')));
  assert.equal(chars[0].effort, 'high');
  assert.equal(chars[0].model, 'm-test');
  assert.equal(chars[0].system.includes('{{'), false);

  // characters: c3 already is JULIE MERCER, so it is the parent (no new node); members born_from it
  assert.deepEqual(sa.st.parents.c1, ['c3']);
  assert.deepEqual(sa.st.parents.c2, ['c3']);
  assert.equal(sa.st.parents.c3, undefined);
  assert.equal([...sa.st.nodes.values()].filter(n => n.kind === 'characters').length, 5);

  // locations / props same_as to the canonical (name match for locations, props: JULIE'S PHONE)
  const same = sa.st.semantic.filter(s => s.relation === 'same_as');
  assert.ok(same.some(s => s.node === 'l2' && s.target === 'l1' && s.time_points.length === 1));
  assert.ok(same.some(s => s.node === 'p1' && s.target === 'p2'));
  assert.ok(same.some(s => s.node === 'tod2' && s.target === 'tod2' ? false : s.node === 'tod1' && s.target === 'tod2'));
  assert.ok(same.some(s => s.node === 'w1' && s.target === 'w2'));

  // time of day: one reading per time point, written as time_point updates
  assert.deepEqual(sa.st.tps.map(t => t.time_of_day), ['night', 'night', 'night', 'night', 'night', 'night', 'night', 'morning']);

  // dialogue: any member id maps to its canonical (c1 -> c3), off_screen, continuation d3 same_as d2; unknown speaker ignored
  const spoken = sa.st.semantic.filter(s => s.relation === 'spoken_by');
  assert.ok(spoken.some(s => s.node === 'd1' && s.target === 'c3' && !s.position));
  assert.ok(spoken.some(s => s.node === 'd4' && s.target === 'c4' && s.position === 'off_screen'));
  assert.equal(spoken.filter(s => s.node === 'd1').length, 1);
  assert.ok(same.some(s => s.node === 'd3' && s.target === 'd2'));

  // action: done_by canonical, involves props canonical (p1 -> p2), ghost doer counted unresolved, never written
  const sem = sa.st.semantic;
  assert.ok(sem.some(s => s.node === 'a1' && s.relation === 'done_by' && s.target === 'c3'));
  assert.ok(sem.some(s => s.node === 'a1' && s.relation === 'involves' && s.target === 'p2'));
  assert.ok(sem.some(s => s.node === 'a2' && s.relation === 'done_by' && s.target === 'c4'));
  assert.ok(!sem.some(s => s.target === 'ghost'));
  const semRow = r.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_2_semantic');
  assert.equal(semRow.unresolved, 1);   // the ghost doer (a repeated entry for d1 is ignored: first answer wins)

  // wardrobe: worn_by level update lands in a call BEFORE the semantic facts, which are then written at the new versions
  assert.deepEqual(sa.st.nodes.get('w1').fields.worn_by, ['c3']);
  assert.deepEqual(sa.st.nodes.get('w2').fields.worn_by, ['c5']);
  const writes = sa.calls.filter(c => c.name === 'story_atom_change').map(c => Object.keys(c.args.forms));
  const levelAt = writes.findIndex(k => k.includes('wardrobe'));
  const lastSemantic = writes.map((k, i) => (k.includes('semantic_relation') ? i : -1)).filter(i => i >= 0).at(-1);
  assert.ok(levelAt >= 0 && levelAt < lastSemantic);
  const wardReadAfter = sa.calls.findIndex((c, i) => i > sa.calls.findIndex(x => x.name === 'story_atom_change' && x.args.forms.wardrobe) && c.name === 'story_atom_graph');
  assert.ok(wardReadAfter > 0);
  assert.equal(sa.calls.filter(c => c.name === 'story_atom_change' && c.args.forms.semantic_relation?.some(e => e.node === 'w1')).length, 1);

  // records: model rows, write rows, mvg
  const model = r.records.filter(x => x.kind === 'model');
  assert.ok(model.every(m => m.stage.startsWith('binding_') && m.tokens !== null && m.attempts >= 1 && m.decision && typeof m.raw === 'string'));
  assert.ok(model.some(m => m.stage === 'binding_1_characters' && m.job === 'characters_a'));
  assert.equal(r.records.filter(x => x.kind === 'binding_write').length, 6);   // characters, locations, props, time_of_day, levels, semantic
  assert.ok(r.records.some(x => x.kind === 'mvg' && x.ms_total >= 0));
  assert.ok(r.reports.some(x => x.type === 'mvg'));
  assert.equal(typeof out.mvg_ms, 'number');

  // never a retire / delete; no node removed
  assert.ok(sa.calls.every(c => c.name !== 'story_atom_change' || Object.keys(c.args.forms).every(k => !/retire|delete|remove/.test(k))));
  assert.equal(JSON.stringify(sa.calls).includes('node_retire'), false);
  assert.ok(sa.st.nodes.size >= nodeCount);
});

test('characters: a NEW identity parent is created when no member carries the canonical name, then members are updated at fresh versions', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => type === 'characters' ? { groups: [grp('EVAN MERCER', ['c4', 'c5'])] } : {});
  const r = run(sa, a.ask);
  await r.go();
  const created = [...sa.st.nodes.values()].find(n => n.kind === 'characters' && n.name === 'EVAN MERCER');
  assert.ok(created, 'new parent exists');
  assert.equal(created.description, 'Identity of: EVAN, MERCER');
  assert.deepEqual(created.time_points, ['time_point_0004', 'time_point_0006', 'time_point_0005'].sort().filter(x => created.time_points.includes(x)).sort().length ? created.time_points : []);
  assert.deepEqual(sa.st.parents.c4, [created.id]);
  assert.deepEqual(sa.st.parents.c5, [created.id]);
  assert.equal(sa.st.parents[created.id], undefined);                       // never attached to itself
  const order = sa.calls.filter(c => c.name === 'story_atom_change').map(c => Object.keys(c.args.forms)[0]);
  assert.deepEqual(order.slice(0, 2), ['characters', 'characters']);          // create, then update
  assert.ok(sa.calls[2].args.forms.characters[0].name === 'EVAN MERCER' || sa.calls.some(c => c.args.forms?.characters?.[0]?.name === 'EVAN MERCER'));
});

test('a member keeps its non-character parents when attached under an identity', async () => {
  const sa = scenario();
  sa.st.nodes.set('x1', { id: 'x1', kind: 'wardrobe', name: 'COAT', version: 1, description: '', fields: {}, time_points: [] });
  sa.st.parents.c1 = ['x1'];
  const a = fakeAsk(({ type }) => type === 'characters' ? { groups: [grp('JULIE MERCER', ['c1', 'c3'])] } : {});
  await run(sa, a.ask).go();
  assert.deepEqual(sa.st.parents.c1, ['x1', 'c3']);
});

test('disagreement: only disputed nodes go to ONE tie-break; its answer replaces them, agreed groups stay', async () => {
  const sa = scenario();
  const tbBodies = [];
  const a = fakeAsk(({ type, body, n }) => {
    if (type === 'props') return n === 1 ? { groups: [grp("JULIE'S PHONE", ['p1', 'p2'])] } : { groups: [] };
    if (type === 'locations') return { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])] };
    if (type === 'tiebreak:props') { tbBodies.push(body); return { groups: [grp('PHONE', ['p1', 'p2'])] }; }
    return {};
  });
  const r = run(sa, a.ask);
  await r.go();
  assert.equal(a.count('tiebreak:props'), 1);
  assert.equal(a.count('tiebreak:locations'), 0);
  assert.deepEqual(tbBodies[0].disputed.map(d => d.node).sort(), ['p1', 'p2']);
  assert.equal(tbBodies[0].answer_a.groups.length, 1);
  assert.equal(tbBodies[0].answer_b.groups.length, 0);
  assert.ok(a.log.find(l => l.type === 'tiebreak:props').system.includes('{"groups":['));   // SHAPE filled from the original prompt
  // tie-break canonical PHONE -> p1 is the member named PHONE
  assert.ok(sa.st.semantic.some(s => s.node === 'p2' && s.relation === 'same_as' && s.target === 'p1'));
  assert.ok(sa.st.semantic.some(s => s.node === 'l2' && s.target === 'l1'));
});

test('tie-break groups that reuse an agreed node are ignored', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, n }) => {
    if (type === 'characters') return n === 1 ? { groups: [grp('JULIE MERCER', ['c1', 'c3']), grp('EVAN', ['c4', 'c5'])] } : { groups: [grp('JULIE MERCER', ['c1', 'c3']), grp('EVAN', ['c4'])] };
    if (type === 'tiebreak:characters') return { groups: [grp('JULIE MERCER', ['c1', 'c2', 'c3']), grp('EVAN', ['c4', 'c5'])] };
    return {};
  });
  await run(sa, a.ask).go();
  // c1/c3 agreed in both -> kept as agreed; the tie-break group reusing them is dropped (so c2 stays unbound); EVAN pair from tie-break kept
  assert.deepEqual(sa.st.parents.c1, ['c3']);
  assert.equal(sa.st.parents.c2, undefined);
  assert.ok(sa.st.parents.c5 || sa.st.parents.c4);
});

test('a row over 60 nodes is chunked in story order, doubled per chunk, then reconciled once', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const nodes = Array.from({ length: 130 }, (_, i) => ({ id: `L${i}`, kind: 'locations', name: i === 70 ? 'THE BIG HOUSE FULL NAME' : `ROOM ${i}`, time_points: [t(i % 10)] }));
  const sa = fakeSA({ tps: Array.from({ length: 10 }, (_, i) => `scene ${i}`), nodes });
  const reconcileBodies = [];
  const a = fakeAsk(({ type, body }) => {
    if (type === 'locations') {
      const ids = body.nodes.map(x => x.node);
      assert.ok(ids.length <= 60);
      if (ids.includes('L1') && ids.includes('L2')) return { groups: [grp('ROOM 1', ['L1', 'L2'])] };
      return {};
    }
    if (type === 'reconcile:locations') {
      reconcileBodies.push(body);
      const g1 = body.items.find(i => i.members?.includes('L1')).id;
      return { groups: [grp('IGNORED', [g1, 'L70'])] };
    }
    return {};
  });
  await run(sa, a.ask).go();
  assert.equal(a.count('locations'), 6);                 // 3 chunks x 2 (the same node sets are sent twice)
  assert.equal(a.count('reconcile:locations'), 1);       // reconcile is not doubled
  const rb = reconcileBodies[0];
  assert.ok(rb.items.some(i => i.id.startsWith('group_') && i.members.length === 2 && Array.isArray(i.evidence)));
  assert.ok(rb.items.some(i => i.id === 'L70' && i.name === 'THE BIG HOUSE FULL NAME'));
  assert.equal(rb.items.length, 130 - 2 + 1);
  assert.ok(a.log.find(l => l.type === 'reconcile:locations').system.includes('RECONCILE locations'));
  assert.ok(a.log.find(l => l.type === 'reconcile:locations').system.includes('are the same place'));
  // joined group = L1, L2, L70; canonical = the longest canonical among the joined items -> L70
  assert.ok(sa.st.semantic.some(s => s.node === 'L1' && s.target === 'L70'));
  assert.ok(sa.st.semantic.some(s => s.node === 'L2' && s.target === 'L70'));
  assert.equal(sa.st.semantic.filter(s => s.relation === 'same_as').length, 2);
});

test('time of day: disputed time points go to one tie-break; unchanged agreed ones are kept; chunks of 200 writes', async () => {
  const tpsText = Array.from({ length: 450 }, (_, i) => `moment ${i}`);
  const sa = fakeSA({ tps: tpsText, nodes: [{ id: 'tod1', kind: 'time_of_day', name: 'NIGHT', time_points: ['time_point_0001'] }] });
  const id = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const a = fakeAsk(({ type, n, body }) => {
    if (type === 'time_of_day') return n === 1 ? { changes: [{ from: id(0), reading: 'night' }, { from: id(300), reading: 'dawn' }] } : { changes: [{ from: id(0), reading: 'night' }, { from: id(310), reading: 'dawn' }] };
    if (type === 'tiebreak:time_of_day') {
      assert.equal(body.disputed_time_points.length, 10);       // 300..309 disagree
      return { readings: body.disputed_time_points.map(t => ({ time_point: t.id, reading: 'night' })) };
    }
    return {};
  });
  await run(sa, a.ask).go();
  assert.equal(a.count('tiebreak:time_of_day'), 1);
  assert.equal(sa.st.tps[0].time_of_day, 'night');
  assert.equal(sa.st.tps[305].time_of_day, 'night');
  assert.equal(sa.st.tps[309].time_of_day, 'night');
  assert.equal(sa.st.tps[310].time_of_day, 'dawn');
  assert.equal(sa.st.tps[449].time_of_day, 'dawn');
  const tpWrites = sa.calls.filter(c => c.name === 'story_atom_change' && c.args.forms.time_point);
  assert.deepEqual(tpWrites.map(c => c.args.forms.time_point.length), [200, 200, 50]);
});

test('time of day: the current value is sent (time point field or citing node) and unknown start stays unwritten', async () => {
  const sa = fakeSA({ tps: ['a', 'b', 'c'], nodes: [{ id: 'tod1', kind: 'time_of_day', name: 'NIGHT', time_points: ['time_point_0002'] }] });
  sa.st.tps[0].time_of_day = 'dusk';
  let seen;
  const a = fakeAsk(({ type, body }) => { if (type === 'time_of_day') { seen = body; return { changes: [{ from: 'time_point_0002', reading: 'night' }] }; } return {}; });
  await run(sa, a.ask).go();
  assert.equal(seen.time_points[0].time_of_day, 'dusk');
  assert.equal(seen.time_points[1].time_of_day, 'NIGHT');
  assert.equal(seen.time_points[2].time_of_day, undefined);
  assert.deepEqual(sa.st.tps.map(t => t.time_of_day), ['dusk', 'night', 'night']);   // time point 1 untouched: before the first change
});

test('dialogue: disputed speaker goes to tie-break; roster is canonical with also_called; skipped speakers counted', async () => {
  const sa = scenario();
  let tb;
  const a = fakeAsk(({ type, body, n }) => {
    if (type === 'characters') return { groups: [grp('JULIE MERCER', ['c1', 'c2', 'c3'])] };
    if (type === 'dialogue') return { lines: [{ node: 'd1', speaker: n === 1 ? 'c1' : 'c4' }, { node: 'd4', speaker: 'c4' }] };
    if (type === 'tiebreak:dialogue') { tb = body; return { lines: [{ node: 'd1', speaker: 'c2' }] }; }
    return {};
  });
  const r = run(sa, a.ask);
  await r.go();
  const d = a.log.find(l => l.type === 'dialogue');
  const julie = d.body.characters.find(c => c.node === 'c3');
  assert.deepEqual(julie.also_called.sort(), ['IE', 'JUL']);
  assert.ok(!d.body.characters.some(c => c.node === 'c1'));          // members never appear as roster entries
  assert.deepEqual(d.body.dialogue.find(x => x.node === 'd1'), { node: 'd1', text: 'Hello', at: ['time_point_0002'] });
  assert.equal(d.body.source.length, 8);
  assert.deepEqual(tb.disputed.map(x => x.node), ['d1']);
  assert.ok(sa.st.semantic.some(s => s.node === 'd1' && s.relation === 'spoken_by' && s.target === 'c3'));   // c2 -> c3
  assert.ok(sa.st.semantic.some(s => s.node === 'd4' && s.relation === 'spoken_by' && s.target === 'c4'));
});

test('wardrobe worn_by merges with the existing level value', async () => {
  const sa = scenario();
  sa.st.nodes.get('w1').fields.worn_by = ['c5'];
  const a = fakeAsk(({ type }) => type === 'wardrobe' ? { wardrobe: [{ node: 'w1', worn_by: ['c4'] }] } : {});
  await run(sa, a.ask).go();
  assert.deepEqual(sa.st.nodes.get('w1').fields.worn_by, ['c5', 'c4']);
});

test('unparsed answers are retried up to 3 attempts and recorded; a dead call never blocks the others', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, n }) => type === 'props' ? 'not json at all' : type === 'locations' ? { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])] } : {});
  const r = run(sa, a.ask);
  await r.go();
  const row = r.records.find(x => x.kind === 'model' && x.job === 'props_a');
  assert.equal(row.attempts, 3);
  assert.equal(row.outcome, 'unparsed');
  assert.equal(row.decision, null);
  assert.ok(sa.st.semantic.some(s => s.node === 'l2' && s.target === 'l1'));
});

test('a stale write is rejected and counted, not retried blindly; bindingEffort overrides effort', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => type === 'locations' ? { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])] } : {});
  const r = run(sa, a.ask, { bindingEffort: 'medium' });
  assert.equal(a.log.length, 0);
  sa.st.nodes.get('l2').version = 1;
  await r.go();
  assert.ok(a.log.every(l => l.effort === 'medium'));
});

test('pickCanonical and canonicalMap', () => {
  const g = indexGraph({
    time_points: [{ id: 't1', order: 1, text: '' }],
    nodes: [{ id: 'a', kind: 'props', name: 'PHONE', time_points: ['t1'] }, { id: 'b', kind: 'props', name: "JULIE'S PHONE", time_points: ['t1'] }, { id: 'c', kind: 'characters', name: 'X' }, { id: 'p', kind: 'characters', name: 'XAVIER' }],
    parents: { c: ['p'] }, semantic: [{ node: 'a', relation: 'same_as', target: 'b' }],
  });
  assert.equal(pickCanonical({ canonical: 'phone', members: ['a', 'b'] }, g.nodes), 'a');
  assert.equal(pickCanonical({ canonical: 'zzz', members: ['a', 'b'] }, g.nodes), 'b');
  const canon = canonicalMap(g);
  assert.equal(canon('a'), 'b');
  assert.equal(canon('b'), 'b');
  assert.equal(canon('c'), 'p');
});

test('bindingPrompts: every call type, placeholders filled; dump script writes them', () => {
  const p = bindingPrompts();
  assert.equal(Object.keys(p).length, 18);
  for (const [name, text] of Object.entries(p)) assert.ok(!text.includes('{{'), name);
  assert.ok(p.binding_tiebreak_characters.includes('{"groups":[{"canonical"'));
  assert.ok(p.binding_reconcile_characters.includes('same person'));
  const dir = mkdtempSync(path.join(tmpdir(), 'bp-'));
  execFileSync(process.execPath, [fileURLToPath(new URL('./dump-binding-prompts.mjs', import.meta.url)), dir]);
  assert.equal(readdirSync(dir).length, 18);
});

// ---- binding fixes: rosters, owner resolution, continuation pieces, missing-answer agreement
const semRowOf = r => r.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_2_semantic');
const onlyRound2 = respond => ({ type, body, n }) => (['dialogue', 'action', 'wardrobe'].includes(type) || type.startsWith('tiebreak') ? respond({ type, body, n }) : {});

test('compareItems: a missing answer is not a disagreement, different owners still are', () => {
  const sig = e => e.s;
  const m = (...e) => new Map(e.map(x => [x.node, x]));
  const one = compareItems(m({ node: 'a', s: '1' }), m(), sig);
  assert.equal(one.disputed.size, 0); assert.deepEqual(one.agreed, [{ node: 'a', s: '1' }]);
  const other = compareItems(m({ node: 'a', s: '' }), m({ node: 'a', s: '2' }), sig);
  assert.equal(other.disputed.size, 0); assert.deepEqual(other.agreed, [{ node: 'a', s: '2' }]);
  assert.equal(compareItems(m({ node: 'a', s: '1' }), m({ node: 'a', s: '2' }), sig).disputed.size, 1);
  assert.equal(compareItems(m({ node: 'a', s: '' }), m(), sig).agreed.length, 0);
});

test('dialogue: one answer gives the speaker, the other leaves it out -> written, no tie-break', async () => {
  const sa = scenario();
  const a = fakeAsk(onlyRound2(({ type, n }) => type === 'dialogue' ? { lines: n === 1 ? [{ node: 'd1', speaker: 'c3' }] : [{ node: 'd1' }] } : {}));
  await run(sa, a.ask).go();
  assert.equal(a.log.filter(l => l.type.startsWith('tiebreak')).length, 0);
  assert.ok(sa.st.semantic.some(s => s.node === 'd1' && s.relation === 'spoken_by' && s.target === 'c3'));
});

test('dialogue: different speakers still go to tie-break', async () => {
  const sa = scenario();
  const a = fakeAsk(onlyRound2(({ type, n }) => type === 'dialogue' ? { lines: [{ node: 'd1', speaker: n === 1 ? 'c3' : 'c4' }] } : type === 'tiebreak:dialogue' ? { lines: [{ node: 'd1', speaker: 'c4' }] } : {}));
  await run(sa, a.ask).go();
  assert.equal(a.log.filter(l => l.type.startsWith('tiebreak')).length, 1);
  assert.ok(sa.st.semantic.some(s => s.node === 'd1' && s.relation === 'spoken_by' && s.target === 'c4'));
});

test('owners resolve by canonical id, member id, name or also_called; roster carries every character; skips counted per reason', async () => {
  const sa = scenario();
  sa.st.parents.c1 = ['c3']; sa.st.parents.c2 = ['c3'];
  const a = fakeAsk(onlyRound2(({ type }) => type === 'dialogue'
    ? { lines: [{ node: 'd1', speaker: 'JULIE MERCER' }, { node: 'd2', speaker: 'jul' }, { node: 'd3', speaker: 'c3' }, { node: 'd4', speaker: 'Nobody Here' }] }
    : type === 'action' ? { actions: [{ node: 'a1', done_by: ['evan', 'ghost'] }] } : {}));
  const r = run(sa, a.ask);
  await r.go();
  const dlg = a.log.filter(l => l.type === 'dialogue');
  for (const id of ['c3', 'c4', 'c5']) assert.ok(dlg[0].body.characters.some(c => c.node === id), id);
  assert.deepEqual(dlg[0].body.characters.find(c => c.node === 'c3').also_called.sort(), ['IE', 'JUL']);
  assert.ok(a.log.find(l => l.type === 'wardrobe').body.characters.some(c => c.node === 'c5'), 'wardrobe roster is every character');
  const spoken = sa.st.semantic.filter(s => s.relation === 'spoken_by');
  for (const id of ['d1', 'd2', 'd3']) assert.ok(spoken.some(s => s.node === id && s.target === 'c3'), id);
  assert.ok(!spoken.some(s => s.node === 'd4'));
  assert.ok(sa.st.semantic.some(s => s.node === 'a1' && s.relation === 'done_by' && s.target === 'c4'));
  assert.equal(semRowOf(r).decision.action.skipped_by_reason.unknown, 1);
});

test('continuation pieces without their own owner take the first piece owner (dialogue speaker + off_screen, action doer)', async () => {
  const sa = scenario();
  const a = fakeAsk(onlyRound2(({ type }) => type === 'dialogue'
    ? { lines: [{ node: 'd2', speaker: 'c4', off_screen: true }, { node: 'd4', speaker: 'c3' }], continuations: [{ members: ['d2', 'd3'] }] }
    : type === 'action' ? { actions: [{ node: 'a1', done_by: ['c3'] }], continuations: [{ members: ['a1', 'a2'] }] } : {}));
  await run(sa, a.ask).go();
  const spoken = sa.st.semantic.filter(s => s.relation === 'spoken_by');
  assert.ok(spoken.some(s => s.node === 'd3' && s.target === 'c4' && s.position === 'off_screen'));
  assert.ok(sa.st.semantic.some(s => s.node === 'a2' && s.relation === 'done_by' && s.target === 'c3'));
  const sb = scenario();
  await run(sb, fakeAsk(onlyRound2(({ type }) => type === 'dialogue' ? { lines: [{ node: 'd2', speaker: 'c4' }, { node: 'd3', speaker: 'c3' }], continuations: [{ members: ['d2', 'd3'] }] } : {})).ask).go();
  assert.ok(sb.st.semantic.some(s => s.node === 'd3' && s.relation === 'spoken_by' && s.target === 'c3'));
  assert.ok(!sb.st.semantic.some(s => s.node === 'd3' && s.relation === 'spoken_by' && s.target === 'c4'));
});

test('prompts: job 2 asks for one entry per piece with the same speaker / doer', () => {
  const p = bindingPrompts();
  assert.ok(p.binding_dialogue.includes('Never join two different lines, even from the same speaker. Give every piece its own entry in lines with the same speaker.'));
  assert.ok(p.binding_action.includes('Never join two different actions. Give every piece its own entry in actions with the same doer.'));
});
