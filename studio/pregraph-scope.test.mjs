import test from 'node:test';
import assert from 'node:assert/strict';
import { CONFIG, rangeIn, runPregraph } from './pregraph.mjs';

// add-source (W12): a scoped pre-graph gives the scope's time points their place. At extract, Stage 1 writes it through the job
// (scoped). Not at extract (a point inserted between existing ones), the place is read from each point's own text and written
// through story_atom_change with the time point form. An unscoped run makes the same calls as before.
const sc = x => ({ structuredContent: x });
const isStage1 = a => /^Go through|STORY ATOM SCHEMA - TIME GRAPH/.test(a.system);
const READS = ['story_atom_projects', 'story_atom_source', 'story_atom_graph', 'story_atom_change'];

// A project with two existing time points around the new ones (time_point_0151_01 and _02, as Story Atom ids them after an insert).
const POINTS = [
  { time_point: 'time_point_0150', order: 150, text: 'text of 0150' },
  { time_point: 'time_point_0151', order: 151, text: 'text of 0151' },
  { time_point: 'time_point_0151_01', order: 151.1666, text: 'text of 0151_01' },
  { time_point: 'time_point_0151_02', order: 151.3333, text: 'text of 0151_02' },
  { time_point: 'time_point_0152', order: 152, text: 'text of 0152' },
];
const SCOPE = new Set(['time_point_0151_01', 'time_point_0151_02']);

function fakeProject(job, { nodes = [], changeReply = null } = {}) {
  const names = [], submits = [], changes = [], reads = [];
  let served = false;
  const client = { call: async (name, a) => {
    names.push(name);
    if (name === 'story_atom_next') return sc(served && submits.length ? { stage: 'repair', forms: {}, validation: { problems: [] } } : job);
    if (name === 'story_atom_source') { reads.push(a.time_points); return sc({ source: POINTS.filter(p => a.time_points.includes(p.time_point)) }); }
    if (name === 'story_atom_graph') return sc({ project_id: 'project_p', time_points: [], nodes, parents: {}, semantic: [] });
    if (name === 'story_atom_change') {
      changes.push(a);
      if (changeReply) return changeReply;
      return sc({ written: 1, rejected: [], rejected_kinds: [] });
    }
    if (name === 'story_atom_submit') { submits.push(a); served = true; return sc({ accepted: true, last_submit: { written: 1, rejected_total: 0 } }); }
    throw new Error('unexpected ' + name);
  } };
  return { client, names, submits, changes, reads };
}

const SCOPED_JOB = {
  stage: 'extract', job: 'extract_scope', time_points: 'time_point_0151_01..time_point_0151_02', instructions: 'extract it',
  forms: { locations: { fields: { name: {} }, known_nodes: [] }, time_point: { fields: { time_point: {} } } },
};
// The job a project gets for a point inserted between existing ones: past extract, no window, no source text.
const REHYDRATE_JOB = { stage: 'rehydrate', job: 'rehydrate', time_points: 'whole story', instructions: 'x', forms: {} };

// Stage 1 answers: `answerFor(prompt)` gives the reply for the call's prompt (the points it carries).
function configWith(calls, answerFor = () => ({ locations: ['Shop'], time_of_day: 'afternoon' })) {
  return { ...CONFIG, stage2Mode: 'binding', replicateToken: 'k', provider: 'replicate', parallel: 8, stage1Batch: 1, callModel: async a => {
    calls.push(a);
    if (!isStage1(a)) throw new Error('unexpected model call outside Stage 1');
    return { text: JSON.stringify(answerFor(a.prompt)), input: 10, output: 5 };
  } };
}
// Only the first new point has a place in its text.
const oneHasPlace = prompt => (prompt.includes('text of 0151_01') ? { locations: ['Shop'] } : { locations: [] });

test('rangeIn reads a suffixed range against the scope ids in story order; anything unread covers nothing', () => {
  const order = ['time_point_0150', 'time_point_0151_01', 'time_point_0151_02', 'time_point_0152'];
  assert.deepEqual(rangeIn('time_point_0151_01..time_point_0151_02', order), ['time_point_0151_01', 'time_point_0151_02']);
  assert.deepEqual(rangeIn('time_point_0151_01..time_point_0151_01', order), ['time_point_0151_01']);
  assert.deepEqual(rangeIn('time_point_0999..time_point_1000', order), [], 'an unknown range covers nothing');
  assert.deepEqual(rangeIn('time_point_0152..time_point_0151_01', order), [], 'a reversed range covers nothing');
  assert.deepEqual(rangeIn('whole story', order), [], 'no range covers nothing');
});

test('scoped run at extract: Stage 1 reads and calls only the scope time points, and writes their location through the job', async () => {
  const { client, names, submits } = fakeProject(SCOPED_JOB);
  const calls = [];
  const rows = [];
  const r = await runPregraph({ client, project: 'project_p', record: e => rows.push(e), config: configWith(calls), scope: SCOPE, stage1Only: true });
  assert.equal(r.stage1_done, true);
  assert.equal(r.blocked, undefined);
  assert.equal(names.includes('story_atom_projects'), false, 'the whole project is not counted in a scoped run');
  const s1 = calls.filter(isStage1);
  assert.equal(s1.length, 2);
  assert.ok(s1.some(c => c.prompt.includes('text of 0151_01')) && s1.some(c => c.prompt.includes('text of 0151_02')));
  assert.ok(s1.every(c => !/text of 015[02]\b|text of 0151\b/.test(c.prompt)), 'no neighbour is sent to Stage 1');
  assert.equal(submits.length, 1);
  assert.equal(submits[0].job, 'extract_scope');
  assert.deepEqual(submits[0].forms.time_point.filter(e => e.location).map(e => [e.time_point, e.location]), [['time_point_0151_01', 'Shop'], ['time_point_0151_02', 'Shop']]);
  assert.ok(rows.some(x => x.kind === 'stage1_submit' && x.job === 'extract_scope'));
});

test('scoped run at extract: a job whose range is not the scope covers nothing and is blocked before any submit', async () => {
  const job = { ...SCOPED_JOB, job: 'extract_other', time_points: 'time_point_0999..time_point_1000' };
  const { client, submits } = fakeProject(job);
  const r = await runPregraph({ client, project: 'project_p', config: configWith([]), scope: SCOPE, stage1Only: true });
  assert.equal(r.blocked, true);
  assert.match(r.reason, /unknown time points/);
  assert.equal(submits.length, 0, 'nothing is written');
});

test('scoped run not at extract: the place is read from each point’s own text and written as location through story_atom_change, for the scope only', async () => {
  const { client, names, submits, changes, reads } = fakeProject(REHYDRATE_JOB);
  const calls = [];
  const r = await runPregraph({ client, project: 'project_p', config: configWith(calls, oneHasPlace), scope: SCOPE, stage1Only: true });
  assert.equal(r.stage1_done, true);
  assert.deepEqual(r.place, { placed: 1, unplaced: 1, failed: 0, written: 1 });
  // Read: the scope ids only, and Stage 1 is called for the scope points only.
  assert.deepEqual(reads, [['time_point_0151_01', 'time_point_0151_02']]);
  assert.equal(calls.filter(isStage1).length, 2);
  // Write: one story_atom_change, the time point form with location only; no job submit.
  assert.equal(changes.length, 1);
  assert.deepEqual(changes[0].forms.time_point, [{ time_point: 'time_point_0151_01', location: 'Shop' }]);
  assert.deepEqual(changes[0].forms.locations, [{ name: 'Shop', time_points: ['time_point_0151_01'] }], 'a new place is a location node in the same change');
  assert.equal(JSON.stringify(changes).includes('time_of_day'), false, 'only location is written here');
  assert.equal(submits.length, 0);
  assert.equal(names.includes('story_atom_submit'), false);
});

test('a point whose text names no place stays null: nothing is written for it, and no neighbour place is copied', async () => {
  const { client, changes } = fakeProject(REHYDRATE_JOB);
  await runPregraph({ client, project: 'project_p', config: configWith([], oneHasPlace), scope: SCOPE, stage1Only: true });
  assert.equal(JSON.stringify(changes).includes('time_point_0151_02'), false, 'the point without a place is not in the write');
});

test('a place that is already a location node is referenced by its name, not created again', async () => {
  const nodes = [{ id: 'location_shop', kind: 'locations', name: 'Shop', time_points: [] }];
  const { client, changes } = fakeProject(REHYDRATE_JOB, { nodes });
  await runPregraph({ client, project: 'project_p', config: configWith([], oneHasPlace), scope: SCOPE, stage1Only: true });
  assert.equal(changes.length, 1);
  assert.equal(changes[0].forms.locations, undefined, 'no new location node');
  assert.deepEqual(changes[0].forms.time_point, [{ time_point: 'time_point_0151_01', location: 'Shop' }]);
});

test('a Stage 1 call that fails leaves its points unplaced and counted as failed', async () => {
  const { client, changes } = fakeProject(REHYDRATE_JOB);
  const calls = [];
  const config = configWith(calls, oneHasPlace);
  const ask = config.callModel;
  config.callModel = async a => (a.prompt.includes('text of 0151_02') ? Promise.reject(new Error('boom')) : ask(a));
  const r = await runPregraph({ client, project: 'project_p', config, scope: SCOPE, stage1Only: true });
  assert.deepEqual(r.place, { placed: 1, unplaced: 1, failed: 1, written: 1 });
  assert.equal(JSON.stringify(changes).includes('time_point_0151_02'), false);
});

test('a refused place write blocks the run before Binding, with the reason', async () => {
  const { client } = fakeProject(REHYDRATE_JOB, { changeReply: { isError: true, content: [{ type: 'text', text: 'refused by the graph' }] } });
  const r = await runPregraph({ client, project: 'project_p', config: configWith([], oneHasPlace), scope: SCOPE, stage1Only: true });
  assert.equal(r.blocked, true);
  assert.match(r.reason, /place write refused: refused by the graph/);
});

test('unscoped run not at extract: no place reading and no read or write of the graph (the same calls as before)', async () => {
  const { client, names, changes } = fakeProject(REHYDRATE_JOB);
  const calls = [];
  const r = await runPregraph({ client, project: 'project_p', config: configWith(calls), stage1Only: true });
  assert.equal(r.stage1_done, true);
  assert.equal(r.place, undefined);
  assert.equal(calls.length, 0, 'no Stage 1 call');
  assert.equal(changes.length, 0);
  assert.equal(names.some(n => READS.includes(n)), false, 'no project count, source, graph or change read or write');
});
