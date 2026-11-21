// The Graph Navigator module a host page imports: GET /sdk/navigator/graph-navigator.js and .css (service/sdk/navigator-module.mjs).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createApp } from '../../service/app.mjs';
import { listen } from '../helpers/sa_server.mjs';

async function serve(files) {
  const dir = await mkdtemp(join(tmpdir(), 'sa-nav-'));
  for (const [name, text] of Object.entries(files)) await writeFile(join(dir, name), text);
  const srv = await listen(createApp({ store: createMemoryStore(), env: {}, deps: { navigatorDir: pathToFileURL(dir + '/') }, log: () => {} }));
  return { url: srv.url, close: async () => { await srv.close(); await rm(dir, { recursive: true, force: true }); } };
}

test('navigator module: the built module and stylesheet are served with their types, CORS and an ETag to revalidate', async () => {
  const s = await serve({ 'graph-navigator.js': 'export class GraphNavigator {}', 'graph-navigator.css': '.sa-graph-navigator{}' });
  try {
    const js = await fetch(s.url + '/sdk/navigator/graph-navigator.js');
    assert.equal(js.status, 200);
    assert.equal(js.headers.get('content-type'), 'text/javascript; charset=utf-8');
    assert.equal(js.headers.get('access-control-allow-origin'), '*');
    assert.equal(js.headers.get('cache-control'), 'no-cache');
    assert.equal(await js.text(), 'export class GraphNavigator {}');
    const css = await fetch(s.url + '/sdk/navigator/graph-navigator.css');
    assert.equal(css.headers.get('content-type'), 'text/css; charset=utf-8');
    assert.equal(await css.text(), '.sa-graph-navigator{}');
    const again = await fetch(s.url + '/sdk/navigator/graph-navigator.js', { headers: { 'if-none-match': js.headers.get('etag') } });
    assert.equal(again.status, 304);
  } finally { await s.close(); }
});

test('navigator module: only the two navigator files are served; a checkout without the build says so', async () => {
  const s = await serve({});
  try {
    const missing = await fetch(s.url + '/sdk/navigator/graph-navigator.js');
    assert.equal(missing.status, 404);
    assert.deepEqual(await missing.json(), { error: 'NAVIGATOR_NOT_BUILT' });
    for (const path of ['/sdk/navigator/../../package.json', '/sdk/navigator/index.html', '/sdk/navigator/']) {
      const r = await fetch(s.url + path);
      assert.equal(r.status, 404, path);
    }
  } finally { await s.close(); }
});
