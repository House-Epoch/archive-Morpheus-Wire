// The operator's use of the logger: tool calls and failures (the PDF build failure no_attached_script), refs, readRecent.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

process.env.OBS_LOG_DIR = mkdtempSync(path.join(tmpdir(), 'obs-op-'));
const { obs, readRecent } = await import('./log.mjs');
const { runTool, argsSummary, SKILLS } = await import('./tools.mjs');
const { withContext, REF_RE } = await import('./obs.mjs');
const events = () => readFileSync(obs.file, 'utf8').trim().split('\n').map(l => JSON.parse(l));

// A person with a chat file (a PDF) but nothing in the pasted-script slot: what Nik had.
const ctx = {
  person: { id: 'user_1' }, project: 'project_julie',
  store: { getSource: async () => null },
  sa: async () => { throw new Error('no service call expected'); },
};

test('build_graph attached:true with no attached script: model gets error + ref, log has the full record in the turn trace', async () => {
  const r = await withContext({ trace: 't_0123456789abcdef', user: 'user_1', project: 'project_julie' }, () => runTool(ctx, 'build_graph', JSON.stringify({ attached: true })));
  assert.equal(r.ok, false);
  assert.equal(r.data.error, 'no_attached_script');
  assert.match(r.data.ref, REF_RE);
  const rec = events().find(e => e.ref === r.data.ref);
  assert.equal(rec.ev, 'tool.error'); assert.equal(rec.lvl, 'error'); assert.equal(rec.tool, 'build_graph');
  assert.equal(rec.error, 'no_attached_script'); assert.equal(rec.trace, 't_0123456789abcdef'); assert.equal(rec.project, 'project_julie');
  assert.deepEqual(rec.args, { attached: true });
  assert.ok(rec.at?.some(f => f.startsWith('tool-helpers.mjs:')), 'the throwing frame is recorded: ' + JSON.stringify(rec.at));
});

test('a successful tool call is one tool.call line; refused arguments get a ref too', async () => {
  const ok = await withContext({ trace: 't_aaaaaaaaaaaaaaaa' }, () => runTool({ ...ctx, readSkill: async () => ({ content: 'x' }) }, 'read_skill', JSON.stringify({ name: Object.keys(SKILLS)[0] })));
  assert.equal(ok.ok, true);
  assert.ok(events().some(e => e.ev === 'tool.call' && e.trace === 't_aaaaaaaaaaaaaaaa' && e.tool === 'read_skill' && e.ok === true));
  const bad = await runTool(ctx, 'no_such_tool', '{}');
  assert.equal(bad.data.error, 'unknown_tool'); assert.match(bad.data.ref, REF_RE);
  const badJson = await runTool(ctx, 'build_graph', '{nope');
  assert.equal(badJson.data.error, 'invalid_json_arguments'); assert.match(badJson.data.ref, REF_RE);
});

test('argsSummary keeps ids, flags and counts, never text', () => {
  const s = argsSummary({ project_id: 'project_x', attached: true, text: 'INT. HOUSE - NIGHT. secret script', name: 'Julie', files: [1, 2], from: 3 });
  assert.deepEqual(s, { project_id: 'project_x', attached: true, text: '[33 chars]', name: '[5 chars]', files: '[2 items]', from: 3 });
});

test('readRecent: newest first, filtered, capped', () => {
  for (let i = 0; i < 5; i++) withContext({ user: 'user_9', project: 'project_r' }, () => obs.error('x.fail', new Error('e' + i)));
  const got = readRecent(r => r.user === 'user_9' && r.project === 'project_r', { max: 3 });
  assert.deepEqual(got.map(r => r.error), ['e4', 'e3', 'e2']);
});
