// PARALLEL STAGE 1 writer: strict time-point order, mechanical name matching, time point refs resolved to real ids.
// Real store + real forms code; the filled forms are what extract workers return (names, never ids).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createLocalStore } from '../../service/sa/store/local.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { currentJob } from '../../service/sa/pass.mjs';
import { extractJobsFor, applyInOrder } from '../../service/sa/local-extract.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { tokenText } from '../helpers/token_text.mjs';

const words = n => tokenText(n);
async function project() {
  const store = await createLocalStore({ dir: fs.mkdtempSync(path.join(os.tmpdir(), 'sa-px-')) });
  await store.insert('sa_users', { id: 'user_local', email: null, display_name: 'local', auth_subject: null });
  const { project_id } = await callTool({ store, deps: {} }, 'user_local', 'story_atom_start', { text: words(100), name: 'Parallel' });
  for (let i = 0; i < 100 && (await currentJob(store, project_id)).stage !== 'extract'; i++) await new Promise(r => setTimeout(r, 50));
  return { store, project_id };
}

test('extract jobs: one per time point, cursor untouched, each form offers only its own time point', async () => {
  const { store, project_id } = await project();
  const jobs = await extractJobsFor(store, project_id);
  assert.equal(jobs.length, 4);
  assert.equal((await currentJob(store, project_id)).job, 'extract_time_point_0001');
  assert.deepEqual(jobs[2].forms.time_point.time_points, ['time_point_0003']);
  assert.ok(!/story_atom_submit|story_atom_next/.test(jobs[0].instructions.split('YOU ARE A SINGLE-SHOT')[1]), 'worker instructions carry no tool loop');
  await store.close();
});

test('writer applies strictly in order, matches names, resolves time point refs, drops pronoun characters', async () => {
  const { store, project_id } = await project();
  const filled = new Map([
    ['time_point_0003', { characters: [{ name: 'EVAN (V.O.)', time_points: ['time_point_0003'] }, { name: 'She', time_points: ['time_point_0003'] }],
      time_point: [{ time_point: 'time_point_0003', cast: ['EVAN'], location: 'Last Light Bar' }] }],
    ['time_point_0002', { characters: [{ name: 'EVAN', time_points: ['time_point_0002'] }] }],
    ['time_point_0001', { characters: [{ name: 'EVAN MERCER', time_points: ['time_point_0001'] }], locations: [{ name: 'Last Light Bar', time_points: ['time_point_0001'] }],
      time_point: [{ time_point: 'time_point_0001', cast: ['EVAN MERCER'], location: 'Last Light Bar' }] }],
  ]);
  const early = await applyInOrder(store, project_id, new Map([['time_point_0002', filled.get('time_point_0002')]]));
  assert.equal(early.applied.length, 0, 'nothing is written before time point 1 arrives');
  assert.equal(early.waiting_for, 'time_point_0001');
  const r = await applyInOrder(store, project_id, filled);
  assert.deepEqual(r.applied.map(a => a.time_point), ['time_point_0001', 'time_point_0002', 'time_point_0003']);
  assert.equal(r.applied.reduce((n, a) => n + a.rejected, 0), 0);
  const g = await loadGraph(store, project_id);
  const cast = [...g.nodes.values()].filter(n => n.kind === 'characters');
  assert.deepEqual(cast.map(n => n.name), ['EVAN MERCER'], 'EVAN and EVAN (V.O.) are the same person; "She" is not a name');
  assert.deepEqual(cast[0].time_points.sort(), ['time_point_0001', 'time_point_0002', 'time_point_0003']);
  const tp3 = await store.get('sa_time_points', { project_id, id: 'time_point_0003' });
  assert.deepEqual(tp3.cast, [cast[0].id]);
  assert.match(tp3.location, /^location_/);
  assert.equal((await currentJob(store, project_id)).job, 'extract_time_point_0004');
  await store.close();
});

test('parents named by workers become real born_from links (same moment and earlier moments)', async () => {
  const { store, project_id } = await project();
  const filled = new Map([
    ['time_point_0001', { characters: [{ name: 'EVAN MERCER', time_points: ['time_point_0001'] }], locations: [{ name: 'Last Light Bar', time_points: ['time_point_0001'] }],
      dialogue: [{ name: 'We close at two.', time_points: ['time_point_0001'], born_from: ['EVAN MERCER'] }],
      action: [{ name: 'Evan wipes the counter', time_points: ['time_point_0001'], born_from: ['EVAN', 'Last Light Bar'] }] }],
    ['time_point_0002', { action: [{ name: 'Evan pours a whiskey', time_points: ['time_point_0002'], born_from: ['EVAN (V.O.)', 'LAST LIGHT BAR', 'Nobody Known'] }] }],
  ]);
  const r = await applyInOrder(store, project_id, filled);
  assert.equal(r.applied.length, 2);
  assert.equal(r.applied.reduce((n, a) => n + a.rejected, 0), 0);
  const g = await loadGraph(store, project_id);
  const id = (kind, name) => [...g.nodes.values()].find(n => n.kind === kind && n.name === name)?.id;
  const evan = id('characters', 'EVAN MERCER'), bar = id('locations', 'Last Light Bar');
  assert.deepEqual(g.parents.get(id('dialogue', 'We close at two.')), [evan], 'the line is born from its speaker');
  assert.deepEqual([...g.parents.get(id('action', 'Evan wipes the counter'))].sort(), [evan, bar].sort());
  assert.deepEqual([...g.parents.get(id('action', 'Evan pours a whiskey'))].sort(), [evan, bar].sort(), 'later moments link to earlier nodes; unknown names are left out');
  await store.close();
});
