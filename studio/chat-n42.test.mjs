// N42: a provider error that arrives on a 200 event stream is a failed model call, never an empty reply that becomes a bare fallback question.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SLOW_LEAD, oneQuestion, runChatTurn, xaiCaller } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_never_dies_loop_17_2307';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
// A fresh project: the story has no time points yet (the STORY phase).
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'The Lighthouse Keeper\'s Niece' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const reply = text => async () => ({ text, calls: [], usage: {} });
const assistantTexts = async store => (await store.readChat('u1', P)).filter(e => e.role === 'assistant' && e.content.trim()).map(e => e.content);
const SCRIPT = 'Here\'s my script, build it: The Lighthouse Keeper\'s Niece. EXT. CLIFF ROAD - DAWN. Julie, seventeen, cycles up the cliff road with a bag of bread.';
// The shape xAI returned in the N42 probe: HTTP 200, an error event, no choices, no usage.
const CAPACITY_STREAM = 'event: error\ndata: {"error":{"message":"The model is currently at capacity due to high demand.","type":"server_error","code":"resource-exhausted"}}\n\n';

// With the global fetch replaced by one answer, a test restores the real fetch when it ends.
async function withFetch(body, work) {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
  try { return await work(); } finally { globalThis.fetch = realFetch; }
}
const caller = () => xaiCaller({ url: 'https://api.x.invalid/v1', key: 'test-key', model: 'test-model' });

// 1. The caller reports the provider error instead of returning an empty reply.
test('N42 xaiCaller: a provider error event rejects the call (it is not an empty reply)', async () => {
  await withFetch(CAPACITY_STREAM, () => assert.rejects(caller()({ messages: [], tools: [] }), /xAI resource-exhausted: The model is currently at capacity/));
});

// 2. A fresh project whose every model call gets the error: the turn fails, and the stored reply is the slow line with one question (N43).
// N42 stored nothing here; N43 requires a stored reply, never an empty one, so this expectation is the new rule. The waits are zero to keep the test quick.
test('N42 fresh project, capacity error on every call: the turn fails and stores the slow line with one question (N43)', async () => {
  const store = createMemoryStore();
  const sent = [];
  const result = await withFetch(CAPACITY_STREAM, () => runChatTurn({
    person, project: P, text: SCRIPT, store, ctx: mkCtx(store), callModel: caller(), model: 'test-model', questionGuard: true, retryWaits: [0, 0],
    send: event => sent.push(event),
  }));
  assert.equal(result.status, 'failed');
  assert.equal(sent.includes('error'), false, 'the page gets a stored reply, not an error');
  const [stored] = await assistantTexts(store);
  assert.ok(stored.startsWith(SLOW_LEAD), stored);
  assert.ok(oneQuestion(stored), stored);
});

// 3. A fresh project's reply with a sentence and a question keeps the sentence.
test('N42 fresh project: a model reply with a sentence and a question is stored with the sentence', async () => {
  const store = createMemoryStore();
  const said = 'Julie climbs the cliff road with the bread, fog coming in off the sea. Which place should we picture first?';
  await runChatTurn({ person, project: P, text: SCRIPT, store, ctx: mkCtx(store), callModel: reply(said), model: 'test-model', questionGuard: true });
  const [stored] = await assistantTexts(store);
  assert.equal(stored, said);
});
