// N25: a folded build step adds no step line (EJ: steps are never announced; Complete keeps its line); a reply that repeats the previous one (within 90 s) is withdrawn;
// a notice that comes while another notice turn runs is folded into that turn, so the two steps get one reply.
import test from 'node:test';
import assert from 'node:assert/strict';
import { oneQuestion, runChatTurn, sameReply, turnGate, withStepLines, REPEAT_WINDOW_MS } from './chat.mjs';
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

// EJ: the build steps (learning, relating, verifying) are never announced; the progress bar shows them. Only the started, complete,
// open and skill lines remain.
test('withStepLines: the build steps add no line; the complete line still comes first; a step the reply already says gets none', () => {
  assert.equal(withStepLines('Which look fits Julie?', ['verifying', 'relating']), 'Which look fits Julie?');
  assert.equal(withStepLines('Which look fits Julie?', ['learning', 'relating', 'verifying']), 'Which look fits Julie?');
  assert.equal(withStepLines('Which look fits Julie?', ['complete']), 'Your story is complete. Which look fits Julie?');
  assert.equal(withStepLines('Which look fits Julie?', ['verifying', 'complete']), 'Your story is complete. Which look fits Julie?');
  assert.equal(withStepLines('Your story is complete. Which look fits Julie?', ['complete']), 'Your story is complete. Which look fits Julie?');
  assert.equal(withStepLines('Which look fits Julie?', []), 'Which look fits Julie?', 'no folded step: the reply is unchanged');
});

test('sameReply: the same text, aside from case and spacing, or 85% of the sentences shared; not less', () => {
  assert.equal(sameReply('Got it.  Shall I sketch the main place of the story first?', 'got it. shall i sketch the main place of the story first?'), true);
  const six = ['One is here.', 'Two is here.', 'Three is here.', 'Four is here.', 'Five is here.', 'Six is here.'];
  const seven = [...six, 'Seven is here.'];
  // 6 of the 7 sentences in both: 0.857, a repeat. 5 of 6: 0.833, not one.
  assert.equal(sameReply(seven.join(' '), [...six.slice(0, 4), 'Other one.', 'Other two.', 'Seven is here.'].join(' ')), false, '5 of 7 shared is not a repeat');
  assert.equal(sameReply(seven.join(' '), [...six, 'Eight is here.'].join(' ')), true, '6 of 7 shared is a repeat');
  assert.equal(sameReply(six.join(' '), [...six.slice(0, 4), 'A.', 'B.'].join(' ')), false, '4 of 6 shared is not a repeat');
  assert.equal(sameReply('', ''), false);
});

test('fold Relating + Verifying into one person turn whose model text ignores them: the stored reply has no step line, one question', async () => {
  const store = createMemoryStore();
  const ctx = mkCtx(store);
  const gate = turnGate();
  const key = 'u1:' + P;
  gate.start(key, false);
  gate.fold(key, 'verifying');
  gate.fold(key, 'relating');
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx, callModel: reply('Which look fits Julie?'), model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  const texts = await assistantTexts(store);
  assert.equal(texts.length, 1, 'one reply for the turn and both folded steps');
  assert.equal(texts[0], 'Which look fits Julie?');
  assert.doesNotMatch(texts[0], /\bstep is done\b/i);
  assert.ok(oneQuestion(texts[0]), texts[0]);
});

test('a folded step is given no line, so a reply that already says it is not doubled', async () => {
  const store = createMemoryStore();
  const ctx = mkCtx(store);
  const gate = turnGate();
  const key = 'u1:' + P;
  gate.start(key, false);
  gate.fold(key, 'relating');
  gate.fold(key, 'verifying');
  await runChatTurn({ person, project: P, text: 'Julie is about five.', store, ctx, callModel: reply('The relating step is done. Which look fits Julie?'), model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  const [stored] = await assistantTexts(store);
  assert.equal(stored, 'The relating step is done. Which look fits Julie?');
  assert.equal(stored.match(/\bstep is done\b/gi).length, 1, 'no step line is added in front');
});

test('a final reply that repeats the previous reply (stored under 90 s ago) is withdrawn; the person gets "Got it." and the gap question', async () => {
  const store = createMemoryStore();
  const prev = 'Got it. Shall I sketch the main place of the story first?';
  await store.appendChat('u1', P, [{ role: 'assistant', content: prev, at: new Date().toISOString() }]);
  const ctx = mkCtx(store);
  await runChatTurn({ person, project: P, text: 'Yes, go ahead.', store, ctx, callModel: reply(prev), model: 'm', questionGuard: true });
  const texts = await assistantTexts(store);
  assert.equal(texts.length, 2, 'one new stored reply: the acknowledgement');
  assert.ok(texts[1].startsWith('Got it. '), texts[1]);
  assert.notEqual(texts[1], prev);
  assert.ok(oneQuestion(texts[1]), texts[1]);
});

test('a repeat in a notice turn drops only the question (N40): no step line, the next gap question, and the turn stores it', async () => {
  const store = createMemoryStore();
  const prev = 'Got it. Shall I sketch the main place of the story first?';
  await store.appendChat('u1', P, [{ role: 'assistant', content: prev, at: new Date().toISOString() }]);
  const ctx = mkCtx(store);
  await runChatTurn({ person, project: P, text: '', notice: { key: 'run_7:verifying', step: 'verifying' }, store, ctx, callModel: reply(prev), model: 'm', questionGuard: true });
  const texts = await assistantTexts(store);
  assert.equal(texts.length, 2);
  assert.equal(texts[1], 'Shall I sketch the place the story keeps returning to?');
  assert.ok(oneQuestion(texts[1]), texts[1]);
  // The notice is still answered once: its key is stored, so a repeat of it is skipped with no new reply.
  const again = await runChatTurn({ person, project: P, text: '', notice: { key: 'run_7:verifying', step: 'verifying' }, store, ctx, callModel: reply(prev), model: 'm', questionGuard: true });
  assert.equal(again.skipped, true);
  assert.equal((await assistantTexts(store)).length, 2);
});

test('a repeat stored more than 90 s ago is not withdrawn', async () => {
  const store = createMemoryStore();
  const prev = 'Got it. Shall I sketch the main place of the story first?';
  const old = new Date(Date.now() - REPEAT_WINDOW_MS - 1000).toISOString();
  await store.appendChat('u1', P, [{ role: 'assistant', content: prev, at: old }]);
  const ctx = mkCtx(store);
  await runChatTurn({ person, project: P, text: 'Yes, go ahead.', store, ctx, callModel: reply(prev), model: 'm', questionGuard: true });
  // N45: the repeat is not withdrawn (it is older than the window), but its last question is the same as the previous reply's, so the store
  // guard stores the next question in its place.
  const [first, second] = await assistantTexts(store);
  assert.equal(first, prev);
  assert.ok(second.startsWith('Got it. '), second);
  assert.doesNotMatch(second, /Shall I sketch the main place of the story first\?$/, second);
});

test('B5/B7 pair (runs/nd-9.md): a notice that folds into a running notice turn is answered by that turn, one reply in all', async () => {
  const store = createMemoryStore();
  const ctx = mkCtx(store);
  const gate = turnGate();
  const key = 'u1:' + P;
  gate.start(key, true);
  // The Relating notice arrives while the Learning notice turn runs: it is folded, not answered on its own.
  const callModel = async () => {
    gate.fold(key, 'relating');
    return { text: 'Your story is being built. Which look fits Julie?', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: '', notice: { key: 'run_7:learning', step: 'learning' }, store, ctx, callModel, model: 'm', questionGuard: true, takeFoldedNotices: () => gate.takeFoldedNotices(key) });
  gate.finish(key);
  const texts = await assistantTexts(store);
  assert.equal(texts.length, 1, 'exactly one reply for both steps');
  // N33: a notice turn's reply is its step lines and one question; the model's statement is left out. EJ: the build steps have no line.
  assert.equal(texts[0], 'Which look fits Julie?');
  assert.ok(oneQuestion(texts[0]), texts[0]);
});
