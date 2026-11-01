import test from 'node:test';
import assert from 'node:assert/strict';
import { inlineMedia, INLINE_EMBED_MAX_BYTES } from '../src/core/inline-media.js';

const id = 'media_example';
function fixture({ mime = 'image/png', size = 4, failPreview = false, failSign = false, failDownload = false, denied = false, variant = 'clean', status = 'ready', bytes, previewBytes = Buffer.from('webp') } = {}) {
  const calls = [];
  const ctx = { owner: 'owner', repo: {
    media: async (owner, action, args) => {
      calls.push(['capability', owner, args.media_id]);
      if (denied) throw Error('forbidden');
      return { status, variant, mime_type: mime, size, object_path: 'project/' + args.media_id + '/original.png' };
    },
    derivative: async path => { calls.push(['preview', path]); if (failPreview) throw Error('preview_failed'); return previewBytes; },
    preview: async path => { calls.push(['sign', path]); if (failSign) throw Error('sign_failed'); return 'https://storage.example/' + path + '?token=scoped'; },
    download: async (path, limit) => { calls.push(['download', path, limit]); if (failDownload) throw Error('download_failed'); return bytes || Buffer.alloc(size); },
  } };
  const run = (ids = [id]) => inlineMedia(ctx, { name: 'get_media_delivery' }, { project_id: 'project' }, { data: { media: ids.map(media_id => ({ media_id })) } });
  return { run, calls };
}
test('image delivers lightweight WebP bytes as both preview and host attachment', async () => {
  const f = fixture(), blocks = await f.run();
  assert.deepEqual(blocks.map(b => b.type), ['image', 'resource_link', 'resource']);
  assert.equal(blocks[0].mimeType, 'image/webp');
  assert.equal(blocks[1].mimeType, 'image/webp');
  assert.equal(blocks[1].name, 'original.png.chat-preview.webp');
  assert.equal(blocks[1].size, 4);
  assert.equal(blocks[2].resource.uri, blocks[1].uri);
  assert.equal(blocks[2].resource.mimeType, 'image/webp');
  assert.equal(blocks[2].resource.blob, blocks[0].data);
  assert.equal(f.calls.some(c => c[0] === 'download'), false);
  assert.equal(Buffer.from(blocks[2].resource.blob, 'base64').length, 4);
  assert.equal(f.calls[0][0], 'capability');
});
test('thumbnail failure preserves the original link and attachment', async () => {
  const blocks = await fixture({ failPreview: true }).run();
  assert.deepEqual(blocks.map(b => b.type), ['resource_link', 'resource', 'text']);
  assert.match(blocks[2].text, /Preview unavailable for/);
});
test('signed-link failure preserves an already available preview', async () => {
  const blocks = await fixture({ failSign: true }).run();
  assert.deepEqual(blocks.map(b => b.type), ['image', 'text']);
  assert.match(blocks[1].text, /Media attachment unavailable/);
});
test('large and unknown-size originals still deliver only the lightweight WebP', async () => {
  for (const size of [0, INLINE_EMBED_MAX_BYTES + 1]) {
    const f = fixture({ size }), blocks = await f.run();
    assert.equal(blocks.filter(b => b.type === 'resource_link').length, 1);
    assert.equal(blocks.filter(b => b.type === 'resource').length, 1);
    assert.equal(Buffer.from(blocks.find(b => b.type === 'resource').resource.blob, 'base64').length, 4);
    assert.equal(f.calls.some(c => c[0] === 'download'), false);
  }
});
test('parallel images share the total attachment budget', async () => {
  const blocks = await fixture({ previewBytes: Buffer.alloc(3 * 1024 * 1024) }).run(['media_a', 'media_b', 'media_c', 'media_d']);
  assert.equal(blocks.filter(b => b.type === 'resource_link').length, 4);
  assert.equal(blocks.filter(b => b.type === 'resource').length, 2);
  const total = blocks.filter(b => b.type === 'resource').reduce((n,b) => n + Buffer.from(b.resource.blob, 'base64').length, 0);
  assert.ok(total <= INLINE_EMBED_MAX_BYTES);
});
test('original download failure preserves its signed link when preview also fails', async () => {
  const blocks = await fixture({ failPreview: true, failDownload: true }).run();
  assert.deepEqual(blocks.map(b => b.type), ['resource_link', 'text']);
});
test('bytes exceeding the metadata reservation are not embedded', async () => {
  const blocks = await fixture({ mime: 'audio/mpeg', size: 1, bytes: Buffer.alloc(4) }).run();
  assert.equal(blocks.some(b => b.type === 'resource'), false);
  assert.match(blocks.at(-1).text, /attachment_exceeds_reserved_bytes/);
});
test('ownership and ready-clean checks remain mandatory', async () => {
  for (const opts of [{ denied: true }, { variant: 'tagged' }, { status: 'pending' }]) {
    const f = fixture(opts), blocks = await f.run();
    assert.equal(blocks.some(b => b.type === 'image' || b.type === 'resource_link' || b.type === 'resource'), false);
    assert.equal(f.calls.some(c => c[0] === 'sign' || c[0] === 'download'), false);
  }
});
test('audio still delivers its original link and attachment', async () => {
  const blocks = await fixture({ mime: 'audio/mpeg' }).run();
  assert.deepEqual(blocks.map(b => b.type), ['resource_link', 'resource']);
});
test('video retains its poster, original link and attachment', async () => {
  const blocks = await fixture({ mime: 'video/mp4' }).run();
  assert.deepEqual(blocks.map(b => b.type), ['image', 'resource_link', 'resource']);
});
test('repeated media ids do not duplicate attachments', async () => {
  const blocks = await fixture().run([id, id]);
  assert.equal(blocks.filter(b => b.type === 'resource').length, 1);
});
