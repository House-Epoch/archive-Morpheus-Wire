// N32: a short message that says yes inside a sentence ("I already said: Yes, go ahead.") counts as a yes to the offered forward step;
// a message with a negation or a hedge, or a long one, does not.
import test from 'node:test';
import assert from 'node:assert/strict';
import { CAST_FORWARD, isYes, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});

test('isYes: the short yes forms still count, as before', () => {
  for (const t of ['yes', 'Yes.', 'yes, go ahead', 'go ahead', 'sure', 'OK', 'do it', 'sounds good']) assert.equal(isYes(t), true, t);
});

test('isYes: a short message with an affirmative as a whole word or phrase, and no negation, is a yes', () => {
  assert.equal(isYes('I already said: Yes, go ahead.'), true);
  assert.equal(isYes('Yes please'), true);
  assert.equal(isYes('yeah let\'s do it'), true);
  assert.equal(isYes('Please do, sounds good'), true);
});

test('isYes: a negation, a hedge or a long message is not a yes', () => {
  assert.equal(isYes('No, not yet'), false, 'negation');
  assert.equal(isYes('Yes but change the colour first'), false, 'but');
  assert.equal(isYes('Yes, wait'), false, 'wait');
  assert.equal(isYes('Yes, later'), false, 'later');
  assert.equal(isYes('Yes, do it instead'), false, 'instead');
  assert.equal(isYes('Yes, I don\'t think so'), false, 'don\'t');
  assert.equal(isYes('Peeling white paint off the old wooden door, the chipped edges look rough, so yes ok do it once the sanding is finished next week.'), false, 'over 80 characters');
  assert.equal(isYes(''), false);
  assert.equal(isYes('Julie is about five.'), false, 'no affirmative');
});

test('isYes: matches whole words only, so "know" is not the negation "no"', () => {
  assert.equal(isYes('I know that already, go on'), false, 'no affirmative as a whole word');
  assert.equal(isYes('Yes, I know'), true, '"know" is not the negation "no"');
});

test('a yes sentence inside a longer message starts the offered step, the same as a plain yes', async () => {
  const store = createMemoryStore();
  await store.appendChat('u1', P, [{ role: 'assistant', content: 'Good. ' + CAST_FORWARD, forward: 'cast_looks', at: new Date().toISOString() }]);
  const ctx = mkCtx(store);
  const seen = [];
  const callModel = async (...args) => { seen.push(JSON.stringify(args)); return { text: 'Noted.', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: 'I already said: Yes, go ahead.', store, ctx, callModel, model: 'm', questionGuard: true });
  assert.ok(seen.some(c => /The person said yes to cast looks/.test(c)), 'the offered step is named as accepted in a model call');
});
