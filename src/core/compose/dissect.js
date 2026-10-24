import sharp from 'sharp';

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

// Cast turnaround sheet 2048×1152: A front 648×1152 · B back 648×1152 · C icon 752² · D eyes 752×197 · E strip 752×197
// (A and B side by side, C D E stacked in the right column). States use the same lines. E is also cut in equal thirds
// (E1 left profile · E2 right profile · E3 back of head) as extra crops; a cast with a notable mark gets one mark crop
// over E instead of the thirds. The strip itself is always cut (the director board's OPTION 2 shows E full width).
export const TURNAROUND = Object.freeze({ width: 2048, height: 1152, crops: Object.freeze({
  front: { x: 0, y: 0, w: 648, h: 1152 }, back: { x: 648, y: 0, w: 648, h: 1152 },
  icon: { x: 1296, y: 0, w: 752, h: 752 }, eyes: { x: 1296, y: 752, w: 752, h: 197 }, strip: { x: 1296, y: 949, w: 752, h: 197 } }) });
export const HEAD_TRIO = Object.freeze(['profile_left', 'profile_right', 'back_head']);
// Equal thirds of the strip (251 · 250 · 251 px): the three tile the strip exactly, no pixel left out.
export const headThirds = (box = TURNAROUND.crops.strip) => HEAD_TRIO.map((name, i) => {
  const x0 = Math.round(box.w * i / 3), x1 = Math.round(box.w * (i + 1) / 3);
  return [name, { x: box.x + x0, y: box.y, w: x1 - x0, h: box.h }];
});
export async function dissectTurnaround(bytes, { mark = false } = {}) {
  const sheet = await canvas(bytes, TURNAROUND.width, TURNAROUND.height);
  const out = { sheet };
  for (const [name, r] of Object.entries(TURNAROUND.crops)) out[name] = await cut(sheet, r);
  if (mark) out.mark = await cut(sheet, TURNAROUND.crops.strip);
  else for (const [name, r] of headThirds()) out[name] = await cut(sheet, r);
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
export async function dissectStoryboard(bytes, count = 6) {
  if (!Number.isInteger(count) || count < 1 || count > 6) throw Object.assign(Error('invalid_request'), { status: 400 });
  const grid = await canvas(bytes, STORYBOARD.width, STORYBOARD.height);
  const frames = [];
  for (let i = 0; i < count; i++) {
    const original = await cut(grid, frameBox(i));
    frames.push({ index: i, original, board: await upscale(original) });
  }
  return frames;
}
export const upscale = bytes => png(sharp(bytes).resize(STORYBOARD.board_frame.w, STORYBOARD.board_frame.h, { fit: 'fill', kernel: 'lanczos3' }));
// The person sees small WebP frames (CDN); the originals stay unmarked.
export const previewWebp = (bytes, width = 640) => sharp(bytes).resize({ width, withoutEnlargement: true }).webp({ quality: 80 }).toBuffer();
