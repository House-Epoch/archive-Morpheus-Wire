import test from 'node:test';
import assert from 'node:assert/strict';
import { media, readyMedia, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom, hashPayload } from './fake-story-atom.js';
import { canonicalJson, payloadHash } from '../src/core/press.js';

// The shared press contract (job MW-3): every endpoint that spends runs only on Story Atom's {valid:true} for the press.
const WS = 'workspace_trailer';
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/payload']; };
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
  const raw = (path, body, user = users[0]) => fetch(s.url + path, { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': user }, body: JSON.stringify(body) });
  const verifies = () => sa.state.calls.filter(c => c.path === '/internal/verify_press');
  const refusals = () => sa.state.flags.filter(f => f.kind === 'press_refused');
  return { sa, s, call, raw, verifies, refusals };
}
async function pendingWave({ sa, s, call }) {
  sa.require(users[0], PROJECT, WS, [{ node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' }]);
  return ok(await call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'press-wave-0001' })).approve;
}
async function frameJob(s, key = 'press-regen-01') {
  const spec = { provider: 'higgsfield', route: 'frame_regenerate', tool: 'generate_image', arguments: { params: { model: 'nano_banana_2_1', prompt: 'x' } }, schema_hash: 'a'.repeat(64),
    association: { role: 'frame', node: 'time_point_0003', time_point: 'time_point_0003', workspace_id: WS } };
  return s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: key, workspace_id: WS, output_key: WS + ':time_point_0003_frame', spec });
}
async function staleFrames({ sa, s }, nodes) {
  const items = [];
  for (const node of nodes) {
    const m = await readyMedia(s.db);
    await media(s.db, 'node_link', { project_id: PROJECT, media_id: m.media_id, workspace_id: WS, node, role: 'frame', slot: 'storyboard', time_point: node, idempotency_key: 'press-link-' + node });
    items.push({ node, media_id: m.media_id, reason: 'character_julie rebased' });
  }
  sa.staleFor(users[0], PROJECT, WS, items);
  return items;
}
const waveState = async (s, wave_id) => (await s.repo.wave(users[0], 'read', { project_id: PROJECT, wave_id })).state;
const waves = async s => (await s.db.query('select count(*)::int n from public.mwcp_waves')).rows[0].n;

test('payload_hash: canonical JSON of the handed-over body without press_id, the same in Story Atom and here', () => {
  assert.equal(canonicalJson({ b: [1, { d: 2, c: null }], a: 'x', u: undefined }), '{"a":"x","b":[1,{"c":null,"d":2}]}');
  const body = { project_id: PROJECT, workspace_id: WS, rebase: [{ node: 'character_julie', choice: 'rebase' }], base_version: 3 };
  assert.match(payloadHash(body), /^[0-9a-f]{64}$/);
  assert.equal(payloadHash({ ...body, press_id: 'press_' + '0'.repeat(32) }), payloadHash(body));
  assert.equal(payloadHash({ base_version: 3, rebase: body.rebase, workspace_id: WS, project_id: PROJECT }), payloadHash(body), 'key order does not matter');
  assert.equal(hashPayload(body), payloadHash(body), 'the fake Story Atom hashes the same way');
  assert.notEqual(payloadHash({ ...body, base_version: 4 }), payloadHash(body));
});

test('APPROVE: no press, a malformed, unknown, reused, expired or mismatched press is 403 with a flag, and nothing is approved', async t => {
  const w = await wired(t);
  const { sa, s, raw, verifies, refusals } = w;
  const approve = await pendingWave(w);
  const post = body => raw('/internal/approve', body);
  // Missing and malformed: refused before Story Atom is asked.
  assert.equal((await post(approve)).status, 403);
  assert.equal((await post({ ...approve, press_id: 'press_NOT_HEX' })).status, 403);
  assert.equal(verifies().length, 0);
  // Unknown to Story Atom.
  assert.equal((await post({ ...approve, press_id: 'press_' + 'f'.repeat(32) })).status, 403);
  // Expired (older than 10 minutes).
  assert.equal((await post(sa.press(users[0], 'approve', approve, { ttl_ms: -1 }))).status, 403);
  // Mismatched: minted for another action, another workspace, another user, or another payload.
  assert.equal((await post({ ...approve, press_id: sa.press(users[0], 'rebase', approve).press_id })).status, 403);
  assert.equal((await post({ ...approve, press_id: sa.press(users[0], 'approve', { ...approve, workspace_id: 'workspace_other' }).press_id })).status, 403);
  assert.equal((await post({ ...approve, press_id: sa.press(users[1], 'approve', approve).press_id })).status, 403);
  assert.equal((await post({ ...approve, press_id: sa.press(users[0], 'approve', { ...approve, expected_version: 9 }).press_id })).status, 403);
  // Used already at Story Atom (another service instance consumed it): refused.
  const spent = sa.press(users[0], 'approve', approve);
  sa.state.presses.get(spent.press_id).used_at = Date.now();
  assert.equal((await post(spent)).status, 403);
  assert.equal(await waveState(s, approve.wave_id), 'pending_approval', 'nothing approved');
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_presses')).rows[0].n, 0);
  assert.deepEqual([...new Set(refusals().map(f => f.project_id))], [PROJECT]);
  assert.equal(refusals().length, 9, 'every refusal raised a flag');
  assert.match(refusals()[0].message, /without a valid press.*\(missing\).*nothing was queued or paid/);
  assert.ok(refusals().some(f => /\(expired\)/.test(f.message)) && refusals().some(f => /\(mismatch\)/.test(f.message)) && refusals().some(f => /\(used\)/.test(f.message)));
  // The real press: approved once; Story Atom marked it used.
  const press = sa.press(users[0], 'approve', approve);
  const good = await post(press);
  assert.equal(good.status, 200);
  assert.equal((await good.json()).state, 'approved');
  assert.ok(sa.state.presses.get(press.press_id).used_at);
  const asked = verifies().at(-1);
  assert.deepEqual([asked.user, asked.body], [users[0], { press_id: press.press_id, user_id: users[0], project_id: PROJECT, workspace_id: WS, action: 'approve', payload_hash: payloadHash(approve) }]);
  // The same press retried (Story Atom's retry): the recorded answer, Story Atom not asked again, nothing new.
  const n = verifies().length;
  const retry = await post(press);
  assert.equal(retry.status, 200);
  assert.equal(verifies().length, n);
  // The same press reused for another body: refused like a reused one.
  assert.equal((await post({ ...approve, expected_version: approve.expected_version + 1, press_id: press.press_id })).status, 403);
  assert.equal(verifies().length, n);
});

test('APPROVE: the press is bound to the wave\'s own project and workspace', async t => {
  const w = await wired(t);
  const approve = await pendingWave(w);
  const other = w.sa.press(users[0], 'approve', { ...approve, workspace_id: 'workspace_other' });
  assert.equal((await w.raw('/internal/approve', other)).status, 400);
  assert.equal(await waveState(w.s, approve.wave_id), 'pending_approval');
});

test('frame regenerate: only a verified FRAME REVIEW press approves; keep / edit need none; a model tool never approves', async t => {
  const w = await wired(t);
  const { sa, s, raw, call, refusals } = w;
  const job = await frameJob(s);
  const body = { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'time_point_0003', value: 'regenerate', job_id: job.job_id }] };
  const state = async () => (await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state;
  assert.equal((await raw('/internal/frame_flag', body)).status, 403);
  assert.equal((await raw('/internal/frame_flag', sa.press(users[0], 'frame_regenerate', body, { ttl_ms: -1 }))).status, 403);
  assert.equal((await raw('/internal/frame_flag', { ...body, press_id: sa.press(users[0], 'approve', body).press_id })).status, 403);
  // The model's tool cannot carry a press and approves nothing.
  assert.equal((await call('frame_flag', { ...body, press_id: 'press_' + 'a'.repeat(32) })).isError, true);
  ok(await call('frame_flag', body));
  assert.equal(await state(), 'prepared');
  assert.equal(refusals().length, 3);
  assert.equal((await s.db.query('select public.mwcp_queue_scan(10) r')).rows[0].r.queued.length, 0, 'nothing queued');
  // Recording keep / edit spends nothing: no press needed.
  assert.equal((await raw('/internal/frame_flag', { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'time_point_0001', value: 'keep' }] })).status, 200);
  // The press: approved and queued; the same press again answers the same and approves nothing new.
  const press = sa.press(users[0], 'frame_regenerate', body);
  const first = await (await raw('/internal/frame_flag', press)).json();
  assert.equal(first.decisions[0].approved_job_id, job.job_id);
  assert.equal(await state(), 'approved');
  assert.deepEqual(await (await raw('/internal/frame_flag', press)).json(), first);
  // A used press for another frame job: refused.
  const next = await frameJob(s, 'press-regen-02');
  assert.equal((await raw('/internal/frame_flag', { ...body, decisions: [{ ...body.decisions[0], job_id: next.job_id }], press_id: press.press_id })).status, 403);
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: next.job_id })).state, 'prepared');
});

test('REBASE: no rebuild without a verified press; the model tool cannot carry one; Story Atom unreachable is 503 and nothing paid', async t => {
  const w = await wired(t);
  const { sa, s, raw, call, refusals } = w;
  await staleFrames(w, ['time_point_0001']);
  const body = { project_id: PROJECT, workspace_id: WS, base_version: 3, rebase: [{ node: 'character_julie', choice: 'rebase' }] };
  assert.equal((await raw('/internal/rebase_choices', body)).status, 403);
  assert.equal((await raw('/internal/rebase_choices', sa.press(users[0], 'rebase', body, { ttl_ms: -1 }))).status, 403);
  assert.equal((await raw('/internal/rebase_choices', { ...body, press_id: sa.press(users[0], 'rebase', { ...body, base_version: 2 }).press_id })).status, 403);
  assert.equal((await call('rebase_choices', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'model-rebase-1', rebase: body.rebase, press_id: 'press_' + 'a'.repeat(32) })).isError, true);
  assert.equal(ok(await call('rebase_choices', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'model-rebase-1', rebase: body.rebase })).rebuild_wave, null);
  assert.equal(await waves(s), 0);
  assert.equal(refusals().length, 3);
  // Story Atom down while the press is verified: 503, nothing made; the flag is held for when it is back.
  const press = sa.press(users[0], 'rebase', body);
  sa.down();
  assert.equal((await raw('/internal/rebase_choices', press)).status, 503);
  assert.equal(await waves(s), 0);
  assert.ok((await s.db.query("select payload from public.mwcp_outbox where kind='raise_flag'")).rows.some(r => r.payload.kind === 'press_refused'));
  // Back: the same press is still unused at Story Atom and now rebuilds.
  sa.up();
  const done = await (await raw('/internal/rebase_choices', press)).json();
  assert.equal(done.rebuild_wave.state, 'approved');
});

// Astra warning 3: the rebuild wave's key is hash(project_id, workspace_id, choices, base_version, stale_set).
test('REBASE key: a retry of the same press reuses the key and the wave; a new edit gets a new key and a new wave, never a conflict', async t => {
  const w = await wired(t);
  const { sa, s, raw, verifies } = w;
  const stale = await staleFrames(w, ['time_point_0001', 'time_point_0002']);
  const body = { project_id: PROJECT, workspace_id: WS, base_version: 'character_julie@3', rebase: [{ node: 'character_julie', choice: 'rebase' }] };
  const press = sa.press(users[0], 'rebase', body);
  const first = await (await raw('/internal/rebase_choices', press)).json();
  assert.match(first.rebuild_wave.idempotency_key, /^rebase_[0-9a-f]{64}$/);
  // Same press retried: same key, same wave, Story Atom not asked again.
  const n = verifies().length;
  const retry = await (await raw('/internal/rebase_choices', press)).json();
  assert.deepEqual([retry.rebuild_wave.wave_id, retry.rebuild_wave.idempotency_key], [first.rebuild_wave.wave_id, first.rebuild_wave.idempotency_key]);
  assert.equal(verifies().length, n);
  assert.equal(await waves(s), 1);
  // Any idempotency_key Story Atom still sends is not the decision key.
  const sent = await (await raw('/internal/rebase_choices', sa.press(users[0], 'rebase', { ...body, idempotency_key: 'rebase-old-shape-01' }))).json();
  assert.equal(sent.rebuild_wave.idempotency_key, first.rebuild_wave.idempotency_key);
  // A new edit of the same node: a new base version, the same choices and the same stale items: a new key and wave.
  const edit = await (await raw('/internal/rebase_choices', sa.press(users[0], 'rebase', { ...body, base_version: 'character_julie@4' }))).json();
  assert.notEqual(edit.rebuild_wave.idempotency_key, first.rebuild_wave.idempotency_key);
  assert.notEqual(edit.rebuild_wave.wave_id, first.rebuild_wave.wave_id);
  assert.equal(edit.rebuild_wave.state, 'approved');
  // Same choices and base, but the stale set changed (one more item stale): a new key, no idempotency_conflict.
  const more = await readyMedia(s.db);
  await media(s.db, 'node_link', { project_id: PROJECT, media_id: more.media_id, workspace_id: WS, node: 'time_point_0003', role: 'frame', slot: 'storyboard', time_point: 'time_point_0003', idempotency_key: 'press-link-more' });
  sa.staleFor(users[0], PROJECT, WS, [...stale, { node: 'time_point_0003', media_id: more.media_id, reason: 'character_julie rebased' }]);
  const grown = await raw('/internal/rebase_choices', sa.press(users[0], 'rebase', { ...body, base_version: 'character_julie@4' }));
  assert.equal(grown.status, 200);
  const g = await grown.json();
  assert.equal(g.rebuild.length, 3);
  assert.ok(![first.rebuild_wave.idempotency_key, edit.rebuild_wave.idempotency_key].includes(g.rebuild_wave.idempotency_key));
  assert.equal(await waves(s), 3);
  // The key is the documented hash, made in SQL from the sorted choices and stale_set snapshot.
  const row = (await s.db.query('select idempotency_key from public.mwcp_waves where wave_id=$1', [first.rebuild_wave.wave_id])).rows[0];
  const snap = stale.map(x => ({ media_id: x.media_id, node: x.node, reason: x.reason }));
  const expected = (await s.db.query("select 'rebase_'||encode(sha256(convert_to(jsonb_build_array($1::text,$2::text,$3::jsonb,$4::text,$5::jsonb)::text,'UTF8')),'hex') k",
    [PROJECT, WS, JSON.stringify(body.rebase), body.base_version, JSON.stringify(snap)])).rows[0].k;
  assert.equal(row.idempotency_key, expected);
});


test('Story Atom snapshot REBASE keeps press binding, retry identity and revision changes', async t => {
  const w = await wired(t), { sa, s, raw } = w;
  const stale = await staleFrames(w, ['time_point_0001']);
  const body = { project_id: PROJECT, workspace_id: WS, rebase: [{node:'character_julie',choice:'rebase'}],
    base_version_snapshot: {character_julie:3}, stale_set_snapshot: stale.map(({node,media_id})=>({node,media_id})) };
  assert.equal((await raw('/internal/rebase_choices',body)).status,403);
  const press = sa.press(users[0],'rebase',body);
  assert.equal((await raw('/internal/rebase_choices',{...press,base_version_snapshot:{character_julie:4}})).status,403);
  assert.equal(await waves(s),0);
  const first = await (await raw('/internal/rebase_choices',press)).json();
  assert.equal(first.rebuild_wave.state,'approved');
  const again = await (await raw('/internal/rebase_choices',press)).json();
  assert.equal(again.rebuild_wave.wave_id,first.rebuild_wave.wave_id);
  const changed = await (await raw('/internal/rebase_choices',sa.press(users[0],'rebase',{...body,base_version_snapshot:{character_julie:4}}))).json();
  assert.notEqual(changed.rebuild_wave.wave_id,first.rebuild_wave.wave_id);
  assert.equal(await waves(s),2);
});
