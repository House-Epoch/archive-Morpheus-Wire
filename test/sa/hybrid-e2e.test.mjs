// Integration: the REAL hybrid chain (input, runner, engine, writer, enrichment) driven through the tools, no stand-ins for
// those modules. Only the model is faked (config.callModel answers every hybrid schema with schema-shaped JSON).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { callTool } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { KINDS } from '../../service/sa/hybrid/engine.mjs';

const SCRIPT = fs.readFileSync(new URL('../fixtures/theres_something_about_julie.txt', import.meta.url), 'utf8').replace(/\r\n/g, '\n');

const pad = n => String(n).padStart(4, '0');
const V = { v: 'x', basis: 'evidence', quote: 'q' };
const item = (extra = {}) => ({ name: 'n', spans: '0001-0004', involves: ['P01'], ...extra });
const walls = { '000': 'a', '060': 'b', '120': 'c', '180': 'd', '240': 'e', '300': 'f' };
const single = o => ({ people: [], buildings: [], lanes: [], space: null, genre: [], theme: [], setting: [], era: [], principles: [], tone: [], world: [], existence: [], advancements: [], events: [], time_of_day: [], ...o });
const grouped = names => Object.fromEntries(names.map(k => [k, [{ name: 'n', description: 'd', time_points: '0001-0004', quote: 'q' }]]));
const singleBack = o => ({ goals: [], conflicts: [], arcs: [], plot: [], perspective: [], narrator: [], relationships: [], motifs: [], factions: [], narratives: [], information: [], character_interior: [], color: [], sound: [], ambience: [], progression: [], ...o });
const answer = task => {
  const t = task.split('\n')[0].replace('TASK ', '');
  switch (t) {
    case 'roster_people': return single({ people: [{ name: 'Anna', kind: 'person', aka: [], first_tp: '0001', persona_of: null }] });
    case 'roster_places': return single({ buildings: [{ building: 'House', scale: 'building', int_ext: 'INT', first_tp: '0001', walls: null, rooms: [{ room: 'Kitchen', int_ext: 'INT', first_tp: '0001', walls }] }] });
    case 'lane_pool': return single({ lanes: [{ name: 'Main', period: 'now', order: 1, kind: 'main', first_tp: '0001' }] });
    case 'grouped_a': return single({ space: { name: 'sp', reach: 'r', quote: 'q' }, ...grouped(['genre', 'theme', 'setting', 'era', 'principles', 'tone']) });
    case 'grouped_b': return single(grouped(['world', 'existence', 'advancements']));
    case 'grouped_c': return single({ events: [{ name: 'e', summary: 's', time_points: '0001-0004', involves: ['P01'], quote: 'q' }] });
    case 'time_of_day': return single({ time_of_day: [{ starts_tp: '0001', time_of_day: 'morning', basis: 'stated', quote: 'q' }] });
    case 'time_graph': return { tp: task.match(/time point: (\d+)/)[1], location: { handle: 'L02', new_place: null, int_ext: 'INT' },
      characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: true, doing: 'talks' }], mentioned: [],
      props: [{ ref: 'lamp', name: 'Lamp', held_by: 'P01' }], wardrobe: [{ who: 'P01', wearing: 'red coat' }], dialogue: [{ speaker: 'P01', line: 'hi' }],
      action: 'She walks.', camera: { shot: 'medium', angle: 'eye level', move: 'static', subject: null }, narrative_voice: 'calm', story_time: 'S1' };
    case 'culture': return { cultures: [{ name: 'c', world: 'n', description: 'd', members: ['P01'], time_points: '0001-0004', quote: 'q' }] };
    case 'mopup_bind': return { merges: [], parents: [] };
    case 'enrich_entity': return { id: 'P01', count: 1, identity: Object.fromEntries(['gender', 'age', 'build', 'height', 'face', 'hair', 'skin', 'eyes', 'marks', 'voice'].map(k => [k, V])),
      wardrobe: [{ state: 'coat', occasion: 'daily', starts_tp: '0001', cause: 'start', headwear: V, top: V, bottoms: V, footwear: V, carried: [], condition: 'new' }] };
    case 'enrich_prop': return { id: 'prop.lamp', look: V, owner: 'P01', states: [] };
    case 'enrich_building': return { id: 'L01', facing: 'north', door_plan: [], exterior: null, main_space: null, rooms: [] };
    case 'l5_story': return singleBack({ goals: [item({ who: 'P01', want: 'w' })], conflicts: [item({ sides: 's', over: 'o' })], arcs: [item({ who: 'P01', start: 'a', turn: 'b', turn_tp: '0002', end: 'c' })], plot: [item({ beat: 'b', summary: 's' })] });
    case 'l5_frame': return singleBack({ perspective: [item({ whose: 'w', how: 'h' })], narrator: [item({ who: 'P01', mode: 'm' })], relationships: [item({ a: 'P01', b: 'L02', bond: 'b', change: 'c' })], motifs: [item({ what: 'w', meaning: 'm' })],
      factions: [item({ members: ['P01'], aim: 'a' })], narratives: [item({ thread: 't', summary: 's' })], information: [item({ what: 'w', learned_by: 'P01', from: 'f' })] });
    case 'l5_interior': return singleBack({ character_interior: [item({ who: 'P01', backstory: 'b', hides: 'h', believes: 'b', fears: 'f' })] });
    case 'l6_pre_storyboard': return singleBack({ color: [item({ palette: ['red'], where: 'w' })], sound: [item({ effects: 'e', music: 'm' })], ambience: [item({ place: 'L02', tone: 't' })], progression: [item({ movement: 'm', change: 'c' })] });
    case 'staging': {
      const [a, b] = task.match(/board (\d+)-?(\d+)?/).slice(1).map(Number);
      return { frames: Array.from({ length: (b || a) - a + 1 }, (_, i) => ({ tp: pad(a + i), place: 'L02', faces: '000', shot: 'medium', angle: 'eye level', why: 'w',
        visible: [{ id: 'P01', screen: 'left', depth: 'mid', facing: 'f', posture: 'p' }], props: ['lamp'], background: 'bg', look: { color: 'c', sound: 's', ambience: 'a' } })) };
    }
    default: throw new Error('fake has no answer for ' + t);
  }
};

const fakeModel = log => async args => { log.push(args); return { text: JSON.stringify(answer(args.prompt)), input: 2000, output: 200, cached: 1500 }; };
const isBack = c => /^hybrid_w(3|4|4b|5)_/.test(c.callType);

async function poll(ctx, user, run) {
  await settled(run);
  return callTool(ctx, user, 'story_atom_run', { run });
}

test('real hybrid chain through the tools: build, read tools, forced enrichment reruns back waves only', async () => {
  const store = createMemoryStore(), log = [];
  const user = (await createUser(store, { name: 'E2E' })).id;
  const config = { build: 'hybrid', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5, callModel: fakeModel(log) };
  const ctx = { store, deps: { pregraphConfig: config } };

  // ingest ~40 time points through the tool path
  const start = await callTool(ctx, user, 'story_atom_start', { name: 'Julie start', text: SCRIPT.slice(0, 4200) });
  const ingest = await poll(ctx, user, start.run);
  assert.equal(ingest.status, 'done', JSON.stringify(ingest.error ?? null));
  const project_id = start.project_id;
  const tps = (await store.list('sa_time_points', { project_id })).sort((a, b) => a.order - b.order);
  assert.ok(tps.length >= 30 && tps.length <= 60, 'time points: ' + tps.length);

  // build
  const started = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
  assert.equal(started.kind, 'pregraph_build');
  const done = await poll(ctx, user, started.run);
  assert.equal(done.status, 'done', JSON.stringify(done.error ?? null));
  assert.equal(done.graph_status, 'satisfied');
  assert.equal(done.result.build, 'hybrid');
  assert.equal(done.result.failed, 0, JSON.stringify(done.result.failed_calls));
  assert.equal(done.result.time_points, tps.length);
  assert.ok(done.result.calls > tps.length);
  assert.ok((await callTool(ctx, user, 'story_atom_next', { project_id })).done);
  assert.equal((await store.list('sa_provider_tasks', { project_id })).filter(r => r.state !== 'succeeded').length, 0);

  // read tools return people, places, wardrobe, staging
  const cards = await callTool(ctx, user, 'story_atom_graph', { project_id, mode: 'cards' });
  assert.ok(JSON.stringify(cards).includes('Anna'), 'the roster person is in the cards');
  const nodes = await store.list('sa_nodes', { project_id });
  assert.ok(new Set(nodes.map(n => n.kind)).size >= 30, 'kinds written: ' + [...new Set(nodes.map(n => n.kind))].join(','));
  const person = nodes.find(n => n.kind === 'characters');
  assert.ok(person, 'a character node exists');
  const node = await callTool(ctx, user, 'story_atom_node', { project_id, node: person.id });
  assert.ok(JSON.stringify(node).includes('Anna'));
  const win = await callTool(ctx, user, 'story_atom_window', { project_id, from: tps[0].id, to: tps[7].id });
  const w = JSON.stringify(win);
  assert.ok(w.includes('Anna'), 'window: people');
  assert.ok(/House|Kitchen/.test(w), 'window: places');
  assert.ok(/red coat|coat/.test(w), 'window: wardrobe');
  assert.ok(/staging|screen|posture/.test(w), 'window: staging');

  // forced enrichment: front waves are receipts, back waves are new calls
  const before = log.length;
  const en = await callTool(ctx, user, 'story_atom_enrich_start', { project_id, force: true });
  const enDone = await poll(ctx, user, en.run);
  assert.equal(enDone.status, 'done', JSON.stringify(enDone.error ?? null));
  assert.equal(enDone.result.enrichment.mode, 'hybrid');
  assert.equal(enDone.result.enrichment.front_calls, 0, 'front waves are receipts');
  assert.equal(enDone.result.enrichment.failed_calls, 0);
  const rerun = log.slice(before);
  assert.ok(rerun.length > 0);
  assert.ok(rerun.every(isBack), 'only back waves call again: ' + [...new Set(rerun.map(c => c.callType))].join(','));
  assert.equal(enDone.result.enrichment.calls, rerun.length);
  assert.deepEqual(Object.keys(enDone.result.enrichment.kinds), KINDS);
});
