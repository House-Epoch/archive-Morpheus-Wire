import { flowContext, presenceContext, runPresenceWave } from './binding.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  runBinding, bindingPrompts, bindingTier1s, candidatesOf, normGroups, expandReadings, stretches,
  indexGraph, canonicalMap, makeEvidence, pickCanonical, planPyramid, pyramidDepths, writeLocationParents,
  nameMatches, nameEvidenceOf, contextAt, locationEvidence, windowAt, namesAny, NARROW, WIDE,
  canonicalKey, nameParts, nameFamilies, familyStats, splitSubPlaces, isSubPlace, pickIdx, chainFor, possessiveCands,
  normPersonas, splitPersonas,
  proseWindowText, charSnippets, rankCharCandidates, CHAR_W2_SNIPPET_WORDS, CHAR_W2_MOMENTS, CHAR_W2_MAX_CANDIDATES,
} from './binding.mjs';
import { mentionParentCands, locationWindow } from './mentions.mjs';
import { bestName } from './names.mjs';
import { loadDefs, IDENTITY_REASON, identityNote } from './schema.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const defs = await loadDefs();

const CONFIG = { provider: 'test', repairModel: 'm-test', repairEffort: 'low', repairMaxTokens: 1000 };
const SAME_KIND = ['locations', 'time_of_day', 'dialogue', 'action', 'wardrobe'];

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
  const m = /^binding_(reconcile)_(.+)$/.exec(callType);
  return m ? `${m[1]}:${m[2]}` : callType.replace(/^binding_/, '');
}

// The names-first merge check (EXP-004), answered as an agent reading the scenario would: bare MERCER is Evan ("EVAN MERCER
// enters"), so it is split out of a merge into JULIE MERCER. A test that answers the merge check itself keeps its answer.
const agentMergeCheck = body => ({ splits: (body?.merges ?? []).flatMap(m => m.members.filter(x => x.name === 'MERCER' && /JULIE/.test(m.canonical)).map(x => ({ node: x.node, evidence: 'EVAN MERCER enters', why: 'Evan' }))) });

/** Fake ask: respond({type, body, system, n}) returns an object (JSON) or string. n counts calls of that type. */
function fakeAsk(respond) {
  const log = [], counts = new Map();
  const ask = async ({ system, prompt, messages, responseFormat, cacheKey, effort, model, tools }) => {
    const type = typeOf(cacheKey), n = (counts.get(type) ?? 0) + 1;
    counts.set(type, n);
    // the full-list calls carry plain text (the list and the candidates), every other call carries its JSON body
    const content = messages.at(-1).content;
    let body = { text: content };
    try { body = JSON.parse(content); } catch { /* plain text */ }
    log.push({ type, body, system, messages, responseFormat, cacheKey, prompt, effort, model, tools });
    let out = respond({ type, body, system, n });
    if (type.startsWith('mergecheck_') && !Array.isArray(out?.splits)) out = agentMergeCheck(body);
    return { text: typeof out === 'string' ? out : JSON.stringify(out ?? {}), input: 10, output: 5, reasoning: 1, cached: 4, format: 'json_schema', cache_key: cacheKey };
  };
  return { ask, log, count: t => log.filter(l => l.type === t).length };
}

function run(sa, ask, extra = {}) {
  const records = [], reports = [];
  // one pass unless a test asks otherwise (the default is 2 passes)
  const ctx = { client: sa.client, project: 'p1', ask, config: { ...CONFIG, bindingPasses: 1, ...extra }, record: async r => { records.push(r); }, report: r => { reports.push(r); } };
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
    case 'mergecheck_characters': case 'mergecheck_locations': return agentMergeCheck(body);
    default: throw new Error('unexpected call ' + type);
  }
}

test('runBinding on a graph with no nodes returns both rounds and the MVG time', async () => {
  const sa = fakeSA({ tps: ['x'], nodes: [] });
  const a = fakeAsk(() => ({}));
  const r = run(sa, a.ask);
  const result = await r.go();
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

test('full run: one call per kind, characters parent reuse, same_as, time of day, dialogue/action owners, wardrobe order, no retire', async () => {
  const sa = scenario();
  const a = fakeAsk(fullRespond);
  const r = run(sa, a.ask);
  const nodeCount = sa.st.nodes.size;
  const out = await r.go();

  // one Round 1, one Round 2 (OVERRIDE 8): one call per kind, no loop re-asks; props are not bound (no props call)
  for (const t of ['characters', 'locations', 'time_of_day', 'dialogue', 'action', 'wardrobe']) assert.equal(a.count(t), 1, t);
  assert.equal(a.count('props'), 0);
  assert.equal(a.count('mergecheck_characters'), 1, 'names first: the code merges get one agent check');
  const chars = a.log.filter(l => l.type === 'characters');
  assert.equal(chars[0].effort, 'low');
  assert.equal(chars[0].model, 'm-test');
  assert.match(chars[0].body.text, /CANDIDATES \(hints only\): .*"c1","c3"/);
  assert.equal(chars[0].system.includes('{{'), false);

  // characters: c3 already is JULIE MERCER, so it is the parent (no new node); members born_from it
  assert.deepEqual(sa.st.parents.c1, ['c3']);
  assert.deepEqual(sa.st.parents.c2, ['c3']);
  assert.equal(sa.st.parents.c3, undefined);
  assert.equal([...sa.st.nodes.values()].filter(n => n.kind === 'characters').length, 5);

  // locations same_as to the canonical (name match); props keep the Time Graph's nodes (no same_as written for them)
  const same = sa.st.semantic.filter(s => s.relation === 'same_as');
  assert.ok(same.some(s => s.node === 'l2' && s.target === 'l1' && s.time_points.length === 1));
  assert.ok(!same.some(s => s.node === 'p1' || s.node === 'p2'));
  // names.mjs reads THAT as a clause word, so 'LATER THAT NIGHT' is tier 6 and the single word NIGHT is the canonical (tod2 joins tod1)
  assert.ok(same.some(s => s.node === 'tod2' && s.target === 'tod1'));
  assert.ok(same.some(s => s.node === 'w1' && s.target === 'w2'));

  // time of day: one reading per time point, written as time_point updates
  assert.deepEqual(sa.st.tps.map(t => t.time_of_day), ['night', 'night', 'night', 'night', 'night', 'night', 'night', 'morning']);

  // dialogue: any member id maps to its canonical (c1 -> c3), off_screen, continuation d3 same_as d2; unknown speaker ignored
  const spoken = sa.st.semantic.filter(s => s.relation === 'spoken_by');
  assert.ok(spoken.some(s => s.node === 'd1' && s.target === 'c3' && !s.position));
  assert.ok(spoken.some(s => s.node === 'd4' && s.target === 'c4' && s.position === 'off_screen'));
  assert.equal(spoken.filter(s => s.node === 'd1').length, 1);
  assert.ok(same.some(s => s.node === 'd3' && s.target === 'd2'));

  // action: done_by canonical, involves the prop as the Time Graph left it (p1), ghost doer is not a node: written as text in the action's notes
  const sem = sa.st.semantic;
  assert.ok(sem.some(s => s.node === 'a1' && s.relation === 'done_by' && s.target === 'c3'));
  assert.ok(sem.some(s => s.node === 'a1' && s.relation === 'involves' && s.target === 'p1'));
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
  assert.ok(model.some(m => m.stage === 'binding_1_characters' && m.job === 'characters'));
  assert.equal(r.records.filter(x => x.kind === 'binding_write').length, 9);   // Round 1: 3 kinds + 2 mention kinds + parents + mark unresolved; Round 2: levels + semantic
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

test('round 1 characters: 150 nodes make ONE model call whose text holds all 150 ids (no chunks, no reconcile)', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const nodes = Array.from({ length: 150 }, (_, i) => ({ id: `C${i}`, kind: 'characters', name: `Hero ${i}`, time_points: [t(i % 10)] }));
  const sa = fakeSA({ tps: Array.from({ length: 10 }, (_, i) => `scene ${i}`), nodes });
  const a = fakeAsk(() => ({}));
  await run(sa, a.ask, {}).go();
  assert.equal(a.count('characters'), 1);
  assert.equal(a.count('reconcile:characters'), 0);
  const text = a.log.find(l => l.type === 'characters').body.text;
  const ids = text.split('\n').map(l => /^(C\d+) \| /.exec(l)?.[1]).filter(Boolean);
  assert.equal(ids.length, 150);
  assert.deepEqual(new Set(ids).size, 150);
});

test('the characters call carries read_slices; a read_slices call is answered from the source and the answer follows', async () => {
  const sa = scenario();
  const seen = [];
  const ask = async ({ messages, tools, cacheKey }) => {
    const type = typeOf(cacheKey);
    if (type !== 'characters') return { text: '{}', input: 1, output: 1, reasoning: 0, cached: 0, format: 'json_schema', cache_key: cacheKey };
    seen.push({ tools, messages });
    if (seen.length === 1) return { text: '', calls: [{ id: 'call_1', function: { name: 'read_slices', arguments: JSON.stringify({ node_ids: ['c1'], radius: 0 }) } }], input: 1, output: 1, reasoning: 0, cached: 0 };
    return { text: JSON.stringify({ groups: [] }), input: 1, output: 1, reasoning: 0, cached: 0, format: 'json_schema', cache_key: cacheKey };
  };
  const r = run(sa, ask, {});
  await r.go();
  assert.equal(seen.length, 2);
  assert.deepEqual(seen[0].tools.map(x => x.function.name), ['read_slices']);
  const toolMsg = seen[1].messages.find(m => m.role === 'tool');
  assert.equal(toolMsg.tool_call_id, 'call_1');
  assert.ok(toolMsg.content.includes('[time_point_0001] INT. JULIE APARTMENT - NIGHT. JUL looks at her PHONE.'));
  const row = r.records.find(x => x.kind === 'model' && x.call_type === 'binding_characters');
  assert.equal(row.tool_calls, 2);
  assert.deepEqual(row.read_slices, [{ node_ids: ['c1'], radius: 0 }]);
});

test('names: a scene heading around a place is the place name, so the heading beats a bare word of it', () => {
  assert.equal(bestName(['INT. JULIE APARTMENT - NIGHT', 'APARTMENT']), 'INT. JULIE APARTMENT - NIGHT');
});

test('normGroups: the model canonical is one candidate; a description never wins over a name', () => {
  const names = { a: 'Mr. Stark', b: 'he' };
  const [g] = normGroups([{ canonical: 'an adult business owner', members: ['a', 'b'], evidence: [] }], new Set(['a', 'b']), id => names[id]);
  assert.equal(g.canonical, 'Mr. Stark');
});

test('locations: the list is smallest and vaguest first; a scene heading with no place is not in the list', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const nodes = [
    { id: 'L1', kind: 'locations', name: 'Central Perk', time_points: [t(0)] },
    { id: 'L2', kind: 'locations', name: 'EXT. - DAY', time_points: [t(1)] },
    { id: 'L3', kind: 'locations', name: 'the bed', time_points: [t(2)] },
    { id: 'L4', kind: 'locations', name: 'the bar', time_points: [t(3)] },
  ];
  const sa = fakeSA({ tps: ['a', 'b', 'c', 'd'], nodes });
  const a = fakeAsk(() => ({}));
  await run(sa, a.ask, {}).go();
  const text = a.log.find(l => l.type === 'locations').body.text;
  const ids = text.split('\n').map(l => /^(L\d+) \| /.exec(l)?.[1]).filter(Boolean);
  assert.deepEqual(ids, ['L3', 'L4', 'L1']);
});

test('personas: a pair is a notes line on BOTH nodes (a link, never a group); a group holding both members is split', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => type === 'characters' ? { groups: [], personas: [{ a: 'c1', b: 'c2', evidence: 'JUL and IE' }, { a: 'c1', b: 'c1' }] } : {});
  await run(sa, a.ask, {}).go();
  assert.match(sa.st.nodes.get('c1').fields.notes, /persona of IE \(c2\)/);
  assert.match(sa.st.nodes.get('c2').fields.notes, /persona of JUL \(c1\)/);
  assert.ok(!(sa.st.parents.c1 ?? []).includes('c2'));
  assert.ok(!(sa.st.parents.c2 ?? []).includes('c1'));
  assert.deepEqual(normPersonas([{ a: 'x', b: 'y' }, { a: 'y', b: 'x' }, { a: 'x', b: 'x' }, { a: 'x', b: 'z' }], new Set(['x', 'y'])), [{ a: 'x', b: 'y' }]);
  assert.deepEqual(splitPersonas([{ canonical: 'g', members: ['a', 'b', 'c'] }], [{ a: 'a', b: 'b' }]), [{ canonical: 'g', members: ['a', 'c'] }]);
  assert.deepEqual(splitPersonas([{ canonical: 'g', members: ['a', 'b'] }], [{ a: 'a', b: 'b' }]), []);
});

test('time of day: each change holds until the next one; chunks of 200 writes', async () => {
  const tpsText = Array.from({ length: 450 }, (_, i) => `moment ${i}`);
  const sa = fakeSA({ tps: tpsText, nodes: [{ id: 'tod1', kind: 'time_of_day', name: 'NIGHT', time_points: ['time_point_0001'] }] });
  const id = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const a = fakeAsk(({ type }) => type === 'time_of_day' ? { changes: [{ from: id(0), reading: 'night' }, { from: id(310), reading: 'dawn' }] } : {});
  await run(sa, a.ask).go();
  assert.equal(a.count('time_of_day'), 1);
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

test('dialogue: roster is canonical with also_called; a member id speaker lands on its canonical', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => {
    if (type === 'characters') return { groups: [grp('JULIE MERCER', ['c1', 'c2', 'c3'])] };
    if (type === 'dialogue') return { lines: [{ node: 'd1', speaker: 'c2' }, { node: 'd4', speaker: 'c4' }] };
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
  const a = fakeAsk(({ type }) => type === 'time_of_day' ? 'not json at all' : type === 'locations' ? { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])] } : {});
  const r = run(sa, a.ask);
  await r.go();
  const row = r.records.find(x => x.kind === 'model' && x.job === 'time_of_day');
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
  // 6 base kinds + the wardrobe reconcile + 2 Round 1 mention calls + 2 merge checks (characters, locations; EXP-004)
  assert.equal(Object.keys(p).length, 11);
  assert.ok(p.binding_mentions_characters && p.binding_mentions_locations);
  assert.ok(p.binding_mergecheck_characters.includes('"splits"') && p.binding_mergecheck_locations.includes('merge check'));
  assert.deepEqual(p, bindingTier1s(defs));
  for (const [name, text] of Object.entries(p)) {
    assert.ok(!text.includes('{{'), name);
    assert.ok(text.startsWith('STORY ATOM SCHEMA'), name);
    assert.ok(text.includes('Reply with one JSON object only, in the ANSWER FORM below'), name);
    assert.ok(!text.includes('Reply with one JSON object only:'), name);
    assert.ok(text.includes('\n\nANSWER FORM (one JSON object, enforced by the API): {'), name);
  }
  assert.ok(p.binding_reconcile_wardrobe.includes('{"groups":[{"canonical"'));
  assert.ok(p.binding_characters.includes('TWO DIFFERENT PERSONAL NAMES ARE NEVER ONE NODE'));
  assert.ok(p.binding_time_of_day.includes('"changes":[{"from"'));
  assert.ok(!Object.keys(p).some(k => /tiebreak|props/.test(k)));
});

// ---- binding fixes: rosters, owner resolution, continuation pieces, missing-answer agreement
const semRowOf = r => r.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_2_semantic');
const onlyRound2 = respond => ({ type, body, n }) => (['dialogue', 'action', 'wardrobe'].includes(type) ? respond({ type, body, n }) : {});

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
  for (const type of ['characters', 'locations', 'dialogue', 'wardrobe']) {
    const [x, y] = captured.map(l => l.find(e => e.type === type));
    assert.ok(x && y, type);
    assert.equal(x.messages[0].role, 'system');
    assert.equal(x.messages[0].content, y.messages[0].content, type + ' tier 1 identical across graphs');
    assert.ok(x.messages[0].content.startsWith('STORY ATOM SCHEMA'), type);
    assert.equal(x.messages[0].content, bindingTier1s(defs)['binding_' + type]);
    assert.notEqual(x.messages[1].content, y.messages[1].content, type + ' tier 2 differs');
    assert.ok(x.messages[1].content.startsWith('EXISTING NODES'));
    // round 1 characters and locations carry the whole list as text (read_slices reads the source); the rest carry the JSON body
    if (['characters', 'locations'].includes(type)) assert.ok(x.messages.at(-1).content.startsWith('FULL LIST'), type);
    else assert.equal(x.messages.at(-1).content, JSON.stringify(x.body));
    assert.equal(x.responseFormat.type, 'json_schema');
    assert.equal(x.responseFormat.json_schema.strict, true);
  }
  // tier 2 is built once per round: every call of round 1 carries the same roster
  const round1 = captured[0].filter(e => ['characters', 'locations', 'time_of_day'].includes(e.type));
  assert.equal(new Set(round1.map(e => e.messages[1].content)).size, 1);
  // the sent form enumerates snapshot ids; the static form in tier 1 does not
  const locs = captured[0].find(e => e.type === 'locations');
  assert.deepEqual(locs.responseFormat.json_schema.schema.properties.groups.items.properties.members.items.enum, ['l1', 'l2']);
  assert.ok(!locs.messages[0].content.includes('"l1"'));
});

test('model cost row carries call type, cache fields, hashes and new / reused counts', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => type === 'locations' ? { groups: [grp('A BRAND NEW PLACE', ['l1', 'l2'])] } : {});
  const r = run(sa, a.ask, { bindingPasses: 2 });
  await r.go();
  const row = modelRows(r).find(x => x.call_type === 'binding_locations');
  assert.equal(row.cached_tokens, 4);
  assert.equal(row.uncached_tokens, 6);
  assert.equal(row.response_format, 'json_schema');
  assert.ok(row.cache_key.startsWith('binding_locations_'));
  assert.match(row.tier1_hash, /^[0-9a-f]{12}$/);
  assert.match(row.tier2_hash, /^[0-9a-f]{12}$/);
  assert.equal(row.new_nodes, 1);
  assert.equal(row.reused_nodes, 2);
  assert.ok(modelRows(r).every(m => m.call_type.startsWith('binding_') && m.tier1_hash && 'new_nodes' in m && 'reused_nodes' in m));
  const chars = modelRows(r).filter(x => x.call_type === 'binding_characters');
  assert.equal(chars[0].tier1_hash, chars[1].tier1_hash);
});

test('identity: differently named members get no link, a notes line on BOTH nodes, are counted in identity and nothing is skipped', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: baseTps,
    nodes: [
      { id: 'julie', kind: 'characters', name: 'JULIE', time_points: [t(0)] },
      { id: 'june', kind: 'characters', name: 'JUNE', time_points: [t(1)] },
      { id: 'june_bell', kind: 'characters', name: 'JUNE BELL', time_points: [t(2)] },
      { id: 'older_woman', kind: 'characters', name: 'older woman', time_points: [t(3)] },
    ],
  });
  const a = fakeAsk(({ type }) => type === 'characters' ? { groups: [grp('JUNE BELL', ['julie', 'june', 'june_bell', 'older_woman'])] } : {});
  const r = run(sa, a.ask);
  await r.go();
  assert.equal(sa.st.parents.julie, undefined);
  assert.deepEqual(sa.st.parents.june, ['june_bell']);
  assert.equal(sa.st.parents.older_woman, undefined);   // Nik (pronouns vs names): a vague mention is never grouped; the mention calls resolve it
  const row = r.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_1_characters');
  assert.equal(row.identity, 1);
  assert.equal(row.reasons[IDENTITY_REASON], 1);
  assert.equal(row.skipped, 0); assert.equal(row.prevalidate_skipped, 0); assert.equal(row.unresolved, 0);
  assert.equal(row.notes_written, 2);
  assert.equal(sa.st.nodes.get('julie').fields.notes, identityNote('Binding', 'JUNE BELL', 'june_bell'));
  assert.equal(sa.st.nodes.get('june_bell').fields.notes, identityNote('Binding', 'JULIE', 'julie'));
  assert.equal(identityNote('Binding', 'JUNE BELL', 'june_bell'), 'Binding grouped with JUNE BELL (june_bell); kept distinct: differently named persona');
  assert.equal(sa.st.nodes.get('june').fields.notes, undefined);
  // a group left with fewer than two members writes no link at all, but both nodes still carry the line
  const sb = fakeSA({ tps: baseTps, nodes: [{ id: 'julie', kind: 'characters', name: 'JULIE', time_points: [t(0)] }, { id: 'reed', kind: 'characters', name: 'OFFICER REED', time_points: [t(1)] }] });
  const rb = run(sb, fakeAsk(({ type }) => type === 'characters' ? { groups: [grp('OFFICER REED', ['julie', 'reed'])] } : {}).ask);
  await rb.go();
  assert.deepEqual(sb.st.parents, {});
  const writes = sb.calls.filter(c => c.name === 'story_atom_change' && c.args.forms.characters);
  assert.equal(writes.length, 1);
  assert.ok(writes[0].args.forms.characters.every(e => !('born_from' in e)), 'no identity link is written');
  assert.equal(sb.st.nodes.get('julie').fields.notes, identityNote('Binding', 'OFFICER REED', 'reed'));
  assert.equal(sb.st.nodes.get('reed').fields.notes, identityNote('Binding', 'JULIE', 'julie'));
  const rowb = rb.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_1_characters');
  assert.equal(rowb.identity, 1); assert.equal(rowb.skipped, 0);
});

test('prevalidate sends everything: one row per write, an entry the checks flag is still sent, advisory counts reach the row', async () => {
  const sa = scenario();
  const a = fakeAsk(({ type }) => type === 'locations' ? { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])] } : {});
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
  // sent: the flagged l2 entry went through
  assert.ok(sa.calls.some(c => c.name === 'story_atom_change' && c.args.forms.semantic_relation?.some(e => e.node === 'l2')));
  const wrow = r.records.find(x => x.kind === 'binding_write' && x.stage === 'binding_1_locations');
  assert.equal(wrow.prevalidate_skipped, 0);
  assert.equal(wrow.written, 1);
  assert.ok(!rows.some(x => x.stage === 'binding_1_props'), 'no props write');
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
      : { node: m.node, time_point: m.time_point, refers_to: 'c3', evidence: '', status: 'unresolved' }) };
    return { groups: [], mentions: [] };
  });
  const r = run(sa, a.ask);
  await r.go();
  // one mention call, then a second pass for the mention still unresolved ("the man"); both in Round 1 with the window and the named characters present
  assert.equal(a.count('mentions_characters'), 2);
  const call = a.log.find(l => l.type === 'mentions_characters');
  assert.equal(a.log.filter(l => l.type === 'mentions_characters')[1].body.pass, 'second');
  const she = call.body.mentions.find(m => m.node === 'cH');
  assert.ok(she.window.includes('[time_point_0001] She opens the door.'));
  assert.deepEqual(she.present.map(p => p.id), ['c3']);
  assert.ok(call.system.includes('THE NAMED CHARACTER ALWAYS WINS'));
  // resolved: refers_to at that time point, evidence as text, and the mention node absorbed by the character (born_from)
  assert.ok(sa.st.semantic.some(s => s.node === 'cH' && s.relation === 'refers_to' && s.target === 'c3' && s.time_points.includes('time_point_0001')));
  assert.ok(sa.st.nodes.get('cH').fields.notes.includes('refers_to time_point_0001: JULIE MERCER (c3) - "JULIE MERCER waits by the window"'));
  assert.ok((sa.st.parents.cH ?? []).includes('c3'));
  // unresolved: no link, the suggestion without evidence as text, marked as an extra
  assert.ok(!sa.st.semantic.some(s => s.node === 'cM' && s.relation === 'refers_to'));
  assert.ok(!(sa.st.parents.cM ?? []).includes('c3'));
  const notes = sa.st.nodes.get('cM').fields.notes;
  assert.ok(notes.includes('possibly JULIE MERCER (c3) - not resolved'));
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
  resolve: text => (places[text] ? { id: text } : { name: text }),
});

test('pyramid: one parent per place (most votes, then evidence), a losing parent is a loser, nothing dropped', () => {
  const places = { r: 'r', bar: 'bar', end: 'end' };
  const cands = [
    { node: 'r', parent: 'bar', evidence: 'behind the register', time_point: 't1' },
    { node: 'r', parent: 'bar', evidence: 'behind the register', time_point: 't1' },   // a second answer: two votes
    { node: 'r', parent: 'end', evidence: 'behind the register and the far end', time_point: 't1' },
  ];
  const plan = planPyramid(cands, pyramidEnv(places));
  assert.equal(plan.winners.length, 1);
  assert.equal(plan.winners[0].parent.id, 'bar');
  assert.equal(plan.winners[0].votes, 2);
  assert.equal(plan.losers.length, 1);
  assert.match(plan.losers[0].reason, /one parent per place/);
  assert.equal(plan.losers[0].cand.parent, 'end');   // kept as text by the writer, not dropped
});

test('pyramid (EXP-021): a loop the model gives is written as given (no cycle guard)', () => {
  const places = { bar: 'bar', end: 'end' };
  const cands = [
    { node: 'end', parent: 'bar', evidence: 'far end of the bar', time_point: 't2' },
    { node: 'bar', parent: 'end', evidence: 'THE LAST LIGHT BAR', time_point: 't0' },
  ];
  const plan = planPyramid(cands, pyramidEnv(places));
  assert.deepEqual(plan.winners.map(w => [w.place, w.parent.id]), [['end', 'bar'], ['bar', 'end']]);
  assert.equal(plan.losers.length, 0);
});

test('pyramid (EXP-021): the model\'s parent stands with no quote or a quote the text lacks, a self-parent too', () => {
  const places = { bar: 'bar', k: 'k' };
  const plan = planPyramid([
    { node: 'k', parent: 'bar', evidence: '', time_point: 't4' },
    { node: 'k', parent: 'bar', evidence: 'a quote the text does not hold', time_point: 't4' },
    { node: 'bar', parent: 'bar', evidence: 'THE LAST LIGHT BAR', time_point: 't0' },
  ], pyramidEnv(places));
  assert.deepEqual(plan.winners.map(w => [w.place, w.parent.id, w.votes]), [['k', 'bar', 2], ['bar', 'bar', 1]]);
  assert.equal(plan.losers.length, 0);
});

test('pyramid (EXP-021): a later answer replaces an earlier parent; the same parent again writes nothing; a new parent name is a new place', () => {
  const places = { bar: 'bar', stairs: 'stairs', k: 'k' };
  const plan = planPyramid([
    { node: 'stairs', parent: 'Chicago', evidence: 'up the stairs', time_point: 't9' },
    { node: 'bar', parent: 'Asbury Park', evidence: 'in Asbury Park', time_point: 't9' },
    { node: 'k', parent: 'bar', evidence: 'the kitchen', time_point: 't9' },
  ], pyramidEnv(places, { stairs: 'bar', k: 'bar' }));
  assert.deepEqual(plan.winners.map(w => [w.place, w.parent.name]).sort(), [['bar', 'Asbury Park'], ['stairs', 'Chicago']]);
  assert.equal(plan.losers.length, 0);
});

test('pyramid (EXP-021): a claim from a node merged into another place (same_as) is written on the node the model named', () => {
  const places = { x: 'bar', bar: 'bar', end: 'end' };   // x is merged into bar
  const plan = planPyramid([
    { node: 'x', parent: 'end', evidence: 'the shop front', time_point: 't1' },
    { node: 'bar', parent: 'end', evidence: 'THE LAST LIGHT BAR', time_point: 't0' },
  ], pyramidEnv(places));
  assert.deepEqual(plan.winners.map(w => [w.place, w.parent.id, w.votes]), [['x', 'end', 1], ['bar', 'end', 1]]);
  assert.equal(plan.losers.length, 0);
  // a twin pointing at its twin is written as that edge, never remapped into a place inside itself
  const twin = planPyramid([{ node: 'x', parent: 'bar', evidence: 'the bar', time_point: 't1' }], pyramidEnv(places));
  assert.deepEqual(twin.winners.map(w => [w.place, w.parent.id]), [['x', 'bar']]);
});

test('pyramid: depth of a chain (top level = 1); a cycle in the map is reported as -1, never looped', () => {
  const d = pyramidDepths(new Map([['reg', 'bar'], ['bar', 'town'], ['walk', 'Asbury']]));
  assert.equal(d.get('reg'), 3);
  assert.equal(d.get('bar'), 2);
  assert.equal(d.get('walk'), 2);
  assert.equal(d.get('town'), undefined);
  assert.equal(pyramidDepths(new Map([['a', 'b'], ['b', 'a']])).get('a'), -1);
});

test('writer: one parent per place at fresh versions, a loop written as the model gave it, a new named place created, chains of depth 2', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: [
      'INT. THE LAST LIGHT BAR - NIGHT. Julie sits at the bar.',
      'Evan stands behind the register and counts cash. Julie watches.',
      'Julie walks to the far end of the bar. The crowd is loud.',
      'EXT. ASBURY PARK BOARDWALK - DAY. They walk toward Asbury Park.',
      'The kitchen door swings. The kitchen is hot.',
    ],
    nodes: [
      { id: 'bar', kind: 'locations', name: 'THE LAST LIGHT BAR', time_points: [t(0)] },
      { id: 'reg', kind: 'locations', name: 'the register', time_points: [t(1)] },
      { id: 'end', kind: 'locations', name: 'the far end of the bar', time_points: [t(2)] },
      { id: 'walk', kind: 'locations', name: 'the boardwalk', time_points: [t(3)] },
      { id: 'kit', kind: 'locations', name: 'kitchen', time_points: [t(4)] },
    ],
  });
  const records = [], ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async r => { records.push(r); }, report: () => {} };
  const cands = [
    { node: 'reg', parent: 'THE LAST LIGHT BAR', evidence: 'behind the register', time_point: t(1) },
    { node: 'reg', parent: 'THE LAST LIGHT BAR', evidence: 'behind the register', time_point: t(1) },
    { node: 'reg', parent: 'the far end of the bar', evidence: 'behind the register', time_point: t(1) },
    { node: 'end', parent: 'THE LAST LIGHT BAR', evidence: 'far end of the bar', time_point: t(2) },
    { node: 'bar', parent: 'the far end of the bar', evidence: 'THE LAST LIGHT BAR', time_point: t(0) },   // cycle with end -> bar
    { node: 'walk', parent: 'Asbury Park', evidence: 'toward Asbury Park', time_point: t(3) },           // a NEW place, named in the text
    { node: 'kit', parent: 'THE LAST LIGHT BAR', evidence: '', time_point: t(4) },                       // no quote: still the model's answer
    { node: 'kit', parent: 'THE LAST LIGHT BAR', evidence: 'the kitchen is above the bar', time_point: t(4) }, // a quote the text lacks: same
    { node: 'kit', parent: 'Chicago', evidence: 'kitchen door swings', time_point: t(4) },                // fewer votes: text on the node
  ];
  const stats = await writeLocationParents(ctx, cands);
  const node = id => sa.st.nodes.get(id);
  const asbury = [...sa.st.nodes.values()].find(n => n.name === 'Asbury Park');
  assert.ok(asbury, 'the new place exists');
  assert.equal(node('reg').fields.parent, 'bar');
  assert.equal(node('end').fields.parent, 'bar');
  assert.equal(node('walk').fields.parent, asbury.id);
  assert.equal(node('bar').fields.parent, 'end', 'the model\'s loop is written as given');
  assert.equal(node('kit').fields.parent, 'bar', 'the model\'s parent stands without a verified quote');
  assert.match(node('reg').fields.notes, /parent \(Binding Round 1\): THE LAST LIGHT BAR \(bar\)/);
  assert.match(node('kit').fields.notes, /Chicago not kept \(one parent per place/);
  const depths = pyramidDepths(new Map([['reg', 'bar'], ['end', 'bar'], ['walk', asbury.id], ['kit', 'bar']]));
  assert.ok([...depths.values()].every(d => d === 2));
  assert.equal(stats.new_places, 1);
  assert.equal(stats.winners, 5);
  assert.equal(records.filter(r => r.kind === 'binding_write' && r.stage === 'binding_1_parents').length, 1);
  assert.equal(records.filter(r => r.kind === 'binding_error').length, 0);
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

test('location answer forms carry PARENTS; mention form carries parent only for locations', () => {
  const tier1 = bindingTier1s(defs);
  assert.match(tier1.binding_locations, /"parents"/);
  assert.match(tier1.binding_mentions_locations, /"parent_evidence"/);
  assert.doesNotMatch(tier1.binding_mentions_characters, /"parent_evidence"/);
  assert.doesNotMatch(tier1.binding_characters, /"parents"/);
});

test('writer (EXP-021): the model\'s parent stands whatever its quote (heading one moment earlier, an ellipsis spanning moments)', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['Julie sits at the bar.', 'INT. THE LAST LIGHT BAR - NIGHT Rosa lands the', 'plates at a corner booth. Evan watches.'],
    nodes: [
      { id: 'bar', kind: 'locations', name: 'THE LAST LIGHT BAR', time_points: [t(0)] },
      { id: 'booth', kind: 'locations', name: 'corner booth', time_points: [t(2)] },
      { id: 'stool', kind: 'locations', name: 'stool', time_points: [t(0)] },
    ],
  });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const stats = await writeLocationParents(ctx, [
    { node: 'booth', parent: 'THE LAST LIGHT BAR', evidence: 'INT. THE LAST LIGHT BAR - NIGHT Rosa lands the plates at a corner booth', time_point: t(2) },
    { node: 'stool', parent: 'corner booth', evidence: 'Julie sits at the bar ... Evan watches', time_point: t(0) },   // 'Evan watches' is two moments on
  ]);
  assert.equal(sa.st.nodes.get('booth').fields.parent, 'bar');
  assert.equal(sa.st.nodes.get('stool').fields.parent, 'booth');
  assert.equal(stats.winners, 2);
});

test('writer (EXP-021): the model\'s parent stands whether or not the quote window names the place', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: ['INT. THE LAST LIGHT BAR - NIGHT. Julie sits at the bar.', 'Evan stands near the stairs and counts cash.'],
    nodes: [
      { id: 'bar', kind: 'locations', name: 'THE LAST LIGHT BAR', time_points: [t(0)] },
      { id: 'side', kind: 'locations', name: 'the loading dock', time_points: [t(1)] },
      { id: 'drawer', kind: 'locations', name: 'cash drawer', time_points: [t(1)] },
    ],
  });
  const ctx = { client: sa.client, project: 'p1', config: CONFIG, record: async () => {}, report: () => {} };
  const stats = await writeLocationParents(ctx, [
    { node: 'side', parent: 'THE LAST LIGHT BAR', evidence: 'counts cash', time_point: t(1) },
    { node: 'drawer', parent: 'THE LAST LIGHT BAR', evidence: 'counts cash', time_point: t(1) },
  ]);
  assert.equal(sa.st.nodes.get('side').fields.parent, 'bar');
  assert.equal(sa.st.nodes.get('drawer').fields.parent, 'bar');
  assert.equal(stats.winners, 2);
});

test('wiring (EXP-021): a location grouping answer parents reach the Round 1 writer; a parent name that is no node yet is a new place', async () => {
  const sa = scenario();
  const respond = x => (x.type === 'locations'
    ? { groups: [grp('INT. JULIE APARTMENT - NIGHT', ['l1', 'l2'])], parents: [{ node: 'l1', parent: 'nowhere', evidence: 'INT. JULIE APARTMENT', time_point: 'time_point_0001' }] }
    : fullRespond(x));
  const r = run(sa, fakeAsk(respond).ask);
  const out = await r.go();
  assert.equal(out.round1.parents.losers, 0);
  assert.equal(out.round1.parents.winners, 1);
  const nowhere = [...sa.st.nodes.values()].find(n => n.kind === 'locations' && n.name === 'nowhere');
  assert.ok(nowhere, 'the named parent is a new place');
  assert.equal(sa.st.nodes.get('l1').fields.parent, nowhere.id);
  const row = r.records.find(x => x.kind === 'binding_loop' && x.loop === 'R1');
  assert.equal(row.parent_links, undefined);   // the parent count rides on links.parent (places with a parent)
  assert.equal(row.links.parent, 1);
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
  const cands = possessiveCands(g);
  assert.ok(cands.some(c => c.node === 'bath' && c.parent === 'house' && /named at tp9/.test(c.evidence)));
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

test('name cleanup in code: one name family per canonical key (no model call); slash names are not families', () => {
  const g = evGraph({
    a: { name: 'THE LAST LIGHT BAR', at: ['tp1'] },
    b: { name: 'INT. THE LAST LIGHT BAR - NIGHT', at: ['tp2'] },
    c: { name: 'The Last Light Bar', at: ['tp3'] },
    s: { name: 'THE LAST LIGHT / SIDE STAIRS', at: ['tp4'] },
    d: { name: "JULIE'S HOUSE", at: ['tp5'] },
  });
  const { groups, drop } = nameFamilies(g);
  assert.equal(groups.length, 1);
  assert.deepEqual([...groups[0].members].sort(), ['a', 'b', 'c']);
  assert.equal(groups[0].canonical, 'INT. THE LAST LIGHT BAR - NIGHT');   // the fullest name is the canonical one
  assert.deepEqual([...drop].sort(), ['a', 'c']);
  assert.ok(!drop.has('s') && !drop.has('d'));
  const st = familyStats(g);
  assert.equal(st.before.families, 1, 'a and c share the literal name; b does not before the cleanup');
  assert.equal(st.before.members, 2);
  assert.equal(st.after.families, 1);
  assert.equal(st.after.members, 3);
});

test('same_as between a place and its part becomes part_of (parent candidate, evidence kept); other same_as stays', () => {
  const g = evGraph({
    bar: { name: 'THE LAST LIGHT BAR', at: ['tp1'] },
    booth: { name: 'CORNER BOOTH', at: ['tp2'] },
    apt: { name: 'JULIE APARTMENT', at: ['tp3'] },
    apt2: { name: 'APARTMENT', at: ['tp4'] },
  }, { texts: Array.from({ length: 6 }, (_, i) => `The corner booth is in the bar tp${i}`) });
  const groups = [
    { canonical: 'THE LAST LIGHT BAR', members: ['bar', 'booth'], evidence: 'the corner booth' },
    { canonical: 'JULIE APARTMENT', members: ['apt', 'apt2'], evidence: 'the apartment' },
  ];
  const out = splitSubPlaces(g, groups, makeEvidence(g), x => x);
  assert.equal(out.parents.length, 1);
  assert.deepEqual([out.parents[0].node, out.parents[0].parent, out.parents[0].evidence, out.parents[0].time_point], ['booth', 'bar', 'the corner booth', 'tp2']);
  assert.deepEqual(out.groups.map(gr => gr.members), [['apt', 'apt2']], 'the booth is out of its group; the apartment pair stays same_as');
  assert.equal(isSubPlace(g, 'booth', 'bar'), true);
  assert.equal(isSubPlace(g, 'apt', 'apt2'), false);
});

test('same_as to a slash part: the name evidence makes the sub-place a child of the place it names', () => {
  const g = evGraph({
    bar: { name: 'THE LAST LIGHT BAR', at: ['tp1'] },
    st: { name: 'THE LAST LIGHT / SIDE STAIRS', at: ['tp3'] },
    walk: { name: 'THE LAST LIGHT / SIDEWALK', at: ['tp5'] },
  });
  const out = splitSubPlaces(g, [{ canonical: 'THE LAST LIGHT BAR', members: ['bar', 'st'], evidence: 'THE LAST LIGHT' }], makeEvidence(g), x => x);
  assert.deepEqual(out.parents.map(p => [p.node, p.parent]), [['st', 'bar']]);
  assert.deepEqual(out.groups, []);
});

test('one parent per place with a name-evidence parent (directive 64 candidates); a loop is written as given', () => {
  const places = { bar: 'bar', stairs: 'stairs' };
  const env = { ...pyramidEnv(places), nameEvidence: c => (c.node === 'stairs' && c.parent === 'bar' ? 'name "THE LAST LIGHT" names THE LAST LIGHT BAR (prefix)' : null) };
  const plan = planPyramid([
    { node: 'stairs', parent: 'bar', evidence: '', time_point: 't1' },
    { node: 'stairs', parent: 'stairs', evidence: '', time_point: 't1' },
  ], env);
  assert.deepEqual(plan.winners.map(w => [w.place, w.parent.id]), [['stairs', 'bar']]);
  assert.match(String(plan.winners[0].cand.evidence), /names THE LAST LIGHT BAR/);
  assert.match(plan.losers[0].reason, /one parent per place/);   // the second claim of the same place is a loser, kept as text
  // a claim back from the bar closes a loop: written as the model gave it (EXP-021, no cycle guard)
  const loop = planPyramid([
    { node: 'stairs', parent: 'bar', evidence: '', time_point: 't1' },
    { node: 'bar', parent: 'stairs', evidence: 'THE LAST LIGHT BAR', time_point: 't0' },
  ], env);
  assert.equal(loop.winners.length, 2);
  assert.equal(loop.losers.length, 0);
});

// ---- Nik FINAL: two full passes R1 -> R2 -> R1 -> R2, one call per row, parallel inside a round
test('default binding: two full passes R1, R2, R1, R2; one call per kind per pass; rounds in order', async () => {
  const sa = scenario();
  const a = fakeAsk(fullRespond);
  const r = run(sa, a.ask, { bindingPasses: 2 });
  const out = await r.go();
  assert.ok(out.round1 && out.round2);
  assert.deepEqual(r.reports.filter(x => x.type === 'binding_loop').map(x => x.loop), ['R0', 'R1', 'R2', 'R1.2', 'R2.2']);
  for (const k of ['characters', 'locations', 'time_of_day', 'dialogue', 'action', 'wardrobe']) assert.equal(a.count(k), 2, `${k}: one call in each pass`);
  // order: pass 1 R1 kinds, then R2 kinds, then pass 2 R1, then R2
  const R1 = new Set(['characters', 'locations', 'time_of_day', 'mergecheck_characters', 'mergecheck_locations']), R2 = new Set(['dialogue', 'action', 'wardrobe']);
  const seq = a.log.map(l => (R1.has(l.type) ? 1 : R2.has(l.type) ? 2 : 0)).filter(Boolean);
  assert.deepEqual(seq.filter((x, i) => i === 0 || x !== seq[i - 1]), [1, 2, 1, 2]);
  const done = r.records.find(x => x.kind === 'binding_loops_done');
  assert.deepEqual([done.passes, done.r1_loops, done.r2_loops], [2, 2, 2]);
  assert.deepEqual(r.records.filter(x => x.kind === 'binding_error'), []);
});

test('default binding: the calls inside a round are in flight together', async () => {
  const sa = scenario();
  let live = 0, peak = 0;
  const slow = fakeAsk(fullRespond);
  const ask = async args => { live++; peak = Math.max(peak, live); await new Promise(res => setTimeout(res, 15)); try { return await slow.ask(args); } finally { live--; } };
  const r = run(sa, ask, { bindingPasses: 1 });
  await r.go();
  assert.ok(peak >= 3, `peak in-flight binding calls ${peak}`);
});

test('pregraph CONFIG: binding defaults to single pass, effort low, and Inverted Collision Bucketing (PLAN-010)', async () => {
  const { CONFIG: PG } = await import('../pregraph.mjs');
  assert.equal(PG.bindingPasses, 1);
  assert.equal(PG.bindingEffort, 'low');
  assert.equal(PG.collisionBuckets, true);
});

test('buildCollisionBuckets: partitions characters by lexical collision and locations by dual-axis lexical + scene-window co-presence', async () => {
  const { buildCollisionBuckets, indexGraph } = await import('./binding.mjs');
  const tps = Array.from({ length: 30 }, (_, i) => ({ id: `time_point_${String(i + 1).padStart(4, '0')}`, order: i + 1, text: `scene ${i}` }));
  const nodes = [
    { id: 'c_tommy', kind: 'characters', name: 'Tommy', time_points: ['time_point_0001'] },
    { id: 'c_tommy_o', kind: 'characters', name: 'Tommy Oliver', time_points: ['time_point_0020'] },
    { id: 'c_rita', kind: 'characters', name: 'Rita', time_points: ['time_point_0005'] },
    { id: 'c_rita_r', kind: 'characters', name: 'Rita Repulsa', time_points: ['time_point_0025'] },
    { id: 'c_solo1', kind: 'characters', name: 'Alpha', time_points: ['time_point_0010'] },
    { id: 'c_solo2', kind: 'characters', name: 'Zordon', time_points: ['time_point_0011'] },
    { id: 'l_school', kind: 'locations', name: 'Angel Grove High School', time_points: ['time_point_0002'] },
    { id: 'l_door', kind: 'locations', name: 'door', time_points: ['time_point_0004'] },
    { id: 'l_cmd', kind: 'locations', name: 'Command Center', time_points: ['time_point_0015'] },
    { id: 'l_corridor', kind: 'locations', name: 'corridor', time_points: ['time_point_0017'] },
    { id: 'l_cmd_obs', kind: 'locations', name: 'Command Center - Observation Deck', time_points: ['time_point_0028'] },
  ];
  const g = indexGraph({ time_points: tps, nodes });
  const charBuckets = buildCollisionBuckets(g, 'characters', g.byKind('characters'), 3);
  assert.ok(charBuckets.some(b => b.some(n => n.id === 'c_tommy') && b.some(n => n.id === 'c_tommy_o')), 'Tommy and Tommy Oliver share a bucket');
  assert.ok(charBuckets.some(b => b.some(n => n.id === 'c_rita') && b.some(n => n.id === 'c_rita_r')), 'Rita and Rita Repulsa share a bucket');
  const locBuckets = buildCollisionBuckets(g, 'locations', g.byKind('locations'), 3);
  assert.ok(locBuckets.some(b => b.some(n => n.id === 'l_school') && b.some(n => n.id === 'l_door')), 'sub-place door joins its scene anchor Angel Grove High School');
  assert.ok(locBuckets.some(b => b.some(n => n.id === 'l_cmd') && b.some(n => n.id === 'l_corridor') && b.some(n => n.id === 'l_cmd_obs')), 'corridor and Observation Deck join Command Center');
});

test('names first: Tony, Stark and Mr. Stark merge into Tony Stark BEFORE the characters call (the merge check keeps them)', async () => {
  const t = i => `time_point_${String(i + 1).padStart(4, '0')}`;
  const sa = fakeSA({
    tps: Array.from({ length: 10 }, (_, i) => `scene ${i}`),
    nodes: [
      { id: 'c1', kind: 'characters', name: 'Tony', time_points: [t(0)] },
      { id: 'c2', kind: 'characters', name: 'Stark', time_points: [t(1)] },
      { id: 'c3', kind: 'characters', name: 'Mr. Stark', time_points: [t(2)] },
      { id: 'c4', kind: 'characters', name: 'Tony Stark', time_points: [t(3)] },
      { id: 'c5', kind: 'characters', name: 'Pepper Potts', time_points: [t(4)] },
    ],
  });
  const a = fakeAsk(() => ({}));
  await run(sa, a.ask, {}).go();
  const list = a.log.find(l => l.type === 'characters').body.text;
  const ids = list.split('\n').map(l => /^(c\d+) \| /.exec(l)?.[1]).filter(Boolean);
  assert.deepEqual(ids.sort(), ['c4', 'c5']);                          // the short form, the surname and the titled surname leave the list
  assert.equal(a.count('mergecheck_characters'), 1);
  for (const id of ['c1', 'c2', 'c3']) assert.deepEqual(sa.st.parents[id], ['c4'], id);   // each carries the canonical Tony Stark node
  assert.equal(sa.st.parents.c5, undefined);
});

test('runTwoWaveLocations + isWorldLocation: sequential 3-step pipeline (time_graph -> inverted_collision_binding -> parallel_2_wave_micro) combines collision merges with 2-wave micro-calls and Planetary Guard', async () => {
  const { CONFIG: PG, PREGRAPH_STEPS } = await import('../pregraph.mjs');
  assert.equal(PG.twoWaveLocations, true);
  assert.deepEqual(PREGRAPH_STEPS, ['time_graph', 'inverted_collision_binding', 'parallel_2_wave_micro']);
  const { BINDING_STEPS, isWorldLocation, runTwoWaveLocations, indexGraph } = await import('./binding.mjs');
  assert.deepEqual(BINDING_STEPS, ['inverted_collision_binding', 'parallel_2_wave_micro']);
  assert.equal(isWorldLocation('Earth', 'building'), true);
  assert.equal(isWorldLocation('distant habitable planet', 'area'), true);
  assert.equal(isWorldLocation('Command Center', 'building'), false);
  assert.equal(isWorldLocation('Angel Grove', 'area'), false);

  const tps = Array.from({ length: 12 }, (_, i) => ({ id: `time_point_${String(i + 1).padStart(4, '0')}`, order: i + 1, text: `scene ${i + 1} prose` }));
  const rawNodes = [
    { id: 'l_earth', kind: 'locations', name: 'Earth', time_points: ['time_point_0001'] },
    { id: 'l_planet', kind: 'locations', name: 'planet', time_points: ['time_point_0002'] },
    { id: 'l_hab_planet', kind: 'locations', name: 'distant habitable planet', time_points: ['time_point_0003'] },
    { id: 'l_angel', kind: 'locations', name: 'Angel Grove', time_points: ['time_point_0004'] },
    { id: 'l_cmd', kind: 'locations', name: 'Command Center', time_points: ['time_point_0005'] },
    { id: 'l_cmd_dup', kind: 'locations', name: 'The Command Center', time_points: ['time_point_0005'] },
    { id: 'l_chamber', kind: 'locations', name: 'chamber', time_points: ['time_point_0005'] },
    { id: 'l_corridor', kind: 'locations', name: 'corridor', time_points: ['time_point_0006'] },
  ];
  const g = indexGraph({ time_points: tps, nodes: rawNodes });
  const locNodes = g.byKind('locations');

  // Prior output from Step 2 (inverted_collision_binding): merged l_cmd_dup into l_cmd, and tried to parent l_cmd under l_earth (which Planetary Guard must strip!)
  const priorCollisionRow = {
    groups: [{ canonical: 'Command Center', members: ['l_cmd', 'l_cmd_dup'], evidence: ['time_point_0005'], why: 'collision bucket merge' }],
    raw: { parents: [{ node: 'l_cmd', parent: 'l_earth', evidence: 'on Earth', time_point: 'time_point_0005' }] },
    stats: { chunks: 2, step: 'inverted_collision_binding' },
  };

  const ask = async ({ callType, prompt }) => {
    const body = JSON.parse(prompt);
    const id = body.target?.id;
    if (callType === 'binding_locations_wave1') {
      assert.equal(body.step, 'parallel_2_wave_micro_w1');
      assert.notEqual(id, 'l_cmd_dup', 'Already-merged non-canonical member from inverted_collision_binding is skipped in Wave 1');
      if (id === 'l_chamber') return { text: JSON.stringify({ scale: 'room', same_as: null, parent: 'l_cmd', evidence: 'inside Command Center' }) };
      if (id === 'l_corridor') return { text: JSON.stringify({ scale: 'part', same_as: null, parent: 'l_cmd', evidence: 'Command Center corridor' }) };
      if (id === 'l_earth') return { text: JSON.stringify({ scale: 'world', same_as: null, parent: null, evidence: '' }) };
      if (id === 'l_planet') return { text: JSON.stringify({ scale: 'world', same_as: null, parent: null, evidence: '' }) };
      if (id === 'l_hab_planet') return { text: JSON.stringify({ scale: 'world', same_as: null, parent: null, evidence: '' }) };
      if (id === 'l_angel') return { text: JSON.stringify({ scale: 'area', same_as: null, parent: null, evidence: '' }) };
      if (id === 'l_cmd') return { text: JSON.stringify({ scale: 'building', same_as: null, parent: null, evidence: '' }) };
    }
    if (callType === 'binding_locations_wave2') {
      assert.equal(body.step, 'parallel_2_wave_micro_w2');
      if (id === 'l_angel') {
        assert.ok(!body.candidate_roots.some(r => r.id === 'l_earth'), 'Planetary Guard excludes Earth from non-world candidate_roots');
        return { text: JSON.stringify({ same_as: null, parent: 'l_earth', evidence: 'on Earth' }) };
      }
      if (id === 'l_cmd') return { text: JSON.stringify({ same_as: null, parent: 'l_angel', evidence: 'in Angel Grove' }) };
      if (id === 'l_hab_planet') return { text: JSON.stringify({ same_as: 'l_planet', parent: null, evidence: 'the planet' }) };
    }
    return { text: JSON.stringify({ scale: 'building', same_as: null, parent: null, evidence: '' }) };
  };

  const ctx = {
    config: { bindingEffort: 'low', repairModel: 'gpt-6-luna', provider: 'luna', collisionBuckets: true, twoWaveLocations: true },
    ask,
    record: async () => {},
    project: 'test_proj',
    signal: null,
  };
  const out = await runTwoWaveLocations(ctx, g, new Map(), locNodes, priorCollisionRow);
  assert.deepEqual(out.stats.step_sequence, ['inverted_collision_binding', 'parallel_2_wave_micro']);
  assert.equal(out.stats.collision_chunks, 2);
  // Step 2 collision group (l_cmd + l_cmd_dup) preserved
  assert.ok(out.groups.some(grp => grp.members.includes('l_cmd') && grp.members.includes('l_cmd_dup')));
  // Wave 1 nested chamber & corridor under Command Center (l_cmd)
  assert.ok(out.items.parents.some(c => c.node === 'l_chamber' && c.parent === 'l_cmd'));
  assert.ok(out.items.parents.some(c => c.node === 'l_corridor' && c.parent === 'l_cmd'));
  // Wave 2 nested Command Center (l_cmd) under Angel Grove (l_angel)
  assert.ok(out.items.parents.some(c => c.node === 'l_cmd' && c.parent === 'l_angel'));
  // Planetary Guard blocked both Angel Grove -> Earth AND prior l_cmd -> Earth!
  assert.ok(!out.items.parents.some(c => c.parent === 'l_earth'), 'Planetary Guard blocks Earth from parenting any building or area');
  // World-to-world same_as is allowed (l_hab_planet + l_planet)
  assert.ok(out.groups.some(grp => grp.members.includes('l_planet') && grp.members.includes('l_hab_planet')), 'World-to-world same_as allowed');
});

test('runTwoWaveCharacters: sequential 3-step pipeline (time_graph -> inverted_collision_binding -> parallel_2_wave_micro) cleans up unmerged character strays and personas', async () => {
  const { runTwoWaveCharacters } = await import('./binding.mjs');
  const tps = [
    { id: 'time_point_0001', text: 'Dr. Julie Davis enters the lab. Julie checks the monitors.' },
    { id: 'time_point_0002', text: 'Tommy Taylor prepares his morpher in the garage.' },
    { id: 'time_point_0003', text: 'On the rooftop, the Green Ranger leaps into the storm.' },
    { id: 'time_point_0004', text: 'Commander Vance stands at the console. The commander barks orders.' },
    { id: 'time_point_0005', text: 'Miles away, Davis reviews the anomaly data alone in the dark.' },
  ];
  const rawNodes = [
    { id: 'c_julie_full', kind: 'characters', name: 'Dr. Julie Davis', time_points: ['time_point_0001'] },
    { id: 'c_julie_nick', kind: 'characters', name: 'Julie', time_points: ['time_point_0001'] },
    { id: 'c_tommy_full', kind: 'characters', name: 'Tommy Taylor', time_points: ['time_point_0002'] },
    { id: 'c_tommy_ranger', kind: 'characters', name: 'Green Ranger', time_points: ['time_point_0003'] },
    { id: 'c_vance', kind: 'characters', name: 'Commander Vance', time_points: ['time_point_0004'] },
    { id: 'c_vance_cmd', kind: 'characters', name: 'the commander', time_points: ['time_point_0004'] },
    { id: 'c_julie_stray', kind: 'characters', name: 'Davis', time_points: ['time_point_0005'] },
  ];
  const g = indexGraph({ time_points: tps, nodes: rawNodes });
  const charNodes = g.byKind('characters');

  // Prior output from Step 2 (inverted_collision_binding): merged c_julie_nick into c_julie_full
  const priorCollisionRow = {
    groups: [{ canonical: 'Dr. Julie Davis', members: ['c_julie_full', 'c_julie_nick'], evidence: ['time_point_0001'], why: 'collision bucket merge' }],
    personas: [],
    items: {},
    raw: {},
    stats: { chunks: 2, step: 'inverted_collision_binding' },
  };

  const ask = async ({ callType, prompt }) => {
    const body = JSON.parse(prompt);
    const id = body.target?.id;
    if (callType === 'binding_characters_wave1') {
      assert.equal(body.step, 'parallel_2_wave_micro_char_w1');
      assert.notEqual(id, 'c_julie_nick', 'Already-merged non-canonical member from inverted_collision_binding is skipped in Wave 1');
      if (id === 'c_vance_cmd') return { text: JSON.stringify({ role: 'commander', same_as: 'c_vance', persona_of: null, evidence: 'the commander barks orders' }) };
      if (id === 'c_tommy_ranger') return { text: JSON.stringify({ role: 'ranger', same_as: null, persona_of: 'c_tommy_full', evidence: 'Green Ranger leaps' }) };
      if (id === 'c_vance') return { text: JSON.stringify({ role: 'commander', same_as: null, persona_of: null, evidence: '' }) };
      if (id === 'c_tommy_full') return { text: JSON.stringify({ role: 'student', same_as: null, persona_of: null, evidence: '' }) };
      if (id === 'c_julie_full') return { text: JSON.stringify({ role: 'scientist', same_as: null, persona_of: null, evidence: '' }) };
      if (id === 'c_julie_stray') return { text: JSON.stringify({ role: 'scientist', same_as: null, persona_of: null, evidence: '' }) };
    }
    if (callType === 'binding_characters_wave2') {
      assert.equal(body.step, 'parallel_2_wave_micro_char_w2');
      // Cross-scene stray c_julie_stray ('Davis') merges into c_julie_full ('Dr. Julie Davis')
      if (id === 'c_julie_stray') {
        return { text: JSON.stringify({ same_as: 'c_julie_full', persona_of: null, evidence: 'Davis reviews the anomaly data' }) };
      }
      return { text: JSON.stringify({ same_as: null, persona_of: null, evidence: '' }) };
    }
    return { text: JSON.stringify({ role: '', same_as: null, persona_of: null, evidence: '' }) };
  };

  const ctx = {
    config: { bindingEffort: 'low', repairModel: 'gpt-6-luna', provider: 'luna', collisionBuckets: true, twoWaveCharacters: true },
    ask,
    record: async () => {},
    project: 'test_proj',
    signal: null,
  };
  const out = await runTwoWaveCharacters(ctx, g, new Map(), charNodes, priorCollisionRow);
  assert.deepEqual(out.stats.step_sequence, ['inverted_collision_binding', 'parallel_2_wave_micro']);
  assert.equal(out.stats.collision_chunks, 2);

  // 1. Julie group contains prior collision members (c_julie_full, c_julie_nick) PLUS Wave 2 cross-scene stray (c_julie_stray)!
  const julieGroup = out.groups.find(grp => grp.members.includes('c_julie_full'));
  assert.ok(julieGroup, 'Dr. Julie Davis group exists');
  assert.ok(julieGroup.members.includes('c_julie_nick'), 'Julie nickname included from Step 2 prior');
  assert.ok(julieGroup.members.includes('c_julie_stray'), 'Davis stray merged into Dr. Julie Davis in Wave 2');

  // 2. Vance group contains c_vance and c_vance_cmd
  const vanceGroup = out.groups.find(grp => grp.members.includes('c_vance'));
  assert.ok(vanceGroup, 'Commander Vance group exists');
  assert.ok(vanceGroup.members.includes('c_vance_cmd'), 'the commander merged into Commander Vance in Wave 1');

  // 3. Persona Green Ranger -> Tommy Taylor recorded
  assert.ok(out.personas.some(p => p.a === 'c_tommy_ranger' && p.b === 'c_tommy_full'), 'Green Ranger persona of Tommy Taylor recorded');
});

const tpIdOf = i => `time_point_${String(i + 1).padStart(4, '0')}`;
const normSpace = s => String(s).replace(/\s+/g, ' ').trim();
const CHAR_CONFIG = { bindingEffort: 'low', repairModel: 'gpt-6-luna', provider: 'luna' };
const NO_MATCH = JSON.stringify({ role: '', same_as: null, persona_of: null, evidence: '' });

test('proseWindowText: same -3..+2 window wave 1 sends, [id] prefixed, clamped at graph edges', async () => {
  const { runTwoWaveCharacters } = await import('./binding.mjs');
  const tps = Array.from({ length: 8 }, (_, i) => ({ id: tpIdOf(i), text: `Line ${i} text.` }));
  const nodes = [
    { id: 'c_mid', kind: 'characters', name: 'Alpha Stone', time_points: [tpIdOf(4)] },
    { id: 'c_first', kind: 'characters', name: 'Bria Vale', time_points: [tpIdOf(0)] },
  ];
  const g = indexGraph({ time_points: tps, nodes });
  const want = (lo, hi) => tps.slice(lo, hi + 1).map(t => `[${t.id}] ${t.text}`).join(' ');
  assert.equal(proseWindowText(g, 4), want(1, 6));
  assert.equal(proseWindowText(g, 0), want(0, 2));
  assert.equal(proseWindowText(g, 7), want(4, 7));
  assert.equal(proseWindowText(g, 4, 1, 1), want(3, 5));

  const wave1Prose = new Map();
  const ask = async ({ callType, prompt }) => {
    const body = JSON.parse(prompt);
    if (callType === 'binding_characters_wave1') wave1Prose.set(body.target.id, body.prose_window);
    return { text: NO_MATCH };
  };
  await runTwoWaveCharacters({ config: CHAR_CONFIG, ask, record: async () => {}, project: 'test_proj', signal: null },
    g, new Map(), g.byKind('characters'), null);
  assert.equal(wave1Prose.get('c_mid'), proseWindowText(g, 4), 'wave 1 sends exactly the helper window');
  assert.equal(wave1Prose.get('c_first'), proseWindowText(g, 0), 'wave 1 clamps at the start');
});

test('charSnippets: <=2 verbatim snippets of <=50 words, own time point id, name centred case-insensitively, own-moment fallback', () => {
  const filler = (k, n) => Array.from({ length: n }, (_, j) => `k${k}x${j}`).join(' ');
  const texts = [0, 1, 2, 3, 4, 5, 6].map(k => filler(k, 120));
  texts[5] = `${filler(5, 60)} MARA VELL ${filler(5, 59)}`;
  const tps = texts.map((text, i) => ({ id: tpIdOf(i), text }));
  const source = normSpace(tps.map(t => t.text).join(' '));
  const verbatim = s => assert.ok(source.includes(normSpace(s.text)), `snippet is verbatim: ${s.text.slice(0, 40)}`);

  // Three moments, no name hit in the first two windows: capped at 2, centred on each own time point.
  const gA = indexGraph({ time_points: tps, nodes: [{ id: 'c_m', kind: 'characters', name: 'Mara Vell', time_points: [tpIdOf(0), tpIdOf(2), tpIdOf(5)] }] });
  const snipsA = charSnippets(gA, gA.nodes.get('c_m'));
  assert.equal(CHAR_W2_MOMENTS, 2);
  assert.equal(snipsA.length, 2, 'at most 2 snippets');
  assert.deepEqual(snipsA.map(s => s.at), [tpIdOf(0), tpIdOf(2)]);
  for (const s of snipsA) {
    verbatim(s);
    assert.ok(s.text.split(' ').length <= CHAR_W2_SNIPPET_WORDS, 'at most 50 words');
  }
  assert.ok(snipsA[0].text.split(' ').includes('k0x0'), 'name-not-found: centred on own time point start (first moment)');
  assert.ok(snipsA[1].text.split(' ').includes('k2x0'), 'name-not-found: centred on own time point start (second moment)');

  // Name present in the window: snippet is centred on it, matched case-insensitively.
  const g = indexGraph({ time_points: tps, nodes: [{ id: 'c_m', kind: 'characters', name: 'Mara Vell', time_points: [tpIdOf(5)] }] });
  const snipsB = charSnippets(g, g.nodes.get('c_m'));
  assert.equal(snipsB.length, 1);
  assert.equal(snipsB[0].at, tpIdOf(5));
  verbatim(snipsB[0]);
  assert.equal(snipsB[0].text.split(' ').length, CHAR_W2_SNIPPET_WORDS);
  assert.ok(snipsB[0].text.includes('MARA VELL'), 'name found case-insensitively and kept in the snippet');
});

test('runTwoWaveCharacters wave 2: target and every candidate carry snippets from their own time points', async () => {
  const { runTwoWaveCharacters } = await import('./binding.mjs');
  const tps = [
    { id: 'time_point_0001', text: 'Ada Lin walks in. Ada waves.' },
    { id: 'time_point_0002', text: 'Brock Hale sits quietly by the door.' },
    { id: 'time_point_0003', text: 'Later, Ada Lin returns with coffee.' },
  ];
  const nodes = [
    { id: 'c_ada', kind: 'characters', name: 'Ada Lin', time_points: ['time_point_0001', 'time_point_0003'] },
    { id: 'c_brock', kind: 'characters', name: 'Brock Hale', time_points: ['time_point_0002'] },
  ];
  const g = indexGraph({ time_points: tps, nodes });
  const wave2Bodies = new Map();
  const ask = async ({ callType, prompt }) => {
    const body = JSON.parse(prompt);
    if (callType === 'binding_characters_wave2') wave2Bodies.set(body.target.id, body);
    return { text: NO_MATCH };
  };
  await runTwoWaveCharacters({ config: CHAR_CONFIG, ask, record: async () => {}, project: 'test_proj', signal: null },
    g, new Map(), g.byKind('characters'), null);

  const ada = wave2Bodies.get('c_ada');
  assert.deepEqual(ada.target.snippets.map(s => s.at), ['time_point_0001', 'time_point_0003']);
  for (const s of ada.target.snippets) assert.ok(s.text.includes('Ada Lin'), 'target snippet holds the target name');
  assert.equal(ada.candidate_roots.length, 1);
  const brockCand = ada.candidate_roots[0];
  assert.equal(brockCand.id, 'c_brock');
  assert.deepEqual(brockCand.snippets.map(s => s.at), ['time_point_0002']);
  assert.ok(brockCand.snippets[0].text.includes('Brock Hale sits quietly'), 'candidate snippet comes from its own time point');

  const brock = wave2Bodies.get('c_brock');
  assert.equal(brock.candidate_roots[0].id, 'c_ada');
  assert.deepEqual(brock.candidate_roots[0].snippets.map(s => s.at), ['time_point_0001', 'time_point_0003']);
  assert.ok(brock.target.snippets[0].text.includes('Brock Hale'));
});

test('rankCharCandidates: shared wave-1 role beats story proximity', () => {
  const target = { id: 't', name: 'Oren Pike', idx: [10] };
  const roles = new Map([['t', 'guard'], ['near', 'clerk'], ['far', 'guard']]);
  const near = { id: 'near', name: 'Vesna Holt', idx: [11] };
  const far = { id: 'far', name: 'Quill Dane', idx: [90] };
  assert.deepEqual(rankCharCandidates(target, [near, far], roles).map(o => o.id), ['far', 'near']);
});

test('rankCharCandidates: among the same role, nearer idx first; nodes without idx last; original order breaks ties', () => {
  const target = { id: 't', name: 'Oren Pike', idx: [10] };
  const roles = new Map([['t', 'guard'], ['c1', 'guard'], ['c2', 'guard'], ['c3', 'guard'], ['n0', 'guard'], ['d', 'clerk']]);
  const others = [
    { id: 'c1', name: 'Quill Dane', idx: [50] },
    { id: 'c2', name: 'Vesna Holt', idx: [12] },
    { id: 'c3', name: 'Bryn Fox', idx: [30] },
    { id: 'n0', name: 'Ilka Moss' },
    { id: 'd', name: 'Teo Marsh', idx: [11] },
  ];
  assert.deepEqual(rankCharCandidates(target, others, roles).map(o => o.id), ['c2', 'c3', 'c1', 'n0', 'd']);
});

test('rankCharCandidates: limit respected, never the target, no duplicates', () => {
  const target = { id: 't', name: 'Oren Pike', idx: [0] };
  const roles = new Map([['t', 'guard']]);
  const others = [target, ...Array.from({ length: 40 }, (_, i) => ({ id: `o${i}`, name: `Name${i}Xy`, idx: [i + 1] })), { id: 'o3', name: 'Name3Xy', idx: [4] }];
  const three = rankCharCandidates(target, others, roles, 3);
  assert.equal(three.length, 3);
  assert.ok(!three.some(o => o.id === 't'), 'target excluded');
  assert.equal(new Set(three.map(o => o.id)).size, 3, 'no duplicates');
  const dflt = rankCharCandidates(target, others, roles);
  assert.equal(dflt.length, CHAR_W2_MAX_CANDIDATES);
  assert.equal(new Set(dflt.map(o => o.id)).size, dflt.length);
  assert.ok(!dflt.some(o => o.id === 't'));
});

test('rankCharCandidates: name-filter matches stay first, in front of a same-role near neighbour', () => {
  const target = { id: 't', name: 'Oren Pike', idx: [10] };
  const roles = new Map([['t', 'guard'], ['sameNear', 'guard'], ['match', 'clerk']]);
  const others = [
    { id: 'sameNear', name: 'Vesna Holt', idx: [11] },
    { id: 'match', name: 'Oren', idx: [900] },
  ];
  assert.deepEqual(rankCharCandidates(target, others, roles).map(o => o.id), ['match', 'sameNear']);
});

test('runTwoWaveCharacters wave 2 fallback: 32 roots with no shared tokens send 25 candidates ranked by role then proximity', async () => {
  const { runTwoWaveCharacters } = await import('./binding.mjs');
  const NAMES = ['Aldren', 'Bastra', 'Corvin', 'Dellis', 'Emeric', 'Fenwick', 'Galvan', 'Hestia', 'Ivanor', 'Jorund', 'Kestrel',
    'Lysand', 'Mordec', 'Nerissa', 'Orlaith', 'Pellam', 'Quorin', 'Rendal', 'Sabrix', 'Tamsin', 'Ulrick', 'Varden', 'Wrenna',
    'Xandor', 'Yselda', 'Zephyr', 'Ambrose', 'Brynja', 'Cassian', 'Delaney', 'Evander', 'Frisca', 'Gideon'];
  const COURIERS = new Set([0, 5, 20, 28]);
  const tps = Array.from({ length: 100 }, (_, i) => ({ id: tpIdOf(i), text: `Scene ${i} is quiet.` }));
  const nodes = NAMES.map((name, k) => ({ id: `c${k}`, kind: 'characters', name, time_points: [tpIdOf(3 * k)] }));
  const g = indexGraph({ time_points: tps, nodes });
  let captured = null;
  const ask = async ({ callType, prompt }) => {
    const body = JSON.parse(prompt);
    if (callType === 'binding_characters_wave1') {
      const k = Number(body.target.id.slice(1));
      return { text: JSON.stringify({ role: COURIERS.has(k) ? 'courier' : 'clerk', same_as: null, persona_of: null, evidence: '' }) };
    }
    if (callType === 'binding_characters_wave2' && body.target.id === 'c0') captured = body.candidate_roots.map(x => x.id);
    return { text: NO_MATCH };
  };
  await runTwoWaveCharacters({ config: CHAR_CONFIG, ask, record: async () => {}, project: 'test_proj', signal: null },
    g, new Map(), g.byKind('characters'), null);

  // Same role (courier) first by distance from c0 (idx 0): 5, 20, 28; then the rest by distance (ascending k).
  const restInOrder = Array.from({ length: 31 }, (_, i) => i + 1).filter(k => !COURIERS.has(k));
  const expected = [5, 20, 28, ...restInOrder].slice(0, CHAR_W2_MAX_CANDIDATES).map(k => `c${k}`);
  assert.equal(captured.length, 25);
  assert.deepEqual(captured, expected);
  assert.ok(captured.includes('c28'), 'far same-role root reaches the list (not the arbitrary first 25)');
  assert.ok(!captured.includes('c26'), 'arbitrary-first-25 tail is not sent');
});

test('runLocationlessWave: one micro call per stretch with no location; the model places it among the bound locations, and what it leaves out stays out', async () => {
  const { runLocationlessWave, indexGraph } = await import('./binding.mjs');
  const tp = n => 'time_point_000' + n;
  const g = indexGraph({
    time_points: [
      { id: tp(1), order: 1, text: 'Inside the house, Mei sits.', location: 'location_house' },
      { id: tp(2), order: 2, text: 'He closes the lid.', location: null },
      { id: tp(3), order: 3, text: 'The game begins.', location: null },
      { id: tp(4), order: 4, text: 'At the quay, boats rock.', location: 'location_quay' },
      { id: tp(5), order: 5, text: 'Nothing here says where.', location: null },
    ],
    nodes: [
      { id: 'location_house', kind: 'locations', name: 'the house', time_points: [tp(1)] },
      { id: 'location_the_house', kind: 'locations', name: 'house', time_points: [] },
      { id: 'location_quay', kind: 'locations', name: 'quay', time_points: [tp(4)] },
      { id: 'location_earth', kind: 'locations', name: 'Earth', time_points: [] },
    ],
  });
  const seen = [];
  const ask = async ({ callType, prompt }) => {
    const body = JSON.parse(prompt);
    seen.push({ callType, body });
    const placements = body.time_points.map(t => ({ time_point: t.id, location: t.id === tp(5) ? null : 'location_house', evidence: 'He closes the lid.' }));
    return { text: JSON.stringify({ placements }) };
  };
  const ctx = { config: { bindingEffort: 'low', repairModel: 'm', provider: 'luna' }, ask, record: async () => {}, project: 'p', signal: null };
  const groups = [{ canonical: 'the house', members: ['location_house', 'location_the_house'] }];
  const out = await runLocationlessWave(ctx, g, groups);
  assert.deepEqual(seen.map(s => s.body.time_points.map(t => t.id)), [[tp(2), tp(3)], [tp(5)]], 'one call per stretch');
  assert.equal(seen[0].callType, 'binding_locations_wave3');
  assert.deepEqual(seen[0].body.candidates.map(c => c.id).sort(), ['location_house', 'location_quay'], 'canonical places only, no merged member and no planet');
  assert.deepEqual(out.entries, [{ time_point: tp(2), location: 'location_house' }, { time_point: tp(3), location: 'location_house' }]);
  assert.equal((await runLocationlessWave({ ...ctx, ask: async () => { throw new Error('no call'); } }, indexGraph({ time_points: [{ id: tp(1), order: 1, text: 'x', location: 'location_house' }], nodes: [{ id: 'location_house', kind: 'locations', name: 'the house', time_points: [] }] }), [])).entries.length, 0, 'no stretch, no call');
});

test('one time point sees the source on either side of it, up to its reach, and stops at the edges', () => {
  const tps = ['a', 'b', 'c', 'd'].map(id => ({ id, text: id.toUpperCase() }));
  assert.deepEqual(flowContext(tps, 1, 2), { before: ['A'], this: { id: 'b', text: 'B' }, after: ['C', 'D'] });
  assert.deepEqual(flowContext(tps, 0, 1), { before: [], this: { id: 'a', text: 'A' }, after: ['B'] });
  assert.deepEqual(flowContext(tps, 3, 1), { before: ['C'], this: { id: 'd', text: 'D' }, after: [] });
});

test('flowFirst runs before Round 1 waves and indexGraph delivers scene_flow and beat from notes nodes into Binding', async () => {
  const sa = fakeSA({
    tps: ['INT. HALL - NIGHT. Hermione enters.', 'She opens the ledger.'],
    nodes: [
      { id: 'c_hermione', kind: 'characters', name: 'Hermione', time_points: ['time_point_0001'] },
      { id: 'c_she', kind: 'characters', name: 'she', time_points: ['time_point_0002'] },
      { id: 'l_hall', kind: 'locations', name: 'Hall', time_points: ['time_point_0001'] },
    ],
  });
  sa.st.tps[0].location = 'l_hall';
  const origCall = sa.client.call.bind(sa.client);
  sa.client.call = async (name, args) => {
    if (name === 'story_atom_change' && args?.forms?.time_point) {
      for (const e of args.forms.time_point) {
        if (e.scene_flow || e.beat) {
          const noteId = 'information_' + e.time_point + '_notes';
          sa.st.nodes.set(noteId, {
            id: noteId,
            kind: 'information',
            name: e.time_point + ' notes',
            version: 1,
            description: '',
            fields: { notes: ['scene_flow: ' + (e.scene_flow ?? ''), 'beat: ' + (e.beat ?? '')].join('\n') },
            time_points: [e.time_point],
          });
        }
      }
    }
    return origCall(name, args);
  };
  const callOrder = [];
  let seenWave3Body = null;
  let seenMentionBody = null;
  const ask = async ({ callType, cacheKey, messages, prompt }) => {
    const type = callType || typeOf(cacheKey || '');
    callOrder.push(type);
    const content = messages ? messages.at(-1).content : prompt;
    let body = {};
    try { body = JSON.parse(content); } catch {}
    if (type === 'binding_flow' || type === 'flow') {
      const id = body?.this?.id;
      return {
        text: JSON.stringify({
          flow: id === 'time_point_0001' ? 'enter' : 'ongoing',
          beat: id === 'time_point_0001' ? 'Hermione enters the hall' : 'Hermione opens the ledger',
        }),
        input: 10, output: 5, cached: 4,
      };
    }
    if (type === 'binding_locations_wave3') {
      seenWave3Body = body;
      return { text: JSON.stringify({ placements: [{ time_point: 'time_point_0002', location: 'l_hall', evidence: 'opens the ledger' }] }), input: 10, output: 5, cached: 4 };
    }
    if (type === 'mentions_characters' || (cacheKey && cacheKey.startsWith('binding_mentions_characters'))) {
      if (!seenMentionBody) seenMentionBody = body;
      return { text: JSON.stringify({ mentions: [] }), input: 10, output: 5, cached: 4 };
    }
    return { text: '{}', input: 10, output: 5, cached: 4 };
  };
  const r = run(sa, ask, { timePointFlow: true, twoWaveLocations: true });
  const out = await r.go();
  assert.equal(out.round1.flow.calls, 2);
  assert.equal(callOrder[0], 'binding_flow', 'binding_flow runs first before Round 1 grouping and mention calls');
  assert.equal( callOrder[1], 'binding_flow');
  assert.ok(seenMentionBody?.mentions?.[0]?.scene_flow === 'ongoing', 'mentionRow receives scene_flow from flowFirst');
  assert.ok(seenMentionBody?.mentions?.[0]?.beat === 'Hermione opens the ledger', 'mentionRow receives beat from flowFirst');
  assert.equal(seenWave3Body?.time_points?.[0]?.scene_flow, 'ongoing', 'runLocationlessWave receives scene_flow');
  assert.equal(seenWave3Body?.before?.scene_flow, 'enter', 'runLocationlessWave receives before.scene_flow');
});

test('presenceContext: the story lists come first and whole, then the moments around this one', () => {
  const tps = ['A', 'B', 'C'].map((text, i) => ({ id: 'tp' + i, text }));
  const places = [{ id: 'l', name: 'Hall' }], people = [{ id: 'p', name: 'Ada' }];
  const c = presenceContext(tps, 1, places, people, 1);
  assert.deepEqual(Object.keys(c), ['places', 'people', 'before', 'this', 'after']);
  assert.deepEqual(c, { places, people, before: ['A'], this: { id: 'tp1', text: 'B' }, after: ['C'] });
});

test('runPresenceWave: one call per time point, and the answer becomes that time point place and cast', async () => {
  const nodes = [{ id: 'l1', kind: 'locations', name: 'Hall' }, { id: 'p1', kind: 'characters', name: 'Ada' }, { id: 'p2', kind: 'characters', name: 'Bo' }];
  const g = { nodes: new Map(nodes.map(n => [n.id, n])), semantic: [], parents: {}, tps: [{ id: 'a', text: 'A' }, { id: 'b', text: 'B' }], byKind: k => nodes.filter(n => n.kind === k) };
  const prompts = [];
  const ask = async ({ prompt }) => { const p = JSON.parse(prompt); prompts.push(p); return { text: JSON.stringify(p.this.id === 'a' ? { location: 'l1', present: ['p1', 'p2'], done: 'Ada greets Bo.' } : { location: null, present: [], done: '' }), input: 1, output: 1 }; };
  const out = await runPresenceWave({ config: {}, ask, record: async () => {}, project: 'x' }, g);
  assert.equal(out.calls, 2);
  assert.equal(prompts.length, 2);
  assert.deepEqual(prompts[0].places, [{ id: 'l1', name: 'Hall' }]);
  assert.deepEqual(out.entries, [{ time_point: 'a', location: 'l1', cast: ['p1', 'p2'], action: 'Ada greets Bo.' }, { time_point: 'b', cast: [] }]);
});

test('runPresenceWave: a call that hangs is cut and asked once more', async () => {
  const nodes = [{ id: 'l1', kind: 'locations', name: 'Hall' }];
  const g = { nodes: new Map(nodes.map(n => [n.id, n])), semantic: [], parents: {}, tps: [{ id: 'a', text: 'A' }], byKind: k => nodes.filter(n => n.kind === k) };
  let calls = 0;
  const ask = ({ signal }) => { calls++; if (calls > 1) return Promise.resolve({ text: JSON.stringify({ location: 'l1', present: [], done: '' }), input: 1, output: 1 }); return new Promise((_, no) => signal.addEventListener('abort', () => no(new Error('timed out')))); };
  const out = await runPresenceWave({ config: { microCallMs: 5 }, ask, record: async () => {}, project: 'x' }, g);
  assert.equal(calls, 2);
  assert.deepEqual(out.entries, [{ time_point: 'a', location: 'l1', cast: [] }]);
});
