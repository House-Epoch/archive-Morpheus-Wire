import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createObs, redact, scrub, withContext, traceHeaders, newRef, REF_RE, TRACE_HEADER, validTrace } from './obs.mjs';

const lines = file => readFileSync(file, 'utf8').trim().split('\n').map(l => JSON.parse(l));

test('event: one JSON line with service, level, context and fields', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'obs-'));
  const obs = createObs({ service: 'op', dir });
  withContext({ trace: 't_abcdef123456', user: 'u1', project: 'project_x' }, () => obs.info('tool.call', { tool: 'build_graph', ms: 12 }));
  const [rec] = lines(obs.file);
  assert.equal(rec.svc, 'op'); assert.equal(rec.lvl, 'info'); assert.equal(rec.ev, 'tool.call');
  assert.equal(rec.trace, 't_abcdef123456'); assert.equal(rec.user, 'u1'); assert.equal(rec.project, 'project_x'); assert.equal(rec.tool, 'build_graph');
});

test('error: returns a ref code, writes it with message, status and code', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'obs-'));
  const obs = createObs({ service: 'op', dir });
  const ref = obs.error('tool.error', Object.assign(new Error('no_attached_script'), { status: 400, code: 'X' }), { tool: 'build_graph' });
  assert.match(ref, REF_RE);
  const [rec] = lines(obs.file);
  assert.equal(rec.lvl, 'error'); assert.equal(rec.ref, ref); assert.equal(rec.error, 'no_attached_script'); assert.equal(rec.status, 400); assert.equal(rec.code, 'X');
  assert.equal(obs.recentErrors().length, 1);
});

test('redact: secrets by key and by shape, contents by size only', () => {
  const jwt = 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijk';
  const out = redact({ Authorization: 'Bearer abc', access_token: 'x', note: 'sent ' + jwt, text: 'secret script body', nested: { api_key: 'k', ok: 1 }, bytes: Buffer.from('abc') });
  assert.equal(out.Authorization, '[redacted]'); assert.equal(out.access_token, '[redacted]');
  assert.ok(!out.note.includes('eyJ')); assert.equal(out.text, '[omitted 18 chars]'); assert.equal(out.nested.api_key, '[redacted]'); assert.equal(out.nested.ok, 1);
  assert.equal(out.bytes, '[omitted 3 bytes]');
  assert.deepEqual(redact({ prompt_tokens: 812, has_token: true, token: 'abc' }), { prompt_tokens: 812, has_token: true, token: '[redacted]' });
  assert.ok(!scrub('Bearer sk-abcdefghijklmnop').includes('sk-abc'));
});

test('rotation: a full file is renamed and only `keep` old files stay', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'obs-'));
  let n = 0;
  const obs = createObs({ service: 'op', dir, maxBytes: 300, keep: 2, now: () => new Date(Date.UTC(2026, 0, 1, 0, 0, n++)) });
  for (let i = 0; i < 20; i++) obs.info('x', { i, pad: 'p'.repeat(60) });
  const files = readdirSync(dir);
  assert.ok(files.includes('events.jsonl'));
  assert.equal(files.filter(f => f !== 'events.jsonl').length, 2);
});

test('a log write failure never throws', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'obs-'));
  writeFileSync(path.join(dir, 'blocker'), 'x');
  const obs = createObs({ service: 'op', dir: path.join(dir, 'blocker', 'sub') });
  assert.doesNotThrow(() => obs.info('x'));
});

test('http middleware: takes a valid incoming trace, echoes it, logs one http line in that trace', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'obs-'));
  const obs = createObs({ service: 'sa', dir });
  const handlers = {};
  const res = { statusCode: 502, headers: {}, locals: {}, setHeader(k, v) { this.headers[k] = v; }, on(e, f) { handlers[e] = f; } };
  let inside;
  obs.http()({ method: 'POST', url: '/mcp?x=1', headers: { [TRACE_HEADER]: 't_0123456789ab' } }, res, () => { inside = traceHeaders(); });
  handlers.finish();
  assert.equal(res.headers[TRACE_HEADER], 't_0123456789ab');
  assert.deepEqual(inside, { [TRACE_HEADER]: 't_0123456789ab' });
  const [rec] = lines(obs.file);
  assert.equal(rec.ev, 'http'); assert.equal(rec.path, '/mcp'); assert.equal(rec.status, 502); assert.equal(rec.trace, 't_0123456789ab'); assert.equal(rec.lvl, 'warn');
});

test('ids: refs and traces have fixed shapes; a malformed incoming trace is refused', () => {
  assert.match(newRef(), REF_RE);
  assert.equal(validTrace('t_0123456789ab'), 't_0123456789ab');
  assert.equal(validTrace('bad id with spaces'), null);
  assert.equal(validTrace('t_' + 'a'.repeat(80)), null);
});
