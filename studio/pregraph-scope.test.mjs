import test from 'node:test';
import assert from 'node:assert/strict';
import { CONFIG, rangeIn, runPregraph } from './pregraph.mjs';

// add-source (W12): a scoped pre-graph runs Stage 1 on the scope's time points only, so the new time points get their place.
// An unscoped run is the same path as before (covered by pregraph.test.mjs).
const sc = x => ({ structuredContent: x });
const isStage1 = a => /^Go through|STORY ATOM SCHEMA - TIME GRAPH/.test(a.system);

// A project with two existing time points around the new ones (time_point_0151_01 and _02, as Story Atom ids them after an insert).
const POINTS = [
  { time_point: 'time_point_0150', order: 150, text: 'text of 0150' },
  { time_point: 'time_point_0151', order: 151, text: 'text of 0151' },
  { time_point: 'time_point_0151_01', order: 151.1666, text: 'text of 0151_01' },
  { time_point: 'time_point_0151_02', order: 151.3333, text: 'text of 0151_02' },
  { time_point: 'time_point_0152', order: 152, text: 'text of 0152' },
];
const SCOPE = new Set(['time_point_0151_01', 'time_point_0151_02']);

function fakeProject(job) {
  const names = [], submits = [];
  let served = false;
  const client = { call: async (name, a) => {
    names.push(name);
    if (name === 'story_atom_next') return sc(served && submits.length ? { stage: 'repair', forms: {}, validation: { problems: [] } } : job);
    if (name === 'story_atom_source') return sc({ source: POINTS.filter(p => a.time_points.includes(p.time_point)) });
    if (name === 'story_atom_submit') { submits.push(a); served = true; return sc({ accepted: true, last_submit: { written: 1, rejected_total: 0 } }); }
    throw new Error('unexpected ' + name);
  } };
  return { client, names, submits };
}

const SCOPED_JOB = {
  stage: 'extract', job: 'extract_scope', time_points: 'time_point_0151_01..time_point_0151_02', instructions: 'extract it',
  forms: { locations: { fields: { name: {} }, known_nodes: [] }, time_point: { fields: { time_point: {} } } },
};

function configWith(calls) {
  return { ...CONFIG, stage2Mode: 'binding', replicateToken: 'k', provider: 'replicate', parallel: 8, stage1Batch: 1, callModel: async a => {
    calls.push(a);
    return { text: JSON.stringify({ locations: ['Shop'], time_of_day: 'afternoon' }), input: 10, output: 5 };
  } };
}

test('rangeIn reads a suffixed range against the scope ids in story order; anything unread covers nothing', () => {
  const order = ['time_point_0150', 'time_point_0151_01', 'time_point_0151_02', 'time_point_0152'];
  assert.deepEqual(rangeIn('time_point_0151_01..time_point_0151_02', order), ['time_point_0151_01', 'time_point_0151_02']);
  assert.deepEqual(rangeIn('time_point_0151_01..time_point_0151_01', order), ['time_point_0151_01']);
  assert.deepEqual(rangeIn('time_point_0999..time_point_1000', order), [], 'an unknown range covers nothing');
  assert.deepEqual(rangeIn('time_point_0152..time_point_0151_01', order), [], 'a reversed range covers nothing');
  assert.deepEqual(rangeIn('whole story', order), [], 'no range covers nothing');
});

test('scoped run: Stage 1 reads and calls only the scope time points, and writes their location', async () => {
  const { client, names, submits } = fakeProject(SCOPED_JOB);
  const calls = [];
  const rows = [];
  const r = await runPregraph({ client, project: 'project_p', record: e => rows.push(e), config: configWith(calls), scope: SCOPE, stage1Only: true });
  assert.equal(r.stage1_done, true);
  assert.equal(r.blocked, undefined);
  // Only the scope is read: no whole-project count, and the source read names the scope ids alone.
  assert.equal(names.includes('story_atom_projects'), false, 'the whole project is not counted in a scoped run');
  // Stage 1 is called once per scope time point, each with its own text, and never for the existing neighbours.
  const s1 = calls.filter(isStage1);
  assert.equal(s1.length, 2);
  assert.ok(s1.some(c => c.prompt.includes('text of 0151_01')) && s1.some(c => c.prompt.includes('text of 0151_02')));
  assert.ok(s1.every(c => !/text of 015[02]\b|text of 0151\b/.test(c.prompt)), 'no neighbour is sent to Stage 1');
  assert.equal(calls.filter(c => !isStage1(c)).length, 0, 'no other model call in Stage 1');
  // The location is written for both new time points, through Story Atom's submit of the job's forms.
  assert.equal(submits.length, 1);
  assert.equal(submits[0].job, 'extract_scope');
  assert.deepEqual(submits[0].forms.time_point.filter(e => e.location).map(e => [e.time_point, e.location]), [['time_point_0151_01', 'Shop'], ['time_point_0151_02', 'Shop']]);
  assert.deepEqual(submits[0].forms.time_point.filter(e => e.time_of_day).map(e => e.time_point), ['time_point_0151_01', 'time_point_0151_02']);
  assert.ok(rows.some(x => x.kind === 'stage1_submit' && x.job === 'extract_scope'));
});

test('scoped run: a job whose range is not the scope covers nothing and is blocked before any submit', async () => {
  const job = { ...SCOPED_JOB, job: 'extract_other', time_points: 'time_point_0999..time_point_1000' };
  const { client, submits } = fakeProject(job);
  const calls = [];
  const r = await runPregraph({ client, project: 'project_p', config: configWith(calls), scope: SCOPE, stage1Only: true });
  assert.equal(r.blocked, true);
  assert.match(r.reason, /unknown time points/);
  assert.equal(submits.length, 0, 'nothing is written');
});

test('scoped run: a job that is not at extract skips Stage 1 (the same gate as an unscoped run)', async () => {
  const job = { stage: 'cleanup', job: 'cleanup_scope', time_points: 'time_point_0151_01..time_point_0151_02', instructions: 'x', forms: {} };
  const { client, names } = fakeProject(job);
  const calls = [];
  const r = await runPregraph({ client, project: 'project_p', config: configWith(calls), scope: SCOPE, stage1Only: true });
  assert.equal(r.stage1_done, true);
  assert.equal(calls.filter(isStage1).length, 0);
  assert.equal(names.includes('story_atom_source'), false);
});
