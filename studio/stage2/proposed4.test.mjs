import test from 'node:test';
import assert from 'node:assert/strict';
import { runProposed4, excerpts, TRANSPORT, timePoints } from './proposed4.mjs';

const TPS = [
  { id: 'tp1', order: 1, text: 'One.' },
  { id: 'tp2', order: 2, text: 'Two.' },
  { id: 'tp3', order: 3, text: 'Three.' },
];

function fakeGraph() {
  const nodes = new Map([
    ['c1', { id: 'c1', kind: 'characters', name: 'Ann', version: 1, time_points: ['tp1', 'tp2'] }],
    ['c2', { id: 'c2', kind: 'characters', name: 'Ben', version: 1, time_points: ['tp3'] }],
    ['p1', { id: 'p1', kind: 'props', name: 'Lamp', version: 1, time_points: ['tp1'] }],
    ['l1', { id: 'l1', kind: 'locations', name: 'Hall', version: 1, time_points: ['tp2'] }],
    ['d1', { id: 'd1', kind: 'dialogue', name: 'Hello', version: 1, time_points: ['tp1'] }],
    ['d2', { id: 'd2', kind: 'dialogue', name: 'Bye', version: 1, time_points: ['tp3'] }],
  ]);
  return { nodes, parents: new Map() };
}

function fakeLib() {
  return {
    pass: {},
    validator: { loadGraph: async () => fakeGraph() },
    forms: { buildForm: () => ({ fields: { time_points: { options: [] } } }) },
    semantics: { buildSemanticForm: () => ({ fields: { relation: { enum: ['spoken_by', 'held_by'] } }, relation_rules: { spoken_by: {} }, known_nodes: [] }) },
    jobOptions: { compactJobOptions: x => x },
  };
}

function fakeStore() {
  const calls = [];
  return {
    calls,
    get: async () => null,
    list: async (table, where, opts) => { calls.push({ table, where, opts }); return TPS.map(t => ({ ...t })); },
  };
}

test('excerpts: 8 time points, max 4 keeps first and last and picks 4', () => {
  const tps = Array.from({ length: 8 }, (_, i) => ({ id: `t${i + 1}`, order: i + 1, text: `x${i + 1}` }));
  const tp = { byId: new Map(tps.map(t => [t.id, t])), byOrder: new Map(tps.map(t => [t.order, t])) };
  const node = { time_points: tps.map(t => t.id) };
  const ex = excerpts(tp, node, { max: 4, radius: 0 });
  assert.equal(ex.length, 4);
  assert.deepEqual(ex.map(x => x.time_points), [['t1'], ['t3'], ['t6'], ['t8']]);
  assert.equal(ex[0].text, 'x1');
  assert.equal(ex[3].text, 'x8');
});

test('excerpts: adjacent ranges merge with radius 1, distant ones do not', () => {
  const tps = [1, 2, 3, 4, 5].map(o => ({ id: `t${o}`, order: o, text: `x${o}` }));
  const tp = { byId: new Map(tps.map(t => [t.id, t])), byOrder: new Map(tps.map(t => [t.order, t])) };
  // picks at orders 1 and 3: ranges [0,2] and [2,4] touch, so one excerpt covering orders 1..4 (order 0 does not exist)
  const merged = excerpts(tp, { time_points: ['t1', 't3'] }, { max: 4, radius: 1 });
  assert.equal(merged.length, 1);
  assert.deepEqual(merged[0].time_points, ['t1', 't2', 't3', 't4']);
  // picks at orders 1 and 5: ranges [0,2] and [4,6] do not touch, two excerpts
  const apart = excerpts(tp, { time_points: ['t1', 't5'] }, { max: 4, radius: 1 });
  assert.equal(apart.length, 2);
});

test('runProposed4: call sequence, job shapes and speakers constraints', async () => {
  const lib = fakeLib();
  const store = fakeStore();
  const calls = [];
  const jobsByCall = [];
  const runRound = async (ctx, passName, round, jobs) => {
    calls.push([passName, round, jobs.length]);
    jobsByCall.push({ passName, round, jobs });
    return { written: 1 };
  };
  const ctx = { project: 'proj-1', config: { stage2Rounds: 2 } };
  const out = await runProposed4(ctx, { lib, store, runRound });

  const count = name => calls.filter(c => c[0] === name).length;
  assert.equal(count('characters'), 3);
  assert.equal(count('props'), 2);
  assert.equal(count('locations'), 2);
  assert.equal(count('relationships'), 2);
  assert.equal(count('speakers'), 2);
  assert.equal(count('foundations'), 2);
  assert.equal(count('l5'), 2);
  for (const c of calls) assert.equal(c[2], 1, `${c[0]} round ${c[1]} has one job`);
  assert.deepEqual(calls.filter(c => c[0] === 'characters').map(c => c[1]), [1, 2, 3]);
  assert.deepEqual(calls.filter(c => c[0] === 'speakers').map(c => c[1]), [1, 2]);

  // time points loaded once per run, keyed to the project
  assert.equal(store.calls.length, 1);
  assert.equal(store.calls[0].table, 'sa_time_points');
  assert.deepEqual(store.calls[0].where, { project_id: 'proj-1' });
  assert.deepEqual(store.calls[0].opts, { order: 'order.asc' });

  // every job: system ends with TRANSPORT, body carries the project id
  for (const { jobs } of jobsByCall) for (const j of jobs) {
    assert.ok(j.system.endsWith(TRANSPORT), `${j.job} system ends with TRANSPORT`);
    assert.equal(j.user.project_id, 'proj-1');
    assert.deepEqual(j.offered, Object.keys(j.user.forms));
  }

  const speakers = jobsByCall.filter(x => x.passName === 'speakers')[0].jobs[0];
  assert.equal(speakers.job, 'speakers_1');
  assert.equal(speakers.system.includes('REFERENCES IN THIS SUBMIT'), false);
  assert.deepEqual(speakers.user.forms.semantic_relation.fields.relation.enum, ['spoken_by']);
  assert.deepEqual(Object.keys(speakers.user.forms.semantic_relation.relation_rules), ['spoken_by']);
  assert.equal(speakers.user.forms.semantic_relation.known_nodes, undefined);

  const characters = jobsByCall.filter(x => x.passName === 'characters')[0].jobs[0];
  assert.equal(characters.system.includes('REFERENCES IN THIS SUBMIT'), true);

  const foundations = jobsByCall.filter(x => x.passName === 'foundations')[0].jobs[0];
  assert.equal(foundations.job, 'whole_foundations');
  assert.equal(foundations.user.forms.time.fields.time_points.options, undefined);

  assert.equal(out.rounds.length, calls.length);
  assert.equal(out.rounds[0].pass, 'characters');
  assert.equal(out.rounds[0].round, 1);
});

test('runProposed4: stage2Rounds sets relationship and speaker rounds, default 2', async () => {
  const calls = [];
  const runRound = async (ctx, passName, round) => { calls.push([passName, round]); return {}; };
  await runProposed4({ project: 'p', config: {} }, { lib: fakeLib(), store: fakeStore(), runRound });
  assert.equal(calls.filter(c => c[0] === 'relationships').length, 2);

  calls.length = 0;
  await runProposed4({ project: 'p', config: { stage2Rounds: 3 } }, { lib: fakeLib(), store: fakeStore(), runRound });
  assert.equal(calls.filter(c => c[0] === 'relationships').length, 3);
  assert.equal(calls.filter(c => c[0] === 'l5').length, 3);
});

test('runProposed4: an aborted signal starts no round', async () => {
  const calls = [];
  const ac = new AbortController();
  ac.abort();
  await runProposed4({ project: 'p', config: {}, signal: ac.signal }, { lib: fakeLib(), store: fakeStore(), runRound: async (c, p) => { calls.push(p); return {}; } });
  assert.equal(calls.length, 0);
});

test('timePoints: indexes by id and by order', async () => {
  const tp = await timePoints(fakeStore(), 'p');
  assert.equal(tp.byId.get('tp2').order, 2);
  assert.equal(tp.byOrder.get(3).id, 'tp3');
});
