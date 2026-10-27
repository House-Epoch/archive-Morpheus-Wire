// N45: a yes to a forward question moves on, even at the deadline: the next question is the first question inside that step, and a reply never
// ends with the question it just answered. Chip labels say what a call did (a projects save reads as a save).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { CAST_FORWARD, FORWARD_QUESTION, OPENING_QUESTION, PLACE_QUESTION, fallbackQuestion, oneQuestion, runChatTurn, transcript } from './chat.mjs';
import { TOOLS } from './tools.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n45_forward';
const U = 'u45';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
// A finished project (time points and the graph finished), its making stored: the forward mode of the fallback.
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// Cast notes with no look yet (the cast looks are open), and a place note with its lighting (the places are settled).
const HELD = [
  { id: 'held_1', name: 'Julie', fields: { role: 'lead', age: '17' } },
  { id: 'held_2', name: 'Aunt Mary', fields: { role: 'aunt' } },
  { id: 'held_3', name: 'Cliff road', fields: { lighting: 'dawn' } },
];
const CAST_INNER = 'Shall I sketch our characters, starting with Julie, then Aunt Mary?';
const at = () => new Date().toISOString();
// The chat as the store holds it after the forward question (its stored step) and the person's yes.
const seed = async store => {
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, HELD.map(n => ({ ...n })));
  await store.appendChat(U, P, [
    { role: 'user', content: 'Here is the story.', at: at() },
    { role: 'assistant', content: 'Julie climbs the cliff road at dawn. ' + CAST_FORWARD, forward: 'cast_looks', at: at() },
  ]);
};
const assistantOf = async store => (await store.readChat(U, P)).filter(e => e.role === 'assistant');
const lastAssistant = async store => (await assistantOf(store)).at(-1).content;
const lastQ = text => String(text).split(/(?<=[.!?])\s+/).filter(s => s.endsWith('?')).pop() ?? '';
const turn = (store, callModel, text = 'Yes, go ahead.') => runChatTurn({
  person, project: P, text, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
  log: () => undefined, record: async () => undefined, callModel,
});

// 1. A9 replay: the forward question, "Yes, go ahead.", and a model reply that gives no question (the deadline path stores the same question
// through the fallback). The stored reply ends with the cast-looks inner question, not the forward question it just accepted.
test('N45 A9 replay: a yes to the cast forward question stores the cast-looks inner question, never the forward question again', async () => {
  const store = createMemoryStore();
  await seed(store);
  const callModel = async () => ({ text: 'Got it.', calls: [], usage: {} });
  await turn(store, callModel);
  const stored = await lastAssistant(store);
  assert.equal(lastQ(stored), CAST_INNER, stored);
  assert.notEqual(lastQ(stored), CAST_FORWARD);
  assert.ok(oneQuestion(stored), stored);
  // The yes is on the person's entry: the cast step is accepted and not offered again.
  const user = (await store.readChat(U, P)).filter(e => e.role === 'user').at(-1);
  assert.equal(user.accepted, 'cast_looks');
});

// 1b. The same replay when the reply has no stored step: the yes reads the forward question its text ends with, so the step still starts.
test('N45 A9 replay without a stored step: the yes reads the forward question the reply ends with, and the inner question is stored', async () => {
  const store = createMemoryStore();
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, HELD.map(n => ({ ...n })));
  // The reply carries no `forward` field (as a row stored before the field existed would).
  await store.appendChat(U, P, [
    { role: 'user', content: 'Here is the story.', at: at() },
    { role: 'assistant', content: 'Julie climbs the cliff road at dawn. ' + CAST_FORWARD, at: at() },
  ]);
  const callModel = async () => ({ text: 'Got it.', calls: [], usage: {} });
  await turn(store, callModel);
  const stored = await lastAssistant(store);
  assert.equal(lastQ(stored), CAST_INNER, stored);
  const user = (await store.readChat(U, P)).filter(e => e.role === 'user').at(-1);
  assert.equal(user.accepted, 'cast_looks');
});

// 2. The fallback never returns the forward question of a step the person accepted, whatever the previous reply ended with (the rotation
// used to start at the cast question for a previous reply that ended with a question outside the rotation).
test('N45 fallback: an accepted cast step is never the fallback, even when the previous reply ends outside the rotation', () => {
  const entries = [
    { role: 'assistant', content: 'Here is a look. Shall we go with the coastal look?', at: at() },
    { role: 'user', content: 'Yes, go ahead.', accepted: 'cast_looks', at: at() },
  ];
  const asked = fallbackQuestion({ finished: true, making: 'storyboard', held: HELD, entries, after: 'cast_looks' });
  assert.notEqual(asked, CAST_FORWARD, asked);
  assert.ok(oneQuestion(asked), asked);
  const noAfter = fallbackQuestion({ finished: true, making: 'storyboard', held: HELD, entries });
  assert.notEqual(noAfter, CAST_FORWARD, 'an accepted step is not offered from the rotation either');
});

test('N45 fallback: after a yes to the places, the first question inside places is asked, not the places forward question', () => {
  const entries = [
    { role: 'assistant', content: 'Shall we picture the main places next?', forward: 'world', at: at() },
    { role: 'user', content: 'Yes, go ahead.', accepted: 'world', at: at() },
  ];
  const asked = fallbackQuestion({ finished: true, making: 'storyboard', held: HELD, entries, after: 'world' });
  assert.notEqual(asked, 'Shall we picture the main places next?');
  assert.ok(oneQuestion(asked), asked);
});

test('N45 cast inner question: the top two cast names when known, else the plain form', () => {
  const entries = [{ role: 'user', content: 'Yes, go ahead.', accepted: 'cast_looks', at: at() }];
  const plain = fallbackQuestion({ finished: true, making: 'storyboard', held: [], entries, after: 'cast_looks', started: 'cast_looks' });
  assert.equal(plain, 'Shall I sketch the lead character first?');
  const named = fallbackQuestion({ finished: true, making: 'storyboard', held: HELD, entries, after: 'cast_looks', started: 'cast_looks' });
  assert.equal(named, CAST_INNER);
});

test('N45 storyboard inner question: a yes to the storyboard forward question is followed by the opening question, not the storyboard question', () => {
  const entries = [
    { role: 'assistant', content: FORWARD_QUESTION.storyboard, forward: 'storyboard', at: at() },
    { role: 'user', content: 'Yes, go ahead.', accepted: 'storyboard', at: at() },
  ];
  const asked = fallbackQuestion({ finished: true, making: 'storyboard', held: HELD, entries, after: 'storyboard', started: 'storyboard' });
  assert.notEqual(asked, FORWARD_QUESTION.storyboard);
  assert.ok(oneQuestion(asked), asked);
  assert.equal(asked, OPENING_QUESTION, asked);
});

// 3. The store-time guard: a final reply whose last question equals the previous reply's last question is replaced by the next question.
test('N45 store guard: a final reply that repeats the previous reply\'s last question stores the next question instead', async () => {
  const store = createMemoryStore();
  await seed(store);
  // The previous reply asked a question no topic answers (so the answered-topic check does not catch it); the model repeats it.
  const PREV = 'Shall I sketch the first key moment next?';
  await store.appendChat(U, P, [{ role: 'assistant', content: 'The cliff road is quiet. ' + PREV, at: at() }]);
  const callModel = async () => ({ text: 'Good, thanks for that. ' + PREV, calls: [], usage: {} });
  await turn(store, callModel, 'Tell me more about the cliff.');
  const stored = await lastAssistant(store);
  assert.notEqual(lastQ(stored), PREV, stored);
  assert.ok(oneQuestion(stored), stored);
});

test('N45 store guard: a reply whose question differs from the previous one is stored as written', async () => {
  const store = createMemoryStore();
  await seed(store);
  const reply = 'Good, thanks for that. Shall I sketch the first key moment next?';
  await turn(store, async () => ({ text: reply, calls: [], usage: {} }), 'Tell me more about the cliff.');
  assert.equal(await lastAssistant(store), reply);
});

// 4. The bypass: every fixed question is already asked, so the fallback takes the rotation; a previous reply that ends outside the rotation
// (a proposal confirm) made the rotation start at the cast question, though the person just accepted it.
test('N45 rotation: an accepted cast step is never the rotation fallback, after a proposal confirm and every fixed question asked', () => {
  const at = new Date().toISOString();
  const entries = [
    { role: 'assistant', content: 'Shall we picture the main places next?', at },
    { role: 'assistant', content: 'Shall I sketch the opening moment next?', at },
    { role: 'assistant', content: 'Shall I sketch the first key moment next?', at },
    { role: 'assistant', content: 'Shall I sketch the next scene?', at },
    { role: 'assistant', content: 'Shall we go with the coastal look?', at },
    { role: 'user', content: 'Yes, go ahead.', accepted: 'cast_looks', at },
  ];
  const asked = fallbackQuestion({ finished: true, making: 'storyboard', held: [], entries, after: 'cast_looks' });
  assert.notEqual(asked, CAST_FORWARD, asked);
  assert.ok(oneQuestion(asked), asked);
});

// 5. Chip labels: every tool in the chat tool list has a label in src/studio/chat-labels.ts, and a reloaded call keeps its arguments.
test('N45 every chat tool in the tool list has a chip label in src/studio/chat-labels.ts', () => {
  const src = readFileSync(new URL('../src/studio/chat-labels.ts', import.meta.url), 'utf8');
  for (const t of TOOLS) assert.ok(src.includes(`${t.name}: [`), `${t.name} has no chip label`);
});

test('N45 a reloaded projects call keeps its arguments, so its chip reads as a save', () => {
  const at = new Date().toISOString();
  const args = '{"action":"making","making":"comic"}';
  const rows = [
    { role: 'assistant', content: 'Saved.', tool_calls: [{ id: 'c1', type: 'function', function: { name: 'projects', arguments: args } }], at },
    { role: 'tool', tool_call_id: 'c1', name: 'projects', ok: true, content: 'ok', at },
  ];
  const [msg] = transcript(rows);
  assert.equal(msg.tools[0].args, args);
  assert.equal(msg.tools[0].state, 'ok');
});
