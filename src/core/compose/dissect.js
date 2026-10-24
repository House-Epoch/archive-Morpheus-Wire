import sharp from 'sharp';
import { checkImage } from '../execution/provider-output.js';

// DISSECT at known lines (04 + 12 MEDIA WIRING): no detection, no judgement. A generated image is first brought to the
// canvas it was asked for (a provider may return a slightly different size at the same ratio), then cut at fixed boxes.
const fail = m => Object.assign(Error(m), { status: 422 });
const png = img => img.png().toBuffer();
async function canvas(bytes, width, height) {
  const meta = await sharp(bytes, { failOn: 'error', limitInputPixels: 80_000_000 }).metadata();
  if (!meta.width || !meta.height) throw fail('invalid_image');
  const ratio = meta.width / meta.height, want = width / height;
  if (Math.abs(ratio - want) / want > 0.04) throw fail('unexpected_aspect_ratio');
  return meta.width === width && meta.height === height ? sharp(bytes).png().toBuffer() : sharp(bytes).resize(width, height, { fit: 'fill' }).png().toBuffer();
}
const cut = (bytes, r) => png(sharp(bytes).extract({ left: r.x, top: r.y, width: r.w, height: r.h }));

// Cast turnaround sheet 2048×1152, cut at the template's own grid (Nik, round 2; the boxes are half-open: x0 to x1 exclusive).
// A FRONT 0–645 × 0–1152 · B BACK 651–1293 × 0–1152 · D EYES 1299–2048 × 0–197 · C ICON 1299–2048 × 203–949 ·
// E strip 1299–2048 × 955–1152, split into E1 L-PROFILE 1299–1546 · E2 R-PROFILE 1552–1797 · E3 BACK HEAD 1803–2048.
// A notable mark replaces the three head crops with one MARK crop: the whole E strip. States use the same lines.
// The strip itself is always cut too: the director board (internal) reads it.
export const TURNAROUND = Object.freeze({ width: 2048, height: 1152, crops: Object.freeze({
  front: { x: 0, y: 0, w: 645, h: 1152 }, back: { x: 651, y: 0, w: 642, h: 1152 },
  icon: { x: 1299, y: 203, w: 749, h: 746 }, eyes: { x: 1299, y: 0, w: 749, h: 197 }, strip: { x: 1299, y: 955, w: 749, h: 197 } }) });
export const HEAD_TRIO = Object.freeze(['profile_left', 'profile_right', 'back_head']);
export const HEAD_BOXES = Object.freeze({
  profile_left: { x: 1299, y: 955, w: 247, h: 197 }, profile_right: { x: 1552, y: 955, w: 245, h: 197 }, back_head: { x: 1803, y: 955, w: 245, h: 197 } });
export async function dissectTurnaround(bytes, { mark = false } = {}) {
  const sheet = await canvas(bytes, TURNAROUND.width, TURNAROUND.height);
  const out = { sheet };
  for (const [name, r] of Object.entries(TURNAROUND.crops)) out[name] = await cut(sheet, r);
  if (mark) out.mark = await cut(sheet, TURNAROUND.crops.strip);
  else for (const name of HEAD_TRIO) out[name] = await cut(sheet, HEAD_BOXES[name]);
  return out;
}

// Prop grid: N cells (base first, then each state), cols = ceil(√N), rows = ceil(N ÷ cols); generated at the supported
// ratio nearest cols:rows, spare cells white. Cell i is cut by dividing the image evenly.
export const SUPPORTED_RATIOS = Object.freeze(['1:1', '4:3', '3:4', '3:2', '2:3', '16:9', '9:16', '21:9']);
const value = r => { const [a, b] = r.split(':').map(Number); return a / b; };
export function propGridShape(n) {
  if (!Number.isInteger(n) || n < 1 || n > 36) throw Object.assign(Error('invalid_prop_grid'), { status: 400 });
  const cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
  const want = cols / rows;
  const aspect_ratio = SUPPORTED_RATIOS.reduce((best, r) => (Math.abs(Math.log(value(r) / want)) < Math.abs(Math.log(value(best) / want)) ? r : best));
  return { cells: n, cols, rows, aspect_ratio };
}
// The canvas is the supported ratio of the shape (within 4 %). Cells are square: side = the smaller of the column and row pitch,
// so nothing overflows; the grid sits top-left and the rest of the canvas is white padding. Only the first N cells are cut.
export async function dissectPropGrid(bytes, n) {
  const shape = propGridShape(n), { cols, rows } = shape;
  const meta = await sharp(bytes, { failOn: 'error', limitInputPixels: 80_000_000 }).metadata();
  if (!meta.width || !meta.height) throw fail('invalid_image');
  const want = value(shape.aspect_ratio), ratio = meta.width / meta.height;
  if (Math.abs(ratio - want) / want > 0.04) throw fail('unexpected_aspect_ratio');
  const side = Math.floor(Math.min(meta.width / cols, meta.height / rows));
  const cells = [];
  for (let i = 0; i < n; i++) cells.push(await cut(bytes, { x: (i % cols) * side, y: Math.floor(i / cols) * side, w: side, h: side }));
  return cells;
}

// Storyboard grid 3024×1296 (21:9): 3×2 cells of 1008×648, read left to right, top row first. Each cell is trimmed 40 px
// top and 41 px bottom → 1008×567 (16:9, the stored ORIGINAL frame), then upscaled to 1088×612 for the director board.
export const STORYBOARD = Object.freeze({ width: 3024, height: 1296, cols: 3, rows: 2, cell: { w: 1008, h: 648 }, trim: { top: 40, bottom: 41 },
  frame: { w: 1008, h: 567 }, board_frame: { w: 1088, h: 612 } });
export const frameBox = i => ({ x: (i % 3) * STORYBOARD.cell.w, y: Math.floor(i / 3) * STORYBOARD.cell.h + STORYBOARD.trim.top, w: STORYBOARD.frame.w, h: STORYBOARD.frame.h });
// Each cut frame gets the basic checks on its own: it decodes, is 16:9 after the trim, and is not blank (checkImage). A frame
// that fails is kept and marked in problems (ok false) so the review shows it; the other frames continue as cut.
export async function dissectStoryboard(bytes, count = 6) {
  if (!Number.isInteger(count) || count < 1 || count > 6) throw Object.assign(Error('invalid_request'), { status: 400 });
  const grid = await canvas(bytes, STORYBOARD.width, STORYBOARD.height);
  const frames = [];
  for (let i = 0; i < count; i++) {
    const original = await cut(grid, frameBox(i));
    const { problems } = await checkImage(original, { expectRatio: STORYBOARD.frame.w / STORYBOARD.frame.h });
    frames.push({ index: i, original, board: await upscale(original), problems, ok: problems.length === 0 });
  }
  return frames;
}
export const upscale = bytes => png(sharp(bytes).resize(STORYBOARD.board_frame.w, STORYBOARD.board_frame.h, { fit: 'fill', kernel: 'lanczos3' }));
// The person sees small WebP frames (CDN); the originals stay unmarked.
export const previewWebp = (bytes, width = 640) => sharp(bytes).resize({ width, withoutEnlargement: true }).webp({ quality: 80 }).toBuffer();
