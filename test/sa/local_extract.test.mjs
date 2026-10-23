// STAGE 1 FAN-OUT: Story Atom's own extract jobs dispatched individually; writes applied into Story Atom in job order.
// Real store + real forms code; filled forms are what extract workers return.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createLocalStore } from '../../service/sa/store/local.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { currentJob, issueJob, jobBody } from '../../service/sa/pass.mjs';
import { extractJobsFor, applyInOrder, TRANSPORT_NOTE } from '../../service/sa/local-extract.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { tokenText } from '../helpers/token_text.mjs';

async function project(text, name = 'Fanout') {
  const store = await createLocalStore({ dir: fs.mkdtempSync(path.join(os.tmpdir(), 'sa-px-')) });
  await store.insert('sa_users', { id: 'user_local', email: null, display_name: 'local', auth_subject: null });
  const { project_id } = await callTool({ store, deps: {} }, 'user_local', 'story_atom_start', { text, name });
  for (let i = 0; i < 200 && (await currentJob(store, project_id)).stage !== 'extract'; i++) await new Promise(r => setTimeout(r, 50));
  return { store, project_id };
}
const strip = ({ time_point, transport, ...own }) => own;

test('extract jobs are Story Atom\'s own: current point equals issueJob/jobBody, later points equal jobBody at that point, cursor untouched', async () => {
  const { store, project_id } = await project(tokenText(100));
  const jobs = await extractJobsFor(store, project_id);
  assert.equal(jobs.length, 4);
  const cur = await currentJob(store, project_id);
  const own = await issueJob(store, project_id);
  assert.equal(jobs[0].job, cur.job);
  for (const k of ['instructions', 'source', 'forms', 'stage', 'job', 'time_points', 'project_id']) assert.deepEqual(jobs[0][k], own[k], k);
  assert.deepEqual(strip(jobs[0]), await jobBody(store, project_id, cur));
  assert.equal(jobs[0].transport, TRANSPORT_NOTE);
  assert.equal(jobs[0].time_point, 'time_point_0001');
  const tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  for (const i of [1, 3]) {
    const j = { done: false, stage: 'extract', job: `extract_${tps[i].id}`, time_points: [tps[i].id], window: [tps[i]], last: tps.at(-1).order };
    assert.deepEqual(strip(jobs[i]), await jobBody(store, project_id, j));
    assert.equal(jobs[i].time_point, tps[i].id);
    assert.equal(jobs[i].transport, TRANSPORT_NOTE);
  }
  assert.equal(jobs[2].instructions, jobs[0].instructions, 'instructions are Story Atom\'s, not rewritten per call');
  assert.equal((await currentJob(store, project_id)).job, 'extract_time_point_0001');
  const some = await extractJobsFor(store, project_id, ['time_point_0003']);
  assert.deepEqual(some.map(j => j.time_point), ['time_point_0003']);
  await store.close();
});

test('applyInOrder: strictly in order, waits for missing, same-name entity becomes an update with merged time points, null submits empty', async () => {
  const { store, project_id } = await project(tokenText(100));
  const tp = n => `time_point_000${n}`;
  const early = await applyInOrder(store, project_id, new Map([[tp(2), { characters: [{ name: 'Evan', time_points: [tp(2)] }] }]]));
  assert.equal(early.applied.length, 0);
  assert.equal(early.waiting_for, tp(1));
  const filled = new Map([
    [tp(3), { characters: [{ name: 'EVAN!', time_points: [tp(3)] }] }],
    [tp(2), { locations: [{ name: 'Bar', time_points: [tp(2)] }] }],
    [tp(1), { characters: [{ name: 'Evan', time_points: [tp(1)] }] }],
    [tp(4), null],
  ]);
  const r = await applyInOrder(store, project_id, filled);
  assert.deepEqual(r.applied.map(a => a.time_point), [tp(1), tp(2), tp(3), tp(4)]);
  assert.equal(r.applied[3].empty, true);
  assert.equal(r.applied.reduce((n, a) => n + a.rejected, 0), 0);
  assert.equal(r.done, true);
  assert.equal(r.stage, 'cleanup');
  const g = await loadGraph(store, project_id);
  const cast = [...g.nodes.values()].filter(n => n.kind === 'characters');
  assert.equal(cast.length, 1);
  assert.deepEqual([...cast[0].time_points].sort(), [tp(1), tp(3)]);
  await store.close();
});

test('Julie fixture: fan out every job, fill with code-built forms, apply, reach cleanup', async () => {
  const text = fs.readFileSync(new URL('../fixtures/Julie_opening_1500w.txt', import.meta.url), 'utf8');
  const { store, project_id } = await project(text, 'Julie');
  const jobs = await extractJobsFor(store, project_id);
  assert.ok(jobs.length > 50);
  assert.ok(jobs.every(j => j.transport === TRANSPORT_NOTE && j.stage === 'extract' && j.source.startsWith(`[${j.time_point}]`)));
  const filled = new Map(jobs.map((j, i) => [j.time_point, { characters: [{ name: i % 2 ? 'Julie' : 'Evan', time_points: [j.time_point] }] }]));
  const r = await applyInOrder(store, project_id, filled);
  assert.equal(r.applied.length, jobs.length);
  assert.equal(r.applied.reduce((n, a) => n + a.rejected, 0), 0);
  assert.equal(r.stage, 'cleanup');
  assert.equal((await currentJob(store, project_id)).stage, 'cleanup');
  const names = [...(await loadGraph(store, project_id)).nodes.values()].filter(n => n.kind === 'characters').map(n => n.name).sort();
  assert.deepEqual(names, ['Evan', 'Julie']);
  await store.close();
});
