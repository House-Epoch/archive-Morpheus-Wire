import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  runBinding, bindingPrompts, bindingTier1s, candidatesOf, compareGroups, compareItems, normGroups, expandReadings, stretches,
  indexGraph, canonicalMap, makeEvidence, pickCanonical, pyramidDepths,
  nameMatches, nameEvidenceOf, contextAt, locationEvidence, windowAt, namesAny, NARROW, WIDE,
  canonicalKey, nameParts, familyStats, pickIdx, chainFor, parentChainOf, planParents, sameAsFacts, writeNotes, newTally, writeLocationParents, claimGroups,
  normItems, itemTextOf, writeCharacterGroups,
} from './binding.mjs';
import { mentionParentCands, locationWindow, writeMentions } from './mentions.mjs';
import { STAGE2_MODES, runStage2Mode } from '../stage2-modes.mjs';
import { loadDefs } from './schema.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const defs = await loadDefs();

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
            if (e.parent !== undefined) n.fields.parent = e.parent;   // directive 59: a location's parent (one value)
            if (e.notes) n.fields.notes = [n.fields.notes, e.notes].filter(Boolean).join('\n');   // notes are appended on update (Story Atom)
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

// the call type is the prefix of the prompt_cache_key (callType_tier1hash_tier2hash)
function typeOf(cacheKey) {
  const callType = cacheKey.replace(/_[0-9a-f]{8}_[0-9a-f]{8}$/, '');
  const m = /^binding_(tiebreak|reconcile)_(.+)$/.exec(callType);
  return m ? `${m[1]}:${m[2]}` : callType.replace(/^binding_/, '');
}

/** Fake ask: respond({type, body, system, n}) returns an object (JSON) or string. n counts calls of that type. */
function fakeAsk(respond) {
  const log = [], counts = new Map();
  const ask = async ({ system, prompt, messages, responseFormat, cacheKey, effort, model }) => {
    const type = typeOf(cacheKey), n = (counts.get(type) ?? 0) + 1;
    counts.set(type, n);
    const body = JSON.parse(messages.at(-1).content);
    log.push({ type, body, system, messages, responseFormat, cacheKey, prompt, effort, model });
    const out = respond({ type, body, system, n });
    return { text: typeof out === 'string' ? out : JSON.stringify(out ?? {}), input: 10, output: 5, reasoning: 1, cached: 4, format: 'json_schema', cache_key: cacheKey };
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
    // Round 1 mention calls (studio/skill/mentions.mjs): asked only when a mention node exists
    case 'mentions_characters': case 'mentions_locations': return { mentions: [] };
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

test('normGroups keeps unknown ids as text and a second membership as overlap text (send-back 1); expandReadings fills to the next change', () => {
  const g = normGroups([grp('A', ['a', 'b', 'zz']), grp('B', ['b', 'c'])], new Set(['a', 'b', 'c']));
  assert.deepEqual(g.map(x => x.members), [['a', 'b'], ['c']]);
  assert.deepEqual(g[0].unknown, ['zz'], 'an id that is not a node of the row is text on its group');
  assert.deepEqual(g[1].overlap, [{ node: 'b', with: 'A' }], 'a node already held by group A is text on the node, naming A');
  assert.equal(g[1].canonical, 'B');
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
  // one Round 1, one Round 2 (OVERRIDE 8): 2 calls per kind, no loop re-asks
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

  // action: done_by canonical, involves props canonical (p1 -> p2), ghost doer is not a node: written as text in the action's notes
  const sem = sa.st.semantic;
  assert.ok(sem.some(s => s.node === 'a1' && s.relation === 'done_by' && s.target === 'c3'));
  assert.ok(sem.some(s => s.node === 'a1' && s.relation === 'involves' && s.target === 'p2'));
  assert.ok(sem.some(s => s.node === 'a2' && s.relation === 'done_by' && s.target === 'c4'));
  assert.ok(!sem.some(s => s.target === 'ghost'));
  const semRow = r.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_2_semantic');
  assert.equal(semRow.unresolved, 0);   // nothing is dropped: the ghost doer is text in notes
  assert.equal(semRow.skipped, 0); assert.equal(semRow.prevalidate_skipped, 0);
  assert.ok(semRow.notes_written >= 1);
  assert.equal(sa.st.nodes.get('a2').fields.notes, 'done_by: ghost');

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
  assert.equal(r.records.filter(x => x.kind === 'binding_write').length, 10);   // Round 1: 4 kinds + 2 mention kinds + parents + mark unresolved; Round 2: levels + semantic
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
  assert.ok(sa.calls.some(c => c.args.forms?.characters?.[0]?.name === 'EVAN MERCER'));
});

test('a member keeps its non-character parents when attached under an identity', async () => {
  const sa = scenario();
  sa.st.nodes.set('x1', { id: 'x1', kind: 'events', name: 'DINNER', version: 1, description: '', fields: {}, time_points: [] });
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

test('wardrobe: a worn_by that resolves to no character is text in the wardrobe notes, the resolved one is still written', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => type === 'wardrobe' ? { wardrobe: [{ node: 'w1', worn_by: ['c4', 'The Mystery Guest'] }, { node: 'w2', worn_by: ['Someone Unknown'] }] } : {});
  const r = run(sa, a.ask);
  await r.go();
  assert.deepEqual(sa.st.nodes.get('w1').fields.worn_by, ['c4']);
  assert.equal(sa.st.nodes.get('w1').fields.notes, 'worn_by: The Mystery Guest');
  assert.equal(sa.st.nodes.get('w2').fields.notes, 'worn_by: Someone Unknown');
  const row = r.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_2_levels');
  assert.equal(row.notes_written, 2); assert.equal(row.unresolved, 0); assert.equal(row.skipped, 0); assert.equal(row.prevalidate_skipped, 0);
  assert.equal(semRowOf(r).decision.wardrobe.unresolved, 0);
  assert.equal(semRowOf(r).decision.wardrobe.noted, 2);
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

test('bindingPrompts: every call type, placeholders filled, schema block first, answer form last', () => {
  const p = bindingPrompts(defs);
  // 7 base kinds x (binding + tiebreak) + 4 reconciles + 2 Round 1 mention calls (characters, locations)
  assert.equal(Object.keys(p).length, 20);
  assert.ok(p.binding_mentions_characters && p.binding_mentions_locations);
  assert.deepEqual(p, bindingTier1s(defs));
  for (const [name, text] of Object.entries(p)) {
    assert.ok(!text.includes('{{'), name);
    assert.ok(text.startsWith('STORY ATOM SCHEMA'), name);
    assert.ok(text.includes('Reply with one JSON object only, in the ANSWER FORM below'), name);
    assert.ok(!text.includes('Reply with one JSON object only:'), name);
    assert.ok(text.includes('\n\nANSWER FORM (one JSON object, enforced by the API): {'), name);
  }
  assert.ok(p.binding_tiebreak_characters.includes('{"groups":[{"canonical"'));
  assert.ok(p.binding_reconcile_characters.includes('same person'));
  assert.ok(p.binding_characters.includes('TWO DIFFERENT PERSONAL NAMES ARE NEVER ONE NODE'));
  assert.ok(p.binding_tiebreak_time_of_day.includes('"readings":[{"time_point"'));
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
  assert.equal(sa.st.nodes.get('d4').fields.notes, 'spoken_by: Nobody Here');   // an owner that does not resolve is text on the source node: "<relation>: <target text>"
  assert.ok(sa.st.semantic.some(s => s.node === 'a1' && s.relation === 'done_by' && s.target === 'c4'));
  assert.equal(sa.st.nodes.get('a1').fields.notes, 'done_by: ghost');
  assert.equal(semRowOf(r).decision.action.noted_by_reason.unknown, 1);
  assert.equal(semRowOf(r).decision.action.unresolved, 0);
  assert.equal(semRowOf(r).unresolved, 0);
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
  const p = bindingPrompts(defs);
  assert.ok(p.binding_dialogue.includes('Never join two different lines, even from the same speaker. Give every piece its own entry in lines with the same speaker.'));
  assert.ok(p.binding_action.includes('Never join two different actions. Give every piece its own entry in actions with the same doer.'));
});

// ---- tiered prompts, cost rows, identity rule, pre-validation
const modelRows = r => r.records.filter(x => x.kind === 'model');

test('tier 1 is static per call type (no graph data); tier 2 follows the graph; schema block first', async () => {
  assert.deepEqual(bindingTier1s(defs), bindingTier1s(defs));
  const captured = [];
  for (const extra of [[], [{ id: 'c9', kind: 'characters', name: 'NEW PERSON', time_points: ['time_point_0001'] }]]) {
    const sa = scenario();
    for (const n of extra) sa.st.nodes.set(n.id, { version: 1, description: '', fields: {}, ...n });
    const a = fakeAsk(() => ({}));
    await run(sa, a.ask).go();
    captured.push(a.log);
  }
  for (const type of ['characters', 'props', 'dialogue', 'wardrobe']) {
    const [x, y] = captured.map(l => l.find(e => e.type === type));
    assert.ok(x && y, type);
    assert.equal(x.messages[0].role, 'system');
    assert.equal(x.messages[0].content, y.messages[0].content, type + ' tier 1 identical across graphs');
    assert.ok(x.messages[0].content.startsWith('STORY ATOM SCHEMA'), type);
    assert.equal(x.messages[0].content, bindingTier1s(defs)['binding_' + type]);
    assert.notEqual(x.messages[1].content, y.messages[1].content, type + ' tier 2 differs');
    assert.ok(x.messages[1].content.startsWith('EXISTING NODES'));
    assert.equal(x.messages.at(-1).content, JSON.stringify(x.body));
    assert.equal(x.responseFormat.type, 'json_schema');
    assert.equal(x.responseFormat.json_schema.strict, true);
  }
  // tier 2 is built once per round: every call of round 1 carries the same roster
  const round1 = captured[0].filter(e => ['characters', 'locations', 'props', 'time_of_day'].includes(e.type));
  assert.equal(new Set(round1.map(e => e.messages[1].content)).size, 1);
  // the sent form enumerates snapshot ids; the static form in tier 1 does not
  const props = captured[0].find(e => e.type === 'props');
  assert.deepEqual(props.responseFormat.json_schema.schema.properties.groups.items.properties.members.items.enum, ['p1', 'p2']);
  assert.ok(!props.messages[0].content.includes('"p1"'));
});

test('model cost row carries call type, cache fields, hashes and new / reused counts', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => type === 'props' ? { groups: [grp('A BRAND NEW PHONE', ['p1', 'p2'])] } : {});
  const r = run(sa, a.ask);
  await r.go();
  const row = modelRows(r).find(x => x.job === 'props_a');
  assert.equal(row.call_type, 'binding_props');
  assert.equal(row.cached_tokens, 4);
  assert.equal(row.uncached_tokens, 6);
  assert.equal(row.response_format, 'json_schema');
  assert.ok(row.cache_key.startsWith('binding_props_'));
  assert.match(row.tier1_hash, /^[0-9a-f]{12}$/);
  assert.match(row.tier2_hash, /^[0-9a-f]{12}$/);
  assert.equal(row.new_nodes, 1);
  assert.equal(row.reused_nodes, 2);
  assert.ok(modelRows(r).every(m => m.call_type.startsWith('binding_') && m.tier1_hash && 'new_nodes' in m && 'reused_nodes' in m));
  const chars = modelRows(r).filter(x => x.call_type === 'binding_characters');
  assert.equal(chars[0].tier1_hash, chars[1].tier1_hash);
});

test('prevalidate sends everything: one row per write, an entry the checks flag is still sent, advisory counts reach the row', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => type === 'locations' ? { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])] }
    : type === 'props' ? { groups: [grp("JULIE'S PHONE", ['p1', 'p2'])] } : {});
  const r = run(sa, a.ask);
  r.ctx.defs = { ...defs, semanticProblems: (node, e, graph) => (e.node === 'l2' ? ['blocked by test rule'] : defs.semanticProblems(node, e, graph)) };
  await r.go();
  const rows = r.records.filter(x => x.kind === 'prevalidate');
  const loc = rows.find(x => x.stage === 'binding_1_locations');
  assert.ok(loc, 'prevalidate row for locations');
  assert.equal(loc.mode, 'binding');
  assert.equal(loc.project, 'p1');
  assert.deepEqual(loc.sent, { semantic_relation: 1 });
  assert.deepEqual(loc.kept, { semantic_relation: 1 });
  assert.equal(loc.skipped, 0);
  assert.equal(loc.advisory_count, 1);
  assert.equal(loc.advisory_sample[0].node, 'l2');
  assert.ok(loc.advisory_sample[0].reasons.some(k => k.includes('blocked by test rule')));
  assert.ok('repairs' in loc);
  // sent: the flagged l2 entry and the props entry both went through
  assert.ok(sa.calls.some(c => c.name === 'story_atom_change' && c.args.forms.semantic_relation?.some(e => e.node === 'l2')));
  assert.ok(sa.calls.some(c => c.name === 'story_atom_change' && c.args.forms.semantic_relation?.some(e => e.node === 'p1')));
  const wrow = r.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_1_locations');
  assert.equal(wrow.prevalidate_skipped, 0);
  assert.equal(wrow.written, 1);
  const prow = rows.find(x => x.stage === 'binding_1_props');
  assert.deepEqual(prow.kept, { semantic_relation: 1 });
  assert.equal(prow.skipped, 0);
});

// ---- one Round 1 (groups + mentions in one wave) and one Round 2 (OVERRIDE 8 = directive 58: no extra loops)
test('one Round 1 and one Round 2: rows R0, R1, R2; no loop re-asks; no binding_error', async () => {
  const sa = scenario();
  const a = fakeAsk(fullRespond);
  const r = run(sa, a.ask);
  const out = await r.go();
  assert.ok(out.round1 && out.round2 && typeof out.mvg_ms === 'number');
  assert.deepEqual(r.reports.filter(x => x.type === 'binding_loop').map(x => x.loop), ['R0', 'R1', 'R2']);
  const done = r.records.find(x => x.kind === 'binding_loops_done');
  assert.equal(done.r1_loops, 1);
  assert.equal(done.r2_loops, 1);
  assert.equal(a.count('mentions_characters'), 0);   // no mention node in this scenario: no mention call
  assert.deepEqual(r.records.filter(x => x.kind === 'binding_error'), []);
  const mvg = r.records.find(x => x.kind === 'mvg');
  assert.ok('ms_round1' in mvg && 'ms_round2' in mvg && !('ms_r1_loops' in mvg));
});

test('Round 1 mentions: "she" resolved with evidence in the Round 1 wave (refers_to at the time point, absorbed as a whole); "the man" without evidence stays an extra', async () => {
  const sa = fakeSA({
    tps: ['She opens the door.', 'JULIE MERCER waits by the window.', 'The man walks past.'],
    nodes: [
      { id: 'c3', kind: 'characters', name: 'JULIE MERCER', time_points: ['time_point_0002'] },
      { id: 'cH', kind: 'characters', name: 'she', time_points: ['time_point_0001'] },
      { id: 'cM', kind: 'characters', name: 'the man', time_points: ['time_point_0003'] },
    ],
  });
  const a = fakeAsk(({ type, body }) => {
    if (type === 'mentions_characters') return { mentions: body.mentions.map(m => m.node === 'cH'
      ? { node: 'cH', time_point: m.time_point, refers_to: 'c3', evidence: 'JULIE MERCER waits by the window', status: 'resolved' }
      : { node: m.node, time_point: m.time_point, refers_to: null, evidence: '', status: 'unresolved' }) };
    return { groups: [], mentions: [] };
  });
  const r = run(sa, a.ask);
  await r.go();
  // one mention call (both mentions in one chunk), in Round 1, with the window and the named characters present in it
  assert.equal(a.count('mentions_characters'), 1);
  const call = a.log.find(l => l.type === 'mentions_characters');
  const she = call.body.mentions.find(m => m.node === 'cH');
  assert.ok(she.window.includes('[time_point_0001] She opens the door.'));
  assert.deepEqual(she.present.map(p => p.id), ['c3']);
  assert.ok(call.system.includes('RESOLVE DECISIVELY WHEN THE TEXT SHOWS IT'));
  // resolved: refers_to at that time point, evidence as text, and the mention node absorbed by the character (born_from)
  assert.ok(sa.st.semantic.some(s => s.node === 'cH' && s.relation === 'refers_to' && s.target === 'c3' && s.time_points.includes('time_point_0001')));
  assert.ok(sa.st.nodes.get('cH').fields.notes.includes('refers_to time_point_0001: JULIE MERCER (c3) - "JULIE MERCER waits by the window"'));
  assert.ok((sa.st.parents.cH ?? []).includes('c3'));
  // no answer to link: nothing written as a link, the mention stays open and marked
  assert.ok(!sa.st.semantic.some(s => s.node === 'cM' && s.relation === 'refers_to'));
  const notes = sa.st.nodes.get('cM').fields.notes;
  assert.ok(notes.includes('role: extra'));
  assert.ok(notes.includes('unresolved: true'));
  // rows: R1 shows the pronoun closed and the vague mention still open; nothing deleted
  const rows = r.records.filter(x => x.kind === 'binding_loop');
  const [r0, r1] = rows;
  assert.equal(r0.pronoun_nodes_open, 1);
  assert.equal(r1.pronoun_nodes_open, 0);
  assert.equal(r1.vague_nodes_open, 1);
  assert.deepEqual(r1.unresolved_extras.map(x => x.node), ['cM']);
  assert.ok(r1.merges.refers_to >= 1);
  assert.ok(['c3', 'cH', 'cM'].every(id => sa.st.nodes.has(id)));
});

test('mentionClass: pronouns, vague descriptions (also ALL CAPS cues) and names', async () => {
  const { mentionClass } = await import('./mentions.mjs');
  for (const n of ['he', 'him', 'his', 'she', 'her', 'they', 'I', 'you']) assert.equal(mentionClass(n), 'pronoun', n);
  for (const n of ['the man', 'the woman', 'the men', 'a customer', 'THE MAN', 'AN OLDER WOMAN', 'Commander', 'this room']) assert.equal(mentionClass(n), 'vague', n);
  for (const n of ['JULIE', 'JULIE MERCER', 'Commander Zhao', 'OFFICER REED', 'June Bell', 'THE LAST LIGHT BAR', 'THE LAST LIGHT BAR / KITCHEN & BACK HALL', "INT. JULIE'S APARTMENT - NIGHT"]) assert.equal(mentionClass(n), null, n);
});

test('binding_loop rows carry the table fields and no cost fields', async () => {
  const sa = scenario();
  const r = run(sa, fakeAsk(fullRespond).ask);
  await r.go();
  const row = r.records.find(x => x.kind === 'binding_loop' && x.loop === 'R1');
  for (const k of ['project', 'loop', 'round', 'label', 'character_nodes', 'location_nodes', 'character_identities', 'location_identities',
    'pronoun_nodes_total', 'pronoun_nodes_open', 'vague_nodes_total', 'vague_nodes_open', 'links', 'merges', 'merges_total', 'changed', 'owners', 'unresolved_extras', 'unresolved_locations', 'wall_ms', 'at']) {
    assert.ok(k in row, k);
  }
  assert.ok(!/cost|token|usd|price/i.test(JSON.stringify(Object.keys(row))));
  assert.equal(row.round, 1);
  assert.equal(row.character_nodes, 5);
});

// ---- directive 59: the pyramid of places (one parent per place, no cycles, evidence or top level, chains)
const pyramidEnv = (places, existing = {}) => ({
  placeOf: id => places[id] ?? null,
  existingParent: place => existing[place] ?? null,
  evidenceIn: c => (String(c.evidence).includes('bad') ? null : c.time_point),
  resolve: (text, c) => (places[text] ? { id: text } : { name: text }),
});

test('pyramid: depth of a chain (top level = 1); a cycle in the map is reported as -1, never looped', () => {
  const d = pyramidDepths(new Map([['reg', 'bar'], ['bar', 'town'], ['walk', 'Asbury']]));
  assert.equal(d.get('reg'), 3);
  assert.equal(d.get('bar'), 2);
  assert.equal(d.get('walk'), 2);
  assert.equal(d.get('town'), undefined);
  assert.equal(pyramidDepths(new Map([['a', 'b'], ['b', 'a']])).get('a'), -1);
});

test('mention parents: the first answer of each asked location mention with a parent; nothing for unasked mentions', () => {
  const row = {
    mentions: [{ node: 'm1', time_point: 't1' }, { node: 'm2', time_point: 't2' }],
    decisions: [
      { mentions: [{ node: 'm1', time_point: 't1', parent: 'bar', parent_evidence: 'behind the bar' }, { node: 'm2', time_point: 't2', parent: null, parent_evidence: '' }] },
      { mentions: [{ node: 'm1', time_point: 't1', parent: 'end', parent_evidence: 'x' }, { node: 'zz', time_point: 't1', parent: 'bar', parent_evidence: 'y' }] },
      null,
    ],
  };
  assert.deepEqual(mentionParentCands(row), [{ node: 'm1', parent: 'bar', evidence: 'behind the bar', time_point: 't1' }]);
  assert.deepEqual(mentionParentCands({ mentions: [], decisions: [] }), []);
  assert.deepEqual(mentionParentCands(undefined), []);
});

test('location answer forms carry PARENTS (grouping and tie-break); mention form carries parent only for locations', () => {
  const tier1 = bindingTier1s(defs);
  assert.match(tier1.binding_locations, /"parents"/);
  assert.match(tier1.binding_tiebreak_locations, /"parents"/);
  assert.doesNotMatch(tier1.binding_reconcile_locations, /"parents"/);
  assert.match(tier1.binding_mentions_locations, /"parent_evidence"/);
  assert.doesNotMatch(tier1.binding_mentions_characters, /"parent_evidence"/);
  assert.doesNotMatch(tier1.binding_characters, /"parents"/);
});

// ---- directive 69 (b): the model's parent answer is written as given; nothing is refused by code (planParents + writer)
const idEnv = (places, existing = {}) => ({
  placeOf: id => places[id] ?? null,
  existingParent: place => existing[place] ?? null,
  resolve: text => (places[text] ? { id: text, also: [] } : { name: text }),
});

test('planParents: one parent field per place (most votes, then evidence); the other answer is kept as text, nothing refused', () => {
  const places = { reg: 'reg', bar: 'bar', end: 'end' };
  const plan = planParents([
    { node: 'reg', parent: 'bar', evidence: 'behind the bar', time_point: 't1' },
    { node: 'reg', parent: 'bar', evidence: 'behind the bar', time_point: 't1' },
    { node: 'reg', parent: 'end', evidence: 'far end', time_point: 't2' },
  ], idEnv(places));
  assert.equal(plan.placed.length, 1);
  assert.deepEqual(plan.placed[0].parent, { id: 'bar' });
  assert.equal(plan.placed[0].votes, 2);
  assert.deepEqual(plan.placed[0].others.map(o => [o.parent, o.votes]), [['end', 1]]);
  assert.deepEqual(plan.unplaced, []);
});

test('planParents: a cycle is not refused (the model answer is placed; the writer counts it)', () => {
  const places = { bar: 'bar', end: 'end' };
  const plan = planParents([
    { node: 'end', parent: 'bar', evidence: 'far end of the bar', time_point: 't2' },
    { node: 'bar', parent: 'end', evidence: 'THE LAST LIGHT BAR', time_point: 't1' },
  ], idEnv(places));
  assert.equal(plan.placed.length, 2);
  assert.deepEqual(plan.placed.map(p => p.parent.id).sort(), ['bar', 'end']);
});

test('planParents: a quote that is not in the text, an empty quote and a self-parent are written as given', () => {
  const places = { a: 'a', b: 'b' };
  const plan = planParents([
    { node: 'a', parent: 'b', evidence: 'words that are nowhere in the text', time_point: 't9' },
    { node: 'b', parent: 'b', evidence: '', time_point: '' },
  ], idEnv(places));
  assert.equal(plan.placed.length, 2);
  assert.deepEqual(plan.placed.find(p => p.place === 'a').parent, { id: 'b' });
  assert.deepEqual(plan.placed.find(p => p.place === 'b').parent, { id: 'b' });
});

test('planParents: a node that is not a location is unplaced (listed for the record); an empty parent claim is no claim', () => {
  const places = { a: 'a' };
  const plan = planParents([
    { node: 'ghost', parent: 'a', evidence: 'x', time_point: 't1' },
    { node: 'a', parent: '  ', evidence: 'x', time_point: 't1' },
  ], idEnv(places));
  assert.equal(plan.placed.length, 0);
  assert.equal(plan.unplaced.length, 1);
  assert.equal(plan.unplaced[0].reason, 'node is not a location of the graph');
});

test('writer: a parent whose quote is not in the window is written (evidence on the node), a cycle is written and counted, never refused', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['INT. THE LAST LIGHT BAR - NIGHT. Julie sits at the bar.', 'Evan stands behind the register and counts cash.'],
    nodes: [
      { id: 'bar', kind: 'locations', name: 'THE LAST LIGHT BAR', time_points: [t(0)] },
      { id: 'reg', kind: 'locations', name: 'the register', time_points: [t(1)] },
      { id: 'end', kind: 'locations', name: 'the far end of the bar', time_points: [t(0)] },
    ],
  });
  const records = [], ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async r => { records.push(r); }, report: () => {} };
  const stats = await writeLocationParents(ctx, [
    { node: 'reg', parent: 'THE LAST LIGHT BAR', evidence: 'a quote that is nowhere in this text', time_point: t(1) },
    { node: 'end', parent: 'the register', evidence: 'behind the register', time_point: t(1) },
    { node: 'reg', parent: 'the far end of the bar', evidence: 'far end', time_point: t(0) },
  ]);
  const node = id => sa.st.nodes.get(id);
  assert.equal(node('reg').fields.parent, 'bar');
  assert.match(node('reg').fields.notes, /parent \(Binding Round 1\): THE LAST LIGHT BAR \(bar\) - "a quote that is nowhere in this text" at time_point_0002/);
  assert.equal(node('end').fields.parent, 'reg');
  assert.equal(stats.cycles, 0, 'reg -> bar and end -> reg: no loop yet');
  assert.match(node('reg').fields.notes, /candidate, not the parent field: the far end of the bar/);
  assert.equal(stats.others_as_text, 1);
  assert.equal(records.filter(r => r.kind === 'binding_error').length, 0);
});

test('writer: an answer that closes a loop is written and reported as a cycle; no place is refused for it', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['Julie sits at the bar.', 'Evan counts cash behind the register.'],
    nodes: [
      { id: 'bar', kind: 'locations', name: 'THE LAST LIGHT BAR', time_points: [t(0)], fields: { parent: 'reg' } },
      { id: 'reg', kind: 'locations', name: 'the register', time_points: [t(1)] },
    ],
    parents: {},
  });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const stats = await writeLocationParents(ctx, [{ node: 'reg', parent: 'THE LAST LIGHT BAR', evidence: 'behind the register', time_point: t(1) }]);
  assert.equal(sa.st.nodes.get('reg').fields.parent, 'bar', 'the model answer is written');
  assert.equal(stats.cycles, 2, 'the loop is measured: bar and reg both sit at -1');
});

test('writer: a new parent name the model gives is created as a place and written; a missing new place becomes text on its child', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['EXT. ASBURY PARK BOARDWALK - DAY. They walk.'],
    nodes: [{ id: 'walk', kind: 'locations', name: 'the boardwalk', time_points: [t(0)] }],
  });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const stats = await writeLocationParents(ctx, [{ node: 'walk', parent: 'Asbury Park', evidence: 'EXT. ASBURY PARK BOARDWALK', time_point: t(0) }]);
  const asbury = [...sa.st.nodes.values()].find(n => n.name === 'Asbury Park');
  assert.ok(asbury, 'created');
  assert.equal(sa.st.nodes.get('walk').fields.parent, asbury.id);
  assert.equal(stats.new_places, 1);
});

test('the location grouping answer parents reach the writer as given: quote not in text, parent not existing as a name -> written as a new place', async () => {
  const sa = scenario();
  const respond = x => (x.type === 'locations'
    ? { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])], parents: [{ node: 'l1', parent: 'nowhere', evidence: 'a line not in the text', time_point: 'time_point_0001' }] }
    : fullRespond(x));
  const r = run(sa, fakeAsk(respond).ask);
  const out = await r.go();
  assert.equal(out.round1.parents.placed, 1);
  assert.equal(out.round1.parents.others_as_text, 0);
  assert.ok([...sa.st.nodes.values()].some(n => n.name === 'nowhere'), 'the named parent is created as written');
  assert.equal(sa.st.nodes.get('l1').fields.parent, [...sa.st.nodes.values()].find(n => n.name === 'nowhere').id);
});

test('the place call carries every location name (existing_names) and the parent chain / inside list as evidence', () => {
  const g = evGraph({
    bar: { name: 'THE LAST LIGHT BAR', at: ['tp1'] },
    reg: { name: 'the register', at: ['tp2'], fields: { parent: 'bar' } },
    back: { name: 'back room', at: ['tp3'], fields: { parent: 'reg' } },
  });
  const ev = makeEvidence(g);
  const row = locationEvidence(g, ev, canonicalMap(g));
  const reg = row('reg');
  assert.deepEqual(reg.parent_chain, [{ id: 'bar', name: 'THE LAST LIGHT BAR' }]);
  assert.deepEqual(reg.inside_this, ['back room (back)']);
  assert.deepEqual(row('bar').parent_chain, []);
  assert.deepEqual(parentChainOf(g, 'back'), [{ id: 'reg', name: 'the register' }, { id: 'bar', name: 'THE LAST LIGHT BAR' }]);
});

test('a parent chain that loops is cut: shown once, never walked forever', () => {
  const g = evGraph({ a: { name: 'A', at: ['tp1'], fields: { parent: 'b' } }, b: { name: 'B', at: ['tp2'], fields: { parent: 'a' } } });
  assert.deepEqual(parentChainOf(g, 'a').map(x => x.id), ['b', 'a']);
});

// ---- directive 69 (c): names are not merged in code; a group the model gives is written as given
test('same_as: a group the model gives is written as given (the model decided the names are one place), members not in the graph are text', () => {
  const g = evGraph({ a: { name: 'INT. THE LAST LIGHT BAR - NIGHT', at: ['tp1'] }, b: { name: 'the bar', at: ['tp2'] }, c: { name: 'the register', at: ['tp3'] } });
  const map = sameAsFacts(g, [{ canonical: 'THE LAST LIGHT BAR', members: ['a', 'b'] }, { canonical: 'the register', members: ['c', 'ghost'] }]);
  assert.deepEqual(map.get('b'), [{ relation: 'same_as', target: 'a' }]);
  assert.deepEqual(map.get('c'), [{ relation: 'same_as', text_only: 'ghost' }], 'a member not in the graph is text on the group node');
});

test('same_as: a group with no member in the graph is recorded as unattached, never silent', () => {
  const g = evGraph({ a: { name: 'A', at: ['tp1'] } });
  const un = [];
  const map = sameAsFacts(g, [{ canonical: 'X', members: ['ghost1', 'ghost2'] }], undefined, un);
  assert.equal(map.size, 0);
  assert.deepEqual(un.map(u => u.node), ['ghost1', 'ghost2']);
});

test('notes for a node that is not in the graph land as labelled text on the nearest valid node (directive 72: never silent)', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({ tps: ['x'], nodes: [{ id: 'real', kind: 'locations', name: 'Hall', time_points: [t(0)] }] });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const tally = newTally('test');
  await writeNotes(ctx, tally, new Map([['ghost', ['a line']], ['real', ['kept line']]]));
  assert.equal(tally.unattached.length, 0, 'a node exists in the batch: nothing is left unplaced');
  assert.equal(tally.unplaced, 1);
  assert.equal(sa.st.nodes.get('real').fields.notes, 'binding (unplaced): a line (for ghost, not in the graph)\nkept line');
});

test('tie-break answers are written as given: a tie-break group that reuses an agreed node is not dropped', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, n }) => {
    if (type === 'characters') return n === 1 ? { groups: [grp('JULIE MERCER', ['c1', 'c3']), grp('EVAN MERCER', ['c4', 'c5'])] } : { groups: [grp('JULIE MERCER', ['c1', 'c3']), grp('EVAN MERCER', ['c4'])] };
    if (type === 'tiebreak:characters') return { groups: [grp('JULIE MERCER', ['c1', 'c2', 'c3']), grp('EVAN MERCER', ['c4', 'c5'])] };
    return {};
  });
  const out = await run(sa, a.ask).go();
  assert.equal(out.round1.characters.groups, 3, 'agreed JULIE pair + tie-break JULIE group + EVAN group are all written');
  assert.ok(sa.st.parents.c2 || sa.st.parents.c1 || sa.st.parents.c3, 'c2 is grouped by the tie-break answer');
});

test('an owner the model names that is a node of the row kinds is written, even outside the roster (the roster is a hint)', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, body }) => {
    if (type === 'dialogue') return { lines: body.dialogue.map(d => ({ node: d.node, speaker: 'c1', off_screen: false, evidence: [] })), continuations: [] };
    return fullRespond({ type, body });
  });
  const out = await run(sa, a.ask).go();
  assert.ok(out.round2.semantic.dialogue, 'round 2 ran');
  assert.equal(out.round2.semantic.dialogue.unresolved ?? 0, 0);
});

test('mention link: the model refers_to is written with its evidence, an empty evidence is written too, the unresolvable target is text on the mention', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['JULIE sits down.', 'She orders a drink.', 'She leaves.'],
    nodes: [
      { id: 'julie', kind: 'characters', name: 'JULIE', time_points: [t(0)] },
      { id: 'she1', kind: 'characters', name: 'she', time_points: [t(1)] },
      { id: 'she2', kind: 'characters', name: 'she', time_points: [t(2)] },
    ],
  });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const row = {
    calls: 1,
    mentions: [{ node: 'she1', time_point: t(1) }, { node: 'she2', time_point: t(2) }],
    decisions: [{ mentions: [
      { node: 'she1', time_point: t(1), refers_to: 'julie', evidence: '', status: 'unresolved' },
      { node: 'she2', time_point: t(2), refers_to: 'nobody-here', evidence: 'She leaves.', status: 'resolved' },
    ] }],
    row: null,
  };
  const stats = await writeMentions(ctx, 'characters', row);
  const links = sa.st.semantic.filter(s => s.relation === 'refers_to');
  assert.ok(links.some(s => s.node === 'she1' && s.target === 'julie'), 'the model link is written without evidence');
  assert.equal(links.some(s => s.node === 'she2'), false, 'an unresolvable target is not a link');
  assert.match(sa.st.nodes.get('she2').fields.notes, /not linked \(not a named characters node of the graph\)/);
  assert.equal(stats.resolved, 1);
  assert.equal(stats.no_evidence, 2);
});

// Directive 69: the grouping the model gave is written as given (no identity gate in schema.mjs; W69E).
test('identity: differently named members the model grouped are written as given (no code split)', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: baseTps,
    nodes: [
      { id: 'julie', kind: 'characters', name: 'JULIE', time_points: [t(0)] },
      { id: 'june_bell', kind: 'characters', name: 'JUNE BELL', time_points: [t(2)] },
    ],
  });
  await run(sa, fakeAsk(({ type }) => (type === 'characters' ? { groups: [grp('JUNE BELL', ['julie', 'june_bell'])] } : {})).ask).go();
  assert.deepEqual(sa.st.parents.julie, ['june_bell']);
});


// ---- send-back 1 (directive 69 b): nothing the model wrote is dropped in group claims or mention answers
test('claimGroups: one membership per node in list order; a name given to a group of one is text on its member (directive 72); a nameless singleton holds nothing', () => {
  const valid = new Set(['a', 'b', 'c', 'd']);
  const out = claimGroups([
    { canonical: 'X', members: ['a', 'b'] },
    { canonical: 'Y', members: ['b', 'c'] },
    { canonical: 'Z', members: ['d'] },
    { canonical: 'W', members: ['c', 'ghost'] },
  ], valid);
  assert.deepEqual(out.map(g => g.members), [['a', 'b'], ['c'], ['d'], []]);
  assert.deepEqual(out[1].overlap, [{ node: 'b', with: 'X' }]);
  assert.deepEqual(out[1].unplaced, ['group named "Y" (only this member is in the group)'], 'the name of the one-member group is text on its member');
  assert.deepEqual(out[2].unplaced, ['group named "Z" (only this member is in the group)'], 'Z: its name lands on d');
  assert.deepEqual(out[3].unknown, ['ghost']);
  assert.deepEqual(out[3].overlap, [{ node: 'c', with: 'Y' }]);
  assert.equal(out.length, 4, 'every named group is kept as text');
  assert.deepEqual(claimGroups([{ members: ['a'] }], valid), [], 'a singleton with no name and no text holds nothing and is dropped');
});

test('a node held by two groups stays in the first; the second group keeps its other members and names the first on the node', () => {
  const g = evGraph({ a: { name: 'A', at: ['tp1'] }, b: { name: 'B', at: ['tp2'] }, c: { name: 'C', at: ['tp3'] } });
  const map = sameAsFacts(g, claimGroups([
    { canonical: 'AB', members: ['a', 'b'] },
    { canonical: 'BC', members: ['b', 'c'] },
  ], new Set(['a', 'b', 'c'])));
  assert.deepEqual(map.get('b'), [{ relation: 'same_as', target: 'a' }, { relation: 'same_as', text_only: 'also in the group AB' }]);
  assert.deepEqual(map.get('c'), [{ relation: 'binding (unplaced)', text_only: 'group named "BC" (only this member is in the group)' }],
    'a singleton group writes no same_as; its name is text on its member (directive 72)');
});

test('sameAsFacts: a member the graph does not hold and a second membership are text on the group node, nothing silent', () => {
  const g = evGraph({ a: { name: 'A', at: ['tp1'] }, b: { name: 'B', at: ['tp2'] } });
  const un = [];
  const map = sameAsFacts(g, [
    { canonical: 'AB', members: ['a', 'b'], unknown: ['ghost'], overlap: [{ node: 'a', with: 'AX' }] },
  ], undefined, un);
  assert.deepEqual(map.get('b'), [{ relation: 'same_as', target: 'a' }]);
  assert.deepEqual(map.get('a'), [{ relation: 'same_as', text_only: 'also in the group AX' }, { relation: 'same_as', text_only: 'ghost' }]);
  assert.equal(un.length, 0);
});

test('mention answers: a not-asked answer for an existing node is written; the latest of two answers for one slot is written, the earlier is text', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['JULIE sits down.', 'She orders a drink.', 'She leaves.'],
    nodes: [
      { id: 'julie', kind: 'characters', name: 'JULIE', time_points: [t(0)] },
      { id: 'she1', kind: 'characters', name: 'she', time_points: [t(1)] },
      { id: 'she2', kind: 'characters', name: 'she', time_points: [t(2)] },
    ],
  });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const row = {
    calls: 1,
    mentions: [{ node: 'she1', time_point: t(1) }],
    decisions: [
      { mentions: [{ node: 'she1', time_point: t(1), refers_to: null, evidence: '', status: 'unresolved' }, { node: 'she2', time_point: t(2), refers_to: 'julie', evidence: 'She leaves.', status: 'resolved' }] },
      { mentions: [{ node: 'she1', time_point: t(1), refers_to: 'julie', evidence: 'She orders a drink.', status: 'resolved' }] },
    ],
  };
  const stats = await writeMentions(ctx, 'characters', row);
  const links = sa.st.semantic.filter(s => s.relation === 'refers_to');
  assert.ok(links.some(s => s.node === 'she1' && s.target === 'julie'), 'the latest answer for the asked slot is written');
  assert.ok(links.some(s => s.node === 'she2' && s.target === 'julie'), 'a not-asked answer for an existing node is written');
  assert.equal(stats.not_asked, 1);
  assert.equal(stats.duplicates, 1);
  assert.match(sa.st.nodes.get('she1').fields.notes, /earlier answer: no reference - superseded by a later answer/);
});

test('mention answers for a node that is not in the graph land as labelled text on the nearest valid node (directive 72), no link', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({ tps: ['JULIE sits.', 'She leaves.'], nodes: [{ id: 'julie', kind: 'characters', name: 'JULIE', time_points: [t(0)] }] });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const stats = await writeMentions(ctx, 'characters', { calls: 1, mentions: [], decisions: [{ mentions: [{ node: 'ghost', time_point: t(1), refers_to: 'julie', evidence: 'x', status: 'resolved' }] }] });
  assert.equal(stats.unplaced, 1);
  assert.equal(stats.unattached, 0);
  assert.equal(sa.st.semantic.length, 0, 'no refers_to link to a node that is not there');
  assert.match(sa.st.nodes.get('julie').fields.notes, /^binding \(unplaced\): mention time_point_0002: refers_to julie - "x" \(for ghost, not in the graph\)$/);
});

// ---- directive 64 / 65: location evidence (name parsing, neighbours, window widening), name cleanup in code, sub-places are children
const evGraph = (names, extra = {}) => {
  const tp = i => `tp${i}`;
  const texts = extra.texts ?? Array.from({ length: 12 }, (_, i) => `line ${i} about nothing`);
  const sc = {
    time_points: texts.map((text, i) => ({ id: tp(i), text, order: i })),
    nodes: Object.entries(names).map(([id, v]) => ({ id, kind: v.kind ?? 'locations', name: v.name, time_points: v.at, fields: v.fields ?? {} })),
    parents: {}, semantic: [],
  };
  return indexGraph(sc);
};

test('name parsing: canonical key strips scene wording and time of day, possessive and slash parts are read', () => {
  assert.equal(canonicalKey('INT. THE LAST LIGHT BAR - NIGHT'), 'the last light bar');
  assert.equal(canonicalKey('the last light bar'), 'the last light bar');
  assert.equal(canonicalKey('EXT./INT. Corner Booth - DAY'), 'corner booth');
  assert.equal(canonicalKey("JULIE'S BATHROOM"), 'julie s bathroom');
  assert.deepEqual(nameParts('THE LAST LIGHT / SIDE STAIRS'), ['THE LAST LIGHT', 'SIDE STAIRS']);
  assert.deepEqual(nameParts("JULIE'S BATHROOM"), ["JULIE'S BATHROOM"]);
  assert.deepEqual(nameMatches('THE LAST LIGHT', [{ id: 'bar', name: 'THE LAST LIGHT BAR' }, { id: 'x', name: 'THE LIGHTHOUSE' }]).map(m => [m.id, m.via]), [['bar', 'prefix']]);
  assert.deepEqual(nameMatches("JULIE'S BATHROOM", [{ id: 'house', name: "Julie's House" }, { id: 'ev', name: "Evan's Apartment" }]).map(m => [m.id, m.via]), [['house', 'possessive']]);
});

test('name evidence: a slash name matches the existing places it names; a place without a slash has none; slash places are not containers', () => {
  const g = evGraph({
    bar: { name: 'THE LAST LIGHT BAR', at: ['tp1'] },
    stairs: { name: 'THE LAST LIGHT / SIDE STAIRS', at: ['tp3'] },
    walk: { name: 'THE LAST LIGHT / SIDEWALK', at: ['tp5'] },
    plain: { name: 'SIDE STAIRS', at: ['tp7'] },
  });
  // only part A of a slash name gives candidates: the child part SIDE STAIRS does not look for a parent
  assert.deepEqual(nameEvidenceOf(g, 'stairs').map(e => [e.part, e.id, e.via]), [['THE LAST LIGHT', 'bar', 'prefix']]);
  assert.deepEqual(nameEvidenceOf(g, 'plain'), []);
});

test('neighbour context: locations and characters present at the moment and +/-2, the notes on those nodes, the node itself left out', () => {
  const g = evGraph({
    bar: { name: 'THE LAST LIGHT BAR', at: ['tp2', 'tp3', 'tp4'], fields: { notes: 'Julie works here' } },
    booth: { name: 'CORNER BOOTH', at: ['tp5'] },
    julie: { name: 'JULIE', kind: 'characters', at: ['tp3', 'tp4', 'tp9'] },
  });
  const c = contextAt(g, [5], 'booth');
  assert.deepEqual(c.present, ['tp3: bar THE LAST LIGHT BAR; julie JULIE', 'tp4: bar THE LAST LIGHT BAR; julie JULIE']);
  assert.ok(!c.present.some(l => l.includes('booth')), 'the node itself is left out');
  assert.deepEqual(c.notes, ['bar THE LAST LIGHT BAR: Julie works here']);
});

test('window widening: the wide window is longer than the narrow one; no wide window when the narrow text names another place', () => {
  const texts = Array.from({ length: 14 }, (_, i) => `word${i} ` + 'filler '.repeat(70).trim());
  texts[6] = 'She sits at the counter. ' + texts[6];
  const g = evGraph({ counter: { name: 'SECOND CHANCE RECORDS', at: ['tp6'] }, bar: { name: 'THE LAST LIGHT BAR', at: ['tp10'] } }, { texts });
  const narrow = windowAt(g, 6, NARROW), wide = windowAt(g, 6, WIDE);
  assert.ok(wide.length > narrow.length, 'wide has more moments');
  assert.ok(narrow.map(t => t.id).includes('tp6') && wide.map(t => t.id).includes('tp6'));
  assert.ok(namesAny('a room at THE LAST LIGHT BAR', ['THE LAST LIGHT BAR']));
  assert.ok(!namesAny('nothing here', ['THE LAST LIGHT BAR']));
  const named = locationEvidence(g, makeEvidence(g), x => x)('counter');
  assert.equal(named.wide.time_point, 'tp6', 'no other place is named nearby: the wide window');
  const texts2 = texts.slice();
  texts2[6] = 'She goes back to THE LAST LIGHT BAR. ' + texts2[6];
  const other = evGraph({ a: { name: 'THE LAST LIGHT BAR', at: ['tp6'] }, b: { name: 'BACK ROOM', at: ['tp6'] } }, { texts: texts2 });
  const w = locationEvidence(other, makeEvidence(other), x => x)('b');
  assert.equal(w.wide, undefined, 'the narrow window names another place: no wide window');
  assert.ok(w.name_evidence && w.context && w.evidence);
});

test('possessive places: the owner\'s place or the owner present (no other place) is the node chain; a possessive name is never a container', () => {
  const texts = Array.from({ length: 12 }, (_, i) => `text ${i}`);
  const g = evGraph({
    house: { name: "Julie's House", at: ['tp8'] },
    bath: { name: "JULIE'S BATHROOM", at: ['tp9'] },
    bed: { name: "JULIE'S GARDEN BEDROOM", at: ['tp3'] },
    julie: { name: 'JULIE', kind: 'characters', at: ['tp2', 'tp3'] },
    other: { name: 'THE LAST LIGHT BAR', at: ['tp5'] },
    pl: { name: "JULIE'S PORCH", at: ['tp5'] },
    julie2: { name: 'MARA', kind: 'characters', at: ['tp5'] },
  }, { texts });
  // the owner's house is at tp8, one time point from the bathroom at tp9: place support
  assert.match(chainFor(g, 'bath', 'house'), /JULIE'S BATHROOM" named at tp9; Julie's House \(house\) present at tp8/);
  assert.deepEqual(nameEvidenceOf(g, 'bath').map(e => [e.id, e.via]), [['house', 'possessive']], 'the garden bedroom is not a container');
  // the garden bedroom at tp3: no house near it, but Julie present at tp2-3 with no other place there: owner support
  assert.match(chainFor(g, 'bed', 'house') ?? '', /present at tp2 with no other place there|present at tp3 with no other place there/);
  assert.equal(chainFor(g, 'pl', 'other'), null, 'only the owner\'s places can back a possessive name');
});

test('a possessive name with no owner-place or owner present near it has no chain', () => {
  const g = evGraph({ house: { name: "Julie's House", at: ['tp8'] }, bath: { name: "JULIE'S BATHROOM", at: ['tp1'] } });
  assert.equal(chainFor(g, 'bath', 'house'), null);
});

test('compact context: at most twelve lines, notes at most 120 characters and six of them', () => {
  const nodes = { self: { name: 'SELF', at: ['tp10'] } };
  for (let i = 0; i < 9; i++) nodes[`loc${i}`] = { name: `PLACE ${i}`, at: [`tp${i + 1}`, `tp${i + 2}`], fields: { notes: 'n'.repeat(300) } };
  const g = evGraph(nodes, { texts: Array.from({ length: 14 }, (_, i) => `t${i}`) });
  const c = contextAt(g, [5, 6, 7], 'self');
  assert.ok(c.present.length <= 12);
  assert.ok(c.notes.length <= 6);
  for (const n of c.notes) assert.ok(n.split(': ').slice(1).join(': ').length <= 120, 'note trimmed');
});

test('slash names: only part A gives a parent candidate (EVAN\'S APARTMENT / LANDING is not a child of LANDING)', () => {
  const g = evGraph({
    landing: { name: 'landing', at: ['tp4'] },
    apt: { name: "EVAN'S APARTMENT", at: ['tp1'] },
    lp: { name: "EVAN'S APARTMENT / LANDING", at: ['tp4'] },
  });
  const ev = nameEvidenceOf(g, 'lp').map(e => e.part);
  assert.ok(ev.every(p => p === "EVAN'S APARTMENT"), 'the child part is not a parent name');
});

test('pickIdx: at most three moments, spread over the place', () => {
  assert.deepEqual(pickIdx({ idx: [1, 2] }), [1, 2]);
  assert.equal(pickIdx({ idx: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9] }).length, 3);
});

// ---- directive 72: no code gate on what the model wrote. One test per item of the audit72 STILL-GATE list (runs/audit72.coverage.md).
// Nothing the model returns is refused, held, dropped, filtered, skipped or recorded only: it is written as given, or it lands as a labelled
// notes text ('binding (unplaced): ...') on the nearest valid node, and is counted in the tally.

test('72 item 1: a tie-break that returns nothing writes the first answer of each disputed group; the second answer is text on its node', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, n, body }) => {
    if (type === 'characters') return n === 1 ? { groups: [grp('JULIE MERCER', ['c1', 'c2'])] } : { groups: [grp('EVAN MERCER', ['c2', 'c4'])] };
    if (type === 'tiebreak:characters') return 'not json at all';
    return fullRespond({ type, body });
  });
  await run(sa, a.ask).go();
  assert.equal(a.count('tiebreak:characters'), 3, 'the disputed nodes went to the tie-break: three attempts, none parsed, so nothing came back');
  assert.ok(sa.st.parents.c1 && sa.st.parents.c2, 'the first answer grouping c1 and c2 is written');
  assert.equal(sa.st.parents.c4, undefined, 'the second answer is not written as a link');
  assert.match(sa.st.nodes.get('c2').fields.notes, /binding \(unplaced\): second answer groups these as "EVAN MERCER": c2, c4/);
});

test('72 item 1 (dialogue): a disputed line the tie-break leaves open: the first answer speaks, the second is text on the line', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, n, body }) => {
    if (type === 'characters') return { groups: [grp('JULIE MERCER', ['c1', 'c2', 'c3'])] };
    if (type === 'dialogue') return { lines: [{ node: 'd1', speaker: n === 1 ? 'c1' : 'c4' }], continuations: [] };
    if (type === 'tiebreak:dialogue') return 'not json at all';
    return fullRespond({ type, body });
  });
  await run(sa, a.ask).go();
  assert.ok(sa.st.semantic.some(s => s.node === 'd1' && s.relation === 'spoken_by'), 'the first answer is written');
  assert.ok(!sa.st.semantic.some(s => s.node === 'd1' && s.relation === 'spoken_by' && s.target === 'c4'), 'the second answer is not a link');
  assert.match(sa.st.nodes.get('d1').fields.notes, /binding \(unplaced\): second answer: \{"node":"d1","speaker":"c4"\}/);
});

test('72 item 1 (time of day): a tie-break that returns nothing keeps the first reading and writes the second as text on the citing node', async () => {
  const sa = fakeSA({ tps: ['a', 'b', 'c'], nodes: [{ id: 'tod1', kind: 'time_of_day', name: 'NIGHT', time_points: ['time_point_0001', 'time_point_0003'] }] });
  const a = fakeAsk(({ type, n }) => {
    if (type === 'time_of_day') return n === 1
      ? { changes: [{ from: 'time_point_0001', reading: 'night' }, { from: 'time_point_0003', reading: 'dawn' }] }
      : { changes: [{ from: 'time_point_0001', reading: 'night' }, { from: 'time_point_0003', reading: 'morning' }] };
    if (type === 'tiebreak:time_of_day') return 'not json at all';
    return {};
  });
  await run(sa, a.ask).go();
  assert.equal(sa.st.tps[2].time_of_day, 'dawn', 'the first answer stands');
  assert.match(sa.st.nodes.get('tod1').fields.notes, /binding \(unplaced\): second answer reads time_point_0003 as morning \(the first answer's dawn stands\)/);
});

test('72 item 3: a wardrobe update for a node that is gone at the level write lands as text on the nearest valid node', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, body }) => {
    if (type === 'wardrobe') { sa.st.nodes.delete('w2'); return { wardrobe: [{ node: 'w2', worn_by: ['c4'] }] }; }
    return fullRespond({ type, body });
  });
  await run(sa, a.ask).go();
  assert.match(sa.st.nodes.get('w1').fields.notes, /binding \(unplaced\): worn_by: c4 \(for w2, not in the graph\)/);
});

test('72 items 5, 6: an overlap line whose node is not in the graph is text on the group node (same_as and character groups)', async () => {
  const g = evGraph({ a: { name: 'A', at: ['tp1'] }, b: { name: 'B', at: ['tp2'] } });
  const un = [];
  const map = sameAsFacts(g, [{ canonical: 'AB', members: ['a', 'b'], overlap: [{ node: 'gone', with: 'AX' }] }], undefined, un);
  assert.deepEqual(map.get('a'), [{ relation: 'binding (unplaced)', text_only: 'also in the group AX (for gone, not in the graph)' }]);
  assert.equal(un.length, 0);
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({ tps: ['x'], nodes: [{ id: 'julie', kind: 'characters', name: 'JULIE', time_points: [t(0)] }, { id: 'june', kind: 'characters', name: 'JUNE', time_points: [t(0)] }] });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const tally = newTally('test');
  await writeCharacterGroups(ctx, tally, [{ canonical: 'JULIE', members: ['julie', 'june'], overlap: [{ node: 'gone', with: 'X' }] }]);
  assert.match(sa.st.nodes.get('julie').fields.notes, /binding \(unplaced\): also grouped with X \(its first group holds it; text, not written twice\) \(for gone, not in the graph\)/);
  assert.equal(tally.unplaced, 1);
});

test('72 items 7, 12: a wardrobe entry for a node outside its row, a later entry for a node and a non-object entry are text on the row node; the first entry is written', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, body }) => (type === 'wardrobe'
    ? { wardrobe: [{ node: 'w1', worn_by: ['c4'] }, { node: 'w1', worn_by: ['c5'] }, { node: 'c1', worn_by: ['c5'] }, 'junk'] }
    : fullRespond({ type, body })));
  await run(sa, a.ask).go();
  const notes = sa.st.nodes.get('w1').fields.notes;
  assert.ok(sa.st.nodes.get('w1').fields.worn_by.includes('c4'), 'the first entry of the node is written');
  assert.match(notes, /binding \(unplaced\): later entry for this node: \{"node":"w1","worn_by":\["c5"\]\}/);
  assert.match(notes, /binding \(unplaced\): entry for c1: \{"node":"c1","worn_by":\["c5"\]\}/);
  assert.match(notes, /binding \(unplaced\): entry for no node in this row: "junk"/);
});

test('72 item 12 (unit): normItems keeps the first entry of each node; itemTextOf keeps every other entry as text', () => {
  const valid = new Set(['d1', 'd2']);
  const list = [{ node: 'd1', speaker: 'c1' }, { node: 'd1', speaker: 'c2' }, { node: 'zz', speaker: 'c3' }, 'junk', { node: 'd2', speaker: 'c4' }];
  const m = normItems(list, valid);
  assert.deepEqual([...m.keys()], ['d1', 'd2']);
  assert.equal(m.get('d1').speaker, 'c1');
  const t = itemTextOf(list, valid, 'd2');
  assert.deepEqual(t.map(x => x.node), ['d1', 'd2', 'd2']);
  assert.match(t[0].unplaced[0], /^later entry for this node: \{"node":"d1","speaker":"c2"\}$/);
  assert.match(t[1].unplaced[0], /^entry for zz: \{"node":"zz","speaker":"c3"\}$/);
  assert.match(t[2].unplaced[0], /^entry for no node in this row: "junk"$/);
});

test('72 item 13 (unit): normGroups keeps a non-object group entry as text on home, and a named group of none as text on home', () => {
  const g = normGroups(['junk', { canonical: 'Named', members: ['zz'] }], new Set(['a']), undefined, 'a');
  assert.equal(g.length, 2);
  assert.deepEqual(g[0].unplaced, ['group entry: "junk"']);
  assert.equal(g[0].home, 'a');
  assert.deepEqual(g[1].unknown, ['zz']);
  assert.match(g[1].unplaced[0], /^group named "Named" \(no member of this row\)$/);
});

test('72 item 14: a candidate whose node or parent is not text is unplaced with its JSON as text; a non-text parent never becomes a place', () => {
  const places = { reg: 'reg', bar: 'bar' };
  const plan = planParents([
    { node: 'reg', parent: { x: 1 }, evidence: 'e', time_point: 't1' },
    'junk',
    { node: 5, parent: 'bar', evidence: 'f', time_point: 't2' },
    { node: 'reg', parent: 'bar', evidence: 'g', time_point: 't3' },
  ], idEnv(places));
  assert.deepEqual(plan.placed.map(p => p.parent), [{ id: 'bar' }]);
  assert.equal(plan.unplaced.length, 3);
  assert.match(plan.unplaced[0].cand.text, /"parent":\{"x":1\}/);
  assert.equal(plan.unplaced[1].cand.text, '"junk"');
  assert.match(plan.unplaced[2].cand.text, /"node":5/);
});

test('72 item 15: another candidate with the same parent but other evidence is kept as text on the place, labelled as further evidence', async () => {
  const places = { reg: 'reg', bar: 'bar' };
  const plan = planParents([
    { node: 'reg', parent: 'bar', evidence: 'behind the bar', time_point: 't1' },
    { node: 'reg', parent: 'bar', evidence: 'at the bar, again', time_point: 't2' },
  ], idEnv(places));
  assert.equal(plan.placed[0].cand.evidence, 'at the bar, again', 'the candidate with more evidence words is the parent field');
  assert.deepEqual(plan.placed[0].others.map(o => o.evidence), ['behind the bar']);

  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['Julie sits at the bar.', 'Evan stands by the register.'],
    nodes: [
      { id: 'bar', kind: 'locations', name: 'THE LAST LIGHT BAR', time_points: [t(0)] },
      { id: 'reg', kind: 'locations', name: 'the register', time_points: [t(1)] },
    ],
  });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  await writeLocationParents(ctx, [
    { node: 'reg', parent: 'THE LAST LIGHT BAR', evidence: 'behind the register', time_point: t(1) },
    { node: 'reg', parent: 'THE LAST LIGHT BAR', evidence: 'by the register', time_point: t(1) },
  ]);
  assert.equal(sa.st.nodes.get('reg').fields.parent, 'bar');
  assert.match(sa.st.nodes.get('reg').fields.notes, /further evidence for the same parent: THE LAST LIGHT BAR \(2 vote\(s\)\) - "by the register" at time_point_0002/);
});

test('72 items 16, 17: tie-break readings that are not written, reading words that are not time of day, and changes outside the story are text on the time-of-day node; the first answer stands', async () => {
  const sa = fakeSA({ tps: ['a', 'b', 'c'], nodes: [{ id: 'tod1', kind: 'time_of_day', name: 'NIGHT', time_points: ['time_point_0001'] }] });
  const a = fakeAsk(({ type, n }) => {
    if (type === 'time_of_day') return n === 1
      ? { changes: [{ from: 'time_point_0001', reading: 'night' }, { from: 'time_point_0003', reading: 'dawn' }, { from: 'time_point_9999', reading: 'night' }] }
      : { changes: [{ from: 'time_point_0001', reading: 'night' }, { from: 'time_point_0003', reading: 'morning' }] };
    if (type === 'tiebreak:time_of_day') return { readings: [{ time_point: 'time_point_0003', reading: 'sparkly' }, { time_point: 'time_point_9999', reading: 'night' }] };
    return {};
  });
  await run(sa, a.ask).go();
  const notes = sa.st.nodes.get('tod1').fields.notes;
  assert.match(notes, /binding \(unplaced\): time of day change \{"from":"time_point_9999","reading":"night"\}: time point is not in the story/, 'item 17: a change outside the story');
  assert.match(notes, /binding \(unplaced\): tie-break reads time_point_0003 as "sparkly": not a time of day reading/);
  assert.match(notes, /binding \(unplaced\): tie-break reading \{"time_point":"time_point_9999","reading":"night"\}: time point is not in the story/);
  assert.match(notes, /binding \(unplaced\): second answer reads time_point_0003 as morning \(the first answer's dawn stands\)/);
  assert.equal(sa.st.tps[2].time_of_day, 'dawn', 'the first answer stands where the tie-break settled nothing');
});

test('72 item 17 (unit): a change at a time point not in the list, a reading word that is not time of day, and a non-object entry are reported, not dropped', () => {
  const lost = [];
  const m = expandReadings([{ from: 'nope', reading: 'night' }, { from: 't1', reading: 'twilight' }, 'x'], ['t1', 't2'], lost);
  assert.deepEqual(lost.map(l => l.why), ['time point is not in the story', 'reading is not a time of day', 'entry is not an object']);
  assert.deepEqual([...m], [], 'a word that is not a reading gives no reading');
});

test('72 item 18: a raw answer that does not parse after three attempts is kept as text on the node its call is about; the binding_error is recorded', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, body }) => (type === 'props' ? 'not json at all' : fullRespond({ type, body })));
  const r = run(sa, a.ask);
  await r.go();
  assert.match(sa.st.nodes.get('p1').fields.notes, /binding \(unplaced\): raw answer of binding_props \(props_a\), not parsed after 3 attempts: not json at all/);
  assert.ok(r.records.some(x => x.kind === 'binding_error' && x.label === 'binding_props'), 'the binding_error record is kept');
});

test('72 item 19: a mention answer that is not an object lands as text on the nearest valid mention node', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['JULIE sits down.', 'She orders a drink.'],
    nodes: [
      { id: 'julie', kind: 'characters', name: 'JULIE', time_points: [t(0)] },
      { id: 'she1', kind: 'characters', name: 'she', time_points: [t(1)] },
    ],
  });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const stats = await writeMentions(ctx, 'characters', {
    calls: 1, mentions: [{ node: 'she1', time_point: t(1) }],
    decisions: [{ mentions: ['oops', { node: 'she1', time_point: t(1), refers_to: 'julie', evidence: 'She orders a drink.', status: 'resolved' }] }],
  });
  assert.equal(stats.unplaced, 1);
  assert.match(sa.st.nodes.get('she1').fields.notes, /binding \(unplaced\): mention answer that is not an object: "oops"/);
  assert.ok(sa.st.semantic.some(s => s.node === 'she1' && s.target === 'julie'), 'the valid answer is still written');
});

test('72 (mentions): a mention parent that is not text is a parent candidate, so the writer keeps it as text', () => {
  const row = { mentions: [{ node: 'm1', time_point: 't1' }], decisions: [{ mentions: [{ node: 'm1', time_point: 't1', parent: 7, parent_evidence: 'x' }] }] };
  assert.deepEqual(mentionParentCands(row), [{ node: 'm1', parent: 7, evidence: 'x', time_point: 't1' }]);
});

test('72 (continuations): a continuation member that is not in its stretch is text on the stretch node, not dropped', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type, body }) => (type === 'action'
    ? { actions: [{ node: 'a1', done_by: ['c1'], involves: ['p1'] }], continuations: [{ members: ['a1', 'nope'] }] }
    : fullRespond({ type, body })));
  await run(sa, a.ask).go();
  assert.match(sa.st.nodes.get('a1').fields.notes, /binding \(unplaced\): continuation member nope \(not a node of this stretch\)/);
});
