import test from 'node:test';
import assert from 'node:assert/strict';
import { providerBalance } from './higgsfield.mjs';

const KEY = 'test-key-id:test-key-secret';

// Stubs the global fetch for the duration of one test and records every call.
async function withFetchStub(fn) {
  const calls = [];
  const real = globalThis.fetch;
  globalThis.fetch = async (...args) => { calls.push(args); return new Response('{}', { status: 200 }); };
  try { return { result: await fn(), calls }; } finally { globalThis.fetch = real; }
}

test('higgsfield with a key reports balance unavailable and sends no request', async () => {
  const { result, calls } = await withFetchStub(() => providerBalance('higgsfield', { key: KEY }));
  assert.deepEqual(result, { credits: null, reason: 'balance_not_available' });
  assert.equal(calls.length, 0);
});

test('higgsfield without a key reports not configured and sends no request', async () => {
  const { result, calls } = await withFetchStub(() => providerBalance('higgsfield', {}));
  assert.deepEqual(result, { credits: null, reason: 'not_configured' });
  assert.equal(calls.length, 0);
});

test('the key value never appears in the response', async () => {
  const { result } = await withFetchStub(() => providerBalance('higgsfield', { key: KEY }));
  assert.ok(!JSON.stringify(result).includes('test-key'));
});

test('runway reports balance unavailable and sends no request', async () => {
  const { result, calls } = await withFetchStub(() => providerBalance('runway', {}));
  assert.deepEqual(result, { credits: null, reason: 'balance_not_available' });
  assert.equal(calls.length, 0);
});

test('an unknown provider is rejected', async () => {
  await assert.rejects(providerBalance('stripe', { key: KEY }), /invalid_provider/);
  await assert.rejects(providerBalance('wallet', {}), /invalid_provider/);
});
