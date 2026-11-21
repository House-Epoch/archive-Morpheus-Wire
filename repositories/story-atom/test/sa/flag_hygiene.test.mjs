// Flag hygiene found on a live 431-time-point run: repaired rejections stayed open (57 stale invalid_form flags),
// optional-field notices stacked per node on every update, and born_from could not name same-submit parents.
import test from 'node:test';
import assert from 'node:assert/strict';
import { changeGraph } from '../../service/sa/pass.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { noticeCounts } from '../../service/sa/flags.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const tpRow = async (store, project_id, id = 'time_point_0001') => (await store.list('sa_time_points', { project_id, id }))[0];
const flagsOf = (store, project_id, kind, status) => store.list('sa_flags', { project_id, kind, ...(status ? { status } : {}) });

test('an unresolved time point reference is kept as text, raises no rejection flag, and a later repair writes it structured', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const bad = await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0001', location: 'Nowhere', cast: ['Nobody'], action: 'x' }] } });
  assert.deepEqual(bad.rejected, []);
  assert.equal(bad.results, undefined);
  assert.equal((await flagsOf(store, project_id, 'invalid_form')).length, 0);
  const notes = (await store.list('sa_nodes', { project_id })).find(n => n.name === 'time_point_0001 notes');
  assert.equal(notes.fields.notes, ['location: Nowhere', 'cast: ["Nobody"]'].join('\n'));
  assert.equal((await tpRow(store, project_id)).action, 'x');   // the part that fits was written
  await changeGraph(store, { project_id, forms: { characters: [{ name: 'Mei', time_points: ['time_point_0001'] }], locations: [{ name: 'Lane', time_points: ['time_point_0001'] }] } });
  const fix = await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0001', location: 'Lane', cast: ['Mei'], action: 'x' }] } });
  assert.deepEqual(fix.rejected, []);
  const row = await tpRow(store, project_id);
  assert.deepEqual([row.location, row.cast], ['location_lane', ['character_mei']]);
  assert.equal((await flagsOf(store, project_id, 'invalid_form')).length, 0);
});

test('a partial repair writes what fits and keeps the rest as text; other time points are unaffected', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  for (const tp of ['time_point_0001', 'time_point_0002'])
    await changeGraph(store, { project_id, forms: { time_point: [{ time_point: tp, location: 'Nowhere', cast: ['Nobody'] }] } });
  await changeGraph(store, { project_id, forms: { locations: [{ name: 'Lane', time_points: ['time_point_0001'] }] } });
  await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0001', location: 'Lane', cast: ['Nobody'] }] } });   // cast still unknown
  assert.equal((await tpRow(store, project_id)).location, 'location_lane');
  assert.equal((await tpRow(store, project_id, 'time_point_0002')).location ?? null, null);
  assert.equal((await flagsOf(store, project_id, 'invalid_form', 'open')).length, 0);
  const notes = (await store.list('sa_nodes', { project_id })).filter(n => /notes$/.test(n.name)).map(n => [n.name, n.fields.notes]);
  assert.deepEqual(notes, [['time_point_0001 notes', 'location: Nowhere\ncast: ["Nobody"]'], ['time_point_0002 notes', 'location: Nowhere\ncast: ["Nobody"]']]);
});

test('empty optional fields of a node are a counted notice, never a stored flag: filling fields lowers the count', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const first = await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lacquered box', time_points: ['time_point_0001'] }] });
  const id = first.written[0].node;
  const node = async () => (await store.list('sa_nodes', { project_id, id }))[0];
  const fieldsLeft = async () => (await noticeCounts(store, project_id)).empty_optional_field.fields;
  const f0 = await fieldsLeft();
  await submitForm(store, { project_id, kind: 'props', entries: [{ node: id, expected_version: (await node()).version, appearance: 'red lacquer' }] });
  const f1 = await fieldsLeft();
  await submitForm(store, { project_id, kind: 'props', entries: [{ node: id, expected_version: (await node()).version, description: 'Holds the hidden silver.' }] });
  const f2 = await fieldsLeft();
  assert.deepEqual([f1, f2], [f0 - 1, f0 - 2]);
  assert.equal((await flagsOf(store, project_id, 'empty_optional_field')).length, 0);   // no notice row is ever stored
  assert.equal((await flagsOf(store, project_id, 'empty_optional_field', 'open')).length, 0);
  assert.equal((await noticeCounts(store, project_id)).empty_optional_field.nodes, 1);   // the node still has empty fields
});

test('born_from accepts the exact name of an allowed parent written earlier in the same submit', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const r = await changeGraph(store, { project_id, forms: {
    characters: [{ name: 'Min Zhu', time_points: ['time_point_0001'] }],
    wardrobe: [{ name: 'Dark gesi tapestry robes', born_from: ['Min Zhu'], worn_by: ['Min Zhu'], time_points: ['time_point_0001'] }],
  } });
  assert.deepEqual(r.rejected, []);
  const graph = await loadGraph(store, project_id);
  assert.deepEqual(graph.parents.get('wardrobe_dark_gesi_tapestry_robes'), ['character_min_zhu']);
});
