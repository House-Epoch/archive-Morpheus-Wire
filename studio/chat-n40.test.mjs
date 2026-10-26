// N40: every build step is said (a folded step and a suppressed Complete notice still store their line); the start never says
// "ready" before Complete; no sentence says a save both ways; no pipeline narration reaches the person.
import test from 'node:test';
import assert from 'node:assert/strict';
import { localReady, localSaves, localWords, oneQuestion, runChatTurn, turnGate, withStepLines, NOTICE_LEAD, MAKING_QUESTION, REPEAT_WINDOW_MS } from './chat.mjs';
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

// 2. A Complete notice whose question the repeat window suppresses still stores its step line and a question.
test('N40 Complete notice, question suppressed by the repeat window: the stored reply is the complete line plus a question', async () => {
  const store = createMemoryStore();
  const prev = 'Got it. What are we making: a comic, a storyboard or a video?';
  await store.appendChat('u1', P, [{ role: 'assistant', content: prev, at: new Date(Date.now() - REPEAT_WINDOW_MS / 2).toISOString() }]);
  await runChatTurn({ person, project: P, text: '', notice: { key: 'run_7:complete', step: 'complete' }, store, ctx: mkCtx(store), callModel: reply('What are we making: a comic, a storyboard or a video?'), model: 'm', questionGuard: true });
  const texts = await assistantTexts(store);
  assert.equal(texts.length, 2, 'the notice stores its reply');
  assert.equal(texts[1], NOTICE_LEAD.complete + ' ' + MAKING_QUESTION);
  assert.ok(oneQuestion(texts[1]), texts[1]);
});

// 3. The started notice leads with its own line; a "ready" sentence the model adds is not said.
test('N40 started notice: a model reply with "Your story is ready." stores the started line and the question, not the ready sentence', async () => {
  const store = createMemoryStore();
  await runChatTurn({ person, project: P, text: '', notice: { key: 'run_8:started', step: 'started' }, store, ctx: mkCtx(store), callModel: reply('Your story is ready. Which look fits Julie?'), model: 'm', questionGuard: true });
  const [stored] = await assistantTexts(store);
  assert.equal(stored, NOTICE_LEAD.started + ' Which look fits Julie?');
});

test('N40 ready claim: a person-turn reply that says the story is ready, with no Complete step seen, keeps only the question', async () => {
  const store = createMemoryStore();
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx: mkCtx(store), callModel: reply('Your story is ready. Which look fits Julie?'), model: 'm', questionGuard: true });
  const [stored] = await assistantTexts(store);
  assert.equal(stored, 'Which look fits Julie?');
});

test('N40 ready claim: once the Complete step is seen for the run, "is ready" stays', () => {
  assert.equal(localReady('Your story is ready. Which look fits Julie?', { completeSeen: true }), 'Your story is ready. Which look fits Julie?');
  assert.equal(localReady('Your story is ready. Which look fits Julie?', { completeSeen: false }), 'Which look fits Julie?');
  // A condition is not a claim.
  assert.equal(localReady('Julie is noted for when the story is ready. Which look fits her?'), 'Julie is noted for when the story is ready. Which look fits her?');
});

// 4. A save said both ways keeps the true half.
test('N40 save contradiction: "already with the rest" and "not saved yet" with no write leaves only the not-saved line', async () => {
  const store = createMemoryStore();
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx: mkCtx(store), callModel: reply('Julie\'s look is already with the rest. Julie\'s look is not saved yet. Which look fits Julie?'), model: 'm', questionGuard: true });
  const [stored] = await assistantTexts(store);
  assert.equal(stored, 'Julie\'s look is not saved yet. Which look fits Julie?');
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

// 5. Pipeline narration is dropped; the question stays.
test('N40 narration: "I\'ll load the steps and check the main cast. Which place first?" leaves "Which place first?"', async () => {
  const store = createMemoryStore();
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx: mkCtx(store), callModel: reply('I\'ll load the steps and check the main cast. Which place first?'), model: 'm', questionGuard: true });
  const [stored] = await assistantTexts(store);
  assert.equal(stored, 'Which place first?');
});

test('N40 narration: the storyboard and making lines are dropped, and the question is added when none is left', () => {
  assert.equal(localWords('I\'ll record a storyboard, then pull the cover steps and the looks we already have. Which look?'), 'Which look?');
  assert.equal(localWords('I\'ll record that we\'re making a comic.'), '');
  assert.equal(localWords('I\'ll load the steps.'), '');
  assert.equal(localWords('I\'ll check whether your story is ready so we can keep going on looks.'), '');
  assert.equal(localWords('I\'m sending it through to be built.'), '');
});

test('N40 narration: a question in a narration sentence is kept', () => {
  assert.equal(localWords('I\'ll check the main cast, which look first?'), 'I\'ll check the main cast, which look first?');
});

test('N40 narration: the started line in BUILDING_NOW form is not dropped by the build-talk rule', () => {
  assert.equal(localWords('Your story is being built now.'), 'Your story is being built now.');
});

// A reply with no question after the narration goes is given the gap question by the turn (never a bare statement).
test('N40 narration: a reply that is only narration gets a question', async () => {
  const store = createMemoryStore();
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx: mkCtx(store), callModel: reply('I\'ll load the steps and check the main cast.'), model: 'm', questionGuard: true });
  const [stored] = await assistantTexts(store);
  assert.ok(oneQuestion(stored), stored);
  assert.ok(!/load the steps/i.test(stored), stored);
});
