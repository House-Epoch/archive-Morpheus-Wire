import test from 'node:test';
import assert from 'node:assert/strict';
import { writeFile, readFile } from 'node:fs/promises';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { INLINE_MAX_IMAGES, INLINE_EMBED_MAX_BYTES, mediaIdsIn } from '../src/core/inline-media.js';
import { CHAT_THUMBNAIL, MEDIA_LINK_TTL_SECONDS, linkWindow } from '../src/core/chat-preview.js';

const solid = (width, height, background) => sharp({ create: { width, height, channels: 4, background } }).png().toBuffer();
const big = (width, height) => solid(width, height, { r: 200, g: 40, b: 40, alpha: 0.5 });
// A fake FFmpeg: writes one solid frame to the output path (the last argument).
const frame = (background = '#0000ff') => async args => { await writeFile(args.at(-1), await solid(640, 360, background)); };
const text = r => r.content.filter(c => c.type === 'text').map(c => c.text).join('\n');
const derivatives = s => s.db.query("select name from storage.objects where name like '%.chat-preview.webp'").then(r => r.rows.map(x => x.name));
const dominant = async block => {
  const { data, info } = await sharp(Buffer.from(block.data, 'base64')).raw().toBuffer({ resolveWithObject: true });
  return data[0] > data[info.channels - 1] ? 'red' : 'blue';
};

async function boot(t, runFfmpeg) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token }, runFfmpeg }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  let n = 0;
  const paths = new Map();
  const put = async (bytes, mime_type = 'image/png', filename = 'image.png', metadata) => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename, mime_type, size: bytes.length, ...(metadata ? { metadata } : {}), idempotency_key: 'inl-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, mime_type);
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'inl-f-' + n + '-' + Date.now() });
    paths.set(m.media_id, m.object_path);
    return m.media_id;
  };
  const internal = (name, args) => fetch(s.url + '/internal/native_media', { method: 'POST',
    headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': users[0] },
    body: JSON.stringify({ action: 'call', name, arguments: args, scopes: ['projects:read', 'projects:write', 'media:read', 'media:write'] }) }).then(r => r.json());
  return { s, put, paths, internal };
}

test('mediaIdsIn finds result media in order and skips job inputs', () => {
  const ids = [...mediaIdsIn({ media_id: 'a', media: [{ media_id: 'b' }, { media_id: 'a' }], inputs_bound: [{ media_id: 'x' }], jobs: [{ preview: { media_id: 'c' } }] })];
  assert.deepEqual(ids, ['a', 'b', 'c']);
});

test('an image comes back as the cached WebP derivative, made once and reused; no JPEG path remains', async t => {
  const { s, put, paths } = await boot(t);
  const id = await put(await big(3000, 1500));
  const first = await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'chatgpt' });
  assert.equal(first.isError, undefined, text(first));
  const image = first.content.find(c => c.type === 'image');
  assert.equal(image.mimeType, 'image/webp');
  const m = await sharp(Buffer.from(image.data, 'base64')).metadata();
  assert.deepEqual([m.format, m.width, m.height], ['webp', CHAT_THUMBNAIL.width, CHAT_THUMBNAIL.width / 2]);
  assert.deepEqual(await derivatives(s), [paths.get(id) + '.chat-preview.webp'], 'one private derivative beside the original');
  // With the original gone, a second call can only succeed from the stored derivative: nothing is rendered again.
  await s.repo.remove(paths.get(id));
  const second = await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'chatgpt' });
  assert.equal(second.content.find(c => c.type === 'image').data, image.data);
  assert.equal((await derivatives(s)).length, 1);
  const source = await readFile(new URL('../src/core/inline-media.js', import.meta.url), 'utf8');
  assert.doesNotMatch(source, /\.jpeg\(|mimeType: 'image\/jpeg'|from 'sharp'/);
});

test('list_media returns WebP image blocks, capped, with a note for the rest', async t => {
  const { s, put } = await boot(t);
  for (let i = 0; i < INLINE_MAX_IMAGES + 2; i++) await put(await big(1600 + i, 900));
  const r = await s.call('list_media', { project_id: PROJECT }, { client: 'chatgpt' });
  assert.equal(r.isError, undefined, text(r));
  const images = r.content.filter(c => c.type === 'image');
  assert.equal(images.length, INLINE_MAX_IMAGES);
  for (const im of images) assert.equal(im.mimeType, 'image/webp');
  assert.match(text(r), /2 more media not shown here; use list_media or get_media_delivery/);
});

test('a video returns a WebP poster cut once, the owner resource_link and the embedded clip', async t => {
  const cuts = [];
  const { s, put } = await boot(t, async args => { cuts.push(args); await frame()(args); });
  const clip = Buffer.from('pretend mp4 bytes');
  const id = await put(clip, 'video/mp4', 'clip.mp4');
  const r = await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'chatgpt' });
  assert.equal(r.isError, undefined, text(r));
  const poster = r.content.find(c => c.type === 'image');
  assert.equal(poster.mimeType, 'image/webp');
  assert.equal((await sharp(Buffer.from(poster.data, 'base64')).metadata()).format, 'webp');
  const link = r.content.find(c => c.type === 'resource_link');
  assert.equal(link.mimeType, 'video/mp4');
  assert.equal(link.name, 'clip.mp4');
  assert.match(link.uri, /^https?:\/\//);
  const embedded = r.content.find(c => c.type === 'resource');
  assert.equal(embedded.resource.mimeType, 'video/mp4');
  assert.equal(embedded.resource.uri, link.uri);
  assert.deepEqual(Buffer.from(embedded.resource.blob, 'base64'), clip);
  await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'chatgpt' });
  assert.equal(cuts.length, 1, 'the poster frame is cut once and then reused');
});

test('a video over the embed cap keeps the resource_link and says why', async t => {
  const { s, put } = await boot(t, frame());
  const id = await put(Buffer.alloc(INLINE_EMBED_MAX_BYTES + 1, 1), 'video/mp4', 'long.mp4');
  const r = await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'chatgpt' });
  assert.equal(r.isError, undefined, text(r));
  assert.equal(r.content.filter(c => c.type === 'resource_link').length, 1);
  assert.equal(r.content.filter(c => c.type === 'resource').length, 0);
  assert.match(text(r), /is not embedded: over the 8 MB inline limit; use the link/);
});

test('audio returns the resource_link and the embedded file, no poster', async t => {
  const { s, put } = await boot(t, frame());
  const id = await put(Buffer.from('pretend mp3'), 'audio/mpeg', 'song.mp3');
  const r = await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'chatgpt' });
  assert.equal(r.isError, undefined, text(r));
  assert.equal(r.content.filter(c => c.type === 'image').length, 0);
  assert.equal(r.content.find(c => c.type === 'resource_link').mimeType, 'audio/mpeg');
  assert.equal(r.content.find(c => c.type === 'resource').resource.mimeType, 'audio/mpeg');
});

test('a stored poster inside the item folder is used; one outside it is rejected and the frame is cut instead', async t => {
  const cuts = [];
  const { s, put, paths } = await boot(t, async args => { cuts.push(args); await frame('#0000ff')(args); });
  const red = await solid(640, 360, '#ff0000');
  const other = await put(red, 'image/png', 'other.png');
  const foreign = await put(Buffer.from('v'), 'video/mp4', 'bad.mp4', { poster_path: paths.get(other) });
  const traversal = await put(Buffer.from('v'), 'video/mp4', 'trav.mp4', { poster_path: paths.get(foreign).replace(/[^/]*$/, '') + '../x.png' });
  for (const id of [foreign, traversal]) {
    const r = await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'chatgpt' });
    assert.equal(r.isError, undefined, text(r));
    assert.equal(await dominant(r.content.find(c => c.type === 'image')), 'blue', 'the foreign poster was ignored');
  }
  assert.equal(cuts.length, 2);
  const own = await put(Buffer.from('v'), 'video/mp4', 'own.mp4', { poster_path: 'placeholder' });
  const folder = paths.get(own).replace(/[^/]*$/, '');
  await s.repo.store(folder + 'poster.png', red, 'image/png');
  await s.db.query("update public.mwcp_media set metadata=jsonb_build_object('poster_path',$1::text) where media_id=$2", [folder + 'poster.png', own]);
  const r = await s.call('get_media_delivery', { project_id: PROJECT, media_id: own }, { client: 'chatgpt' });
  assert.equal(await dominant(r.content.find(c => c.type === 'image')), 'red', 'the stored poster in its own folder is used');
  assert.equal(cuts.length, 2, 'no frame was cut for it');
});

test('without FFmpeg the clip still comes back as a link and one note names the missing poster', async t => {
  const { s, put } = await boot(t, async () => { throw Object.assign(Error('assembly_unavailable'), { status: 503 }); });
  const id = await put(Buffer.from('pretend mp4'), 'video/mp4', 'clip.mp4');
  const r = await s.call('get_media_delivery', { project_id: PROJECT, media_id: id }, { client: 'chatgpt' });
  assert.equal(r.isError, undefined, text(r));
  assert.equal(r.content.filter(c => c.type === 'image').length, 0);
  assert.equal(r.content.filter(c => c.type === 'resource_link').length, 1);
  assert.match(text(r), /No poster frame for /);
});

test('an unreadable image keeps its link and names the reason', async t => {
  const { s, put } = await boot(t);
  const broken = await put(Buffer.from('not an image at all'), 'image/png', 'broken.png');
  const b = await s.call('get_media_delivery', { project_id: PROJECT, media_id: broken }, { client: 'chatgpt' });
  assert.equal(b.isError, undefined, 'a failed preview does not fail the tool');
  assert.match(text(b), /Preview unavailable for /);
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

test('/internal/native_media carries the WebP image block in a top-level content array', async t => {
  const { put, internal } = await boot(t);
  const id = await put(await big(2000, 1000));
  const reply = await internal('get_media_delivery', { project_id: PROJECT, media_id: id });
  assert.ok(Array.isArray(reply.content), JSON.stringify(reply).slice(0, 200));
  const image = reply.content.find(c => c.type === 'image');
  assert.equal(image.mimeType, 'image/webp');
  assert.equal((await sharp(Buffer.from(image.data, 'base64')).metadata()).width, CHAT_THUMBNAIL.width);
  assert.equal(reply.data.media_id, id);
  assert.ok(JSON.stringify(reply).length < 16 * 1024 * 1024);
});
