// Organic graph: nothing written through the forms is refused. What fits a field is stored structured; everything else
// is appended to the node's free-text `notes`. Every case is read back through the same read paths the agent uses
// (story_atom_node, story_atom_graph, story_atom_find).
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { changeGraph, applyForms } from '../../service/sa/pass.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitSemanticForm } from '../../service/sa/node-repair.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { submitStateForm } from '../../service/sa/states.mjs';
import { submitFlagForm, openFlags } from '../../service/sa/flags.mjs';
import { mergeNotes, replaceNotesText } from '../../service/sa/notes.mjs';
import { nodeVersions } from '../../service/sa/nodes.mjs';
import { callTool } from '../../service/sa/tools.mjs';

const at = ['time_point_0001', 'time_point_0002'];
async function world() {
  const x = await projectWithTimePoints(2);
  await submitForm(x.store, { project_id: x.project_id, kind: 'characters', entries: [{ name: 'Ren', time_points: at }, { name: 'Ivo', time_points: at }] });
  await submitForm(x.store, { project_id: x.project_id, kind: 'locations', entries: [{ name: 'Lighthouse', time_points: at }] });
  const read = {
    node: id => callTool({ store: x.store }, x.user.id, 'story_atom_node', { project_id: x.project_id, node: id, full: true }),
    graph: () => callTool({ store: x.store }, x.user.id, 'story_atom_graph', { project_id: x.project_id }),
    find: query => callTool({ store: x.store }, x.user.id, 'story_atom_find', { project_id: x.project_id, query }),
  };
  return { ...x, read };
}

test('notes merge appends, never replaces, and de-duplicates by exact line', () => {
  assert.deepEqual(mergeNotes('a\nb', ['b', 'c\nd', 'c']), { text: 'a\nb\nc\nd', added: ['c', 'd'] });
  assert.deepEqual(mergeNotes('', ['x: {"k":1}']), { text: 'x: {"k":1}', added: ['x: {"k":1}'] });
  assert.equal(mergeNotes(undefined, []).text, '');
});

test('LEVEL entry: unknown field, enum miss, out-of-range number, unresolved reference and bad born_from all land as notes and read back', async () => {
  const { store, project_id, read } = await world();
  const r = await changeGraph(store, { project_id, forms: { locations: [{
    name: 'Harbor', interior_exterior: 'underwater', confidence: 7, parent: 'Atlantis', mood: 'salt and tar',
    born_from: ['character_ren', 'time_point_0001', 'location_nowhere'], time_points: ['time_point_0001', 'time_point_0777'],
  }] } });
  assert.deepEqual(r.rejected, []);
  assert.equal(r.written, 1);
  const n = await read.node('location_harbor');
  assert.equal(n.node.fields.interior_exterior, undefined);
  assert.deepEqual(n.node.time_point_ids, ['time_point_0001']);
  assert.deepEqual(n.born_from, []);   // the DAG allows no parent here: every parent is text
  for (const line of ['interior_exterior: underwater', 'confidence: 7', 'parent: Atlantis', 'mood: salt and tar', 'time_points: ["time_point_0777"]'])
    assert.ok(n.node.fields.notes.split('\n').includes(line), line);
  assert.ok(n.node.fields.notes.includes('born_from: ["character_ren","time_point_0001","location_nowhere"]'));
  const g = await read.graph();
  assert.ok(g.nodes.find(x => x.id === 'location_harbor').fields.notes.includes('mood: salt and tar'));
  assert.equal((await read.find('atlantis')).total, 1);
  assert.equal((await openFlags(store, project_id)).filter(f => f.kind === 'invalid_form' || f.kind === 'disallowed_born_from').length, 0);
});

test('missing name is derived, a missing node is a create, entries not in a list are wrapped, a non-object forms value is wrapped', async () => {
  const { store, project_id, read } = await world();
  const r = await applyForms(store, { project_id, stage: 'change', forms: {
    props: [{ appearance: 'old brass' }, { node: 'prop_gone_compass', description: 'north' }, {}],
    wardrobe: { name: 'Coat', worn_by: 'Ren' },
  } });
  assert.deepEqual(r.rejected_kinds, []);
  assert.deepEqual(r.results.props.written.map(w => w.node), ['prop_old_brass', 'prop_gone_compass', 'prop_props_note']);
  assert.equal((await read.node('prop_old_brass')).node.name, 'old brass');
  assert.equal((await read.node('prop_gone_compass')).node.name, 'gone compass');
  assert.equal((await read.node('prop_props_note')).node.name, 'props note');
  assert.deepEqual((await read.node('wardrobe_coat')).node.fields.worn_by, ['character_ren']);
  const loose = await applyForms(store, { project_id, stage: 'change', forms: [{ name: 'Stray', colour: 'red' }, 'a bare sentence'] });
  assert.deepEqual(loose.results.information.written.length, 2);
  assert.equal((await read.node(loose.results.information.written[0].node)).node.fields.notes, 'colour: red');
});

test('unknown and stage-disallowed kinds are written as generic nodes, never listed as rejected', async () => {
  const { store, project_id, read } = await world();
  const r = await applyForms(store, { project_id, stage: 'extract', forms: { dreams: [{ name: 'Falling', weight: 3 }], goals: [{ name: 'Leave', born_from: ['character_ren'] }], node_retire: [{ node: 'character_ren' }] } });
  assert.deepEqual(r.rejected_kinds, []);
  const falling = await read.node(r.results.dreams.written[0].node);
  assert.deepEqual([falling.node.kind, falling.node.name], ['information', 'Falling']);
  assert.equal(falling.node.fields.notes, 'form: dreams\nweight: 3');
  const goal = await read.node(r.results.goals.written[0].node);
  assert.equal(goal.node.fields.notes, 'form: goals\nborn_from: ["character_ren"]');
  assert.equal((await read.node('character_ren')).node.retired, false);   // a stage-disallowed retire is never carried out
  assert.equal((await read.find('weight')).total, 1);
});

test('a version conflict lands: no expected_version, a wrong one and a stale one all merge into the current node', async () => {
  const { store, project_id, read } = await world();
  for (const expected_version of [undefined, 99, 1]) {
    const r = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_ren', ...(expected_version ? { expected_version } : {}), notes: 'v' + String(expected_version), appearance: 'a' + String(expected_version) }] });
    assert.deepEqual(r.rejected, []);
    assert.equal(r.written.length, 1);
  }
  const n = await read.node('character_ren');
  assert.equal(n.node.version, 4);
  assert.equal(n.node.fields.appearance, 'a1');
  assert.equal(n.node.fields.notes, 'vundefined\nv99\nv1');
  assert.equal((await openFlags(store, project_id)).filter(f => f.kind === 'write_conflict').length, 0);
});

test('semantic relation: any relation word, any two kinds; unresolved target or source and bad fields are kept', async () => {
  const { store, project_id, read } = await world();
  const r = await submitSemanticForm(store, { project_id, entries: [
    { node: 'location_lighthouse', relation: 'watches', target: 'character_ren', time_points: ['time_point_0001'] },
    { node: 'character_ivo', relation: 'fears', target: 'the sea', time_points: ['time_point_0002', 'time_point_5'], position: 12, mood: 'dread' },
    { node: 'character_new_arrival', relation: 'knows', target: 'character_ivo', time_points: at },
    { node: 'mystery_thing_77', relation: 'haunts', target: 'location_lighthouse', time_points: at },
    { relation: 'floats', target: 'nothing' },
    { relation: 7, target: { odd: true }, extra: [1] },
    'plain words',
  ] });
  assert.deepEqual(r.rejected, []);
  assert.equal(r.written.length, 7);
  const lighthouse = await read.node('location_lighthouse');
  assert.deepEqual(lighthouse.semantic_relations, [{ relation: 'watches', target: 'character_ren', time_points: ['time_point_0001'] }]);
  const ivo = await read.node('character_ivo');
  assert.deepEqual(ivo.semantic_relations, []);
  for (const line of ['time_points: ["time_point_5"]', 'position: 12', 'mood: dread', 'fears: the sea (time points time_point_0002, time_point_5)'])
    assert.ok(ivo.node.fields.notes.split('\n').includes(line), line);
  const arrival = await read.node(r.written[2].node);   // the source did not exist: created from its id prefix
  assert.deepEqual([arrival.node.kind, arrival.node.name], ['characters', 'new arrival']);
  assert.equal(arrival.semantic_relations[0].target, 'character_ivo');
  const mystery = await read.node(r.written[3].node);   // unknown prefix: generic free-text kind
  assert.equal(mystery.node.kind, 'information');
  assert.equal(mystery.semantic_relations[0].relation, 'haunts');
});

test('time point form: unknown time point, unknown field and enum miss are kept as text on a notes node', async () => {
  const { store, project_id, read } = await world();
  const r = await submitTimePointForm(store, { project_id, entries: [
    { time_point: 'time_point_0001', time_of_day: 'teatime', action: 'Ren climbs.', colour: 'grey' },
    { time_point: 'time_point_0042', action: 'lost', location: 'location_lighthouse' },
    { action: 'no id' },
    'bare',
  ] });
  assert.deepEqual(r.rejected, []);
  assert.equal(r.written.length, 4);
  assert.equal((await store.get('sa_time_points', { project_id, id: 'time_point_0001' })).action, 'Ren climbs.');
  assert.equal((await read.node(r.written[0].notes_node)).node.fields.notes, 'time_of_day: teatime\ncolour: grey');
  assert.ok((await read.node(r.written[1].notes_node)).node.fields.notes.includes('time_point: time_point_0042'));
  assert.ok((await read.find('lost')).total >= 1);
  assert.equal(r.written[2].notes_added.length, 1);
});

test('state form: no base, wrong type and missing differences still write', async () => {
  const { store, project_id, read } = await world();
  const r = await submitStateForm(store, { project_id, entries: [
    { of_node: 'character_ren', differences: 'wet', time_points: ['time_point_0001', 'time_point_0099'], confidence: 4, mood: 'cold' },
    { of_node: 'character_nobody', differences: 'floating' },
    { of_node: 'character_ivo' },
    { node: 'state_character_ren_9', of_node: 'character_ren', differences: 'dry' },
  ] });
  assert.deepEqual(r.rejected, []);
  assert.equal(r.written.length, 4);
  const wet = await read.node(r.written[0].node);
  assert.equal(wet.node.kind, 'state');
  assert.deepEqual(wet.node.time_point_ids, ['time_point_0001']);
  assert.ok(wet.node.fields.notes.includes('confidence: 4') && wet.node.fields.notes.includes('mood: cold') && wet.node.fields.notes.includes('time_points: ["time_point_0099"]'));
  assert.equal((await read.node(r.written[1].node)).node.kind, 'information');
  assert.equal((await read.node(r.written[2].node)).node.fields.differences, 'not stated');
  assert.equal(r.written[3].created, true);
});

test('flag form: unknown kind, missing message, bad node, unanswerable answer and non-list entries are all stored', async () => {
  const { store, project_id } = await world();
  const r = await submitFlagForm(store, { project_id, entries: [
    { kind: 'weird_kind', node: 'character_ren', message: 'something odd' },
    { kind: 'other', message: '' , node: 'Not An Id', tint: 'red' },
    { flag: 'flag_999999', status: 'resolved', message: 'closing a ghost' },
    { flag: 'flag_000001', status: 'maybe' },
    17,
  ] });
  assert.deepEqual(r.rejected, []);
  assert.equal(r.raised.length, 5);
  const flags = await openFlags(store, project_id);
  const byId = id => flags.find(f => f.id === id);
  assert.deepEqual([byId(r.raised[0]).kind, byId(r.raised[0]).message, byId(r.raised[0]).node], ['other', 'weird_kind: something odd', 'character_ren']);
  assert.match(byId(r.raised[1]).message, /\(no message given\).*tint: red.*node: Not An Id/);
  assert.equal(byId(r.raised[1]).node, null);
  assert.match(byId(r.raised[2]).message, /closing a ghost/);
  const wrapped = await submitFlagForm(store, { project_id, entries: { kind: 'frame_review', message: 'one' } });
  assert.deepEqual([wrapped.raised.length, wrapped.rejected.length], [1, 0]);
});

test('replaceNotesText: exact text, appended unfit lines, blank text removes the notes', () => {
  assert.equal(replaceNotesText('old\nlines', []), 'old\nlines');
  assert.equal(replaceNotesText('kept', ['mood: tense', 'mood: tense']), 'kept\nmood: tense');
  assert.equal(replaceNotesText('', ['mood: tense']), 'mood: tense');
  assert.equal(replaceNotesText('  ', []), '');
  assert.equal(replaceNotesText('', []), '');
});

test('change replace_notes: true replaces the notes text; the prior version keeps the old text; without it notes merge', async () => {
  const { store, project_id, user } = await world();
  const node = () => store.get('sa_nodes', { project_id, id: 'character_ren' });
  const change = forms => changeGraph(store, { project_id, forms: { characters: forms } });
  await change([{ node: 'character_ren', notes: 'likes rye\nlimps' }]);
  const merged = await change([{ node: 'character_ren', notes: 'owes money' }]);   // default: merge, unchanged behavior
  assert.deepEqual(merged.rejected, []);
  assert.equal((await node()).fields.notes, 'likes rye\nlimps\nowes money');
  const r = await change([{ node: 'character_ren', replace_notes: true, notes: 'owes nothing', mood: 'tense' }]);
  assert.deepEqual(r.rejected, []);
  assert.equal(r.written, 1);
  const cur = await node();
  assert.equal(cur.version, 4);
  assert.equal(cur.fields.notes, 'owes nothing\nmood: tense');   // unfit field of the same entry is still kept, never refused
  assert.ok(!cur.fields.notes.includes('replace_notes'));        // the control key is never a note line
  const versions = await nodeVersions(store, project_id, 'character_ren');
  assert.equal(versions.find(v => v.version === 3).data.fields.notes, 'likes rye\nlimps\nowes money');   // earlier version still readable
  assert.equal(versions.find(v => v.version === 2).data.fields.notes, 'likes rye\nlimps');
  const readBack = await callTool({ store }, user.id, 'story_atom_node', { project_id, node: 'character_ren' });
  assert.equal(readBack.node.fields.notes, 'owes nothing\nmood: tense');
});

test('replace_notes: an odd value falls back to the merge; empty notes text removes the notes', async () => {
  const { store, project_id } = await world();
  const node = () => store.get('sa_nodes', { project_id, id: 'character_ivo' });
  const change = forms => changeGraph(store, { project_id, forms: { characters: forms } });
  await change([{ node: 'character_ivo', notes: 'a' }]);
  const odd = await change([{ node: 'character_ivo', replace_notes: 'yes', notes: 'b' }]);
  assert.deepEqual(odd.rejected, []);
  assert.equal((await node()).fields.notes, 'a\nb');   // not replaced: merged
  const cleared = await change([{ node: 'character_ivo', replace_notes: true, notes: '' }]);
  assert.deepEqual(cleared.rejected, []);
  assert.equal('notes' in (await node()).fields, false);
  assert.equal((await nodeVersions(store, project_id, 'character_ivo')).find(v => v.version === 3).data.fields.notes, 'a\nb');
});

test('replace_notes on a state change replaces the state notes text the same way', async () => {
  const { store, project_id } = await world();
  const first = await submitStateForm(store, { project_id, entries: [{ of_node: 'character_ren', differences: 'wet', notes: 'soaked' }] });
  const id = first.written[0].node;
  const r = await submitStateForm(store, { project_id, entries: [{ node: id, of_node: 'character_ren', replace_notes: true, notes: 'dry now' }] });
  assert.equal(r.written[0].version, 2);
  assert.equal((await store.get('sa_nodes', { project_id, id })).fields.notes, 'dry now');
  assert.equal((await nodeVersions(store, project_id, id)).find(v => v.version === 1).data.fields.notes, 'soaked');
});
