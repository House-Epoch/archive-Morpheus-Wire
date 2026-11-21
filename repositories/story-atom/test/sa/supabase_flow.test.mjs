import test from 'node:test';
import assert from 'node:assert/strict';
import { createSupabaseStore } from '../../service/sa/store/supabase.mjs';
import { createUser, createProject, markLivingStageComplete } from '../../service/sa/projects.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { startIngest, settled, readRun } from '../../service/sa/runs.mjs';
import { openFlags, noticeCounts } from '../../service/sa/flags.mjs';
import { createFakePostgrest } from '../helpers/fake_postgrest.mjs';

test('the whole SA-1 flow runs on the Supabase store: ingest -> forms -> pending -> conflict -> stale -> flags', async () => {
  const fake = createFakePostgrest();
  const store = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl: fake.fetchImpl });
  const user = await createUser(store, { name: 'Nik', email: 'nik@example.com' });
  const { id: project_id } = await createProject(store, { owner_id: user.id, name: 'Julie' });
  assert.match(project_id, /^project_[a-f0-9]{32}$/);
  assert.equal((await store.get('sa_projects', { id: project_id })).legacy_id, 'project_julie');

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
  assert.deepEqual(lose.rejected, []);   // stale expected_version: re-read and applied to the current version
  assert.equal(lose.written[0].version, 3);

  await markLivingStageComplete(store, project_id);
  const late = await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: at }] });
  assert.deepEqual(late.rejected, []);   // no parent: the node stays as it is

  const kinds = (await openFlags(store, project_id)).map(f => f.kind);
  assert.ok(!kinds.includes('write_conflict') && !kinds.includes('missing_born_from'));
  // WP4: nodes whose born_from is still empty are counted on demand (readiness), never stored as flags
  assert.equal((await noticeCounts(store, project_id)).pending_born_from.nodes, 2);
  assert.deepEqual(fake.db.get('sa_node_versions').filter(v => v.node_id === 'character_evan_mercer').map(v => v.version), [1, 2, 3]);
  assert.ok(fake.calls.every(c => c.headers.apikey === 'sb_secret_test'));
});

test('the served loop and the Morpheus handoffs run the same over the Supabase adapter', async () => {
  const { createFakePostgrest } = await import('../helpers/fake_postgrest.mjs');
  const { createSupabaseStore } = await import('../../service/sa/store/supabase.mjs');
  const { startStoryAtom } = await import('../helpers/sa_server.mjs');
  const { settled } = await import('../../service/sa/runs.mjs');
  const fake = createFakePostgrest();
  const sa = await startStoryAtom({ store: createSupabaseStore({ url: 'https://db.example', key: 'sb_secret_test', fetchImpl: fake.fetchImpl }) });
  try {
    const nik = await sa.signIn('Nik');
    const start = await sa.call(nik.token, 'story_atom_start', { text: Array.from({ length: 30 }, (_, i) => `w${i}`).join(' '), name: 'Julie' });
    await settled(start.run);
    const project_id = start.project_id;
    let job = await sa.call(nik.token, 'story_atom_next', { project_id });
    const stages = [];
    for (let step=0; step<20 && !job.done; step++) {
      stages.push(job.stage);
      const forms = job.stage === 'extract' && job.job === 'extract_time_point_0001'
        ? { characters: [{ name: 'Julie', time_points: ['time_point_0001'] }], time_point: [{ time_point: 'time_point_0001', cast: ['character_julie'] }] } : {};
      job = (await sa.call(nik.token, 'story_atom_submit', { project_id, job: job.job, forms })).next;
    }
    assert.deepEqual(stages, ['extract', 'cleanup', 'l5_pass', 'living_stage']);
    assert.equal(job.done,true);
    assert.equal(job.stage,'satisfied');
    assert.ok(job.validation.rejects+(job.validation.readiness?.born_from_pending??0)>0);
    const ws = await sa.call(nik.token, 'story_atom_workspace', { project_id, action: 'create', name: 'Trailer', output: 'trailer' });
    const user = nik.user;
    const req = await sa.internal('/internal/required_media', { project_id, workspace_id: ws.id }, { user });
    assert.ok(req.body.items.some(i => i.node === 'character_julie' && i.slot === 'cast_turnaround'));
    const linked = await sa.internal('/internal/link_media', { project_id, link_id: 'link_' + 'a'.repeat(32), node: 'character_julie', media_id: 'media_' + 'a'.repeat(32), role: 'reference', workspace_id: ws.id, time_point: 'time_point_0001', rebase: false }, { user });
    assert.equal(linked.body.ok, true);
    assert.deepEqual((await sa.internal('/internal/stale_set', { project_id, workspace_id: ws.id }, { user })).body, { items: [] });
    assert.equal((await sa.internal('/internal/raise_flag', { project_id, source: 'system', kind: 'provider_failure', node: 'character_julie', message: 'x' }, { user })).body.ok, true);
    assert.equal((await sa.internal('/internal/verify_token', { token: nik.token })).body.user_id, 'user_nik');
    // every call went through PostgREST with the key; the tokens table never holds a secret
    assert.ok(fake.calls.length > 50 && fake.calls.every(c => c.headers.apikey === 'sb_secret_test'));
    assert.ok(!JSON.stringify(fake.db.get('sa_tokens')).includes(nik.token));
  } finally { await sa.close(); }
});
