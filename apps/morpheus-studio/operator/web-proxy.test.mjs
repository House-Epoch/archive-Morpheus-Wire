import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import express from 'express';
import { existsSync } from 'node:fs';
if (!existsSync(new URL('../studio-guard.mjs', import.meta.url))) { test('web-proxy (homepage root only)', { skip: 'studio-guard.mjs not present in Local Studio' }, () => {}); process.exit(0); }
const { studioGate, studioProxy } = await import('../studio-guard.mjs');

// A local stand-in for the Studio service: the test decides what it answers.
async function listen(handler) {
  const server = http.createServer(handler);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  return { server, url: `http://127.0.0.1:${server.address().port}` };
}
const close = server => new Promise(resolve => server.close(resolve));

// The same mount as server.mjs: the gate under /studio-api, nothing else on the site.
async function withSite(gate, run) {
  const app = express();
  app.use('/studio-api', gate);
  const site = await listen(app);
  try { await run(site.url); } finally { await close(site.server); }
}

function readBody(req) {
  return new Promise(resolve => {
    let data = '';
    req.setEncoding('utf8');
    req.on('data', chunk => { data += chunk; });
    req.on('end', () => resolve(data));
  });
}

test('the proxy forwards method, path, query, body, cookies and authorization', async () => {
  const upstream = await listen(async (req, res) => {
    const body = await readBody(req);
    res.setHeader('content-type', 'application/json');
    res.end(JSON.stringify({ method: req.method, url: req.url, body, cookie: req.headers.cookie, authorization: req.headers.authorization }));
  });
  try {
    await withSite(studioGate(upstream.url), async base => {
      const r = await fetch(base + '/studio-api/call?probe=1', {
        method: 'POST',
        headers: { 'content-type': 'application/json', cookie: 'sid=abc', authorization: 'Bearer test-token' },
        body: JSON.stringify({ tool: 'wallet' }),
      });
      assert.equal(r.status, 200);
      assert.match(r.headers.get('content-type') || '', /application\/json/);
      assert.deepEqual(await r.json(), {
        method: 'POST',
        url: '/studio-api/call?probe=1',
        body: '{"tool":"wallet"}',
        cookie: 'sid=abc',
        authorization: 'Bearer test-token',
      });
    });
  } finally {
    await close(upstream.server);
  }
});

test('the proxy passes status and Set-Cookie back', async () => {
  const upstream = await listen((_req, res) => {
    res.statusCode = 201;
    res.setHeader('set-cookie', ['a=1; Path=/', 'b=2; Path=/']);
    res.end('{}');
  });
  try {
    await withSite(studioGate(upstream.url), async base => {
      const r = await fetch(base + '/studio-api/projects', { method: 'POST', body: '{}', headers: { 'content-type': 'application/json' } });
      assert.equal(r.status, 201);
      assert.deepEqual(r.headers.getSetCookie(), ['a=1; Path=/', 'b=2; Path=/']);
    });
  } finally {
    await close(upstream.server);
  }
});

test('SSE chunks reach the browser as they are written, not after the answer ends', { timeout: 10000 }, async () => {
  let release;
  const released = new Promise(resolve => { release = resolve; });
  const upstream = await listen(async (_req, res) => {
    res.setHeader('content-type', 'text/event-stream');
    res.write('data: one\n\n');
    await released;
    res.write('data: two\n\n');
    res.end();
  });
  try {
    await withSite(studioGate(upstream.url), async base => {
      const r = await fetch(base + '/studio-api/stream');
      assert.match(r.headers.get('content-type') || '', /text\/event-stream/);
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      const first = await reader.read();
      // The second chunk is still held upstream: the first one must already be here.
      assert.match(decoder.decode(first.value), /data: one/);
      release();
      let rest = '';
      for (;;) {
        const next = await reader.read();
        if (next.done) break;
        rest += decoder.decode(next.value);
      }
      assert.match(rest, /data: two/);
    });
  } finally {
    release();
    await close(upstream.server);
  }
});

test('an unreachable Studio answers 502 studio_unreachable and logs no body or auth', async () => {
  const dead = await listen((_req, res) => res.end());
  const target = dead.url;
  await close(dead.server);
  const logged = [];
  await withSite(studioGate(target, { log: (event, fields) => logged.push({ event, ...fields }) }), async base => {
    const r = await fetch(base + '/studio-api/wallet', {
      method: 'POST', body: '{"secret":"do-not-log"}', headers: { 'content-type': 'application/json', authorization: 'Bearer do-not-log-token' },
    });
    assert.equal(r.status, 502);
    assert.deepEqual(await r.json(), { error: 'studio_unreachable' });
  });
  assert.equal(logged.length, 1);
  assert.equal(logged[0].event, 'studio.unreachable');
  assert.doesNotMatch(JSON.stringify(logged), /do-not-log/);
});

test('with STUDIO_INTERNAL_URL unset the gate answers 503 studio_unavailable', async () => {
  for (const target of [undefined, '']) {
    await withSite(studioGate(target), async base => {
      const r = await fetch(base + '/studio-api/wallet');
      assert.equal(r.status, 503);
      assert.match(r.headers.get('content-type') || '', /application\/json/);
      assert.deepEqual(await r.json(), { error: 'studio_unavailable' });
    });
  }
});

test('an absolute-form request line cannot move the proxy to another host', async () => {
  let upstreamHits = 0;
  const upstream = await listen((_req, res) => { upstreamHits += 1; res.end('{}'); });
  try {
    await withSite(studioGate(upstream.url), async base => {
      const { hostname, port } = new URL(base);
      const status = await new Promise((resolve, reject) => {
        const req = http.request({ host: hostname, port, path: 'http://evil.invalid/studio-api/wallet', method: 'GET' }, res => {
          res.resume();
          resolve(res.statusCode);
        });
        req.on('error', reject);
        req.end();
      });
      assert.equal(status, 400);
    });
    assert.equal(upstreamHits, 0);
  } finally {
    await close(upstream.server);
  }
});

test('the proxy factory keeps the target path prefix and trims a trailing slash', async () => {
  const upstream = await listen((req, res) => res.end(req.url));
  try {
    const handler = studioProxy(upstream.url + '/');
    const app = express();
    app.use('/studio-api', handler);
    const site = await listen(app);
    try {
      const r = await fetch(site.url + '/studio-api/health?x=2');
      assert.equal(await r.text(), '/studio-api/health?x=2');
    } finally {
      await close(site.server);
    }
  } finally {
    await close(upstream.server);
  }
});
