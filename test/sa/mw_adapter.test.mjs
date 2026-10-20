// Cross-repo integration (astra audit item 8): Morpheus Wire's REAL Story Atom adapter (mw1 src/core/story-atom.js,
// imported read-only, never edited) against this REAL Story Atom server. Skipped when the Morpheus checkout is absent
// (set MW1_DIR to point at it; default ../mw1 next to this repo).
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { startStoryAtom, SERVICE_TOKEN } from '../helpers/sa_server.mjs';
import { createProject } from '../../service/sa/projects.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { openFlags } from '../../service/sa/flags.mjs';
import { timePointId } from '../../service/sa/ids.mjs';

const root = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const adapterPath = resolve(process.env.MW1_DIR || resolve(root, '../mw1'), 'src/core/story-atom.js');
const skip = existsSync(adapterPath) ? false : 'Morpheus Wire checkout not found (set MW1_DIR)';

// the slice of Morpheus' repo the adapter touches: an outbox that holds nothing (Story Atom is up) and media sync
const fakeRepo = () => {
  const held = [];
  return { held, outbox: async (op, arg) => (op === 'pending' ? { items: [] } : (op === 'hold' && held.push(arg), {})), media: async () => ({}) };
};

async function setup() {
  const { storyAtom } = await import(pathToFileURL(adapterPath).href);
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik');
  const p = await createProject(sa.store, { owner_id: nik.user, name: 'Julie' });
  for (let i = 1; i <= 2; i++) await sa.store.insert('sa_time_points', { project_id: p.id, id: timePointId(i), order: i, text: `moment ${i}`, source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await submitForm(sa.store, { project_id: p.id, kind: 'characters', entries: [{ name: 'Julie', time_points: [timePointId(1)] }] });
  await createWorkspace(sa.store, { project_id: p.id, name: 'Trailer', output: 'trailer' });
  const repo = fakeRepo();
  const mw = storyAtom({ url: sa.url, serviceToken: SERVICE_TOKEN, repo });
  return { sa, nik, project_id: p.id, mw, repo };
}

test('Morpheus\' real adapter: probe, required_media, stale_set, link_media, raise_flag, frame_flag against the real server', { skip }, async () => {
  const { sa, nik, project_id, mw, repo } = await setup();
  try {
    assert.equal(await mw.probe(), true);
    assert.equal(mw.status().state, 'connected');
    const required = await mw.requiredMedia(nik.user, project_id, 'workspace_trailer');
    assert.ok(required.some(r => r.node === 'character_julie' && r.slot === 'cast_turnaround'));
    assert.deepEqual(await mw.staleSet(nik.user, project_id, 'workspace_trailer'), []);
    const linked = await mw.linkMedia(nik.user, { project_id, link_id: 'link_' + '1'.repeat(32), node: 'character_julie', media_id: 'media_' + '1'.repeat(32),
      role: 'reference', workspace_id: 'workspace_trailer', time_point: timePointId(1), rebase: false });
    assert.deepEqual(linked, { delivered: true, held: false });
    assert.ok(!(await mw.requiredMedia(nik.user, project_id, 'workspace_trailer')).some(r => r.slot === 'cast_turnaround'));
    assert.deepEqual(await mw.raiseFlag(nik.user, { project_id, kind: 'provider_failure', node: 'character_julie', message: 'Failed twice.' }), { delivered: true, held: false });
    assert.deepEqual(await mw.frameFlag(nik.user, { project_id, workspace_id: 'workspace_trailer', time_point: timePointId(1), value: 'edit' }), { delivered: true, held: false });
    const kinds = (await openFlags(sa.store, project_id)).map(f => f.kind);
    assert.ok(kinds.includes('provider_failure') && kinds.includes('frame_review'));
    assert.equal(repo.held.length, 0);
    // a project that is not this user's is refused (404 → Morpheus reports it, nothing is held)
    const eve = await sa.signIn('Eve');
    await assert.rejects(mw.staleSet(eve.user, project_id, 'workspace_trailer'), e => e.status === 404);
  } finally { await sa.close(); }
});

test('Morpheus\' real adapter: verify_token accepts the shared token and API key as user_<name>', { skip }, async () => {
  const { sa, nik, mw } = await setup();
  try {
    const identity = await mw.verifyToken(nik.token);
    assert.deepEqual([identity.owner, identity.client_id], [nik.user, 'story_atom']);
    const key = (await sa.internal('/internal/api_keys', {}, { user: nik.user })).body.api_key;
    assert.equal((await mw.verifyToken(key)).owner, nik.user);
    await assert.rejects(mw.verifyToken('story_atom_token_forged_forged_forged'), e => e.status === 401);
  } finally { await sa.close(); }
});

// Shared press contract (SA-3): every forward now carries press_id (and REBASE its two snapshots). Morpheus' strict input
// schemas accept that only once Morpheus has built its half of the contract (verify_press); until then this is a todo.
const mwHasPress = !skip && existsSync(resolve(adapterPath, '../press.js')) && readFileSync(resolve(adapterPath, '../story-atom.js'), 'utf8').includes('/internal/verify_press');
test("what Story Atom hands to Morpheus on a press (rebase_choices, frame review) passes Morpheus' own input schemas", { skip, todo: !mwHasPress ? 'mw1 has not built its half of the press contract yet (no verify_press)' : await rebaseMismatch() }, async () => {
  const flags = await import(pathToFileURL(resolve(adapterPath, '../tools/flags.js')).href);
  const rebaseSchema = flags.rebasePress || flags.rebaseInput, { frameDecisions } = flags;
  const { morpheusClient } = await import('../../service/sa/morpheus.mjs');
  const sent = [];
  const client = morpheusClient({ url: 'http://mw.internal', serviceToken: SERVICE_TOKEN, fetchImpl: async (url, init) => {
    sent.push({ path: new URL(url).pathname, headers: init.headers, body: JSON.parse(init.body) });
    return new Response('{"ok":true}', { status: 200 });
  } });
  const press_id = 'press_' + 'd'.repeat(32);
  await client.rebaseChoices('user_nik', { project_id: 'project_julie', workspace_id: 'workspace_trailer', idempotency_key: 'rebase_' + 'e'.repeat(48),
    rebase: [{ node: 'character_julie', choice: 'edit_only' }], base_version_snapshot: { character_julie: 2 }, stale_set_snapshot: [{ node: 'character_julie', media_id: null }], press_id });
  await client.frameReview('user_nik', { project_id: 'project_julie', workspace_id: 'workspace_trailer', decisions: [{ time_point: 'time_point_0001', value: 'keep' }], press_id });
  assert.deepEqual(sent.map(x => [x.path, x.headers['x-user-id'], x.headers.authorization]), [
    ['/internal/rebase_choices', 'user_nik', 'Bearer ' + SERVICE_TOKEN], ['/internal/frame_flag', 'user_nik', 'Bearer ' + SERVICE_TOKEN]]);
  const rebase = rebaseSchema.safeParse(sent[0].body);
  assert.ok(rebase.success, 'contract mismatch on rebase_choices: ' + JSON.stringify(rebase.error?.issues?.map(i => i.path.join('.') || i.message)));
  const { press_id: _, ...frame } = sent[1].body;   // Morpheus takes press_id beside its frame decisions schema
  assert.doesNotThrow(() => frameDecisions.parse(frame));
});

// open contract question (BUILD_NOTES SA-3): the REBASE forward's field names must match on both sides
async function rebaseMismatch() {
  const flags = await import(pathToFileURL(resolve(adapterPath, '../tools/flags.js')).href);
  const r = (flags.rebasePress || flags.rebaseInput).safeParse({ project_id: 'project_julie', workspace_id: 'workspace_trailer', idempotency_key: 'rebase_' + 'e'.repeat(48),
    rebase: [{ node: 'character_julie', choice: 'edit_only' }], base_version_snapshot: { character_julie: 2 }, stale_set_snapshot: [], press_id: 'press_' + 'd'.repeat(32) });
  return r.success ? false : 'contract mismatch: Morpheus\' rebase input does not take base_version_snapshot / stale_set_snapshot yet';
}
