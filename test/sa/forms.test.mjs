import test from 'node:test';
import assert from 'node:assert/strict';
import { buildForm, allForms, submitForm } from '../../service/sa/forms.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { nodeVersions } from '../../service/sa/nodes.mjs';
import { openFlags, answerFlag } from '../../service/sa/flags.mjs';
import { markLivingStageComplete } from '../../service/sa/projects.mjs';
import { KINDS } from '../../service/sa/level_dag.mjs';
import { isId } from '../../service/sa/ids.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

test('every one of the 40 kinds has a form with born_from, time points and no id field', () => {
  const forms = allForms(null);
  assert.equal(Object.keys(forms).length, 40);
  for (const k of KINDS) {
    const f = forms[k];
    assert.ok(f.fields.born_from && f.fields.time_points && f.fields.name.required, k);
    assert.equal(f.fields.id, undefined);
    for (const [name, spec] of Object.entries(f.fields)) assert.ok(spec.description, `${k}.${name} needs a glossary line`);
  }
  assert.equal(forms.genre.fields.time_points.required, false);
  assert.equal(forms.characters.fields.time_points.required, true);
  assert.deepEqual(forms.locations.fields.interior_exterior.enum, ['interior', 'exterior']);
  assert.deepEqual(forms.factions.fields.basis.enum, ['workplace', 'uniform', 'allegiance', 'family', 'other']);
  assert.deepEqual(forms.arcs.fields.born_from.parent_kinds, ['characters', 'narratives']);
});

test('form options come from the project graph: parents of allowed kinds and time points', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan Mercer', time_points: ['time_point_0001'] }] });
  await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: ['time_point_0002'] }] });
  const form = buildForm('goals', await loadGraph(store, project_id));
  assert.deepEqual(form.fields.born_from.options, ['character_evan_mercer']);
  assert.deepEqual(form.fields.time_points.options, ['time_point_0001', 'time_point_0002']);
  const chars = buildForm('characters', await loadGraph(store, project_id));
  assert.deepEqual(chars.known_nodes, [{ node: 'character_evan_mercer', name: 'Evan Mercer', version: 1 }]);
});

test('code builds ids from names; the agent cannot supply one', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const r = await submitForm(store, { project_id, kind: 'characters', entries: [
    { name: 'Evan Mercer', appearance: '32, black hair', marks: ['scar over left eye'], time_points: ['time_point_0001'], description: 'A bartender.', confidence: 0.9 },
    { name: 'Évan  Mercer!', time_points: ['time_point_0002'] },
    { id: 'chr_evan', name: 'Evan', time_points: ['time_point_0001'] },
  ] });
  assert.deepEqual(r.written.map(w => w.node), ['character_evan_mercer', 'character_evan_mercer_2']);
  assert.ok(r.written.every(w => isId(w.node)));
  assert.equal(r.rejected.length, 1);
  assert.match(r.rejected[0].problems[0].message, /id is built by code/);
  const node = await store.get('sa_nodes', { project_id, id: 'character_evan_mercer' });
  assert.equal(node.level, 4);
  assert.deepEqual(node.fields, { appearance: '32, black hair', marks: ['scar over left eye'] });
});

test('form mismatches are rejected and flagged; other entries in the batch still write', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const r = await submitForm(store, { project_id, kind: 'locations', entries: [
    { name: 'Last Light Bar', interior_exterior: 'outdoors', time_points: ['time_point_0001'] },
    { name: 'Last Light Bar', interior_exterior: 'interior', confidence: 3, time_points: ['time_point_0001'] },
    { name: 'Last Light Bar', interior_exterior: 'interior', parent: 'location_nowhere', time_points: ['time_point_0001'] },
    { name: 'Last Light Bar', interior_exterior: 'interior', mood: 'dark', time_points: ['time_point_0001'] },
    { name: 'Last Light Bar', interior_exterior: 'interior', time_points: ['time_point_0001'] },
  ] });
  assert.equal(r.rejected.length, 4);
  assert.deepEqual(r.written.map(w => w.node), ['location_last_light_bar']);
  const flags = await openFlags(store, project_id);
  assert.equal(flags.filter(f => f.kind === 'invalid_form').length, 4);
  assert.ok(flags.every(f => /^flag_\d{6}$/.test(f.id)));
});

test('validator rejections raise one flag each: disallowed edge, missing time point link', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await submitForm(store, { project_id, kind: 'goals', entries: [] });
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', time_points: ['time_point_0001'] }] });
  const r = await submitForm(store, { project_id, kind: 'tone', entries: [
    { name: 'Bleak', born_from: ['character_evan'], time_points: ['time_point_0001'] },
    { name: 'Bleak', born_from: [] },
  ] });
  assert.equal(r.written.length, 0);
  assert.deepEqual(r.rejected.map(x => x.problems.map(p => p.kind)), [['disallowed_born_from'], ['missing_time_point_link']]);
  const kinds = (await openFlags(store, project_id)).map(f => f.kind);
  assert.ok(kinds.includes('disallowed_born_from') && kinds.includes('missing_time_point_link'));
  assert.equal(await store.get('sa_nodes', { project_id, id: 'tone_bleak' }), null);
});

test('pending born_from resolves when the parent is written; after the living stage pending is still accepted', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const tone = await submitForm(store, { project_id, kind: 'tone', entries: [{ name: 'Bleak', born_from: ['genre_noir'], time_points: ['time_point_0001'] }] });
  assert.deepEqual(tone.written[0].pending_born_from, ['genre_noir']);
  assert.equal((await store.list('sa_edges', { project_id, status: 'pending' })).length, 1);
  await submitForm(store, { project_id, kind: 'genre', entries: [{ name: 'Noir' }] });
  const edges = await store.list('sa_edges', { project_id });
  assert.deepEqual(edges.map(e => [e.child_id, e.parent_id, e.status, e.parent_kind]), [['tone_bleak', 'genre_noir', 'resolved', 'genre']]);

  await markLivingStageComplete(store, project_id);
  const late = await submitForm(store, { project_id, kind: 'tone', entries: [
    { name: 'Wry', born_from: ['theme_lost_trust'], time_points: ['time_point_0002'] },
    { name: 'Dry', time_points: ['time_point_0002'] },
  ] });
  assert.deepEqual(late.rejected, []);
  assert.equal(late.written.length, 2);   // missing parents are never rejected, even after the living stage
});

test('empty optional fields write the node and raise a flag (never a failed write)', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const r = await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: ['time_point_0001'] }] });
  assert.equal(r.written.length, 1);
  const flags = await openFlags(store, project_id);
  assert.equal(flags.length, 1);
  assert.equal(flags[0].kind, 'empty_optional_field');
  assert.equal(flags[0].node, 'prop_lighter');
  assert.match(flags[0].message, /description, confidence, appearance, owner/);
});

test('first write wins via node version; the losing write is rejected with a flag; versions are kept', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', appearance: 'black hair', time_points: ['time_point_0001'] }] });
  const first = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', expected_version: 1, appearance: 'red hair' }] });
  assert.deepEqual(first.written.map(w => [w.node, w.version, w.created]), [['character_evan', 2, false]]);
  const second = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', expected_version: 1, appearance: 'blond hair' }] });
  assert.equal(second.written.length, 0);
  assert.equal(second.rejected[0].problems[0].kind, 'write_conflict');
  assert.match(second.rejected[0].problems[0].message, /current version is 2/);
  const node = await store.get('sa_nodes', { project_id, id: 'character_evan' });
  assert.equal(node.fields.appearance, 'red hair');
  assert.equal(node.name, 'Evan');
  assert.deepEqual((await nodeVersions(store, project_id, 'character_evan')).map(v => [v.version, v.data.fields.appearance]), [[1, 'black hair'], [2, 'red hair']]);
  assert.ok((await openFlags(store, project_id)).some(f => f.kind === 'write_conflict' && f.node === 'character_evan'));
});

test('updates need a known node of the same kind and an expected_version', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', time_points: ['time_point_0001'] }] });
  const r = await submitForm(store, { project_id, kind: 'props', entries: [
    { node: 'character_evan', expected_version: 1, appearance: 'x' },
    { node: 'prop_ghost', expected_version: 1 },
  ] });
  assert.equal(r.rejected.length, 2);
  const r2 = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', appearance: 'x' }] });
  assert.match(r2.rejected[0].problems[0].message, /expected_version is required/);
});

test('flag form: YES resolves, NO dismisses; answered flags leave the bucket', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: ['time_point_0001'] }, { name: 'Cup', time_points: ['time_point_0001'] }] });
  const [a, b] = await openFlags(store, project_id);
  assert.equal((await answerFlag(store, project_id, a.id, 'yes')).status, 'resolved');
  assert.equal((await answerFlag(store, project_id, b.id, 'no')).status, 'dismissed');
  assert.deepEqual(await openFlags(store, project_id), []);
  await assert.rejects(answerFlag(store, project_id, b.id, 'yes'), /NO_SUCH_OPEN_FLAG/);
  await assert.rejects(answerFlag(store, project_id, b.id, 'maybe'), /FLAG_ANSWER_YES_OR_NO/);
});

test('kind-specific reference fields: wardrobe worn_by, faction members, relationship from/to, location parent', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const at = ['time_point_0001'];
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', time_points: at }, { name: 'Julie', time_points: at }] });
  await submitForm(store, { project_id, kind: 'locations', entries: [{ name: 'Bar', interior_exterior: 'interior', time_points: at }] });
  const r = await Promise.all([
    submitForm(store, { project_id, kind: 'wardrobe', entries: [{ name: 'Red jacket', worn_by: ['character_evan', 'character_julie'], born_from: ['character_evan'], time_points: at }] }),
    submitForm(store, { project_id, kind: 'factions', entries: [{ name: 'Bar staff', members: ['character_evan'], basis: 'workplace', time_points: at }] }),
    submitForm(store, { project_id, kind: 'relationships', entries: [{ name: 'Siblings', from: 'character_evan', to: 'character_julie', type: 'brother and sister', time_points: at }] }),
    submitForm(store, { project_id, kind: 'locations', entries: [{ name: 'Bar top', parent: 'location_bar', time_points: at }] }),
  ]);
  assert.deepEqual(r.map(x => x.written.length), [1, 1, 1, 1]);
  assert.deepEqual((await store.get('sa_nodes', { project_id, id: 'wardrobe_red_jacket' })).fields.worn_by, ['character_evan', 'character_julie']);
  const bad = await submitForm(store, { project_id, kind: 'wardrobe', entries: [{ name: 'Hat', worn_by: ['location_bar'], time_points: at }] });
  assert.match(bad.rejected[0].problems[0].message, /worn_by must list existing characters nodes/);
});

test('13j identity edge: character_evan born_from character_evan_mercer is stored; self and 2-node cycles are refused', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const at = ['time_point_0001'];
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan Mercer', time_points: at }, { name: 'Evan', time_points: at }] });
  const ok = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', expected_version: 1, born_from: ['character_evan_mercer'] }] });
  assert.deepEqual(ok.rejected, []);
  const edges = await store.list('sa_edges', { project_id, child_id: 'character_evan' });
  assert.deepEqual(edges.map(e => [e.parent_id, e.parent_kind, e.status]), [['character_evan_mercer', 'characters', 'resolved']]);
  const cycle = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan_mercer', expected_version: 1, born_from: ['character_evan'] }] });
  assert.equal(cycle.rejected.length, 1);
  assert.match(JSON.stringify(cycle.rejected), /cycle/);
  const self = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan_mercer', expected_version: 1, born_from: ['character_evan_mercer'] }] });
  assert.equal(self.rejected.length, 1);
  assert.match(JSON.stringify(self.rejected), /itself/);
  assert.deepEqual(await store.list('sa_edges', { project_id, child_id: 'character_evan_mercer' }), []);
});
