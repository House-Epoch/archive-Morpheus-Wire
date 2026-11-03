import test from 'node:test';
import assert from 'node:assert/strict';
import { studio, callTool, readEvents, isStudioUnavailable, StudioUnavailable } from '../src/cloud-studio/studio/api.ts';
import { fmt } from '../src/cloud-studio/studio/payer-status.ts';

// Stubs the network for one test; the real fetch comes back afterwards.
async function withAnswer(response, run) {
  const real = globalThis.fetch;
  globalThis.fetch = async () => response;
  try { await run(); } finally { globalThis.fetch = real; }
}
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json; charset=utf-8' } });
const html = (status = 200) => new Response('<!doctype html><div id="root"></div>', { status, headers: { 'content-type': 'text/html' } });

test('a JSON answer is returned as data', async () => {
  await withAnswer(json({ balance: 12.5 }), async () => {
    assert.deepEqual(await studio('t', '/wallet'), { balance: 12.5 });
  });
});

test('an HTML 200 (the site shell) is studio_unavailable, never empty data', async () => {
  await withAnswer(html(), async () => {
    await assert.rejects(studio('t', '/wallet'), e => isStudioUnavailable(e) && e instanceof StudioUnavailable && e.code === 'studio_unavailable');
  });
});

test('a 503 studio_unavailable from the server is studio_unavailable', async () => {
  await withAnswer(json({ error: 'studio_unavailable' }, 503), async () => {
    await assert.rejects(studio('t', '/projects'), e => isStudioUnavailable(e));
  });
});

test('a JSON error keeps its own message', async () => {
  await withAnswer(json({ error: 'Project not found.' }, 404), async () => {
    await assert.rejects(studio('t', '/projects/x'), e => !isStudioUnavailable(e) && e.message === 'Project not found.');
  });
});

test('a non-JSON failure without a message is studio_unavailable, not a blank error', async () => {
  await withAnswer(html(502), async () => {
    await assert.rejects(studio('t', '/projects'), e => isStudioUnavailable(e));
  });
});

test('a tool call that returns the site shell is studio_unavailable', async () => {
  await withAnswer(html(), async () => {
    await assert.rejects(callTool('t', 'sa', 'story_atom_find'), e => isStudioUnavailable(e));
  });
});

test('a tool call with a JSON result passes through', async () => {
  await withAnswer(json({ structuredContent: { ok: true }, content: [{ type: 'text', text: 'done' }] }), async () => {
    const r = await callTool('t', 'sa', 'story_atom_find');
    assert.deepEqual(r.data, { ok: true });
    assert.equal(r.text, 'done');
  });
});

test('an event stream that is really the site shell is studio_unavailable, not parsed as events', async () => {
  const seen = [];
  await withAnswer(html(), async () => {
    await assert.rejects(readEvents('/studio-api/stream?project=p', { token: 't' }, (e, d) => seen.push([e, d]), new AbortController().signal), e => isStudioUnavailable(e));
  });
  assert.deepEqual(seen, []);
});

test('an event stream with the right type is read', async () => {
  const seen = [];
  const body = new Response('event: hello\ndata: {"n":1}\n\n', { status: 200, headers: { 'content-type': 'text/event-stream' } });
  await withAnswer(body, async () => {
    await readEvents('/studio-api/stream?project=p', { token: 't' }, (e, d) => seen.push([e, d]), new AbortController().signal);
  });
  assert.deepEqual(seen, [['hello', { n: 1 }]]);
});

test('a missing or non-numeric amount formats as a dash, never throws', () => {
  assert.equal(fmt(undefined), '—');
  assert.equal(fmt(NaN), '—');
  assert.equal(fmt(1234.567), '1,234.57');
});
