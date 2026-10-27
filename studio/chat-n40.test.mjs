// N40: every build step is said (a folded step and a suppressed Complete notice still store their line); the start never says
// "ready" before Complete; no sentence says a save both ways; no pipeline narration reaches the person.
import test from 'node:test';
import assert from 'node:assert/strict';
import { localReady, localSaves, oneQuestion, runChatTurn, turnGate, withStepLines, NOTICE_LEAD, MAKING_QUESTION, REPEAT_WINDOW_MS } from './chat.mjs';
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
const reply = text => async () => ({ text, calls: [], usage: {} });
const assistantTexts = async store => (await store.readChat('u1', P)).filter(e => e.role === 'assistant' && e.content.trim()).map(e => e.content);

// 1. EJ: a build step is never announced (the progress bar shows it). A folded learning step adds no step line to the person turn's reply,
// and the reply still ends in one question.
test('N40 folded Learning: a person turn that folded the learning step stores the reply with no step line, one question', async () => {
  const store = createMemoryStore();
  const gate = turnGate();
  const key = 'u1:' + P;
  gate.start(key, false);
  gate.fold(key, 'learning');
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx: mkCtx(store), callModel: reply('Which look fits Julie?'), model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  const [stored] = await assistantTexts(store);
  assert.equal(stored, 'Which look fits Julie?');
  assert.doesNotMatch(stored, /\bstep is done\b/i, stored);
  assert.ok(oneQuestion(stored), stored);
});

// The Learning step has no line (NOTICE_LEAD.learning is ''): the reply is kept as it is, whatever words it uses.
test('N40 step line: the Learning step adds no line; a reply that uses the word "learning" is kept as it is', () => {
  assert.equal(NOTICE_LEAD.learning, '');
  assert.equal(withStepLines('The learning part is next. Which look fits Julie?', ['learning']), 'The learning part is next. Which look fits Julie?');
  assert.equal(withStepLines('Which look fits Julie?', ['learning']), 'Which look fits Julie?');
});

// 3. The started notice leads with its own line; a "ready" sentence the model adds is not said.
test('N40 started notice: a model reply with "Your story is ready." stores the started line and the question, not the ready sentence', async () => {
  const store = createMemoryStore();
  await runChatTurn({ person, project: P, text: '', notice: { key: 'run_8:started', step: 'started' }, store, ctx: mkCtx(store), callModel: reply('Your story is ready. Which look fits Julie?'), model: 'm', questionGuard: true });
  const [stored] = await assistantTexts(store);
  assert.equal(stored, NOTICE_LEAD.started + ' Which look fits Julie?');
});

test('N40 ready claim: once the Complete step is seen for the run, "is ready" stays', () => {
  assert.equal(localReady('Your story is ready. Which look fits Julie?', { completeSeen: true }), 'Your story is ready. Which look fits Julie?');
  assert.equal(localReady('Your story is ready. Which look fits Julie?', { completeSeen: false }), 'Which look fits Julie?');
  // A condition is not a claim.
  assert.equal(localReady('Julie is noted for when the story is ready. Which look fits her?'), 'Julie is noted for when the story is ready. Which look fits her?');
});

test('N40 save contradiction: one sentence with both halves collapses to the true half', () => {
  assert.equal(localSaves('Julie\'s look is already with the rest, not saved into the story yet.'), 'Julie\'s look is not saved into the story yet.');
  assert.equal(localSaves('Julie\'s look is already with the rest, not saved into the story yet.', { savedEver: true }), 'Julie\'s look is already with the rest.');
});

test('N40 save contradiction: with a write backed earlier, the positive save stays and the not-saved line goes', () => {
  assert.equal(localSaves('Julie\'s look is already with the rest. Julie\'s look is not saved yet. Which look fits Julie?', { savedEver: true }), 'Julie\'s look is already with the rest. Which look fits Julie?');
});

test('N40 save contradiction: lines about different things are not paired', () => {
  const text = 'Julie\'s look is already with the rest.\nAunt Mary\'s look is not saved yet.';
  assert.equal(localSaves(text), text);
});

