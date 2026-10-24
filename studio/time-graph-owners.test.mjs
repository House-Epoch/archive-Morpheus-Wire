import test from 'node:test';
import assert from 'node:assert/strict';
import { writeOwners, writePresence } from './time-graph-owners.mjs';

const mkGraph = () => ({
  nodes: [
    { id: 'character_ann', kind: 'characters', name: 'Ann', version: 1, time_points: ['time_point_0001', 'time_point_0002'] },
    { id: 'character_bob', kind: 'characters', name: 'Bob', version: 1, time_points: ['time_point_0001'] },
    { id: 'dialogue_a', kind: 'dialogue', name: 'Hello there.', version: 3, time_points: ['time_point_0001'] },
    { id: 'dialogue_b', kind: 'dialogue', name: 'Goodbye, my friend.', version: 2, time_points: ['time_point_0001'] },
    { id: 'action_x', kind: 'action', name: 'She runs.', version: 1, time_points: ['time_point_0002'] },
    { id: 'props_k', kind: 'props', name: 'Key', version: 1, time_points: ['time_point_0001'] },
    { id: 'wardrobe_c', kind: 'wardrobe', name: 'Red coat', version: 4, fields: { worn_by: ['character_bob'] }, time_points: ['time_point_0001'] },
  ],
});

function fake(graph = mkGraph(), opts = {}) {
  const calls = [], log = [];
  return {
    calls, log,
    async call(name, args) {
      calls.push([name, args]); log.push(name);
      if (name === 'story_atom_graph') return { structuredContent: JSON.parse(JSON.stringify(graph)) };
      if (opts.fail) throw new Error('boom');
      for (const [k, list] of Object.entries(args.forms)) {
        if (k === 'wardrobe') for (const e of list) { const n = graph.nodes.find(x => x.id === e.node); n.fields = { ...n.fields, worn_by: e.worn_by }; n.version++; }
      }
      return { structuredContent: { written: Object.values(args.forms).flat().length } };
    },
  };
}
const run = (client, owners) => {
  const rec = [], rep = [];
  return writeOwners({ client, project: 'p', owners, defs: null, record: async r => rec.push(r), report: r => rep.push(r) }).then(out => ({ out, rec, rep }));
};

test('resolves, writes level first, re-reads, then semantic with current versions', async () => {
  const c = fake();
  const { out, rec, rep } = await run(c, [
    { time_point: 'time_point_0001', of: 'Hello there.', rel: 'spoken_by', who: 'ann' },
    { time_point: 'time_point_0001', of: 'goodbye', rel: 'spoken_by', who: 'Bob' },
    { time_point: 'time_point_0002', of: 'whatever', rel: 'done_by', who: 'Ann' },
    { time_point: 'time_point_0001', of: 'Key', rel: 'held_by', who: 'Bob' },
    { time_point: 'time_point_0001', of: 'Red coat', rel: 'worn_by', who: 'Ann' },
  ]);
  assert.deepEqual(c.log, ['story_atom_graph', 'story_atom_change', 'story_atom_graph', 'story_atom_change']);
  assert.deepEqual(c.calls[1][1].forms.wardrobe, [{ node: 'wardrobe_c', expected_version: 4, worn_by: ['character_bob', 'character_ann'] }]);
  const sem = c.calls[3][1].forms.semantic_relation;
  assert.equal(sem.length, 4);
  assert.deepEqual(sem[0], { node: 'dialogue_a', expected_version: 3, operation: 'add', relation: 'spoken_by', target: 'character_ann', time_points: ['time_point_0001'] });
  assert.equal(sem.find(e => e.node === 'action_x').target, 'character_ann');
  assert.equal(sem.find(e => e.node === 'dialogue_b').target, 'character_bob');
  assert.equal(out.given, 5); assert.equal(out.resolved, 5); assert.equal(out.unresolved, 0); assert.equal(out.written, 5);
  assert.equal(out.by_relation.spoken_by.written, 2);
  assert.ok(rec.some(r => r.kind === 'time_graph_owners')); assert.equal(rep[0].type, 'time_graph_owners');
});

test('wardrobe version moves after the level write and is re-read', async () => {
  const g = mkGraph();
  const c = fake(g);
  await run(c, [{ time_point: 'time_point_0001', of: 'Red coat', rel: 'worn_by', who: 'Ann' }]);
  assert.equal(c.calls.filter(x => x[0] === 'story_atom_change').length, 1);
  assert.equal(c.log.filter(x => x === 'story_atom_graph').length, 2);
  assert.equal(g.nodes.find(n => n.id === 'wardrobe_c').version, 5);
});

test('unresolved owner links are not dropped: text on the node they belong to ("<relation>: <text>"), no semantic call when nothing resolves', async () => {
  const c = fake();
  const { out, rec } = await run(c, [
    { time_point: 'time_point_0001', of: 'Hello there.', rel: 'spoken_by', who: 'Nobody' },
    { time_point: 'time_point_0001', of: 'no such line', rel: 'spoken_by', who: 'Ann' },
    { time_point: 'time_point_0001', of: 'x', rel: 'bogus', who: 'Ann' },
    { time_point: 'time_point_0001', of: 'runs', rel: 'done_by', who: 'Ann' },
    null, 'garbage',
  ]);
  assert.equal(out.resolved, 0);
  assert.equal(out.unresolved, 2, 'only the two entries that are not even objects have no node to carry text');
  assert.equal(out.notes_written, 4);
  assert.equal(out.by_relation.spoken_by.noted, 2);
  assert.ok(!c.calls.some(x => x[0] === 'story_atom_change' && x[1].forms.semantic_relation));
  const notes = Object.assign({}, ...c.calls.filter(x => x[0] === 'story_atom_change').flatMap(x => Object.values(x[1].forms).flat().map(e => ({ [e.node]: e.notes }))));
  assert.equal(notes.dialogue_a, 'spoken_by: Nobody');
  assert.deepEqual(notes.character_ann.split('\n'), ['spoken_by (inverse): no such line', 'bogus (inverse): x', 'done_by (inverse): runs']);
  assert.ok(notes.character_ann && rec.some(r => r.kind === 'time_graph_owners' && r.notes_written === 4));
});

test('dedupes identical (node, relation, target)', async () => {
  const c = fake();
  await run(c, [
    { time_point: 'time_point_0001', of: 'Hello there.', rel: 'spoken_by', who: 'Ann' },
    { time_point: 'time_point_0001', of: 'hello there', rel: 'spoken_by', who: 'ANN' },
  ]);
  assert.equal(c.calls[1][1].forms.semantic_relation.length, 1);
});

test('chunks at 150 without splitting a source node', async () => {
  const nodes = [
    { id: 'character_ann', kind: 'characters', name: 'Ann', version: 1, time_points: ['time_point_0001'] },
    { id: 'character_bob', kind: 'characters', name: 'Bob', version: 1, time_points: ['time_point_0001'] },
  ];
  const owners = [];
  for (let i = 0; i < 149; i++) {
    nodes.push({ id: 'dialogue_' + i, kind: 'dialogue', name: 'line number ' + i, version: 1, time_points: ['time_point_0001'] });
    owners.push({ time_point: 'time_point_0001', of: 'line number ' + i, rel: 'spoken_by', who: 'Ann' });
  }
  nodes.push({ id: 'action_big', kind: 'action', name: 'big', version: 1, time_points: ['time_point_0001'] });
  owners.push({ time_point: 'time_point_0001', of: 'big', rel: 'done_by', who: 'Ann' }, { time_point: 'time_point_0001', of: 'big', rel: 'done_by', who: 'Bob' });
  const c = fake({ nodes });
  const { out } = await run(c, owners);
  const changes = c.calls.filter(x => x[0] === 'story_atom_change').map(x => x[1].forms.semantic_relation);
  assert.equal(changes.length, 2); // 149 + the node's 2 entries would be 151: the node moves whole to the next call
  assert.ok(changes.every(l => l.length <= 150));
  assert.equal(changes.flat().length, 151);
  const bigCalls = changes.filter(l => l.some(e => e.node === 'action_big'));
  assert.equal(bigCalls.length, 1);
  assert.equal(bigCalls[0].filter(e => e.node === 'action_big').length, 2);
  assert.equal(out.written, 151);
});

test('a failed write is recorded, not thrown', async () => {
  const c = fake(mkGraph(), { fail: true });
  const { out, rec } = await run(c, [{ time_point: 'time_point_0001', of: 'Hello there.', rel: 'spoken_by', who: 'Ann' }]);
  assert.equal(out.written, 0); assert.equal(out.rejected, 1);
  assert.deepEqual(rec.find(r => r.kind === 'time_graph_owners').errors, ['boom']);
});

test('empty owners: nothing called', async () => {
  const c = fake();
  const { out } = await run(c, []);
  assert.equal(out.given, 0); assert.equal(c.calls.length, 0);
});

test('presence: union of current and seen time points, one change call, names matched by kind + normName', async () => {
  const g = mkGraph();
  const calls = [];
  const client = {
    async call(name, args) {
      calls.push([name, args]);
      if (name === 'story_atom_graph') return { structuredContent: JSON.parse(JSON.stringify(g)) };
      return { structuredContent: { written: Object.values(args.forms).flat().length } };
    },
  };
  const rec = [], rep = [];
  const out = await writePresence({
    client, project: 'p', defs: null, record: async r => rec.push(r), report: r => rep.push(r),
    presence: [
      { time_point: 'time_point_0003', kind: 'characters', name: 'ANN' },
      { time_point: 'time_point_0002', kind: 'characters', name: 'Ann' },
      { time_point: 'time_point_0003', kind: 'characters', name: ' ann ' },
      { time_point: 'time_point_0004', kind: 'props', name: 'key' },
      { time_point: 'time_point_0004', kind: 'characters', name: 'Nobody' },
      { time_point: 'time_point_0004', kind: 'locations', name: 'Ann' },
    ],
  });
  const changes = calls.filter(c => c[0] === 'story_atom_change');
  assert.equal(changes.length, 1);
  assert.deepEqual(changes[0][1].forms.characters, [{ node: 'character_ann', expected_version: 1, time_points: ['time_point_0001', 'time_point_0002', 'time_point_0003'] }]);
  assert.deepEqual(changes[0][1].forms.props, [{ node: 'props_k', expected_version: 1, time_points: ['time_point_0001', 'time_point_0004'] }]);
  assert.equal(out.nodes_extended, 2); assert.equal(out.time_points_added, 2); assert.equal(out.unresolved, 2); assert.equal(out.written, 2);
  const prow = rec.find(r => r.kind === 'time_graph_presence');
  assert.ok(prow); assert.equal(rep[0].type, 'time_graph_presence'); assert.equal(typeof prow.ms, 'number');
  assert.equal(rec.find(r => r.kind === 'prevalidate').unavailable, true, 'no defs: sent as before, prevalidate recorded as unavailable');
});

test('presence: nothing to add means no write; more than 150 entries are chunked; a failed write is recorded not thrown', async () => {
  const nodes = Array.from({ length: 160 }, (_, i) => ({ id: 'character_' + i, kind: 'characters', name: 'C' + i, version: 1, time_points: ['time_point_0001'] }));
  const calls = [];
  const mk = fail => ({ async call(name, args) { calls.push(name); if (name === 'story_atom_graph') return { structuredContent: { nodes } }; if (fail) throw new Error('boom'); return { structuredContent: { written: Object.values(args.forms).flat().length } }; } });
  const quiet = await writePresence({ client: mk(false), project: 'p', defs: null, presence: [{ time_point: 'time_point_0001', kind: 'characters', name: 'C1' }] });
  assert.equal(quiet.nodes_extended, 0); assert.equal(calls.filter(c => c === 'story_atom_change').length, 0);
  calls.length = 0;
  const big = await writePresence({ client: mk(false), project: 'p', defs: null, presence: nodes.map(n => ({ time_point: 'time_point_0002', kind: 'characters', name: n.name })) });
  assert.equal(big.nodes_extended, 160); assert.equal(calls.filter(c => c === 'story_atom_change').length, 2);
  const bad = await writePresence({ client: mk(true), project: 'p', defs: null, presence: [{ time_point: 'time_point_0002', kind: 'characters', name: 'C1' }] });
  assert.equal(bad.written, 0); assert.equal(bad.rejected, 1);
});

// Prevalidate (stub definitions: dialogue -> characters spoken_by is the only relation; a target other than Bob is flagged, never held back).
const stubDefs = {
  kinds: {}, timePointFields: {}, rules: { spoken_by: { from: ['dialogue'], to: ['characters'] } },
  semanticProblems: (node, e) => (e.target === 'character_bob' ? [] : ['target is not allowed']),
};
test('prevalidate sends everything: a flagged entry is still sent, one prevalidate row is recorded with the advisory', async () => {
  const c = fake();
  const rec = [];
  const out = await writeOwners({ client: c, project: 'p', defs: stubDefs, record: async r => rec.push(r), owners: [
    { time_point: 'time_point_0001', of: 'Hello there.', rel: 'spoken_by', who: 'Ann' },
    { time_point: 'time_point_0001', of: 'goodbye', rel: 'spoken_by', who: 'Bob' },
  ] });
  const sem = c.calls.find(x => x[0] === 'story_atom_change')[1].forms.semantic_relation;
  assert.deepEqual(sem.map(e => e.target), ['character_ann', 'character_bob']);
  const row = rec.find(r => r.kind === 'prevalidate');
  assert.equal(row.stage, 'time_graph_owners'); assert.equal(row.project, 'p');
  assert.equal(row.sent, 2); assert.equal(row.kept, 2); assert.equal(row.skipped, 0);
  assert.deepEqual(row.reasons, {});
  assert.equal(row.advisory_count, 1); assert.equal(row.advisory_sample[0].reasons[0], 'target is not allowed');
  assert.equal(out.written, 2); assert.equal(out.rejected, 0);
});

test('prevalidate: when every entry is flagged everything is still sent', async () => {
  const c = fake();
  const rec = [];
  await writeOwners({ client: c, project: 'p', defs: stubDefs, record: async r => rec.push(r), owners: [{ time_point: 'time_point_0001', of: 'Hello there.', rel: 'spoken_by', who: 'Ann' }] });
  assert.equal(c.calls.filter(x => x[0] === 'story_atom_change').length, 1);
  assert.equal(rec.find(r => r.kind === 'prevalidate').kept, 1);
});

const withTps = () => { const g = mkGraph(); g.time_points = [{ id: 'time_point_0001', order: 1, text: 'a' }, { id: 'time_point_0002', order: 2, text: 'b' }]; return g; };

test('directive 72: presence with no name, or a name no node holds, is text on the time point it names (never only counted)', async () => {
  const client = fake(withTps());
  const out = await writePresence({ client, project: 'p', defs: null, presence: [
    { kind: 'characters', name: '', time_point: 'time_point_0001' },
    { kind: 'props', name: 'Lantern', time_point: 'time_point_0002' },
    { kind: 'props', name: 'Ghost', time_point: 'time_point_0001' },
  ] });
  const notes = Object.fromEntries(client.calls.filter(c => c[0] === 'story_atom_change').flatMap(c => c[1].forms.time_point ?? []).map(e => [e.time_point, e.notes]));
  assert.equal(notes.time_point_0001, 'presence (unplaced): characters\npresence (no node yet): props Ghost');
  assert.equal(notes.time_point_0002, 'presence (no node yet): props Lantern');
  assert.equal(out.unresolved, 0);
});

test('directive 72: an owner link with no node to carry it is text on the time point it names, not only counted', async () => {
  const client = fake(withTps());
  const { out } = await run(client, [
    { time_point: 'time_point_0002', rel: 'spoken_by', who: 'Nobody', of: 'Nothing here' },
    { time_point: 'time_point_0001', rel: 'loves', who: '', of: 'Ann' },
  ]);
  const notes = Object.fromEntries(client.calls.filter(c => c[0] === 'story_atom_change').flatMap(c => c[1].forms.time_point ?? []).map(e => [e.time_point, e.notes]));
  assert.equal(notes.time_point_0002, 'spoken_by (unplaced): Nobody / Nothing here');
  assert.equal(notes.time_point_0001, 'loves (unplaced):  / Ann');
  assert.equal(out.unresolved, 0);
});
