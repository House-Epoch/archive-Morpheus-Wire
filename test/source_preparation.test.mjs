import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { setImmediate as nextTurn } from 'node:timers/promises';

const data = mkdtempSync(join(tmpdir(), 'storyatom_source_preparation_'));
process.env.SA_DATA_DIR = data;
process.env.SA_RUNS_DIR = join(data, 'runs');
const core = await import('../service/core.mjs');
const { startUploadedRun, startSourceRun } = await import('../service/file-start.mjs');
test.after(() => rmSync(data, { recursive: true, force: true }));
const stored = run => JSON.parse(readFileSync(join(data, 'runs', run, 'state.json'), 'utf8'));
const deferred = () => { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; };
function changed(run, type) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { core.bus.off('update', receive); reject(new Error('source event timed out')); }, 2000);
    function receive(event) {
      if (event.run !== run || event.type !== type) return;
      clearTimeout(timer); core.bus.off('update', receive); resolve(event);
    }
    core.bus.on('update', receive);
  });
}
function reopened(run) {
  const command = `import {status,issue} from './service/core.mjs'; console.log(JSON.stringify({status:status(${JSON.stringify(run)}),next:issue(${JSON.stringify(run)})}));`;
  const child = spawnSync(process.execPath, ['--input-type=module', '-e', command], { env: process.env, encoding: 'utf8' });
  assert.equal(child.status, 0, child.stderr);
  return JSON.parse(child.stdout);
}

test('slow upload returns a durable run before starting download and continues on the same run', async () => {
  const waiting = deferred();
  let calls = 0;
  const result = await startUploadedRun({ file: { file_id: 'source_attached', download_url: 'https://files.example.test/script.pdf' } }, {
    getDocument: () => { calls++; return waiting.promise; },
  });
  assert.match(result.run, /^run_[1-9][0-9]*_[0-9]{4,}$/);
  assert.equal(result.source_status, 'preparing');
  assert.equal(calls, 0, 'the tool response precedes source work');
  assert.equal(stored(result.run).source_status, 'preparing');
  assert.equal(core.status(result.run).satisfaction, 'UNSATISFIED');
  await nextTurn();
  assert.equal(calls, 1);
  assert.equal(core.issue(result.run).source_status, 'preparing');
  assert.equal(core.submit(result.run, { nodes: [], edges: [] }).source_status, 'preparing');
  assert.equal(stored(result.run).cursor, 0);
  const ready = changed(result.run, 'source-ready');
  waiting.resolve({ text: 'Evan enters the bar.', file_name: 'scene.pdf' });
  await ready;
  const first = core.issue(result.run);
  assert.equal(first.run, result.run);
  assert.equal(first.job, 'A_point');
  assert.match(first.source, /Evan enters the bar/);
  assert.equal(core.status(result.run).source_status, 'ready');
  assert.equal(core.status(result.run).name, 'scene');
  assert.equal(readFileSync(stored(result.run).source, 'utf8'), 'Evan enters the bar.');
  const reload = reopened(result.run);
  assert.equal(reload.status.source_status, 'ready');
  assert.equal(reload.next.job, 'A_point');
});

test('slow local conversion also returns before parsing and preserves pause and notes', async () => {
  const waiting = deferred();
  let conversions = 0;
  const result = await startSourceRun({ source_path: 'scene.docx', name: 'conversion_trial' }, {
    textOnly: false,
    readFile: () => Buffer.from('document_bytes'),
    extract: () => { conversions++; return waiting.promise; },
  });
  assert.equal(result.source_status, 'preparing');
  assert.equal(conversions, 0);
  core.control(result.run, 'pause');
  core.control(result.run, 'note', 'Keep the source words.');
  const ready = changed(result.run, 'source-ready');
  await nextTurn();
  assert.equal(conversions, 1);
  waiting.resolve({ text: 'Julie waits by the door.', file_name: 'scene.docx' });
  await ready;
  assert.equal(core.issue(result.run).paused, true);
  assert.equal(core.status(result.run).notes[0].text, 'Keep the source words.');
  core.control(result.run, 'resume');
  assert.equal(core.issue(result.run).job, 'A_point');
});

test('source errors remain pollable after restart and cannot be bypassed by submit', async () => {
  const result = await startUploadedRun({ file: {} }, { getDocument: async () => { throw new Error('DOCX_PARSE_FAILED'); } });
  const failed = await changed(result.run, 'source-failed');
  assert.equal(failed.source_status, 'failed');
  assert.equal(failed.source_error.code, 'DOCX_PARSE_FAILED');
  assert.equal(failed.satisfaction, 'UNSATISFIED');
  assert.equal(failed.done, false);
  const before = stored(result.run);
  assert.equal(core.submit(result.run, { nodes: [{ id: 'location_test' }], edges: [] }).source_status, 'failed');
  assert.deepEqual(stored(result.run), before);
  const reload = reopened(result.run);
  assert.equal(reload.status.source_status, 'failed');
  assert.equal(reload.next.source_error.code, 'DOCX_PARSE_FAILED');
  assert.equal(reload.next.done, false);
});

test('unclassified preparation errors do not disclose raw paths, URLs or source text', async () => {
  const secret = 'https://files.example.test/private?signature=do_not_store';
  const result = core.startRun({}, { loadSource: async () => { throw new Error(secret); } });
  await changed(result.run, 'source-failed');
  assert.equal(core.issue(result.run).source_error.code, 'SOURCE_PREPARATION_FAILED');
  assert.equal(JSON.stringify(stored(result.run)).includes(secret), false);
  assert.equal(readFileSync(join(data, 'runs', result.run, 'calls.jsonl'), 'utf8').includes(secret), false);
});

test('inline text keeps the 25-word source segmentation and only the host advances forms', async () => {
  const source = Array.from({ length: 51 }, (_, index) => `word${index}`).join(' ');
  const result = core.startRun({ text: source, name: 'inline_trial' });
  assert.equal(result.source_status, 'preparing');
  await changed(result.run, 'source-ready');
  const state = stored(result.run);
  assert.deepEqual(state.tps.map(point => point.text.split(' ').length), [25, 25, 1]);
  assert.deepEqual(state.tps.map(point => point.id), ['time_point_0001', 'time_point_0002', 'time_point_0003']);
  assert.equal(readFileSync(state.source, 'utf8'), source);
  assert.equal(core.status(result.run).job, 0);
  await nextTurn();
  assert.equal(core.status(result.run).job, 0, 'server does not infer or submit graph answers');
  const first = core.issue(result.run), point = first.time_points.split('..')[0];
  const next = core.submit(result.run, { nodes: [{ id: 'location_test_room', type: 'location', label: 'Test room', at: [point] }], edges: [] });
  assert.equal(next.job_index, 2);
});

test('concurrent starts reserve different records and empty source fails durably', async context => {
  context.mock.method(Date, 'now', () => 1700000000000);
  const first = core.startRun({ text: 'first source' });
  const second = core.startRun({ text: 'second source' });
  const empty = core.startRun({ text: '   ' });
  context.mock.restoreAll();
  assert.notEqual(first.run, second.run);
  await Promise.all([changed(first.run, 'source-ready'), changed(second.run, 'source-ready'), changed(empty.run, 'source-failed')]);
  assert.equal(core.issue(empty.run).source_error.code, 'EMPTY_SOURCE');
  assert.equal(core.status(empty.run).done, false);
  assert.equal(core.listRuns().filter(run => [first.run, second.run, empty.run].includes(run.run)).length, 3);
});


test('public run lookups reject noncanonical identifiers before reading or writing storage', () => {
  const outside = join(data, 'outside_run');
  mkdirSync(outside);
  const sentinel = JSON.stringify({ run: 'outside_run', cursor: 0, source_status: 'preparing', tps: [] });
  writeFileSync(join(outside, 'state.json'), sentinel);
  const invalid = [undefined, null, 12, { toString: () => '../outside_run' }, '../outside_run', '..\\outside_run',
    'loop_1700000000000', 'run_1700000000000_1', 'run_1700000000000_0000', 'run_1700000000000_00001',
    'run_01700000000000_0001', 'run_1700000000000_0001/../../outside_run', 'run_1700000000000_0001\\..\\..\\outside_run'];
  const readersAndWriters = [core.dirOf, core.status, core.issue, core.graphOf,
    run => core.submit(run, { nodes: [], edges: [] }), run => core.control(run, 'pause')];
  for (const run of invalid) for (const operation of readersAndWriters) {
    assert.throws(() => operation(run), { message: 'INVALID_RUN_ID' });
  }
  assert.equal(readFileSync(join(outside, 'state.json'), 'utf8'), sentinel);
  assert.throws(() => core.status('run_1700000000000_9999'), { message: 'no such run: run_1700000000000_9999' });
});

test('public run listing excludes legacy and malformed directory names', () => {
  for (const run of ['loop_1700000000000', 'run_1700000000000_1']) {
    const dir = join(data, 'runs', run);
    mkdirSync(dir);
    writeFileSync(join(dir, 'state.json'), JSON.stringify({ run, source_status: 'preparing', tps: [], cursor: 0 }));
  }
  assert.equal(core.listRuns().some(run => run.run === 'loop_1700000000000' || run.run === 'run_1700000000000_1'), false);
});
