// N57: no guessing. A sentence is a question only when it ends with "?"; a statement that starts with a question word is kept unchanged and
// never re-punctuated; the "just as you said" phrase alone is dropped and the rest of its line stays. Rows K1-K8 are the CN56 over-drop controls.
import test from 'node:test';
import assert from 'node:assert/strict';
import { MAKING_QUESTION, oneQuestion, runChatTurn, unsaidClaim } from './chat.mjs';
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

test('N57 B16: the person did ask for it, so the phrase is kept', async () => {
  const stored = await replyWith('Julie is seventeen, thin.\n- Save it again, just as you said\n\nShould I save **Julie**\'s look again?', { person: 'Please save it again.' });
  assert.ok(stored.includes('just as you said'), stored);
});

test('N57 B16 unit: a "you said" with no attribution phrase is still a claim', () => {
  assert.equal(unsaidClaim('You said yes to Aunt Mary before.'), true);
  assert.equal(unsaidClaim('- Save it again, just as you said'), false);
});
