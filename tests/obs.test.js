import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { stack } from './stack.js';

// Observability: every event is one JSON line in <OBS_LOG_DIR>/events.jsonl; the tests point OBS_LOG_DIR at a temp dir.
const REF = /^E-[0-9A-HJKMNP-TV-Z]{6}$/;
const newDir = () => mkdtempSync(path.join(tmpdir(), 'mw-obs-test-'));
const events = dir => (existsSync(path.join(dir, 'events.jsonl')) ? readFileSync(path.join(dir, 'events.jsonl'), 'utf8') : '')
  .split('\n').filter(Boolean).map(line => JSON.parse(line));
// The http event is written when the response finishes, which can land just after the client reads the reply.
async function waitFor(read) {
  for (let i = 0; i < 100; i++) {
    const found = read();
    if (found) return found;
    await new Promise(r => setTimeout(r, 20));
  }
  return null;
}

test('a request trace header is echoed in the response and logged on its http event', async () => {
  const dir = newDir();
  const s = await stack({ env: { OBS_LOG_DIR: dir } });
  try {
    const trace = 't_0123456789abcd';
    const r = await fetch(s.url + '/health', { headers: { 'x-morpheus-trace': trace } });
    await r.text();
    assert.equal(r.status, 200);
    assert.equal(r.headers.get('x-morpheus-trace'), trace);
    const http = await waitFor(() => events(dir).find(e => e.ev === 'http' && e.trace === trace));
    assert.ok(http, 'an http event carries the trace');
    assert.equal(http.path, '/health');
    assert.equal(http.status, 200);
    assert.equal(http.from, 'header');
  } finally { await s.close(); }
});

test('a server error reply carries a ref that the event log records', async () => {
  const dir = newDir();
  const s = await stack({ env: { OBS_LOG_DIR: dir } });
  try {
    // An empty body fails the token schema: a ZodError, answered 400 by the central handler.
    const r = await fetch(s.url + '/oauth/token', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({}) });
    const body = await r.json();
    assert.equal(r.status, 400);
    assert.match(body.ref, REF);
    const logged = await waitFor(() => events(dir).find(e => e.ev === 'http.error' && e.ref === body.ref));
    assert.ok(logged, 'the error event carries the same ref');
    assert.equal(logged.lvl, 'warn');
    assert.equal(logged.status, 400);
  } finally { await s.close(); }
});

test('an /mcp call without a token logs auth.refused', async () => {
  const dir = newDir();
  const s = await stack({ env: { OBS_LOG_DIR: dir } });
  try {
    const r = await s.rpc('tools/list', {}, { auth: null });
    assert.equal(r.status, 401);
    const refused = await waitFor(() => events(dir).find(e => e.ev === 'auth.refused' && e.why === 'no_token'));
    assert.ok(refused, 'auth.refused with why no_token');
    assert.equal(refused.lvl, 'warn');
  } finally { await s.close(); }
});

test('bearer tokens never appear in the event log', async () => {
  const dir = newDir();
  const s = await stack({ env: { OBS_LOG_DIR: dir } });
  try {
    const presented = 'x'.repeat(43);
    const ok = await s.rpc('tools/list', {});
    assert.equal(ok.status, 200);
    const bad = await s.rpc('tools/list', {}, { auth: presented });
    assert.equal(bad.status, 401);
    assert.ok(await waitFor(() => events(dir).find(e => e.ev === 'auth.refused' && e.why === 'invalid_token')), 'the refusal is logged');
    const raw = readFileSync(path.join(dir, 'events.jsonl'), 'utf8');
    assert.ok(raw.includes('"ev":"http"'), 'the log has content to check');
    assert.ok(!raw.includes(s.token), 'the valid bearer is not logged');
    assert.ok(!raw.includes(presented), 'the presented bearer is not logged');
  } finally { await s.close(); }
});
