import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { existsSync } from 'node:fs';
if (!existsSync(new URL('../studio-guard.mjs', import.meta.url))) { test('web-guard (homepage root only)', { skip: 'studio-guard.mjs not present in Local Studio' }, () => {}); process.exit(0); }
const { SPA_ROUTE, STUDIO_API, studioUnavailable } = await import('../studio-guard.mjs');

// The same wiring as server.mjs: the 503 answer, then the SPA fallback that must skip the API prefixes.
async function withSite(run) {
  const app = express();
  app.use('/api', (_req, res) => res.status(404).json({ error: 'Not found.' }));
  app.use('/studio-api', studioUnavailable);
  app.get(SPA_ROUTE, (_req, res) => res.type('html').send('<!doctype html><div id="root"></div>'));
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  try { await run(`http://127.0.0.1:${server.address().port}`); } finally { await new Promise(resolve => server.close(resolve)); }
}

test('every Studio API path answers 503 JSON studio_unavailable, never the page shell', async () => {
  await withSite(async base => {
    for (const path of ['/studio-api/wallet', '/studio-api/projects', '/studio-api/providers', '/studio-api/call', '/studio-api']) {
      const r = await fetch(base + path, { method: 'POST' });
      assert.equal(r.status, 503, path);
      assert.match(r.headers.get('content-type') || '', /application\/json/, path);
      assert.deepEqual(await r.json(), { error: 'studio_unavailable' }, path);
    }
  });
});

test('the SPA fallback still serves the page and skips the JSON API prefixes', async () => {
  await withSite(async base => {
    for (const path of ['/', '/studio', '/studio/project_abc', '/settings']) {
      const r = await fetch(base + path);
      assert.equal(r.status, 200, path);
      assert.match(await r.text(), /id="root"/, path);
    }
    const api = await fetch(base + '/api/whatever');
    assert.equal(api.status, 404);
    assert.deepEqual(await api.json(), { error: 'Not found.' });
  });
});

test('the route rules: studio API prefixes are excluded, similar names are not', () => {
  assert.equal(SPA_ROUTE.test('/studio-api/wallet'), false);
  assert.equal(SPA_ROUTE.test('/studio-api'), false);
  assert.equal(SPA_ROUTE.test('/api/x'), false);
  assert.equal(SPA_ROUTE.test('/studio-apix'), true);
  assert.equal(SPA_ROUTE.test('/studio'), true);
  assert.equal(STUDIO_API.test('/studio-api/projects/p1'), true);
  assert.equal(STUDIO_API.test('/studio-apix'), false);
});
