import {test} from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { generationCopy } from '../src/core/execution/links.js';
import { tagReference, tagStyleReference } from '../src/core/execution/image-preparation.js';
import { stack } from './stack.js';

const source = () => sharp({create:{width:480,height:320,channels:3,background:'#b2c3d4'}}).png().toBuffer();

// A fake owner context: one clean original in the media capability view, its bytes behind repo.download, and a record of
// every repo call so a test can prove that nothing was stored.
const fakeCtx = (media, bytes) => {
  const calls = [];
  const repo = {
    media: async (owner, kind, p) => { calls.push(['media', kind, p]); return media; },
    download: async path => { calls.push(['download', path]); return bytes; },
    store: async (...a) => { calls.push(['store', ...a]); },
  };
  return { ctx: { owner: 'user_nik', repo }, calls };
};
const clean = (over = {}) => ({ media_id: 'media_ref', project_id: 'proj_1', object_path: 'p/ref.png', mime_type: 'image/png',
  status: 'ready', variant: 'clean', sha256: 'abc123', tagged: null, ...over });

test('a generation copy of a reference is the name-tagged image, built in memory and stored nowhere', async () => {
  const original = await source();
  const { ctx, calls } = fakeCtx(clean(), original);
  const copy = await generationCopy(ctx, 'proj_1', 'media_ref', { role: 'reference', node: 'character_julie', label: 'JULIE' });
  const expected = await tagReference(original, { label: 'JULIE', cid: 'character_julie', sourceRevision: 'abc123' });
  assert.equal(copy.sha256, expected.sha256);
  assert.equal(copy.mime_type, 'image/png');
  assert.equal(copy.label, 'JULIE');
  assert.notDeepEqual(copy.bytes, original);
  assert.deepEqual([(await sharp(copy.bytes).metadata()).width, (await sharp(copy.bytes).metadata()).height], [480, 320]);
  // Only reads: no derive slot, no store, no media row written.
  assert.deepEqual(calls.map(c => c[0]), ['media', 'download']);
  assert.equal(calls.some(c => c[0] === 'store'), false);
  assert.equal(calls.some(c => c[1] === 'derive_reserve' || c[1] === 'node_link'), false);
});

test('the label defaults to the node name when no label is given', async () => {
  const original = await source();
  const { ctx } = fakeCtx(clean(), original);
  const copy = await generationCopy(ctx, 'proj_1', 'media_ref', { role: 'icon', node: 'character_julie' });
  assert.equal(copy.label, 'Julie');
  assert.equal(copy.sha256, (await tagReference(original, { label: 'Julie', cid: 'character_julie', sourceRevision: 'abc123' })).sha256);
});

test('a generation copy of the style reference carries the STYLE REFERENCE ONLY band, not a name label', async () => {
  const original = await source();
  const { ctx, calls } = fakeCtx(clean({ media_id: 'media_style' }), original);
  const copy = await generationCopy(ctx, 'proj_1', 'media_style', { role: 'style_ref', node: 'workspace_trailer' });
  const expected = await tagStyleReference(original);
  assert.equal(copy.sha256, expected.sha256);
  assert.equal(copy.label, 'STYLE REFERENCE ONLY');
  assert.equal(calls.some(c => c[0] === 'store'), false);
});

test('only an unmarked, ready, image original is taggable; other roles are never stamped', async () => {
  const original = await source();
  const cases = [
    [clean({ variant: 'tagged' }), 'reference'],
    [clean({ status: 'pending' }), 'reference'],
    [clean({ mime_type: 'video/mp4' }), 'reference'],
    [clean(), 'frame'],
  ];
  for (const [media, role] of cases) {
    const { ctx, calls } = fakeCtx(media, original);
    await assert.rejects(() => generationCopy(ctx, 'proj_1', media.media_id, { role, node: 'character_julie' }), /media_not_taggable/);
    assert.equal(calls.some(c => c[0] === 'download'), false, role);
  }
});

test('the copy is stamped from the original, so the same original always gives the same bytes', async () => {
  const original = await source();
  const a = await generationCopy(fakeCtx(clean(), original).ctx, 'proj_1', 'media_ref', { role: 'reference', node: 'character_julie', label: 'JULIE' });
  const b = await generationCopy(fakeCtx(clean(), original).ctx, 'proj_1', 'media_ref', { role: 'reference', node: 'character_julie', label: 'JULIE' });
  assert.equal(a.sha256, b.sha256);
  assert.deepEqual(a.bytes, b.bytes);
});

test('repo.remove deletes one stored object; a removed object is gone for every reader', async t => {
  const s = await stack(); t.after(s.close);
  const path = 'project_julie/media_gen/gen-job_0001-0.png';
  await s.repo.store(path, Buffer.from('generation copy'), 'image/png');
  assert.deepEqual(await s.repo.download(path), Buffer.from('generation copy'));
  await s.repo.remove(path);
  await assert.rejects(s.repo.download(path), /Storage unavailable/);
});
