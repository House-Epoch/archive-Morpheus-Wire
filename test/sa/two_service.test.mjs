// SA-3 item 4: REAL two-service integration. The real Morpheus Wire app (mw1, read-only: its own createApp over
// in-memory PGlite, its fake provider on localhost) against the real Story Atom server, nothing beyond localhost.
// Full loop: APPROVE press → references wave → provider job → link_media (location 3-step chain) → frame regenerate
// press → editor REBASE press → stale rebuild, plus the negative cases of the shared press contract.
// Skipped when the Morpheus checkout is absent (MW1_DIR, default ../mw1).
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { randomBytes } from 'node:crypto';
import { resolve } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { startStoryAtom, SERVICE_TOKEN } from '../helpers/sa_server.mjs';
import { createProject, findOrCreateUser } from '../../service/sa/projects.mjs';
import { issueToken } from '../../service/sa/auth.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { openFlags } from '../../service/sa/flags.mjs';
import { currentLinks } from '../../service/sa/stale.mjs';
import { timePointId } from '../../service/sa/ids.mjs';

const root = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const MW = resolve(process.env.MW1_DIR || resolve(root, '../mw1'));
const present = existsSync(resolve(MW, 'tests/stack.js')) && existsSync(resolve(MW, 'node_modules/@electric-sql/pglite'));
const skip = present ? false : 'Morpheus Wire checkout (with node_modules) not found (set MW1_DIR)';
const mwHasPress = present && readFileSync(resolve(MW, 'src/core/internal.js'), 'utf8').includes('withPress');
const PRESS_TODO = mwHasPress ? false : 'mw1 has not built its half of the press contract yet (no verify_press)';
const mw = rel => import(pathToFileURL(resolve(MW, rel)).href);
const WS = 'workspace_trailer', TICKET = 'story_atom/press_ticket';

async function boot(t) {
  const [{ stack, mcpService }, { higgsfield }, { sealer }, { verifyOutput }] = await Promise.all([mw('tests/stack.js'), mw('tests/fake-higgsfield.js'),
    mw('src/core/providers.js'), mw('src/core/execution/provider-output.js')]);
  const sharp = createRequire(resolve(MW, 'package.json'))('sharp');
  const PNG = await sharp({ create: { width: 640, height: 360, channels: 3, background: '#335577' } }).png().toBuffer();

  // Story Atom first (Morpheus' port is read late), then Morpheus pointed at it
  let mwUrl = null;
  const sa = await startStoryAtom({ mwUrl: () => mwUrl }); t.after(sa.close);
  const remote = await higgsfield(); t.after(remote.close);
  const tokenKey = randomBytes(32).toString('base64');
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' },
    env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN, PROVIDER_TOKEN_KEY: tokenKey, PROVIDER_DISPATCH_ENABLED: 'true' },
    discover: async () => ({ resource: remote.url }),
    fetchOutput: async (provider, url, o) => ({ bytes: PNG, ...verifyOutput(PNG, null, o.expectedKind), source_host: new URL(url).hostname }) });
  t.after(s.close);
  mwUrl = s.url;

  // one person, known to both: Story Atom owns the user and issues the one shared token Morpheus verifies there
  const user = (await findOrCreateUser(sa.store, { name: 'Julie Writer', auth_subject: 'web_home:julie' })).id;
  const token = (await issueToken(sa.store, { user_id: user })).access_token;
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: user, provider: 'higgsfield', authorization_server: 'https://auth.test', client_id: 'test',
    access_enc: sealer(tokenKey).seal('provider-test-secret'), scope: 'images' })]);

  // the story: one board (6 time points) in the Bar; Julie at 1-2
  const p = await createProject(sa.store, { owner_id: user, name: 'Julie' });
  for (let i = 1; i <= 6; i++) await sa.store.insert('sa_time_points', { project_id: p.id, id: timePointId(i), order: i, text: `moment ${i}`, source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await submitForm(sa.store, { project_id: p.id, kind: 'characters', entries: [{ name: 'Julie', appearance: 'long black hair', time_points: [timePointId(1), timePointId(2)] }] });
  await submitForm(sa.store, { project_id: p.id, kind: 'locations', entries: [{ name: 'Bar', time_points: [timePointId(1)] }] });
  await submitTimePointForm(sa.store, { project_id: p.id, entries: [{ time_point: timePointId(1), location: 'location_bar', cast: ['character_julie'] }] });
  await createWorkspace(sa.store, { project_id: p.id, name: 'Trailer', output: 'trailer' });

  // Morpheus' MCP (the model's tools there), as the person's token
  const mcp = async (name, args) => {
    const r = await s.call(name, args, { client: 'chatgpt', auth: token });
    assert.equal(r?.isError, undefined, name + ': ' + r?.content?.[0]?.text);
    return r._meta?.['mw/payload'] ?? r._meta?.['mw/execution'] ?? r.structuredContent;
  };
  const mwInternal = (path, body) => fetch(s.url + path, { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + SERVICE_TOKEN, 'x-user-id': user },
    body: JSON.stringify(body) }).then(async r => ({ status: r.status, body: await r.json().catch(() => null) }));
  const press = async (preview, args, payload) => {
    const shown = await sa.tool(token, preview, args);
    assert.ok(!shown.isError, shown.content?.[0]?.text);
    return sa.call(token, 'story_atom_press', { ticket: shown._meta[TICKET], payload });
  };
  return { sa, s, remote, user, token, project_id: p.id, mcp, mwInternal, press, queue: s.app.locals.queue };
}

test('real two-service loop: APPROVE press → wave → job → link_media → frame regenerate press → REBASE press → stale rebuild', { skip, todo: PRESS_TODO }, async t => {
  const f = await boot(t);
  const { sa, s, project_id } = f;

  // 1. Morpheus reads Story Atom's required_media and freezes the references wave for APPROVE
  const req = await f.mcp('request_wave_approval', { project_id, workspace_id: WS, wave: 'references', idempotency_key: 'wave-references-0001' });
  assert.equal(req.state, 'pending_approval');
  const items = Object.fromEntries(req.items.map(i => [i.key, i]));
  assert.deepEqual(Object.keys(items).sort(), ['character_julie:cast_turnaround', 'location_bar:location_draft', 'location_bar:location_final', 'location_bar:location_icon']);

  // 2. APPROVE: the model can only show it; the person's press goes Story Atom → Morpheus, which verifies it with Story Atom
  const { estimate_credits, ...approval } = req.approve;
  const approved = await f.press('story_atom_approve', { ...approval, estimate_credits }, approval);
  assert.equal(approved.pressed, 'approve', JSON.stringify(approved));
  assert.equal(approved.result.state, 'approved');
  const [pressRow] = await sa.store.list('sa_presses');
  assert.ok(pressRow.used_at, 'Morpheus verified the press, which used it');

  // 3. the approved wave's jobs run on the provider and come back to Story Atom as link_media, one location step at a time
  const run = async (item, role, key) => {
    const job = await f.mcp('prepare_provider_job', { project_id, workspace_id: WS, route: item.route, provider: 'higgsfield', tool: item.tool, prompt: 'Reference for ' + item.node,
      arguments: { params: { ...item.params } }, association: { role, node: item.node, slot: item.slot, workspace_id: WS }, output_key: item.output_key,
      wave_id: req.wave_id, item_key: item.key, idempotency_key: key });
    assert.equal(job.state, 'approved', 'the APPROVE press covers the wave\'s jobs');
    f.remote.state.status = 'in_progress';
    await f.queue.tick();
    f.remote.state.status = 'completed';
    await f.queue.tick();
    return job;
  };
  const slots = async () => (await sa.internal('/internal/required_media', { project_id, workspace_id: WS }, { user: f.user })).body.items.filter(i => i.node === 'location_bar').map(i => i.slot);
  const bar = async () => currentLinks((await sa.store.get('sa_nodes', { project_id, id: 'location_bar' })).media);
  assert.deepEqual(await slots(), ['location_draft', 'location_icon', 'location_final']);
  await run(items['location_bar:location_draft'], 'reference', 'job-location-draft-01');
  assert.deepEqual(await slots(), ['location_icon', 'location_final'], 'the draft filled only the draft');
  await run(items['location_bar:location_icon'], 'icon', 'job-location-icon-001');
  assert.deepEqual(await slots(), ['location_final']);
  await run(items['location_bar:location_final'], 'reference', 'job-location-final-01');
  assert.deepEqual(await slots(), []);
  assert.deepEqual((await bar()).map(l => l.slot).sort(), ['location_draft', 'location_final', 'location_icon'], 'three distinct current assets in core');

  // 4. a storyboard frame on time point 1 (linked in Morpheus, handed over as link_media with snap-back)
  const { readyMedia } = await mw('tests/helpers.js');
  const frame = await readyMedia(s.db, { project_id, owner: f.user });
  await f.mcp('link_node_media', { project_id, media_id: frame.media_id, node: timePointId(1), role: 'frame', workspace_id: WS, time_point: timePointId(1), idempotency_key: 'link-frame-000001' });
  const frameOf = async () => currentLinks((await sa.store.get('sa_time_points', { project_id, id: timePointId(1) })).media).filter(l => l.role === 'frame').map(l => l.media_id);
  assert.deepEqual(await frameOf(), [frame.media_id]);

  // 5. FRAME REVIEW: a prepared regenerate is approved only by the person's press
  const regen = await f.mcp('prepare_provider_job', { project_id, workspace_id: WS, route: 'frame_regenerate', provider: 'higgsfield', tool: 'generate_image', prompt: 'Frame 1 again, Julie at the bar.',
    arguments: { params: { model: 'nano_banana_2_1', aspect_ratio: '16:9' } }, association: { role: 'frame', node: timePointId(1), time_point: timePointId(1), workspace_id: WS },
    output_key: WS + ':time_point_0001_frame', idempotency_key: 'job-frame-regen-0001' });
  assert.equal(regen.state, 'prepared');
  const jobState = async () => (await s.repo.execution(f.user, 'read', { project_id, job_id: regen.job_id })).state;
  const decisions = [{ time_point: timePointId(1), value: 'regenerate', job_id: regen.job_id }];
  // the model records the decision in Story Atom: nothing reaches Morpheus, nothing is approved
  const recorded = await sa.call(f.token, 'story_atom_frame_review', { project_id, workspace_id: WS, decisions });
  assert.deepEqual(recorded.recorded, decisions);
  assert.equal(await jobState(), 'prepared');
  // straight to Morpheus without a press (or with a forged one): 403, a flag in Story Atom's bucket, nothing paid
  const bare = await f.mwInternal('/internal/frame_flag', { project_id, workspace_id: WS, decisions });
  assert.equal(bare.status, 403, 'no press: refused');
  const forged = await f.mwInternal('/internal/frame_flag', { project_id, workspace_id: WS, decisions, press_id: 'press_' + 'f'.repeat(32) });
  assert.equal(forged.status, 403, 'a press Story Atom never minted: refused');
  assert.equal(await jobState(), 'prepared');
  assert.ok((await openFlags(sa.store, project_id)).filter(fl => fl.kind === 'press_refused').length >= 2, 'every refusal raised a flag');
  // the person's press: verified, approved at once, run, and the new frame replaces the old one as current
  const pressedFrame = await f.press('story_atom_frame_review', { project_id, workspace_id: WS }, { decisions });
  assert.equal(pressedFrame.result.decisions[0].approved_job_id, regen.job_id, JSON.stringify(pressedFrame));
  assert.equal(await jobState(), 'approved');
  f.remote.state.status = 'in_progress'; await f.queue.tick();
  f.remote.state.status = 'completed'; await f.queue.tick();
  const [newFrame] = await frameOf();
  assert.ok(newFrame && newFrame !== frame.media_id, 'the regenerated frame is current on time point 1');
  assert.equal((await sa.store.get('sa_time_points', { project_id, id: timePointId(1) })).frame_review[WS].value, 'regenerate');

  // 6. Editor: the person changes the Bar (an edit of a node with media) → its three assets and the frame there go stale
  const changed = await sa.call(f.token, 'story_atom_change', { project_id, forms: { locations: [{ node: 'location_bar', expected_version: 1, appearance: 'flooded floor, broken mirror' }] } });
  assert.ok(!changed.error, JSON.stringify(changed));
  const staleSet = async () => (await sa.internal('/internal/stale_set', { project_id, workspace_id: WS }, { user: f.user })).body.items;
  assert.ok((await staleSet()).length >= 4, JSON.stringify(await staleSet()));
  f.ctx = { slots, bar, staleSet };
  await t.test('editor REBASE press → all stale rebuilt', { todo: await rebaseTodo() }, () => rebasePhase(f));
});

// Morpheus' REBASE input must take what Story Atom's press forwards (choices + base_version_snapshot + stale_set_snapshot)
async function rebaseTodo() {
  const flags = await mw('src/core/tools/flags.js');
  const schema = flags.rebasePress || flags.rebaseInput;
  const body = { project_id: 'project_julie', workspace_id: WS, idempotency_key: 'rebase_' + 'a'.repeat(48), rebase: [{ node: 'location_bar', choice: 'rebase' }],
    base_version_snapshot: { location_bar: 2 }, stale_set_snapshot: [{ node: 'location_bar', media_id: null }], press_id: 'press_' + 'a'.repeat(32) };
  const r = schema.safeParse(body);
  return r.success ? false : 'contract mismatch: Morpheus\' rebase input does not take base_version_snapshot / stale_set_snapshot yet (' + r.error.issues.map(i => i.path.join('.') || i.message).join(', ') + ')';
}

async function rebasePhase(f) {
  const { sa, s, project_id } = f, { slots, bar, staleSet } = f.ctx;
  // the model may only record a choice: no rebuild wave in Morpheus
  await sa.call(f.token, 'story_atom_rebase', { project_id, workspace_id: WS, rebase: [{ node: 'location_bar', choice: 'rebase' }] });
  const waves = async () => (await s.db.query("select wave_id, status from public.mwcp_waves where wave='rebuild'")).rows;
  assert.deepEqual(await waves(), []);
  // straight to Morpheus without a press: refused
  const { rebaseBody } = await import('../../service/sa/widgets.mjs');
  const bare = await f.mwInternal('/internal/rebase_choices', await rebaseBody(sa.store, project_id, WS, [{ node: 'location_bar', choice: 'rebase' }]));
  assert.equal(bare.status, 403);
  // the person's REBASE press: verified; every stale item rebuilt in order, approved as it was made
  const pressed = await f.press('story_atom_rebase', { project_id, workspace_id: WS }, { rebase: [{ node: 'location_bar', choice: 'rebase' }] });
  assert.equal(pressed.pressed, 'rebase', JSON.stringify(pressed));
  const wave = pressed.result.rebuild_wave;
  assert.equal(wave.state, 'approved');
  // the same press retried is the same rebuild (same idempotency key), not a second one
  const again = await f.press('story_atom_rebase', { project_id, workspace_id: WS }, { rebase: [{ node: 'location_bar', choice: 'rebase' }] });
  assert.equal(again.result.rebuild_wave?.wave_id, wave.wave_id);
  const full = await s.repo.wave(f.user, 'read', { project_id, wave_id: wave.wave_id });
  let n = 0;
  for (const item of full.items) {
    const role = item.slot === 'location_icon' ? 'icon' : item.route === 'frame_regenerate' || item.slot === 'storyboard' ? 'frame' : 'reference';
    const job = await f.mcp('prepare_provider_job', { project_id, workspace_id: WS, route: item.route, provider: 'higgsfield', tool: item.tool, prompt: 'Rebuild ' + item.node,
      arguments: { params: { ...item.params } }, association: { role, node: item.node, slot: item.slot, workspace_id: WS, ...(role === 'frame' ? { time_point: item.node } : {}) },
      output_key: item.output_key, wave_id: wave.wave_id, item_key: item.key, idempotency_key: 'job-rebuild-' + String(++n).padStart(6, '0') });
    assert.equal(job.state, 'approved');
    f.remote.state.status = 'in_progress'; await f.queue.tick();
    f.remote.state.status = 'completed'; await f.queue.tick();
  }
  // every stale item was rebuilt, except what Morpheus itself reports it has no route for (a frame made by
  // frame_regenerate: a Morpheus-side gap, see BUILD_NOTES); Story Atom keeps those in stale_set, nothing is lost
  const left = (await staleSet()).map(i => i.media_id).sort();
  assert.deepEqual(left, pressed.result.unrouted.map(u => u.media_id).sort(), 'all stale rebuilt, or reported unrouted by Morpheus');
  assert.deepEqual(await slots(), []);
  assert.deepEqual((await bar()).map(l => l.slot).sort(), ['location_draft', 'location_final', 'location_icon']);
  assert.equal((await sa.store.get('sa_nodes', { project_id, id: 'location_bar' })).stale ?? false, false);
}
