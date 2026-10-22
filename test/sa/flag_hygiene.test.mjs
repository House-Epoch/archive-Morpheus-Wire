// Flag hygiene found on a live 431-time-point run: repaired rejections stayed open (57 stale invalid_form flags),
// optional-field notices stacked per node on every update, and born_from could not name same-submit parents.
import test from 'node:test';
import assert from 'node:assert/strict';
import { changeGraph } from '../../service/sa/pass.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const flagsOf = (store, project_id, kind, status) => store.list('sa_flags', { project_id, kind, ...(status ? { status } : {}) });

test('a repair that covers every rejected field resolves the rejection flag', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const bad = await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0001', location: 'Nowhere', cast: ['Nobody'], action: 'x' }] } });
  assert.equal(bad.rejected.length, 1);
  assert.equal((await flagsOf(store, project_id, 'invalid_form', 'open')).length, 1);
  await changeGraph(store, { project_id, forms: { characters: [{ name: 'Mei', time_points: ['time_point_0001'] }], locations: [{ name: 'Lane', time_points: ['time_point_0001'] }] } });
  const fix = await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0001', location: 'Lane', cast: ['Mei'], action: 'x' }] } });
  assert.deepEqual(fix.rejected, []);
  const flags = await flagsOf(store, project_id, 'invalid_form');
  assert.equal(flags.length, 1);
  assert.equal(flags[0].status, 'resolved');
  assert.ok(flags[0].resolved_at);
});

test('a partial repair leaves the rejection open, and other time points are unaffected', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  for (const tp of ['time_point_0001', 'time_point_0002'])
    await changeGraph(store, { project_id, forms: { time_point: [{ time_point: tp, location: 'Nowhere', cast: ['Nobody'] }] } });
  await changeGraph(store, { project_id, forms: { locations: [{ name: 'Lane', time_points: ['time_point_0001'] }] } });
  await changeGraph(store, { project_id, forms: { time_point: [{ time_point: 'time_point_0001', location: 'Lane' }] } });   // cast not repaired
  const open = await flagsOf(store, project_id, 'invalid_form', 'open');
  assert.deepEqual(open.map(f => f.node).sort(), ['time_point_0001', 'time_point_0002']);
});

test('a node keeps one open optional-field notice: a changed missing set supersedes the older one', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const first = await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lacquered box', time_points: ['time_point_0001'] }] });
  const id = first.written[0].node;
  const node = async () => (await store.list('sa_nodes', { project_id, id }))[0];
  await submitForm(store, { project_id, kind: 'props', entries: [{ node: id, expected_version: (await node()).version, appearance: 'red lacquer' }] });
  await submitForm(store, { project_id, kind: 'props', entries: [{ node: id, expected_version: (await node()).version, description: 'Holds the hidden silver.' }] });
  const open = await flagsOf(store, project_id, 'empty_optional_field', 'open');
  assert.equal(open.filter(f => f.node === id).length, 1);
  assert.doesNotMatch(open.find(f => f.node === id).message, /appearance|description/);
  const all = (await flagsOf(store, project_id, 'empty_optional_field')).filter(f => f.node === id);
  assert.equal(all.filter(f => f.status === 'resolved').length, 2);   // history kept, not deleted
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
