// N51: a plain save claim ("The look is saved.") needs a save write that landed in the turn, or a save of the same name in an earlier stored
// turn. A refused write (fill_fields with accepted false) is ok in the store, so it does not count as landed.
import test from 'node:test';
import assert from 'node:assert/strict';
import { isSaveWrite, landedRow, oneQuestion, runChatTurn, savedArgs, unbackedSave, unsavedClaim } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n51_plain';
const U = 'u51';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const julie = { id: 'n1', node: 'n1', name: 'Julie', kind: 'character', fields: {} };
const FILL_JULIE = JSON.stringify({ action: 'write', node: 'Julie', fields: { appearance: 'seventeen, thin' } });
const FILL_AUNT = JSON.stringify({ action: 'write', node: 'Aunt Mary', fields: { appearance: 'sixties' } });
const QUESTION = 'Shall I sketch the main place of the story first?';
const at = () => new Date().toISOString();

// A story graph with Julie in it. note: null is a write the graph refused (the tool returns accepted false, with no throw).
const mkCtx = (store, note) => ({
  person, project: P, store,
  sa: async name => (name === 'story_atom_find' ? ok({ nodes: [julie] }) : name === 'story_atom_node' ? ok({ node: julie }) : ok({ projects: [{ project_id: P, name: 'Julie Opening' }] })),
  activeBuild: async () => null,
  graphNote: { status: async () => ({ running: true }), start: async () => ({ running: true }), note, receipt: async () => null },
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const refusedNote = async () => null;
const landedNote = async () => ({ id: 'inbox_1' });

const seed = async (store, extra = []) => {
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, [{ id: 'held_1', name: 'Julie', fields: { role: 'lead' } }]);
  await store.appendChat(U, P, [
    { role: 'user', content: 'Here is the story.', at: at() },
    { role: 'assistant', content: 'Julie climbs the cliff road at dawn.', at: at() },
    ...extra,
  ]);
};
// A fill_fields write from an earlier stored turn that landed (ok and accepted).
const earlierFill = (id, args) => [
  { role: 'assistant', content: '', tool_calls: [{ id, type: 'function', function: { name: 'fill_fields', arguments: args } }], at: at() },
  { role: 'tool', tool_call_id: id, name: 'fill_fields', ok: true, structured: { accepted: true }, content: '', at: at() },
  { role: 'assistant', content: 'Noted for the picture.', at: at() },
];
// Calls on the first model call, then the reply on every later one.
const withCalls = (calls, reply) => { let n = 0; return async () => (++n === 1 ? { text: '', calls, usage: {} } : { text: reply, calls: [], usage: {} }); };
const runWith = (store, callModel, note) => runChatTurn({
  person, project: P, text: 'She has a grey look.', notice: null, store, ctx: mkCtx(store, note), model: 'm', questionGuard: true, retryWaits: [0, 0],
  toolWaitMs: 200, record: async () => undefined, callModel,
});
const lastAssistant = async store => (await store.readChat(U, P)).filter(e => e.role === 'assistant').at(-1).content;
const fill = { id: 'f1', name: 'fill_fields', args: FILL_JULIE };

// Pure helpers.
test('N51 unbackedSave: a plain save claim with no landed write is dropped; a question, a negation and a write-backed sentence are not', () => {
  assert.equal(unbackedSave('The look is saved.', {}), true);
  assert.equal(unbackedSave('The look is saved.', { wrote: true }), false);
  assert.equal(unbackedSave('The look is not saved yet.', {}), false);
  assert.equal(unbackedSave('Is the look saved?', {}), false);
  assert.equal(unbackedSave('I saved the look.', {}), true);
  assert.equal(unbackedSave('The age is set.', {}), true);
  assert.equal(unbackedSave('The scene is set at dawn.', {}), false);
  assert.equal(unbackedSave('Saved what we are making.', { wrote: true }), false);
});
test('N51 unbackedSave: an earlier stored save of the same name backs the sentence; an earlier save of another name does not', () => {
  const earlier = [FILL_JULIE.toLowerCase()];
  assert.equal(unbackedSave("Julie's look is saved.", { earlier }), false);
  assert.equal(unbackedSave("Julie's look is saved.", { earlier: [FILL_AUNT.toLowerCase()] }), true);
  assert.equal(unbackedSave('The look is saved.', { earlier }), true);
});
test('N51 landedRow: a refused write did not land; a write that ran and was not refused did; "already" means the story holds it', () => {
  assert.equal(landedRow({ role: 'tool', ok: true, structured: { accepted: false, tell: "That didn't land." } }), false);
  assert.equal(landedRow({ role: 'tool', ok: true, structured: { accepted: false, already: true } }), true);
  assert.equal(landedRow({ role: 'tool', ok: true, structured: { accepted: true, note_id: 'inbox_1' } }), true);
  assert.equal(landedRow({ role: 'tool', ok: false, structured: { error: 'node_required' } }), false);
  assert.equal(landedRow({ role: 'tool', ok: true, skipped: true }), false);
});
test('N51 isSaveWrite: the write calls back a claim; reads and checks do not', () => {
  assert.equal(isSaveWrite('fill_fields', '{"action":"write"}'), true);
  assert.equal(isSaveWrite('fill_fields', '{"action":"check"}'), false);
  assert.equal(isSaveWrite('graph_note', '{}'), true);
  assert.equal(isSaveWrite('cover', '{"action":"hold"}'), true);
  assert.equal(isSaveWrite('projects', '{"action":"making","making":"storyboard"}'), true);
  assert.equal(isSaveWrite('projects', '{"action":"list"}'), false);
  assert.equal(isSaveWrite('add_source', '{}'), true);
  assert.equal(isSaveWrite('build_graph', '{}'), true);
});
test('N51 savedArgs: only landed save calls of the stored entries count', () => {
  const entries = [...earlierFill('t0', FILL_JULIE), { role: 'assistant', content: '', tool_calls: [{ id: 't1', function: { name: 'fill_fields', arguments: FILL_AUNT } }] }, { role: 'tool', tool_call_id: 't1', name: 'fill_fields', ok: true, structured: { accepted: false } }];
  assert.deepEqual(savedArgs(entries), [FILL_JULIE.toLowerCase()]);
});
test('N51 unsavedClaim: a refused write is no backing; a landed write or an earlier save of the name is', () => {
  assert.equal(unsavedClaim('The look is saved.', { wrote: false }), true);
  assert.equal(unsavedClaim("Julie's look is saved.", { wrote: false, earlier: [FILL_JULIE.toLowerCase()] }), false);
});

// Through the turn: the store-time guard and the claim check together.
test('N51: a refused fill (ok, accepted false) + "The look is saved." -> the claim is gone and the question stays', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls([fill], `The look is saved. ${QUESTION}`), refusedNote);
  const stored = await lastAssistant(store);
  assert.ok(!/The look is saved/.test(stored), stored);
  assert.ok(stored.endsWith(QUESTION), stored);
  assert.ok(oneQuestion(stored), stored);
});

test('N51: a landed fill + "The look is saved." -> kept', async () => {
  const store = createMemoryStore();
  await seed(store);
  const reply = `The look is saved. ${QUESTION}`;
  await runWith(store, withCalls([fill], reply), landedNote);
  assert.equal(await lastAssistant(store), reply);
});

test('N51: an earlier stored turn\'s landed fill for Julie + "Julie\'s look is saved." with no write now -> kept', async () => {
  const store = createMemoryStore();
  await seed(store, earlierFill('t0', FILL_JULIE));
  const reply = `Julie's look is saved. ${QUESTION}`;
  await runWith(store, withCalls([], reply));
  assert.equal(await lastAssistant(store), reply);
});

test('N51: an earlier landed save of another name does not back "Julie\'s look is saved." with no write now', async () => {
  const store = createMemoryStore();
  await seed(store, earlierFill('t0', FILL_AUNT));
  await runWith(store, withCalls([], `Julie's look is saved. ${QUESTION}`));
  const stored = await lastAssistant(store);
  assert.ok(!/Julie's look is saved/.test(stored), stored);
  assert.ok(stored.endsWith(QUESTION), stored);
});

test('N51: "The look is not saved yet." with no write -> kept', async () => {
  const store = createMemoryStore();
  await seed(store);
  const reply = `The look is not saved yet. ${QUESTION}`;
  await runWith(store, withCalls([], reply));
  assert.equal(await lastAssistant(store), reply);
});

test('N51: a reply that is only the dropped claim gets the gap question, so it is not stored empty', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls([fill], 'The look is saved.'), refusedNote);
  const stored = await lastAssistant(store);
  assert.ok(!/The look is saved/.test(stored), stored);
  assert.ok(/\?$/.test(stored), stored);
});
