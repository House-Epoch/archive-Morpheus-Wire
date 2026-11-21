import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import sharp from 'sharp';

// GUIDES (EJ 2026-10-26): the images every project's generations start from are permanent assets of this service, built once
// (scripts/build-guides.mjs), shipped in assets/guides and pinned here by size and sha256. Every project uses the same bytes:
// a guide is checked before each use and never redrawn at run time, so its lines and cells, and the cut that follows, are
// the same for every sheet and every storyboard. Black lines are 3 px thick (EJ: "worst case 3 px").
//   cast_turnaround   image 1 of every cast turnaround (the Story House cast frame 168:2247, its cells and labels)
//   cast_mannequin    image 1 of every cast turnaround generation: the same lines with a grey mannequin stand-in in every cell, no text
//   storyboard_grid   the 2×2 grid every storyboard's cell guide is written on (2016×1134, cells 1008×567)
//   storyboard_single the one-cell grid of a frame redo (1008×567)
//   comic_page_<n>    a comic page's panel grid, 2:3 (1024×1536), for 1, 2, 4 or 6 panels (layout-sheet.js panelGrid)
export const GUIDE_LINE = 3;
// The cast frame's lines, each centered in the frame's own 6 px gap (dissect.js cuts the cells between them).
export const CAST_GUIDE_LINES = Object.freeze({ width: 2048, height: 1152,
  x: Object.freeze({ front_back: 647, back_right: 1295, e1_e2: 1548, e2_e3: 1799 }), y: Object.freeze({ eyes_icon: 199, icon_strip: 951 }) });
// THE CUT IS THE GUIDE (EJ 2026-10-26): every dissect box is computed here from the same lines the guide is drawn with, so a cell is
// exactly the space between two lines, never a typed box that can drift from the drawing. A line at `a` covers a .. a+GUIDE_LINE-1.
const between = (a, b) => ({ start: a + GUIDE_LINE, size: b - a - GUIDE_LINE });
const box = (x, y) => Object.freeze({ x: x.start, y: y.start, w: x.size, h: y.size });
// The cast sheet's cells: the outer border lines sit at 0 and at width/height minus one line.
export const CAST_CELLS = (() => {
  const { width: W, height: H, x, y } = CAST_GUIDE_LINES, R = W - GUIDE_LINE, B = H - GUIDE_LINE;
  const full = between(0, B), right = between(x.back_right, R);
  return Object.freeze({
    front: box(between(0, x.front_back), full), back: box(between(x.front_back, x.back_right), full),
    eyes: box(right, between(0, y.eyes_icon)), icon: box(right, between(y.eyes_icon, y.icon_strip)), strip: box(right, between(y.icon_strip, B)),
    profile_left: box(between(x.back_right, x.e1_e2), between(y.icon_strip, B)), profile_right: box(between(x.e1_e2, x.e2_e3), between(y.icon_strip, B)),
    back_head: box(between(x.e2_e3, R), between(y.icon_strip, B)),
  });
})();
// A grid guide's cells (layout-sheet.js geometry): each cell draws its own edge lines inside itself, so its clear inside is the cell
// less one line on every side.
export function gridCells({ width, height, cols, rows }) {
  const cw = width / cols, ch = height / rows;
  return Array.from({ length: cols * rows }, (_, i) => {
    const x = Math.round((i % cols) * cw), y = Math.round(Math.floor(i / cols) * ch);
    const w = Math.round(((i % cols) + 1) * cw) - x, h = Math.round((Math.floor(i / cols) + 1) * ch) - y;
    return Object.freeze({ x: x + GUIDE_LINE, y: y + GUIDE_LINE, w: w - 2 * GUIDE_LINE, h: h - 2 * GUIDE_LINE });
  });
}
export const STORYBOARD_GRIDS = Object.freeze({
  storyboard_grid: Object.freeze({ file: 'storyboard-grid-2016x1134.png', width: 2016, height: 1134, cols: 2, rows: 2 }),
  storyboard_single: Object.freeze({ file: 'storyboard-single-1008x567.png', width: 1008, height: 567, cols: 1, rows: 1 }),
  comic_page_1: Object.freeze({ file: 'comic-page-1-1024x1536.png', width: 1024, height: 1536, cols: 1, rows: 1 }),
  comic_page_2: Object.freeze({ file: 'comic-page-2-1024x1536.png', width: 1024, height: 1536, cols: 2, rows: 1 }),
  comic_page_4: Object.freeze({ file: 'comic-page-4-1024x1536.png', width: 1024, height: 1536, cols: 2, rows: 2 }),
  comic_page_6: Object.freeze({ file: 'comic-page-6-1024x1536.png', width: 1024, height: 1536, cols: 2, rows: 3 }),
});
export const GUIDES = Object.freeze({
  cast_turnaround: Object.freeze({ file: 'cast-guide-2048x1152.png', width: 2048, height: 1152, bytes: 42207, sha256: '4975d15851bde8794242cfec796010ec01cb3d1876e2c9ef7b8f243148dd1dfd' }),
  cast_mannequin: Object.freeze({ file: 'cast-mannequin-2048x1152.png', width: 2048, height: 1152, bytes: 1484196, sha256: 'fd8121db5cf948c30e09d81a1194df3fef8f27a0b49010880158395dfd110ece' }),
  storyboard_grid: Object.freeze({ file: STORYBOARD_GRIDS.storyboard_grid.file, width: 2016, height: 1134, bytes: 12849, sha256: 'e8dbd81e5cbcef09078e228b9057ebe41b20af3316077e5ef31ae66856ee6852' }),
  storyboard_single: Object.freeze({ file: STORYBOARD_GRIDS.storyboard_single.file, width: 1008, height: 567, bytes: 3199, sha256: 'f5372f9b0446d0b333080deacd3546c1766c619edea0a69a2c64dfae1cd2157f' }),
  comic_page_1: Object.freeze({ file: STORYBOARD_GRIDS.comic_page_1.file, width: 1024, height: 1536, bytes: 8775, sha256: '8a12e0e79e8acf64ae7193596f2ed16f8f7cab3227a8f5267198ca60efb81ead' }),
  comic_page_2: Object.freeze({ file: STORYBOARD_GRIDS.comic_page_2.file, width: 1024, height: 1536, bytes: 11306, sha256: '72e1be90db5ca62d221be9a0c86410cfc6a06a6493d835e63454f6f39fb49aba' }),
  comic_page_4: Object.freeze({ file: STORYBOARD_GRIDS.comic_page_4.file, width: 1024, height: 1536, bytes: 11342, sha256: '996eafcb6c034513549f5d4f0d85d158b6229250716be5a06fe9b75c100e1419' }),
  comic_page_6: Object.freeze({ file: STORYBOARD_GRIDS.comic_page_6.file, width: 1024, height: 1536, bytes: 11357, sha256: '33293f0ee66fde427d02dc5ca7f0797f11a0e61f8fcc59af48f90bcdc126a946' }),
});
const fail = (message, status = 500) => Object.assign(Error(message), { status });
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const verified = new Map();

// A guide's bytes, verified: exact size and hash, a real PNG of its pinned size that decodes fully. A changed file never reaches a
// provider (guide_changed).
export async function guideBytes(name) {
  const g = GUIDES[name];
  if (!g) throw fail('guide_unknown', 400);
  if (verified.has(name)) return verified.get(name);
  const bytes = await readFile(new URL('../../../assets/guides/' + g.file, import.meta.url));
  if (bytes.length !== g.bytes || hash(bytes) !== g.sha256 || !bytes.subarray(0, 8).equals(PNG_SIGNATURE)) throw fail('guide_changed');
  const meta = await sharp(bytes, { failOn: 'error', limitInputPixels: 80_000_000 }).metadata();
  if (meta.format !== 'png' || meta.width !== g.width || meta.height !== g.height) throw fail('guide_changed');
  await sharp(bytes).raw().toBuffer();
  verified.set(name, bytes);
  return bytes;
}

// A guide as a media item of the project, for a provider input. Media rows belong to one project, so each project holds a
// hidden copy of the same pinned bytes, made once (the key is the owner, the project and the guide's hash) and checked by hash.
// Hidden from the person's media list (metadata.internal); never linked to a node, so never tagged.
export async function guideMediaId(ctx, project_id, name, { legacyKey } = {}) {
  const g = GUIDES[name];
  const bytes = await guideBytes(name);
  const key = legacyKey ?? hash(Buffer.from(JSON.stringify([ctx.owner, project_id, g.sha256, 'guide/' + name]))).slice(0, 40);
  const reservation = await ctx.repo.media(ctx.owner, 'reserve_media_upload', { project_id, idempotency_key: 'guide-' + key,
    filename: g.file.replace(/-/g, '_'), mime_type: 'image/png', size: bytes.length,
    metadata: { kind: 'morpheus.service_asset/v1', asset: name, sha256: g.sha256, internal: true } });
  let media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id: reservation.media_id });
  if (media.status === 'pending') {
    await ctx.repo.store(media.object_path, bytes, 'image/png');
    await ctx.repo.media(ctx.owner, 'finalize_media_upload', { project_id, media_id: media.media_id, idempotency_key: 'guide-fin-' + key,
      sha256: g.sha256, width: g.width, height: g.height });
    media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id: reservation.media_id });
  }
  if (media.status !== 'ready' || media.sha256 !== g.sha256) throw fail('guide_not_ready', 409);
  return media.media_id;
}
