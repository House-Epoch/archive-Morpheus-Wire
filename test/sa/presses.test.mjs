// SA-3 shared press contract, Story Atom side: person-only widget actions mint one-time press tokens; Morpheus verifies
// them through /internal/verify_press; model-callable tools only preview or record. Negative: a model tool call can
// never produce a valid press.
import test from 'node:test';
import assert from 'node:assert/strict';
import { startStoryAtom, fakeMorpheus } from '../helpers/sa_server.mjs';
import { createProject } from '../../service/sa/projects.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { linkMedia } from '../../service/sa/media.mjs';
import { openFlags } from '../../service/sa/flags.mjs';
import { payloadHash, verifyPress, mintPress, canonical, PRESS_TTL_MS } from '../../service/sa/presses.mjs';

const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');
const WAVE = 'wave_' + 'a'.repeat(32), HASH = 'b'.repeat(64);
const TICKET = 'story_atom/press_ticket';

async function fixture({ failWith = null } = {}) {
  const mw = await fakeMorpheus({ failWith });
  const sa = await startStoryAtom({ mwUrl: mw.url });
  const nik = await sa.signIn('Nik');
  const { store } = sa;
  const p = await createProject(store, { owner_id: nik.user, name: 'Julie' });
  for (let i = 1; i <= 6; i++) await store.insert('sa_time_points', { project_id: p.id, id: timePointId(i), order: i, text: `moment ${i}`, source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await submitForm(store, { project_id: p.id, kind: 'characters', entries: [{ name: 'Julie', time_points: [timePointId(1), timePointId(2)] }] });
  await submitForm(store, { project_id: p.id, kind: 'goals', entries: [{ name: 'Escape', born_from: ['character_julie'], time_points: [timePointId(2)] }] });
  await submitTimePointForm(store, { project_id: p.id, entries: [{ time_point: timePointId(1), cast: ['character_julie'] }] });
  await createWorkspace(store, { project_id: p.id, name: 'Trailer', output: 'trailer', time_points: [timePointId(1), timePointId(2)] });
  // something built, then the base changes: the REBASE FORM has a row
  await linkMedia(store, { project_id: p.id, link_id: link(1), node: 'character_julie', media_id: media(1), role: 'reference', workspace_id: 'workspace_trailer', time_point: null });
  await linkMedia(store, { project_id: p.id, link_id: link(2), node: 'character_julie', media_id: media(2), role: 'reference', workspace_id: 'workspace_trailer', rebase: true });
  const close = async () => { await sa.close(); await mw.close(); };
  return { sa, mw, nik, project_id: p.id, ws: 'workspace_trailer', close };
}
const presses = sa => sa.store.list('sa_presses');
const verifyBody = (call, extra = {}) => ({ press_id: call.body.press_id, user_id: call.user, project_id: call.body.project_id, workspace_id: call.body.workspace_id,
  payload_hash: payloadHash(call.body), ...extra });

test('APPROVE: the preview carries a widget ticket in _meta only; the press mints a press token Morpheus verifies once', async () => {
  const f = await fixture();
  try {
    const args = { project_id: f.project_id, workspace_id: f.ws, wave_id: WAVE, manifest_hash: HASH, expected_version: 2, estimate_credits: 40 };
    const preview = await f.sa.tool(f.nik.token, 'story_atom_approve', args);
    const ticket = preview._meta?.[TICKET];
    assert.ok(ticket, 'the widget gets a ticket');
    // the model reads content + structuredContent: the ticket is in neither
    assert.ok(!JSON.stringify(preview.content).includes(ticket) && !JSON.stringify(preview.structuredContent).includes(ticket));
    assert.equal(preview.structuredContent.widget, 'approve');
    assert.equal(f.mw.calls.length, 0, 'a preview hands nothing to Morpheus');
    assert.equal((await presses(f.sa)).length, 0, 'a preview mints no press');

    const r = await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { wave_id: WAVE, manifest_hash: HASH, expected_version: 2 } });
    assert.equal(r.pressed, 'approve');
    assert.equal(r.press_id, undefined, 'the press id is never shown back');
    const c = f.mw.calls[0];
    assert.deepEqual([c.path, c.user], ['/internal/approve', f.nik.user]);
    assert.match(c.body.press_id, /^press_[0-9a-f]{32}$/);
    assert.deepEqual(Object.keys(c.body).sort(), ['expected_version', 'manifest_hash', 'press_id', 'project_id', 'wave_id', 'workspace_id']);
    const [row] = await presses(f.sa);
    assert.deepEqual([row.id, row.user_id, row.project_id, row.workspace_id, row.action, row.payload_hash, row.used_at],
      [c.body.press_id, f.nik.user, f.project_id, f.ws, 'approve', payloadHash(c.body), null]);
    assert.ok(Math.abs(Date.parse(row.expires_at) - Date.now() - PRESS_TTL_MS) < 5000, 'expires in 10 minutes');

    // Morpheus: verify_press (SERVICE_TOKEN + X-User-Id) → valid once, then used
    const v = verifyBody(c, { action: 'approve' });
    assert.deepEqual((await f.sa.internal('/internal/verify_press', v, { user: f.nik.user })).body.valid, true);
    assert.deepEqual((await f.sa.internal('/internal/verify_press', v, { user: f.nik.user })).body, { valid: false, reason: 'used' });
    assert.ok((await presses(f.sa))[0].used_at);
  } finally { await f.close(); }
});

test('verify_press refuses an unknown id, another user, another action / project / workspace, a changed payload, an expired press', async () => {
  const f = await fixture();
  try {
    const ticket = (await f.sa.tool(f.nik.token, 'story_atom_approve', { project_id: f.project_id, workspace_id: f.ws, wave_id: WAVE, manifest_hash: HASH, expected_version: 1 }))._meta[TICKET];
    await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { wave_id: WAVE, manifest_hash: HASH, expected_version: 1 } });
    const v = verifyBody(f.mw.calls[0], { action: 'approve' });
    const ask = (body, user = f.nik.user) => f.sa.internal('/internal/verify_press', body, { user }).then(r => r.body);
    const eve = await f.sa.signIn('Eve');
    assert.deepEqual(await ask({ ...v, press_id: 'press_' + '0'.repeat(32) }), { valid: false, reason: 'unknown' });
    assert.deepEqual(await ask({ ...v, press_id: 'approve_please' }), { valid: false, reason: 'unknown' });
    assert.deepEqual(await ask({ ...v, user_id: eve.user }, eve.user), { valid: false, reason: 'mismatch' });
    assert.deepEqual(await ask(v, eve.user), { valid: false, reason: 'mismatch' }, 'X-User-Id must be the press owner');
    assert.deepEqual(await ask({ ...v, action: 'rebase' }), { valid: false, reason: 'mismatch' });
    assert.deepEqual(await ask({ ...v, workspace_id: 'workspace_other' }), { valid: false, reason: 'mismatch' });
    assert.deepEqual(await ask({ ...v, project_id: 'project_other' }), { valid: false, reason: 'mismatch' });
    assert.deepEqual(await ask({ ...v, payload_hash: payloadHash({ ...f.mw.calls[0].body, expected_version: 9 }) }), { valid: false, reason: 'mismatch' });
    assert.equal((await f.sa.internal('/internal/verify_press', v, { user: f.nik.user, token: 'wrong' })).status, 401);
    // a mismatch does not burn the press: the right answer still verifies once
    assert.equal((await ask(v)).valid, true);
    // expired
    const old = await mintPress(f.sa.store, { user_id: f.nik.user, project_id: f.project_id, workspace_id: f.ws, action: 'approve', payload_hash: HASH, now: Date.now() - PRESS_TTL_MS - 1 });
    assert.deepEqual(await verifyPress(f.sa.store, { press_id: old.id, user_id: f.nik.user, project_id: f.project_id, workspace_id: f.ws, action: 'approve', payload_hash: HASH }), { valid: false, reason: 'expired' });
  } finally { await f.close(); }
});

test('a press is single use under a race: two verifies at once, exactly one is valid', async () => {
  const f = await fixture();
  try {
    const p = await mintPress(f.sa.store, { user_id: f.nik.user, project_id: f.project_id, workspace_id: f.ws, action: 'rebase', payload_hash: HASH });
    const v = { press_id: p.id, user_id: f.nik.user, project_id: f.project_id, workspace_id: f.ws, action: 'rebase', payload_hash: HASH };
    const out = await Promise.all([1, 2, 3].map(() => f.sa.internal('/internal/verify_press', v, { user: f.nik.user })));
    assert.equal(out.filter(r => r.body.valid).length, 1);
  } finally { await f.close(); }
});

test('NEGATIVE: no model tool call can produce a valid press', async () => {
  const f = await fixture();
  try {
    const { tools } = await f.sa.mcp(f.nik.token, 'tools/list', {});
    const pressTool = tools.find(t => t.name === 'story_atom_press');
    assert.deepEqual(pressTool._meta.ui.visibility, ['app'], 'hidden from the model (MCP Apps)');
    assert.equal(pressTool._meta['openai/visibility'], 'private', 'hidden from the model (ChatGPT)');
    // every model-visible tool that touches a paid action only previews / records
    const model = tools.filter(t => !(t._meta?.ui?.visibility || []).length || t._meta.ui.visibility.includes('model'));
    assert.ok(!model.some(t => t.name === 'story_atom_press'));
    const rebase = [{ node: 'character_julie', choice: 'rebase' }];
    const recorded = await f.sa.tool(f.nik.token, 'story_atom_rebase', { project_id: f.project_id, workspace_id: f.ws, rebase });
    assert.deepEqual(recorded.structuredContent.recorded, rebase);
    await f.sa.tool(f.nik.token, 'story_atom_frame_review', { project_id: f.project_id, workspace_id: f.ws, decisions: [{ time_point: timePointId(1), value: 'regenerate' }] });
    await f.sa.tool(f.nik.token, 'story_atom_approve', { project_id: f.project_id, workspace_id: f.ws, wave_id: WAVE, manifest_hash: HASH, expected_version: 1 });
    assert.equal(f.mw.calls.length, 0, 'nothing reached Morpheus');
    assert.equal((await presses(f.sa)).length, 0, 'no press was minted');
    assert.deepEqual((await f.sa.store.get('sa_workspaces', { project_id: f.project_id, id: f.ws })).press_drafts.rebase.choices, rebase, 'the choice is recorded for the form');

    // a model that calls the press tool anyway (a host that ignored visibility) has no ticket: everything it can see fails
    const seen = JSON.stringify([recorded.content, recorded.structuredContent]);
    const attempts = [{}, { ticket: '' }, { ticket: 'forged.ticket' }, { ticket: seen.slice(0, 200) }, { ticket: 'x', payload: { rebase } }];
    for (const a of attempts) {
      const r = await f.sa.call(f.nik.token, 'story_atom_press', a);
      assert.equal(r.error?.code, 'PRESS_NOT_FROM_WIDGET', JSON.stringify(a));
    }
    // a ticket shown to one person's widget does not work for anyone else
    const eve = await f.sa.signIn('Eve');
    assert.equal((await f.sa.call(eve.token, 'story_atom_press', { ticket: recorded._meta[TICKET], payload: { rebase } })).error.code, 'PRESS_NOT_FROM_WIDGET');
    // a tampered ticket (other action) fails
    const t = recorded._meta[TICKET], [body, sig] = t.split('.');
    const forged = Buffer.from(JSON.stringify({ ...JSON.parse(Buffer.from(body, 'base64url')), a: 'approve' })).toString('base64url') + '.' + sig;
    assert.equal((await f.sa.call(f.nik.token, 'story_atom_press', { ticket: forged, payload: { wave_id: WAVE, manifest_hash: HASH, expected_version: 1 } })).error.code, 'PRESS_NOT_FROM_WIDGET');
    assert.equal(f.mw.calls.length, 0);
    assert.equal((await presses(f.sa)).length, 0);
    // and the Morpheus client itself refuses to forward anything without a press
    const { morpheusClient } = await import('../../service/sa/morpheus.mjs');
    const client = morpheusClient({ url: f.mw.url, serviceToken: 'test-service-token-0123456789abcdef0123456789' });
    await assert.rejects(client.approve(f.nik.user, { wave_id: WAVE, manifest_hash: HASH, expected_version: 1 }), /PRESS_REQUIRED/);
    assert.equal(f.mw.calls.length, 0);
  } finally { await f.close(); }
});

test('REBASE press: forwards choices + base_version_snapshot + stale_set_snapshot; same state = same key, a new edit = a new key', async () => {
  const f = await fixture();
  try {
    const form = await f.sa.tool(f.nik.token, 'story_atom_rebase', { project_id: f.project_id, workspace_id: f.ws });
    assert.equal(form.structuredContent.form, 'rebase_form');
    const ticket = form._meta[TICKET];
    const rebase = [{ node: 'character_julie', choice: 'rebase' }];
    await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { rebase } });
    const c = f.mw.calls[0];
    assert.equal(c.path, '/internal/rebase_choices');
    assert.deepEqual(Object.keys(c.body).sort(), ['base_version_snapshot', 'idempotency_key', 'press_id', 'project_id', 'rebase', 'stale_set_snapshot', 'workspace_id']);
    assert.deepEqual(c.body.rebase, rebase);
    assert.deepEqual(c.body.base_version_snapshot, { character_julie: 1 });
    assert.ok(c.body.stale_set_snapshot.length >= 1 && c.body.stale_set_snapshot.every(i => typeof i.node === 'string' && 'media_id' in i));
    assert.match(c.body.idempotency_key, /^rebase_[0-9a-f]{48}$/);
    // the same press retried: a new press token, the same idempotency key
    await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { rebase } });
    assert.notEqual(f.mw.calls[1].body.press_id, c.body.press_id);
    assert.equal(f.mw.calls[1].body.idempotency_key, c.body.idempotency_key);
    // a new edit (new version of the base) → a new key, even with identical choices
    await submitForm(f.sa.store, { project_id: f.project_id, kind: 'characters', entries: [{ node: 'character_julie', expected_version: 1, appearance: 'short red hair' }] });
    await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { rebase } });
    assert.deepEqual(f.mw.calls[2].body.base_version_snapshot, { character_julie: 2 });
    assert.notEqual(f.mw.calls[2].body.idempotency_key, c.body.idempotency_key);
    // the press hash binds the whole forwarded body (snapshots included)
    const rows = await presses(f.sa);
    assert.ok(f.mw.calls.every(call => rows.find(r => r.id === call.body.press_id).payload_hash === payloadHash(call.body)));
    // bad choices are refused before any press is minted
    assert.equal((await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { rebase: [{ node: 'character_julie', choice: 'maybe' }] } })).error.code, 'INVALID_REBASE_CHOICES');
    assert.equal((await presses(f.sa)).length, 3);
  } finally { await f.close(); }
});

test('FRAME REVIEW press: CONFIRM DECISIONS forwards the decisions with a frame_regenerate press', async () => {
  const f = await fixture();
  try {
    const job = 'job_' + 'c'.repeat(32);
    const ticket = (await f.sa.tool(f.nik.token, 'story_atom_frame_review', { project_id: f.project_id, workspace_id: f.ws }))._meta[TICKET];
    const decisions = [{ time_point: timePointId(1), value: 'regenerate', job_id: job }, { time_point: timePointId(2), value: 'keep' }];
    const r = await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { decisions } });
    assert.equal(r.pressed, 'frame_regenerate');
    const c = f.mw.calls[0];
    assert.deepEqual([c.path, c.body.decisions], ['/internal/frame_flag', decisions]);
    assert.equal((await f.sa.internal('/internal/verify_press', verifyBody(c, { action: 'frame_regenerate' }), { user: f.nik.user })).body.valid, true);
    // a time point outside the workspace is refused
    assert.equal((await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { decisions: [{ time_point: timePointId(5), value: 'regenerate' }] } })).error.code, 'TIME_POINT_NOT_IN_WORKSPACE');
  } finally { await f.close(); }
});

test('Morpheus unreachable on a press: a press_failed flag, nothing paid, the person presses again', async () => {
  const f = await fixture({ failWith: 503 });
  try {
    const ticket = (await f.sa.tool(f.nik.token, 'story_atom_rebase', { project_id: f.project_id, workspace_id: f.ws }))._meta[TICKET];
    const r = await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { rebase: [{ node: 'character_julie', choice: 'keep_old' }] } });
    assert.equal(r.error.code, 'MORPHEUS_UNAVAILABLE');
    assert.ok((await openFlags(f.sa.store, f.project_id)).some(fl => fl.kind === 'press_failed' && /nothing was paid/.test(fl.message)));
  } finally { await f.close(); }
});

test('payload_hash is sha256 of the canonical body without press_id (keys sorted at every depth)', () => {
  assert.equal(canonical({ b: 1, a: [{ d: 2, c: null }] }), '{"a":[{"c":null,"d":2}],"b":1}');
  assert.equal(payloadHash({ b: 1, a: 2, press_id: 'press_x' }), payloadHash({ a: 2, b: 1 }));
  assert.match(payloadHash({}), /^[0-9a-f]{64}$/);
});

test('Morpheus refuses a press (4xx): MORPHEUS_REJECTED with a plain message, a press_failed flag', async () => {
  const f = await fixture({ failWith: 403 });
  try {
    const ticket = (await f.sa.tool(f.nik.token, 'story_atom_approve', { project_id: f.project_id, workspace_id: f.ws, wave_id: WAVE, manifest_hash: HASH, expected_version: 1 }))._meta[TICKET];
    const r = await f.sa.call(f.nik.token, 'story_atom_press', { ticket, payload: { wave_id: WAVE, manifest_hash: HASH, expected_version: 1 } });
    assert.deepEqual([r.error.code, r.error.stage], ['MORPHEUS_REJECTED', 'handoff']);
    assert.match(r.text, /refused this handoff.*Read saved approval\/job state/);
    assert.ok((await openFlags(f.sa.store, f.project_id)).some(fl => fl.kind === 'press_failed'));
  } finally { await f.close(); }
});
