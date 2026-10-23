import test from 'node:test';
import assert from 'node:assert/strict';
import os from 'node:os';
import { createApp } from '../src/core/app.js';
import { fixture, users } from './helpers.js';
import { makeRepo, mcpService } from './stack.js';

// Local app: a conversation answer never approves a paid wave. /internal/confirm_wave refuses; the widget path stays.
const TOKEN = 'test-local-service-0123456789abcdef0123456789abcdef';
test('local mode refuses /internal/confirm_wave with 403 WIDGET_APPROVAL_ONLY_LOCAL', async t => {
  const db = await fixture(), repo = makeRepo(db);
  const app = createApp({ env: { PUBLIC_ORIGIN: 'https://plugin.test', NODE_ENV: 'test', SERVICE_TOKEN: TOKEN }, service: mcpService, repo,
    local: { user: users[0], mediaDir: os.tmpdir() } });
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r));
  t.after(async () => { await new Promise(r => server.close(r)); await db.close(); });
  const url = 'http://127.0.0.1:' + server.address().port;
  const r = await fetch(url + '/internal/confirm_wave', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + TOKEN, 'x-user-id': users[0] },
    body: JSON.stringify({ project_id: 'x' }) });
  assert.equal(r.status, 403);
  assert.deepEqual(await r.json(), { error: 'WIDGET_APPROVAL_ONLY_LOCAL' });
  // the widget approve route is still reachable (it validates the body instead of refusing)
  const a = await fetch(url + '/internal/approve', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + TOKEN, 'x-user-id': users[0] }, body: '{}' });
  assert.equal(a.status, 400);
});
