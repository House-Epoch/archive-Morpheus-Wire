// N51b: every "did a write land" check reads landedRow, so a refused write (accepted false) backs no note or save claim. While a build runs,
// the reply asks no approval question (B1 replay) and offers no start.
import test from 'node:test';
import assert from 'node:assert/strict';
import { oneQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n51b';
const U = 'u51b';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const julie = { id: 'n1', node: 'n1', name: 'Julie', kind: 'character', fields: {} };
const FILL_JULIE = JSON.stringify({ action: 'write', node: 'Julie', fields: { appearance: 'seventeen, thin' } });
const NOTE = JSON.stringify({ action: 'note', text: 'Julie is seventeen.' });
const QUESTION = 'Shall I sketch the main place of the story first?';
const at = () => new Date().toISOString();

// note: null is a write the graph refused (the tool returns accepted false, with no throw).
const mkCtx = (store, { note = async () => null, building = null } = {}) => ({
  person, project: P, store,
  sa: async name => (name === 'story_atom_find' ? ok({ nodes: [julie] }) : name === 'story_atom_node' ? ok({ node: julie }) : ok({ projects: [{ project_id: P, name: 'Julie Opening' }] })),
  activeBuild: async () => building,
  graphNote: { status: async () => ({ running: true }), start: async () => ({ running: true }), note, receipt: async () => null },
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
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
// A save from an earlier stored turn that landed (ok and accepted).
const earlierFill = (id, args) => [
  { role: 'assistant', content: '', tool_calls: [{ id, type: 'function', function: { name: 'fill_fields', arguments: args } }], at: at() },
  { role: 'tool', tool_call_id: id, name: 'fill_fields', ok: true, structured: { accepted: true }, content: '', at: at() },
  { role: 'assistant', content: 'Noted for the picture.', at: at() },
];
// Calls on the first model call, then the reply on every later one.
const withCalls = (calls, reply) => { let n = 0; return async () => (++n === 1 ? { text: '', calls, usage: {} } : { text: reply, calls: [], usage: {} }); };
const runWith = (store, callModel, ctxOpts) => runChatTurn({
  person, project: P, text: 'She has a grey look.', notice: null, store, ctx: mkCtx(store, ctxOpts), model: 'm', questionGuard: true, retryWaits: [0, 0],
  toolWaitMs: 200, record: async () => undefined, callModel,
});
const lastAssistant = async store => (await store.readChat(U, P)).filter(e => e.role === 'assistant').at(-1).content;
const fill = { id: 'f1', name: 'fill_fields', args: FILL_JULIE };
const note = { id: 'g1', name: 'graph_note', args: NOTE };

// B1 replay and the build-time offer: a build that runs, by the card (activeBuild) or by its stored started notice.
const RUNNING = { project: P, status: 'running' };
const startedNotice = [
  { role: 'user', notice: true, notice_key: 'r1:started', content: 'The build has started.', at: at() },
  { role: 'assistant', content: 'Your story is being made now. Shall I sketch a few looks from the world of the story, so you can pick one?', at: at() },
];

test('N51b K: a refused graph_note + "I\'ve noted the detail for the picture." -> the claim is dropped, the question stays', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls([note], `I've noted the detail for the picture. ${QUESTION}`), { note: async () => null });
  const stored = await lastAssistant(store);
  assert.ok(!/noted the detail/.test(stored), stored);
  assert.ok(stored.endsWith(QUESTION), stored);
});

test('N51b K: a refused fill_fields write + "I\'ve noted the detail for the picture." -> the claim is dropped', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls([fill], `I've noted the detail for the picture. ${QUESTION}`), { note: async () => null });
  const stored = await lastAssistant(store);
  assert.ok(!/noted the detail/.test(stored), stored);
  assert.ok(stored.endsWith(QUESTION), stored);
});

test('N51b K control: a graph_note that landed + "I\'ve noted the detail for the picture." -> kept', async () => {
  const store = createMemoryStore();
  await seed(store);
  const reply = `I've noted the detail for the picture. ${QUESTION}`;
  await runWith(store, withCalls([note], reply), { note: landedNote });
  assert.equal(await lastAssistant(store), reply);
});

test('N51b L: a refused fill_fields write + the save pair -> only the not-saved line is stored', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls([fill], `The look is already with the rest. The look is not saved yet. ${QUESTION}`), { note: async () => null });
  const stored = await lastAssistant(store);
  assert.ok(!/already with the rest/.test(stored), stored);
  assert.ok(/The look is not saved yet\./.test(stored), stored);
  assert.ok(stored.endsWith(QUESTION), stored);
});

test('N51b L control: an earlier stored save that landed backs the positive half of the save pair -> the not-saved clause goes', async () => {
  const store = createMemoryStore();
  await seed(store, earlierFill('t0', FILL_JULIE));
  await runWith(store, withCalls([], `The look is already with the rest. The look is not saved yet. ${QUESTION}`));
  const stored = await lastAssistant(store);
  assert.ok(/already with the rest/.test(stored), stored);
  assert.ok(!/not saved yet/.test(stored), stored);
});

test('N51b B1 replay: a build running (card reads running) + "Shall I make it, or change something first?" -> no approval question; a gap question stands', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls([], 'Shall I make it, or change something first?'), { building: RUNNING });
  const stored = await lastAssistant(store);
  assert.ok(!/make it|change something first/i.test(stored), stored);
  assert.ok(stored.endsWith('?'), stored);
  assert.ok(oneQuestion(stored), stored);
});

test('N51b B1 replay: a build whose started notice is stored and not Complete -> "Ready to build?" is replaced by a gap question', async () => {
  const store = createMemoryStore();
  await seed(store, startedNotice);
  await runWith(store, withCalls([], 'Ready to build? Shall I sketch the main place of the story first?'), {});
  const stored = await lastAssistant(store);
  assert.ok(!/ready to build/i.test(stored), stored);
  assert.ok(oneQuestion(stored), stored);
  assert.ok(stored.endsWith('?'), stored);
});

test('N51b: a build running + "I can start it now." offer is dropped; the gap question stays', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls([], `I can start it now. Shall I sketch a few looks from the world of the story, so you can pick one?`), { building: RUNNING });
  const stored = await lastAssistant(store);
  assert.ok(!/I can start/.test(stored), stored);
  assert.ok(stored.endsWith('?'), stored);
});

test('N51b control: no build running -> "Shall I make it, or change something first?" is not touched by the build guard', async () => {
  const store = createMemoryStore();
  await seed(store);
  const reply = 'Shall I make it, or change something first?';
  await runWith(store, withCalls([], reply), {});
  assert.equal(await lastAssistant(store), reply);
});
