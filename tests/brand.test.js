import { test } from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { brandPaths, withBrand } from '../src/brand.js';

test('the mark is served as PNGs, an app tile and a favicon, in front of the core app', async () => {
  const core = express();
  core.get('/health', (_q, s) => s.json({ ok: true }));
  const server = withBrand(core).listen(0);
  const url = 'http://127.0.0.1:' + server.address().port;
  try {
    for (const path of ['/favicon.ico', '/brand/png/morpheus-icon-512.png', '/brand/png/morpheus-icon-192.png', '/brand/morpheus-icon.svg']) {
      const r = await fetch(url + path);
      assert.equal(r.status, 200, path);
      assert.ok((await r.arrayBuffer()).byteLength > 100, path);
    }
    assert.equal((await fetch(url + '/favicon.ico')).headers.get('content-type'), 'image/x-icon');
    assert.match((await fetch(url + '/brand/png/morpheus-icon-512.png')).headers.get('content-type'), /^image\/png/);
    assert.ok(brandPaths.includes('/brand/png/morpheus-mark-white-512.png'));
    assert.deepEqual(await (await fetch(url + '/health')).json(), { ok: true });
  } finally {
    server.close();
  }
});
