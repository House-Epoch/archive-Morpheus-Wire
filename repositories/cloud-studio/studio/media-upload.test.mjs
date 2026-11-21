import test from 'node:test';
import assert from 'node:assert/strict';
import { imageSize, uploadMedia } from './media.mjs';

const P = 'project_julie_opening';
const MEDIA = 'media_' + 'b'.repeat(32);
const SIGNED = 'https://storage.example/object/upload/sign/media/x?token=tok_1';
const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0x0d, 0x49, 0x48, 0x44, 0x52, 0, 0, 0, 3, 0, 0, 0, 2, 8, 6, 0, 0, 0]);
const FILE = { bytes: PNG, mime_type: 'image/png', filename: 'img_' + 'c'.repeat(32) + '.png' };

// A fake Morpheus Wire: records every call, answers reserve with the signed upload target in _meta.upload.
function fakeMw({ fail = {}, reserveMeta = { upload: { path: 'p/x.png', token: 'tok_1', signedUrl: SIGNED } }, final = { status: 'ready', width: 3, height: 2 }, reserveData = { media_id: MEDIA, status: 'pending' } } = {}) {
  const calls = [];
  return {
    calls,
    async call(name, args) {
      calls.push({ name, args });
      if (fail[name]) throw new Error(fail[name]);
      if (name === 'reserve_media_upload') return { structuredContent: { ...reserveData, project_id: P }, content: [{ type: 'text', text: 'ok' }], _meta: reserveMeta };
      if (name === 'finalize_media_upload') return { structuredContent: { project_id: P, media_id: MEDIA, ...final }, content: [{ type: 'text', text: 'ok' }] };
      throw new Error('unexpected ' + name);
    },
  };
}

// A fake storage PUT: records the request and answers with the given status (or throws when status is an Error).
function fakePut(status = 200) {
  const puts = [];
  const fetchImpl = async (url, init) => {
    puts.push({ url, method: init.method, headers: init.headers, body: Buffer.from(init.body) });
    if (status instanceof Error) throw status;
    return new Response(null, { status });
  };
  return { puts, fetchImpl };
}

async function codeOf(promise) {
  try { await promise; } catch (error) { return error; }
  assert.fail('expected a coded error');
}

test('uploadMedia: reserve, PUT the bytes to the signed URL, then finalize; returns media_id and size', async () => {
  const mw = fakeMw();
  const put = fakePut(200);
  const out = await uploadMedia(mw, P, { ...FILE, idempotency_key: 'image-upload-test-1' }, { fetchImpl: put.fetchImpl });
  assert.deepEqual(out, { media_id: MEDIA, width: 3, height: 2 });
  assert.deepEqual(mw.calls.map(c => c.name), ['reserve_media_upload', 'finalize_media_upload']);
  assert.deepEqual(mw.calls[0].args, { project_id: P, idempotency_key: 'image-upload-test-1:reserve', filename: FILE.filename, mime_type: 'image/png', size: PNG.length });
  // finalize takes only the keys its MCP schema allows (project_id, idempotency_key, media_id): it is strict.
  assert.deepEqual(mw.calls[1].args, { project_id: P, idempotency_key: 'image-upload-test-1:finalize', media_id: MEDIA });
  assert.equal(put.puts.length, 1);
  assert.equal(put.puts[0].url, SIGNED);
  assert.equal(put.puts[0].method, 'PUT');
  assert.equal(put.puts[0].headers['Content-Type'], 'image/png');
  assert.ok(put.puts[0].body.equals(PNG));
});

// Morpheus Wire's real answer to the Studio host (tier 2, chat_exposed surface, src/core/surfaces.js render): markdown text with the
// summary and the receipt fields, no structuredContent; the signed upload target stays in _meta.upload.
test('uploadMedia: a markdown-only reserve and finalize (the Studio\'s chat_exposed surface) still uploads', async () => {
  const calls = [];
  const mw = {
    async call(name, args) {
      calls.push({ name, args });
      if (name === 'reserve_media_upload') return { content: [{ type: 'text', text: `Reserved an upload slot for ${args.filename}.\n\n- media_id: ${MEDIA}\n- status: pending\n- mime_type: image/png` }], _meta: { upload: { path: 'p/x.png', token: 'tok_1', signedUrl: SIGNED }, returnDisplay: '' } };
      if (name === 'finalize_media_upload') return { content: [{ type: 'text', text: `Upload ready.\n\n- media_id: ${MEDIA}\n- status: ready` }] };
      throw new Error('unexpected ' + name);
    },
  };
  const put = fakePut(200);
  const out = await uploadMedia(mw, P, FILE, { fetchImpl: put.fetchImpl });
  assert.deepEqual(out, { media_id: MEDIA, width: 3, height: 2 });
  assert.deepEqual(calls.map(c => c.name), ['reserve_media_upload', 'finalize_media_upload']);
  assert.equal(calls[1].args.media_id, MEDIA);
  assert.equal(put.puts.length, 1);
});

test('uploadMedia: a text answer naming two different media ids is not guessed from', async () => {
  const other = 'media_' + 'd'.repeat(32);
  const mw = { async call() { return { content: [{ type: 'text', text: `${MEDIA} and ${other}` }], _meta: { upload: { signedUrl: SIGNED } } }; } };
  const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: fakePut(200).fetchImpl }));
  assert.equal(error.message, 'upload_reserve_failed');
});

test('uploadMedia: width and height come from the image header when finalize does not return them', async () => {
  const mw = fakeMw({ final: { status: 'ready' } });
  const out = await uploadMedia(mw, P, FILE, { fetchImpl: fakePut(200).fetchImpl });
  assert.deepEqual(out, { media_id: MEDIA, width: 3, height: 2 });
});

test('uploadMedia: reserve failure stops before any PUT or finalize', async () => {
  const mw = fakeMw({ fail: { reserve_media_upload: 'quota_exceeded' } });
  const put = fakePut(200);
  const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: put.fetchImpl }));
  assert.equal(error.message, 'upload_reserve_failed');
  assert.equal(error.status, 502);
  assert.equal(put.puts.length, 0);
  assert.deepEqual(mw.calls.map(c => c.name), ['reserve_media_upload']);
});

test('uploadMedia: a reserve result without an upload target is upload_capability_missing', async () => {
  const mw = fakeMw({ reserveMeta: {} });
  const put = fakePut(200);
  const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: put.fetchImpl }));
  assert.equal(error.message, 'upload_capability_missing');
  assert.equal(put.puts.length, 0);
});

test('uploadMedia: a reserve result without a valid media_id is upload_reserve_failed', async () => {
  const mw = fakeMw({ reserveData: { media_id: 'not-a-media-id' } });
  const put = fakePut(200);
  const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: put.fetchImpl }));
  assert.equal(error.message, 'upload_reserve_failed');
  assert.equal(put.puts.length, 0);
});

test('uploadMedia: a non-2xx PUT is upload_put_failed with the storage status, and no finalize', async () => {
  const mw = fakeMw();
  const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: fakePut(403).fetchImpl }));
  assert.equal(error.message, 'upload_put_failed');
  assert.equal(error.upload_status, 403);
  assert.equal(error.status, 502);
  assert.deepEqual(mw.calls.map(c => c.name), ['reserve_media_upload']);
});

test('uploadMedia: a PUT that throws (network) is upload_put_failed', async () => {
  const mw = fakeMw();
  const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: fakePut(new Error('socket hang up')).fetchImpl }));
  assert.equal(error.message, 'upload_put_failed');
  assert.equal(mw.calls.length, 1);
});

test('uploadMedia: finalize failure is upload_finalize_failed', async () => {
  const mw = fakeMw({ fail: { finalize_media_upload: 'size_mismatch' } });
  const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: fakePut(200).fetchImpl }));
  assert.equal(error.message, 'upload_finalize_failed');
  assert.equal(error.status, 502);
});

test('uploadMedia: finalize that does not return ready is upload_not_ready (409)', async () => {
  const mw = fakeMw({ final: { status: 'pending' } });
  const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: fakePut(200).fetchImpl }));
  assert.equal(error.message, 'upload_not_ready');
  assert.equal(error.status, 409);
});

test('uploadMedia: rejects bad input before any call', async () => {
  const cases = [
    { ...FILE, bytes: Buffer.alloc(0) },
    { ...FILE, mime_type: 'application/pdf' },
    { ...FILE, filename: '../escape.png' },
    { ...FILE, bytes: 'not bytes' },
  ];
  for (const input of cases) {
    const mw = fakeMw();
    const error = await codeOf(uploadMedia(mw, P, input, { fetchImpl: fakePut(200).fetchImpl }));
    assert.equal(error.message, 'upload_invalid', JSON.stringify({ ...input, bytes: '…' }));
    assert.equal(error.status, 400);
    assert.equal(mw.calls.length, 0);
  }
});

test('imageSize reads PNG, JPEG and WebP headers and returns null for other bytes', () => {
  assert.deepEqual(imageSize(PNG), { width: 3, height: 2 });
  const jpeg = Buffer.from([0xff, 0xd8, 0xff, 0xc0, 0x00, 0x11, 0x08, 0x00, 0x02, 0x00, 0x03, 0, 0, 0, 0, 0]);
  assert.deepEqual(imageSize(jpeg), { width: 3, height: 2 });
  const webp = Buffer.alloc(32);
  webp.write('RIFF', 0, 'ascii'); webp.write('WEBP', 8, 'ascii'); webp.write('VP8X', 12, 'ascii');
  webp.writeUIntLE(99, 24, 3); webp.writeUIntLE(49, 27, 3);
  assert.deepEqual(imageSize(webp), { width: 100, height: 50 });
  assert.equal(imageSize(Buffer.from('not an image at all, just text')), null);
});

test('uploadMedia: a Morpheus Wire refusal of the upload tools is media_upload_unavailable (503), with no PUT', async () => {
  for (const message of ['unknown_tool', 'reserve_media_upload is not available', 'This connection lacks media:write. Reconnect to grant it.']) {
    const mw = fakeMw({ fail: { reserve_media_upload: message } });
    const put = fakePut(200);
    const error = await codeOf(uploadMedia(mw, P, FILE, { fetchImpl: put.fetchImpl }));
    assert.equal(error.message, 'media_upload_unavailable', message);
    assert.equal(error.status, 503);
    assert.equal(put.puts.length, 0);
  }
});

test('uploadMedia: a refused finalize is media_upload_unavailable too; an ordinary finalize failure keeps its own code', async () => {
  const refused = await codeOf(uploadMedia(fakeMw({ fail: { finalize_media_upload: 'unknown_tool' } }), P, FILE, { fetchImpl: fakePut(200).fetchImpl }));
  assert.equal(refused.message, 'media_upload_unavailable');
  const ordinary = await codeOf(uploadMedia(fakeMw({ fail: { finalize_media_upload: 'size_mismatch' } }), P, FILE, { fetchImpl: fakePut(200).fetchImpl }));
  assert.equal(ordinary.message, 'upload_finalize_failed');
});
