// Approval host security (live, scratch engine): the widget's /sdk-tool only works inside a per-modal session, from the UI's origin,
// for the bound wave. Needs a running scratch engine with ONE pending_approval wave:
//   APPROVAL_ENGINE=http://127.0.0.1:7724 APPROVAL_PROJECT=<id> node --test engine/test/approval-security.test.mjs
// The test spends (revokes) sessions but approves nothing: the wave stays pending. Secrets and tickets are never printed.
import test from 'node:test';
import assert from 'node:assert/strict';

const ENGINE = process.env.APPROVAL_ENGINE || 'http://127.0.0.1:7724', PROJECT = process.env.APPROVAL_PROJECT || 'p5-secure-scratch';
const UI = new URL(ENGINE).origin;   // the engine's own origin is on its allowlist
const base = `${ENGINE}/api/projects/${PROJECT}`;
const live = await fetch(ENGINE + '/api/health').then(r => r.ok, () => false);
const TK = 'story_atom/press_ticket';

async function post(path, body, { origin = UI, session, noOrigin = false } = {}) {
  const headers = { 'content-type': 'application/json', ...(noOrigin ? {} : { origin }), ...(session ? { 'x-widget-session': session } : {}) };
  const r = await fetch(base + path, { method: 'POST', headers, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
}
async function openModal() {
  const { approvals } = await (await fetch(base + '/approvals')).json();
  assert.ok(approvals.length, 'a pending wave is required');
  const w = approvals[0];
  const p = await post('/approvals/preview', { wave_id: w.wave_id, workspace_id: w.workspace_id });
  assert.equal(p.status, 200);
  const { widget_session: session, _meta } = p.body;
  assert.match(session, /^[0-9a-f]{64}$/);
  return { w, session, ticket: _meta[TK], project_id: p.body.project_id ?? _meta['story_atom/approval']?.project_id };
}
const stateArgs = m => ({ project_id: m.project_id, workspace_id: m.w.workspace_id, wave_id: m.w.wave_id });
const get = (m, over = {}) => post('/sdk-tool', { name: 'get_approval_state', arguments: { ...stateArgs(m), ...over } }, { session: m.session });
const press = (m, ticket, payload) => post('/sdk-tool', { name: 'story_atom_press', arguments: { ticket, payload } }, { session: m.session });

test('approval security', { skip: !live && 'no scratch engine running' }, async t => {
  await t.test('no X-Widget-Session header -> 403', async () => {
    const m = await openModal();
    assert.equal((await post('/sdk-tool', { name: 'get_approval_state', arguments: stateArgs(m) })).status, 403);
  });
  await t.test('Origin null -> 403 on /sdk-tool, /approvals/preview and /approvals/close', async () => {
    const m = await openModal();
    assert.equal((await post('/sdk-tool', { name: 'get_approval_state', arguments: stateArgs(m) }, { origin: 'null', session: m.session })).status, 403);
    assert.equal((await post('/approvals/preview', { wave_id: m.w.wave_id, workspace_id: m.w.workspace_id }, { origin: 'null' })).status, 403);
    assert.equal((await post('/approvals/close', { session: m.session }, { origin: 'null' })).status, 403);
  });
  await t.test('missing Origin -> 403', async () => {
    const m = await openModal();
    assert.equal((await post('/sdk-tool', { name: 'get_approval_state', arguments: stateArgs(m) }, { noOrigin: true, session: m.session })).status, 403);
    assert.equal((await post('/approvals/preview', { wave_id: m.w.wave_id, workspace_id: m.w.workspace_id }, { noOrigin: true })).status, 403);
  });
  await t.test('foreign localhost origin -> 403', async () => {
    const m = await openModal();
    assert.equal((await post('/sdk-tool', { name: 'get_approval_state', arguments: stateArgs(m) }, { origin: 'http://127.0.0.1:9', session: m.session })).status, 403);
  });
  await t.test('right session, different wave_id -> 403 (read and press)', async () => {
    const m = await openModal();
    const other = 'wave_' + '0'.repeat(32);
    assert.equal((await get(m, { wave_id: other })).status, 403);
    assert.equal((await press(m, m.ticket, { wave_id: other, manifest_hash: 'x', expected_version: 1 })).status, 403);
  });
  await t.test('wrong ticket on a press -> 403 and does not spend the session', async () => {
    const m = await openModal();
    assert.equal((await press(m, 'not-the-ticket', { wave_id: m.w.wave_id })).status, 403);
    assert.equal((await get(m)).status, 200);
  });
  await t.test('tool not allowlisted -> 403', async () => {
    const m = await openModal();
    for (const name of ['open_workspace', 'story_atom_frame_review', 'story_atom_start', 'list_media'])
      assert.equal((await post('/sdk-tool', { name, arguments: stateArgs(m) }, { session: m.session })).status, 403, name);
  });
  await t.test('correct session + origin: get_approval_state is forwarded; story_atom_approve refresh works repeatedly and rebinds the ticket', async () => {
    const m = await openModal();
    const g = await get(m);
    assert.equal(g.status, 200);
    assert.ok(g.body.structuredContent || g.body.content);
    const a = { name: 'story_atom_approve', arguments: { ...stateArgs(m), manifest_hash: m.w.manifest_hash, expected_version: m.w.version, estimate_credits: m.w.estimate_credits } };
    const r1 = await post('/sdk-tool', a, { session: m.session }), r2 = await post('/sdk-tool', a, { session: m.session });
    assert.equal(r1.status, 200); assert.equal(r2.status, 200);
    assert.equal((await get(m)).status, 200);
    const fresh = r2.body._meta?.[TK];
    assert.ok(fresh, 'a refresh returns a ticket');
    if (fresh !== m.ticket) assert.equal((await press(m, m.ticket, { wave_id: m.w.wave_id })).status, 403, 'the old ticket no longer matches');
  });
  await t.test('second use after a press -> 403 (a press spends the session, whatever its outcome)', async () => {
    const m = await openModal();
    // right ticket and wave, malformed manifest_hash: Story Atom refuses it before anything is minted or paid
    const p = await press(m, m.ticket, { wave_id: m.w.wave_id, manifest_hash: 'x', expected_version: 1 });
    assert.notEqual(p.status, 403, 'the press reached the bridge (which refused the bad hash)');
    assert.equal((await press(m, m.ticket, { wave_id: m.w.wave_id, manifest_hash: 'x', expected_version: 1 })).status, 403, 'second press');
    const a = { name: 'story_atom_approve', arguments: { ...stateArgs(m), manifest_hash: m.w.manifest_hash, expected_version: m.w.version, estimate_credits: m.w.estimate_credits } };
    assert.equal((await post('/sdk-tool', a, { session: m.session })).status, 403, 'approve refresh after a press');
    assert.equal((await get(m)).status, 200, 'read-only state read still answers (the widget confirms delivery with it)');
    assert.equal((await get(m, { wave_id: 'wave_' + '1'.repeat(32) })).status, 403);
    assert.equal((await post('/approvals/close', { session: m.session })).status, 200);
    assert.equal((await get(m)).status, 403, 'closed');
  });
  await t.test('close revokes the session', async () => {
    const m = await openModal();
    assert.equal((await get(m)).status, 200);
    assert.equal((await post('/approvals/close', { session: m.session })).status, 200);
    assert.equal((await get(m)).status, 403);
  });
  await t.test('a new modal revokes the previous one (one live session per project)', async () => {
    const a = await openModal(), b = await openModal();
    assert.equal((await get(a)).status, 403);
    assert.equal((await get(b)).status, 200);
  });
  await t.test('a guessed secret or wrong length is refused', async () => {
    const m = await openModal();
    assert.equal((await post('/sdk-tool', { name: 'get_approval_state', arguments: stateArgs(m) }, { session: 'a'.repeat(64) })).status, 403);
    assert.equal((await post('/sdk-tool', { name: 'get_approval_state', arguments: stateArgs(m) }, { session: 'short' })).status, 403);
  });
});
