// N84 (lead ruling): an invalid pending question is corrected, not replaced by a new one. A notice keeps the pending question when it is valid;
// when it breaks an invariant (the pre-Verifying change gate, an answered topic) the notice ends with the corrected pending question: the reply's
// own proposal as a question ("I'd go with Julie." -> "Shall we go with Julie?"), else the picker's question. The previous reply's guard makes the same correction.
import test from 'node:test';
import assert from 'node:assert/strict';
import { CHANGE_QUESTION, correctedPending, correctedQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n84';
const U = 'u84';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const NOTICE = (key, step) => ({ role: 'user', notice: true, notice_key: key, content: `[Build notice] ${step}`, at: at() });
const DEFER = "Your call - suggest one and I'll confirm.";
const WHO = 'Who should we picture first?';
const julie = { id: 'held_1', name: 'Julie', fields: { role: 'lead', age: '17' } };

// nc-42 B5-B6 with the change gate pending: the proposal and the gate came in one reply before the Relating notice.
const GATE_PENDING = [
  A(`What is the look of the lighthouse?\n\n${WHO}`),
  Uq(DEFER),
  A(`I'd go with Julie. ${CHANGE_QUESTION}`),
];
// The same turns with the proposal as the last question (valid pending).
const PROPOSAL_PENDING = [
  A(`What is the look of the lighthouse?\n\n${WHO}`),
  Uq(DEFER),
  A("I'd go with Julie. Shall we go with Julie?"),
];

test('N84: the change gate pending before Verifying is corrected to the reply\'s own proposal', () => {
  assert.equal(correctedPending(GATE_PENDING.at(-1).content, GATE_PENDING, { held: [julie], verified: false }), 'Shall we go with Julie?');
});

test('N84: a valid pending question is kept verbatim', () => {
  assert.equal(correctedPending(PROPOSAL_PENDING.at(-1).content, PROPOSAL_PENDING, { held: [julie], verified: false }), 'Shall we go with Julie?');
  // A gap question that passes every invariant is kept verbatim, whatever the verified state.
  const placeHistory = [A('What is the look of the lighthouse?'), Uq('Julie, a lead, 17.'), A('Which place is it set in?')];
  assert.equal(correctedPending('Which place is it set in?', placeHistory, { held: [julie], verified: false }), 'Which place is it set in?');
});

test('N84: no pending question gives null', () => {
  assert.equal(correctedPending('Got it.', [A('Got it.')], {}), null);
  assert.equal(correctedPending('', [], {}), null);
});

test('N84: a reply with no proposal corrects the gate to the picker question, never to the gate', () => {
  const history = [A(`What is the look of the lighthouse?\n\n${WHO}`), Uq('Hmm.'), A(`Got it. ${CHANGE_QUESTION}`)];
  const q = correctedPending(`Got it. ${CHANGE_QUESTION}`, history, { held: [julie], verified: false });
  assert.ok(q, 'an open question is picked');
  assert.notEqual(q, CHANGE_QUESTION);
});

test('N84: the previous reply\'s guard makes the same correction (correctedQuestion)', () => {
  const check = { history: [A(`What is the look of the lighthouse?\n\n${WHO}`), Uq(DEFER)], held: [julie], verified: false, notice: false, proposalTurn: false };
  assert.equal(correctedQuestion(`I'd go with Julie. ${CHANGE_QUESTION}`, check, {}), 'Shall we go with Julie?');
  // A proposal that was already tried is skipped; the picker's question stands in for it.
  const tried = correctedQuestion(`I'd go with Julie. ${CHANGE_QUESTION}`, check, { skip: ['Shall we go with Julie?'] });
  assert.notEqual(tried, 'Shall we go with Julie?');
  assert.notEqual(tried, CHANGE_QUESTION);
});

test('N84 B5-B6: a Relating notice over the gate pending ends "Shall we go with Julie?"', async () => {
  const store = createMemoryStore();
  await store.appendChat(U, P, GATE_PENDING);
  await runChatTurn({
    person, project: P, text: '', notice: { key: 'pg_84:relating', step: 'relating' }, store,
    ctx: {
      person, project: P, store,
      sa: async () => ok({ projects: [{ project_id: P, name: 'Lighthouse' }], time_points: 4, living_stage_complete: true }),
      activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_84', project_id: P, status: 'awaiting_approval' }),
      pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
    },
    callModel: async () => ({ text: `The second step is done. ${CHANGE_QUESTION}`, calls: [], usage: {} }),
    model: 'm', questionGuard: true, retryWaits: [0, 0], record: async () => undefined, log: () => undefined,
  });
  const stored = (await store.readChat(U, P)).filter(e => e.role === 'assistant').at(-1).content;
  assert.ok(stored.endsWith('Shall we go with Julie?'), stored);
  assert.doesNotMatch(stored, /Anything you want to change/, stored);
});

test('N84 B5-B6: a valid pending proposal is kept verbatim by the notice', async () => {
  const store = createMemoryStore();
  await store.appendChat(U, P, PROPOSAL_PENDING);
  await runChatTurn({
    person, project: P, text: '', notice: { key: 'pg_84:relating', step: 'relating' }, store,
    ctx: {
      person, project: P, store,
      sa: async () => ok({ projects: [{ project_id: P, name: 'Lighthouse' }], time_points: 4, living_stage_complete: true }),
      activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_84', project_id: P, status: 'awaiting_approval' }),
      pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
    },
    callModel: async () => ({ text: 'The second step is done. Which place is it set in?', calls: [], usage: {} }),
    model: 'm', questionGuard: true, retryWaits: [0, 0], record: async () => undefined, log: () => undefined,
  });
  const stored = (await store.readChat(U, P)).filter(e => e.role === 'assistant').at(-1).content;
  assert.ok(stored.endsWith('Shall we go with Julie?'), stored);
});
