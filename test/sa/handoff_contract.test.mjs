// SA-2 item 3: contract tests for every handoff Morpheus Wire makes (mw1 src/core/story-atom.js), with the same
// routes, methods, payload shapes and headers (Authorization: Bearer SERVICE_TOKEN + X-User-Id).
import test from 'node:test';
import assert from 'node:assert/strict';
import { startStoryAtom, fakeMorpheus, SERVICE_TOKEN } from '../helpers/sa_server.mjs';
import { createProject } from '../../service/sa/projects.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { openFlags } from '../../service/sa/flags.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { morpheusClient } from '../../service/sa/morpheus.mjs';

const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');

async function fixture() {
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik');
  const { store } = sa;
  const p = await createProject(store, { owner_id: nik.user, name: 'Julie' });
  for (let i = 1; i <= 6; i++) await store.insert('sa_time_points', { project_id: p.id, id: timePointId(i), order: i, text: `moment ${i}`, source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await submitForm(store, { project_id: p.id, kind: 'characters', entries: [{ name: 'Julie', time_points: [timePointId(1), timePointId(2)] }] });
  await submitForm(store, { project_id: p.id, kind: 'goals', entries: [{ name: 'Escape', born_from: ['character_julie'], time_points: [timePointId(2)] }] });
  await submitForm(store, { project_id: p.id, kind: 'locations', entries: [{ name: 'Bar', time_points: [timePointId(1)] }] });
  await submitTimePointForm(store, { project_id: p.id, entries: [{ time_point: timePointId(1), location: 'location_bar', cast: ['character_julie'] }] });
  await createWorkspace(store, { project_id: p.id, name: 'Trailer', output: 'trailer', time_points: [timePointId(1), timePointId(2)] });
  return { sa, nik, project_id: p.id };
}

test('every internal call needs the SERVICE_TOKEN; none of it exists without one configured', async () => {
  const { sa, nik, project_id } = await fixture();
  try {
    assert.equal((await sa.internal('/internal/health', null, { method: 'GET' })).status, 200);
    assert.deepEqual((await sa.internal('/internal/health', null, { method: 'GET', token: 'wrong' })).body, { error: 'unauthorized' });
    assert.equal((await sa.internal('/internal/stale_set', { project_id, workspace_id: 'workspace_trailer' }, { user: nik.user, token: null })).status, 401);
  } finally { await sa.close(); }
  const bare = await startStoryAtom({ env: { SERVICE_TOKEN: '' } });
  try { assert.deepEqual((await bare.internal('/internal/health', null, { method: 'GET' })).body, { error: 'not_found' }); } finally { await bare.close(); }
});

test('verify_token {token} → {active, user_id, scopes} for the shared token and the API key; user ids are user_<name>', async () => {
  const { sa, nik } = await fixture();
  try {
    const ok = await sa.internal('/internal/verify_token', { token: nik.token });
    assert.equal(ok.status, 200);
    assert.deepEqual([ok.body.active, ok.body.user_id], [true, 'user_nik']);
    assert.deepEqual(ok.body.scopes, ['projects:read', 'projects:write', 'media:read', 'media:write']);
    assert.deepEqual((await sa.internal('/internal/verify_token', { token: 'story_atom_token_nope_nope_nope' })).body, { active: false });
    const key = await sa.internal('/internal/api_keys', { name: 'Claude' }, { user: nik.user });
    assert.match(key.body.api_key, /^story_atom_key_/);
    assert.equal((await sa.internal('/internal/verify_token', { token: key.body.api_key })).body.user_id, 'user_nik');
  } finally { await sa.close(); }
});

test('web-home issues the shared token through Story Atom: user setup, issue, refresh, revoke', async () => {
  const { sa } = await fixture();
  try {
    const u = await sa.internal('/internal/users', { name: 'Ana Ruiz', email: 'ana@example.com', auth_subject: 'web_home:ana' });
    assert.equal(u.body.user_id, 'user_ana_ruiz');
    const t = await sa.internal('/internal/issue_token', { user_id: 'user_ana_ruiz', client_id: 'chatgpt' });
    assert.deepEqual([t.status, t.body.token_type, t.body.expires_in], [200, 'Bearer', 3600]);
    const r = await sa.internal('/internal/refresh_token', { refresh_token: t.body.refresh_token });
    assert.equal(r.status, 200);
    assert.equal((await sa.internal('/internal/refresh_token', { refresh_token: t.body.refresh_token })).body.error, 'invalid_grant');
    assert.deepEqual((await sa.internal('/internal/revoke_token', { token: r.body.access_token })).body, { revoked: true });
    assert.deepEqual((await sa.internal('/internal/verify_token', { token: r.body.access_token })).body, { active: false });
    assert.equal((await sa.internal('/internal/issue_token', { user_id: 'user_ghost' })).status, 404);
  } finally { await sa.close(); }
});

test('required_media {project_id, workspace_id} → {items:[{node, slot, kind}]}, scoped to the workspace', async () => {
  const { sa, nik, project_id } = await fixture();
  try {
    const r = await sa.internal('/internal/required_media', { project_id, workspace_id: 'workspace_trailer' }, { user: nik.user });
    assert.equal(r.status, 200);
    assert.ok(r.body.items.every(i => typeof i.node === 'string' && typeof i.slot === 'string' && 'kind' in i));
    assert.deepEqual(r.body.items.map(i => i.slot), ['cast_turnaround', 'location_draft', 'location_icon', 'location_final', 'storyboard', 'clip']);
    assert.equal((await sa.internal('/internal/required_media', { project_id, workspace_id: 'workspace_nope' }, { user: nik.user })).body.error, 'no_such_workspace');
  } finally { await sa.close(); }
});

test('link_media with workspace_id, time_point and rebase; snap-back; stale_set → [{node, media_id, reason}]', async () => {
  const { sa, nik, project_id } = await fixture();
  const user = nik.user;
  try {
    // exactly the contract() shape Morpheus sends (src/core/execution/links.js)
    const payload = (n, extra) => ({ project_id, link_id: link(n), node: 'character_julie', media_id: media(n), role: 'reference', workspace_id: null, time_point: null, rebase: false, ...extra });
    assert.equal((await sa.internal('/internal/link_media', payload(1), { user })).status, 200);
    const frame = await sa.internal('/internal/link_media', { project_id, link_id: link(2), node: 'character_julie', media_id: media(2), role: 'frame', workspace_id: 'workspace_trailer', time_point: timePointId(1), rebase: false }, { user });
    assert.deepEqual([frame.body.ok, frame.body.snap_back], [true, timePointId(1)]);
    assert.equal((await sa.store.get('sa_time_points', { project_id, id: timePointId(1) })).media[0].media_id, media(2));
    // a held link delivered twice is one link
    assert.equal((await sa.internal('/internal/link_media', payload(1), { user })).body.duplicate, true);
    assert.deepEqual((await sa.internal('/internal/stale_set', { project_id, workspace_id: 'workspace_trailer' }, { user })).body, { items: [] });
    // editor hair change: rebase=true is the new base
    const rebased = await sa.internal('/internal/link_media', payload(3, { rebase: true, workspace_id: 'workspace_trailer', time_point: timePointId(2) }), { user });
    assert.deepEqual(rebased.body.stale, ['goal_escape']);
    const stale = (await sa.internal('/internal/stale_set', { project_id, workspace_id: 'workspace_trailer' }, { user })).body.items;
    assert.ok(stale.every(s => Object.keys(s).join() === 'node,media_id,reason'));
    assert.deepEqual(stale.map(s => [s.node, s.media_id]), [['character_julie', media(2)], ['goal_escape', null]]);
    for (const [bad, code] of [[{ media_id: 'm1' }, 'invalid_media_id'], [{ role: 'poster' }, 'invalid_role'], [{ node: 'character_nobody' }, 'no_such_node'], [{ rebase: 'yes' }, 'invalid_rebase']])
      assert.equal((await sa.internal('/internal/link_media', payload(9, bad), { user })).body.error, code);
  } finally { await sa.close(); }
});

test('raise_flag {project_id, source:"system", kind, node, message} lands in the bucket with field node', async () => {
  const { sa, nik, project_id } = await fixture();
  try {
    const r = await sa.internal('/internal/raise_flag', { source: 'system', project_id, kind: 'provider_failure', node: 'character_julie', message: 'Higgsfield failed twice.' }, { user: nik.user });
    assert.deepEqual([r.status, r.body.ok], [200, true]);
    assert.match(r.body.flag_id, /^flag_\d{6}$/);
    // the outage flag Morpheus holds and delivers later (node: null), and a kind the FLAG FORM enum does not know
    await sa.internal('/internal/raise_flag', { project_id, source: 'system', kind: 'story_atom_unreachable', node: null, message: 'Story Atom could not be reached.' }, { user: nik.user });
    await sa.internal('/internal/raise_flag', { project_id, source: 'system', kind: 'whisper_mismatch', node: null, message: 'Dialogue cut off.' }, { user: nik.user });
    const flags = await openFlags(sa.store, project_id);
    const mw = flags.filter(f => ['provider_failure', 'story_atom_unreachable', 'other'].includes(f.kind));
    assert.deepEqual(mw.map(f => [f.kind, f.node, f.source]), [['provider_failure', 'character_julie', 'system'], ['story_atom_unreachable', null, 'system'], ['other', null, 'system']]);
    assert.match(mw[2].message, /^\[whisper_mismatch\] /);
    assert.equal((await sa.internal('/internal/raise_flag', { project_id, kind: 'Bad Kind', message: 'x' }, { user: nik.user })).body.error, 'invalid_kind');
  } finally { await sa.close(); }
});

test('frame_flag {project_id, workspace_id, time_point, value} records the FRAME REVIEW decision', async () => {
  const { sa, nik, project_id } = await fixture();
  try {
    const r = await sa.internal('/internal/frame_flag', { project_id, workspace_id: 'workspace_trailer', time_point: timePointId(1), value: 'regenerate' }, { user: nik.user });
    assert.deepEqual([r.status, r.body.ok, r.body.value], [200, true, 'regenerate']);
    assert.equal((await sa.internal('/internal/frame_flag', { project_id, workspace_id: 'workspace_trailer', time_point: timePointId(1), value: 'redo' }, { user: nik.user })).body.error, 'invalid_frame_value');
  } finally { await sa.close(); }
});

test('X-User-Id is checked: bad format 400, unknown user 404, someone else\'s project 404 (never leaks it exists)', async () => {
  const { sa, project_id } = await fixture();
  try {
    const body = { project_id, workspace_id: 'workspace_trailer' };
    assert.deepEqual((await sa.internal('/internal/stale_set', body, { user: '0b7c1d7e-0000-4000-8000-000000000000' })), { status: 400, body: { error: 'invalid_request' } });
    assert.equal((await sa.internal('/internal/stale_set', body)).status, 400);
    assert.equal((await sa.internal('/internal/stale_set', body, { user: 'user_ghost' })).status, 404);
    const eve = await sa.signIn('Eve');
    assert.deepEqual(await sa.internal('/internal/stale_set', body, { user: eve.user }), { status: 404, body: { error: 'no_such_project' } });
    assert.equal((await sa.internal('/internal/link_media', { ...body, node: 'character_julie', media_id: media(1), role: 'reference' }, { user: eve.user })).status, 404);
  } finally { await sa.close(); }
});

test('SA → MW rebase_choices {project_id, workspace_id, idempotency_key, rebase:[{node, choice}]} with SERVICE_TOKEN + X-User-Id', async () => {
  const mw = await fakeMorpheus();
  const { sa, nik, project_id } = await fixture();
  try {
    const morpheus = morpheusClient({ url: mw.url, serviceToken: SERVICE_TOKEN });
    const r = await callTool({ store: sa.store, morpheus }, nik.user, 'story_atom_rebase', { project_id, workspace_id: 'workspace_trailer', rebase: [{ node: 'character_julie', choice: 'rebase' }] });
    assert.equal(r.handed_to, 'morpheus_wire');
    assert.equal(mw.calls.length, 1);
    const c = mw.calls[0];
    assert.deepEqual([c.path, c.user], ['/internal/rebase_choices', 'user_nik']);
    assert.deepEqual(Object.keys(c.body), ['project_id', 'workspace_id', 'idempotency_key', 'rebase']);
    assert.ok(c.body.idempotency_key.length >= 8 && c.body.idempotency_key.length <= 100);
    assert.deepEqual(c.body.rebase, [{ node: 'character_julie', choice: 'rebase' }]);
    // the same press again carries the same idempotency key (one decision)
    await callTool({ store: sa.store, morpheus }, nik.user, 'story_atom_rebase', { project_id, workspace_id: 'workspace_trailer', rebase: [{ node: 'character_julie', choice: 'rebase' }] });
    assert.equal(mw.calls[1].body.idempotency_key, c.body.idempotency_key);
    await assert.rejects(callTool({ store: sa.store, morpheus }, nik.user, 'story_atom_rebase', { project_id, workspace_id: 'workspace_trailer', rebase: [{ node: 'character_julie', choice: 'maybe' }] }), /INVALID_REBASE_CHOICES/);
    // frame review press and APPROVE press are forwarded the same way
    await morpheus.frameReview(nik.user, { project_id, workspace_id: 'workspace_trailer', decisions: [{ time_point: timePointId(1), value: 'keep' }] });
    assert.deepEqual([mw.calls.at(-1).path, mw.calls.at(-1).body.decisions[0].value], ['/internal/frame_flag', 'keep']);
  } finally { await sa.close(); await mw.close(); }
});

test('Morpheus unreachable: the rebase handoff fails with a code and raises a flag (rule 3)', async () => {
  const mw = await fakeMorpheus({ failWith: 503 });
  const { sa, nik, project_id } = await fixture();
  try {
    const morpheus = morpheusClient({ url: mw.url, serviceToken: SERVICE_TOKEN });
    await assert.rejects(callTool({ store: sa.store, morpheus }, nik.user, 'story_atom_rebase', { project_id, workspace_id: 'workspace_trailer', rebase: [{ node: 'character_julie', choice: 'keep_old' }] }), /MORPHEUS_UNAVAILABLE/);
    assert.ok((await openFlags(sa.store, project_id)).some(f => f.kind === 'rebase' && /could not be handed/.test(f.message)));
  } finally { await sa.close(); await mw.close(); }
});
