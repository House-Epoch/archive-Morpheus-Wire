import {test} from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { generationCopy } from '../src/core/execution/links.js';
import { tagReference, tagStyleReference } from '../src/core/execution/image-preparation.js';
import { stack } from './stack.js';

const source = () => sharp({create:{width:480,height:320,channels:3,background:'#b2c3d4'}}).png().toBuffer();

// A fake owner context: one clean original in the media capability view, its bytes behind repo.download, a tagged slot from
// derive_reserve, and a record of every repo call so a test can prove what was read and what was stored.
const fakeCtx = (media, bytes, objects = new Map()) => {
  const calls = [];
  const repo = {
    media: async (owner, kind, p) => { calls.push(['media', kind, p]); return kind === 'derive_reserve' ? { media_id: 'media_tag', object_path: 'p/media_tag/tagged.png', status: 'pending' } : media; },
    download: async path => { calls.push(['download', path]); return objects.get(path) ?? bytes; },
    store: async (...a) => { calls.push(['store', ...a]); objects.set(a[0], a[1]); },
  };
  return { ctx: { owner: 'user_nik', repo }, calls, objects };
};
const clean = (over = {}) => ({ media_id: 'media_ref', project_id: 'proj_1', object_path: 'p/ref.png', mime_type: 'image/png',
  status: 'ready', variant: 'clean', sha256: 'abc123', tagged: null, ...over });

test('a generation copy of a reference is the name-tagged image, stamped from the original and stored once as its tagged variant', async () => {
  const original = await source();
  const { ctx, calls } = fakeCtx(clean(), original);
  const copy = await generationCopy(ctx, 'proj_1', 'media_ref', { role: 'reference', node: 'character_julie', label: 'JULIE' });
  const expected = await tagReference(original, { label: 'JULIE', cid: 'character_julie', sourceRevision: 'abc123' });
  assert.equal(copy.sha256, expected.sha256);
  assert.equal(copy.mime_type, 'image/png');
  assert.equal(copy.label, 'JULIE');
  assert.notDeepEqual(copy.bytes, original);
  assert.deepEqual([(await sharp(copy.bytes).metadata()).width, (await sharp(copy.bytes).metadata()).height], [480, 320]);
  // Store both (EJ 2026-10-26): the tagged variant is reserved, stored and finalized; never a link.
  assert.deepEqual(calls.map(c => (c[0] === 'media' ? c[1] : c[0])), ['media_capability', 'download', 'derive_reserve', 'store', 'derive_finalize']);
  const reserve = calls.find(c => c[1] === 'derive_reserve')[2];
  assert.equal(reserve.clean_media_id, 'media_ref');
  assert.equal(reserve.metadata.internal, true);
  assert.equal(calls.find(c => c[0] === 'store')[1], 'p/media_tag/tagged.png');
  assert.equal(calls.some(c => c[1] === 'node_link'), false);
  assert.equal(copy.stored, true);
});

test('a stored tagged copy carrying the same tag is read back, not stamped; a new label stamps it again and replaces it in place', async () => {
  const original = await source();
  const first = fakeCtx(clean(), original);
  await generationCopy(first.ctx, 'proj_1', 'media_ref', { role: 'reference', node: 'character_julie', label: 'JULIE' });
  const key = first.calls.find(c => c[1] === 'derive_reserve')[2].metadata.tag_key;
  const tagged = { media_id: 'media_tag', object_path: 'p/media_tag/tagged.png', status: 'ready', mime_type: 'image/png', metadata: { tag_key: key, label: 'JULIE' } };
  const again = fakeCtx(clean({ tagged }), original, first.objects);
  const read = await generationCopy(again.ctx, 'proj_1', 'media_ref', { role: 'reference', node: 'character_julie', label: 'JULIE' });
  assert.deepEqual(again.calls.map(c => (c[0] === 'media' ? c[1] : c[0])), ['media_capability', 'download']);
  assert.equal(again.calls[1][1], 'p/media_tag/tagged.png', 'the stored tagged copy, not the original');
  assert.deepEqual(read.bytes, first.objects.get('p/media_tag/tagged.png'));
  const renamed = fakeCtx(clean({ tagged }), original, first.objects);
  const copy = await generationCopy(renamed.ctx, 'proj_1', 'media_ref', { role: 'reference', node: 'character_julie', label: 'JULES' });
  assert.equal(copy.label, 'JULES');
  assert.deepEqual(renamed.calls.filter(c => c[0] === 'store').map(c => c[1]), ['p/media_tag/tagged.png'], 'replaced in place, no new row');
  assert.equal(renamed.calls.some(c => c[1] === 'derive_reserve'), false);
  // EJ Q4: the row records the tag the replaced copy now carries (derive_retag, v21), so a restart never serves the old tag.
  const retag = renamed.calls.find(c => c[1] === 'derive_retag')[2];
  assert.deepEqual([retag.media_id, retag.metadata.label, retag.sha256], ['media_tag', 'JULES', copy.sha256]);
  assert.notEqual(retag.metadata.tag_key, key);
});

test('a tagged copy that cannot be stored is still handed to the generation', async () => {
  const original = await source();
  const { ctx } = fakeCtx(clean(), original);
  ctx.repo.store = async () => { throw Error('storage_offline'); };
  const copy = await generationCopy(ctx, 'proj_1', 'media_ref', { role: 'reference', node: 'character_julie', label: 'JULIE' });
  assert.equal(copy.stored, false);
  assert.equal(copy.label, 'JULIE');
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
  assert.equal(calls.filter(c => c[0] === 'store').length, 1, 'stored once as its tagged variant');
});

test('the style tag is a straight full-width yellow banner on the top edge with the text inside it, nothing else changed', async () => {
  for (const [w, h] of [[480, 320], [1376, 768], [1024, 1008], [160, 120]]) {
    const original = await sharp({ create: { width: w, height: h, channels: 3, background: '#b2c3d4' } }).png().toBuffer();
    const tagged = await tagStyleReference(original);
    const { data, info } = await sharp(tagged.bytes).removeAlpha().raw().toBuffer({ resolveWithObject: true });
    assert.deepEqual([info.width, info.height], [w, h]);
    const px = (x, y) => [...data.subarray((y * w + x) * 3, (y * w + x) * 3 + 3)];
    const band = Math.max(28, Math.round(Math.min(w, h) * 0.09));
    for (const x of [0, w - 1]) { assert.deepEqual(px(x, 0), [255, 212, 0], 'yellow at the top corners ' + w); assert.deepEqual(px(x, band - 1), [255, 212, 0]); }
    assert.deepEqual(px(0, band), [178, 195, 212], 'the image is untouched below the band');
    assert.deepEqual(px(w - 1, h - 1), [178, 195, 212]);
    assert.deepEqual(px(0, Math.floor(h / 2)), [178, 195, 212], 'no diagonal band through the middle');
    let dark = 0, minX = w, maxX = -1;
    for (let y = 0; y < band; y++) for (let x = 0; x < w; x++) { const p = px(x, y); if (p[0] < 80 && p[1] < 80 && p[2] < 80) { dark++; minX = Math.min(minX, x); maxX = Math.max(maxX, x); } }
    assert.ok(dark > 50, 'the text is drawn in black inside the band ' + w);
    assert.ok(minX >= 1 && maxX <= w - 2, 'the text does not overflow the width ' + w);
    for (let y = band; y < h; y += 7) for (let x = 0; x < w; x += 7) assert.deepEqual(px(x, y), [178, 195, 212]);
  }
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
