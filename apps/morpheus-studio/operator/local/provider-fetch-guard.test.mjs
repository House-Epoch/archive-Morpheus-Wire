import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { installProviderFetchGuard } from './provider-fetch-guard.mjs';

// No network: every fetch here is a recording stub. The real fetch is restored after each test that installs the guard.
const LOOPBACK = { url: 'http://127.0.0.1:4555' };
const SECRET_BEARER = 'tok-SECRET-bearer-value';
const SECRET_BODY = 'SECRET-BODY-prompt-text';
const SECRET_QUERY = 'SECRET-QUERY-key-value';

const realFetch = globalThis.fetch;
after(() => { globalThis.fetch = realFetch; });

// A fetch stand-in that records (input, init) and answers 200.
function recorder() {
  const calls = [];
  const fetchImpl = async (input, init) => {
    calls.push({ input, init });
    return new Response('{}', { status: 200 });
  };
  return { calls, fetchImpl };
}

// Installs the guard over a recorder with a captured log. Returns { calls, lines, uninstall }.
function install(extra = {}) {
  const { calls, fetchImpl } = recorder();
  const lines = [];
  const uninstall = installProviderFetchGuard({ loopback: LOOPBACK, fetchImpl, log: line => lines.push(line), ...extra });
  return { calls, lines, uninstall };
}

test('replicate: POST /v1/models/<model>/predictions goes to the loopback replicate route with method, headers and body kept', async () => {
  const { calls, lines, uninstall } = install();
  try {
    const headers = { Authorization: `Bearer ${SECRET_BEARER}`, 'Content-Type': 'application/json', Prefer: 'wait=60' };
    const body = JSON.stringify({ input: { prompt: SECRET_BODY } });
    await fetch('https://api.replicate.com/v1/models/openai/gpt-5/predictions', { method: 'POST', headers, body });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].input, 'http://127.0.0.1:4555/replicate/v1/models/openai/gpt-5/predictions');
    assert.equal(calls[0].init.method, 'POST');
    assert.deepEqual(calls[0].init.headers, headers);
    assert.equal(calls[0].init.body, body);
    assert.deepEqual(lines, [{ event: 'provider_fetch_guard', provider: 'replicate', method: 'POST', path: '/v1/models/openai/gpt-5/predictions' }]);
  } finally { uninstall(); }
});

test('replicate: the absolute urls.get poll (GET, query kept) is rewritten to the loopback route', async () => {
  const { calls, lines, uninstall } = install();
  try {
    await fetch('https://api.replicate.com/v1/predictions/abc123?watch=1', { headers: { Authorization: `Bearer ${SECRET_BEARER}` } });
    assert.equal(calls[0].input, 'http://127.0.0.1:4555/replicate/v1/predictions/abc123?watch=1');
    assert.equal(calls[0].init.method, undefined, 'a GET keeps the caller\'s init (no method was given)');
    assert.equal(lines[0].method, 'GET');
    assert.equal(lines[0].path, '/v1/predictions/abc123', 'the log carries the path only, not the query');
  } finally { uninstall(); }
});

test('openai: api.openai.com/v1/... goes to the loopback openai route', async () => {
  const { calls, lines, uninstall } = install();
  try {
    await fetch('https://api.openai.com/v1/chat/completions', { method: 'POST', body: SECRET_BODY });
    assert.equal(calls[0].input, 'http://127.0.0.1:4555/openai/v1/chat/completions');
    assert.equal(calls[0].init.body, SECRET_BODY);
    assert.equal(lines[0].provider, 'openai');
  } finally { uninstall(); }
});

test('higgsfield: api.higgsfield.ai goes to the loopback higgsfield route', async () => {
  const { calls, lines, uninstall } = install();
  try {
    await fetch('https://api.higgsfield.ai/v1/jobs?limit=2');
    assert.equal(calls[0].input, 'http://127.0.0.1:4555/higgsfield/v1/jobs?limit=2');
    assert.equal(lines[0].provider, 'higgsfield');
  } finally { uninstall(); }
});

test('Request input: the URL is rewritten, the method, headers and body are carried over, and init still applies', async () => {
  const { calls, lines, uninstall } = install();
  try {
    const request = new Request('https://api.openai.com/v1/models', {
      method: 'POST', headers: { Authorization: `Bearer ${SECRET_BEARER}`, 'Content-Type': 'application/json' }, body: SECRET_BODY,
    });
    await fetch(request, { headers: { 'X-Extra': 'yes' } });
    const sent = calls[0].input;
    assert.ok(sent instanceof Request, 'the rewritten input is a Request');
    assert.equal(sent.url, 'http://127.0.0.1:4555/openai/v1/models');
    assert.equal(sent.method, 'POST');
    assert.equal(sent.headers.get('authorization'), `Bearer ${SECRET_BEARER}`);
    assert.equal(sent.headers.get('content-type'), 'application/json');
    assert.equal(await sent.text(), SECRET_BODY);
    assert.deepEqual(calls[0].init, { headers: { 'X-Extra': 'yes' } });
    assert.equal(lines[0].method, 'POST', 'the method comes from the Request');
  } finally { uninstall(); }
});

test('URL object input is rewritten the same way as a string', async () => {
  const { calls, uninstall } = install();
  try {
    await fetch(new URL('https://api.replicate.com/v1/predictions/xyz'));
    assert.equal(calls[0].input, 'http://127.0.0.1:4555/replicate/v1/predictions/xyz');
  } finally { uninstall(); }
});

test('a non-provider URL reaches fetchImpl unchanged (same input object, same init object)', async () => {
  const { calls, lines, uninstall } = install();
  try {
    const urls = [
      'http://127.0.0.1:4555/replicate/v1/predictions/abc',  // the loopback itself
      'https://morpheuswire.io/studio-api/serve/openai/v1/models',
      'https://replicate.delivery/pbxt/output.png',
      'https://api.openai.com.evil.test/v1/models',           // a look-alike host is not a provider
      'https://evil.test/https://api.openai.com/v1/models',   // a provider URL inside a path is not a provider
    ];
    for (const url of urls) {
      const init = { method: 'GET' };
      await fetch(url, init);
      assert.equal(calls.at(-1).input, url, `untouched: ${url}`);
      assert.equal(calls.at(-1).init, init, `same init object: ${url}`);
    }
    const request = new Request('https://morpheuswire.io/x');
    await fetch(request);
    assert.equal(calls.at(-1).input, request, 'a non-provider Request is passed as the same object');
    assert.equal(lines.length, 0, 'no log line for a call that is not rewritten');
  } finally { uninstall(); }
});

test('idempotent: installing twice keeps one wrapper and one log line per call; uninstall restores the fetch the guard wrapped', async () => {
  const { calls, fetchImpl } = recorder();
  const lines = [];
  const log = line => lines.push(line);
  const first = installProviderFetchGuard({ loopback: LOOPBACK, fetchImpl, log });
  const wrapper = globalThis.fetch;
  assert.notEqual(wrapper, fetchImpl, 'the guard replaces globalThis.fetch');
  const second = installProviderFetchGuard({ loopback: LOOPBACK, fetchImpl, log });
  assert.equal(globalThis.fetch, wrapper, 'a second install does not wrap again');
  await fetch('https://api.openai.com/v1/models');
  assert.equal(calls.length, 1, 'the call reaches the recorder once');
  assert.equal(lines.length, 1, 'one log line for one rewrite');
  assert.equal(second(), true);
  assert.equal(globalThis.fetch, fetchImpl, 'uninstall puts back the fetch the guard was given');
  assert.equal(first(), false, 'a second uninstall is a no-op that reports false');
  assert.equal(globalThis.fetch, fetchImpl);
});

test('default fetchImpl: install captures the fetch in place, and uninstall restores that exact function', () => {
  const before = globalThis.fetch;
  const uninstall = installProviderFetchGuard({ loopback: LOOPBACK, log: () => {} });
  assert.notEqual(globalThis.fetch, before);
  assert.equal(uninstall(), true);
  assert.equal(globalThis.fetch, before, 'the original fetch is back in place; no call was made');
});

test('uninstall leaves a wrapper that another party installed on top of the guard', async () => {
  const before = globalThis.fetch;
  const { uninstall } = install();
  const guard = globalThis.fetch;
  const outer = async (input, init) => guard(input, init);
  globalThis.fetch = outer;
  try {
    assert.equal(uninstall(), false);
    assert.equal(globalThis.fetch, outer, 'the outer wrapper is not overwritten');
  } finally { globalThis.fetch = before; }
});

test('the log line never carries the Authorization header, the body or the query values', async () => {
  const { lines, uninstall } = install();
  try {
    await fetch(`https://api.replicate.com/v1/predictions?key=${SECRET_QUERY}`, {
      method: 'POST', headers: { Authorization: `Bearer ${SECRET_BEARER}`, 'x-api-key': SECRET_BEARER }, body: SECRET_BODY,
    });
    assert.equal(lines.length, 1);
    assert.deepEqual(Object.keys(lines[0]).sort(), ['event', 'method', 'path', 'provider']);
    const text = JSON.stringify(lines[0]);
    for (const secret of [SECRET_BEARER, SECRET_BODY, SECRET_QUERY, 'Bearer', 'authorization', 'x-api-key']) {
      assert.ok(!text.toLowerCase().includes(secret.toLowerCase()), `log line must not contain ${secret}`);
    }
  } finally { uninstall(); }
});

test('a loopback that is not 127.0.0.1:<port>, or no loopback, is refused before fetch is touched', () => {
  const before = globalThis.fetch;
  for (const loopback of [undefined, {}, { url: 'http://localhost:4555' }, { url: 'https://api.openai.com' }, { url: 'http://127.0.0.1:4555/x' }]) {
    assert.throws(() => installProviderFetchGuard({ loopback, fetchImpl: async () => new Response('{}') }), /provider_fetch_guard_loopback_required/);
  }
  assert.equal(globalThis.fetch, before);
});
