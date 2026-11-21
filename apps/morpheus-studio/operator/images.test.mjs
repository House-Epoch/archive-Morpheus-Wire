import './test-fast-image-gate.mjs';   // before any module that loads the image gate
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, access } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createImages, imagePrice, sendImageFile } from './images.mjs';
import { higgsfieldClient } from './higgsfield.mjs';

const REQ = '123e4567-e89b-12d3-a456-426614174000';
const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]);

function fakeWallet({ failHold } = {}) {
  const calls = { hold: [], settle: [], release: [] };
  return {
    calls,
    async hold(user, amount, ref) {
      calls.hold.push({ user, amount, ref });
      if (failHold) throw Object.assign(new Error('insufficient_credits'), { status: 402 });
      return { hold_id: 'hold_' + calls.hold.length, amount };
    },
    async settle(user, hold_id, actual) { calls.settle.push({ user, hold_id, actual }); return { debited: actual, returned: 5 - actual }; },
    async release(user, hold_id) { calls.release.push({ user, hold_id }); return { returned: 5 }; },
    async summary() { return { balance: 0, available: 0, held: 0, entries: [] }; },
  };
}

function fakeHiggs({ statuses = ['queued', 'in_progress', 'completed'], submitErrors = [] } = {}) {
  const calls = { submit: [], status: 0 };
  let i = 0;
  return {
    calls,
    async submitFlare(body, key) {
      calls.submit.push({ body, key });
      const e = submitErrors[calls.submit.length - 1];
      if (e) throw Object.assign(new Error('higgsfield_' + e.status), { status: e.status, retryable: e.retryable });
      return { request_id: REQ };
    },
    async status(id) {
      calls.status++;
      assert.equal(id, REQ);
      const s = statuses[Math.min(i++, statuses.length - 1)];
      return s === 'completed' ? { status: s, images: [{ url: 'https://cdn.example/out.png' }] } : { status: s };
    },
  };
}

const imageFetch = async () => new Response(PNG, { status: 200, headers: { 'content-type': 'image/png' } });

async function setup(opts = {}) {
  const dir = await mkdtemp(path.join(tmpdir(), 'images-'));
  const wallet = opts.wallet || fakeWallet();
  const higgsfield = opts.higgsfield || fakeHiggs();
  const images = createImages({ dir, wallet, higgsfield, pollMs: 0, sleep: async () => {}, fetchImpl: imageFetch, ...opts.extra });
  return { dir, wallet, higgsfield, images };
}
const base = { project_id: 'project_one', prompt: 'a red fox' };

test('request holds and submits nothing', async () => {
  const { wallet, higgsfield, images } = await setup();
  const v = await images.request('u1', base);
  assert.equal(v.status, 'awaiting_approval');
  assert.equal(v.estimate_credits, 2.75);
  assert.equal(wallet.calls.hold.length + wallet.calls.settle.length + wallet.calls.release.length, 0);
  assert.equal(higgsfield.calls.submit.length + higgsfield.calls.status, 0);
});

test('approve happy path', async () => {
  const { dir, wallet, higgsfield, images } = await setup();
  const v = await images.request('u1', base);
  const running = await images.approve('u1', v.image_id, { person: 'p1' });
  assert.equal(running.status, 'running');
  await images.jobOf(v.image_id);
  assert.deepEqual(wallet.calls.hold, [{ user: 'u1', amount: 5, ref: v.image_id }]);
  assert.equal(higgsfield.calls.submit.length, 1);
  assert.equal(higgsfield.calls.submit[0].key, v.image_id);
  assert.ok(!('image_urls' in higgsfield.calls.submit[0].body));
  assert.equal(higgsfield.calls.status, 3);
  assert.deepEqual(wallet.calls.settle, [{ user: 'u1', hold_id: 'hold_1', actual: 2.75 }]);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'done');
  assert.equal(done.credits_spent, 2.75);
  assert.equal(done.has_file, true);
  const f = await images.filePath('u1', v.image_id);
  assert.equal(f.contentType, 'image/png');
  await access(f.path);
  assert.deepEqual(await readFile(f.path), PNG);
  const json = JSON.stringify(done);
  assert.ok(!json.includes('hold_') && !json.includes(REQ) && !json.includes(dir));
});

test('sendImageFile serves a file stored under a .data directory (dotfiles allowed)', async () => {
  const { default: express } = await import('express');
  const root = await mkdtemp(path.join(tmpdir(), 'images-dot-'));
  const dir = path.join(root, '.data');
  await mkdir(dir);
  const { images } = await setup({ extra: { dir } });
  const v = await images.request('u1', base);
  await images.approve('u1', v.image_id);
  await images.jobOf(v.image_id);
  const f = await images.filePath('u1', v.image_id);
  assert.ok(f.path.includes(path.sep + '.data' + path.sep));
  const app = express();
  app.get('/f', async (req, res, next) => {
    try { await sendImageFile(res, await images.filePath('u1', v.image_id)); } catch (e) { next(e); }
  });
  const server = await new Promise(r => { const s = app.listen(0, '127.0.0.1', () => r(s)); });
  try {
    const r = await fetch(`http://127.0.0.1:${server.address().port}/f`);
    assert.equal(r.status, 200);
    assert.equal(r.headers.get('content-type'), 'image/png');
    assert.equal(r.headers.get('x-content-type-options'), 'nosniff');
    assert.deepEqual(Buffer.from(await r.arrayBuffer()), PNG);
  } finally {
    await new Promise(r => server.close(r));
  }
});

test('second approve is 409 with no second submit', async () => {
  const { higgsfield, images } = await setup();
  const v = await images.request('u1', base);
  await images.approve('u1', v.image_id);
  await assert.rejects(images.approve('u1', v.image_id), e => e.status === 409 && e.message === 'not_awaiting_approval');
  await images.jobOf(v.image_id);
  assert.equal(higgsfield.calls.submit.length, 1);
});

test('nsfw releases and fails', async () => {
  const { wallet, images } = await setup({ higgsfield: fakeHiggs({ statuses: ['in_progress', 'nsfw'] }) });
  const v = await images.request('u1', base);
  await images.approve('u1', v.image_id);
  await images.jobOf(v.image_id);
  const r = await images.get('u1', v.image_id);
  assert.equal(r.status, 'failed');
  assert.equal(r.error, 'The image was blocked by the content filter. Your credits were returned.');
  assert.equal(wallet.calls.release.length, 1);
  assert.equal(wallet.calls.settle.length, 0);
});

test('insufficient credits: 402, back to awaiting_approval, no submit', async () => {
  const { higgsfield, images } = await setup({ wallet: fakeWallet({ failHold: true }) });
  const v = await images.request('u1', base);
  await assert.rejects(images.approve('u1', v.image_id), e => e.status === 402);
  assert.equal((await images.get('u1', v.image_id)).status, 'awaiting_approval');
  assert.equal(higgsfield.calls.submit.length, 0);
  assert.equal(images.jobOf(v.image_id), null);
});

test('non-retryable submit error releases and fails', async () => {
  const { wallet, higgsfield, images } = await setup({ higgsfield: fakeHiggs({ submitErrors: [{ status: 400, retryable: false }] }) });
  const v = await images.request('u1', base);
  await images.approve('u1', v.image_id);
  await images.jobOf(v.image_id);
  const r = await images.get('u1', v.image_id);
  assert.equal(r.status, 'failed');
  assert.equal(r.error, 'The image service refused the request.');
  assert.equal(wallet.calls.release.length, 1);
  assert.equal(higgsfield.calls.submit.length, 1);
});

test('retryable submit errors x3 keep the hold and end unconfirmed', async () => {
  const e = { status: 503, retryable: true };
  const { wallet, higgsfield, images } = await setup({ higgsfield: fakeHiggs({ submitErrors: [e, e, e] }) });
  const v = await images.request('u1', base);
  await images.approve('u1', v.image_id);
  await images.jobOf(v.image_id);
  assert.equal(higgsfield.calls.submit.length, 3);
  assert.ok(higgsfield.calls.submit.every(c => c.key === v.image_id));
  assert.equal((await images.get('u1', v.image_id)).status, 'unconfirmed');
  assert.equal(wallet.calls.release.length, 0);
  assert.equal(wallet.calls.settle.length, 0);
});

test('another user gets 404', async () => {
  const { images } = await setup();
  const v = await images.request('u1', base);
  await assert.rejects(images.get('u2', v.image_id), e => e.status === 404 && e.message === 'not_found');
  await assert.rejects(images.approve('u2', v.image_id), e => e.status === 404);
  await assert.rejects(images.get('u1', 'img_' + '0'.repeat(32)), e => e.status === 404);
});

test('references are resolved and passed through', async () => {
  const seen = [];
  const resolveRefs = async (person, project, ids) => { seen.push({ person, project, ids }); return ['https://cdn.example/ref.png']; };
  const { higgsfield, images } = await setup({ extra: { resolveRefs } });
  const ids = ['media_' + 'a'.repeat(32)];
  const v = await images.request('u1', { ...base, reference_media_ids: ids });
  await images.approve('u1', v.image_id, { person: 'p1' });
  await images.jobOf(v.image_id);
  assert.deepEqual(seen, [{ person: 'p1', project: 'project_one', ids }]);
  assert.deepEqual(higgsfield.calls.submit[0].body.image_urls, ['https://cdn.example/ref.png']);
});

test('unconfirmed after reload when no live job', async () => {
  const { dir, wallet, higgsfield } = await setup();
  const a = createImages({ dir, wallet, higgsfield, pollMs: 0, sleep: async () => {}, fetchImpl: imageFetch, resolveRefs: () => new Promise(() => {}) });
  const v = await a.request('u1', { ...base, reference_media_ids: ['media_' + 'b'.repeat(32)] });
  await a.approve('u1', v.image_id);
  const b = createImages({ dir, wallet, higgsfield, pollMs: 0, sleep: async () => {} });
  const r = await b.get('u1', v.image_id);
  assert.equal(r.status, 'unconfirmed');
});

test('imagePrice table', () => {
  assert.equal(imagePrice({ quality: 'medium', resolution: '1k' }), 0.5);
  assert.equal(imagePrice({ quality: 'medium', resolution: '2k' }), 0.5);
  assert.equal(imagePrice({ quality: 'high', resolution: '2k' }), 2.75);
  assert.equal(imagePrice({ quality: 'high', resolution: '1k' }), 2.75);
  assert.throws(() => imagePrice({ quality: 'ultra', resolution: '1k' }), e => e.status === 400 && e.message === 'unsupported_option');
  assert.throws(() => imagePrice({ quality: 'high', resolution: '4k' }), e => e.status === 400);
});

test('higgsfieldClient calls only the flare path with the right headers', async () => {
  const seen = [];
  const fetchImpl = async (url, init) => { seen.push({ url, init }); return new Response(JSON.stringify({ request_id: REQ }), { status: 200 }); };
  const client = higgsfieldClient({ key: 'id:secret', fetchImpl });
  const out = await client.submitFlare({ prompt: 'x' }, 'img_key');
  assert.equal(out.request_id, REQ);
  assert.equal(seen[0].url, 'https://api.higgsfield.ai/marketing-studio/image/flare');
  assert.equal(seen[0].init.method, 'POST');
  assert.equal(seen[0].init.headers.Authorization, 'Key id:secret');
  assert.equal(seen[0].init.headers['Idempotency-Key'], 'img_key');
  await client.status(REQ);
  assert.equal(seen[1].url, `https://api.higgsfield.ai/requests/${REQ}/status`);
  assert.equal(seen[1].init.method, 'GET');
});

test('higgsfieldClient error shape and request_id validation', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls++; return new Response(JSON.stringify({ detail: 'busy' }), { status: 503 }); };
  const client = higgsfieldClient({ key: 'id:secret', fetchImpl });
  await assert.rejects(client.submitFlare({}, 'k'), e => e.message === 'higgsfield_503' && e.status === 503 && e.retryable === true && e.detail === 'busy');
  const before = calls;
  assert.throws(() => client.status('../etc/passwd'), e => e.status === 400);
  assert.equal(calls, before);
  const down = higgsfieldClient({ key: 'id:secret', fetchImpl: async () => { throw new Error('boom'); } });
  await assert.rejects(down.submitFlare({}, 'k'), e => e.status === 0 && e.retryable === true);
});

test('the approving person (their session) is never written to disk', async () => {
  const { dir, images } = await setup();
  const v = await images.request('u1', base);
  await images.approve('u1', v.image_id, { person: { id: 'u1', jwt: 'SECRET_JWT_VALUE' } });
  await images.jobOf(v.image_id);
  const onDisk = await readFile(path.join(dir, 'images', 'u1', v.image_id + '.json'), 'utf8');
  assert.ok(!onDisk.includes('SECRET_JWT_VALUE'));
  assert.ok(!('person' in JSON.parse(onDisk)));
});

test('with the real wallet: approve -> hold 5, settle 0.5; nsfw -> everything returned', async () => {
  const { createMemoryWallet } = await import('./wallet.mjs');
  const wallet = createMemoryWallet();
  await wallet.seed('u1', 100, 'dev-seed');
  const ok = await setup({ wallet });
  const v = await ok.images.request('u1', base);
  await ok.images.approve('u1', v.image_id, {});
  await ok.images.jobOf(v.image_id);
  let s = await wallet.summary('u1');
  assert.deepEqual([s.balance, s.available, s.held], [97.25, 97.25, 0]);
  assert.deepEqual(s.entries.map(e => [e.label, e.amount]), [['Returned', 2.25], ['Image', 2.75], ['Held for an image', 5], ['Test credits added', 100]]);
  const blocked = await setup({ wallet, higgsfield: fakeHiggs({ statuses: ['nsfw'] }) });
  const w = await blocked.images.request('u1', base);
  await blocked.images.approve('u1', w.image_id, {});
  await blocked.images.jobOf(w.image_id);
  s = await wallet.summary('u1');
  assert.deepEqual([s.balance, s.available, s.held], [97.25, 97.25, 0]);
  assert.equal((await blocked.images.get('u1', w.image_id)).status, 'failed');
});

test('approved image is stored in Morpheus Wire: media_id on the done job, charge unchanged', async () => {
  const calls = [];
  const upload = async (person, project, file) => { calls.push({ person, project, file }); return { media_id: 'media_' + 'd'.repeat(32), width: 1, height: 1 }; };
  const { wallet, images } = await setup({ extra: { upload } });
  const v = await images.request('u1', base);
  assert.equal(v.media_id, null);
  await images.approve('u1', v.image_id, { person: 'p1' });
  await images.jobOf(v.image_id);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'done');
  assert.equal(done.error, null);
  assert.equal(done.media_id, 'media_' + 'd'.repeat(32));
  assert.equal(done.media_error, null);
  assert.deepEqual(wallet.calls.settle, [{ user: 'u1', hold_id: 'hold_1', actual: 2.75 }]);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].person, 'p1');
  assert.equal(calls[0].project, 'project_one');
  assert.equal(calls[0].file.mime_type, 'image/png');
  assert.equal(calls[0].file.filename, v.image_id + '.png');
  assert.equal(calls[0].file.idempotency_key, 'image-upload-' + v.image_id);
  assert.ok(calls[0].file.bytes.equals(PNG));
});

test('a failed Morpheus Wire upload leaves the job done with media_error and the local file kept', async () => {
  const upload = async () => { throw Object.assign(new Error('upload_put_failed'), { status: 502 }); };
  const { wallet, images } = await setup({ extra: { upload } });
  const v = await images.request('u1', base);
  await images.approve('u1', v.image_id, { person: 'p1' });
  await images.jobOf(v.image_id);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'done');
  assert.equal(done.error, null);
  assert.equal(done.media_id, null);
  assert.equal(done.media_error, 'upload_put_failed');
  assert.equal(done.has_file, true);
  assert.deepEqual(wallet.calls.settle, [{ user: 'u1', hold_id: 'hold_1', actual: 2.75 }]);
  assert.deepEqual(wallet.calls.release, []);
  const f = await images.filePath('u1', v.image_id);
  assert.deepEqual(await readFile(f.path), PNG);
});

test('without an upload dependency the job has no media_id and no media_error', async () => {
  const { images } = await setup();
  const v = await images.request('u1', base);
  await images.approve('u1', v.image_id, { person: 'p1' });
  await images.jobOf(v.image_id);
  const done = await images.get('u1', v.image_id);
  assert.equal(done.status, 'done');
  assert.equal(done.media_id, null);
  assert.equal(done.media_error, null);
});
