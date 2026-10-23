import test from 'node:test';
import assert from 'node:assert/strict';
import { fixture, media, readyMedia, waves, execution, users, PROJECT } from './helpers.js';
import { parseArgs, resetAcceptance } from '../scripts/reset-acceptance.mjs';

const WS = 'workspace_trailer', OTHER = 'project_other';
// A Supabase-shaped double: the reset RPC runs as the service role in PGlite; storage removals are recorded.
const client = db => {
  const removed = [];
  return { removed,
    rpc: async (name, a) => { try { return { data: await db.transaction(async tx => { await tx.exec('set local role service_role');
      return (await tx.query('select public.' + name + '($1,$2,$3) r', [a.p_project, a.p_owner, a.p_dry_run])).rows[0].r; }), error: null }; } catch (error) { return { data: null, error }; } },
    storage: { from: () => ({ remove: async paths => { removed.push(...paths); return { data: paths, error: null }; } }) } };
};
async function seed(db, project_id, owner, tag) {
  const m = await readyMedia(db, { project_id, owner, key: 'reserve-' + tag });
  await media(db, 'node_link', { project_id, media_id: m.media_id, node: 'character_julie', role: 'reference', workspace_id: WS, idempotency_key: 'link-' + tag }, owner);
  await media(db, 'rebase_choices', { project_id, workspace_id: WS, rebase: [{ node: 'character_julie', choice: 'rebase' }], idempotency_key: 'rebase-' + tag }, owner);
  const item = { key: 'character_julie:cast_turnaround', node: 'character_julie', route: 'cast_turnaround', model: 'seedream_5_0_flash', credits: 1, max_jobs: 2, output_key: WS + ':character_julie_cast_turnaround',
    tool: 'generate_image', params: { model: 'seedream_5_0_flash', aspect_ratio: '16:9' } };
  const w = await waves(db, 'request', { project_id, workspace_id: WS, wave: 'references', items: [item], idempotency_key: 'wave-' + tag }, owner);
  await db.query("select public.mwcp_wave_approve($1,$2,$3,$4)", [owner, w.wave_id, w.manifest_hash, w.version]);
  await execution(db, 'prepare', { project_id, idempotency_key: 'job-' + tag, wave_id: w.wave_id, item_key: item.key,
    spec: { provider: 'higgsfield', route: 'cast_turnaround', tool: 'generate_image', arguments: { params: { model: 'seedream_5_0_flash', aspect_ratio: '16:9', prompt: 'x' } }, schema_hash: 'a'.repeat(64) } }, owner);
  await db.query("select public.mwcp_outbox_gateway('hold',$1::jsonb)", [JSON.stringify({ owner_user_id: owner, project_id, kind: 'raise_flag', payload: { project_id, kind: 'provider_failure', message: 'x' } })]);
  return m;
}
const count = async (db, table, project_id) => (await db.query('select count(*)::int n from public.' + table + ' where project_id=$1', [project_id])).rows[0].n;
const TABLES = ['mwcp_media', 'mwcp_node_media', 'mwcp_execution_jobs', 'mwcp_execution_events', 'mwcp_waves', 'mwcp_outbox', 'mwcp_rebase_choices'];

test('acceptance reset: a dry run counts; --yes deletes the test project\'s media, links, jobs, waves and held flags, and its files', async t => {
  const db = await fixture(); t.after(() => db.close());
  const mine = await seed(db, PROJECT, users[0], 'seed-mine-01');
  await seed(db, OTHER, users[0], 'seed-other-01');
  await seed(db, PROJECT, users[1], 'seed-second-01');
  const c = client(db);
  const dry = await resetAcceptance(c, { project_id: PROJECT, owner: users[0] });
  assert.deepEqual([dry.dry_run, dry.counts.media, dry.counts.links, dry.counts.jobs, dry.counts.waves, dry.counts.held_flags, dry.counts.rebase_choices], [true, 1, 1, 1, 1, 1, 1]);
  assert.equal(await count(db, 'mwcp_media', PROJECT), 2, 'a dry run deletes nothing');
  assert.deepEqual(c.removed, []);
  const done = await resetAcceptance(c, { project_id: PROJECT, owner: users[0], yes: true });
  assert.equal(done.storage_removed, 1);
  assert.deepEqual(c.removed, [mine.object_path]);
  for (const table of TABLES) {
    const left = (await db.query('select count(*)::int n from public.' + table + ' where project_id=$1 and owner_user_id=$2', [PROJECT, users[0]])).rows[0].n;
    assert.equal(left, 0, table);
  }
  // Another project and another person's rows with the same project id stay.
  for (const table of ['mwcp_media', 'mwcp_node_media', 'mwcp_execution_jobs', 'mwcp_waves', 'mwcp_outbox']) assert.equal(await count(db, table, OTHER), 1, table);
  assert.equal(await count(db, 'mwcp_media', PROJECT), 1, 'the other owner keeps theirs');
  // Without --owner the whole Story Atom project id is reset.
  const all = await resetAcceptance(c, { project_id: PROJECT, yes: true });
  assert.equal(all.counts.media, 1);
  for (const table of TABLES) assert.equal(await count(db, table, PROJECT), 0, table);
  // The reset is not reachable by the person's roles.
  await db.exec('set role authenticated');
  await assert.rejects(db.query("select public.mwcp_reset_project('project_other',null,true)"), /permission denied/);
  await db.exec('reset role');
});

test('acceptance reset arguments: a Story Atom project id, an optional user id, deletion only with --yes', () => {
  assert.deepEqual(parseArgs(['--project', 'project_julie']), { yes: false, project_id: 'project_julie', owner: null });
  assert.deepEqual(parseArgs(['--project', 'project_julie', '--owner', 'user_julie_writer', '--yes']), { yes: true, project_id: 'project_julie', owner: 'user_julie_writer' });
  assert.throws(() => parseArgs([]), /--project/);
  assert.throws(() => parseArgs(['--project', 'Project Julie']), /--project/);
  assert.throws(() => parseArgs(['--project', 'project_julie', '--owner', '11111111-1111-4111-8111-111111111111']), /--owner/);
  assert.throws(() => parseArgs(['--project', 'project_julie', '--force']), /unknown argument/);
});
