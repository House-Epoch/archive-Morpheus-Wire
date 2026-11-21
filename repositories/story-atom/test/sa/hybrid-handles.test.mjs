// F1: roster handles (P01, L01, S1) never reach stored text. The writer swaps them for the roster name in every text value,
// and leaves ids, keys and relation targets as written.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { writeHybridGraph, expandTimePoints } from '../../service/sa/hybrid/writer.mjs';

const V = (v, basis = 'evidence', quote = '') => ({ v, basis, quote });
const WALLS = { '000': 'glass door to the street', '060': 'espresso bar', '120': 'brick wall with a clock', '180': 'window onto the alley', '240': 'shelf of mugs', '300': 'stairs up' };
const ANSWER = (o = {}) => ({ tp: '0001', location: { handle: 'L01', new_place: null, int_ext: 'INT' }, characters: [], mentioned: [], props: [], wardrobe: [], dialogue: [],
  action: '', camera: { shot: 'medium', angle: 'eye level', move: 'static', subject: 'P01' }, narrative_voice: null, story_time: 'S1', time_of_day: null, ...o });
const HANDLE = /\b(P\d{2,3}|L\d{2,3}|S\d{1,2})\b/;

// the same shape the engine returns: people, places, lanes, tg and the compiled nodes (L5 and L6 kinds included)
function fixture() {
  const julie = { id: 'P01', name: 'Julie', roster: true, members: ['P01', 'person.julie'], names: ['Julie'], tps: '0001-0006', tp_count: 6, kind: 'person', aka: [], persona_of: null };
  const milo = { id: 'P02', name: 'Milo', roster: true, members: ['P02'], names: ['Milo'], tps: '0001-0004', tp_count: 4, kind: 'person', aka: [], persona_of: null };
  const cafe = { id: 'L01', name: 'Cafe', roster: true, members: ['L01'], names: ['Cafe'], tps: '0001-0002', tp_count: 2, building: 'Cafe', room: null, parent: null, walls: WALLS };
  const kitchen = { id: 'L02', name: 'Cafe – Kitchen', roster: true, members: ['L02'], names: ['Kitchen'], tps: '0003-0006', tp_count: 4, building: 'Cafe', room: 'Kitchen', parent: 'L01', walls: WALLS };
  const lanes = [{ h: 'S1', name: 'Present day', period: 'one morning', order: 1, kind: 'main', first_tp: '0001' }];
  const tg = [
    { tp: '0001', answer: ANSWER({ characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'wipes the counter' }, { handle: 'P02', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: true, doing: 'asks' }],
      dialogue: [{ speaker: 'P02', line: 'Where is the key, P01?' }], action: 'P01 wipes the counter while P02 asks about the key.', time_of_day: 'morning' }) },
    { tp: '0002', answer: ANSWER({ characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: true, doing: 'answers' }],
      dialogue: [{ speaker: 'P01', line: 'In my apron.' }], action: 'P01 pats her apron.' }) },
    { tp: '0003', answer: ANSWER({ location: { handle: 'L02', new_place: null, int_ext: 'INT' }, characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'cooks' }], action: 'P01 cooks in L02.' }) },
    { tp: '0004', answer: ANSWER({ location: { handle: 'L02', new_place: null, int_ext: 'INT' }, characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'plates food' }], action: 'P01 plates the food.' }) },
    { tp: '0005', answer: ANSWER({ location: { handle: 'L02', new_place: null, int_ext: 'INT' }, characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'sits' }], action: 'P01 sits.' }) },
    { tp: '0006', answer: ANSWER({ location: { handle: 'L02', new_place: null, int_ext: 'INT' }, characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'sleeps' }], action: 'P01 sleeps.', narrative_voice: 'Quiet, tired.' }) },
    { tp: '0007', answer: null },
    { tp: '0008', answer: null },
  ];
  const frame = (n, who, place) => ({ tp: String(n).padStart(4, '0'), place, faces: '120', shot: 'medium', angle: 'eye level', why: 'two shot', props: [], background: 'the brick wall', look: { color: 'warm', sound: 'milk steamer', ambience: 'morning rush' },
    visible: who.map((id, i) => ({ id, screen: i ? 'right' : 'left', depth: i ? 'mid' : 'fore', facing: i ? 'camera' : 'toward P02', posture: 'standing', wearing: null })) });
  const node = (kind, id, fields, tps, involves = []) => ({ kind, id, fields, time_points: tps, tp_count: expandTimePoints(tps).length, involves });
  const nodes = [
    node('time', 'time', { time_points_total: 8, seconds: 60, unit: '25 tokens = 7.5 s' }, '0001-0008'),
    node('genre', 'genre.1', { name: 'Drama', description: 'A day at a cafe', time_points: '0001-0008', quote: 'the cafe opens', spans: '0001-0008', involves: [] }, '0001-0008'),
    node('story_time', 'S1', { h: 'S1', name: 'Present day', period: 'one morning', order: 1, kind: 'main' }, '0001-0006'),
    node('events', 'events.1', { name: 'The missing key', summary: 'P02 wants the key P01 hid', time_points: '0001-0002', involves: ['P01', 'P02'], quote: 'Where is the key?', spans: '0001-0002' }, '0001-0002', ['P01', 'P02']),
    node('characters', 'P01', { name: 'Julie', person_kind: 'person', aka: [], persona_of: null, count: 1, wardrobe: [],
      identity: { gender: V('woman'), age: V('about 30', 'inferred', ''), hair: V('red curls', 'evidence', 'red curls') } }, '0001-0006'),
    node('characters', 'P02', { name: 'Milo', person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, '0001-0004'),
    node('locations', 'L01', { name: 'Cafe', parent: null, walls: WALLS, views: null, exterior: WALLS, facing: 'north' }, '0001-0006'),
    node('locations', 'L02', { name: 'Cafe – Kitchen', parent: 'L01', walls: WALLS, views: WALLS }, '0003-0006'),
    node('camera', 'camera.0001', { time_graph: ANSWER().camera, staging: frame(1, ['P01', 'P02'], 'L01') }, '0001'),
    // L5 whole-story kinds: handles in their text
    node('goals', 'goals.1', { name: 'Find the key', who: 'P02', want: 'the key P01 hid', spans: '0001-0002', involves: ['P01'] }, '0001-0002', ['P02']),
    node('arcs', 'arcs.1', { who: 'P01', start: 'P01 guards the key', turn: 'P02 corners P01 at 0002', end: 'P01 trusts S1 again', spans: '0001-0006' }, '0001-0006', ['P01']),
    node('plot', 'plot.1', { beat: 'P02 asks P01 about the key in L01; L09 is never named', spans: '0001-0002' }, '0001-0002'),
    node('factions', 'factions.1', { name: 'Cafe staff', members: ['P01', 'P02'], basis: 'workplace', spans: '0001-0006' }, '0001-0006', ['P01', 'P02']),
    node('relationships', 'relationships.1', { a: 'P01', b: 'P02', bond: 'P01 and P02 are rivals in L01', spans: '0001-0002' }, '0001-0002'),
    node('character_interior', 'character_interior.1', { who: 'P01', backstory: 'P01 hides a debt from P02 and fears L02 closing', spans: '0001-0006' }, '0001-0006', ['P01']),
    // L6 pre-storyboard kinds
    node('color', 'color.1', { palette: ['P01 red', 'L01 cream'], where: 'the walls of L01', spans: '0001-0002' }, '0001-0002'),
    node('ambience', 'ambience.L01', { place: 'L01', description: 'the hum of L01 fridges', spans: '0001-0002' }, '0001-0002'),
    node('progression', 'progression.1', { movement: 'S1 is quiet, then P01 rushes in', spans: '0001-0006' }, '0001-0006'),
  ];
  const graph = { time_points: 8, people: [julie, milo], places: [cafe, kitchen], lanes, nodes, kinds: {}, tg, wardrobe_states: [], metrics: {} };
  return graph;
}

async function setup() {
  const f = await projectWithTimePoints(8);
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: Array.from({ length: 8 }, (_, i) => ({ n: i + 1, id: String(i + 1).padStart(4, '0'), tp_id: `time_point_${String(i + 1).padStart(4, '0')}`, text: `words of moment ${i + 1}`, start: 0, end: 1 })) };
  return { ...f, input };
}

// every text value of a stored row: only identity keys (row ids, keys, relation targets, *_node / *_id) are not text
const REF_KEYS = new Set(['id', 'key', 'hybrid_id', '_hybrid', '_semantic_relations', 'target', 'worn_by', 'wearing', 'of_node', 'parent', 'wardrobe_states']);
function textsOf(v, key = '', out = []) {
  if (typeof v === 'string') { if (!REF_KEYS.has(key) && !/_(node|id)$/.test(key)) out.push({ key, text: v }); return out; }
  if (Array.isArray(v)) { for (const x of v) textsOf(x, key, out); return out; }
  if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) textsOf(x, k, out);
  return out;
}

test('handles: the fixture carries roster handles in L5, L6 and time point text (the test is not vacuous)', () => {
  const g = fixture();
  assert.match(JSON.stringify(g.nodes), /P01/);
  assert.match(JSON.stringify(g.nodes), /L01/);
  assert.match(JSON.stringify(g.nodes), /S1/);
  assert.match(g.tg[0].answer.action, /P01/);
});

test('handles: no roster handle remains in any stored text, names appear, ids and relations are unchanged', async () => {
  const s = await setup();
  const graph = fixture();
  const r = await writeHybridGraph(s.store, s.project_id, graph, { input: s.input, run: 'run_handles' });
  for (const k of ['goals', 'arcs', 'plot', 'relationships', 'color', 'ambience', 'progression']) assert.ok(r.by_kind[k] > 0, `kind ${k} written`);

  const rows = await s.store.list('sa_nodes', { project_id: s.project_id });
  const byName = n => rows.find(x => x.name === n);
  const julie = rows.find(x => x.kind === 'characters' && x.name === 'Julie');
  const milo = rows.find(x => x.kind === 'characters' && x.name === 'Milo');
  const cafe = rows.find(x => x.kind === 'locations' && x.name === 'Cafe');
  const kitchen = rows.find(x => x.kind === 'locations' && x.name === 'Cafe – Kitchen');
  assert.ok(julie && milo && cafe && kitchen);

  // 1. no known roster handle in any stored text (nodes and time points)
  const known = /\b(P01|P02|L01|L02|S1)\b/;
  const offenders = [];
  for (const n of rows) {
    for (const { key, text } of [{ key: 'name', text: n.name }, { key: 'description', text: n.description }, ...textsOf(n.fields)]) {
      if (typeof text === 'string' && known.test(text)) offenders.push(`${n.kind} ${n.id} ${key}: ${text}`);
    }
  }
  const tpRows = await s.store.list('sa_time_points', { project_id: s.project_id });
  for (const t of tpRows) for (const { key, text } of textsOf({ action: t.action, dialogue: t.dialogue })) if (known.test(text)) offenders.push(`time point ${t.id} ${key}: ${text}`);
  assert.deepEqual(offenders, [], 'stored text carries no roster handle');

  // 2. unknown handles stay as written; names appear where the handles were
  assert.match(JSON.stringify(rows.map(n => n.fields)), /L09 is never named/);
  assert.equal(rows.find(n => n.kind === 'goals').fields.want, 'the key Julie hid');
  assert.equal(rows.find(n => n.kind === 'goals').name, 'Milo: the key Julie hid');
  assert.equal(rows.find(n => n.kind === 'arcs').fields.end, 'Julie trusts Present day again');
  assert.equal(rows.find(n => n.kind === 'arcs').fields.start, 'Julie guards the key');
  assert.equal(rows.find(n => n.kind === 'relationships').fields.bond, 'Julie and Milo are rivals in Cafe');
  assert.equal(julie.fields.interior[0].backstory, 'Julie hides a debt from Milo and fears Cafe – Kitchen closing');
  assert.equal(rows.find(n => n.kind === 'character_interior'), undefined, 'the interior is a character field');
  assert.equal(rows.find(n => n.kind === 'ambience').description, 'the hum of Cafe fridges');
  assert.equal(rows.find(n => n.kind === 'progression').fields.movement, 'Present day is quiet, then Julie rushes in');
  assert.deepEqual(rows.find(n => n.kind === 'color').fields.palette, ['Julie red', 'Cafe cream']);
  const tp1 = tpRows.find(t => t.id === 'time_point_0001');
  assert.equal(tp1.action, 'Julie wipes the counter while Milo asks about the key.');
  assert.equal(tp1.dialogue[0].line, 'Where is the key, Julie?');
  assert.equal(tp1.dialogue[0].speaker, 'Milo');

  // 3. ids and relations: the id keeps what the Time Graph wrote, references resolve to the production ids
  const goals = rows.find(n => n.kind === 'goals');
  // WP4 (spec 2026-11-09): a roster handle never enters a new id; the id is built from the swapped name (a rewrite keeps its old id by key)
  assert.doesNotMatch(goals.id, /(^|_)p\d\d(_|$)/, 'no roster handle in a new id');
  assert.match(goals.id, /julie/, 'the id is built from the name the handle stands for');
  assert.equal(rows.find(n => n.kind === 'arcs').fields.who_node, julie.id);
  assert.equal(rows.find(n => n.kind === 'relationships').fields.a_node, julie.id);
  assert.equal(rows.find(n => n.kind === 'relationships').fields.b_node, milo.id);
  assert.equal(rows.find(n => n.kind === 'ambience').fields.place_node, cafe.id);
  assert.equal(tp1.location, cafe.id);
  assert.deepEqual([...tp1.cast].sort(), [julie.id, milo.id].sort());
  assert.equal(rows.find(n => n.kind === 'action' && n.id.endsWith('time_point_0001')).fields.doing[0].who, julie.id);
  assert.equal(kitchen.fields.parent, cafe.id);
});

test('handles: a rewrite of the same graph changes nothing (the swap is stable, no churn)', async () => {
  const s = await setup();
  const first = await writeHybridGraph(s.store, s.project_id, fixture(), { input: s.input });
  const second = await writeHybridGraph(s.store, s.project_id, fixture(), { input: s.input });
  assert.equal(second.unchanged, first.nodes, JSON.stringify(second));
  assert.equal(second.created + second.updated + second.removed, 0);
});

test('handles: reference fields hold names, facing in staging holds a name, _node refs / edges / ids stay, a rewrite is idempotent', async () => {
  const s = await setup();
  await writeHybridGraph(s.store, s.project_id, fixture(), { input: s.input });
  const rows = await s.store.list('sa_nodes', { project_id: s.project_id });
  const edges = await s.store.list('sa_edges', { project_id: s.project_id });
  const julie = rows.find(x => x.kind === 'characters' && x.name === 'Julie');
  const milo = rows.find(x => x.kind === 'characters' && x.name === 'Milo');
  // staging: camera node and the board information node
  const cam = rows.find(n => n.kind === 'camera' && n.id.endsWith('time_point_0001'));
  assert.equal(cam.fields.staging.visible_cast[0].facing, 'toward Milo');
  assert.equal(cam.fields.staging.visible_cast[0].id, julie.id, 'visible id stays the node id');
  const info = rows.find(n => n.id === 'information_scene_staging_time_point_0001');
  assert.ok(info, 'staging information node exists');
  assert.equal(info.fields.staging.time_point_0001.visible_cast[0].facing, 'toward Milo');
  // reference fields: readable names, with the resolved ids beside them
  const fac = rows.find(n => n.kind === 'factions');
  assert.deepEqual(fac.fields.members, ['Julie', 'Milo']);
  assert.deepEqual([...fac.fields.members_node].sort(), [julie.id, milo.id].sort());
  const ev = rows.find(n => n.kind === 'events');
  assert.deepEqual(ev.fields.involves, ['Julie', 'Milo']);
  assert.deepEqual([...ev.fields.involves_node].sort(), [julie.id, milo.id].sort());
  const rel = rows.find(n => n.kind === 'relationships');
  assert.equal(rel.fields.a, 'Julie'); assert.equal(rel.fields.b, 'Milo');
  assert.equal(rel.fields.a_node, julie.id); assert.equal(rel.fields.b_node, milo.id);
  assert.equal(rows.find(n => n.kind === 'ambience').fields.place, 'Cafe');
  // identity keys keep the handle; every other leaf is handle free
  assert.equal(rel.fields.hybrid_id, 'relationships.1');
  assert.equal(julie.fields.hybrid_id, 'P01');
  const text = [];
  for (const n of rows) text.push(...textsOf(n.fields).map(x => x.text), n.name, n.description ?? '');
  assert.deepEqual(text.filter(t => /(P\d{2,3}|L\d{2,3}|S\d{1,2})/.test(t) && !/L09/.test(t)), []);
  // edges: the relationships node is born from both characters (edges come from the raw refs)
  const parents = edges.filter(e => e.child_id === rel.id).map(e => e.parent_id);
  assert.ok(parents.includes(julie.id) && parents.includes(milo.id));
  // rewrite: nothing changes, ids stable
  const before = JSON.stringify(rows.map(n => [n.id, n.name, n.description, n.fields]).sort());
  const again = await writeHybridGraph(s.store, s.project_id, fixture(), { input: s.input });
  assert.equal(again.created + again.updated + again.removed, 0, JSON.stringify(again));
  const after = JSON.stringify((await s.store.list('sa_nodes', { project_id: s.project_id })).map(n => [n.id, n.name, n.description, n.fields]).sort());
  assert.equal(after, before);
});
