// W3: the hybrid writer maps a HybridGraph into the store so Morpheus Wire's existing read tools return it unchanged.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { writeHybridGraph, expandTimePoints } from '../../service/sa/hybrid/writer.mjs';
import { validateProject } from '../../service/sa/validator.mjs';

const V = (v, basis = 'evidence', quote = '') => ({ v, basis, quote });
const WALLS = { '000': 'glass door to the street', '060': 'espresso bar', '120': 'brick wall with a clock', '180': 'window onto the alley', '240': 'shelf of mugs', '300': 'stairs up' };
const ANSWER = (o = {}) => ({ tp: '0001', location: { handle: 'L01', new_place: null, int_ext: 'INT' }, characters: [], mentioned: [], props: [], wardrobe: [], dialogue: [],
  action: '', camera: { shot: 'medium', angle: 'eye level', move: 'static', subject: 'P01' }, narrative_voice: null, story_time: 'S1', ...o });

function fixture() {
  const julie = { id: 'P01', name: 'Julie', roster: true, members: ['P01', 'person.julie'], names: ['Julie', 'JULIE'], tps: '0001-0006', tp_count: 6, kind: 'person', aka: ['Jules'], persona_of: null };
  const milo = { id: 'P02', name: 'Milo', roster: true, members: ['P02'], names: ['Milo'], tps: '0001-0004', tp_count: 4, kind: 'person', aka: [], persona_of: null };
  const crowd = { id: 'P03', name: 'Regulars', roster: true, members: ['P03'], names: ['Regulars'], tps: '0003', tp_count: 1, kind: 'group', aka: [], persona_of: null };
  const cafe = { id: 'L01', name: 'Cafe', roster: true, members: ['L01'], names: ['Cafe'], tps: '0001-0002', tp_count: 2, building: 'Cafe', room: null, parent: null, walls: WALLS };
  const kitchen = { id: 'L02', name: 'Cafe – Kitchen', roster: true, members: ['L02'], names: ['Kitchen'], tps: '0003-0006', tp_count: 4, building: 'Cafe', room: 'Kitchen', parent: 'L01', walls: WALLS };
  const tg = [
    { tp: '0001', answer: ANSWER({ characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'wipes the counter' }, { handle: 'P02', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: true, doing: 'asks' }],
      props: [{ ref: 'prop.key', name: 'brass key', held_by: 'P01' }], dialogue: [{ speaker: 'P02', line: 'Where is the key?' }], action: 'Julie wipes the counter while Milo asks about the key.' }) },
    { tp: '0002', answer: ANSWER({ characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: true, doing: 'answers' }, { handle: 'P02', new_entry: null, kind: 'person', count: 1, on_screen: false, speaks: true, doing: '' }],
      dialogue: [{ speaker: 'Julie', line: 'In my apron.' }, { speaker: 'P02', line: 'Check again.' }], action: 'Julie pats her apron.' }) },
    { tp: '0003', answer: ANSWER({ location: { handle: 'L02', new_place: null, int_ext: 'INT' }, characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'cooks' }, { handle: 'P03', new_entry: null, kind: 'group', count: 3, on_screen: true, speaks: false, doing: '' }], action: 'Julie cooks as the regulars watch.' }) },
    { tp: '0004', answer: ANSWER({ location: { handle: 'L02', new_place: null, int_ext: 'INT' }, characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'plates food' }], action: 'Julie plates the food.' }) },
    { tp: '0005', answer: ANSWER({ location: { handle: 'L02', new_place: null, int_ext: 'INT' }, characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'sits' }], action: 'Julie sits.' }) },
    { tp: '0006', answer: ANSWER({ location: { handle: 'L02', new_place: null, int_ext: 'INT' }, characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: false, doing: 'sleeps' }], action: 'Julie sleeps.', narrative_voice: 'Quiet, tired.' }) },
    { tp: '0007', answer: null },
    { tp: '0008', answer: null },
  ];
  const frame = (n, who, place) => ({ tp: String(n).padStart(4, '0'), place, faces: '120', shot: 'medium', angle: 'eye level', why: 'two shot', props: ['brass key'], background: 'the brick wall', look: { color: 'warm', sound: 'milk steamer', ambience: 'morning rush' },
    visible: who.map((id, i) => ({ id, screen: i ? 'right' : 'left', depth: i ? 'mid' : 'fore', facing: 'camera', posture: 'standing', wearing: id === 'P01' ? (n <= 3 ? 'P01.w1' : 'P01.w2') : null })) });
  const node = (kind, id, fields, tps, involves = []) => ({ kind, id, fields, time_points: tps, tp_count: expandTimePoints(tps).length, involves });
  const nodes = [
    node('time', 'time', { time_points_total: 8, seconds: 60, unit: '25 tokens = 7.5 s' }, '0001-0008'),
    node('genre', 'genre.1', { name: 'Drama', description: 'A day at a cafe', time_points: '0001-0008', quote: 'the cafe opens', spans: '0001-0008', involves: [] }, '0001-0008'),
    node('story_time', 'S1', { h: 'S1', name: 'Present day', period: 'one morning', order: 1, kind: 'main' }, '0001-0006'),
    node('time_of_day', 'time_of_day.morning', { value: 'morning' }, '0001'),
    node('events', 'events.1', { name: 'The missing key', summary: 'Milo wants the key', time_points: '0001-0002', involves: ['P01', 'P02'], quote: 'Where is the key?', spans: '0001-0002' }, '0001-0002', ['P01', 'P02']),
    node('characters', 'P01', { name: 'Julie', person_kind: 'person', aka: ['Jules'], persona_of: null, count: 1, wardrobe: ['P01.w1', 'P01.w2'],
      identity: { gender: V('woman'), age: V('about 30', 'inferred', ''), build: V('slim'), height: V('tall', 'inferred'), face: V('freckled', 'evidence', 'her freckled face'), hair: V('red curls', 'evidence', 'red curls'), skin: V('pale'), eyes: V('green'), marks: V('scar on chin'), voice: V('low') } }, '0001-0006'),
    node('characters', 'P02', { name: 'Milo', person_kind: 'person', aka: [], persona_of: null, count: 1, identity: null, wardrobe: [] }, '0001-0004'),
    node('characters', 'P03', { name: 'Regulars', person_kind: 'group', aka: [], persona_of: null, count: 3, identity: { age: V('mixed') }, wardrobe: [] }, '0003'),
    node('locations', 'L01', { name: 'Cafe', parent: null, walls: WALLS, views: null, exterior: WALLS, facing: 'north', doors: [{ name: 'kitchen door', a: 'L01', a_wall: '300', b: 'L02', b_wall: '120', look: 'swing door' }] }, '0001-0006'),
    node('locations', 'L02', { name: 'Cafe – Kitchen', parent: 'L01', walls: WALLS, views: WALLS }, '0003-0006'),
    node('props', 'prop.key', { names: ['brass key'], look: V('small brass key on a red ribbon', 'evidence', 'brass key'), owner: 'P01', states: [{ state: 'lost', look: 'missing from its hook', spans: '0001-0002', cause: 'Julie moved it' }] }, '0001', ['P01']),
    node('wardrobe', 'P01.w1', { id: 'P01.w1', who: 'P01', state: 'work apron', occasion: 'work', starts_tp: '0001', cause: 'shift start', headwear: V(''), top: V('white shirt', 'evidence', 'white shirt'), bottoms: V('black trousers', 'inferred'), footwear: V('clogs'), carried: ['order pad'], condition: 'clean', holds: '0001-0003', spans: '0001-0003' }, '0001-0003', ['P01']),
    node('wardrobe', 'P01.w2', { id: 'P01.w2', who: 'P01', state: 'night robe', occasion: 'bed', starts_tp: '0004', cause: 'shift ends', headwear: V(''), top: V('grey robe', 'evidence', 'grey robe'), bottoms: V(''), footwear: V('slippers', 'inferred'), carried: [], condition: 'creased', holds: '0004-0008', spans: '0004-0006' }, '0004-0006', ['P01']),
    node('goals', 'goals.1', { name: 'Find the key', who: 'P02', want: 'the brass key', spans: '0001-0002', involves: ['P01'] }, '0001-0002', ['P02']),
    node('camera', 'camera.0001', { time_graph: ANSWER().camera, staging: frame(1, ['P01', 'P02'], 'L01') }, '0001'),
    node('camera', 'camera.0003', { time_graph: ANSWER().camera, staging: frame(3, ['P01'], 'L02') }, '0003'),
    node('camera', 'camera.0004', { time_graph: ANSWER().camera, staging: frame(4, ['P01'], 'L02') }, '0004'),
    node('action', 'action.0001', { text: tg[0].answer.action }, '0001'),
  ];
  const wardrobe_states = nodes.filter(n => n.kind === 'wardrobe').map(n => n.fields);
  // the writer reads the tiled time of day per time point (engine tileTimeOfDay), never the Time Graph answer
  const time_of_day_by_tp = Object.fromEntries(Array.from({ length: 8 }, (_, i) => [i + 1, 'morning']));
  const graph = { time_points: 8, people: [julie, milo, crowd], places: [cafe, kitchen], nodes, kinds: {}, tg, wardrobe_states, time_of_day_by_tp, metrics: {} };
  return graph;
}

async function setup() {
  const f = await projectWithTimePoints(8);
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: Array.from({ length: 8 }, (_, i) => ({ n: i + 1, id: String(i + 1).padStart(4, '0'), tp_id: `time_point_${String(i + 1).padStart(4, '0')}`, text: `words of moment ${i + 1}`, start: 0, end: 1 })) };
  return { ...f, input, ctx: { store: f.store }, call: (name, a) => callTool({ store: f.store }, f.user.id, name, { project_id: f.project_id, ...a }) };
}
const idOf = (nodes, kind, name) => nodes.find(n => n.kind === kind && n.name === name)?.id;

test('expandTimePoints reads the hybrid range text', () => {
  assert.deepEqual(expandTimePoints('0001-0004,0010'), [1, 2, 3, 4, 10]);
  assert.deepEqual(expandTimePoints('tp0003'), [3]);
  assert.deepEqual(expandTimePoints(''), []);
});

test('writer: graph cards, node, window, find and staging come back from the real read tools', async () => {
  const s = await setup();
  const graph = fixture();
  const r = await writeHybridGraph(s.store, s.project_id, graph, { input: s.input, run: 'run_test' });
  assert.ok(r.nodes > 20 && r.edges > 0 && r.versions === r.nodes, JSON.stringify(r));
  for (const k of ['characters', 'locations', 'props', 'wardrobe', 'camera', 'action', 'dialogue', 'events', 'goals', 'genre', 'state', 'information']) assert.ok(r.by_kind[k] > 0, `kind ${k} written`);
  assert.equal(r.by_kind.characters, 3); assert.equal(r.by_kind.wardrobe, 2); assert.equal(r.by_kind.dialogue, 3);

  // story_atom_graph cards: cast and location rosters, node cards with look/wardrobe
  const cards = await s.call('story_atom_graph', { mode: 'cards' });
  assert.ok(cards.cast_roster.some(c => c.name === 'Julie'), 'Julie in cast_roster');
  assert.ok(cards.cast_roster.some(c => c.name === 'Milo'), 'Milo in cast_roster');
  assert.equal(cards.location_roster.length, 1, 'the kitchen folds into its building in the roster (production behaviour)');
  assert.ok(cards.location_roster.some(l => l.name === 'Cafe'), 'cafe in location_roster');
  const julieCard = cards.node_cards.find(n => n.kind === 'characters' && n.name === 'Julie');
  assert.match(julieCard.traits, /about 30/); assert.match(julieCard.traits, /red curls/); assert.match(julieCard.traits, /white shirt/);
  assert.ok(cards.node_cards.some(n => n.kind === 'wardrobe' && n.owner), 'wardrobe card names its wearer');
  assert.ok(cards.scenes.length >= 1);

  // story_atom_node: full detail of the person, the wardrobe state, the room
  const full = await s.call('story_atom_graph', {});
  const julie = idOf(full.nodes, 'characters', 'Julie'), milo = idOf(full.nodes, 'characters', 'Milo');
  const kitchen = idOf(full.nodes, 'locations', 'Cafe – Kitchen'), cafe = idOf(full.nodes, 'locations', 'Cafe');
  assert.ok(julie && milo && kitchen && cafe);
  const jn = await s.call('story_atom_node', { node: julie });
  assert.equal(jn.node?.fields?.hair_color ?? jn.fields?.hair_color, 'red curls');
  const jfields = jn.node?.fields ?? jn.fields;
  assert.equal(jfields.field_provenance.face.basis, 'evidence'); assert.equal(jfields.field_provenance.face.quote, 'her freckled face'); assert.equal(jfields.field_provenance.age.basis, 'inferred');
  assert.deepEqual(jfields.marks, ['scar on chin']);
  const wardrobe = full.nodes.filter(n => n.kind === 'wardrobe').sort((a, b) => (a.id < b.id ? -1 : 1));
  assert.equal(wardrobe.length, 2);
  const w1 = wardrobe.find(w => /work apron/.test(w.name)), w2 = wardrobe.find(w => /night robe/.test(w.name));
  assert.deepEqual(w1.fields.worn_by, [julie]); assert.deepEqual(w1.time_points, ['time_point_0001', 'time_point_0002', 'time_point_0003']);
  assert.deepEqual(w2.time_points, ['time_point_0004', 'time_point_0005', 'time_point_0006']);
  assert.match(w1.fields.appearance, /white shirt; black trousers; clogs/); assert.equal(w1.fields.provenance, 'inferred'); assert.equal(w1.fields.pieces.top.quote, 'white shirt');
  assert.deepEqual(full.parents[w1.id], [julie], 'wardrobe is born_from its wearer');
  const rn = await s.call('story_atom_node', { node: kitchen });
  assert.equal((rn.node ?? rn).fields.parent, cafe); assert.equal((rn.node ?? rn).fields.room_matters, true); assert.match((rn.node ?? rn).fields.appearance, /glass door/);

  // story_atom_window: presence, location, dialogue with speaker, action per time point
  const win = await s.call('story_atom_window', { from: 'time_point_0001', to: 'time_point_0004' });
  const t1 = win.time_points[0], t2 = win.time_points[1], t3 = win.time_points[2];
  assert.equal(t1.location, cafe); assert.deepEqual([...t1.cast].sort(), [julie, milo].sort());
  assert.equal(t3.location, cafe); assert.equal(t3.sublocation, kitchen, 'the room is the sublocation of its building');
  assert.match(t1.action, /wipes the counter/); assert.equal(t1.time_of_day, 'morning');
  assert.ok(t1.props.length === 1, 'prop on the moment');
  const lines = t1.dialogue.map(d => (typeof d === 'string' ? d : d.line));
  assert.deepEqual(lines, ['Where is the key?']);
  const speaker = d => d.speaker ?? d.speaker_name;
  assert.ok(JSON.stringify(win.time_points[0].dialogue).includes('Milo'), 'speaker owner on the line');
  assert.ok(JSON.stringify(t2.dialogue).includes('Julie') && JSON.stringify(t2.dialogue).includes('off_screen'), 'off-screen speaker keeps its delivery');
  void speaker;
  const dnodes = full.nodes.filter(n => n.kind === 'dialogue');
  const where = dnodes.find(n => n.fields.line === 'Where is the key?');
  assert.equal(where.fields.speaker, milo); assert.equal(where.fields.start_time_point, 'time_point_0001'); assert.equal(where.fields.provenance, 'evidence');
  assert.ok(full.semantic.some(x => x.node === where.id && x.relation === 'spoken_by' && x.target === milo));
  assert.ok(full.semantic.some(x => x.relation === 'spoken_by' && x.target === milo && x.position === 'off_screen'), 'Milo off screen at tp 2');
  assert.ok(full.semantic.some(x => x.relation === 'done_by' && x.target === julie), 'action owner');
  assert.ok(full.semantic.some(x => x.relation === 'positioned_at' && x.node === julie && x.target === kitchen));
  assert.ok(full.semantic.some(x => x.relation === 'held_by' && x.target === julie), 'prop held_by');

  // staging per frame: shot, angle, wall faced, visible people with position and outfit
  const stage = full.nodes.find(n => n.id === 'information_scene_staging_time_point_0001');
  assert.ok(stage, 'scene staging node');
  const st1 = stage.fields.staging.time_point_0001;
  assert.equal(st1.shot, 'medium'); assert.equal(st1.angle, 'eye level'); assert.equal(st1.wall_faced, '120'); assert.equal(st1.wall_view, 'brick wall with a clock');
  assert.deepEqual(st1.visible_cast.map(v => v.id), [julie, milo]);
  assert.equal(st1.visible_cast[0].screen_position, 'left, foreground'); assert.equal(st1.visible_cast[0].wearing, w1.id);
  assert.equal(st1.visible_cast[1].lip_sync, true); assert.equal(st1.visible_cast[0].lip_sync, false);
  assert.equal(stage.fields.staging.time_point_0004.visible_cast[0].wearing, w2.id);
  const cam = full.nodes.find(n => n.id === 'camera_time_point_0001');
  assert.equal(cam.fields.staging.wall_faced, '120'); assert.equal(cam.fields.shot, 'medium');

  // find
  const found = await s.call('story_atom_find', { query: 'Julie' });
  assert.ok(JSON.stringify(found).includes(julie));
  // scenes and readiness read
  const scenes = await s.call('story_atom_projects', { action: 'scenes' });
  assert.ok(JSON.stringify(scenes).includes('Julie'));
  const map = await s.call('story_atom_projects', { action: 'story_map' });
  assert.ok(map.scenes.length >= 1 && map.cast_roster.length >= 2);
  await s.call('story_atom_projects', { action: 'readiness' });

  // invariants: version snapshot for every node, born_from edges stored, validator reports no malformed form
  const versions = await s.store.list('sa_node_versions', { project_id: s.project_id });
  assert.equal(versions.length, full.nodes.length);
  const problems = (await validateProject(s.store, s.project_id, { raiseFlags: false })).problems ?? [];
  assert.deepEqual(problems.filter(p => ['invalid_form', 'disallowed_born_from', 'born_from_cycle', 'missing_time_point_link'].includes(p.kind)), []);
  // no character is born_from another character (that is an alias merge in Story Atom)
  const kind = new Map(full.nodes.map(n => [n.id, n.kind]));
  for (const [child, ps] of Object.entries(full.parents)) for (const p of ps) assert.notEqual(kind.get(child), kind.get(p), `${child} must not be born from the same kind ${p}`);
  const tp1 = await s.store.get('sa_time_points', { project_id: s.project_id, id: 'time_point_0001' });
  assert.equal(tp1.location, cafe); assert.deepEqual(tp1.cast, [julie, milo]); assert.equal(tp1.time_of_day, 'morning');
});

test('writer: a rewrite is idempotent, keeps media and removes what the new graph no longer has', async () => {
  const s = await setup();
  const graph = fixture();
  const first = await writeHybridGraph(s.store, s.project_id, graph, { input: s.input });
  const ids = (await s.store.list('sa_nodes', { project_id: s.project_id })).map(n => n.id).sort();
  const second = await writeHybridGraph(s.store, s.project_id, graph, { input: s.input });
  assert.equal(second.unchanged, first.nodes, JSON.stringify(second)); assert.equal(second.created + second.updated + second.removed, 0); assert.equal(second.versions, 0);
  assert.deepEqual((await s.store.list('sa_nodes', { project_id: s.project_id })).map(n => n.id).sort(), ids);
  assert.equal((await s.store.list('sa_node_versions', { project_id: s.project_id })).length, first.nodes);

  // media on a person survives a rewrite; a changed value makes a new version in place
  const julie = (await s.store.list('sa_nodes', { project_id: s.project_id, kind: 'characters' })).find(n => n.name === 'Julie');
  await s.store.update('sa_nodes', { project_id: s.project_id, id: julie.id }, { media: [{ media_id: 'media_' + 'a'.repeat(32), role: 'reference' }] });
  const changed = fixture();
  changed.nodes.find(n => n.id === 'P01').fields.identity.age = V('31', 'evidence', 'thirty-one');
  changed.nodes = changed.nodes.filter(n => n.id !== 'prop.key' && n.id !== 'goals.1');
  const third = await writeHybridGraph(s.store, s.project_id, changed, { input: s.input });
  assert.ok(third.updated >= 1 && third.removed >= 2, JSON.stringify(third));
  const after = await s.store.get('sa_nodes', { project_id: s.project_id, id: julie.id });
  assert.equal(after.id, julie.id); assert.equal(after.fields.age, '31'); assert.equal(after.version, julie.version + 1); assert.equal(after.media.length, 1);
  assert.equal((await s.store.list('sa_nodes', { project_id: s.project_id, kind: 'props' })).length, 0);
  assert.equal((await s.store.list('sa_nodes', { project_id: s.project_id, kind: 'state' })).length, 0);
  assert.equal((await s.store.list('sa_nodes', { project_id: s.project_id, kind: 'goals' })).length, 0);
});

test('writer: nodes the hybrid did not write are left alone', async () => {
  const s = await setup();
  await s.store.insert('sa_nodes', { project_id: s.project_id, id: 'character_user_made', kind: 'characters', level: 4, name: 'User Made', fields: {}, time_points: ['time_point_0001'], version: 1, stale: false, media: [] });
  await writeHybridGraph(s.store, s.project_id, fixture(), { input: s.input });
  await writeHybridGraph(s.store, s.project_id, { ...fixture(), nodes: [], people: [], places: [], tg: [] }, { input: s.input });
  assert.ok(await s.store.get('sa_nodes', { project_id: s.project_id, id: 'character_user_made' }));
});
