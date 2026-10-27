// N42: a provider error that arrives on a 200 event stream is a failed model call, never an empty reply that becomes a bare fallback question.
// Nik 2026-10-25: the chat runs on OpenAI (gpt-6-luna, Responses API); these cover its streaming caller.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SLOW_LEAD, oneQuestion, openaiCaller, responsesInput, runChatTurn } from './chat.mjs';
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
// An overload on a 200 Responses stream: an error event, no output, no usage.
const CAPACITY_STREAM = 'event: error\ndata: {"type":"error","code":"server_is_overloaded","message":"The model is currently overloaded. Please try again later."}\n\n';
// A good Responses stream: two text deltas, one function call, then the completed usage.
const GOOD_STREAM = [
  { type: 'response.output_text.delta', delta: 'Hello ' },
  { type: 'response.output_text.delta', delta: 'Julie.' },
  { type: 'response.output_item.done', item: { type: 'function_call', id: 'fc_1', call_id: 'call_1', name: 'graph_find', arguments: '{"query":"Julie"}' } },
  { type: 'response.completed', response: { usage: { input_tokens: 40, output_tokens: 9, total_tokens: 49, output_tokens_details: { reasoning_tokens: 4 }, input_tokens_details: { cached_tokens: 10 } } } },
].map(e => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join('');

// With the global fetch replaced by one answer, a test restores the real fetch when it ends. `seen` gets each request.
async function withFetch(body, work, seen = []) {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => { seen.push({ url, body: JSON.parse(init.body) }); return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } }); };
  try { return await work(); } finally { globalThis.fetch = realFetch; }
}
const caller = () => openaiCaller({ url: 'https://api.openai.invalid/v1', key: 'test-key', model: 'gpt-6-luna', effort: 'medium' });

// 1. The caller reports the provider error instead of returning an empty reply.
test('N42 openaiCaller: a provider error event rejects the call (it is not an empty reply)', async () => {
  await withFetch(CAPACITY_STREAM, () => assert.rejects(caller()({ messages: [], tools: [] }), /OpenAI server_is_overloaded: The model is currently overloaded/));
});

test('openaiCaller: streams text, collects the function call and the usage; the request is a Responses call at the set effort', async () => {
  const seen = [], deltas = [];
  const tools = [{ type: 'function', function: { name: 'graph_find', description: 'Search.', parameters: { type: 'object', properties: {} } } }];
  const out = await withFetch(GOOD_STREAM, () => caller()({ messages: [{ role: 'system', content: 's' }, { role: 'user', content: 'u' }], tools, onText: d => deltas.push(d) }), seen);
  assert.equal(out.text, 'Hello Julie.');
  assert.deepEqual(deltas, ['Hello ', 'Julie.']);
  assert.deepEqual(out.calls, [{ id: 'call_1', name: 'graph_find', args: '{"query":"Julie"}' }]);
  assert.equal(out.usage.prompt_tokens, 40);
  assert.equal(out.usage.reasoning_tokens, 4);
  assert.equal(seen[0].url, 'https://api.openai.invalid/v1/responses');
  assert.equal(seen[0].body.model, 'gpt-6-luna');
  assert.deepEqual(seen[0].body.reasoning, { effort: 'medium' });
  assert.equal(seen[0].body.stream, true);
  assert.deepEqual(seen[0].body.tools[0], { type: 'function', name: 'graph_find', description: 'Search.', parameters: { type: 'object', properties: {} }, strict: false });
});

test('responsesInput: tool calls and results become function_call items; attachments become input parts', () => {
  const input = responsesInput([
    { role: 'system', content: 's' },
    { role: 'user', content: [{ type: 'text', text: 'look' }, { type: 'image_url', image_url: { url: 'data:image/png;base64,AA' } }] },
    { role: 'assistant', content: '', tool_calls: [{ id: 'call_1', type: 'function', function: { name: 'graph_find', arguments: '{}' } }] },
    { role: 'tool', tool_call_id: 'call_1', content: 'found' },
    { role: 'assistant', content: 'Done.' },
  ]);
  assert.deepEqual(input, [
    { role: 'system', content: 's' },
    { role: 'user', content: [{ type: 'input_text', text: 'look' }, { type: 'input_image', image_url: 'data:image/png;base64,AA' }] },
    { type: 'function_call', call_id: 'call_1', name: 'graph_find', arguments: '{}' },
    { type: 'function_call_output', call_id: 'call_1', output: 'found' },
    { role: 'assistant', content: 'Done.' },
  ]);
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
  const said = 'Julie climbs the cliff road with the bread, fog coming in off the sea. Shall I sketch the main place of the story first?';
  await runChatTurn({ person, project: P, text: SCRIPT, store, ctx: mkCtx(store), callModel: reply(said), model: 'test-model', questionGuard: true });
  const [stored] = await assistantTexts(store);
  assert.equal(stored, said);
});
