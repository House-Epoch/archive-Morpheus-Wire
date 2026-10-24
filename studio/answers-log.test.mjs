// Directive 72b: every model call's raw answer is appended to answers.jsonl, unchanged, through each touched path.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { appendAnswer, answersLogFor, answersFileOf, answersFileForProject, answerStage } from './answers-log.mjs';
import { tieredCall } from './skill/schema.mjs';
import { stage1Call, CONFIG } from './pregraph.mjs';
import { callJob } from './stage2-modes.mjs';
import { GraphNoteLoop } from './skill/graph-note.mjs';
import { GraphNoteMesh } from './skill/graph-note-mesh.mjs';

// Round-trip check: a curly apostrophe (U+2019) and an em dash (U+2014) must come back exactly as the model sent them.
const RAW = 'Ann’s line — “quoted” {"characters":["Ann’s"]}';
const JSON_RAW = '{"characters":["Ann’s — door"]}';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'answers-72b-'));
const fresh = () => path.join(dir, 'run' + Math.random().toString(36).slice(2) + '.answers.jsonl');
const lines = file => fs.readFileSync(file, 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l));

test('appendAnswer appends one UTF-8 line per call, raw answer unchanged, call_id unique', () => {
  const file = fresh();
  appendAnswer(file, { run: 'project_x', stage: 'time_graph', job: 'time_point_0001', model: 'm', answer: RAW });
  appendAnswer(file, { run: 'project_x', stage: 'postman', job: 'a,b', model: 'm', answer: JSON_RAW });
  const rows = lines(file);
  assert.equal(rows.length, 2);
  assert.equal(rows[0].answer, RAW);
  assert.equal(rows[1].answer, JSON_RAW);
  assert.ok(fs.readFileSync(file, 'utf8').includes('Ann’s line — “quoted”'), 'literal UTF-8 in the file, not escaped');
  assert.equal(rows[0].run, 'project_x');
  assert.equal(rows[0].stage, 'time_graph');
  assert.equal(rows[0].job, 'time_point_0001');
  assert.ok(!Number.isNaN(Date.parse(rows[0].at)));
  assert.ok(rows[0].call_id && rows[0].call_id !== rows[1].call_id);
});

test('appendAnswer never throws into the caller (warns instead)', t => {
  const warn = t.mock.method(console, 'warn', () => {});
  const blocker = fresh();
  fs.writeFileSync(blocker, 'not a directory');
  assert.doesNotThrow(() => appendAnswer(path.join(blocker, 'sub', 'x.answers.jsonl'), { stage: 's', answer: RAW }));
  assert.equal(warn.mock.calls.length, 1);
});

test('path helpers: records prefix, per-project file, Graph Note stage names', () => {
  assert.equal(answersFileOf(path.join('runs', 'd59.julie.records.jsonl')), path.join('runs', 'd59.julie.answers.jsonl'));
  assert.equal(answersFileForProject('project_x', dir), path.join(dir, 'project_x.answers.jsonl'));
  assert.equal(answerStage('graph_note_postman'), 'postman');
  assert.equal(answerStage('graph_note_L4'), 'specialist_L4');
  assert.equal(answerStage('graph_note_inbox'), 'graph_note_inbox');
});

test('tiered call (binding and every tieredCall path) logs the raw answer with its stage and job', async () => {
  const file = fresh();
  const ask = async () => ({ text: RAW, input: 3, output: 4 });
  const { out } = await tieredCall(ask, { callType: 'binding_characters', tier1: 'T1', tier2: '', tier3: '{}', model: 'm', config: { answersLog: answersLogFor(file, 'project_x') }, stage: 'binding_r1', job: 'characters_a' });
  assert.equal(out.text, RAW);
  const [row] = lines(file);
  assert.equal(row.answer, RAW);
  assert.equal(row.stage, 'binding_r1');
  assert.equal(row.job, 'characters_a');
  assert.equal(row.run, 'project_x');
});

test('Time Graph call (stage1Call, legacy path) logs the raw answer before parsing', async () => {
  const file = fresh();
  const config = { ...CONFIG, stage1Model: 'm', stage1Effort: 'low', stage1MaxTokens: 200, answersLog: answersLogFor(file, 'project_x'),
    callModel: async () => ({ text: JSON_RAW, input: 1, output: 1 }) };
  await stage1Call({ tp: { time_point: 'time_point_0001', text: 'x' }, config });
  const [row] = lines(file);
  assert.equal(row.answer, JSON_RAW);
  assert.equal(row.stage, 'time_graph');
  assert.equal(row.job, 'time_point_0001');
});

test('stage2 job call logs the raw answer per attempt', async () => {
  const file = fresh();
  const ctx = { config: { repairModel: 'm', repairEffort: 'low', repairMaxTokens: 100, answersLog: answersLogFor(file, 'project_x') },
    client: { call: async () => ({}) }, project: 'project_x', ask: async () => ({ text: RAW, input: 1, output: 1 }), record: async () => {} };
  await callJob({ pass: 'cleanup', round: 1, job: 'cleanup_x', system: 'S', user: 'U', offered: [], ctx });
  const [row] = lines(file);
  assert.equal(row.answer, RAW);
  assert.equal(row.stage, 'stage2_cleanup');
  assert.equal(row.job, 'cleanup_x');
});

test('Graph Note postman and specialist asks log their raw answers under postman / specialist_L<n>', async () => {
  const file = fresh();
  const fake = { ask: async () => ({ text: JSON_RAW, input: 1, output: 1 }), signal: undefined, _stopped: () => false, _inFlight: 0, opt: () => 'low', _askModel: GraphNoteLoop.prototype._askModel,
    config: { repairModel: 'm', graphNoteEffort: 'low', repairMaxTokens: 100, answersLog: answersLogFor(file, 'project_x') } };
  const spec = await GraphNoteMesh.prototype._ask.call(fake, 'graph_note_L2', { tier1: 'T1', tier2: '', tier3: '{}', format: null }, 'a,b');
  assert.deepEqual(spec, { characters: ['Ann’s — door'] });
  await GraphNoteMesh.prototype._ask.call(fake, 'graph_note_postman', { tier1: 'T1', tier2: '', tier3: '{}', format: null }, 'p1');
  const rows = lines(file);
  assert.deepEqual(rows.map(r => [r.stage, r.job, r.answer]), [['specialist_L2', 'a,b', JSON_RAW], ['postman', 'p1', JSON_RAW]]);
});
