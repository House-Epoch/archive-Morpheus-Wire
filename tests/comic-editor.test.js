import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { orderedPages, buildComicPdf, buildComicZip } from '../src/core/execution/comic.js';
import { starterTimeline, validateTimeline, buildRender, ffmpegArgs, planTimelineEdit } from '../src/core/execution/editor.js';
import { nativeMediaCatalog, NATIVE_MEDIA_TOOLS } from '../src/core/native-media.js';
import { SCOPES } from '../src/core/config.js';

test('comic: orderedPages orders by explicit node order and appends remaining', () => {
  const pages = [
    { node: 'page_1', title: 'One' },
    { node: 'page_2', title: 'Two' },
    { node: 'page_3', title: 'Three' },
  ];
  const out = orderedPages(pages, ['page_3', 'page_1']);
  assert.deepEqual(out.map(p => p.node), ['page_3', 'page_1', 'page_2']);
});

test('comic: buildComicPdf and buildComicZip produce valid PDF and ZIP bytes', async () => {
  const img1 = await sharp({ create: { width: 200, height: 300, channels: 3, background: { r: 240, g: 40, b: 40 } } }).png().toBuffer();
  const img2 = await sharp({ create: { width: 200, height: 300, channels: 3, background: { r: 40, g: 40, b: 240 } } }).png().toBuffer();
  const pages = [
    { node: 'page_1', title: 'Cover', bytes: img1 },
    { node: 'page_2', title: 'Scene 1', bytes: img2 },
  ];
  const pdf = await buildComicPdf(pages);
  assert.ok(pdf.subarray(0, 8).toString('latin1').startsWith('%PDF-1.4'));
  assert.ok(pdf.toString('latin1').includes('/Count 2'));
  assert.ok(pdf.toString('latin1').trimEnd().endsWith('%%EOF'));

  const zip = await buildComicZip(pages);
  assert.equal(zip.readUInt32LE(0), 0x04034b50);
  assert.ok(zip.toString('latin1').includes('001-cover.png'));
  assert.ok(zip.toString('latin1').includes('002-scene-1.png'));
  assert.ok(zip.toString('latin1').includes('manifest.json'));
});

test('editor: starterTimeline, buildRender, ffmpegArgs, and planTimelineEdit', async () => {
  const tl = starterTimeline({
    workspaceId: 'ws_1',
    title: 'Product Launch',
    aspect: '9:16',
    sources: [
      { id: 's1', media_id: 'media_1111111111', kind: 'video', duration: 3, transition: 'cut' },
      { id: 's2', media_id: 'media_2222222222', kind: 'video', duration: 4, transition: 'crossfade', transition_duration: 0.4 },
      { id: 'a1', media_id: 'media_3333333333', kind: 'audio', lane: 'music', duration: 6.6 },
    ],
  });
  const validated = validateTimeline({
    ...tl,
    text: [{ text: 'Introducing Spatial Audio', style: 'title', position: 'center', start: 0.5, duration: 2 }],
  });
  assert.equal(validated.width, 720);
  assert.equal(validated.height, 1280);
  assert.equal(validated.video.length, 2);
  assert.equal(validated.audio.length, 1);
  assert.equal(validated.text.length, 1);

  const plan = buildRender(validated);
  assert.ok(plan.filterComplex.includes('xfade=transition=fade'));
  assert.ok(plan.filterComplex.includes('drawtext='));
  const args = ffmpegArgs(plan, '/tmp/out.mp4');
  assert.ok(args.includes('-filter_complex'));

  const res = await planTimelineEdit({}, {
    project_id: 'proj_123456',
    workspace_id: 'ws_1',
    aspect: '16:9',
    sources: [{ id: 's1', media_id: 'media_1111111111', kind: 'video', duration: 5 }],
    text: [{ text: 'Hello World', style: 'caption', position: 'bottom', start: 0, duration: 2 }],
  });
  assert.equal(res.duration, 5);
  assert.equal(res.timeline.text.length, 1);
});

test('native-media catalog exposes new tools', () => {
  const catalog = nativeMediaCatalog(SCOPES);
  const names = new Set(catalog.tools.map(t => t.name));
  for (const required of ['request_image_edit', 'send_graph_note', 'start_assembly', 'read_assembly', 'export_comic_bundle', 'plan_timeline_edit', 'render_timeline_edit', 'custom_world', 'custom_scene']) {
    assert.ok(NATIVE_MEDIA_TOOLS.includes(required), `missing from NATIVE_MEDIA_TOOLS: ${required}`);
    assert.ok(names.has(required), `missing from nativeMediaCatalog: ${required}`);
  }
});
