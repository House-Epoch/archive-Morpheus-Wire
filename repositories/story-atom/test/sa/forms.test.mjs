import test from 'node:test';
import assert from 'node:assert/strict';
import { buildForm, allForms, submitForm } from '../../service/sa/forms.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { nodeVersions } from '../../service/sa/nodes.mjs';
import { openFlags, answerFlag, noticeCounts, raiseFlag } from '../../service/sa/flags.mjs';
import { markLivingStageComplete } from '../../service/sa/projects.mjs';
import { KINDS } from '../../service/sa/level_dag.mjs';
import { isId } from '../../service/sa/ids.mjs';
import { readNode, readGraph, find } from '../../service/sa/reads.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

test('every one of the 40 kinds has a form with born_from, time points and no id field', () => {
  const forms = allForms(null);
  assert.equal(Object.keys(forms).length, 40);
  for (const k of KINDS) {
    const f = forms[k];
    assert.ok(f.fields.born_from && f.fields.time_points && f.fields.name && f.fields.notes, k);
    assert.equal(f.fields.notes.type, 'text');
    assert.match(f.fields.notes.description, /anything you understand about this node/);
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
  assert.deepEqual(r.written.map(w => w.node), ['character_evan_mercer', 'character_evan_mercer_2', 'character_evan']);
  assert.ok(r.written.every(w => isId(w.node)));
  assert.deepEqual(r.rejected, []);
  assert.deepEqual(r.written[2].notes_added, ['id: chr_evan']);   // a code-owned field is kept as text, never used as the id
  const node = await store.get('sa_nodes', { project_id, id: 'character_evan_mercer' });
  assert.equal(node.level, 4);
  assert.deepEqual(node.fields, { appearance: '32, black hair', marks: ['scar over left eye'] });
  assert.equal((await store.get('sa_nodes', { project_id, id: 'character_evan' })).fields.notes, 'id: chr_evan');
});

test('form mismatches are stored as notes text; every entry in the batch writes and reads back', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const r = await submitForm(store, { project_id, kind: 'locations', entries: [
    { name: 'Last Light Bar', interior_exterior: 'outdoors', time_points: ['time_point_0001'] },
    { name: 'Last Light Bar', interior_exterior: 'interior', confidence: 3, time_points: ['time_point_0001'] },
    { name: 'Last Light Bar', interior_exterior: 'interior', parent: 'location_nowhere', time_points: ['time_point_0001'] },
    { name: 'Last Light Bar', interior_exterior: 'interior', mood: 'dark', time_points: ['time_point_0001'] },
    { name: 'Last Light Bar', interior_exterior: 'interior', time_points: ['time_point_0001'] },
  ] });
  assert.deepEqual(r.rejected, []);
  assert.equal(r.written.length, 5);
  assert.deepEqual(r.written.map(w => w.notes_added), [['interior_exterior: outdoors'], ['confidence: 3'], ['parent: location_nowhere'], ['mood: dark'], []]);
  assert.equal((await readNode(store, project_id, 'location_last_light_bar')).node.fields.notes, 'interior_exterior: outdoors');
  assert.equal((await readNode(store, project_id, 'location_last_light_bar_2')).node.fields.notes, 'confidence: 3');
  assert.equal((await readNode(store, project_id, 'location_last_light_bar_3')).node.fields.notes, 'parent: location_nowhere');
  assert.equal((await readNode(store, project_id, 'location_last_light_bar_4')).node.fields.notes, 'mood: dark');
  assert.equal((await readNode(store, project_id, 'location_last_light_bar_4')).node.fields.interior_exterior, 'interior');
  const flags = await openFlags(store, project_id);
  assert.equal(flags.filter(f => f.kind === 'invalid_form').length, 0);
  assert.ok(flags.every(f => /^flag_\d{6}$/.test(f.id)));
  // graph read and find see the text
  const graph = await readGraph(store, project_id);
  assert.ok(graph.nodes.some(n => n.fields?.notes === 'mood: dark'));
  assert.equal((await find(store, project_id, { query: 'location_nowhere' })).total, 1);
});

test('validator problems no longer refuse: disallowed edge goes to notes, missing time point link still writes', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await submitForm(store, { project_id, kind: 'goals', entries: [] });
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', time_points: ['time_point_0001'] }] });
  const r = await submitForm(store, { project_id, kind: 'tone', entries: [
    { name: 'Bleak', born_from: ['character_evan'], time_points: ['time_point_0001'] },
    { name: 'Bleak', born_from: [] },
  ] });
  assert.equal(r.written.length, 2);
  assert.deepEqual(r.rejected, []);
  const bleak = await readNode(store, project_id, 'tone_bleak');
  assert.deepEqual(bleak.born_from, []);                       // the disallowed edge was not stored as an edge
  assert.equal(bleak.node.fields.notes, 'born_from: ["character_evan"]');   // it is stored as text
  assert.equal((await readNode(store, project_id, 'tone_bleak_2')).node.name, 'Bleak');
  const kinds = (await openFlags(store, project_id)).map(f => f.kind);
  assert.ok(!kinds.includes('disallowed_born_from') && !kinds.includes('missing_time_point_link') && !kinds.includes('invalid_form'));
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

test('empty optional fields write the node and are counted, not stored as flags (never a failed write)', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const r = await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: ['time_point_0001'] }] });
  assert.equal(r.written.length, 1);
  assert.deepEqual(r.flags, []);
  assert.deepEqual(await openFlags(store, project_id), []);
  assert.deepEqual(await store.list('sa_flags', { project_id, kind: 'empty_optional_field' }), []);
  // the notice is a readiness count: one node, with the four optional fields left empty
  assert.deepEqual((await noticeCounts(store, project_id)).empty_optional_field, { nodes: 1, fields: 4 });
  const counted = await raiseFlag(store, { project_id, kind: 'empty_optional_field', node: 'prop_lighter', message: 'description, confidence, appearance, owner' });
  assert.deepEqual([counted.id, counted.status], [null, 'counted']);
  assert.deepEqual(await openFlags(store, project_id), []);
});

test('a write against a stale or missing expected_version re-reads and lands on the current version; versions are kept', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', appearance: 'black hair', time_points: ['time_point_0001'] }] });
  const first = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', expected_version: 1, appearance: 'red hair' }] });
  assert.deepEqual(first.written.map(w => [w.node, w.version, w.created]), [['character_evan', 2, false]]);
  const second = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', expected_version: 1, appearance: 'blond hair', notes: 'seen twice' }] });
  assert.deepEqual(second.rejected, []);
  assert.deepEqual(second.written.map(w => [w.node, w.version, w.created]), [['character_evan', 3, false]]);
  assert.deepEqual(second.written[0].rebased, { expected_version: 1, current_version: 2 });
  const node = await store.get('sa_nodes', { project_id, id: 'character_evan' });
  assert.equal(node.fields.appearance, 'blond hair');
  assert.equal(node.fields.notes, 'seen twice');
  assert.equal(node.name, 'Evan');
  assert.deepEqual((await nodeVersions(store, project_id, 'character_evan')).map(v => [v.version, v.data.fields.appearance]), [[1, 'black hair'], [2, 'red hair'], [3, 'blond hair']]);
  assert.ok(!(await openFlags(store, project_id)).some(f => f.kind === 'write_conflict'));
});

test('a notes update appends (de-duplicated by line) and never replaces; a missing expected_version still lands', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', notes: 'likes rye\nlimps', time_points: ['time_point_0001'] }] });
  const r = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', notes: 'limps\nowes money', mood: 'tense' }] });
  assert.deepEqual(r.rejected, []);
  assert.equal(r.written[0].version, 2);
  assert.equal((await readNode(store, project_id, 'character_evan')).node.fields.notes, 'likes rye\nlimps\nowes money\nmood: tense');
});

test('a node that does not exist or has another kind is written as a create; an unknown kind lands as a generic node', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', time_points: ['time_point_0001'] }] });
  const r = await submitForm(store, { project_id, kind: 'props', entries: [
    { node: 'character_evan', expected_version: 1, appearance: 'x' },
    { node: 'prop_ghost', expected_version: 1 },
    { node: 'prop_ghost_lantern', appearance: 'rusty' },
  ] });
  assert.deepEqual(r.rejected, []);
  assert.deepEqual(r.written.map(w => w.created), [true, true, true]);
  assert.equal((await readNode(store, project_id, r.written[2].node)).node.name, 'ghost lantern');
  assert.match((await readNode(store, project_id, r.written[0].node)).node.fields.notes, /node: character_evan/);
  const odd = await submitForm(store, { project_id, kind: 'mystery_kind', entries: [{ name: 'Fog', smell: 'salt' }, 'just a sentence', 42] });
  assert.deepEqual(odd.rejected, []);
  assert.equal(odd.written.length, 3);
  const fog = await readNode(store, project_id, odd.written[0].node);
  assert.equal(fog.node.kind, 'information');
  assert.equal(fog.node.name, 'Fog');
  assert.equal(fog.node.fields.notes, 'form: mystery_kind\nsmell: salt');
  assert.equal((await readNode(store, project_id, odd.written[1].node)).node.name, 'just a sentence');
  assert.equal((await find(store, project_id, { query: 'salt' })).total, 1);
});

test('unresolved or wrong-kind references, bad types and non-list entries are stored as text', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const at = ['time_point_0001', 'time_point_9999'];
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan', time_points: ['time_point_0001'] }] });
  const r = await submitForm(store, { project_id, kind: 'props', entries: { name: 'Lighter', owner: 'Nobody Known', time_points: at, confidence: 'high', appearance: 7 } });
  assert.deepEqual(r.rejected, []);
  const n = (await readNode(store, project_id, 'prop_lighter')).node;
  assert.deepEqual(n.time_point_ids, ['time_point_0001']);
  assert.equal(n.fields.notes, ['owner: Nobody Known', 'time_points: ["time_point_9999"]', 'confidence: high', 'appearance: 7'].join('\n'));
});

test('flag form: YES resolves, NO dismisses; answered flags leave the bucket', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: ['time_point_0001'] }, { name: 'Cup', time_points: ['time_point_0001'] }] });
  // empty optional fields are counted, not stored, so the answer flow runs on two stored review flags
  const a = await raiseFlag(store, { project_id, kind: 'review_finding', node: 'prop_lighter', message: 'Check the lighter.' });
  const b = await raiseFlag(store, { project_id, kind: 'review_finding', node: 'prop_cup', message: 'Check the cup.' });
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
  assert.deepEqual(bad.rejected, []);
  assert.equal((await readNode(store, project_id, 'wardrobe_hat')).node.fields.notes, 'worn_by: ["location_bar"]');
});

test('13j identity edge: character_evan born_from character_evan_mercer is stored; self and 2-node cycles go to notes', async () => {
  const { store, project_id } = await projectWithTimePoints(1);
  const at = ['time_point_0001'];
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan Mercer', time_points: at }, { name: 'Evan', time_points: at }] });
  const ok = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', expected_version: 1, born_from: ['character_evan_mercer'] }] });
  assert.deepEqual(ok.rejected, []);
  const edges = await store.list('sa_edges', { project_id, child_id: 'character_evan' });
  assert.deepEqual(edges.map(e => [e.parent_id, e.parent_kind, e.status]), [['character_evan_mercer', 'characters', 'resolved']]);
  const cycle = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan_mercer', expected_version: 1, born_from: ['character_evan'] }] });
  assert.deepEqual(cycle.rejected, []);
  assert.deepEqual(cycle.written[0].notes_added, ['born_from: ["character_evan"]']);
  const self = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan_mercer', expected_version: 1, born_from: ['character_evan_mercer'] }] });
  assert.deepEqual(self.rejected, []);
  assert.match((await readNode(store, project_id, 'character_evan_mercer')).node.fields.notes, /born_from: \["character_evan_mercer"\]/);
  assert.deepEqual(await store.list('sa_edges', { project_id, child_id: 'character_evan_mercer' }), []);
});
