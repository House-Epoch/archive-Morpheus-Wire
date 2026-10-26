// N83 (lead rulings, nc-42 B5-B7): (1) a notice turn keeps the pending question (the last assistant question no person message has answered),
// (2) a deferred who-first stays settled and a yes to the chat's proposal in the deferral's own reply is not read against a notice's question,
// (3) the change gate ("Anything you want to change before we go on?") is asked only after the Verifying step is done for the run.
import test from 'node:test';
import assert from 'node:assert/strict';
import { CHANGE_QUESTION, answeredTopics, brokenInvariant, nextOpenQuestion, pendingQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n83';
const U = 'u83';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const NOTICE = (key, step) => ({ role: 'user', notice: true, notice_key: key, content: `[Build notice] ${step}`, at: at() });
const DEFER = "Your call - suggest one and I'll confirm.";
const WHO = 'Who should we picture first?';
const LOOK_Q = 'Shall we pin down how each main character looks next?';
// The key a yes that started the cast looks step carries: questionKey of its inner question (lower case, no punctuation).
const keyOf = s => s.toLowerCase().replace(/[^a-z0-9' ]+/g, ' ').replace(/\s+/g, ' ').trim();
const julie = { id: 'held_1', name: 'Julie', fields: { role: 'lead', age: '17' } };

// nc-42 B1-B6 as the chat stores them: the who-first question, the deferral, the chat's proposal, then the Relating notice's reply.
// With the N83 fix the notice reply keeps the pending proposal ("The second step is done. Shall we go with Julie?").
const B5_B6_FIXED = [
  A(`What is the look of the lighthouse?\n\n${WHO}`),
  Uq(DEFER),
  A("I'd go with Julie. Shall we go with Julie?"),
  NOTICE('pg_83:relating', 'relating'),
  A('The second step is done. Shall we go with Julie?'),
];
// The same turns as nc-42 stored them: the notice reply replaced the proposal with the look question.
const B6_AS_STORED = [
  A(`What is the look of the lighthouse?\n\n${WHO}`),
  Uq(DEFER),
  A("I'd go with Julie. Shall we go with Julie?"),
  NOTICE('pg_83:relating', 'relating'),
  A(`The second step is done. ${LOOK_Q}`),
];

test('N83 ruling 1: the pending question is the last assistant question no person message has answered', () => {
  assert.equal(pendingQuestion(B5_B6_FIXED), 'Shall we go with Julie?');
  assert.equal(pendingQuestion(B6_AS_STORED), LOOK_Q);
});

test('N83 ruling 1: a person message after the question answers it, so nothing is pending', () => {
  assert.equal(pendingQuestion([...B5_B6_FIXED, Uq('Yes, go ahead.')]), null);
  assert.equal(pendingQuestion([A('Got it.')]), null);
  assert.equal(pendingQuestion([]), null);
});

test('N83 ruling 1: a notice entry is not a person message, so the pending question survives it', () => {
  assert.equal(pendingQuestion([...B5_B6_FIXED, NOTICE('pg_83:verifying', 'verifying')]), 'Shall we go with Julie?');
});

test('N83 B5-B7: the "Yes, go ahead." to the kept proposal settles who first (the proposal is accepted, not re-asked)', () => {
  const history = [...B5_B6_FIXED, Uq('Yes, go ahead.')];
  assert.equal(answeredTopics(history, [julie], '').firstSubject, true);
  // I2: the who-first question is not asked again once the first subject is settled, even as the cast looks step's inner question (started).
  assert.equal(brokenInvariant(WHO, { history, held: [julie], script: '', making: null, started: keyOf(WHO) }), 2);
});

test('N83 B7: the who-first question is an I2 break after the Relating notice, though a yes started the cast looks step', () => {
  // The stored nc-42 history: the look question was the notice's, so the yes answered it and the step's inner question was the who-first one.
  const history = [...B6_AS_STORED, Uq('Yes, go ahead.')];
  assert.equal(brokenInvariant(WHO, { history, held: [julie], script: '', making: null, started: keyOf(WHO) }), 2);
});

test('N83 ruling 3: the change gate is an I8 break until the Verifying step is done', () => {
  assert.equal(brokenInvariant(`Got it.\n\n${CHANGE_QUESTION}`, { history: [], held: [], script: '', verified: false }), 8);
  assert.equal(brokenInvariant(`Got it.\n\n${CHANGE_QUESTION}`, { history: [], held: [], script: '', verified: true }), 0);
});

test('N83 ruling 3: nextOpenQuestion never picks the change gate during Relating', () => {
  for (const history of [[], B5_B6_FIXED]) {
    const q = nextOpenQuestion(history, [julie], { making: null, script: '', verified: false, notice: true });
    assert.notEqual(q, CHANGE_QUESTION, q);
    assert.ok(q, 'an open question is still picked');
  }
});

test('N83 ruling 3: a notice during a pending yes/no proposal keeps the proposal (no change gate, no new question)', async () => {
  const store = createMemoryStore();
  await store.appendChat(U, P, [A(`${WHO}`), Uq(DEFER), A("I'd go with Julie. Shall we go with Julie?")]);
  const reply = `The second step is done. ${CHANGE_QUESTION}`;
  await runChatTurn({
    person, project: P, text: '', notice: { key: 'pg_83:relating', step: 'relating' }, store,
    ctx: {
      person, project: P, store,
      sa: async () => ok({ projects: [{ project_id: P, name: 'Lighthouse' }], time_points: 4, living_stage_complete: true }),
      activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_83', project_id: P, status: 'awaiting_approval' }),
      pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
    },
    callModel: async () => ({ text: reply, calls: [], usage: {} }),
    model: 'm', questionGuard: true, retryWaits: [0, 0], record: async () => undefined, log: () => undefined,
  });
  const stored = (await store.readChat(U, P)).filter(e => e.role === 'assistant').at(-1).content;
  assert.ok(stored.endsWith('Shall we go with Julie?'), stored);
  assert.doesNotMatch(stored, /Anything you want to change/, stored);
});
