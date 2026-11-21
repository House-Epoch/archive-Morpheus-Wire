import { test } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { providerFetch, providerProxyUrl, startProviderLoopback, ProviderProxyError } from './provider-proxy.mjs';

// No real provider is ever called: every upstream here is a local stub or a fake fetch.
const TOKEN = 'tok-SECRET-bearer-value';
const FRESH = 'tok-SECRET-fresh-value';
const SERVE = 'https://morpheuswire.test/';
const SERVE_BASE = 'https://morpheuswire.test';

// A fake fetch that records each call and answers with the responder's Response.
function recorder(responder = () => new Response('{}', { status: 200 })) {
  const calls = [];
  const fetchImpl = async (input, init) => {
    calls.push({ input, init });
    return responder(input, init);
  };
  return { calls, fetchImpl };
}

// A local stub standing in for the cloud proxy (or any upstream), on 127.0.0.1 only.
async function stubProxy(handler) {
  const seen = [];
  const server = http.createServer((req, res) => {
    seen.push({ url: req.url, method: req.method, authorization: req.headers.authorization ?? null, cookie: req.headers.cookie ?? null });
    handler(req, res);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  return {
    origin: `http://127.0.0.1:${server.address().port}`,
    seen,
    close: () => new Promise(resolve => { server.close(resolve); server.closeAllConnections(); }),
  };
}

// A raw HTTP request, so the test can set a Host header that fetch would not send.
function raw({ port, path, method = 'GET', headers = {} }) {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port, path, method, headers }, res => {
      const chunks = [];
      res.on('data', chunk => chunks.push(chunk));
      res.on('end', () => resolve({ status: res.statusCode, text: Buffer.concat(chunks).toString('utf8') }));
    });
    req.on('error', reject);
    req.end();
  });
}

async function until(check, ms = 2000) {
  const end = Date.now() + ms;
  while (!check()) {
    if (Date.now() > end) assert.fail('condition not met in time');
    await new Promise(resolve => setTimeout(resolve, 10));
  }
}

test('providerProxyUrl rewrites OpenAI, Replicate and Higgsfield, keeping path and query; anything else is null', () => {
  assert.equal(providerProxyUrl('https://api.openai.com/v1/images/generations?x=1', SERVE),
    SERVE_BASE + '/studio-api/serve/openai/v1/images/generations?x=1');
  assert.equal(providerProxyUrl('https://api.replicate.com/v1/predictions/abc', SERVE),
    SERVE_BASE + '/studio-api/serve/replicate/v1/predictions/abc');
  assert.equal(providerProxyUrl('https://api.higgsfield.ai/requests/u-1/status', SERVE),
    SERVE_BASE + '/studio-api/serve/higgsfield/requests/u-1/status');
  assert.equal(providerProxyUrl('https://replicate.delivery/out.png', SERVE), null);
  assert.equal(providerProxyUrl('http://api.openai.com/v1/models', SERVE), null, 'plain http is not a provider');
  assert.equal(providerProxyUrl('https://api.openai.com.evil.test/v1/models', SERVE), null, 'a look-alike host is not a provider');
  assert.equal(providerProxyUrl('https://api.openai.com:8443/v1/models', SERVE), null, 'a different port is not a provider');
});

test('providerFetch sends OpenAI, Replicate and Higgsfield calls to the cloud proxy with method and body kept', async () => {
  const { calls, fetchImpl } = recorder();
  const fetch = providerFetch({ serveOrigin: SERVE, tokenFor: async () => TOKEN, fetchImpl });
  await fetch('https://api.openai.com/v1/images/generations?x=1', { method: 'POST', body: '{"a":1}' });
  await fetch('https://api.replicate.com/v1/models/prunaai/p-image/predictions', { method: 'POST', body: '{}' });
  await fetch('https://api.replicate.com/v1/predictions/abc123');
  await fetch('https://api.higgsfield.ai/requests/0f3e-uuid/status');
  assert.deepEqual(calls.map(c => c.input), [
    SERVE_BASE + '/studio-api/serve/openai/v1/images/generations?x=1',
    SERVE_BASE + '/studio-api/serve/replicate/v1/models/prunaai/p-image/predictions',
    SERVE_BASE + '/studio-api/serve/replicate/v1/predictions/abc123',
    SERVE_BASE + '/studio-api/serve/higgsfield/requests/0f3e-uuid/status',
  ]);
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(calls[0].init.body, '{"a":1}');
  assert.equal(calls[2].init.method, 'GET');
});

test('a URL that is not a provider origin reaches fetchImpl unchanged, with the same init object, and no token is read', async () => {
  let tokenReads = 0;
  const { calls, fetchImpl } = recorder();
  const fetch = providerFetch({ serveOrigin: SERVE, tokenFor: async () => { tokenReads++; return TOKEN; }, fetchImpl });
  const init = { method: 'GET', headers: { Authorization: 'Bearer other' } };
  const urls = ['https://replicate.delivery/out.png', 'https://api.openai.com.evil.test/v1/x', 'http://api.openai.com/v1/x', 'https://api.openai.com:8443/v1/x'];
  for (const url of urls) await fetch(url, init);
  assert.deepEqual(calls.map(c => c.input), urls);
  assert.ok(calls.every(c => c.init === init), 'the same init object');
  assert.equal(init.headers.Authorization, 'Bearer other', 'the caller header is not touched');
  assert.equal(tokenReads, 0);
});

test('the caller Authorization and x-api-key are replaced by the Connect Morpheus bearer; other headers stay', async () => {
  const { calls, fetchImpl } = recorder();
  const fetch = providerFetch({ serveOrigin: SERVE, tokenFor: async () => TOKEN, fetchImpl });
  await fetch('https://api.openai.com/v1/models', {
    headers: { Authorization: 'Bearer sk-caller-dummy', 'x-api-key': 'dummy', 'Content-Type': 'application/json' },
  });
  const sent = new Headers(calls[0].init.headers);
  assert.equal(sent.get('authorization'), 'Bearer ' + TOKEN);
  assert.equal(sent.get('x-api-key'), null);
  assert.equal(sent.get('content-type'), 'application/json');
});

test('a Request input carries its headers, and the bearer replaces its old authorization', async () => {
  const { calls, fetchImpl } = recorder();
  const fetch = providerFetch({ serveOrigin: SERVE, tokenFor: async () => TOKEN, fetchImpl });
  await fetch(new Request('https://api.replicate.com/v1/predictions/p1', { headers: { authorization: 'Token old' } }));
  assert.equal(calls[0].input, SERVE_BASE + '/studio-api/serve/replicate/v1/predictions/p1');
  assert.equal(calls[0].init.method, 'GET');
  assert.equal(new Headers(calls[0].init.headers).get('authorization'), 'Bearer ' + TOKEN);
});

test('a 401 from the proxy asks tokenFor for one fresh bearer and retries once with it', async () => {
  const tokenCalls = [];
  let n = 0;
  const { calls, fetchImpl } = recorder(() => new Response('', { status: ++n === 1 ? 401 : 200 }));
  const fetch = providerFetch({
    serveOrigin: SERVE,
    tokenFor: async ({ refresh }) => { tokenCalls.push(refresh); return refresh ? FRESH : TOKEN; },
    fetchImpl,
  });
  const res = await fetch('https://api.openai.com/v1/chat/completions', { method: 'POST', body: '{"a":1}' });
  assert.equal(res.status, 200);
  assert.deepEqual(tokenCalls, [false, true]);
  assert.equal(calls.length, 2);
  assert.equal(new Headers(calls[0].init.headers).get('authorization'), 'Bearer ' + TOKEN);
  assert.equal(new Headers(calls[1].init.headers).get('authorization'), 'Bearer ' + FRESH);
  assert.equal(calls[1].init.body, '{"a":1}', 'the same body is sent again');
});

test('a second 401 after the refresh is returned as it is: one retry only', async () => {
  const tokenCalls = [];
  const { calls, fetchImpl } = recorder(() => new Response('', { status: 401 }));
  const fetch = providerFetch({
    serveOrigin: SERVE,
    tokenFor: async ({ refresh }) => { tokenCalls.push(refresh); return TOKEN; },
    fetchImpl,
  });
  const res = await fetch('https://api.replicate.com/v1/predictions/p1');
  assert.equal(res.status, 401);
  assert.equal(calls.length, 2);
  assert.deepEqual(tokenCalls, [false, true]);
});

test('a body that cannot be sent twice (a stream, or a Request with a body) gets no retry on 401', async () => {
  const stream = new ReadableStream({ start(controller) { controller.enqueue(new TextEncoder().encode('x')); controller.close(); } });
  const first = recorder(() => new Response('', { status: 401 }));
  const streamFetch = providerFetch({ serveOrigin: SERVE, tokenFor: async () => TOKEN, fetchImpl: first.fetchImpl });
  assert.equal((await streamFetch('https://api.openai.com/v1/x', { method: 'POST', body: stream })).status, 401);
  assert.equal(first.calls.length, 1);

  const second = recorder(() => new Response('', { status: 401 }));
  const requestFetch = providerFetch({ serveOrigin: SERVE, tokenFor: async () => TOKEN, fetchImpl: second.fetchImpl });
  const request = new Request('https://api.openai.com/v1/x', { method: 'POST', body: 'payload' });
  assert.equal((await requestFetch(request)).status, 401);
  assert.equal(second.calls.length, 1);
});

test('no token is not_connected with no request; a tokenFor error propagates unchanged; a transport failure is proxy_unreachable', async () => {
  const empty = recorder();
  const noToken = providerFetch({ serveOrigin: SERVE, tokenFor: async () => '', fetchImpl: empty.fetchImpl });
  await assert.rejects(noToken('https://api.openai.com/v1/models'), { name: 'ProviderProxyError', code: 'not_connected' });
  assert.equal(empty.calls.length, 0);

  const boom = new Error('vault locked');
  const failing = providerFetch({ serveOrigin: SERVE, tokenFor: async () => { throw boom; }, fetchImpl: recorder().fetchImpl });
  await assert.rejects(failing('https://api.openai.com/v1/models'), err => err === boom);

  const down = providerFetch({
    serveOrigin: SERVE,
    tokenFor: async () => TOKEN,
    fetchImpl: async () => { throw new TypeError('fetch failed'); },
  });
  await assert.rejects(down('https://api.openai.com/v1/models'), err => {
    assert.ok(err instanceof ProviderProxyError);
    assert.equal(err.code, 'proxy_unreachable');
    assert.ok(!String(err.message).includes(TOKEN));
    return true;
  });
});

test('the loopback streams three SSE chunks in order, unbuffered, with the bearer and without the caller auth', async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const upstream = await stubProxy(async (req, res) => {
    res.writeHead(200, { 'content-type': 'text/event-stream' });
    res.write('data: one\n\n');
    await gate; // the second and third chunks wait until the client has the first one
    res.write('data: two\n\n');
    res.write('data: three\n\n');
    res.end('data: [DONE]\n\n');
  });
  const loop = await startProviderLoopback({ serveOrigin: upstream.origin, tokenFor: async () => TOKEN, log: () => {} });
  try {
    assert.equal(loop.openaiBase, loop.url + '/openai/v1');
    assert.equal(loop.replicateBase, loop.url + '/replicate');
    assert.equal(loop.higgsfieldBase, loop.url + '/higgsfield');

    const res = await fetch(`${loop.openaiBase}/chat/completions`, {
      method: 'POST',
      headers: { authorization: 'Bearer sk-local-dummy', 'content-type': 'application/json' },
      body: '{"stream":true}',
    });
    assert.equal(res.status, 200);
    assert.match(res.headers.get('content-type'), /text\/event-stream/);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let text = '';
    while (!text.includes('data: one')) {
      const { value, done } = await reader.read();
      assert.equal(done, false, 'the first chunk arrives before the upstream sends the rest');
      text += decoder.decode(value, { stream: true });
    }
    release();
    for (let chunk = await reader.read(); !chunk.done; chunk = await reader.read()) {
      text += decoder.decode(chunk.value, { stream: true });
    }
    assert.equal(text, 'data: one\n\ndata: two\n\ndata: three\n\ndata: [DONE]\n\n');
    assert.equal(upstream.seen.length, 1);
    assert.equal(upstream.seen[0].url, '/studio-api/serve/openai/v1/chat/completions');
    assert.equal(upstream.seen[0].authorization, 'Bearer ' + TOKEN);
  } finally {
    release();
    await loop.close();
    await upstream.close();
  }
});

test('a Host other than 127.0.0.1 or localhost on the loopback port is refused with 403 and nothing is sent upstream', async () => {
  const upstream = await stubProxy((req, res) => res.end('{}'));
  const loop = await startProviderLoopback({ serveOrigin: upstream.origin, tokenFor: async () => TOKEN, log: () => {} });
  try {
    const port = new URL(loop.url).port;
    const refused = await raw({ port, path: '/openai/v1/models', headers: { host: 'evil.example:' + port } });
    assert.equal(refused.status, 403);
    assert.deepEqual(JSON.parse(refused.text), { error: 'forbidden_host' });
    assert.equal(upstream.seen.length, 0);

    const local = await raw({ port, path: '/openai/v1/models', headers: { host: 'localhost:' + port } });
    assert.equal(local.status, 200, 'localhost on the same port is accepted');
    assert.equal(upstream.seen.length, 1);
  } finally {
    await loop.close();
    await upstream.close();
  }
});

test('a request from a browser page on another site (Origin, or Sec-Fetch-Site cross-site) is 403 and nothing is sent upstream; a cookie never crosses', async () => {
  const upstream = await stubProxy((req, res) => res.end('{}'));
  const loop = await startProviderLoopback({ serveOrigin: upstream.origin, tokenFor: async () => TOKEN, log: () => {} });
  try {
    const port = new URL(loop.url).port;
    const page = await raw({ port, path: '/openai/v1/models', headers: { origin: 'https://evil.example' } });
    assert.equal(page.status, 403);
    assert.deepEqual(JSON.parse(page.text), { error: 'forbidden_origin' });
    const fetchMeta = await raw({ port, path: '/replicate/v1/predictions/p1', headers: { 'sec-fetch-site': 'cross-site' } });
    assert.equal(fetchMeta.status, 403);
    assert.equal(upstream.seen.length, 0);

    const cookied = await raw({ port, path: '/openai/v1/models', headers: { cookie: 'session=abc' } });
    assert.equal(cookied.status, 200, 'a Node caller without Origin is served');
    assert.equal(upstream.seen.length, 1);
    assert.equal(upstream.seen[0].cookie, null);
  } finally {
    await loop.close();
    await upstream.close();
  }
});

test('no Connect Morpheus token is 503 not_connected and nothing is sent upstream', async () => {
  const upstream = await stubProxy((req, res) => res.end('{}'));
  const empty = await startProviderLoopback({ serveOrigin: upstream.origin, tokenFor: async () => null, log: () => {} });
  const broken = await startProviderLoopback({ serveOrigin: upstream.origin, tokenFor: async () => { throw new Error('locked'); }, log: () => {} });
  try {
    for (const loop of [empty, broken]) {
      const res = await fetch(`${loop.replicateBase}/v1/predictions/p1`);
      assert.equal(res.status, 503);
      assert.deepEqual(await res.json(), { error: 'not_connected' });
    }
    assert.equal(upstream.seen.length, 0);
  } finally {
    await empty.close();
    await broken.close();
    await upstream.close();
  }
});

test('a proxy that cannot be reached is 502 proxy_unreachable', async () => {
  const gone = await stubProxy((req, res) => res.end('{}'));
  const origin = gone.origin;
  await gone.close();
  const loop = await startProviderLoopback({ serveOrigin: origin, tokenFor: async () => TOKEN, log: () => {} });
  try {
    const res = await fetch(`${loop.higgsfieldBase}/requests/u-1/status`);
    assert.equal(res.status, 502);
    const text = await res.text();
    assert.deepEqual(JSON.parse(text), { error: 'proxy_unreachable' });
    assert.ok(!text.includes(TOKEN));
  } finally {
    await loop.close();
  }
});

test('an unknown provider path is 404; a non-loopback host is refused at start', async () => {
  const upstream = await stubProxy((req, res) => res.end('{}'));
  const loop = await startProviderLoopback({ serveOrigin: upstream.origin, tokenFor: async () => TOKEN, log: () => {} });
  try {
    const res = await fetch(`${loop.url}/anthropic/v1/messages`);
    assert.equal(res.status, 404);
    assert.deepEqual(await res.json(), { error: 'not_found' });
    assert.equal(upstream.seen.length, 0);
  } finally {
    await loop.close();
    await upstream.close();
  }
  await assert.rejects(startProviderLoopback({ serveOrigin: SERVE, tokenFor: async () => TOKEN, host: '0.0.0.0', log: () => {} }), TypeError);
});

test('one JSON log line per call: provider, path, status and ms; never the token, the query or a body', async () => {
  const upstream = await stubProxy((req, res) => {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end('{"secret-body":1}');
  });
  const logs = [];
  const loop = await startProviderLoopback({ serveOrigin: upstream.origin, tokenFor: async () => TOKEN, log: line => logs.push(line) });
  try {
    await (await fetch(`${loop.replicateBase}/v1/predictions/p1?query-secret=abc`)).text();
    await (await fetch(`${loop.url}/nope?q=1`)).text();
    await until(() => logs.length === 2);
    const proxied = logs.find(line => line.provider === 'replicate');
    assert.deepEqual(Object.keys(proxied).sort(), ['ms', 'path', 'provider', 'status']);
    assert.equal(proxied.path, '/v1/predictions/p1');
    assert.equal(proxied.status, 200);
    assert.equal(typeof proxied.ms, 'number');
    const missed = logs.find(line => line.provider === null);
    assert.equal(missed.status, 404);
    assert.equal(missed.path, '/nope');
    const text = JSON.stringify(logs);
    assert.ok(!text.includes(TOKEN));
    assert.ok(!text.includes('query-secret'));
    assert.ok(!text.includes('secret-body'));
  } finally {
    await loop.close();
    await upstream.close();
  }
});
