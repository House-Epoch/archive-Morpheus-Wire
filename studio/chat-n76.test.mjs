// N76: one final-invariants stage ends every reply (I1 one question, last; I2 its topic not answered; I3 not the previous reply's question;
// I4 no re-proposal of an accepted or declined option; I5 no production or review step while the form, places or cast is open). A later guard's
// replacement is checked against these rules, and the question is picked by nextOpenQuestion.
import test from 'node:test';
import assert from 'node:assert/strict';
import { PLACE_QUESTION, MAKING_QUESTION, brokenInvariant, nextOpenQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const DESC = 'Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.';
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const A = content => ({ role: 'assistant', content });
const U = content => ({ role: 'user', content });
const replyOf = async store => {
  const all = await store.readChat('u1', P);
  const last = all.findLastIndex(e => e.role === 'user');
  return all.slice(last + 1).filter(e => e.role === 'assistant' && String(e.content ?? '').trim()).map(e => e.content).join('\n\n');
};
const says = text => async ({ onText }) => { if (onText) onText(text); return { text, calls: [], usage: {} }; };
const turn = async (store, text, model) => {
  await runChatTurn({ person, project: P, text, store, ctx: mkCtx(store), callModel: says(model), model: 'm', questionGuard: true });
  return replyOf(store);
};

test('N76 turn 4b0aedf8: a place answered earlier, then "answered_question" + "production_step" never ends on the place question', async () => {
  const store = createMemoryStore();
  await store.appendChat('u1', P, [A(PLACE_QUESTION), U(DESC)]);
  const before = await store.readChat('u1', P);
  const reply = await turn(store, 'Got it, next.', `Got it. ${PLACE_QUESTION}`);
  assert.doesNotMatch(reply, /\bwhich place\b/i, reply);
  assert.equal(brokenInvariant(reply, { history: before, held: [], script: '', making: null }), 0, reply);
});

test('N76 L36-B: an accepted "Lighthouse" is not proposed again after a yes', async () => {
  const store = createMemoryStore();
  await store.appendChat('u1', P, [
    A("I'd go with Lighthouse. Shall we go with Lighthouse?"), U('Yes, go ahead.'),
    A('Got it. Which look should the pictures have?'), U('Your call - suggest one and I\'ll confirm.'),
  ]);
  const before = await store.readChat('u1', P);
  const reply = await turn(store, 'Your call - suggest one and I\'ll confirm.', "I'd go with lighthouse. Shall we go with lighthouse?");
  assert.doesNotMatch(reply, /shall we go with lighthouse/i, reply);
  assert.equal(brokenInvariant(reply, { history: before, held: [], script: '', making: null }), 0, reply);
});

test('N76 I1: two questions, or a prose sentence after the question, break the invariant', () => {
  assert.equal(brokenInvariant('Got it. Which look? Which place?', { history: [] }), 1);
  assert.equal(brokenInvariant('Which look fits her? Good, we go on.', { history: [] }), 1);
});

test('N76 I2: a question whose topic the person already answered breaks the invariant', () => {
  assert.equal(brokenInvariant(PLACE_QUESTION, { history: [A(PLACE_QUESTION), U(DESC)], held: [] }), 2);
});

test('N76 I3: the previous reply\'s last question is not asked again', () => {
  const history = [A('Shall we picture the main places next?')];
  assert.equal(brokenInvariant('Shall we picture the main places next?', { history }), 3);
});

test('N76 I4: an option the person accepted is not re-proposed', () => {
  const history = [
    A("I'd go with Lighthouse. Shall we go with Lighthouse?"), U('Yes, go ahead.'),
    A('Got it. Which look should the pictures have?'),
  ];
  assert.equal(brokenInvariant('Shall we go with Lighthouse?', { history }), 4);
});

test('N76 I5: a production step is not asked while the form is not set', () => {
  assert.equal(brokenInvariant('Shall we start the first frame with Julie?', { history: [], making: null }), 5);
});

test('N76: a valid question passes every invariant, and nextOpenQuestion returns one that passes', () => {
  assert.equal(brokenInvariant(MAKING_QUESTION, { history: [] }), 0);
  const q = nextOpenQuestion([A(PLACE_QUESTION), U(DESC)], [], { making: null });
  assert.ok(q, 'a question is picked');
  assert.equal(brokenInvariant(q, { history: [A(PLACE_QUESTION), U(DESC)], held: [], making: null }), 0, q);
});
