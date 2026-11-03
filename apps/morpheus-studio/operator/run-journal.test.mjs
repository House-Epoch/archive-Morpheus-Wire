import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createRunJournal, canResume } from './run-journal.mjs';

const ID = 'pg_0123abcd-0123-4567-89ab-0123456789ab';
const dirs = [];
async function freshDir() {
  const dir = await mkdtemp(path.join(tmpdir(), 'run-journal-'));
  dirs.push(dir);
  return path.join(dir, 'pregraph-runs');
}
const run = (over = {}) => ({ id: ID, user: 'u1', project: 'project_x', status: 'running', source: 'SECRET SCRIPT TEXT', stop: { abort() {} }, launch: () => {}, events: [], seen: {}, ...over });

test.after(() => Promise.all(dirs.map(d => rm(d, { recursive: true, force: true }))));

test('save then load round-trips the state, and the file never holds source, stop or launch', async () => {
  const dir = await freshDir();
  const journal = createRunJournal({ dir });
  await journal.save(run({ status: 'done' }));
  const [loaded] = createRunJournal({ dir }).load();
  assert.equal(loaded.id, ID);
  assert.equal(loaded.project, 'project_x');
  assert.equal(loaded.status, 'done');
  assert.equal('source' in loaded, false);
  assert.equal('stop' in loaded, false);
  assert.equal('launch' in loaded, false);
  const text = await readFile(path.join(dir, ID + '.json'), 'utf8');
  assert.doesNotMatch(text, /SECRET SCRIPT TEXT/);
  assert.doesNotMatch(text, /"launch"|"stop"|"source"/);
});

test('a run that was running when the op stopped loads as interrupted and resumable', async () => {
  const dir = await freshDir();
  await createRunJournal({ dir }).save(run({ status: 'running' }));
  const [loaded] = createRunJournal({ dir }).load();
  assert.equal(loaded.status, 'interrupted');
  assert.equal(loaded.resumable, true);
});

test('a finished run loads with its status unchanged', async () => {
  const dir = await freshDir();
  await createRunJournal({ dir }).save(run({ status: 'blocked' }));
  const [loaded] = createRunJournal({ dir }).load();
  assert.equal(loaded.status, 'blocked');
  assert.equal(loaded.resumable, undefined);
});

test('load on a missing directory returns no runs', () => {
  assert.deepEqual(createRunJournal({ dir: path.join(tmpdir(), 'no-such-run-journal-dir-' + ID) }).load(), []);
});

test('a checkpoint set survives a new journal instance on the same dir', async () => {
  const dir = await freshDir();
  const first = createRunJournal({ dir });
  const state = run({ status: 'running' });
  await first.save(state);
  await first.checkpointFor(state).set('binding.p1.r1.answers', [{ row: 1, text: 'Batman' }]);
  await first.checkpointFor(state).set('binding.p1.r1.w.characters', true);

  const second = createRunJournal({ dir });
  const [loaded] = second.load();
  const cp = second.checkpointFor(loaded);
  assert.deepEqual(cp.get('binding.p1.r1.answers'), [{ row: 1, text: 'Batman' }]);
  assert.equal(cp.get('binding.p1.r1.w.characters'), true);
  assert.equal(cp.get('binding.p1.r1.done'), undefined);
  assert.deepEqual(Object.keys(loaded.checkpoint).sort(), ['binding.p1.r1.answers', 'binding.p1.r1.w.characters']);
});

test('checkpoint get returns a copy, so a caller cannot change the stored value', async () => {
  const dir = await freshDir();
  const journal = createRunJournal({ dir });
  const state = run();
  await journal.save(state);
  const cp = journal.checkpointFor(state);
  await cp.set('binding.done', { ms_total: 5 });
  cp.get('binding.done').ms_total = 999;
  assert.deepEqual(cp.get('binding.done'), { ms_total: 5 });
});

test('checkpoint set keeps only plain JSON and refuses undefined', async () => {
  const dir = await freshDir();
  const journal = createRunJournal({ dir });
  const state = run();
  await journal.save(state);
  const cp = journal.checkpointFor(state);
  await cp.set('k', new Map([['a', 1]]));
  assert.deepEqual(cp.get('k'), {});
  await assert.rejects(cp.set('k2', undefined), /checkpoint_value_required/);
});

test('no partial or tmp file is left after a write; the file is complete JSON', async () => {
  const dir = await freshDir();
  const journal = createRunJournal({ dir });
  const state = run();
  await Promise.all([1, 2, 3, 4, 5].map(n => journal.checkpointFor(state).set('step.' + n, { n, pad: 'x'.repeat(5000) })));
  await journal.save(state);
  const names = await readdir(dir);
  assert.deepEqual(names, [ID + '.json']);
  const parsed = JSON.parse(await readFile(path.join(dir, names[0]), 'utf8'));
  assert.equal(Object.keys(parsed.checkpoint).length, 5);
});

test('a corrupt journal file is skipped, the good ones still load', async () => {
  const dir = await freshDir();
  const journal = createRunJournal({ dir });
  await journal.save(run());
  await mkdir(dir, { recursive: true });
  await writeFile(path.join(dir, 'pg_bad.json'), '{"id": ');
  assert.equal(createRunJournal({ dir }).load().length, 1);
});

test('canResume: owner only, one active run per person, only the resumable statuses', () => {
  const person = { id: 'u1' };
  const other = { id: 'u2' };
  assert.equal(canResume(run({ status: 'interrupted' }), person, false), null);
  for (const status of ['failed', 'stopped', 'blocked']) assert.equal(canResume(run({ status }), person, false), null, status);
  assert.equal(canResume(run({ status: 'interrupted' }), other, false), 'not_found');
  assert.equal(canResume(undefined, person, false), 'not_found');
  assert.equal(canResume(run({ status: 'interrupted' }), person, true), 'pregraph_already_running');
  for (const status of ['running', 'done', 'needs_repair', 'stage1_done', 'awaiting_approval', 'declined', 'expired'])
    assert.equal(canResume(run({ status }), person, false), 'not_resumable', status);
});

test('throttle: the first call runs at once, calls inside the window collapse into one trailing call', async () => {
  const { throttle } = await import('./run-journal.mjs');
  const calls = [];
  const save = throttle(() => calls.push(Date.now()), 60);
  save();
  save();
  save();
  assert.equal(calls.length, 1);
  await new Promise(r => setTimeout(r, 90));
  assert.equal(calls.length, 2);
});

test('build_graph with run_id offers that run for the press (resume: true, nothing launched); the id must match the pattern', async () => {
  const { TOOLS } = await import('./chat-tools/pre-graph.mjs');
  const build = TOOLS.find(t => t.name === 'build_graph');
  assert.match(build.params.properties.run_id.pattern, /^\^pg_\[0-9a-f-\]\{36\}\$$/);
  const calls = [];
  const ctx = { resumePregraph: async id => { calls.push(id); return { id, project: 'project_x', status: 'awaiting_approval' }; } };
  const out = await build.handler(ctx, { run_id: ID });
  assert.deepEqual(calls, [ID]);
  assert.deepEqual(Object.keys(out).sort(), ['project_id', 'resume', 'run_id', 'status', 'tell']);
  assert.equal(out.run_id, ID);
  assert.equal(out.project_id, 'project_x');
  assert.equal(out.status, 'awaiting_approval');
  assert.equal(out.resume, true);
});

test('triedBuild: true once this person ran a build on this project, false for anyone or anything else', async () => {
  const journal = createRunJournal({ dir: await freshDir() });
  assert.equal(await journal.triedBuild('u1', 'project_x'), false, 'nothing saved yet');
  await journal.save(run({ status: 'failed' }));
  assert.equal(await journal.triedBuild('u1', 'project_x'), true);
  assert.equal(await journal.triedBuild('u2', 'project_x'), false, 'another person');
  assert.equal(await journal.triedBuild('u1', 'project_y'), false, 'another project');
});
