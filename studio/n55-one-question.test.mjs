// N55: one person turn shows one question, across all its stored parts. The store is append-only, so an earlier stored part keeps its own
// question; a later part of the same turn has its question taken out, and a stand-in after a stored question says only its step lines.
import test from 'node:test';
import assert from 'node:assert/strict';
import { TIMEOUT_LEAD, oneQuestion, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n55_one_question';
const U = 'u55';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// A call that never answers until its signal ends (a model call past its deadline).
const hang = signal => new Promise((_, reject) => signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' }))));
// The read-only projects list: a tool call that lands and asks for nothing.
const CALL = [{ id: 'c1', name: 'projects', args: '{"action":"list"}' }];
const runWith = (store, callModel, { text = 'Here is the story.', ...rest } = {}) => {
  let skew = 0;
  return runChatTurn({
    person, project: P, text, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolWaitMs: 200, clock: () => Date.now() + skew, log: () => undefined,
    record: async () => undefined, callModel: opts => callModel({ ...opts, moveClock: ms => { skew += ms; } }), ...rest,
  });
};
const assistantOf = async store => (await store.readChat(U, P)).filter(e => e.role === 'assistant');
// The turn's stored parts (after its person entry) with text, in order.
const turnParts = async store => {
  const all = await store.readChat(U, P);
  const at = all.findIndex(e => e.role === 'user');
  // The canonical part of the turn (N69) repeats the parts it supersedes, so it is not read as a part of its own.
  return all.slice(at + 1).filter(e => e.role === 'assistant' && e.content?.trim() && !Array.isArray(e.supersedes));
};
const questionsIn = text => (String(text).match(/\?/g) ?? []).length;

// CN54 replay: the loop part states its build and asks a question (its save claim was not backed, so the guard's gap question follows
// it), the tool call lands, the next call times out (superseded), and the final call times out too. The stand-in says nothing new:
// the stored turn keeps the one question, with no "Got it.".
test('N55 CN54 replay: a loop part with a question, then a timed-out final call, stores one question and no stand-in', async () => {
  const store = createMemoryStore();
  let n = 0;
  const callModel = async ({ signal, moveClock }) => {
    n++;
    if (n === 1) return { text: 'I\'ll build the story from your script now. The look is saved. ', calls: CALL, usage: {} };
    moveClock(60000);
    return hang(signal);
  };
  await runWith(store, callModel);
  const parts = await turnParts(store);
  assert.equal(parts.length, 1, JSON.stringify(parts));
  assert.ok(!parts[0].content.includes(TIMEOUT_LEAD), parts[0].content);
  assert.ok(!/Got it/.test(parts[0].content), parts[0].content);
  assert.ok(oneQuestion(parts[0].content), parts[0].content);
  const shown = transcript(await store.readChat(U, P)).find(m => m.role === 'assistant');
  assert.equal(questionsIn(shown.content), 1, shown.content);
  assert.ok(shown.content.endsWith('?'), shown.content);
});

// A loop part's own question is taken out by the guard (it had calls), and a later real model reply asks its question: the turn ends
// with one question, the later one.
test('N55 a loop part with a question, then a later real reply with a question: one question, the later one', async () => {
  const store = createMemoryStore();
  let n = 0;
  const callModel = async () => {
    n++;
    if (n === 1) return { text: 'I\'ll check the cast now. Which look do you want?', calls: CALL, usage: {} };
    return { text: 'The cast is set. Shall I sketch the place the story keeps returning to?', calls: [], usage: {} };
  };
  await runWith(store, callModel);
  const parts = await turnParts(store);
  const turnText = parts.map(p => p.content).join('\n\n');
  assert.equal(questionsIn(turnText), 1, turnText);
  assert.ok(parts.at(-1).content.endsWith('Shall I sketch the place the story keeps returning to?'), turnText);
  const shown = transcript(await store.readChat(U, P)).find(m => m.role === 'assistant');
  assert.equal(questionsIn(shown.content), 1, shown.content);
  assert.ok(shown.content.endsWith('Shall I sketch the place the story keeps returning to?'), shown.content);
});

// A stored question earlier in the turn stays: a later real reply's question is taken out, and its statements are kept. The store cannot
// rewrite the earlier part, so the earlier question is the turn's one question.
test('N55 an earlier stored question keeps the turn to one question: a later real reply loses its question, its statements stay', async () => {
  const store = createMemoryStore();
  let n = 0;
  const callModel = async () => {
    n++;
    if (n === 1) return { text: 'I\'ll build the story from your script now. The look is saved. ', calls: CALL, usage: {} };
    return { text: 'Noted the cast. Shall I sketch the place the story keeps returning to?', calls: [], usage: {} };
  };
  await runWith(store, callModel);
  const parts = await turnParts(store);
  const turnText = parts.map(p => p.content).join('\n\n');
  assert.equal(questionsIn(turnText), 1, turnText);
  assert.ok(turnText.includes('Noted the cast.'), turnText);
  assert.ok(!parts.at(-1).content.includes('?'), parts.at(-1).content);
  const shown = transcript(await store.readChat(U, P)).find(m => m.role === 'assistant');
  assert.equal(questionsIn(shown.content), 1, shown.content);
});

// The same turn with its final call timing out after the earlier question: the stand-in stores nothing, so "Got it." is not stored.
test('N55 a stand-in after a stored question stores nothing, so the turn has no "Got it."', async () => {
  const store = createMemoryStore();
  let n = 0;
  const callModel = async ({ signal, moveClock }) => {
    n++;
    if (n === 1) return { text: 'I\'ll build the story from your script now. The look is saved. ', calls: CALL, usage: {} };
    moveClock(60000);
    return hang(signal);
  };
  await runWith(store, callModel);
  const stored = (await assistantOf(store)).map(e => e.content);
  assert.ok(stored.every(c => !c.includes(TIMEOUT_LEAD)), JSON.stringify(stored));
  assert.equal(stored.filter(c => c.trim()).length, 1, JSON.stringify(stored));
});
