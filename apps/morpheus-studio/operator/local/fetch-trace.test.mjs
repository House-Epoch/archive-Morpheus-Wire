import test from 'node:test';
import assert from 'node:assert/strict';
import { installFetchTrace } from './fetch-trace.mjs';

// A fake fetch whose calls settle only when the test says so.
function fakeTarget() {
  const pending = [];
  const target = {
    fetch(input, init) {
      return new Promise((resolve, reject) => { pending.push({ input, init, resolve, reject }); });
    },
  };
  return { target, pending };
}

test('logs a non-loopback call with origin and pathname only', () => {
  const { target, pending } = fakeTarget();
  const lines = [];
  const uninstall = installFetchTrace({ log: l => lines.push(l), target });
  target.fetch('https://morpheuswire.io/studio-api/serve/openai/v1/images?token=SECRET-QUERY', {
    method: 'POST', headers: { Authorization: 'Bearer SECRET-TOKEN' }, body: 'SECRET-BODY',
  });
  uninstall();
  pending[0].resolve({ ok: true });
  assert.equal(lines.length, 1);
  const rec = JSON.parse(lines[0]);
  assert.equal(rec.event, 'outbound');
  assert.equal(rec.method, 'POST');
  assert.equal(rec.origin, 'https://morpheuswire.io');
  assert.equal(rec.path, '/studio-api/serve/openai/v1/images');
  assert.equal(rec.inflight, 1);
  assert.ok(!Number.isNaN(Date.parse(rec.ts)));
  assert.ok(!lines[0].includes('SECRET'), 'no query, header or body text is logged');
  assert.ok(!lines[0].includes('?'), 'no query string is logged');
});

test('skips loopback calls and does not count them as in flight', () => {
  const { target, pending } = fakeTarget();
  const lines = [];
  const uninstall = installFetchTrace({ log: l => lines.push(l), target });
  for (const url of ['http://127.0.0.1:3106/x', 'http://localhost:3216/mcp', 'http://[::1]:9/y']) target.fetch(url);
  target.fetch('https://api.example.com/z');
  uninstall();
  assert.equal(lines.length, 1);
  assert.equal(JSON.parse(lines[0]).origin, 'https://api.example.com');
  assert.equal(JSON.parse(lines[0]).inflight, 1);
  pending.forEach(p => p.resolve({}));
});

test('inflight counts 1, 2, 3 for three concurrent calls and drops as they settle', async () => {
  const { target, pending } = fakeTarget();
  const lines = [];
  const uninstall = installFetchTrace({ log: l => lines.push(l), target });
  const calls = [target.fetch('https://a.example/1'), target.fetch('https://a.example/2'), target.fetch('https://a.example/3')];
  uninstall();
  assert.deepEqual(lines.map(l => JSON.parse(l).inflight), [1, 2, 3]);
  pending[1].resolve({});
  await calls[1];
  pending[0].reject(new Error('network'));
  await assert.rejects(calls[0], /network/);
  pending[2].resolve({});
  await calls[2];
});

test('inflight goes back to 1 after the earlier calls settle', async () => {
  const { target, pending } = fakeTarget();
  const lines = [];
  const uninstall = installFetchTrace({ log: l => lines.push(l), target });
  const first = target.fetch('https://b.example/1');
  const second = target.fetch('https://b.example/2');
  pending[0].resolve({});
  await first;
  pending[1].resolve({});
  await second;
  target.fetch('https://b.example/3');
  uninstall();
  assert.deepEqual(lines.map(l => JSON.parse(l).inflight), [1, 2, 1]);
});

test('uninstall restores the original fetch', () => {
  const original = () => 'original';
  const target = { fetch: original };
  const uninstall = installFetchTrace({ log: () => {}, target });
  assert.notEqual(target.fetch, original);
  uninstall();
  assert.equal(target.fetch, original);
});

test('a call that throws synchronously is not left counted as in flight', async () => {
  const lines = [];
  let attempts = 0;
  const target = {
    fetch() {
      attempts += 1;
      if (attempts === 1) throw new Error('bad init');
      return Promise.resolve({});
    },
  };
  const uninstall = installFetchTrace({ log: l => lines.push(l), target });
  assert.throws(() => target.fetch('https://c.example/x'), /bad init/);
  await target.fetch('https://c.example/y');
  uninstall();
  assert.deepEqual(lines.map(l => JSON.parse(l).inflight), [1, 1]);
});
