import test from 'node:test';
import assert from 'node:assert/strict';
import { writeOwners } from './time-graph-owners.mjs';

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
  return writeOwners({ client, project: 'p', owners, record: async r => rec.push(r), report: r => rep.push(r) }).then(out => ({ out, rec, rep }));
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
  assert.equal(rec[0].kind, 'time_graph_owners'); assert.equal(rep[0].type, 'time_graph_owners');
});

test('wardrobe version moves after the level write and is re-read', async () => {
  const g = mkGraph();
  const c = fake(g);
  await run(c, [{ time_point: 'time_point_0001', of: 'Red coat', rel: 'worn_by', who: 'Ann' }]);
  assert.equal(c.calls.filter(x => x[0] === 'story_atom_change').length, 1);
  assert.equal(c.log.filter(x => x === 'story_atom_graph').length, 2);
  assert.equal(g.nodes.find(n => n.id === 'wardrobe_c').version, 5);
});

test('unresolved: unknown owner, missing item, bad rel, ambiguous action; no change call when nothing resolves', async () => {
  const c = fake();
  const { out } = await run(c, [
    { time_point: 'time_point_0001', of: 'Hello there.', rel: 'spoken_by', who: 'Nobody' },
    { time_point: 'time_point_0001', of: 'no such line', rel: 'spoken_by', who: 'Ann' },
    { time_point: 'time_point_0001', of: 'x', rel: 'bogus', who: 'Ann' },
    { time_point: 'time_point_0001', of: 'runs', rel: 'done_by', who: 'Ann' },
    null, 'garbage',
  ]);
  assert.equal(out.resolved, 0); assert.equal(out.unresolved, 6);
  assert.deepEqual(c.log, ['story_atom_graph']);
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
  assert.deepEqual(rec[0].errors, ['boom']);
});

test('empty owners: nothing called', async () => {
  const c = fake();
  const { out } = await run(c, []);
  assert.equal(out.given, 0); assert.equal(c.calls.length, 0);
});
