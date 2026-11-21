import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool, TOOLS } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { specialistForms } from '../../skills/sa-graphnote/run/graphnote.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const fixtureConfig = answers => {
  const calls = [];
  return { calls, provider: 'openai', openaiKey: 'fixture-only',
    callModel: async ({ callType, messages }) => { calls.push({ callType, messages }); return { text: JSON.stringify(answers[callType] ?? answers.default), input: 1, output: 1 }; } };
};
const nodeOf = async (ctx, user, project_id, id) => (await callTool(ctx, user, 'story_atom_graph', { project_id })).nodes.find(n => n.id === id);

test('both graph-note paths are separate tools; the caller picks one', () => {
  for (const name of ['story_atom_graph_note_write', 'story_atom_graph_note_inbox', 'story_atom_graph_note_investigate'])
    assert.ok(TOOLS.some(t => t.name === name), name);
  const inbox = TOOLS.find(t => t.name === 'story_atom_graph_note_inbox');
  assert.deepEqual(inbox.inputSchema.required, ['project_id', 'item', 'origin']);
  assert.deepEqual(inbox.inputSchema.properties.item.required, ['text', 'kind']);
});

test('path (a) direct write: the forms land as given and the note is kept on the nodes it is about', async () => {
  const { store, user, project_id } = await projectWithTimePoints(2);
  const ctx = { store };
  await callTool(ctx, user.id, 'story_atom_change', { project_id, forms: { characters: [{ name: 'Ren', description: 'A courier.', time_points: ['time_point_0001'] }] } });
  const out = await callTool(ctx, user.id, 'story_atom_graph_note_write', { project_id,
    note: { text: 'Ren has a scar over her left eye.', kind: 'note', about: ['character_ren'] },
    forms: { characters: [{ node: 'character_ren', appearance: 'A scar over her left eye.' }] },
    origin: { surface: 'studio_chat', request_id: 'req_1' } });
  assert.equal(out.path, 'direct');
  assert.equal(out.changed, true);
  assert.equal(out.request_id, 'req_1');
  const ren = await nodeOf(ctx, user.id, project_id, 'character_ren');
  assert.equal(ren.fields.appearance, 'A scar over her left eye.');
  assert.match(ren.fields.notes, /graph_note \(note, studio_chat req_1\): Ren has a scar over her left eye\./);
});

test('path (b) inbox: Postman routes, the level specialist writes its answer as given, the receipt says what changed', async () => {
  const { store, user, project_id } = await projectWithTimePoints(2);
  const config = fixtureConfig({
    graph_note_postman: { deliveries: [{ item: 'x', level: 4, fragment: 'Mara is Ren\'s sister.', about: [], why: 'a character' }], none: [] },
    graph_note_L4: { add: [{ kind: 'characters', name: 'Mara', description: 'Ren\'s sister.', time_points: ['time_point_0002'], born_from: [], fields: [{ name: 'appearance', value: 'Tall.' }],
      inferred: false, based_on: [], item: 'x' }], update: [], links: [], notes: '', bounce: [], receipts: [{ item: 'x', applied: 'added Mara' }] },
  });
  const ctx = { store, deps: { pregraphConfig: config } };
  const queued = await callTool(ctx, user.id, 'story_atom_graph_note_inbox', { project_id,
    item: { text: 'Mara is Ren\'s sister.', kind: 'note' }, origin: { surface: 'morpheus_media', request_id: 'mm_7' } });
  assert.equal(queued.path, 'inbox');
  assert.equal(queued.status, 'queued');
  // a graph note never blocks the main loop
  assert.notEqual((await callTool(ctx, user.id, 'story_atom_next', { project_id })).status, 'running');
  await settled(queued.run);
  const receipt = await callTool(ctx, user.id, 'story_atom_run', { run: queued.inbox_id });
  assert.equal(receipt.status, 'done', JSON.stringify(receipt.error ?? null));
  assert.equal(receipt.completion_scope, 'graph_note');
  assert.equal(receipt.result.changed, true);
  assert.equal(receipt.result.request_id, 'mm_7');
  assert.deepEqual(receipt.result.levels.map(l => l.level), [4]);
  assert.deepEqual(config.calls.map(c => c.callType), ['graph_note_postman', 'graph_note_L4']);
  const mara = await nodeOf(ctx, user.id, project_id, 'character_mara');
  assert.equal(mara.description, 'Ren\'s sister.');
  assert.equal(mara.fields.appearance, 'Tall.');
});

test('a specialist answer becomes Story Atom forms entry for entry', () => {
  const forms = specialistForms({
    add: [{ kind: 'props', name: 'Key', description: 'A brass key.', time_points: [], born_from: [], fields: [], inferred: true, based_on: ['time_point_0001'], item: 'i' }],
    update: [{ node: 'character_ren', add_description: 'She limps.', add_born_from: [], fields: [], inferred: false, based_on: [], item: 'i', set_description: null, set_fields: [{ name: 'appearance', value: 'Short hair.' }] }],
    links: [{ node: 'prop_key', relation: 'held_by', target: 'character_ren', time_points: [], position: '', inferred: false, based_on: [] }],
  });
  assert.deepEqual(forms.props, [{ name: 'Key', description: 'A brass key.', time_points: [], born_from: [], inferred: true, based_on: ['time_point_0001'] }]);
  assert.deepEqual(forms.characters, [{ node: 'character_ren', inferred: false, based_on: [], notes: 'She limps.', appearance: 'Short hair.' }]);
  assert.equal(forms.semantic_relation[0].relation, 'held_by');
});

test('the investigator (LLM) attach becomes a correction in the inbox, never a direct write', async () => {
  const { store, user, project_id } = await projectWithTimePoints(3);
  const ctx0 = { store };
  await callTool(ctx0, user.id, 'story_atom_change', { project_id, forms: { characters: [
    { name: 'Ren', description: 'A courier.', time_points: ['time_point_0002'] },
    { name: 'She', description: 'A pronoun.', time_points: ['time_point_0002'], notes: 'unresolved: true' }] } });
  const config = fixtureConfig({
    investigator: { decision: 'attach', relation: 'refers_to', target_id: 'character_ren', evidence_chain: [{ time_point: 'time_point_0002', quote: 'words of moment 2', step: 'Ren is the one there.' }], reason: 'Only Ren is in the scene.' },
    graph_note_postman: { deliveries: [], none: [{ item: 'x', why: 'fixture' }] },
  });
  const ctx = { store, deps: { pregraphConfig: config } };
  const before = await nodeOf(ctx, user.id, project_id, 'character_she');
  const started = await callTool(ctx, user.id, 'story_atom_graph_note_investigate', { project_id, node: before.id });
  await settled(started.run);
  const verdict = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.equal(verdict.result.decision, 'attach');
  assert.equal(verdict.result.target_id, 'character_ren');
  assert.ok(verdict.result.correction_run, 'the attach was posted to the inbox');
  await settled(verdict.result.correction_run);
  const correction = await callTool(ctx, user.id, 'story_atom_run', { run: verdict.result.correction_run });
  assert.equal(correction.kind, 'graph_note_inbox');
  assert.deepEqual(config.calls.map(c => c.callType), ['investigator', 'graph_note_postman']);
  const after = await nodeOf(ctx, user.id, project_id, 'character_she');
  assert.equal(after.version, before.version, 'the investigator itself wrote nothing');
});
