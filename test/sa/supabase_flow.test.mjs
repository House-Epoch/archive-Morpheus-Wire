import test from 'node:test';
import assert from 'node:assert/strict';
import { createSupabaseStore } from '../../service/sa/store/supabase.mjs';
import { createUser, createProject, markLivingStageComplete } from '../../service/sa/projects.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { startIngest, settled, readRun } from '../../service/sa/runs.mjs';
import { openFlags } from '../../service/sa/flags.mjs';
import { createFakePostgrest } from '../helpers/fake_postgrest.mjs';

test('the whole SA-1 flow runs on the Supabase store: ingest -> forms -> pending -> conflict -> stale -> flags', async () => {
  const fake = createFakePostgrest();
  const store = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl: fake.fetchImpl });
  const user = await createUser(store, { name: 'Nik', email: 'nik@example.com' });
  const { id: project_id } = await createProject(store, { owner_id: user.id, name: 'Julie' });
  assert.equal(project_id, 'project_julie');

  const run = await startIngest(store, { project_id, text: Array.from({ length: 50 }, (_, i) => `w${i}`).join(' ') });
  await settled(run.run);
  assert.equal((await readRun(store, run.run)).result.time_points, 2);

  const at = ['time_point_0001'];
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan Mercer', description: 'bartender', confidence: 1, appearance: 'black hair', marks: [], time_points: at }] });
  const goal = await submitForm(store, { project_id, kind: 'goals', entries: [{ name: 'Escape', born_from: ['character_evan_mercer'], time_points: at }] });
  assert.equal(goal.written[0].node, 'goal_escape');
  const tone = await submitForm(store, { project_id, kind: 'tone', entries: [{ name: 'Bleak', born_from: ['genre_noir'], time_points: at }] });
  assert.deepEqual(tone.written[0].pending_born_from, ['genre_noir']);
  await submitForm(store, { project_id, kind: 'genre', entries: [{ name: 'Noir' }] });
  assert.equal(fake.db.get('sa_edges').find(e => e.child_id === 'tone_bleak').status, 'resolved');

  const win = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan_mercer', expected_version: 1, appearance: 'red hair' }] });
  assert.deepEqual(win.written[0].stale, ['goal_escape']);
  const lose = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan_mercer', expected_version: 1, appearance: 'blond' }] });
  assert.equal(lose.rejected[0].problems[0].kind, 'write_conflict');

  await markLivingStageComplete(store, project_id);
  const late = await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: at }] });
  assert.equal(late.rejected[0].problems[0].kind, 'missing_born_from');

  const kinds = (await openFlags(store, project_id)).map(f => f.kind);
  assert.ok(kinds.includes('write_conflict') && kinds.includes('missing_born_from'));
  assert.deepEqual(fake.db.get('sa_node_versions').filter(v => v.node_id === 'character_evan_mercer').map(v => v.version), [1, 2]);
  assert.ok(fake.calls.every(c => c.headers.apikey === 'sb_secret_test'));
});
