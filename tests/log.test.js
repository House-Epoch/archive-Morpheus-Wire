import { test } from 'node:test';
import assert from 'node:assert/strict';
import { formatLine, logLine } from '../src/core/log.js';

test('string entry gives a non-empty line with the message', () => {
  const o = JSON.parse(formatLine('queue started'));
  assert.equal(o.message, 'queue started');
  assert.equal(o.level, 'info');
});

test('object entry keeps its fields and a readable message', () => {
  const line = formatLine({ event: 'queue_dispatch_failed', job_id: 'job_42', route: '/mcp', code: 'provider_refused', status: 502 });
  const o = JSON.parse(line);
  assert.ok(o.message.length > 0);
  assert.match(o.message, /queue_dispatch_failed/);
  assert.match(o.message, /provider_refused/);
  assert.equal(o.job_id, 'job_42');
  assert.equal(o.route, '/mcp');
  assert.equal(o.code, 'provider_refused');
  assert.equal(o.level, 'error');
});

test('Error entries and Error fields carry message and stack (not {})', () => {
  const direct = JSON.parse(formatLine(new Error('boom exploded')));
  assert.match(direct.message, /boom exploded/);
  assert.match(direct.error.stack, /boom exploded/);
  const nested = JSON.parse(formatLine({ event: 'tool_failed', job_id: 'j1', error: Object.assign(new Error('db timeout'), { code: '57014' }) }));
  assert.match(nested.message, /db timeout/);
  assert.equal(nested.error.message, 'db timeout');
  assert.equal(nested.error.code, '57014');
  assert.ok(nested.error.stack);
  assert.equal(nested.level, 'error');
});

test('secrets are redacted', () => {
  const o = JSON.parse(formatLine({ event: 'x', access_token: 'abc123', detail: { client_secret: 's', note: 'Bearer abcdefghijkl1234' } }));
  assert.equal(o.access_token, '[redacted]');
  assert.equal(o.detail.client_secret, '[redacted]');
  assert.doesNotMatch(JSON.stringify(o), /abcdefghijkl1234/);
});

test('logLine writes one non-empty line to the console', () => {
  const seen = [];
  const log = console.log, err = console.error;
  console.log = l => seen.push(l); console.error = l => seen.push(l);
  try { logLine('hello'); logLine({ event: 'a_failed', error: new Error('bad') }); } finally { console.log = log; console.error = err; }
  assert.equal(seen.length, 2);
  assert.ok(seen.every(l => l.trim().length > 0 && JSON.parse(l).message));
});
