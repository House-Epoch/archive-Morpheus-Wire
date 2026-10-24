// FINAL MEDIA BATCH (MEDIA_LOCKED 2.0 story half, 6.4 EXPLORE, 4.6/4.7 location states, 3.11 time point ids).
// In-memory store. Story confirmed is a conversation act after the pre-graph; EXPLORE never calls a model; a location state is physical only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject, markStoryConfirmed, storyConfirmed, markLivingStageComplete, reopenLivingStage } from '../../service/sa/projects.mjs';
import { createNode, updateNodeMerged } from '../../service/sa/nodes.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitStateForm, statesAction, listStates, resolveAt } from '../../service/sa/states.mjs';
import { isTimeOrLightOnly, readSuggestions, suggestStates } from '../../service/sa/state-suggest.mjs';
import { graphFields } from '../../service/sa/media-inputs.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { timePointId } from '../../service/sa/ids.mjs';

const tp = timePointId;
const EVAN = 'character_evan_mercer';

// texts[i] is the source text of time point i+1; the optional time_of_day is set on the row
async function fixture(texts) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const project = await createProject(store, { owner_id: user.id, name: 'Julie' });
  for (const [i, text] of texts.entries())
    await store.insert('sa_time_points', { project_id: project.id, id: tp(i + 1), order: i + 1, text, source_span: {} });
  return { store, user, project_id: project.id, ctx: { store, deps: { callModel: () => { throw new Error('MODEL_CALLED'); } } } };
}

// a cast whose stated appearance is looks[order] at each of the given orders
async function seeCast(store, project_id, { id = EVAN, name = 'Evan Mercer', at, looks = {} }) {
  const [first, ...rest] = at;
  await createNode(store, { project_id, id, kind: 'characters', name, fields: { appearance: looks[first] ?? '' }, time_points: [tp(first)] });
  for (const order of rest) {
    await updateNodeMerged(store, { project_id, id, build: cur => ({
      time_points: [...cur.time_points, tp(order)],
      fields: { ...cur.fields, appearance: looks[order] ?? '' },
    }) });
  }
  return id;
}

const living = (store, project_id) => markLivingStageComplete(store, project_id, '2020-01-01T00:00:00.000Z');

test('isTimeOrLightOnly: time of day and lighting alone are refused, anything physical is not', () => {
  for (const w of ['morning', 'night', 'dusk', 'dawn', 'evening', 'noon', 'sunset', 'sunrise', 'lighting', 'dark', 'daylight'])
    assert.equal(isTimeOrLightOnly(w), true, w);
  assert.equal(isTimeOrLightOnly('it is dark'), true);
  assert.equal(isTimeOrLightOnly('the sun at dusk, light in the sky'), true);
  assert.equal(isTimeOrLightOnly('dark, broken windows'), false);
  assert.equal(isTimeOrLightOnly('night-shift uniform'), false);
  assert.equal(isTimeOrLightOnly('wet hair'), false);
  assert.equal(isTimeOrLightOnly(''), false);
});

test('2.0 story confirmed: refused before the pre-graph is complete (GRAPH_NOT_MATURE), set after, read by graph_fields', async () => {
  const { store, user, project_id, ctx } = await fixture(['a']);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_projects', { action: 'confirm_story', project_id }), /GRAPH_NOT_MATURE/);
  assert.equal((await graphFields(store, { project_id })).story_confirmed, false);
  await living(store, project_id);
  const r = await callTool(ctx, user.id, 'story_atom_projects', { action: 'confirm_story', project_id });
  assert.equal(r.story_confirmed, true);
  assert.ok(r.story_confirmed_at);
  assert.equal((await graphFields(store, { project_id })).story_confirmed, true);
  const again = await callTool(ctx, user.id, 'story_atom_projects', { action: 'confirm_story', project_id });
  assert.equal(again.story_confirmed_at, r.story_confirmed_at, 'a second confirm keeps the first moment');
});

test('2.0 story confirmed: a stranger reads the project as missing, and a new source (reopened living stage) un-confirms it', async () => {
  const { store, user, project_id, ctx } = await fixture(['a']);
  await living(store, project_id);
  await assert.rejects(callTool(ctx, 'user_someone_else', 'story_atom_projects', { action: 'confirm_story', project_id }), /NO_SUCH_PROJECT/);
  await markStoryConfirmed(store, user.id, project_id, '2020-06-01T00:00:00.000Z');
  assert.equal((await graphFields(store, { project_id })).story_confirmed, true);
  await reopenLivingStage(store, project_id);
  assert.equal((await graphFields(store, { project_id })).story_confirmed, false, 'reopened: not confirmed');
  await markLivingStageComplete(store, project_id, '2020-07-01T00:00:00.000Z');
  assert.equal((await graphFields(store, { project_id })).story_confirmed, false, 'completed again, but the confirmation predates it');
  await markStoryConfirmed(store, user.id, project_id, '2020-08-01T00:00:00.000Z');
  assert.equal(storyConfirmed(await store.get('sa_projects', { id: project_id })), true);
});

test('6.4 explore on a state: a draft from the identity and evidence, no version, no time point change, no model call', async () => {
  const { store, user, project_id, ctx } = await fixture(['Evan waits.', 'Evan comes in soaked.']);
  await seeCast(store, project_id, { at: [1, 2], looks: { 1: 'dark suit', 2: 'dark suit' } });
  await store.update('sa_nodes', { project_id, id: EVAN }, { fields: { appearance: 'dark suit', age: 45, marks: ['scar on the left hand'] } });
  const stateId = 'state_character_evan_mercer_1';
  await submitStateForm(store, { project_id, entries: [{ of_node: EVAN, differences: 'wet hair, soaked shirt', time_points: [tp(2)] }] });
  const versionsBefore = (await store.list('sa_node_versions', { project_id })).length;
  const r = await callTool(ctx, user.id, 'story_atom_states', { project_id, action: 'explore', state: stateId });
  assert.equal(r.explore.subject, 'Evan Mercer');
  assert.match(r.explore.draft, /Evan Mercer: wet hair, soaked shirt\./);
  assert.match(r.explore.draft, /Base look: dark suit\./);
  assert.match(r.explore.draft, /Age: 45\./);
  assert.match(r.explore.draft, /Notable marks: scar on the left hand\./);
  assert.deepEqual(r.explore.time_points, [tp(2)]);
  assert.equal(r.explore.noted, false);
  assert.equal((await store.list('sa_node_versions', { project_id })).length, versionsBefore, 'nothing versioned');
  assert.equal((await store.get('sa_nodes', { project_id, id: stateId })).fields.explore_notes, undefined, 'no note stored without one');
});

test('6.4 explore stores only the optional note, one per key (the latest kept), and nothing else changes', async () => {
  const { store, user, project_id, ctx } = await fixture(['Evan waits.']);
  await seeCast(store, project_id, { at: [1], looks: { 1: 'dark suit' } });
  await submitStateForm(store, { project_id, entries: [{ of_node: EVAN, differences: 'wet hair', time_points: [tp(1)] }] });
  const stateId = 'state_character_evan_mercer_1';
  const before = await store.get('sa_nodes', { project_id, id: stateId });
  await callTool(ctx, user.id, 'story_atom_states', { project_id, action: 'explore', state: stateId, explore_note: 'hair darker, slicked back' });
  const second = await callTool(ctx, user.id, 'story_atom_states', { project_id, action: 'explore', state: stateId, explore_note: '  hair soaked, not slicked  ' });
  assert.equal(second.explore.noted, true);
  const after = await store.get('sa_nodes', { project_id, id: stateId });
  assert.equal(after.fields.explore_notes.length, 1);
  assert.equal(after.fields.explore_notes[0].note, 'hair soaked, not slicked');
  assert.equal(after.version, before.version);
  assert.deepEqual(after.fields.differences, before.fields.differences);
  assert.deepEqual(after.time_points, before.time_points);
});

test('6.4 explore on a suggestion: the chat reads it the same way, after the pre-graph, and a bad pick is refused', async () => {
  const { store, user, project_id, ctx } = await fixture(['Evan waits.', 'Evan comes in soaked.', 'Evan stays soaked.']);
  await seeCast(store, project_id, { at: [1, 2, 3], looks: { 1: 'age 32, dark suit', 2: 'age 32, wet shirt, soaked', 3: 'age 32, wet shirt, soaked' } });
  await assert.rejects(callTool(ctx, user.id, 'story_atom_states', { project_id, action: 'explore', suggestions: [1] }), /GRAPH_NOT_MATURE/);
  await living(store, project_id);
  const r = await callTool(ctx, user.id, 'story_atom_states', { project_id, action: 'explore', suggestions: ['1'] });
  assert.equal(r.explore.basis, 'stated');
  assert.match(r.explore.draft, /Evan Mercer: age 32, wet shirt, soaked\./);
  assert.deepEqual(r.explore.time_points, [tp(2), tp(3)]);
  assert.deepEqual(r.explore.evidence, ['stated look changed: age 32, wet shirt, soaked']);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_states', { project_id, action: 'explore', suggestions: [9] }), /NO_SUCH_SUGGESTION/);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_states', { project_id, action: 'explore', suggestions: [] }), /NO_SUGGESTIONS/);
  assert.equal((await listStates(store, project_id)).casts.length, 0, 'EXPLORE never creates a state');
});

test('4.6 location state: time of day or lighting alone is refused before any write, physical changes are accepted', async () => {
  const { store, project_id } = await fixture(['The kitchen is empty.', 'Dusk falls.']);
  const loc = (await submitForm(store, { project_id, kind: 'locations', entries: [{ name: 'Kitchen', time_points: [tp(1), tp(2)] }] })).written[0].node;
  const cast = await seeCast(store, project_id, { at: [1], looks: { 1: 'dark suit' } });
  for (const differences of ['dusk', 'it is dark', 'morning light', 'sunset lighting']) {
    await assert.rejects(submitStateForm(store, { project_id, entries: [{ of_node: loc, differences, time_points: [tp(2)] }] }), /LOCATION_STATE_NOT_PHYSICAL/, differences);
  }
  // one bad entry refuses the whole batch: the good one before it is not written either
  await assert.rejects(submitStateForm(store, { project_id, entries: [
    { of_node: cast, differences: 'wet hair', time_points: [tp(1)] },
    { of_node: loc, differences: 'dusk', time_points: [tp(2)] },
  ] }), /LOCATION_STATE_NOT_PHYSICAL/);
  assert.equal((await store.list('sa_nodes', { project_id, kind: 'state' })).length, 0);
  // physical change of the place, even with a lighting word in it
  const ok = await submitStateForm(store, { project_id, entries: [{ of_node: loc, differences: 'dusk light, broken windows', time_points: [tp(2)] }] });
  assert.equal(ok.written[0].created, true);
  assert.equal((await store.get('sa_nodes', { project_id, id: ok.written[0].node })).kind, 'state');
  // a cast's dark suit is not a location state: the rule is for locations only
  const suit = await submitStateForm(store, { project_id, entries: [{ of_node: cast, differences: 'dark suit, night shift', time_points: [tp(1)] }] });
  assert.equal(suit.written[0].created, true);
});

test('4.7 time of day is never a state: time points marked night or dusk, with no cast change, suggest nothing', async () => {
  const { store, project_id } = await fixture(['Evan waits.', 'Later, at night.', 'Dusk, again.']);
  await seeCast(store, project_id, { at: [1, 2, 3], looks: { 1: 'dark suit', 2: 'dark suit', 3: 'dark suit' } });
  await store.update('sa_time_points', { project_id, id: tp(2) }, { time_of_day: 'night' });
  await store.update('sa_time_points', { project_id, id: tp(3) }, { time_of_day: 'dusk' });
  const { suggestions } = await suggestStates(store, project_id);
  assert.deepEqual(suggestions, []);
});

test('4.7 a stated look that is only time of day or lighting is never proposed as a state', async () => {
  const { store, project_id } = await fixture(['Evan waits.', 'It is dusk.']);
  await seeCast(store, project_id, { at: [1, 2], looks: { 1: 'dark suit', 2: 'dusk' } });
  await living(store, project_id);
  assert.deepEqual((await readSuggestions(store, project_id)).filter(s => s.kind === 'state'), []);
});

test('3.11 suggestions and states keep their time point ids when a time point is inserted and the orders change', async () => {
  const { store, project_id } = await fixture(['Evan waits.', 'Evan steps out.', 'Evan stays out.']);
  await seeCast(store, project_id, { at: [1, 2, 3], looks: { 1: 'dark suit', 2: 'wet shirt, soaked', 3: 'wet shirt, soaked' } });
  // an inserted time point between 1 and 2 (sources.mjs: id time_point_NNNN_KK, a fractional order) that the cast now appears at
  await store.insert('sa_time_points', { project_id, id: 'time_point_0001_01', order: 1.5, text: 'Evan steps into the rain.', source_span: {} });
  await updateNodeMerged(store, { project_id, id: EVAN, build: cur => ({ time_points: [...cur.time_points, 'time_point_0001_01'],
    fields: { ...cur.fields, appearance: 'wet shirt, soaked' } }) });
  await living(store, project_id);
  assert.deepEqual((await readSuggestions(store, project_id)).filter(x => x.kind === 'state').map(x => x.look), ['wet shirt, soaked']);
  const [s] = (await readSuggestions(store, project_id)).filter(x => x.kind === 'state');
  assert.deepEqual(s.time_points, ['time_point_0001_01', tp(2), tp(3)]);
  // accept it: the state is pinned to the very same ids
  await statesAction(store, { project_id, user: 'user_nik', action: 'accept', suggestions: [s.key], decide: false });
  const state = (await store.list('sa_nodes', { project_id, kind: 'state' }))[0];
  assert.deepEqual(state.time_points, ['time_point_0001_01', tp(2), tp(3)]);
  // re-order: every order x10, then the inserted point moves to the end of the story. Ids are unchanged, the pin still resolves
  for (const t of await store.list('sa_time_points', { project_id })) await store.update('sa_time_points', { project_id, id: t.id }, { order: t.order * 10 });
  await store.update('sa_time_points', { project_id, id: 'time_point_0001_01' }, { order: 99 });
  assert.equal((await resolveAt(store, project_id, EVAN, 'time_point_0001_01')).state, state.id);
  assert.equal((await resolveAt(store, project_id, EVAN, tp(3))).state, state.id);
  assert.deepEqual((await listStates(store, project_id)).casts[0].states[0].time_points, ['time_point_0001_01', tp(2), tp(3)]);
  assert.deepEqual((await readSuggestions(store, project_id)).filter(x => x.kind === 'state'), [], 'covered by the confirmed state, not suggested again');
});
