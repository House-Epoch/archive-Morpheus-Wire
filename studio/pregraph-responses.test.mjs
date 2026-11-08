import test from 'node:test';
import assert from 'node:assert/strict';
import { callModel } from './graph-edit-mcp.mjs';

// C1 (correction.wadd.5): calls that carry tools go to /v1/responses; calls without tools stay on /v1/chat/completions.
// The fake fetch answers from a script and records every request body.
const headers = (extra = {}) => ({ get: k => extra[k.toLowerCase()] ?? null });
const reply = (status, data, h = {}) => ({ status, ok: status >= 200 && status < 300, headers: headers(h), json: async () => data });

function fakeFetch(script) {
  const seen = [];
  let i = 0;
  const fetch = async (url, init) => {
    seen.push({ url, body: JSON.parse(init.body), auth: init.headers.Authorization });
    const next = script[i++];
    if (!next) throw new Error('fetch called more times than scripted');
    return next;
  };
  return { fetch, seen };
}

const config = (fetch, extra = {}) => ({ provider: 'openai', openaiKey: 'k', openaiBase: 'https://api.test/v1', fetch, retryJitterMs: 0, ...extra });
const TOOL = { type: 'function', function: { name: 'story_atom_find', description: 'find', parameters: { type: 'object', properties: { query: { type: 'string' } }, additionalProperties: false } } };

test('with tools: the call goes to /responses with effort, function tools and the messages as input items', async () => {
  const { fetch, seen } = fakeFetch([reply(200, { id: 'resp_1', output: [{ type: 'function_call', call_id: 'call_1', name: 'story_atom_find', arguments: '{"query":"Evan"}' }], usage: { input_tokens: 40, output_tokens: 9, output_tokens_details: { reasoning_tokens: 4 }, input_tokens_details: { cached_tokens: 10 } } })]);
  const out = await callModel({ model: 'gpt-6-luna', effort: 'high', tools: [TOOL], messages: [{ role: 'system', content: 'brief' }, { role: 'user', content: 'text' }], config: config(fetch) });
  assert.equal(seen[0].url, 'https://api.test/v1/responses');
  assert.equal(seen[0].auth, 'Bearer k');
  assert.deepEqual(seen[0].body.reasoning, { effort: 'high' });
  assert.deepEqual(seen[0].body.input, [{ role: 'system', content: 'brief' }, { role: 'user', content: 'text' }]);
  assert.deepEqual(seen[0].body.tools, [{ type: 'function', name: 'story_atom_find', description: 'find', parameters: TOOL.function.parameters }]);
  assert.equal(seen[0].body.model, 'gpt-6-luna');
  assert.deepEqual(out.calls, [{ id: 'call_1', type: 'function', function: { name: 'story_atom_find', arguments: '{"query":"Evan"}' } }]);
  assert.equal(out.api, 'responses');
  assert.equal(out.input, 40); assert.equal(out.output, 9); assert.equal(out.reasoning, 4); assert.equal(out.cached, 10); assert.equal(out.uncached, 30);
});

test('tool round trip: the assistant tool call is echoed as function_call and the result as function_call_output with the same call id', async () => {
  const { fetch, seen } = fakeFetch([
    reply(200, { id: 'r1', output: [{ type: 'function_call', call_id: 'call_1', name: 'story_atom_find', arguments: '{}' }] }),
    reply(200, { id: 'r2', output: [{ type: 'message', content: [{ type: 'output_text', text: '{"ok":true}' }] }] }),
  ]);
  const first = await callModel({ model: 'gpt-6-luna', effort: 'high', tools: [TOOL], messages: [{ role: 'system', content: 's' }, { role: 'user', content: 'u' }], config: config(fetch) });
  const messages = [{ role: 'system', content: 's' }, { role: 'user', content: 'u' },
    { role: 'assistant', content: null, tool_calls: first.calls },
    { role: 'tool', tool_call_id: 'call_1', content: '{"matches":[]}' }];
  const second = await callModel({ model: 'gpt-6-luna', effort: 'high', tools: [TOOL], messages, config: config(fetch) });
  assert.deepEqual(seen[1].body.input.slice(2), [
    { type: 'function_call', call_id: 'call_1', name: 'story_atom_find', arguments: '{}' },
    { type: 'function_call_output', call_id: 'call_1', output: '{"matches":[]}' },
  ]);
  assert.equal(second.text, '{"ok":true}');
  assert.deepEqual(second.calls, []);
});

test('structured output: responseFormat becomes text.format json_schema', async () => {
  const { fetch, seen } = fakeFetch([reply(200, { id: 'r', output: [{ type: 'message', content: [{ type: 'output_text', text: '{"a":1}' }] }] })]);
  const responseFormat = { type: 'json_schema', json_schema: { name: 'form', strict: true, schema: { type: 'object', properties: { a: { type: 'number' } }, additionalProperties: false } } };
  const out = await callModel({ model: 'gpt-6-luna', effort: 'high', tools: [TOOL], responseFormat, messages: [{ role: 'user', content: 'u' }], config: config(fetch) });
  assert.deepEqual(seen[0].body.text, { format: { type: 'json_schema', name: 'form', strict: true, schema: { type: 'object', properties: { a: { type: 'number' } }, additionalProperties: false } } });
  assert.equal(out.text, '{"a":1}');
  assert.equal(out.format, 'json_schema');
});

test('a 429 is waited out (Retry-After) and the same responses call retried; at most 3 retries (governor.mjs, incident 2026-10-29)', async () => {
  const { fetch, seen } = fakeFetch([
    reply(429, { error: { code: 'rate_limit_exceeded', message: 'slow down' } }, { 'retry-after-ms': '1' }),
    reply(200, { id: 'r', output: [{ type: 'message', content: [{ type: 'output_text', text: 'done' }] }] }),
  ]);
  const waits = [];
  const out = await callModel({ model: 'gpt-6-luna', effort: 'high', tools: [TOOL], messages: [{ role: 'user', content: 'u' }], config: config(fetch, { onRateLimit: w => waits.push(w) }) });
  assert.equal(seen.length, 2);
  assert.deepEqual(seen[0].body, seen[1].body, 'the same call is retried');
  assert.equal(out.text, 'done');
  assert.equal(out.rate_limited, 1);
  assert.equal(waits[0].code, 'rate_limit_exceeded');
});

test('an insufficient_quota answer is final (not waited out) and stops the build: quota_exhausted', async () => {
  const { fetch, seen } = fakeFetch([reply(429, { error: { code: 'insufficient_quota', message: 'no credit' } })]);
  await assert.rejects(callModel({ model: 'gpt-6-luna', tools: [TOOL], messages: [{ role: 'user', content: 'u' }], config: config(fetch) }), { code: 'quota_exhausted' });
  assert.equal(seen.length, 1);
});

test('without tools: the call stays on /chat/completions with the chat body', async () => {
  const { fetch, seen } = fakeFetch([reply(200, { id: 'c', choices: [{ message: { content: 'hi' } }], usage: { prompt_tokens: 3, completion_tokens: 1 } })]);
  const out = await callModel({ model: 'gpt-6-luna', effort: 'high', messages: [{ role: 'user', content: 'u' }], config: config(fetch) });
  assert.equal(seen[0].url, 'https://api.test/v1/chat/completions');
  assert.equal(seen[0].body.reasoning_effort, 'high');
  assert.equal(out.text, 'hi');
  assert.equal(out.api, undefined);
  assert.deepEqual(out.calls, []);
});
