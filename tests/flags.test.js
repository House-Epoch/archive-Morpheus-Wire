import test from 'node:test';
import assert from 'node:assert/strict';
import { media, readyMedia, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';

const WS = 'workspace_trailer';
const ACTION = { '/internal/rebase_choices': 'rebase', '/internal/frame_flag': 'frame_regenerate', '/internal/approve': 'approve' };
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/payload']; };
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
  // raw: exactly this body. internal: the person's widget press first: Story Atom mints the one-time press for this action
  // and body and hands both over (press contract).
  const raw = (path, body, user = users[0]) => fetch(s.url + path, { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': user }, body: JSON.stringify(body) });
  const internal = (path, body, user = users[0]) => raw(path, sa.press(user, ACTION[path], body), user);
  return { sa, s, call, internal, raw };
}

test('raise_flag: a system flag in the Story Atom bucket, held while it is unreachable', async t => {
  const { sa, call } = await wired(t);
  const r = ok(await call('raise_flag', { project_id: PROJECT, kind: 'review_finding', node: 'character_julie', message: 'The coat is blue; the graph says red.' }));
  assert.deepEqual([r.delivered, r.held], [true, false]);
  assert.deepEqual(sa.state.flags.map(f => [f.project_id, f.source, f.kind, f.node, f.message]), [[PROJECT, 'system', 'review_finding', 'character_julie', 'The coat is blue; the graph says red.']]);
  sa.down();
  const h = ok(await call('raise_flag', { project_id: PROJECT, kind: 'review_finding', message: 'Held' }));
  assert.deepEqual([h.delivered, h.held], [false, true]);
  assert.equal((await call('raise_flag', { project_id: PROJECT, kind: 'Not Snake', message: 'x' })).isError, true);
});

test('rebase_choices: REBASE lists the stale rebuild in build order with its estimate; KEEP OLD restores only on the press; EDIT ONLY rebuilds nothing', async t => {
  const { sa, s, call, internal } = await wired(t);
  // Julie's hair was edited: a new identity sheet linked with rebase=true over the old one.
  const old = await readyMedia(s.db), edit = await readyMedia(s.db), frame = await readyMedia(s.db), prop = await readyMedia(s.db), propEdit = await readyMedia(s.db);
  const link = (m, extra, key) => media(s.db, 'node_link', { project_id: PROJECT, media_id: m.media_id, workspace_id: WS, idempotency_key: key, ...extra });
  await link(old, { node: 'character_julie', role: 'reference', slot: 'cast_turnaround' }, 'link-a-00001');
  await link(edit, { node: 'character_julie', role: 'reference', slot: 'cast_turnaround', rebase: true }, 'link-b-00001');
  await link(frame, { node: 'time_point_0001', role: 'frame', slot: 'storyboard', time_point: 'time_point_0001' }, 'link-c-00001');
  await link(prop, { node: 'prop_locket', role: 'reference', slot: 'prop_grid' }, 'link-d-00001');
  await link(propEdit, { node: 'prop_locket', role: 'reference', slot: 'prop_grid', rebase: true }, 'link-e-00001');
  sa.staleFor(users[0], PROJECT, WS, [{ node: 'time_point_0001', media_id: frame.media_id, reason: 'character_julie rebased' }]);
  const r = ok(await call('rebase_choices', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'rebase-00001',
    rebase: [{ node: 'character_julie', choice: 'rebase' }, { node: 'prop_locket', choice: 'keep_old' }, { node: 'location_kitchen', choice: 'edit_only' }] }));
  assert.deepEqual(r.rebuild.map(i => [i.key, i.route]), [['time_point_0001:board_frame:time_point_0001', 'board_frame']]);
  assert.equal(r.estimate_credits, 1.5, 'a stale frame rebuilds as one board frame at 1k (Phase 5)');
  // The model's tool previews KEEP OLD and restores nothing: the edit stays current until the person presses.
  assert.deepEqual([r.restored, r.would_restore], [[], ['prop_locket']]);
  assert.deepEqual((await media(s.db, 'node_links', { project_id: PROJECT, node: 'prop_locket' })).links.map(l => l.media_id), [propEdit.media_id]);
  const kept = await (await internal('/internal/rebase_choices', { project_id: PROJECT, workspace_id: WS, base_version: 2, rebase: [{ node: 'prop_locket', choice: 'keep_old' }] })).json();
  assert.deepEqual([kept.restored, kept.would_restore], [[{ node: 'prop_locket', restored: 1 }], undefined]);
  // KEEP OLD: the version before the rebase is current again; nothing deleted.
  const locket = await media(s.db, 'node_links', { project_id: PROJECT, node: 'prop_locket', history: true });
  assert.deepEqual(locket.links.filter(l => l.is_current).map(l => l.media_id), [prop.media_id]);
  assert.equal(locket.links.length, 2);
  // REBASE keeps the new base current.
  assert.deepEqual((await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_julie' })).links.map(l => l.media_id), [edit.media_id]);
  const stored = (await s.db.query('select node,choice from public.mwcp_rebase_choices order by node')).rows;
  assert.deepEqual(stored.map(x => [x.node, x.choice]), [['character_julie', 'rebase'], ['location_kitchen', 'edit_only'], ['prop_locket', 'keep_old']]);
  // The REBASE FORM's answers can also arrive from Story Atom directly (its widget calls Story Atom only).
  const viaSa = await internal('/internal/rebase_choices', { project_id: PROJECT, workspace_id: WS, base_version: 1, rebase: [{ node: 'location_kitchen', choice: 'keep_old' }] });
  assert.equal(viaSa.status, 200); assert.equal((await viaSa.json()).choices[0].choice, 'keep_old');
  // Story Atom unreachable: the choices are kept; the rebuild list waits for it.
  sa.down();
  const later = ok(await call('rebase_choices', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'rebase-00003', rebase: [{ node: 'character_julie', choice: 'rebase' }] }));
  assert.deepEqual(later.rebuild, []); assert.match(later.pending, /unreachable/);
});

test('frame_flag: decisions handed to Story Atom; only the FRAME REVIEW press approves a regenerate, at once', async t => {
  const { sa, s, call, internal } = await wired(t);
  const decisions = [{ time_point: 'time_point_0001', value: 'keep' }, { time_point: 'time_point_0002', value: 'edit' }];
  const r = ok(await call('frame_flag', { project_id: PROJECT, workspace_id: WS, decisions }));
  assert.deepEqual(r.decisions.map(d => [d.time_point, d.value, d.delivered]), [['time_point_0001', 'keep', true], ['time_point_0002', 'edit', true]]);
  assert.deepEqual(sa.state.frames.map(f => [f.project_id, f.workspace_id, f.time_point, f.value]), [[PROJECT, WS, 'time_point_0001', 'keep'], [PROJECT, WS, 'time_point_0002', 'edit']]);
  // A prepared regenerate for frame 3 (code-built 1-cell layout); the model's frame_flag does not approve it.
  const spec = { provider: 'higgsfield', route: 'frame_regenerate', tool: 'generate_image', arguments: { params: { model: 'nano_banana_2_1', prompt: 'x' } }, schema_hash: 'a'.repeat(64),
    association: { role: 'frame', node: 'time_point_0003', time_point: 'time_point_0003', workspace_id: WS } };
  const job = await s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'regen-000001', workspace_id: WS, output_key: WS + ':time_point_0003_frame', spec });
  ok(await call('frame_flag', { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'time_point_0003', value: 'regenerate', job_id: job.job_id }] }));
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'prepared');
  // A press for a different frame cannot approve it.
  const wrong = await internal('/internal/frame_flag', { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'time_point_0004', value: 'regenerate', job_id: job.job_id }] });
  assert.equal(wrong.status, 400);
  // The widget's press through Story Atom: approved and queued.
  const pressed = await internal('/internal/frame_flag', { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'time_point_0003', value: 'regenerate', job_id: job.job_id }] });
  assert.equal(pressed.status, 200);
  assert.equal((await pressed.json()).decisions[0].approved_job_id, job.job_id);
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'approved');
  assert.deepEqual((await s.db.query('select public.mwcp_queue_scan(10) r')).rows[0].r.queued.map(q => q.job_id), [job.job_id]);
  // Only frame jobs: an APPROVE-gated job of another route is not approved by a frame press.
  const other = await s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'regen-000002', spec: { ...spec, route: 'cast_turnaround' } });
  assert.equal((await internal('/internal/frame_flag', { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'time_point_0003', value: 'regenerate', job_id: other.job_id }] })).status, 400);
  assert.equal((await call('frame_flag', { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'tp_3', value: 'keep' }] })).isError, true);
});

test('a clean reference is never fed to generation without the node it is named under; a frame press is checked against the workspace', async t => {
  const { s, internal } = await wired(t);
  const ref = await readyMedia(s.db);
  // Linked straight in SQL under a reference role: generation needs the node it is named under.
  await media(s.db, 'node_link', { project_id: PROJECT, media_id: ref.media_id, node: 'character_julie', role: 'reference', idempotency_key: 'link-untag-01' });
  const { generationInput } = await import('../src/core/execution/links.js');
  const ctx = { repo: s.repo, owner: users[0] };
  await assert.rejects(generationInput(ctx, PROJECT, ref.media_id), /input_node_required/);
  await assert.rejects(generationInput(ctx, PROJECT, ref.media_id, { node: 'character_other' }), /input_node_not_linked/);
  assert.equal(await generationInput(ctx, PROJECT, ref.media_id, { node: 'character_julie' }), ref.media_id, 'the clean id; the name-tagged copy is made at dispatch');
  const plain = await readyMedia(s.db);
  assert.equal(await generationInput({ repo: s.repo, owner: users[0] }, PROJECT, plain.media_id), plain.media_id);
  const spec = { provider: 'higgsfield', route: 'frame_regenerate', tool: 'generate_image', arguments: { params: { model: 'nano_banana_2_1', prompt: 'x' } }, schema_hash: 'a'.repeat(64),
    association: { role: 'frame', node: 'time_point_0003', time_point: 'time_point_0003', workspace_id: 'workspace_other' } };
  const job = await s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'regen-other-01', workspace_id: 'workspace_other', spec });
  const r = await internal('/internal/frame_flag', { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'time_point_0003', value: 'regenerate', job_id: job.job_id }] });
  assert.equal(r.status, 400);
  const video = await s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'regen-video-01', workspace_id: WS, spec: { ...spec, tool: 'generate_video', association: { ...spec.association, workspace_id: WS } } });
  assert.equal((await internal('/internal/frame_flag', { project_id: PROJECT, workspace_id: WS, decisions: [{ time_point: 'time_point_0003', value: 'regenerate', job_id: video.job_id }] })).status, 400);
});

// Editor PATH B (12 EDITOR, OPEN PLANNING GAPS 2): an authorized REBASE rebuilds ALL stale items in order
// (references → storyboards → video / comic → audio), with no approval form: paid as it runs.
test('the REBASE FORM press makes the ordered rebuild of every stale item, approved at once; a later stage waits for the earlier one', async t => {
  const { sa, s, call, internal } = await wired(t);
  // The rebuild wave prices its clip, which needs the workspace aspect; Story Atom must state it (the code fails closed without it).
  sa.state.boards = new Map([['board_0001', { node: 'board_0001', time_points: [], cast: [], props: [], location: null, workspace_aspect_ratio_supported: true, workspace_aspect_ratio: '16:9' }]]);
  const items = [];
  const add = async (node, role, slot, time_point) => {
    const m = await readyMedia(s.db);
    await media(s.db, 'node_link', { project_id: PROJECT, media_id: m.media_id, workspace_id: WS, node, role, slot, ...(time_point ? { time_point } : {}), idempotency_key: 'link-' + node + '-' + slot });
    items.push({ node, media_id: m.media_id, reason: 'character_julie rebased' });
  };
  // Stale_set in a scrambled order: a clip, a voiceover, a frame and the identity sheet.
  await add('board_0001', 'clip', 'clip');
  await add('workspace_trailer', 'voiceover', 'voiceover');
  await add('time_point_0001', 'frame', 'storyboard', 'time_point_0001');
  await add('character_julie', 'reference', 'cast_turnaround');
  sa.staleFor(users[0], PROJECT, WS, items);
  // The model's tool reports the rebuild and spends nothing.
  const told = ok(await call('rebase_choices', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'rebase-tool-001', rebase: [{ node: 'character_julie', choice: 'rebase' }] }));
  assert.equal(told.rebuild_wave, null);
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_waves')).rows[0].n, 0);
  // The press: everything stale, in build order, approved as it is made.
  const pressed = await (await internal('/internal/rebase_choices', { project_id: PROJECT, workspace_id: WS, base_version: 3, rebase: [{ node: 'character_julie', choice: 'rebase' }] })).json();
  assert.deepEqual(pressed.rebuild.map(i => [i.route, i.stage]), [['cast_turnaround', 1], ['board_frame', 3], ['clip', 4], ['voiceover', 5]]);
  assert.equal(pressed.rebuild_wave.state, 'approved');
  assert.equal(pressed.rebuild_wave.estimate_credits, pressed.estimate_credits);
  const wave = await s.repo.wave(users[0], 'read', { project_id: PROJECT, wave_id: pressed.rebuild_wave.wave_id });
  assert.deepEqual([wave.wave, wave.state], ['rebuild', 'approved']);
  // Pressed again on the same decision (same choices, base and stale set): the same rebuild, not a second one.
  const again = await (await internal('/internal/rebase_choices', { project_id: PROJECT, workspace_id: WS, base_version: 3, rebase: [{ node: 'character_julie', choice: 'rebase' }] })).json();
  assert.equal(again.rebuild_wave.wave_id, pressed.rebuild_wave.wave_id);
  // Jobs join the approved wave without another approval; the storyboard cannot start before the reference has run.
  const job = async (item, key) => s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: key, wave_id: wave.wave_id, item_key: item.key,
    spec: { provider: 'higgsfield', route: item.route, tool: item.tool, arguments: { params: { ...item.params, prompt: 'x' } }, schema_hash: 'a'.repeat(64) } });
  const [ref, board] = [wave.items[0], wave.items[1]];
  const boardJob = await job(board, 'rebuild-board-01');
  assert.equal(boardJob.state, 'approved');
  await assert.rejects(s.repo.execution(users[0], 'claim', { project_id: PROJECT, job_id: boardJob.job_id, expected_version: boardJob.version }), /REBUILD_WAITING/);
  const refJob = await job(ref, 'rebuild-ref-0001');
  await assert.rejects(s.repo.execution(users[0], 'claim', { project_id: PROJECT, job_id: boardJob.job_id, expected_version: boardJob.version }), /REBUILD_WAITING/);
  const claimed = await s.repo.execution(users[0], 'claim', { project_id: PROJECT, job_id: refJob.job_id, expected_version: refJob.version });
  assert.equal(claimed.state, 'dispatching');
  // The reference's run ends (here: the provider failed and its flag was raised); the storyboard may start.
  await s.db.query("update public.mwcp_execution_jobs set state='provider_failed',version=version+1 where job_id=$1", [refJob.job_id]);
  assert.equal((await s.repo.execution(users[0], 'claim', { project_id: PROJECT, job_id: boardJob.job_id, expected_version: boardJob.version })).state, 'dispatching');
  // EDIT ONLY and KEEP OLD presses make no rebuild.
  const none = await (await internal('/internal/rebase_choices', { project_id: PROJECT, workspace_id: WS, base_version: 3, rebase: [{ node: 'character_julie', choice: 'edit_only' }] })).json();
  assert.equal(none.rebuild_wave, null);
});

test('rebuild gate: waiting jobs never fill the queue scan; an earlier item whose jobs were all cancelled holds nothing', async t => {
  const { sa, s, internal } = await wired(t);
  const items = [];
  for (const [node, role, slot, tp] of [['character_julie', 'reference', 'cast_turnaround'], ...Array.from({ length: 22 }, (_, i) => ['time_point_' + String(i + 1).padStart(4, '0'), 'frame', 'storyboard', 'time_point_' + String(i + 1).padStart(4, '0')])]) {
    const m = await readyMedia(s.db);
    await media(s.db, 'node_link', { project_id: PROJECT, media_id: m.media_id, workspace_id: WS, node, role, slot, ...(tp ? { time_point: tp } : {}), idempotency_key: 'gate-' + node });
    items.push({ node, media_id: m.media_id, reason: 'rebased' });
  }
  sa.staleFor(users[0], PROJECT, WS, items);
  const pressed = await (await internal('/internal/rebase_choices', { project_id: PROJECT, workspace_id: WS, base_version: 3, rebase: [{ node: 'character_julie', choice: 'rebase' }] })).json();
  const wave = await s.repo.wave(users[0], 'read', { project_id: PROJECT, wave_id: pressed.rebuild_wave.wave_id });
  const job = (item, key) => s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: key, wave_id: wave.wave_id, item_key: item.key,
    spec: { provider: 'higgsfield', route: item.route, tool: item.tool, arguments: { params: { ...item.params, prompt: 'x' } }, schema_hash: 'a'.repeat(64) } });
  // 22 storyboard jobs prepared before the reference job: the scan still reaches the reference.
  for (const [k, item] of wave.items.slice(1).entries()) await job(item, 'gate-board-' + String(k).padStart(4, '0'));
  const ref = await job(wave.items[0], 'gate-ref-00001');
  const scan = async () => (await s.db.query('select public.mwcp_queue_scan(20) r')).rows[0].r.queued.map(q => q.job_id);
  assert.deepEqual(await scan(), [ref.job_id], 'only the job that can run is offered');
  // The reference job is cancelled before it ran: the storyboards no longer wait for it.
  await s.repo.execution(users[0], 'cancel', { project_id: PROJECT, job_id: ref.job_id, expected_version: ref.version });
  assert.equal((await scan()).length, 20);
});
