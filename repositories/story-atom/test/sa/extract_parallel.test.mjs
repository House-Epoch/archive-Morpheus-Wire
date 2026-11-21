// D-parallel: extract windows of EXTRACT_WINDOW (4) time points are all open at once. Each submit stages its window
// (idempotent), the submit that completes the set merges every window in time point order, and cast/places spanning
// windows end as one node. Progress goes out per window on runEvents.
import test from 'node:test';
import assert from 'node:assert/strict';
import { issueJob, submitJob, currentJob, EXTRACT_WINDOW } from '../../service/sa/pass.mjs';
import { runEvents } from '../../service/sa/runs.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const tp = i => `time_point_${String(i).padStart(4, '0')}`;
// window k (1-based) of a fresh project: its job and the forms one model answer would give
const jobAt = k => `extract_${tp((k - 1) * EXTRACT_WINDOW + 1)}`;
const formsFor = (k, extra = {}) => {
  const first = (k - 1) * EXTRACT_WINDOW + 1;
  return { characters: [{ name: 'Mei', appearance: `look ${k}`, time_points: [tp(first)] }],
    locations: [{ name: 'Lu Xian Pavilion', interior_exterior: 'interior', time_points: [tp(first), tp(first + 1)] }],
    action: [{ name: `beat ${k}`, time_points: [tp(first)] }], ...extra };
};
const snapshot = async (store, project_id) => [...(await loadGraph(store, project_id)).nodes.values()]
  .map(n => ({ id: n.id, kind: n.kind, name: n.name, time_points: n.time_points, fields: n.fields })).sort((a, b) => a.id.localeCompare(b.id));

test('the window default is 4 and the extract job lists every open window', async () => {
  assert.equal(EXTRACT_WINDOW, 4);
  const { store, project_id } = await projectWithTimePoints(10);
  const job = await issueJob(store, project_id);
  assert.equal(job.job, jobAt(1));
  assert.equal(job.time_points, `${tp(1)}..${tp(4)}`);
  assert.deepEqual(job.windows, { size: 4, total: 3, staged: 0, open: [jobAt(1), jobAt(2), jobAt(3)] });
  assert.match(job.instructions, /PARALLEL WINDOWS/);
});

test('windows submitted out of order stage only; the last one merges in time point order and moves on', async () => {
  const { store, project_id } = await projectWithTimePoints(12);
  const r3 = await submitJob(store, { project_id, job: jobAt(3), forms: formsFor(3) });
  assert.deepEqual([r3.accepted, r3.staged, r3.windows], [true, true, { staged: 1, of: 3 }]);
  assert.equal(r3.next.job, jobAt(1));                                   // the first window not staged yet
  assert.equal((await loadGraph(store, project_id)).nodes.size, 0);       // nothing lands before the merge
  const r1 = await submitJob(store, { project_id, job: jobAt(1), forms: formsFor(1) });
  assert.equal(r1.next.job, jobAt(2));
  const r2 = await submitJob(store, { project_id, job: jobAt(2), forms: formsFor(2) });
  assert.deepEqual(r2.windows, { staged: 3, of: 3, merged: 3 });
  assert.deepEqual(r2.rejected, []);
  assert.equal(r2.next.stage, 'cleanup');
  const graph = await loadGraph(store, project_id);
  const mei = [...graph.nodes.values()].filter(n => n.kind === 'characters');
  assert.deepEqual(mei.map(n => n.id), ['character_mei']);               // one node across the three windows
  assert.deepEqual(mei[0].time_points, [tp(1), tp(5), tp(9)]);
  assert.equal(mei[0].fields.appearance, 'look 3');                       // time point order: window 3 writes last
  const places = [...graph.nodes.values()].filter(n => n.kind === 'locations');
  assert.deepEqual(places.map(n => n.id), ['location_lu_xian_pavilion']);
  assert.deepEqual(places[0].time_points, [tp(1), tp(2), tp(5), tp(6), tp(9), tp(10)]);
});

test('the merge is deterministic: any arrival order gives the same graph', async () => {
  const run = async order => {
    const { store, project_id } = await projectWithTimePoints(12);
    for (const k of order) await submitJob(store, { project_id, job: jobAt(k), forms: formsFor(k) });
    return snapshot(store, project_id);
  };
  const a = await run([1, 2, 3]), b = await run([3, 1, 2]), c = await run([2, 3, 1]);
  assert.deepEqual(b, a);
  assert.deepEqual(c, a);
});

test('parallel submits of every window at once commit once each and merge once', async () => {
  const { store, project_id } = await projectWithTimePoints(20);
  const replies = await Promise.all([5, 3, 1, 4, 2].map(k => submitJob(store, { project_id, job: jobAt(k), forms: formsFor(k) })));
  assert.ok(replies.every(r => r.accepted));
  assert.equal(replies.filter(r => r.windows?.merged === 5).length, 1);
  const graph = await loadGraph(store, project_id);
  assert.deepEqual([...graph.nodes.values()].filter(n => n.kind === 'characters').map(n => n.id), ['character_mei']);
  assert.equal([...graph.nodes.values()].filter(n => n.kind === 'action').length, 5);
  assert.equal((await currentJob(store, project_id)).stage, 'cleanup');
});

test('a window resubmit is a no-op before and after the merge', async () => {
  const { store, project_id } = await projectWithTimePoints(8);
  await submitJob(store, { project_id, job: jobAt(1), forms: formsFor(1) });
  const again = await submitJob(store, { project_id, job: jobAt(1), forms: formsFor(1, { props: [{ name: 'Fan', time_points: [tp(1)] }] }) });
  assert.deepEqual([again.accepted, again.already_staged], [true, true]);
  await submitJob(store, { project_id, job: jobAt(2), forms: formsFor(2) });
  const graph = await loadGraph(store, project_id);
  assert.ok(![...graph.nodes.values()].some(n => n.kind === 'props'));    // the first staging wins; the resubmit wrote nothing
  const late = await submitJob(store, { project_id, job: jobAt(1), forms: formsFor(1) });
  assert.deepEqual([late.accepted, late.already_applied, late.last_submit.job], [false, true, jobAt(1)]);
  assert.equal(late.next.stage, 'cleanup');
  assert.deepEqual(await snapshot(store, project_id), await snapshot(store, project_id));
});

test('a job outside the open windows is refused with the current job', async () => {
  const { store, project_id } = await projectWithTimePoints(8);
  const r = await submitJob(store, { project_id, job: `extract_${tp(2)}`, forms: {} });
  assert.equal(r.accepted, false);
  assert.equal(r.next.job, jobAt(1));
});

test('progress streams one event per window staged and merged', async () => {
  const { store, project_id } = await projectWithTimePoints(8);
  const seen = [];
  const on = e => { if (e.type === 'extract-window' && e.project_id === project_id) seen.push(`${e.state}:${e.job ?? ''}`); };
  runEvents.on('update', on);
  try {
    await submitJob(store, { project_id, job: jobAt(2), forms: {} });
    await submitJob(store, { project_id, job: jobAt(1), forms: {} });
  } finally { runEvents.off('update', on); }
  assert.deepEqual(seen, [`staged:${jobAt(2)}`, `staged:${jobAt(1)}`, `merged:${jobAt(1)}`, `merged:${jobAt(2)}`, 'extract_done:']);
});

test('commit-save store (Nik\'s stack): parallel window submits, each in its own transaction, merge once into the base', async () => {
  const { createCommitStore } = await import('../../service/sa/store/commit.mjs');
  const { createMemoryStore } = await import('../../service/sa/store/index.mjs');
  const base = createMemoryStore();
  const store = createCommitStore({ base });
  const { project_id } = await projectWithTimePoints(12, store);
  const replies = await Promise.all([3, 1, 2].map(k => store.transaction(project_id, () => submitJob(store, { project_id, job: jobAt(k), forms: formsFor(k) }))));
  assert.equal(replies.filter(r => r.windows?.merged === 3).length, 1);
  await store.flush();
  const nodes = await base.list('sa_nodes', { project_id });
  assert.deepEqual(nodes.filter(n => n.kind === 'characters').map(n => n.id), ['character_mei']);
  assert.equal((await base.get('sa_projects', { id: project_id })).graph_pass.extract_through, 12);
});

test('bulk: one all_windows submit writes every window once, reconciled, and moves to cleanup', async () => {
  const { store, project_id } = await projectWithTimePoints(12);
  const job = await issueJob(store, project_id);
  const forms = { characters: [{ name: 'Mei', time_points: [tp(1)] }, { name: 'mei', time_points: [tp(9)] }],
    locations: [{ name: 'Lu Xian Pavilion', time_points: [tp(2), tp(6)] }],
    time_point: [{ time_point: tp(1), cast: ['Mei'], location: 'Lu Xian Pavilion' }, { time_point: tp(9), cast: ['Mei'] }] };
  const r = await submitJob(store, { project_id, job: job.job, forms, all_windows: true, name_merge: true });
  assert.deepEqual([r.accepted, r.batch, r.saved, r.progress], [true, true, 12, { done: 12, of: 12 }]);
  assert.deepEqual(r.rejected, []);
  assert.equal(r.next.stage, 'cleanup');
  const graph = await loadGraph(store, project_id);
  const mei = [...graph.nodes.values()].filter(n => n.kind === 'characters');
  assert.deepEqual(mei.map(n => [n.id, n.time_points]), [['character_mei', [tp(1), tp(9)]]]);
  // a lost-answer resubmit of the same bulk is answered from the receipt, never written twice
  const again = await submitJob(store, { project_id, job: job.job, forms, all_windows: true, name_merge: true });
  assert.deepEqual([again.accepted, again.already_applied, again.written], [true, true, 0]);
  assert.equal([...(await loadGraph(store, project_id)).nodes.values()].filter(n => n.kind === 'characters').length, 1);
});

test('all_windows from any open extract job covers every pending time point', async () => {
  const { store, project_id } = await projectWithTimePoints(8);
  const r = await submitJob(store, { project_id, job: jobAt(2), forms: {}, all_windows: true });
  assert.deepEqual([r.batch, r.saved, r.next.stage], [true, 8, 'cleanup']);
});

test('batch save: any set of time points, written at once, visible before the stage ends; the last batch moves the cursor', async () => {
  const { store, project_id } = await projectWithTimePoints(10);
  const job = await issueJob(store, project_id);
  const ann = (...ids) => ({ characters: [{ name: 'Ann', time_points: ids }], time_point: ids.map(id => ({ time_point: id, action: 'act ' + id })) });
  const b1 = await submitJob(store, { project_id, job: job.job, forms: ann(tp(7), tp(3)), batch_time_points: [tp(7), tp(3)] });
  assert.deepEqual([b1.accepted, b1.saved, b1.progress, b1.next.stage], [true, 2, { done: 2, of: 10 }, 'extract']);
  let graph = await loadGraph(store, project_id);
  assert.deepEqual([...graph.nodes.values()].filter(n => n.kind === 'characters').map(n => n.time_points), [[tp(7), tp(3)]], 'batch 1 is in the graph already');
  assert.ok(!b1.next.windows.open.includes(`extract_${tp(3)}`) && b1.next.time_points.startsWith(tp(1)), 'done points leave the open windows');
  // replay of a lost answer: nothing written twice
  const replay = await submitJob(store, { project_id, job: job.job, forms: ann(tp(7), tp(3)), batch_time_points: [tp(7), tp(3)] });
  assert.deepEqual([replay.accepted, replay.already_applied, replay.written], [true, true, 0]);
  const rest = [1, 2, 4, 5, 6, 8, 9, 10].map(tp);
  // the caller references the node batch 1 made by its id (the Studio does this from known_nodes)
  const known = b1.next.forms.characters.known_nodes.find(n => n.name === 'Ann');
  const forms2 = ann(...rest); forms2.characters[0].node = known.node;
  const b2 = await submitJob(store, { project_id, job: b1.next.job, forms: forms2, batch_time_points: rest });
  assert.deepEqual([b2.saved, b2.progress, b2.next.stage], [8, { done: 10, of: 10 }, 'cleanup']);
  graph = await loadGraph(store, project_id);
  const chars = [...graph.nodes.values()].filter(n => n.kind === 'characters');
  assert.deepEqual(chars.map(n => n.id), ['character_ann'], 'a reference by id lands on the node the first batch made');
  const late = await submitJob(store, { project_id, job: job.job, forms: ann(tp(1)), batch_time_points: [tp(1)] });
  assert.deepEqual([late.accepted, late.already_applied, late.written], [true, true, 0]);
});

test('batch save: concurrent batches serialize and every time point is written once', async () => {
  const { store, project_id } = await projectWithTimePoints(9);
  const job = await issueJob(store, project_id);
  const groups = [[1, 2, 3], [4, 5, 6], [7, 8, 9]].map(g => g.map(tp));
  const replies = await Promise.all(groups.map(ids => submitJob(store, { project_id, job: job.job, batch_time_points: ids,
    name_merge: true, forms: { characters: [{ name: 'Ann', time_points: ids }], props: [{ name: 'Fan ' + ids[0], time_points: ids }] } })));
  assert.ok(replies.every(r => r.accepted && r.saved === 3));
  assert.equal(replies.filter(r => r.next.stage === 'cleanup').length, 1);
  const graph = await loadGraph(store, project_id);
  assert.deepEqual([...graph.nodes.values()].filter(n => n.kind === 'characters').map(n => n.time_points.length), [9]);
  assert.equal([...graph.nodes.values()].filter(n => n.kind === 'props').length, 3);
});

test('HOLD: by default a batch never merges by name alone; the same bare name in a later batch is its own node', async () => {
  const { store, project_id } = await projectWithTimePoints(4);
  const job = await issueJob(store, project_id);
  await submitJob(store, { project_id, job: job.job, forms: { characters: [{ name: 'Ann', time_points: [tp(1)] }] }, batch_time_points: [tp(1), tp(2)] });
  await submitJob(store, { project_id, job: job.job, forms: { characters: [{ name: 'Ann', time_points: [tp(3)] }] }, batch_time_points: [tp(3), tp(4)] });
  const ids = [...(await loadGraph(store, project_id)).nodes.values()].filter(n => n.kind === 'characters').map(n => n.id).sort();
  assert.deepEqual(ids, ['character_ann', 'character_ann_2'], 'binding decides on evidence; extract does not fuse by name');
});
