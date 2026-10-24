import test from 'node:test';
import assert from 'node:assert/strict';
import { runTool } from './tools.mjs';
import { errorBody, logLine, safeText } from './toollog.mjs';

// A secret-looking marker in the arguments: it must never reach the log.
const SECRET = 'SCRIPT-TEXT-MARKER-7731';

/** A ctx with a line sink, so each test reads exactly what was written to stderr. */
function sinkCtx(extra = {}) {
  const lines = [];
  return { lines, ctx: { person: { id: 'u1', email: 'x@example.invalid' }, project: 'project_julie', logLine: line => lines.push(line), ...extra } };
}
const tools = handler => [{ name: 'probe', params: { type: 'object', properties: { text: { type: 'string', maxLength: 50 } }, required: ['text'], additionalProperties: false }, handler }];

test('a tool that throws logs one line with tool, step, error, status and body, and no argument text', async () => {
  const { ctx, lines } = sinkCtx();
  const handler = async () => { throw Object.assign(new Error('story_atom_start: refused'), { status: 502, body: 'upstream said no' }); };
  const r = await runTool(ctx, 'probe', JSON.stringify({ text: SECRET }), tools(handler));
  // The failure's log ref (studio/obs.mjs) goes back to the model and is on the stderr line too.
  assert.match(r.data.ref, /^E-[0-9A-HJKMNP-TV-Z]{6}$/);
  assert.deepEqual(r, { ok: false, data: { error: 'story_atom_start: refused', ref: r.data.ref } });
  assert.equal(lines.length, 1);
  assert.equal(lines[0].includes(SECRET), false, 'argument text is never logged');
  const rec = JSON.parse(lines[0]);
  assert.equal(rec.kind, 'chat_tool_failed');
  assert.equal(rec.tool, 'probe');
  assert.equal(rec.step, 'handler');
  assert.equal(rec.error, 'story_atom_start: refused');
  assert.equal(rec.status, 502);
  assert.equal(rec.body, 'upstream said no');
  assert.equal(rec.project, 'project_julie');
  assert.equal(rec.user, 'u1');
  assert.match(rec.at, /^\d{4}-\d{2}-\d{2}T/);
  assert.equal(rec.ref, r.data.ref);
});

test('argument text never appears in any failure line, whatever the step', async () => {
  const { ctx, lines } = sinkCtx();
  await runTool(ctx, 'nope', JSON.stringify({ text: SECRET }));                          // lookup
  await runTool(ctx, 'probe', '{"text": "' + SECRET + '"', tools(async () => 'x'));     // parse (truncated JSON)
  await runTool(ctx, 'probe', JSON.stringify({ text: SECRET, extra: 1 }), tools(async () => 'x')); // validate
  assert.equal(lines.length, 3);
  for (const line of lines) assert.equal(line.includes(SECRET), false, line);
  assert.deepEqual(lines.map(l => JSON.parse(l).step), ['lookup', 'parse', 'validate']);
  assert.equal(JSON.parse(lines[0]).error, 'unknown_tool');
  assert.equal(JSON.parse(lines[1]).error, 'invalid_json_arguments');
});

test('a passing tool logs nothing and returns its data unchanged', async () => {
  const { ctx, lines } = sinkCtx();
  const r = await runTool(ctx, 'probe', JSON.stringify({ text: SECRET }), tools(async (_c, a) => ({ echoed: a.text.length })));
  assert.deepEqual(r, { ok: true, data: { echoed: SECRET.length } });
  assert.deepEqual(lines, []);
});

test('the log line is one JSON line with no raw newlines, even when the error has them', async () => {
  const { ctx, lines } = sinkCtx();
  await runTool(ctx, 'probe', JSON.stringify({ text: 'a' }), tools(async () => { throw new Error('line one\nline two'); }));
  assert.equal(lines.length, 1);
  assert.equal(lines[0].includes('\n'), false);
  assert.equal(JSON.parse(lines[0]).error, 'line one line two');
});

test('safeText redacts bearer tokens and key=value credentials, and caps length at 500', () => {
  assert.equal(safeText('auth Bearer abc.def-123 failed'), 'auth Bearer [redacted] failed');
  assert.equal(safeText('{"token":"sk-live-999","ok":false}'), '{"token":"[redacted]","ok":false}');
  assert.equal(safeText('x'.repeat(900)).length, 500);
  assert.equal(safeText(undefined), '');
  assert.equal(safeText({ a: 1 }), '{"a":1}');
});

test('errorBody reads error.body, then the cause message, and is absent when neither exists', () => {
  assert.equal(errorBody({ body: 'upstream 409' }), 'upstream 409');
  assert.equal(errorBody({ cause: new Error('socket closed') }), 'socket closed');
  assert.equal(errorBody(new Error('plain')), undefined);
});

test('logLine writes one stamped JSON line to the sink', () => {
  const out = [];
  logLine({ kind: 'pregraph_start_failed', step: 'validate', status: 400 }, line => out.push(line));
  assert.equal(out.length, 1);
  const rec = JSON.parse(out[0]);
  assert.equal(rec.kind, 'pregraph_start_failed');
  assert.equal(rec.status, 400);
  assert.match(rec.at, /^\d{4}-\d{2}-\d{2}T/);
});
