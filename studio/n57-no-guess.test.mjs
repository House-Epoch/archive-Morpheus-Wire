// N57: no guessing. A sentence is a question only when it ends with "?"; a statement that starts with a question word is kept unchanged and
// never re-punctuated; the "just as you said" phrase alone is dropped and the rest of its line stays. Rows K1-K8 are the CN56 over-drop controls.
import test from 'node:test';
import assert from 'node:assert/strict';
import { MAKING_QUESTION, localQuestion, lastQuestionOnly, oneQuestion, runChatTurn, unsaidClaim } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n57_no_guess';
const U = 'u57';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// One model reply with no tool call, guarded by the question rules; returns the assistant text stored for the turn.
const replyWith = async (text, { person: said = 'Here is my script, build it.' } = {}) => {
  const store = createMemoryStore();
  await runChatTurn({
    person, project: P, text: said, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolWaitMs: 200, clock: Date.now, log: () => undefined,
    record: async () => undefined, callModel: async () => ({ text, calls: [], usage: {} }),
  });
  const all = await store.readChat(U, P);
  const at = all.findIndex(e => e.role === 'user');
  return all.slice(at + 1).filter(e => e.role === 'assistant' && e.content?.trim()).map(e => e.content).join('\n');
};

// K1: a statement that starts with "How" sits before the one question. It is kept, and the question stays last.
test('N57 K1: a "How ..." statement before the one question is kept', async () => {
  const stored = await replyWith('The lighthouse keeps its own hours. How the light falls matters most here. Shall I sketch the main place of the story first?');
  assert.ok(stored.includes('How the light falls matters most here.'), stored);
  assert.ok(stored.endsWith('Shall I sketch the main place of the story first?'), stored);
  assert.equal(oneQuestion(stored), true, stored);
});

// K1b: a standalone "How ..." statement is kept as a statement, never re-punctuated into a question.
test('N57 K1b: a standalone "How ..." statement keeps its period and gets the gap question', async () => {
  const stored = await replyWith('How the light falls matters most here.');
  assert.ok(stored.startsWith('How the light falls matters most here.'), stored);
  assert.ok(!stored.includes('here?'), stored);
  assert.equal(oneQuestion(stored), true, stored);
});

test('N57 K1b unit: a reply with no "?" keeps its text and gets the question appended', () => {
  assert.equal(localQuestion('How the light falls matters most here.', 'Which place first?'), 'How the light falls matters most here.\n\nWhich place first?');
  assert.equal(localQuestion('Julie is seventeen.', MAKING_QUESTION), 'Julie is seventeen.\n\n' + MAKING_QUESTION);
});

// K2: an exclamatory-looking statement with "What" is kept; only the question stays.
test('N57 K2: a "What ..." statement is kept', async () => {
  const stored = await replyWith('What a night it was for Julie. Shall I sketch the main place of the story first?');
  assert.ok(stored.includes('What a night it was for Julie.'), stored);
  assert.ok(stored.endsWith('Shall I sketch the main place of the story first?'), stored);
});

// K3: a "Who ..." statement is kept.
test('N57 K3: a "Who ..." statement is kept', async () => {
  const stored = await replyWith('Who she trusts is the heart of it. Shall I sketch the main place of the story first?');
  assert.ok(stored.includes('Who she trusts is the heart of it.'), stored);
  assert.ok(stored.endsWith('Shall I sketch the main place of the story first?'), stored);
});

// K4: an auxiliary-led statement ("Is ...") with a period is a statement, so it is kept.
test('N57 K4: an "Is ..." statement with a period is kept', async () => {
  const stored = await replyWith('Is it any wonder she runs. Shall I sketch the main place of the story first?');
  assert.ok(stored.includes('Is it any wonder she runs.'), stored);
  assert.ok(stored.endsWith('Shall I sketch the main place of the story first?'), stored);
});

// K5: a "Where ..." statement is kept.
test('N57 K5: a "Where ..." statement is kept', async () => {
  const stored = await replyWith('Where the road ends, the lighthouse begins. Shall I sketch the main place of the story first?');
  assert.ok(stored.includes('Where the road ends, the lighthouse begins.'), stored);
  assert.ok(stored.endsWith('Shall I sketch the main place of the story first?'), stored);
});

// K7: a statement with "not saved yet" and a question after it: both kept verbatim.
test('N57 K7: a not-saved statement and a question are both kept verbatim', () => {
  const text = 'Julie\'s look is not saved yet. Which place first?';
  assert.equal(localQuestion(text), text);
});

// K8: a bullet list with no period above the question is unchanged.
test('N57 K8: a bullet list above the question is unchanged', () => {
  const text = '- Warm coat\n- Grey hoodie\n\nWhich one fits Julie?';
  assert.equal(localQuestion(text), text);
});

// Only a sentence that ends with "?" is a question: the last one is kept and moved last, the earlier ones are dropped as questions.
test('N57: the earlier "?" sentences are dropped, a statement is never added or changed', () => {
  assert.equal(lastQuestionOnly('Is this a quiet mystery? Which place first?'), 'Which place first?');
  assert.equal(lastQuestionOnly('Good. Which place first? Got it'), 'Good. Got it\n\nWhich place first?');
});

// B16 live path: the made-up phrase goes, the bullet's words stay.
test('N57 B16: "- Save it again, just as you said" keeps the bullet and drops only the phrase', async () => {
  const stored = await replyWith('Julie is seventeen, thin.\n- Save it again, just as you said\n- Change something first\n\nShould I save **Julie**\'s look again?');
  assert.ok(stored.includes('- Save it again\n'), stored);
  assert.ok(!/just as you said/.test(stored), stored);
  assert.ok(stored.includes('- Change something first'), stored);
});

test('N57 B16: the person did ask for it, so the phrase is kept', async () => {
  const stored = await replyWith('Julie is seventeen, thin.\n- Save it again, just as you said\n\nShould I save **Julie**\'s look again?', { person: 'Please save it again.' });
  assert.ok(stored.includes('just as you said'), stored);
});

test('N57 B16 unit: a "you said" with no attribution phrase is still a claim', () => {
  assert.equal(unsaidClaim('You said yes to Aunt Mary before.'), true);
  assert.equal(unsaidClaim('- Save it again, just as you said'), false);
});
