// F4: the hybrid writer stores a description for every kind whose text sits in fields the generic keys do not name.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { writeHybridGraph } from '../../service/sa/hybrid/writer.mjs';

const V = (v, basis = 'evidence', quote = '') => ({ v, basis, quote });

async function setup() {
  const f = await projectWithTimePoints(8);
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: Array.from({ length: 8 }, (_, i) => ({ n: i + 1, id: String(i + 1).padStart(4, '0'), tp_id: `time_point_${String(i + 1).padStart(4, '0')}`, text: `words of moment ${i + 1}`, start: 0, end: 1 })) };
  return { ...f, input };
}

function graph() {
  const julie = { id: 'P01', name: 'Julie', roster: true, members: ['P01'], names: ['Julie'], tps: '0001-0004', tp_count: 4, kind: 'person', aka: [], persona_of: null };
  const node = (kind, id, fields, tps, involves = []) => ({ kind, id, fields, time_points: tps, tp_count: 1, involves });
  return {
    time_points: 8, people: [julie], places: [], tg: [], metrics: {}, kinds: {}, wardrobe_states: [],
    nodes: [
      node('characters', 'P01', { name: 'Julie', person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, '0001-0004'),
      node('character_interior', 'character_interior.1', { name: 'Julie', who: 'P01', backstory: 'Lost her father young.', hides: 'the debt', believes: 'work is safety', fears: 'being idle', spans: '0001-0004', involves: ['P01'], quote: 'the debt' }, '0001-0004', ['P01']),
      node('arcs', 'arcs.1', { name: 'Julie', who: 'P01', start: 'guarded', turn: 'opens to Milo', turn_tp: '0003', end: 'trusts again', spans: '0001-0008', involves: ['P01'] }, '0001-0008', ['P01']),
      node('story_time', 'S1', { h: 'S1', name: 'Present day', period: 'one morning', order: 1, kind: 'main' }, '0001-0004'),
      node('information', 'information.1', { name: 'The debt', what: 'Julie owes the bar', learned_by: 'P01', from: 'the ledger', spans: '0002-0003', involves: [], quote: 'owes' }, '0002-0003'),
      node('conflicts', 'conflicts.1', { name: 'Rent', sides: 'Julie vs landlord', over: 'the rent', spans: '0005-0006', involves: [] }, '0005-0006'),
      node('color', 'color.1', { name: 'Warm', palette: ['amber', 'cream'], where: 'the kitchen', spans: '0001-0004', involves: [] }, '0001-0004'),
      node('sound', 'sound.1', { name: 'Steamer', effects: 'milk steamer hiss', music: 'none', spans: '0001-0002', involves: [] }, '0001-0002'),
      node('time_of_day', 'time_of_day.morning', { value: 'morning' }, '0001-0004'),
      node('goals', 'goals.1', { name: 'Find the key', who: 'P01', want: 'the brass key', spans: '0001-0002', involves: ['P01'] }, '0001-0002', ['P01']),
    ],
  };
}

const byKind = async (s, kind) => s.store.list('sa_nodes', { project_id: s.project_id, kind });

test('writer: arcs and story_time carry (the interior is a character field) their text as description', async () => {
  const s = await setup();
  await writeHybridGraph(s.store, s.project_id, graph(), { input: s.input, run: 'run_test' });

  assert.equal((await byKind(s, 'character_interior')).length, 0, 'the interior folds into the character');
  const [julie] = await byKind(s, 'characters');
  const [ci] = julie.fields.interior;
  assert.deepEqual([ci.backstory, ci.hides, ci.believes, ci.fears], ['Lost her father young.', 'the debt', 'work is safety', 'being idle']);
  assert.equal(julie.description, null);

  const [arc] = await byKind(s, 'arcs');
  assert.ok(arc, 'arcs written');
  assert.equal(arc.description, 'guarded -> opens to Milo -> trusts again');

  const [st] = await byKind(s, 'story_time');
  assert.ok(st, 'story_time written');
  assert.equal(st.description, 'one morning (main, order 1)');
  assert.ok(st.description.includes('one morning'));
});

test('writer: the other kinds whose text is in named fields carry it as description', async () => {
  const s = await setup();
  await writeHybridGraph(s.store, s.project_id, graph(), { input: s.input });

  // the handle P01 is written as the roster name (fix 1): no handle reaches the stored text
  assert.equal((await byKind(s, 'information'))[0].description, 'Julie owes the bar. Learned by: Julie. From: the ledger.');
  assert.equal((await byKind(s, 'conflicts'))[0].description, 'Julie vs landlord. Over: the rent.');
  assert.equal((await byKind(s, 'color'))[0].description, 'amber, cream. Where: the kitchen.');
  assert.equal((await byKind(s, 'sound'))[0].description, 'milk steamer hiss. Music: none.');
  assert.equal((await byKind(s, 'time_of_day'))[0].description, 'morning');
  // a kind whose description was already set keeps its own key
  assert.equal((await byKind(s, 'goals'))[0].description, 'the brass key');
});

test('writer: a rewrite that changes only the description updates the node in place', async () => {
  const s = await setup();
  await writeHybridGraph(s.store, s.project_id, graph(), { input: s.input });
  const g = graph();
  g.nodes.find(n => n.kind === 'story_time').fields.period = 'two days later';
  const again = await writeHybridGraph(s.store, s.project_id, g, { input: s.input });
  assert.equal(again.updated, 1, JSON.stringify(again));
  const [st] = await byKind(s, 'story_time');
  assert.equal(st.description, 'two days later (main, order 1)');
});
