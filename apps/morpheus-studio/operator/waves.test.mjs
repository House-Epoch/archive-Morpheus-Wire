import test from 'node:test';
import assert from 'node:assert/strict';
import { createWaveApprovals } from './waves.mjs';

const PROJECT = 'project_abc123';
const WS = 'ws_main';
const WAVE = 'wave_' + 'a1'.repeat(16);
const HASH = 'f0'.repeat(32);
const TICKET = 'TICKET-secret-xyz-123';
const body = { project_id: PROJECT, workspace_id: WS, wave_id: WAVE };
const A = { id: 'alice' };
const B = { id: 'bob' };

function setup({ press, estimate = 6 } = {}) {
  const calls = [];
  const saved = { project_id: PROJECT, workspace_id: WS, wave_id: WAVE, project_name: 'P', workspace_name: 'W', manifest_hash: HASH, version: 3,
    state: 'pending_approval', estimate_credits: estimate, title: 'Storyboards', items: [{ label: 'one', credits: 3 }, { label: 'two', credits: 3 }] };
  let clock = 1_000_000;
  const ttl = 60_000;
  const call = async (person, name, args) => {
    calls.push({ person: person.id, name, args });
    if (name === 'get_approval_state') return { structuredContent: { ...saved } };
    if (name === 'story_atom_approve') {
      return { structuredContent: {}, _meta: { 'story_atom/press_ticket': TICKET,
        'story_atom/approval': { manifest_hash: args.manifest_hash, expected_version: args.expected_version, ticket_expires_at: new Date(clock + ttl).toISOString() } } };
    }
    if (name === 'story_atom_press') {
      await new Promise(r => setImmediate(r));
      if (press) return press(saved);
      saved.state = 'approved';
      return { structuredContent: { ok: true } };
    }
    throw new Error('unexpected ' + name);
  };
  const waves = createWaveApprovals({ call, now: () => clock });
  const count = name => calls.filter(c => c.name === name).length;
  return { waves, calls, saved, count, advance: ms => { clock += ms; } };
}

test('preview returns a view with can_approve and never the ticket', async () => {
  const t = setup();
  const v = await t.waves.preview(A, body);
  assert.equal(v.can_approve, true);
  assert.equal(v.estimate_credits, 6);
  assert.equal(v.items.length, 2);
  assert.ok(!JSON.stringify(v).includes(TICKET));
  const a = t.calls.find(c => c.name === 'story_atom_approve').args;
  assert.deepEqual(a, { ...body, manifest_hash: HASH, expected_version: 3, estimate_credits: 6, payer: 'wallet' });
  assert.equal(t.waves.heldCount(), 1);
  t.waves.close();
});

test('approve presses exactly once with the held ticket, then re-reads', async () => {
  const t = setup();
  await t.waves.preview(A, body);
  const v = await t.waves.approve(A, body);
  assert.equal(v.outcome, 'approved');
  assert.equal(t.count('story_atom_press'), 1);
  const press = t.calls.find(c => c.name === 'story_atom_press');
  assert.deepEqual(press.args, { ticket: TICKET, payload: { wave_id: WAVE, manifest_hash: HASH, expected_version: 3 } });
  assert.equal(t.calls.at(-1).name, 'get_approval_state');
  assert.ok(!JSON.stringify(v).includes(TICKET));
  assert.equal(t.waves.heldCount(), 0);
  t.waves.close();
});

test('approve without preview is 409 preview_expired and does not press', async () => {
  const t = setup();
  await assert.rejects(t.waves.approve(A, body), e => e.status === 409 && e.message === 'preview_expired');
  assert.equal(t.count('story_atom_press'), 0);
  t.waves.close();
});

test('invalid input is 400', async () => {
  const t = setup();
  await assert.rejects(t.waves.preview(A, { ...body, wave_id: 'wave_x' }), e => e.status === 400 && e.message === 'invalid_request');
  await assert.rejects(t.waves.approve(A, { ...body, project_id: 'nope' }), e => e.status === 400);
  await assert.rejects(t.waves.preview(A, { ...body, workspace_id: '' }), e => e.status === 400);
  t.waves.close();
});

test('stale: version changed after preview -> outcome stale, no press', async () => {
  const t = setup();
  await t.waves.preview(A, body);
  t.saved.version = 4;
  const v = await t.waves.approve(A, body);
  assert.equal(v.outcome, 'stale');
  assert.equal(t.count('story_atom_press'), 0);
  assert.equal(t.waves.heldCount(), 0);
  t.waves.close();
});

test('double click: two concurrent approves press once', async () => {
  const t = setup();
  await t.waves.preview(A, body);
  const [x, y] = await Promise.all([t.waves.approve(A, body), t.waves.approve(A, body)]);
  assert.equal(t.count('story_atom_press'), 1);
  assert.ok([x.outcome, y.outcome].includes('approved'));
  t.waves.close();
});

test('press network error: no retry, outcome from re-read is unconfirmed while pending', async () => {
  const t = setup({ press: () => { throw new Error('ECONNRESET'); } });
  await t.waves.preview(A, body);
  const v = await t.waves.approve(A, body);
  assert.equal(v.outcome, 'unconfirmed');
  assert.equal(t.count('story_atom_press'), 1);
  assert.equal(v.can_approve, false);
  const again = await t.waves.approve(A, body);
  assert.equal(again.outcome, 'unconfirmed');
  assert.equal(t.count('story_atom_press'), 1);
  t.waves.close();
});

test('press network error but saved state approved -> approved', async () => {
  const t = setup({ press: s => { s.state = 'approved'; throw new Error('timeout'); } });
  await t.waves.preview(A, body);
  assert.equal((await t.waves.approve(A, body)).outcome, 'approved');
  assert.equal(t.count('story_atom_press'), 1);
  t.waves.close();
});

test('PRESS_NOT_FROM_WIDGET -> 409 preview_expired and the ticket is dropped', async () => {
  const t = setup({ press: () => ({ isError: true, structuredContent: { code: 'PRESS_NOT_FROM_WIDGET' }, content: [{ type: 'text', text: 'no' }] }) });
  await t.waves.preview(A, body);
  await assert.rejects(t.waves.approve(A, body), e => e.status === 409 && e.message === 'preview_expired');
  assert.equal(t.waves.heldCount(), 0);
  assert.equal(t.count('story_atom_press'), 1);
  t.waves.close();
});

test("another person cannot use the first person's ticket", async () => {
  const t = setup();
  await t.waves.preview(A, body);
  await assert.rejects(t.waves.approve(B, body), e => e.status === 409);
  assert.equal(t.count('story_atom_press'), 0);
  t.waves.close();
});

test('expired ticket -> 409', async () => {
  const t = setup();
  await t.waves.preview(A, body);
  t.advance(61_000);
  await assert.rejects(t.waves.approve(A, body), e => e.status === 409 && e.message === 'preview_expired');
  assert.equal(t.count('story_atom_press'), 0);
  t.waves.close();
});

test('context mismatch from the service is 502', async () => {
  const calls = [];
  const waves = createWaveApprovals({ call: async (p, n, a) => { calls.push(n); return { structuredContent: { project_id: PROJECT, workspace_id: WS, wave_id: 'wave_' + 'b2'.repeat(16) } }; } });
  await assert.rejects(waves.preview(A, body), e => e.status === 502 && e.message === 'approval_context_mismatch');
  waves.close();
});

test('missing ticket in preview is 502 preview_unavailable', async () => {
  const t = setup();
  const waves = createWaveApprovals({ call: async (p, n, a) => n === 'story_atom_approve' ? { structuredContent: {} } : t.waves && { structuredContent: { ...t.saved } } });
  await assert.rejects(waves.preview(A, body), e => e.status === 502 && e.message === 'preview_unavailable');
  waves.close(); t.waves.close();
});

test('not pending: preview has can_approve false and mints nothing', async () => {
  const t = setup();
  t.saved.state = 'approved';
  const v = await t.waves.preview(A, body);
  assert.equal(v.can_approve, false);
  assert.equal(t.count('story_atom_approve'), 0);
  t.waves.close();
});

test('preview carries an item\'s frozen video prompt (text only, capped) and leaves it out when absent', async () => {
  const t = setup();
  t.saved.items = [{ label: 'clip', credits: 3, video_prompt: { text: 'x'.repeat(5000), basis: 'b', model: 'm' } }, { label: 'plain', credits: 3 }, { label: 'str', credits: 2, video_prompt: 'from Story Atom' }, { label: 'odd', credits: 1, video_prompt: { text: 7 } }];
  const v = await t.waves.preview(A, body);
  assert.equal(v.items[0].video_prompt.length, 2400);
  assert.deepEqual(Object.keys(v.items[0]), ['label', 'credits', 'video_prompt']);
  assert.deepEqual(v.items[1], { label: 'plain', credits: 3 });
  assert.deepEqual(v.items[2], { label: 'str', credits: 2, video_prompt: 'from Story Atom' }, 'a string from Story Atom is kept');
  assert.deepEqual(v.items[3], { label: 'odd', credits: 1 });
  assert.ok(!JSON.stringify(v).includes('basis'));
  t.waves.close();
});

test('an unpriced pending wave (no estimate) can be previewed and approved: no price stop', async () => {
  const t = setup({ estimate: null });
  const v = await t.waves.preview(A, body);
  assert.equal(v.can_approve, true);
  assert.equal(v.estimate_credits, null);
  assert.equal(t.calls.find(c => c.name === 'story_atom_approve').args.estimate_credits, null);
  const out = await t.waves.approve(A, body);
  assert.equal(out.outcome, 'approved');
  assert.equal(t.count('story_atom_press'), 1);
  t.waves.close();
});

test('run: previews then presses once at once, with no approval call from the model; the ticket is never returned', async () => {
  const t = setup({ estimate: null });
  const out = await t.waves.run(A, body);
  assert.equal(out.outcome, 'approved');
  assert.equal(out.can_approve, false);
  assert.equal(out.estimate_credits, null);
  assert.equal(t.count('story_atom_press'), 1);
  assert.equal(t.count('story_atom_approve'), 1);
  assert.ok(!JSON.stringify(out).includes(TICKET));
  t.waves.close();
});

test('run: a priced wave runs the same way, and cost is returned as information', async () => {
  const t = setup({ estimate: 6 });
  const out = await t.waves.run(A, body);
  assert.equal(out.outcome, 'approved');
  assert.equal(out.estimate_credits, 6);
  assert.equal(t.count('story_atom_press'), 1);
  t.waves.close();
});

test('run: a wave that is not pending presses nothing and says not_pending', async () => {
  const t = setup({ estimate: null });
  t.saved.state = 'approved';
  const out = await t.waves.run(A, body);
  assert.equal(out.outcome, 'not_pending');
  assert.equal(t.count('story_atom_approve'), 0);
  assert.equal(t.count('story_atom_press'), 0);
  t.waves.close();
});
