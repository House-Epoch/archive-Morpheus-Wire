import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createProviderTaskLedger } from '../../service/sa/provider_task_ledger.mjs';
import { makeServiceRunner } from '../../service/sa/hybrid/runner.mjs';
import { runHybrid, KINDS, tileTimeOfDay } from '../../service/sa/hybrid/engine.mjs';

const pad = n => String(n).padStart(4, '0');
const N_TP = 12;
const input = (() => {
  const points = Array.from({ length: N_TP }, (_, i) => ({ n: i + 1, id: pad(i + 1), tp_id: 'sa-tp-' + (i + 1), text: 'Anna speaks in the kitchen, moment ' + (i + 1) }));
  return { source_id: 's1', text: points.map(p => p.text).join(' '), points, marked: points.map(p => `[tp${p.id}] ${p.text}`).join(' ') };
})();

// A fake model: answers each task with the smallest valid object of its schema, pointing at one person P01, one building L01
// with one room L02, one lane S1. The task text is the prompt; the schema name is only the shape.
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
    case 'time_graph': return { answers: task.match(/time points: ([\d, ]+)/)[1].split(',').map(s => s.trim()).filter(Boolean).map(tp => ({ tp, location: { handle: 'L02', new_place: null, int_ext: 'INT' },
      characters: [{ handle: 'P01', new_entry: null, kind: 'person', count: 1, on_screen: true, speaks: true, doing: 'talks' }], mentioned: [],
      props: [{ ref: 'lamp', name: 'Lamp', held_by: 'P01' }], wardrobe: [{ who: 'P01', wearing: 'red coat' }], dialogue: [{ speaker: 'P01', line: 'hi' }],
      action: 'She walks.', camera: { shot: 'medium', angle: 'eye level', move: 'static', subject: null }, narrative_voice: 'calm', story_time: 'S1' })) };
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
const fake = (log = []) => async args => { log.push(args); return { text: JSON.stringify(answer(args.prompt)), input: 2000, output: 200, cached: 1500 }; };
const runner = (config, extra = {}) => makeServiceRunner({ config, project_id: 'proj', ...extra });
const BACK = ['w3', 'w4', 'w4b', 'w5', 'compile'];

test('a 12-time-point input comes out with all 40 kinds, and every node has time points and involves', async () => {
  const log = [];
  const g = await runHybrid({ input, runner: runner({ callModel: fake(log) }) });
  assert.equal(g.time_points, N_TP);
  assert.deepEqual(Object.keys(g.kinds), KINDS);
  assert.deepEqual(KINDS.filter(k => !g.kinds[k]), [], 'every kind has at least one node');
  assert.equal(KINDS.length, 40);
  for (const n of g.nodes) {
    assert.ok(n.tp_count > 0 && n.time_points, `${n.kind} ${n.id} has time points`);
    assert.ok(n.involves.length > 0, `${n.kind} ${n.id} involves something`);
  }
  assert.equal(g.people.length, 1);
  assert.equal(g.people[0].id, 'P01');
  assert.equal(g.people[0].tp_count, N_TP);
  assert.deepEqual(g.places.map(p => p.id).sort(), ['L01', 'L02']);
  assert.equal(g.places.find(p => p.id === 'L02').parent, 'L01');
  assert.equal(g.tg.length, N_TP);
  assert.equal(g.tg[0].tp, '0001');
  assert.equal(g.wardrobe_states[0].id, 'P01.w1');
  assert.equal(g.metrics.failed_calls.length, 0);
  const by = t => log.filter(c => c.callType === t).length;
  assert.equal(by('hybrid_w0'), 3);
  assert.equal(by('hybrid_w1_time_graph'), Math.ceil(N_TP / 4), 'W1 batches four time points per call');
  assert.equal(by('hybrid_w1_grouped'), 4);   // grouped_a, grouped_b, grouped_c, time_of_day
  assert.equal(by('hybrid_w2'), 1);   // culture only: no new entries and no same-name rooms, so no mopup pack
  assert.equal(by('hybrid_w3_entity'), 1);
  assert.equal(by('hybrid_w3_building'), 1);
  assert.equal(by('hybrid_w4_l5'), 3);
  assert.equal(by('hybrid_w4b_l6'), 1);
  assert.equal(by('hybrid_w5_staging'), N_TP / 4);
  // front waves read the front instructions, back waves the back instructions, both with the whole marked source
  const sysOf = t => log.find(c => c.callType === t).system;
  assert.ok(sysOf('hybrid_w0').includes(input.marked) && sysOf('hybrid_w3_entity').includes(input.marked));
  assert.notEqual(sysOf('hybrid_w0').split('\n\nSOURCE')[0], sysOf('hybrid_w3_entity').split('\n\nSOURCE')[0]);
  assert.equal(log.find(c => c.callType === 'hybrid_w0').effort, 'medium');
  assert.equal(log.find(c => c.callType === 'hybrid_w1_time_graph').effort, 'low');
  assert.equal(log.find(c => c.callType === 'hybrid_w3_building').effort, 'medium');
  assert.equal(log.find(c => c.callType === 'hybrid_w3_entity').effort, 'medium');
  assert.equal(log.find(c => c.callType === 'hybrid_w4_l5').effort, 'medium');
  assert.equal(log.find(c => c.callType === 'hybrid_w4b_l6').effort, 'medium');
});

test('the ledger makes a second identical run pay for zero new calls', async () => {
  const store = createMemoryStore(), log = [];
  const cfg = () => ({ providerTaskLedger: createProviderTaskLedger({ store, project_id: 'proj' }), callModel: fake(log) });
  const first = await runHybrid({ input, runner: runner(cfg()) });
  const paid = log.length;
  assert.ok(paid > 20);
  const rows = await store.list('sa_provider_tasks', { project_id: 'proj' });
  assert.equal(rows.length, paid);
  assert.ok(rows.every(r => r.state === 'succeeded'));
  const R2 = runner(cfg());
  const second = await runHybrid({ input, runner: R2 });
  assert.equal(log.length, paid, 'no new model call');
  assert.equal(R2.spent(), 0);
  assert.deepEqual(second.kinds, first.kinds);
  assert.equal(second.nodes.length, first.nodes.length);
  assert.equal(second.metrics.failed_calls.length, 0);
});

test('a failed call is null and counted, the run still finishes, and the next run retries only what failed', async () => {
  const store = createMemoryStore(); let calls = 0, failing = true;
  const flaky = async args => {
    calls++;
    if (failing && /time points:.*0005/.test(args.prompt)) throw Object.assign(new Error('The operation was aborted due to timeout'), { transport: true });
    return { text: JSON.stringify(answer(args.prompt)), input: 2000, output: 200, cached: 1500 };
  };
  const mk = () => runner({ providerTaskLedger: createProviderTaskLedger({ store, project_id: 'proj', retryFailed: true }), callModel: flaky });
  const R1 = mk();
  const g1 = await runHybrid({ input, runner: R1 });
  assert.equal(R1.metrics.total.failed, 1);
  assert.equal(g1.metrics.failed_calls[0].job, '0005-0008');
  assert.equal(g1.tg[4].answer, null, 'the failed batch answers nothing; its moments are retried as one batch');
  assert.equal(g1.tg[3].tp, '0004');
  assert.ok(g1.nodes.length > 0, 'the build goes on without that moment');
  const before = calls; failing = false;
  const R2 = mk();
  const g2 = await runHybrid({ input, runner: R2 });
  assert.equal(R2.metrics.total.failed, 0);
  assert.ok(g2.tg[4].answer);
  assert.ok(calls > before, 'the failed moment is called again');
  assert.ok(calls - before < 15, 'the answered calls are receipts, not new calls; got ' + (calls - before));
  assert.equal((await store.list('sa_provider_tasks', { project_id: 'proj' })).filter(r => r.state === 'failed').length, 0);
});

test('from = the front state runs only w3..compile; generation + 1 makes new back calls and reuses nothing', async () => {
  const store = createMemoryStore(), log = [];
  const cfg = () => ({ providerTaskLedger: createProviderTaskLedger({ store, project_id: 'proj' }), callModel: fake(log) });
  const full = await runHybrid({ input, runner: runner(cfg()) });
  const base = log.length;
  const sameGen = await runHybrid({ input, runner: runner(cfg()), from: full.front, waves: BACK });
  assert.equal(log.length, base, 'same generation: back waves are all receipts');
  assert.deepEqual(sameGen.kinds, full.kinds);
  const gen1 = await runHybrid({ input, runner: runner(cfg(), { generation: 1 }), from: full.front, waves: BACK });
  const newCalls = log.slice(base);
  assert.ok(newCalls.length > 0);
  assert.ok(newCalls.every(c => /^hybrid_w(3|4|4b|5)_/.test(c.callType)), 'only back waves call again');
  assert.ok(newCalls.every(c => c.cacheKey.includes('-g1-')));
  assert.deepEqual(gen1.kinds, full.kinds);
  assert.deepEqual(gen1.front, full.front);
});

test('back waves without a front state fail loudly', async () => {
  await assert.rejects(runHybrid({ input, runner: runner({ callModel: fake() }), waves: ['w3'] }), /HYBRID_FRONT_MISSING/);
});

// TASK time_of_day answers with the given change points; every other task gets the normal fake answer
const withTimeOfDay = changes => async args => {
  if (!args.prompt.startsWith('TASK time_of_day')) return fake()(args);
  return { text: JSON.stringify(single({ time_of_day: changes })), input: 2000, output: 200, cached: 1500 };
};
const NUMS = Array.from({ length: N_TP }, (_, i) => i + 1);

test('two time-of-day change points tile 12 time points into exactly 2 runs, and the time_of_day nodes carry those spans', async () => {
  const g = await runHybrid({ input, runner: runner({ callModel: withTimeOfDay([
    { starts_tp: '0001', time_of_day: 'morning', basis: 'stated', quote: 'DAY' },
    { starts_tp: '0007', time_of_day: 'night', basis: 'stated', quote: 'NIGHT' }]) }) });
  assert.deepEqual(NUMS.map(n => g.time_of_day_by_tp[n]), [...Array(6).fill('morning'), ...Array(6).fill('night')]);
  const runs = [];
  for (const n of NUMS) { const v = g.time_of_day_by_tp[n]; if (runs.at(-1)?.v === v) runs.at(-1).n.push(n); else runs.push({ v, n: [n] }); }
  assert.equal(runs.length, 2, 'time of day changes only at the declared points');
  const todNodes = g.nodes.filter(n => n.kind === 'time_of_day');
  assert.deepEqual(todNodes.map(n => [n.id, n.fields.value, n.time_points, n.tp_count]),
    [['time_of_day.morning', 'morning', '0001-0006', 6], ['time_of_day.night', 'night', '0007-0012', 6]]);
  assert.equal(g.kinds.time_of_day, 2);
});

test('tileTimeOfDay: changes are read in story order, the first one also holds before its start, and a change holds until the next', () => {
  const t = tileTimeOfDay([{ starts_tp: '0003', time_of_day: 'Dusk' }, { starts_tp: '0002', time_of_day: 'night' }], [1, 2, 3, 8, 12]);
  assert.deepEqual(t, { 1: 'night', 2: 'night', 3: 'dusk', 8: 'dusk', 12: 'dusk' });
  assert.deepEqual(tileTimeOfDay([], [1, 2]), { 1: null, 2: null }, 'no change points, no time of day');
});
