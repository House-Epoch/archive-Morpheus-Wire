// N58: a person turn always shows a reply, and one answered-topics record drives every question. Item 1 (never silent), 2 (answeredTopics),
// 3 (making question after Complete only), 4 (near-duplicate by topic), 5 (broken sentences dropped), 6 ("your call" gets a proposal).
// Texts are the nd-23 Part B messages (B2, B10, B11, B14, B16, B20, B21) where the packet gives them.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MAKING_QUESTION, TIMEOUT_LEAD, CAST_FORWARD, answeredTopics, dropFragments, fallbackQuestion, isAnsweredQuestion, runChatTurn, sameTopic,
} from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n58_answered_state';
const U = 'u58';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const CALL = [{ id: 'c1', name: 'projects', args: '{"action":"list"}' }];
// One person turn against a store the test has already seeded (chat history and held notes).
const turnWith = (store, callModel, text) => {
  let skew = 0;
  return runChatTurn({
    person, project: P, text, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolWaitMs: 200, clock: () => Date.now() + skew, log: () => undefined, record: async () => undefined,
    callModel: opts => callModel({ ...opts, moveClock: ms => { skew += ms; } }),
  });
};
// The assistant parts stored for the person's latest message, with text, in order.
const turnParts = async store => {
  const all = await store.readChat(U, P);
  const at = all.map(e => e.role).lastIndexOf('user');
  return all.slice(at + 1).filter(e => e.role === 'assistant' && e.content?.trim());
};
const lastQ = text => [...String(text).matchAll(/[^.!?\n]*\?/g)].at(-1)?.[0].trim() ?? '';
const questionsIn = text => (String(text).match(/\?/g) ?? []).length;

// Item 1 (B12): the invariant. A person turn whose model gives no reply at all still stores a reply with its question for the message.
test('N58 B12 invariant: a person turn with no model text still stores a reply with one question', async () => {
  const store = createMemoryStore();
  await turnWith(store, async () => ({ text: '', calls: [], usage: {} }), 'Yes, go ahead.');
  const parts = await turnParts(store);
  assert.ok(parts.length >= 1, 'a visible reply is stored for the person message');
  const turnText = parts.map(p => p.content).join('\n');
  assert.equal(questionsIn(turnText), 1, turnText);
  assert.ok(lastQ(turnText).length > 0, turnText);
});

// N55 is kept: a turn that stored a question keeps one question for the whole turn, and no stand-in is added on top of it.
test('N58 keeps N55: one question across the turn, no stand-in on top of a stored question', async () => {
  const store = createMemoryStore();
  let n = 0;
  await turnWith(store, async () => {
    n++;
    return n === 1 ? { text: 'I\'ll check the cast now. Which look do you want?', calls: CALL, usage: {} } : { text: '', calls: [], usage: {} };
  }, 'Yes, go ahead.');
  const parts = await turnParts(store);
  const turnText = parts.map(p => p.content).join('\n');
  assert.equal(questionsIn(turnText), 1, turnText);
  assert.ok(!turnText.includes(TIMEOUT_LEAD), turnText);
});

// Item 3 (B14): the form is not asked on a person turn before Complete is seen. The base code asked "What are we making" here (the probe).
test('N58 B14: a finished graph with no Complete step seen does not ask the making question', async () => {
  const store = createMemoryStore();
  await turnWith(store, async () => ({ text: '', calls: [], usage: {} }), 'Yes, go ahead.');
  const turnText = (await turnParts(store)).map(p => p.content).join('\n');
  assert.ok(!turnText.includes(MAKING_QUESTION), turnText);
});
test('N58 B14: the making question is asked only after Complete is seen and only while the form is unanswered', () => {
  assert.notEqual(fallbackQuestion({ finished: true, making: null, complete: false, entries: [] }), MAKING_QUESTION);
  assert.equal(fallbackQuestion({ finished: true, making: null, complete: true, entries: [] }), MAKING_QUESTION);
  assert.notEqual(fallbackQuestion({ finished: true, making: null, complete: true, entries: [{ role: 'user', content: 'A storyboard first.' }] }), MAKING_QUESTION);
});

// Item 2 (B11): Julie and Aunt Mary looks given and noted, so the cast-looks question is closed.
test('N58 answeredTopics: looks given by the person close the cast-looks question (B11)', () => {
  const entries = [
    { role: 'user', content: 'Julie is seventeen, thin, dark hair pulled back.' },
    { role: 'user', content: 'Aunt Mary is in her sixties, grey bun and sharp eyes, she is his aunt.' },
  ];
  const held = [
    { id: 'held_1', name: 'Julie', fields: { role: 'lead', age: '17', look: 'thin, dark hair' }, text: '', at: 'x' },
    { id: 'held_2', name: 'Aunt Mary', fields: { role: 'aunt', age: 'sixties' }, text: '', at: 'x' },
  ];
  const a = answeredTopics(entries, held);
  assert.ok(a.looks.has('Julie') && a.looks.has('Aunt Mary'), [...a.looks].join());
  assert.equal(a.cast, true);
  assert.equal(isAnsweredQuestion(CAST_FORWARD, entries, held), true, CAST_FORWARD);
  assert.equal(isAnsweredQuestion('Shall I sketch how Aunt Mary looks?', entries, held), true);
});

// Item 2 (B16): the form counts as answered once the person named it, even when the making write did not land.
test('N58 answeredTopics: the form the person named is answered (B16)', () => {
  assert.equal(answeredTopics([{ role: 'user', content: 'A storyboard first.' }], []).form, true);
});

// Item 2 (B20): "Aunt Mary still needs a look..." is dropped when her look is answered; the reply keeps its one question.
test('N58 B20: a "still needs" sentence about an answered look is dropped (Aunt Mary)', async () => {
  const store = createMemoryStore();
  await store.appendChat(U, P, [{ role: 'user', content: 'Aunt Mary is in her sixties, grey bun and sharp eyes, she is his aunt.', at: new Date().toISOString() }]);
  await store.writeHeld(U, P, [{ id: 'held_1', name: 'Aunt Mary', fields: { role: 'aunt', age: 'sixties', look: 'grey bun' }, text: '', at: 'x' }]);
  await turnWith(store, async () => ({
    text: 'Aunt Mary still needs a look before the frames can start. Anything you want to change before we go on?', calls: [], usage: {},
  }), 'Yes, go ahead.');
  const shown = (await turnParts(store)).map(p => p.content).join('\n');
  assert.doesNotMatch(shown, /still needs/i, shown);
  assert.equal(lastQ(shown), 'Anything you want to change before we go on?', shown);
});

// Item 4 (B10): the reply's last question repeats the previous reply's open topic (the opening). It is replaced by a different topic.
test('N58 B10: a last question on the same open topic as the previous reply is replaced (by topic, not text)', async () => {
  const store = createMemoryStore();
  // The open question is the previous reply's (no answer between): a Learning notice turn asks the next one on the same opening topic.
  await store.appendChat(U, P, [
    { role: 'assistant', content: 'The first step is done. Shall I sketch the first key moment next?', at: new Date().toISOString() },
  ]);
  let skew = 0;
  await runChatTurn({
    person, project: P, text: '', notice: { step: 'learning', key: 'run58:learning' }, store, ctx: mkCtx(store), model: 'm', questionGuard: true,
    retryWaits: [0, 0], toolWaitMs: 200, clock: () => Date.now() + skew, log: () => undefined, record: async () => undefined,
    callModel: async () => ({ text: 'The first step is done. Shall I sketch the next scene?', calls: [], usage: {} }),
  });
  const stored = (await store.readChat(U, P)).filter(e => e.role === 'assistant' && e.content?.trim()).at(-1).content;
  assert.notEqual(lastQ(stored), 'Shall I sketch the next scene?', stored);
  assert.equal(sameTopic(lastQ(stored), 'Shall I sketch the first key moment next?'), false, stored);
});
test('N58 B2: the same look question is the same topic; a look and a place are not', () => {
  assert.equal(sameTopic('Shall I sketch a few looks from the world of the story, so you can pick one?', 'Shall I sketch a few looks from the world of the story, so you can pick one?'), true);
  assert.equal(sameTopic('Shall I sketch a few looks from the world of the story, so you can pick one?', 'Shall I sketch the main place of the story first?'), false);
});

// Item 5 (B16): a sentence a drop left broken ("The storyboard choice is.") is dropped whole; the question stays.
test('N58 B16: a sentence left as a fragment is dropped whole, the question is kept', () => {
  assert.equal(dropFragments('The storyboard choice is. Shall I sketch a few looks from the world of the story, so you can pick one?'), 'Shall I sketch a few looks from the world of the story, so you can pick one?');
  assert.equal(dropFragments('Got it. Shall I sketch the main place of the story first?'), 'Got it. Shall I sketch the main place of the story first?');
});

// Item 6 (B21): "your call" with no suggestion. The stored reply proposes the first held place and asks to confirm it.
test('N58 B21: a "your call" answer to a place question gets the first held place as the proposal', async () => {
  const store = createMemoryStore();
  await store.appendChat(U, P, [{ role: 'assistant', content: 'Shall I sketch the main place of the story first?', at: new Date().toISOString() }]);
  await store.writeHeld(U, P, [{ id: 'held_1', name: 'Docks', fields: { lighting: 'night' }, text: '', at: 'x' }]);
  await turnWith(store, async () => ({ text: 'Thanks. Shall I sketch the place the story keeps returning to?', calls: [], usage: {} }), 'Your call - suggest one and I\'ll confirm.');
  const shown = (await turnParts(store)).at(-1).content;
  assert.ok(shown.includes('I\'d go with Docks. Shall we go with Docks?'), shown);
  assert.equal(lastQ(shown), 'Shall we go with Docks?', shown);
});
