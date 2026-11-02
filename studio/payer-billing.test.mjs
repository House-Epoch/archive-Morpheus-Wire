import './test-fast-image-gate.mjs';   // first: no real 10 s image spacing in tests
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { CAST_EDIT, createImages, jobRouteFrom, makeJobPress } from './images.mjs';
import { higgsfieldAccount, higgsfieldClient, payerRoute } from './higgsfield.mjs';
import { createWaveApprovals } from './waves.mjs';

const KEY = 'id:secret-studio-key';
const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]);
const JOB = 'job_' + 'b2'.repeat(16);
const MEDIA = 'media_' + 'c3'.repeat(16);
const ROUTE = { route: 'studio_image', tool: 'generate_image' };
const CARD_HASH = 'a7'.repeat(32);
const json = body => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });

/** Stub fetch for the business-key flare, its status and the image download; records every call. */
function stubFetch() {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url: String(url), headers: init.headers || {} });
    if (String(url).endsWith('marketing-studio/image/flare')) return json({ request_id: '123e4567-e89b-12d3-a456-426614174000' });
    if (String(url).includes('/requests/')) return json({ status: 'completed', images: [{ url: 'https://cdn.example/out.png' }] });
    if (String(url) === 'https://cdn.example/out.png') return new Response(PNG, { status: 200, headers: { 'content-type': 'image/png' } });
    throw new Error('unexpected ' + url);
  };
  return { calls, fetchImpl, submits: () => calls.filter(c => c.url.endsWith('marketing-studio/image/flare')) };
}

/**
 * Morpheus Wire's provider job tools on the person's grant, as the Studio calls them: mw(person, name, args) -> raw tool result.
 *   prepareError / executeError: a coded error result (refused before anything is claimed or submitted).
 *   end: the job's state once collected: 'ingested' (stored media), 'provider_failed', or 'needs_reconciliation'.
 * Records every call with its person, tool name and arguments.
 */
function stubMw({ prepareError = null, executeError = null, end = 'ingested' } = {}) {
  const calls = [];
  const ok = data => ({ structuredContent: data });
  const coded = code => ({ isError: true, structuredContent: { code }, content: [{ type: 'text', text: code }] });
  const mw = async (person, name, args) => {
    calls.push({ person, name, args });
    if (name === 'prepare_provider_job') return prepareError ? coded(prepareError) : ok({ job_id: JOB, version: 4, state: 'prepared', manifest_hash: CARD_HASH, estimate_credits: 0.5 });
    if (name === 'execute_provider_job') return executeError ? coded(executeError) : ok({ job_id: JOB, version: 6, state: 'response_received' });
    if (name === 'collect_provider_job') return ok(end === 'ingested' ? { job_id: JOB, version: 6, state: 'ingested', media: [{ media_id: MEDIA }] } : { job_id: JOB, state: end });
    if (name === 'read_provider_job') return ok({ job_id: JOB, state: end });
    if (name === 'cancel_provider_job') return ok({ job_id: JOB, state: 'cancelled' });
    if (name === 'get_media_delivery') return { structuredContent: {}, _meta: { delivery_url: 'https://cdn.example/out.png' } };
    throw new Error('unexpected ' + name);
  };
  return { mw, calls, names: () => calls.map(c => c.name), count: name => calls.filter(c => c.name === name).length };
}

function fakeWallet() {
  const calls = { hold: [], settle: [], release: [] };
  return {
    calls,
    async hold(user, amount, ref) { calls.hold.push({ user, amount, ref }); return { hold_id: 'hold_' + calls.hold.length, amount }; },
    async settle(user, hold_id, actual) { calls.settle.push({ user, hold_id, actual }); return { debited: actual, returned: 5 - actual }; },
    async release(user, hold_id) { calls.release.push({ user, hold_id }); return { returned: 5 }; },
    async summary() { return { balance: 0, available: 0, held: 0, entries: [] }; },
  };
}

const base = { project_id: 'project_one', prompt: 'a red fox' };
const noSleep = async () => {};

/**
 * usable: whether the chosen account can serve this person (the business key set for the wallet; the person connected for
 * Higgsfield). The business-key client runs on the same fetch stub, so any call it makes shows up in stub.calls.
 */
async function imagesWith({ dir, stub, wallet, payer, usable = true, mwStub = stubMw(), jobRoute = ROUTE, pressStub = null, press = undefined }) {
  const higgsfield = higgsfieldClient({ key: KEY, fetchImpl: stub.fetchImpl });
  const state = { payer, usable, seen: [] };
  const payerOf = async (user, person) => { state.seen.push({ user, person }); return { payer: state.payer, usable: state.usable }; };
  const pressed = pressStub || stubPress({ mw: mwStub });
  const notes = [];
  const images = createImages({ dir, wallet, higgsfield, mw: mwStub.mw, jobRoute, press: press === undefined ? pressed.press : press, payerOf, pollMs: 0, sleep: noSleep, fetchImpl: stub.fetchImpl, record: async e => { notes.push(e); } });
  return { images, state, mw: mwStub, press: pressed, notes };
}

/**
 * The person's one-job Approve press (Morpheus Wire /internal/job_approve), as the Studio calls it. Records each press with
 * its owner, card and the Morpheus execute count at that moment (so a test can prove execute ran only after the press).
 *   refuse: a coded refusal (the press did not approve the card). version: the approved version execute must use.
 */
function stubPress({ refuse = null, version = 5, mw = null } = {}) {
  const calls = [];
  const press = async args => {
    calls.push({ ...args, executedBefore: mw ? mw.count('execute_provider_job') : 0 });
    if (refuse) throw Object.assign(new Error('press_refused'), { code: refuse });
    return { version };
  };
  return { press, calls };
}

async function codeOf(promise) {
  try { await promise; } catch (error) { return { code: error.message, status: error.status }; }
  assert.fail('expected a coded error');
}

test('payerRoute: wallet bills the wallet, higgsfield does not, runway is refused, an unusable payer fails closed', () => {
  assert.deepEqual(payerRoute('wallet'), { payer: 'wallet', wallet: true });
  assert.deepEqual(payerRoute('higgsfield'), { payer: 'higgsfield', wallet: false });
  assert.throws(() => payerRoute('runway'), { message: 'runway_not_supported_yet', status: 501 });
  assert.throws(() => payerRoute('higgsfield', { usable: false }), { message: 'payer_not_connected', status: 409 });
  assert.throws(() => payerRoute('wallet', { usable: false }), { message: 'images_unavailable', status: 503 });
  assert.throws(() => payerRoute('card'), { message: 'invalid_payer', status: 400 });
});

test('wallet picked: the image holds and settles the Morpheus Wallet, submitted with the Studio key', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-w-'));
  const stub = stubFetch(), wallet = fakeWallet(), mw = stubMw();
  const { images } = await imagesWith({ dir, stub, wallet, payer: 'wallet', mwStub: mw });
  const v = await images.request('u1', base);
  assert.equal(v.payer, 'wallet');
  await images.approve('u1', v.image_id, { person: 'p1' });
  await images.jobOf(v.image_id);
  assert.deepEqual(wallet.calls.hold, [{ user: 'u1', amount: 5, ref: v.image_id }]);
  assert.deepEqual(wallet.calls.settle, [{ user: 'u1', hold_id: 'hold_1', actual: 2.75 }]);
  assert.equal(wallet.calls.release.length, 0);
  assert.equal(stub.submits().length, 1);
  assert.equal(stub.submits()[0].headers.Authorization, 'Key ' + KEY);
  assert.equal(mw.calls.length, 0, 'the wallet path never calls Morpheus Wire\'s provider jobs');
  assert.equal((await images.get('u1', v.image_id)).status, 'done');
});

test('higgsfield picked: the card freezes a job at request; nothing executes until the person approves, then the result is stored as the image', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-h-'));
  const stub = stubFetch(), wallet = fakeWallet(), mw = stubMw();
  const { images, press, notes } = await imagesWith({ dir, stub, wallet, payer: 'higgsfield', mwStub: mw });
  const v = await images.request('u1', base, { person: 'P' });
  assert.equal(v.payer, 'higgsfield');
  assert.equal(v.status, 'awaiting_approval');
  // the card is a prepared job only: prepare is not a spend
  assert.deepEqual(mw.names(), ['prepare_provider_job']);
  assert.equal(mw.calls[0].person, 'P');
  assert.equal(mw.calls[0].args.idempotency_key, 'studio-' + v.image_id);
  assert.equal(mw.calls[0].args.provider, 'higgsfield');
  assert.equal(mw.count('execute_provider_job'), 0, 'nothing executes before the Approve press');
  // the person's Approve press: execute once, then collect, then the stored result's delivery link
  const running = await images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH });
  assert.equal(running.status, 'running');
  await images.jobOf(v.image_id);
  assert.deepEqual(mw.names(), ['prepare_provider_job', 'execute_provider_job', 'collect_provider_job', 'get_media_delivery']);
  assert.equal(mw.calls[1].args.expected_version, 5, 'execute runs at the version the press approved');
  assert.equal(press.calls.length, 1);
  assert.equal(press.calls[0].executedBefore, 0, 'the press comes before execute');
  assert.ok(mw.calls.every(c => c.person === 'P'), 'every Morpheus call is made as this person');
  // the business key: no flare submit, and no request anywhere carries the Studio key
  assert.equal(stub.submits().length, 0, 'the business-key flare endpoint is never called');
  assert.ok(stub.calls.every(c => !JSON.stringify(c.headers).includes(KEY)), 'the Studio key is never sent');
  // the wallet: never held, settled or released
  assert.equal(wallet.calls.hold.length + wallet.calls.settle.length + wallet.calls.release.length, 0);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'done');
  assert.equal(done.payer, 'higgsfield');
  assert.equal(done.media_id, MEDIA);
  assert.equal(done.has_file, true);
  assert.equal(done.credits_spent, null, 'the charge is the person\'s Higgsfield account, not a Studio credit');
  // Not charged right now, but never modelled as free: the job's real price is recorded on the card and in the cost log.
  assert.equal(done.cost_credits, 0.5);
  assert.deepEqual(notes.filter(n => n.kind === 'provider_result').map(n => [n.credits, n.cost_credits]), [[0, 0.5]]);
  assert.ok(!JSON.stringify(done).includes(KEY), 'the key never appears in a view');
});

test('higgsfield picked: decline cancels the frozen job and nothing executes', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-hd-'));
  const mw = stubMw();
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  const v = await images.request('u1', base, { person: 'P' });
  assert.equal((await images.decline('u1', v.image_id, { person: 'P' })).status, 'declined');
  assert.deepEqual(mw.names(), ['prepare_provider_job', 'cancel_provider_job']);
  assert.equal(mw.count('execute_provider_job'), 0);
});

test('higgsfield picked and not connected: request refuses with payer_not_connected before any Morpheus call or card', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-nr-'));
  const stub = stubFetch(), mw = stubMw();
  const { images } = await imagesWith({ dir, stub, wallet: fakeWallet(), payer: 'higgsfield', usable: false, mwStub: mw });
  assert.deepEqual(await codeOf(images.request('u1', base, { person: 'P' })), { code: 'payer_not_connected', status: 409 });
  assert.equal(stub.calls.length, 0);
  assert.equal(mw.calls.length, 0);
});

test('higgsfield picked and Morpheus says not connected when the card is frozen: payer_not_connected, no card', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-np-'));
  const mw = stubMw({ prepareError: 'provider_not_connected' });
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  assert.deepEqual(await codeOf(images.request('u1', base, { person: 'P' })), { code: 'payer_not_connected', status: 409 });
  assert.equal(mw.count('execute_provider_job'), 0);
});

test('higgsfield picked but not usable at the press: approve refuses with payer_not_connected and runs nothing', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-nc-'));
  const stub = stubFetch(), wallet = fakeWallet(), mw = stubMw();
  const ready = await imagesWith({ dir, stub, wallet, payer: 'higgsfield', mwStub: mw });
  const v = await ready.images.request('u1', base, { person: 'P' });
  ready.state.usable = false; // the person's Higgsfield connection is gone before the press
  assert.deepEqual(await codeOf(ready.images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH })), { code: 'payer_not_connected', status: 409 });
  assert.equal(mw.count('execute_provider_job'), 0);
  assert.equal(stub.submits().length, 0);
  assert.equal(wallet.calls.hold.length, 0);
  assert.equal((await ready.images.get('u1', v.image_id)).status, 'awaiting_approval');
});

test('higgsfield picked and the connection is lost before dispatch: failed with no charge, never collected', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-hx-'));
  const stub = stubFetch(), wallet = fakeWallet();
  const mw = stubMw({ executeError: 'provider_not_connected' });
  const { images } = await imagesWith({ dir, stub, wallet, payer: 'higgsfield', mwStub: mw });
  const v = await images.request('u1', base, { person: 'P' });
  await images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH });
  await images.jobOf(v.image_id);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'failed');
  assert.match(done.error, /not connected/);
  assert.equal(mw.count('collect_provider_job'), 0);
  assert.equal(stub.submits().length, 0);
  assert.equal(wallet.calls.hold.length, 0);
});

test('higgsfield picked: a job that was never approved is refused by Morpheus Wire, the image fails, and nothing runs twice', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-ha-'));
  const mw = stubMw({ executeError: 'APPROVAL_REQUIRED' });
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  const v = await images.request('u1', base, { person: 'P' });
  await images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH });
  await images.jobOf(v.image_id);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'failed');
  assert.match(done.error, /not approved/);
  assert.equal(mw.count('execute_provider_job'), 1);
});

test('higgsfield picked: a provider failure on the job surfaces as a failed image with no media stored', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-hf-'));
  const mw = stubMw({ end: 'provider_failed' });
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  const v = await images.request('u1', base, { person: 'P' });
  await images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH });
  await images.jobOf(v.image_id);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'failed');
  assert.match(done.error, /could not be made/);
  assert.equal(done.has_file, false);
  assert.equal(mw.count('get_media_delivery'), 0);
});

test('higgsfield picked: a job that needs reconciliation is unconfirmed and is never resubmitted', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-hu-'));
  const mw = stubMw({ end: 'needs_reconciliation' });
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  const v = await images.request('u1', base, { person: 'P' });
  await images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH });
  await images.jobOf(v.image_id);
  assert.equal((await images.get('u1', v.image_id)).status, 'unconfirmed');
  assert.equal(mw.count('execute_provider_job'), 1);
});

test('higgsfield picked with no job route set: refused before any card, nothing sent to Morpheus', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-hr-'));
  const mw = stubMw();
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw, jobRoute: null });
  assert.deepEqual(await codeOf(images.request('u1', base, { person: 'P' })), { code: 'higgsfield_job_route_unset', status: 503 });
  assert.equal(mw.calls.length, 0);
});

test('the payer changed after the card was shown: approve refuses with payer_changed, nothing moves', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-pc-'));
  const stub = stubFetch(), wallet = fakeWallet(), mw = stubMw();
  const { images, state } = await imagesWith({ dir, stub, wallet, payer: 'wallet', mwStub: mw });
  const v = await images.request('u1', base);
  state.payer = 'higgsfield';
  assert.deepEqual(await codeOf(images.approve('u1', v.image_id, { person: 'p1' })), { code: 'payer_changed', status: 409 });
  assert.equal(wallet.calls.hold.length, 0);
  assert.equal(stub.submits().length, 0);
  assert.equal(mw.calls.length, 0);
  assert.equal((await images.get('u1', v.image_id)).status, 'awaiting_approval');
});

test('the readiness check receives the person, so it can read their own connection', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-pp-'));
  const { images, state } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'wallet' });
  await images.request('u1', base, { person: 'P' });
  assert.deepEqual(state.seen, [{ user: 'u1', person: 'P' }]);
});

test('runway picked: refused with runway_not_supported_yet, nothing held or submitted', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-rw-'));
  const stub = stubFetch(), wallet = fakeWallet(), mw = stubMw();
  const { images } = await imagesWith({ dir, stub, wallet, payer: 'runway', mwStub: mw });
  assert.deepEqual(await codeOf(images.request('u1', base)), { code: 'runway_not_supported_yet', status: 501 });
  assert.equal(stub.calls.length + wallet.calls.hold.length + mw.calls.length, 0);
});

// ---- Higgsfield account client: the person's live balance, through Morpheus

test('higgsfieldAccount: the balance goes to Morpheus for this person and nowhere else', async () => {
  const calls = [];
  const account = higgsfieldAccount({ call: async (person, method, pathname) => { calls.push([method, pathname, person]); return { credits: 7 }; } });
  assert.deepEqual(await account.balance('P'), { credits: 7 });
  assert.deepEqual(calls, [['GET', '/higgsfield/balance', 'P']]);
});

test('higgsfieldAccount: a balance without a number is an error, never a guess', async () => {
  const account = higgsfieldAccount({ call: async () => ({ credits: 'lots' }) });
  await assert.rejects(account.balance('P'), { message: 'balance_unavailable', status: 502 });
});

// ---- Higgsfield press: the card owner presses the card as shown; execute runs only after the press

test('higgsfield card: frozen on the paid Studio image route, showing Morpheus Wire\'s estimate and the manifest hash the press must carry', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-hc-'));
  const mw = stubMw();
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  const v = await images.request('u1', base, { person: 'P' });
  assert.equal(mw.calls[0].args.route, 'studio_image');
  // Nano Banana 2.1 at 1k, high thinking (Nik 2026-10-29/30); the card's quality is a GPT Flare setting and is not sent.
  assert.deepEqual(mw.calls[0].args.arguments, { params: { model: 'nano_banana_2_1', thinking_level: 'high', aspect_ratio: '1:1', resolution: '1k' } });
  assert.equal(v.estimate_credits, 0.5);
  assert.equal(v.manifest_hash, CARD_HASH);
  assert.equal((await images.get('u1', v.image_id)).manifest_hash, CARD_HASH);
  assert.ok(!JSON.stringify(v).includes(JOB), 'the Morpheus job id is not on the card');
});

test('wallet card: no manifest hash and no press involved', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-wc-'));
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'wallet' });
  const v = await images.request('u1', base);
  assert.equal(v.manifest_hash, null);
  assert.equal(v.estimate_credits, 2.75);
});

test('higgsfield press: only the card owner presses it, with the hash shown; a different or missing hash is refused and nothing runs', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-po-'));
  const mw = stubMw();
  const { images, press } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  const v = await images.request('u1', base, { person: { id: 'u1' } });
  // another signed-in person cannot press this card: the same answer as a card that does not exist
  assert.deepEqual(await codeOf(images.approve('u1', v.image_id, { person: { id: 'u2' }, manifest_hash: CARD_HASH })), { code: 'not_found', status: 404 });
  // a different hash is a different card
  assert.deepEqual(await codeOf(images.approve('u1', v.image_id, { person: { id: 'u1' }, manifest_hash: 'b8'.repeat(32) })), { code: 'card_changed', status: 409 });
  assert.deepEqual(await codeOf(images.approve('u1', v.image_id, { person: { id: 'u1' } })), { code: 'card_changed', status: 409 });
  assert.equal(press.calls.length, 0);
  assert.equal(mw.count('execute_provider_job'), 0);
  assert.equal((await images.get('u1', v.image_id)).status, 'awaiting_approval');
  // the owner, with the shown hash: pressed once, for this card, as this owner
  await images.approve('u1', v.image_id, { person: { id: 'u1' }, manifest_hash: CARD_HASH });
  await images.jobOf(v.image_id);
  assert.equal(press.calls.length, 1);
  assert.deepEqual({ owner: press.calls[0].owner, project_id: press.calls[0].project_id, job_id: press.calls[0].job_id, manifest_hash: press.calls[0].manifest_hash, expected_version: press.calls[0].expected_version },
    { owner: 'u1', project_id: 'project_one', job_id: JOB, manifest_hash: CARD_HASH, expected_version: 4 });
  assert.equal(mw.count('execute_provider_job'), 1);
});

test('higgsfield press refused: the card fails with nothing executed, submitted or charged', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-pr-'));
  const stub = stubFetch(), wallet = fakeWallet(), mw = stubMw();
  const { images } = await imagesWith({ dir, stub, wallet, payer: 'higgsfield', mwStub: mw, pressStub: stubPress({ refuse: 'REVISION_CONFLICT', mw }) });
  const v = await images.request('u1', base, { person: 'P' });
  await images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH });
  await images.jobOf(v.image_id);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'failed');
  assert.match(done.error, /not approved/);
  assert.equal(mw.count('execute_provider_job'), 0);
  assert.equal(stub.submits().length, 0);
  assert.equal(wallet.calls.hold.length, 0);
});

test('higgsfield with no press configured: refused with higgsfield_press_unset before any card or Morpheus call', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-pu-'));
  const stub = stubFetch(), mw = stubMw();
  const { images } = await imagesWith({ dir, stub, wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw, press: null });
  assert.deepEqual(await codeOf(images.request('u1', base, { person: 'P' })), { code: 'higgsfield_press_unset', status: 503 });
  assert.equal(mw.calls.length, 0);
  assert.equal(stub.calls.length, 0);
});

test('higgsfield: quality high at 1k and 2k and medium at 1k are offered and prepared cleanly, every one as a 1k Nano job', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-hi-'));
  const stub = stubFetch(), mw = stubMw();
  const { images } = await imagesWith({ dir, stub, wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  assert.equal((await images.request('u1', { ...base, quality: 'high', resolution: '1k' }, { person: 'P' })).status, 'awaiting_approval');
  assert.equal((await images.request('u1', { ...base, quality: 'high', resolution: '2k' }, { person: 'P' })).status, 'awaiting_approval');
  assert.equal((await images.request('u1', { ...base, quality: 'medium', resolution: '1k' }, { person: 'P' })).status, 'awaiting_approval');
  assert.equal(mw.count('prepare_provider_job'), 3);
  assert.deepEqual(mw.calls.filter(c => c.name === 'prepare_provider_job').map(c => c.args.arguments.params.resolution), ['1k', '1k', '1k']);
});

test('the press call: POST to Morpheus Wire\'s /internal/job_approve with the service token and the owner, no Studio key; returns the approved version', async () => {
  const calls = [];
  const fetchImpl = async (url, init) => { calls.push({ url: String(url), init }); return json({ data: { state: 'approved', version: 5 } }); };
  const press = makeJobPress({ origin: 'https://mw.example/', serviceToken: 'svc-token-value', fetchImpl });
  assert.deepEqual(await press({ owner: 'u1', project_id: 'project_one', job_id: JOB, manifest_hash: CARD_HASH, expected_version: 4 }), { version: 5 });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'https://mw.example/internal/job_approve');
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(calls[0].init.headers.Authorization, 'Bearer svc-token-value');
  assert.equal(calls[0].init.headers['X-User-Id'], 'u1');
  assert.deepEqual(JSON.parse(calls[0].init.body), { project_id: 'project_one', job_id: JOB, manifest_hash: CARD_HASH, expected_version: 4 });
  assert.ok(!JSON.stringify(calls[0]).includes(KEY), 'the Studio business key is never sent');
});

test('the press call: a refusal carries only a plain code; an answer that is not an approved version is never a press', async () => {
  const refused = makeJobPress({ origin: 'https://mw.example', serviceToken: 'svc-token-value', fetchImpl: async () => new Response(JSON.stringify({ error: { code: 'REVISION_CONFLICT', message: 'svc-token-value' } }), { status: 409, headers: { 'content-type': 'application/json' } }) });
  await assert.rejects(refused({ owner: 'u1', project_id: 'p', job_id: JOB, manifest_hash: CARD_HASH, expected_version: 4 }), error => {
    assert.equal(error.code, 'REVISION_CONFLICT');
    assert.ok(!JSON.stringify(error).includes('svc-token-value') && !error.message.includes('svc-token-value'), 'the token and the message body are never carried');
    return true;
  });
  const junk = makeJobPress({ origin: 'https://mw.example', serviceToken: 'svc-token-value', fetchImpl: async () => new Response(JSON.stringify({ error: { code: 'x y<script>' } }), { status: 400, headers: { 'content-type': 'application/json' } }) });
  await assert.rejects(junk({ owner: 'u1', project_id: 'p', job_id: JOB, manifest_hash: CARD_HASH, expected_version: 4 }), { code: null });
  const prepared = makeJobPress({ origin: 'https://mw.example', serviceToken: 'svc-token-value', fetchImpl: async () => json({ data: { state: 'prepared', version: 4 } }) });
  await assert.rejects(prepared({ owner: 'u1', project_id: 'p', job_id: JOB, manifest_hash: CARD_HASH, expected_version: 4 }), { message: 'press_unconfirmed' });
});

test('higgsfield card: an auto ratio sends no aspect_ratio, so Morpheus Wire leaves the shape to the model', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-hauto-'));
  const mw = stubMw();
  const { images } = await imagesWith({ dir, stub: stubFetch(), wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw });
  await images.request('u1', { ...base, aspect_ratio: 'auto' }, { person: 'P' });
  assert.deepEqual(mw.calls[0].args.arguments, { params: { model: 'nano_banana_2_1', thinking_level: 'high', resolution: '1k' } });
});

test('the Higgsfield card route defaults to studio_image (a real paid Morpheus Wire route); STUDIO_HF_IMAGE_ROUTE and STUDIO_HF_IMAGE_TOOL override it', () => {
  assert.deepEqual(jobRouteFrom({}), { route: 'studio_image', tool: 'generate_image' });
  assert.notEqual(jobRouteFrom({}).route, 'image_free', 'image_free never existed on Morpheus Wire');
  assert.deepEqual(jobRouteFrom({ STUDIO_HF_IMAGE_ROUTE: 'comic_page', STUDIO_HF_IMAGE_TOOL: 'edit_image' }), { route: 'comic_page', tool: 'edit_image' });
});

// ---- waves: the payer gate runs before any press

const WS = 'ws_main';
const PROJECT = 'project_abc123';
const WAVE = 'wave_' + 'a1'.repeat(16);
const HASH = 'f0'.repeat(32);
const body = { project_id: PROJECT, workspace_id: WS, wave_id: WAVE };
const A = { id: 'alice' };

function waveSetup(payerState) {
  const calls = [];
  const argsOf = {};
  const saved = { project_id: PROJECT, workspace_id: WS, wave_id: WAVE, manifest_hash: HASH, version: 3, state: 'pending_approval', estimate_credits: 6, items: [] };
  const call = async (person, name, args) => {
    calls.push(name);
    argsOf[name] = args;
    if (name === 'get_approval_state') return { structuredContent: { ...saved } };
    if (name === 'story_atom_approve') return { structuredContent: {}, _meta: { 'story_atom/press_ticket': 'T', 'story_atom/approval': { manifest_hash: HASH, expected_version: 3, ticket_expires_at: new Date(Date.now() + 60000).toISOString() } } };
    if (name === 'story_atom_press') { saved.state = 'approved'; return { structuredContent: { ok: true } }; }
    throw new Error('unexpected ' + name);
  };
  const payerCheck = async () => {
    if (payerState.payer === 'higgsfield' && !payerState.connected) throw Object.assign(new Error('payer_not_connected'), { status: 409 });
    return payerState.payer;
  };
  const waves = createWaveApprovals({ call, payerCheck });
  return { waves, calls, argsOf, count: name => calls.filter(c => c === name).length };
}

test('waves: wallet picked passes through unchanged and the press runs once', async () => {
  const t = waveSetup({ payer: 'wallet' });
  const p = await t.waves.preview(A, body);
  assert.equal(p.payer, 'wallet');
  const v = await t.waves.approve(A, body);
  assert.equal(v.outcome, 'approved');
  assert.equal(t.count('story_atom_press'), 1);
  t.waves.close();
});

test('waves: higgsfield picked and connected presses once and reports the payer', async () => {
  const t = waveSetup({ payer: 'higgsfield', connected: true });
  await t.waves.preview(A, body);
  const v = await t.waves.approve(A, body);
  assert.equal(v.payer, 'higgsfield');
  assert.equal(t.count('story_atom_press'), 1);
  t.waves.close();
});

test('waves: the chosen payer is sent to Morpheus with the approval request', async () => {
  const t = waveSetup({ payer: 'higgsfield', connected: true });
  await t.waves.preview(A, body);
  assert.equal(t.argsOf.story_atom_approve.payer, 'higgsfield');
  t.waves.close();
});

test('waves: higgsfield picked but disconnected before approve: payer_not_connected, no press', async () => {
  const state = { payer: 'higgsfield', connected: true };
  const t = waveSetup(state);
  await t.waves.preview(A, body);
  state.connected = false;
  await assert.rejects(t.waves.approve(A, body), { message: 'payer_not_connected', status: 409 });
  assert.equal(t.count('story_atom_press'), 0);
  t.waves.close();
});

test('waves: higgsfield picked and disconnected at preview: no ticket is minted', async () => {
  const t = waveSetup({ payer: 'higgsfield', connected: false });
  await assert.rejects(t.waves.preview(A, body), { message: 'payer_not_connected' });
  assert.equal(t.count('story_atom_approve'), 0);
  t.waves.close();
});

test('waves: a payer changed between preview and approve is refused with payer_changed, no press', async () => {
  const state = { payer: 'higgsfield', connected: true };
  const t = waveSetup(state);
  await t.waves.preview(A, body);
  state.payer = 'wallet';
  await assert.rejects(t.waves.approve(A, body), { message: 'payer_changed', status: 409 });
  assert.equal(t.count('story_atom_press'), 0);
  t.waves.close();
});

// Nik 2026-10-30 (option A, "1.a."): a cast picture edit is a card on Morpheus Wire's cast_edit route, always paid on the person's own
// Higgsfield account (even when their saved payer is the wallet), always 1:1, with the character's picture and the style sheet as inputs.
test('cast edit: frozen on cast_edit at 1:1 with its two pictures, paid on the person\'s Higgsfield whatever the saved payer', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-ce-'));
  const stub = stubFetch(), wallet = fakeWallet(), mw = stubMw(), pressed = stubPress({ mw });
  const asked = [];
  // The saved payer is the wallet; a cast edit names its payer (server.mjs imagePayer).
  const payerOf = async (user, person, named = {}) => { asked.push(named); return { payer: named.payer ?? 'wallet', usable: true }; };
  const images = createImages({ dir, wallet, higgsfield: higgsfieldClient({ key: KEY, fetchImpl: stub.fetchImpl }), mw: mw.mw, jobRoute: ROUTE, press: pressed.press, payerOf, pollMs: 0, sleep: noSleep, fetchImpl: stub.fetchImpl });
  const pics = ['media_' + 'a'.repeat(32), 'media_' + 'b'.repeat(32)];
  // The style sheet is linked in a tag role, so it names its node; a fresh sketch upload names none.
  const v = await images.request('u1', { ...base, aspect_ratio: CAST_EDIT.aspect_ratio, reference_media_ids: [pics[0], { media_id: pics[1], node: 'media_style_look' }], route: CAST_EDIT.route }, { person: 'P' });
  assert.deepEqual([v.payer, v.route, v.status], ['higgsfield', 'cast_edit', 'awaiting_approval']);
  const prep = mw.calls[0].args;
  assert.deepEqual([prep.route, prep.tool, prep.arguments.params.aspect_ratio], ['cast_edit', 'generate_image', '1:1']);
  assert.deepEqual(prep.inputs, [{ role: 'image_references', media_id: pics[0] }, { role: 'image_references', media_id: pics[1], node: 'media_style_look' }],
    'image 1 the character, image 2 the style sheet under its node');
  assert.equal((await codeOf(images.request('u1', { ...base, reference_media_ids: [{ media_id: pics[0], node: 'bad node!' }], route: CAST_EDIT.route }, { person: 'P' }))).code, 'invalid_references');
  await images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH });
  await images.jobOf(v.image_id);
  assert.equal((await images.get('u1', v.image_id)).status, 'done');
  assert.ok(asked.every(n => n.payer === 'higgsfield'), 'request and press both read the Higgsfield account');
  assert.equal(wallet.calls.hold.length, 0, 'never the wallet');
  // Only the cast edit route may be named, and it is square.
  assert.equal((await codeOf(images.request('u1', { ...base, route: 'storyboard' }, { person: 'P' }))).code, 'invalid_route');
  assert.equal((await codeOf(images.request('u1', { ...base, aspect_ratio: '16:9', route: CAST_EDIT.route }, { person: 'P' }))).code, 'invalid_aspect_ratio');
});

// Live 2026-10-30 10:10 UTC: Morpheus Wire refused every press, since X-User-Id carried the Studio's uuid for the person. The press
// now also carries the person's own cloud token (tokenOf), from which Morpheus Wire reads the owner.
test('the press call carries the person\'s session token as X-Person-Authorization, and the card run hands it the person', async () => {
  const calls = [], seen = [];
  const fetchImpl = async (url, init) => { calls.push(init); return json({ data: { state: 'approved', version: 5 } }); };
  const press = makeJobPress({ origin: 'https://mw.example', serviceToken: 'svc-token-value', fetchImpl, tokenOf: async person => { seen.push(person); return 'cloud-token-of-P'; } });
  await press({ owner: 'u1', person: 'P', project_id: 'project_one', job_id: JOB, manifest_hash: CARD_HASH, expected_version: 4 });
  assert.deepEqual(seen, ['P']);
  assert.equal(calls[0].headers['X-Person-Authorization'], 'Bearer cloud-token-of-P');
  assert.equal(calls[0].headers.Authorization, 'Bearer svc-token-value');
  // No person (or no tokenOf): the press is as before, owner only.
  await press({ owner: 'u1', project_id: 'project_one', job_id: JOB, manifest_hash: CARD_HASH, expected_version: 4 });
  assert.equal(calls[1].headers['X-Person-Authorization'], undefined);
  // The card run passes the approving person to the press.
  const dir = await mkdtemp(path.join(tmpdir(), 'bill-pt-'));
  const stub = stubFetch(), mw = stubMw(), pressed = stubPress({ mw });
  const { images } = await imagesWith({ dir, stub, wallet: fakeWallet(), payer: 'higgsfield', mwStub: mw, pressStub: pressed });
  const v = await images.request('u1', base, { person: 'P' });
  await images.approve('u1', v.image_id, { person: 'P', manifest_hash: CARD_HASH });
  await images.jobOf(v.image_id);
  assert.equal(pressed.calls[0].person, 'P');
});
