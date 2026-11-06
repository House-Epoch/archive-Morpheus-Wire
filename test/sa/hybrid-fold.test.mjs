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

// the person is the roster id the item carries (who_id / whose_id), so a shortened or reworded name still folds
const teen = { id: 'P39', name: 'Teenager at bus stop', roster: true, members: ['P39', 'P41'], names: ['Teenager at bus stop'], tps: '0005-0006', tp_count: 2, kind: 'person', aka: [], persona_of: null };
const teenNode = node('characters', 'P39', { name: 'Teenager at bus stop', person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, '0005-0006');
const byId = [
  node('character_interior', 'ci.1', { name: 'Teenager at bus stop', who: 'Teenager', who_id: 'P39', backstory: 'At a bus stop.', hides: 'Nothing shown.', believes: 'No belief is shown.', fears: 'the knife', spans: '0005', involves: ['P39'] }, '0005'),
  node('character_interior', 'ci.2', { name: 'Evan', who: 'Evan', who_id: 'P01', backstory: 'Runs the bar.', hides: 'doubt', believes: 'care matters', fears: 'being left', spans: '0001-0004', involves: ['P01', 'P39'] }, '0001-0004'),
  node('narrator', 'n.1', { who: 'Evan', who_id: 'P01', mode: 'voice-over', spans: '0001' }, '0001'),
  node('perspective', 'p.1', { whose: 'the teenager', whose_id: 'P41', how: 'from the kerb', spans: '0006' }, '0006'),
  node('perspective', 'p.2', { whose: 'Evan Mercer', whose_id: null, how: 'the audience at large', spans: '0002' }, '0002'),
  node('narrator', 'n.2', { who: 'none', who_id: null, mode: 'no narrator', spans: '0003-0004' }, '0003-0004'),
];
const graphOf = (ppl, nodes) => ({ time_points: 8, people: ppl, places: [], tg: [], metrics: {}, kinds: {}, wardrobe_states: [], nodes });

test('fold: the roster id folds a shortened name onto its one character; no second node for the person', async () => {
  const s = await setup();
  await writeHybridGraph(s.store, s.project_id, graphOf([julie, teen], [...base, teenNode, ...byId]), { input: s.input });
  const all = await rows(s);
  assert.equal(all.filter(n => n.kind === 'character_interior').length, 0, 'every interior folded');
  assert.deepEqual(all.filter(n => /teenager/i.test(n.name)).map(n => [n.kind, n.name]), [['characters', 'Teenager at bus stop']], 'one node for the teenager');
  const t = all.find(n => n.kind === 'characters' && n.fields.hybrid_id === 'P39');
  assert.deepEqual(t.fields.interior.map(i => i.fears), ['the knife']);
  assert.deepEqual(t.fields.perspective.map(p => p.how), ['from the kerb'], 'a merged roster handle (P41) resolves to its person');
  const e = all.find(n => n.kind === 'characters' && n.fields.hybrid_id === 'P01');
  assert.deepEqual(e.fields.interior.map(i => i.hides), ['doubt'], 'who_id decides the person, not the order of involves');
  assert.deepEqual(e.fields.narrator.map(i => i.mode), ['voice-over']);
  assert.deepEqual(e.fields.perspective, undefined, 'a null whose_id is not matched by name');
  assert.deepEqual(all.filter(n => n.kind === 'perspective').map(n => n.fields.how), ['the audience at large']);
  assert.deepEqual(all.filter(n => n.kind === 'narrator').map(n => n.fields.mode), ['no narrator']);
});

test('fold: an id that names no roster person keeps the item as its own node, with the id as written', async () => {
  const s = await setup();
  const stray = node('character_interior', 'ci.9', { name: 'Stranger', who: 'Evan Mercer', who_id: 'P77', backstory: 'Unknown.', hides: '', believes: '', fears: '', spans: '0002' }, '0002');
  await writeHybridGraph(s.store, s.project_id, graphOf([julie], [...base, stray]), { input: s.input });
  const all = await rows(s);
  const left = all.filter(n => n.kind === 'character_interior');
  assert.equal(left.length, 1);
  assert.equal(left[0].fields.who_id, 'P77');
  assert.equal(all.find(n => n.kind === 'characters').fields.interior, undefined);
});

test('fold: a slug roster id (a person added mid-story, person.L01.regular) folds like a P handle', async () => {
  const s = await setup();
  const reg = { id: 'person.L01.regular', name: 'Regular at the end', roster: false, members: ['person.L01.regular'], names: ['Regular at the end'], tps: '0002-0003', tp_count: 2, kind: 'person', aka: [], persona_of: null };
  const regNode = node('characters', 'person.L01.regular', { name: 'Regular at the end', person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, '0002-0003');
  const ci = node('character_interior', 'ci.1', { name: 'Regular at the end', who: 'Regular at the end', who_id: 'person.L01.regular', backstory: 'A bar regular.', hides: 'Nothing shown.', believes: 'The bar is home.', fears: 'closing time', spans: '0002', involves: ['person.L01.regular', 'P01'] }, '0002');
  await writeHybridGraph(s.store, s.project_id, graphOf([julie, reg], [...base, regNode, ci]), { input: s.input });
  const all = await rows(s);
  assert.equal(all.filter(n => n.kind === 'character_interior').length, 0);
  assert.deepEqual(all.filter(n => n.name === 'Regular at the end').map(n => n.kind), ['characters']);
  assert.deepEqual(all.find(n => n.fields?.hybrid_id === 'person.L01.regular').fields.interior.map(i => i.fears), ['closing time']);
});
