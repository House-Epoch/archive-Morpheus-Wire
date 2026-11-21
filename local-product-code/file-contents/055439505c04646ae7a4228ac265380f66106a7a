// FOLD: a person's interior, narrator role and perspectives are fields of the character node, not nodes of their own.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { writeHybridGraph } from '../../service/sa/hybrid/writer.mjs';

const julie = { id: 'P01', name: 'Evan Mercer', roster: true, members: ['P01'], names: ['Evan Mercer'], tps: '0001-0004', tp_count: 4, kind: 'person', aka: [], persona_of: null };
const node = (kind, id, fields, tps) => ({ kind, id, fields, time_points: tps, tp_count: 1, involves: [] });
const base = [node('characters', 'P01', { name: 'Evan Mercer', person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, '0001-0004')];
const items = [
  node('character_interior', 'ci.1', { who: 'P01', backstory: 'P01 lost his father.', hides: 'the debt', believes: 'work is safety', fears: 'idle hands', spans: '0001-0004', quote: 'the debt' }, '0001-0004'),
  node('narrator', 'n.1', { who: 'P01', mode: 'first person, past', spans: '0001-0002' }, '0001-0002'),
  node('narrator', 'n.2', { who: 'none', mode: 'no narrator', spans: '0003-0004' }, '0003-0004'),
  node('perspective', 'p.1', { whose: 'P01', how: 'close, sensory', spans: '0001-0002' }, '0001-0002'),
  node('perspective', 'p.2', { whose: 'Evan Mercer', how: 'distant, guarded', spans: '0003-0004' }, '0003-0004'),
  node('perspective', 'p.3', { whose: 'the security camera', how: 'high angle, silent', spans: '0004' }, '0004'),
];
const graph = nodes => ({ time_points: 8, people: [julie], places: [], tg: [], metrics: {}, kinds: {}, wardrobe_states: [], nodes });

async function setup() {
  const f = await projectWithTimePoints(8);
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: Array.from({ length: 8 }, (_, i) => ({ n: i + 1, id: String(i + 1).padStart(4, '0'), tp_id: `time_point_${String(i + 1).padStart(4, '0')}`, text: 'x', start: 0, end: 1 })) };
  return { ...f, input };
}
const rows = s => s.store.list('sa_nodes', { project_id: s.project_id });

test('fold: interior, narrator and perspectives live on the character; non-characters keep their nodes', async () => {
  const s = await setup();
  await writeHybridGraph(s.store, s.project_id, graph([...base, ...items]), { input: s.input });
  const all = await rows(s);
  assert.deepEqual(all.filter(n => n.name.startsWith('Evan Mercer')).map(n => n.name), ['Evan Mercer'], 'one node named after the person');
  assert.equal(all.filter(n => n.kind === 'character_interior').length, 0);
  const narr = all.filter(n => n.kind === 'narrator'), pers = all.filter(n => n.kind === 'perspective');
  assert.deepEqual(narr.map(n => n.fields.who), ['none'], 'the non-character narrator keeps its node');
  assert.deepEqual(pers.map(n => n.fields.whose), ['the security camera'], 'the non-character perspective keeps its node');
  const c = all.find(n => n.kind === 'characters');
  assert.equal(c.description, null);
  assert.deepEqual(c.time_points, ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004']);
  assert.equal(c.fields.interior.length, 1);
  assert.deepEqual(c.fields.interior[0], { backstory: 'Evan Mercer lost his father.', hides: 'the debt', believes: 'work is safety', fears: 'idle hands',
    time_points: ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004'], provenance: 'evidence', evidence: 'the debt' });
  assert.deepEqual(c.fields.narrator, [{ mode: 'first person, past', time_points: ['time_point_0001', 'time_point_0002'], provenance: 'inferred' }]);
  assert.deepEqual(c.fields.perspective.map(p => [p.how, p.time_points.length]), [['close, sensory', 2], ['distant, guarded', 2]]);
  // read paths: the node tool returns the sections, the cards view still renders
  const call = (name, a) => callTool({ store: s.store }, s.user.id, name, { project_id: s.project_id, ...a });
  const full = await call('story_atom_node', { node: c.id });
  assert.match(JSON.stringify(full), /idle hands/);
  assert.match(JSON.stringify(full), /close, sensory/);
  const cards = await call('story_atom_graph', { mode: 'cards' });
  assert.ok(!cards.error, JSON.stringify(cards).slice(0, 200));
});

test('fold: a rewrite after an unfolded write removes the old rows', async () => {
  const s = await setup();
  // an earlier build whose person was not resolvable wrote separate nodes (same keys, no character to fold into)
  const prior = graph([...items.filter(i => i.kind !== 'characters'), node('characters', 'P09', { name: 'Other', person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, '0001')]);
  await writeHybridGraph(s.store, s.project_id, prior, { input: s.input });
  const before = (await rows(s)).filter(n => ['character_interior', 'narrator', 'perspective'].includes(n.kind));
  assert.equal(before.length, items.length);
  const r = await writeHybridGraph(s.store, s.project_id, graph([...base, ...items]), { input: s.input });
  assert.ok(r.removed >= 4, JSON.stringify(r));
  const after = (await rows(s)).filter(n => ['character_interior', 'narrator', 'perspective'].includes(n.kind));
  assert.deepEqual(after.map(n => n.kind).sort(), ['narrator', 'perspective']);
  const again = await writeHybridGraph(s.store, s.project_id, graph([...base, ...items]), { input: s.input });
  assert.equal(again.created, 0); assert.equal(again.removed, 0);
});
