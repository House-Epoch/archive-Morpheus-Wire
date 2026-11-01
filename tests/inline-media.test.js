import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { INLINE_MAX_IMAGES, mediaIdsIn, previewBlock } from '../src/core/inline-media.js';
import { MEDIA_LINK_TTL_SECONDS, linkWindow } from '../src/core/chat-preview.js';

const big = (width, height) => sharp({ create: { width, height, channels: 4, background: { r: 200, g: 40, b: 40, alpha: 0.5 } } }).png().toBuffer();

async function boot(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  let n = 0;
  const put = async (bytes, mime_type = 'image/png', filename = 'image.png') => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename, mime_type, size: bytes.length, idempotency_key: 'inl-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, mime_type);
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'inl-f-' + n + '-' + Date.now() });
    return m.media_id;
  };
  const internal = (name, args) => fetch(s.url + '/internal/native_media', { method: 'POST',
    headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': users[0] },
    body: JSON.stringify({ action: 'call', name, arguments: args, scopes: ['projects:read', 'projects:write', 'media:read', 'media:write'] }) }).then(r => r.json());
  return { s, put, internal };
}

test('previewBlock: a large transparent PNG becomes a JPEG image block, longest side <= 1024 px', async () => {
  const block = await previewBlock(await big(3000, 1500));
  assert.equal(block.type, 'image');
  assert.equal(block.mimeType, 'image/jpeg');
  const m = await sharp(Buffer.from(block.data, 'base64')).metadata();
  assert.deepEqual([m.format, m.width, m.height], ['jpeg', 1024, 512]);
  const small = await sharp(Buffer.from((await previewBlock(await big(300, 200))).data, 'base64')).metadata();
  assert.deepEqual([small.width, small.height], [300, 200], 'never enlarged');
});

test('mediaIdsIn finds result media in order and skips job inputs', () => {
  const ids = [...mediaIdsIn({ media_id: 'a', media: [{ media_id: 'b' }, { media_id: 'a' }], inputs_bound: [{ media_id: 'x' }], jobs: [{ preview: { media_id: 'c' } }] })];
  assert.deepEqual(ids, ['a', 'b', 'c']);
});

test('list_media returns image blocks, capped, with a note for the rest', async t => {
  const { s, put } = await boot(t);
  for (let i = 0; i < INLINE_MAX_IMAGES + 2; i++) await put(await big(1600 + i, 900));
  const r = await s.call('list_media', { project_id: PROJECT }, { client: 'chatgpt' });
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  const images = r.content.filter(c => c.type === 'image');
  assert.equal(images.length, INLINE_MAX_IMAGES);
  for (const im of images) assert.equal(im.mimeType, 'image/jpeg');
  assert.match(r.content.find(c => c.type === 'text' && /more media/.test(c.text)).text, /2 more media not previewed here; use list_media or get_media_delivery/);
});

test('a video without a stored poster stays a link and the text says so; an unreadable image keeps its link and names the reason', async t => {
  const { s, put } = await boot(t);
  const video = await put(Buffer.from('not really a video'), 'video/mp4', 'clip.mp4');
  const broken = await put(Buffer.from('not an image at all'), 'image/png', 'broken.png');
  const r = await s.call('get_media_delivery', { project_id: PROJECT, media_id: video }, { client: 'chatgpt' });
  assert.equal(r.isError, undefined);
  assert.equal(r.content.filter(c => c.type === 'image').length, 0);
  assert.match(r.content.map(c => c.text ?? '').join('\n'), /No poster frame is stored for 1 video/);
  const b = await s.call('get_media_delivery', { project_id: PROJECT, media_id: broken }, { client: 'chatgpt' });
  assert.equal(b.isError, undefined, 'a failed preview does not fail the tool');
  assert.match(b.content.map(c => c.text ?? '').join('\n'), /Preview unavailable for /);
});

test('the link lifetime is one constant: 7 days, in expires_in and in the words', async t => {
  assert.equal(MEDIA_LINK_TTL_SECONDS, 7 * 24 * 3600);
  assert.equal(linkWindow(MEDIA_LINK_TTL_SECONDS), '7 days');
  assert.equal(linkWindow(86400), '1 day');
  assert.equal(linkWindow(7200), '2 hours');
  assert.equal(linkWindow(300), '5 minutes');
  const { s, put } = await boot(t);
  const id = await put(await big(800, 600));
  const r = await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'claude' });
  assert.equal(r._meta?.['mw/payload']?.expires_in ?? JSON.parse(r.content[0].text).expires_in, MEDIA_LINK_TTL_SECONDS);
  assert.match(r.content[0].text, /7 days|expires_in/);
});

test('/internal/native_media carries the image blocks in a top-level content array', async t => {
  const { put, internal } = await boot(t);
  const id = await put(await big(2000, 1000));
  const reply = await internal('get_media_delivery', { project_id: PROJECT, media_id: id });
  assert.ok(Array.isArray(reply.content), JSON.stringify(reply).slice(0, 200));
  const image = reply.content.find(c => c.type === 'image');
  assert.equal(image.mimeType, 'image/jpeg');
  assert.ok(Math.max(...Object.values(await sharp(Buffer.from(image.data, 'base64')).metadata()).filter(Number.isInteger).slice(1, 3)) <= 1024);
  assert.equal(reply.data.media_id, id);
  assert.ok(JSON.stringify(reply).length < 16 * 1024 * 1024);
});
