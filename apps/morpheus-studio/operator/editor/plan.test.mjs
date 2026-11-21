import test from 'node:test';
import assert from 'node:assert/strict';
import { extractJson, planEdit } from './plan.mjs';

const timeline = { version: 1, tracks: [], overlays: [], captions: false };
const media = [{ id: 'em_' + 'a'.repeat(24), name: 'a.mp4', kind: 'video', duration: 10, has_audio: true }];
const okValidate = t => ({ ok: true, errors: [], timeline: t });

const prediction = (output, extra = {}) => ({
  id: 'pred1', status: 'succeeded', output: Array.isArray(output) ? output : [output],
  metrics: { input_token_count: 1000, output_token_count: 500 }, ...extra,
});
const recorder = body => {
  const calls = [];
  const fetchImpl = async (url, init) => { calls.push({ url, init }); return new Response(JSON.stringify(body), { status: 201 }); };
  return { calls, fetchImpl };
};

test('fenced JSON is parsed, validated, costed; exactly one POST', async () => {
  const json = JSON.stringify({ summary: 'Trimmed it.', timeline: { ...timeline, width: 640 } });
  const { calls, fetchImpl } = recorder(prediction(['Here you go:\n```json\n', json, '\n```']));
  const out = await planEdit({ prompt: 'trim', timeline, media, dialogue: [{ start: 1, end: 2, text: 'hi' }], token: 't', fetchImpl, validate: okValidate });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(calls[0].url, 'https://api.replicate.com/v1/models/anthropic/claude-opus-5.5/predictions');
  assert.equal(calls[0].init.headers.Prefer, 'wait=60');
  const sent = JSON.parse(calls[0].init.body).input;
  assert.equal(sent.max_tokens, 16000);
  assert.equal(sent.effort, 'low');
  assert.match(sent.prompt, /trim/);
  assert.match(sent.prompt, /\[1\.00-2\.00\] hi/);
  assert.match(sent.prompt, /em_a{24}/);
  assert.match(sent.system_prompt, /ONLY one JSON object/);
  assert.equal(out.summary, 'Trimmed it.');
  assert.equal(out.timeline.width, 640);
  assert.deepEqual(out.usage, { input_tokens: 1000, output_tokens: 500 });
  assert.equal(out.cost_usd, 0.014); // 1000 * $4/M + 500 * $20/M
  assert.equal(out.prediction_id, 'pred1');
});

test('invalid structure -> 422 invalid_plan with errors, cost kept, still one call', async () => {
  const { calls, fetchImpl } = recorder(prediction(JSON.stringify({ summary: 's', timeline: { bad: true } })));
  await assert.rejects(
    planEdit({ prompt: 'x', timeline, media, token: 't', fetchImpl, validate: () => ({ ok: false, errors: ['tracks must be an array'] }) }),
    e => e.status === 422 && e.message === 'invalid_plan' && e.errors[0] === 'tracks must be an array' && e.cost_usd === 0.014 && e.usage.input_tokens === 1000);
  assert.equal(calls.length, 1);
});

test('no JSON in the reply -> 422', async () => {
  const { fetchImpl } = recorder(prediction('I cannot do that.'));
  await assert.rejects(planEdit({ prompt: 'x', timeline, media, token: 't', fetchImpl, validate: okValidate }), e => e.status === 422 && e.errors.length === 1);
});

test('missing token -> 503 planner_unavailable, nothing fetched', async () => {
  let fetched = false;
  await assert.rejects(planEdit({ prompt: 'x', timeline, media, token: '', fetchImpl: async () => { fetched = true; }, validate: okValidate }),
    e => e.status === 503 && e.message === 'planner_unavailable');
  assert.equal(fetched, false);
});

test('polls once when the first answer is not finished', async () => {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push(init.method || 'GET');
    return new Response(JSON.stringify(calls.length === 1 ? { id: 'p', status: 'processing', urls: { get: 'https://api.replicate.com/v1/predictions/p' } } : prediction(JSON.stringify({ summary: 's', timeline }))), { status: 200 });
  };
  const out = await planEdit({ prompt: 'x', timeline, media, token: 't', fetchImpl, validate: okValidate, sleep: async () => {} });
  assert.deepEqual(calls, ['POST', 'GET']);
  assert.equal(out.summary, 's');
});

test('extractJson takes the outermost object', () => {
  assert.deepEqual(extractJson('x {"a":{"b":1}} y'), { a: { b: 1 } });
  assert.equal(extractJson('nothing'), null);
});
