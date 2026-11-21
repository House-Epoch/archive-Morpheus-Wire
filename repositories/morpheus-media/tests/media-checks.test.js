import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import sharp from 'sharp';
import { checkImage, fetchProviderOutput, imageSize, verifyOutput } from '../src/core/execution/provider-output.js';
import { mediaTools } from '../src/core/tools/media.js';
import { schemas } from '../src/core/tools/schemas.js';

// AUTO CHECKS for generated images (valid, ratio, not blank) and the upload finalize that uses them. Real sharp decoding,
// no network, no storage, no database: the repo is a fake.
const solid = (w = 64, h = 48, background = '#4a6b8c') => sharp({ create: { width: w, height: h, channels: 3, background } }).png().toBuffer();
const noisy = (w = 64, h = 48) => sharp({ create: { width: w, height: h, channels: 3, noise: { type: 'gaussian', mean: 128, sigma: 60 } } }).png().toBuffer();
const finalize = () => mediaTools.find(t => t.name === 'finalize_media_upload');

test('checkImage: a textured image passes; a near-uniform image is blank; undecodable bytes are invalid', async () => {
  const ok = await checkImage(await noisy(64, 48));
  assert.deepEqual(ok, { ok: true, width: 64, height: 48, problems: [] });
  assert.deepEqual((await checkImage(await solid())).problems, ['blank']);
  assert.equal((await checkImage(await solid())).ok, false);
  const bad = await checkImage(Buffer.from('<html>not an image</html>'));
  assert.deepEqual(bad, { ok: false, width: null, height: null, problems: ['invalid'] });
});

test('checkImage: ratio is checked only when expected, within the tolerance', async () => {
  const hd = await noisy(1280, 720);
  assert.deepEqual((await checkImage(hd, { expectRatio: 16 / 9 })).problems, []);
  assert.deepEqual((await checkImage(hd, { expectRatio: 1 })).problems, ['ratio']);
  // 1280/720 = 1.778; 1.70 is 4.5% off, 1.72 is 3.3% off (inside the 4% default).
  assert.deepEqual((await checkImage(hd, { expectRatio: 1.7 })).problems, ['ratio']);
  assert.deepEqual((await checkImage(hd, { expectRatio: 1.72 })).problems, []);
  assert.deepEqual((await checkImage(hd, { expectRatio: 1, tolerance: 0.9 })).problems, []);
  const r = await checkImage(hd);
  assert.equal(r.ok, true, 'no expectRatio means no ratio problem');
});

test('imageSize reads width and height from PNG, JPEG and WebP headers (lossy, lossless, extended)', async () => {
  const jpeg = await sharp({ create: { width: 90, height: 30, channels: 3, noise: { type: 'gaussian', mean: 128, sigma: 40 } } }).jpeg().toBuffer();
  const webpLossy = await sharp({ create: { width: 75, height: 40, channels: 3, noise: { type: 'gaussian', mean: 128, sigma: 40 } } }).webp().toBuffer();
  const webpLossless = await sharp({ create: { width: 33, height: 21, channels: 3, noise: { type: 'gaussian', mean: 128, sigma: 40 } } }).webp({ lossless: true }).toBuffer();
  const webpAlpha = await sharp({ create: { width: 50, height: 60, channels: 4, background: { r: 10, g: 20, b: 30, alpha: 0.5 } } }).webp().toBuffer();
  assert.equal(webpAlpha.toString('latin1', 12, 16), 'VP8X', 'the alpha fixture must use the extended WebP container');
  assert.deepEqual(imageSize(await solid(12, 34)), { width: 12, height: 34 });
  assert.deepEqual(imageSize(jpeg), { width: 90, height: 30 });
  assert.deepEqual(imageSize(webpLossy), { width: 75, height: 40 });
  assert.deepEqual(imageSize(webpLossless), { width: 33, height: 21 });
  assert.deepEqual(imageSize(webpAlpha), { width: 50, height: 60 });
  assert.equal(imageSize(Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x02])), null, 'a JPEG with no frame header gives no size');
});

test('verifyOutput sets width and height for JPEG and WebP, not only PNG, and returns problems', async () => {
  const jpeg = await sharp({ create: { width: 90, height: 30, channels: 3, background: '#808080' } }).jpeg().toBuffer();
  const webp = await sharp({ create: { width: 75, height: 40, channels: 3, background: '#808080' } }).webp().toBuffer();
  const j = verifyOutput(jpeg, 'image/jpeg', 'image');
  assert.equal(j.mime, 'image/jpeg');
  assert.equal(j.width, 90);
  assert.equal(j.height, 30);
  assert.deepEqual(j.problems, []);
  const w = verifyOutput(webp, 'image/webp', 'image');
  assert.equal(w.width, 75);
  assert.equal(w.height, 40);
  assert.deepEqual(w.problems, []);
  const p = verifyOutput(await solid(8, 6), 'image/png', 'image');
  assert.deepEqual([p.width, p.height, p.problems], [8, 6, []]);
  // Audio keeps null dimensions; a JPEG whose frame header is missing is flagged invalid synchronously.
  const v = verifyOutput(Buffer.from('ID3\u0004\u0000\u0000\u0000\u0000\u0000\u0000', 'latin1'), 'audio/mpeg', 'audio');
  assert.deepEqual([v.width, v.height, v.problems], [null, null, []]);
  assert.deepEqual(verifyOutput(Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x02]), 'image/jpeg', 'image').problems, ['invalid']);
});

test('fetchProviderOutput adds the content checks to a provider image without refusing it', async () => {
  const request = bytes => (_url, _options, callback) => {
    const req = new EventEmitter();
    req.destroy = () => {};
    req.end = () => {
      const res = new PassThrough();
      res.statusCode = 200;
      res.headers = { 'content-type': 'image/png' };
      callback(res);
      res.end(bytes);
    };
    return req;
  };
  const lookup = async () => [{ address: '93.184.216.34', family: 4 }];
  const hosts = ['.higgsfield.ai'];
  const url = 'https://cdn.higgsfield.ai/result.png';
  const blank = await fetchProviderOutput(url, { hosts, lookup, request: request(await solid(40, 30)), expectedKind: 'image' });
  assert.deepEqual([blank.width, blank.height, blank.problems, blank.source_host], [40, 30, ['blank'], 'cdn.higgsfield.ai']);
  const good = await fetchProviderOutput(url, { hosts, lookup, request: request(await noisy(40, 30)), expectedKind: 'image' });
  assert.deepEqual([good.width, good.height, good.problems], [40, 30, []]);
});

test('finalize_media_upload: a blank image is refused as upload_check_failed and never marked ready', async () => {
  const calls = [];
  const media = { media_id: 'media_0001', status: 'pending', variant: 'clean', mime_type: 'image/png', object_path: 'project_x/media_0001/a.png' };
  const ctx = { owner: 'user_owner', repo: {
    media: async (owner, action, p) => { calls.push({ owner, action, p }); return action === 'media_capability' ? media : { media_id: p.media_id, status: 'ready' }; },
    download: async path => { calls.push({ download: path }); return solid(); },
  } };
  const input = { project_id: 'project_x', media_id: 'media_0001', idempotency_key: 'finalize-blank-0001' };
  await assert.rejects(finalize().run(ctx, input), error => {
    assert.equal(error.message, 'upload_check_failed');
    assert.equal(error.status, 422);
    assert.deepEqual(error.problems, ['blank']);
    return true;
  });
  assert.equal(calls.some(c => c.action === 'finalize_media_upload'), false, 'finalize must not run for a refused upload');
});

test('finalize_media_upload: an undecodable image is refused; a valid image is finalized with its stored width and height', async () => {
  const seen = [];
  const make = (mime, bytes) => ({ owner: 'user_owner', repo: {
    media: async (owner, action, p) => {
      seen.push({ action, p });
      if (action === 'media_capability') return { media_id: 'media_0002', status: 'pending', variant: 'clean', mime_type: mime, object_path: 'project_x/media_0002/a' };
      return { media_id: 'media_0002', status: 'ready', variant: 'clean', width: p.width ?? null, height: p.height ?? null };
    },
    download: async () => bytes,
  } });
  const input = { project_id: 'project_x', media_id: 'media_0002', idempotency_key: 'finalize-decode-0002' };
  await assert.rejects(finalize().run(make('image/jpeg', Buffer.from('not a jpeg')), input), error => error.message === 'upload_check_failed' && error.problems[0] === 'invalid');

  seen.length = 0;
  const out = await finalize().run(make('image/png', await noisy(64, 48)), input);
  const fin = seen.find(s => s.action === 'finalize_media_upload').p;
  assert.deepEqual([fin.width, fin.height, fin.idempotency_key], [64, 48, 'finalize-decode-0002']);
  assert.deepEqual([out.data.width, out.data.height, out.data.status], [64, 48, 'ready']);
});

test('finalize_media_upload: a video upload skips the image check and sends no dimensions', async () => {
  const seen = [];
  const ctx = { owner: 'user_owner', repo: {
    media: async (owner, action, p) => {
      seen.push({ action, p });
      if (action === 'media_capability') return { media_id: 'media_0003', status: 'pending', variant: 'clean', mime_type: 'video/mp4', object_path: 'project_x/media_0003/a.mp4' };
      return { media_id: 'media_0003', status: 'ready' };
    },
    download: async () => assert.fail('a video must not be downloaded for the image check'),
  } };
  const out = await finalize().run(ctx, { project_id: 'project_x', media_id: 'media_0003', idempotency_key: 'finalize-video-0003' });
  const fin = seen.find(s => s.action === 'finalize_media_upload').p;
  assert.equal('width' in fin, false);
  assert.equal(out.data.status, 'ready');
});

test('finalize_media_upload schema: width and height are not accepted from the caller', () => {
  const base = { project_id: 'project_x', media_id: 'media_' + 'a'.repeat(32), idempotency_key: 'finalize-schema-0004' };
  assert.equal(schemas.finalize_media_upload.safeParse(base).success, true);
  assert.equal(schemas.finalize_media_upload.safeParse({ ...base, width: 1, height: 1 }).success, false);
});
