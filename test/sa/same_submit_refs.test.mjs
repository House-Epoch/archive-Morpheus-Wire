// Same-submit references: a node written earlier in one submit can be referenced by exact name in that submit,
// because the agent cannot know its code-built id until the next job. Found live on a 431-time-point story where
// every first-mention time point was rejected ("location must be an existing locations node").
import test from 'node:test';
import assert from 'node:assert/strict';
import { issueJob, submitJob, changeGraph } from '../../service/sa/pass.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const tpRow = async (store, project_id, id) => (await store.list('sa_time_points', { project_id, id }))[0];

test('first extract job: time points reference same-submit nodes by exact name', async () => {
  const { store, project_id } = await projectWithTimePoints(3);
  const job = await issueJob(store, project_id);
  const r = await submitJob(store, { project_id, job: job.job, forms: {
    characters: [{ name: 'Mei', time_points: [job.source.match(/time_point_\d+/)[0]] }],
    locations: [{ name: 'Lu Xian Pavilion', time_points: ['time_point_0001'] }],
    props: [{ name: 'Lanterns of the Lu Xian Pavilion', time_points: ['time_point_0001'] }],
    time_point: [{ time_point: 'time_point_0001', location: 'Lu Xian Pavilion', cast: ['Mei'], props: ['lanterns of the lu xian pavilion'], action: 'Lanterns burn.', dialogue: [] }],
  } });
  assert.equal(r.accepted, true);
  assert.deepEqual(r.rejected, []);
  const row = await tpRow(store, project_id, 'time_point_0001');
  assert.equal(row.location, 'location_lu_xian_pavilion');
  assert.deepEqual(row.cast, ['character_mei']);
  assert.deepEqual(row.props, ['prop_lanterns_of_the_lu_xian_pavilion']);
});

test('ids still work, unknown names are kept as text', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await changeGraph(store, { project_id, forms: { locations: [{ name: 'Lu Xian Pavilion', time_points: ['time_point_0001'] }] } });
  const ok = await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0001', location: 'location_lu_xian_pavilion' }] } });
  assert.deepEqual(ok.rejected, []);
  const bad = await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0002', location: 'Nowhere House' }] } });
  assert.deepEqual(bad.rejected, []);
  assert.equal((await tpRow(store, project_id, 'time_point_0002')).location ?? null, null);
  assert.deepEqual(bad.results, undefined);
  const notes = (await store.list('sa_nodes', { project_id })).find(n => n.name === 'time_point_0002 notes');
  assert.equal(notes.fields.notes, 'location: Nowhere House');
});

test('a name never resolves to the wrong kind and an ambiguous name is kept as text', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await changeGraph(store, { project_id, forms: {
    characters: [{ name: 'Lin', time_points: ['time_point_0001'] }],
    props: [{ name: 'Lin', time_points: ['time_point_0001'] }],
  } });
  // kind-scoped: "Lin" as a location matches nothing
  const wrongKind = await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0001', location: 'Lin' }] } });
  assert.deepEqual(wrongKind.rejected, []);
  assert.equal((await tpRow(store, project_id, 'time_point_0001')).location ?? null, null);
  // two characters named alike after normalization -> ambiguous
  await changeGraph(store, { project_id, forms: { characters: [{ name: 'lin ', time_points: ['time_point_0002'] }] } });
  const graph = await loadGraph(store, project_id);
  assert.equal([...graph.nodes.values()].filter(n => n.kind === 'characters').length, 2);
  const amb = await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0002', cast: ['Lin'] }] } });
  assert.deepEqual(amb.rejected, []);
  assert.deepEqual((await tpRow(store, project_id, 'time_point_0002')).cast ?? [], []);
  const notes = (await store.list('sa_nodes', { project_id })).find(n => n.name === 'time_point_0002 notes');
  assert.equal(notes.fields.notes, 'cast: ["Lin"]');
});

test('higher-level forms reference lower-level nodes by name in the same submit (wardrobe worn_by, location parent)', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const r = await changeGraph(store, { project_id, forms: {
    characters: [{ name: 'Mei', time_points: ['time_point_0001'] }],
    locations: [{ name: 'Lu Xian Pavilion', time_points: ['time_point_0001'] }, { name: 'Third-floor balcony', parent: 'Lu Xian Pavilion', time_points: ['time_point_0001'] }],
    wardrobe: [{ name: 'Bridal red of the shu long', worn_by: ['Mei'], time_points: ['time_point_0002'] }],
  } });
  assert.deepEqual(r.rejected, []);
  const graph = await loadGraph(store, project_id);
  assert.equal(graph.nodes.get('location_third_floor_balcony').fields.parent, 'location_lu_xian_pavilion');
  assert.deepEqual(graph.nodes.get('wardrobe_bridal_red_of_the_shu_long').fields.worn_by, ['character_mei']);
});

test('loop jobs show window time points only, yet an existing out-of-window time point id is still accepted', async () => {
  const { store, project_id } = await projectWithTimePoints(40);
  const job = await issueJob(store, project_id);
  let r = await submitJob(store, { project_id, job: job.job, forms: { characters: [{ name: 'Mei', time_points: ['time_point_0001', 'time_point_0039'] }] } });
  assert.deepEqual(r.rejected, []);
  while (r.next.stage === 'extract') r = await submitJob(store, { project_id, job: r.next.job, forms: {} });   // the merge runs once every window is in
  assert.deepEqual(r.rejected, []);
  const graph = await loadGraph(store, project_id);
  assert.deepEqual(graph.nodes.get('character_mei').time_points, ['time_point_0001', 'time_point_0039']);
});

test('extract instructions map the frozen prompt attributes onto real form fields', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const job = await issueJob(store, project_id);
  assert.match(job.instructions, /FORM FIELD MAP/);
  assert.match(job.instructions, /"setting" -> interior_exterior/);
  assert.match(job.instructions, /prop "state" \(held \/ sitting\)/);
  // the frozen prompt itself is still verbatim at the head
  assert.match(job.instructions, /^STORY ATOM — TEMPORAL PASS/);
});
